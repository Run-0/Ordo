from __future__ import annotations

from dataclasses import dataclass
import json
import math
import re
from typing import Any, Callable, Mapping, Sequence

from psycopg import Connection

from app.rag.chunker import _split_fragments, split_sections
from app.rag.embeddings import EmbeddingProvider, get_embedding_provider
from app.rag.hybrid_search import ParentSearchHit, hybrid_search
from app.rag.indexer import ensure_sources_indexed

SOURCE_TYPE_KNOWLEDGE = "knowledge"
SOURCE_TYPE_PUBLISHED = "published"

EVIDENCE_SOURCE_TYPES: dict[str, str] = {
    "KNOWLEDGE": SOURCE_TYPE_KNOWLEDGE,
    "PUBLISHED": SOURCE_TYPE_PUBLISHED,
}

# Calibrated CRAG-style local retrieval grading thresholds
# (aligned with evaluation/thesis-benchmark-cases.json and evaluation/fixtures/content-cases.json)
EVIDENCE_THRESHOLDS: dict[str, float | int] = {
    # Long query / large corpus high-score channel
    "strongMinScore": 7.0,
    "strongMinCoverage": 0.15,
    "strongMinMatchedTerms": 10,
    # Scale-invariant high-coverage channel (prevents BM25 IDF collapse on small 1-3 doc sets)
    "highCoverageStrong": 0.20,
    "highCoverageMinMatched": 3,
    "boundHighCoverageStrong": 0.18,
    "shortQueryMaxTerms": 4,
    "shortQueryMinCoverage": 0.5,
    "shortTitleMaxTerms": 3,
    "shortTitleMinCoverage": 0.66,
    "boundStrongMinScore": 4.5,
    "boundStrongMinCoverage": 0.12,
    "boundStrongMinMatchedTerms": 4,
    "planFocusStrongMinScore": 4.5,
    "planFocusStrongMinCoverage": 0.16,
    "planFocusStrongMinMatchedTerms": 6,
    "diagnoseTopicStrongMinScore": 4.5,
    "diagnoseTopicStrongMinCoverage": 0.14,
    "diagnoseTopicStrongMinMatchedTerms": 5,
    # Minimum cosine similarity for vector-only PG hybrid candidates (blocks irrelevant HNSW tails)
    "minVectorCandidateScore": 0.60,
}

_GENERIC_MISSING_STOPWORDS: frozenset[str] = frozenset(
    {
        "怎么", "如何", "什么", "是否", "可以", "为什么", "哪里", "多少", "一个", "几个",
        "这个", "那个", "我们", "自己", "内容", "资料", "选题", "文章", "笔记", "问题",
        "建议", "对比", "实测", "要点", "方法", "步骤", "指南", "合集", "整理", "解析",
        "值得", "需要", "适合", "帮助", "读者", "围绕", "结合", "说明", "给出", "分享",
    }
)

_TERM_SPLIT_RE = re.compile(r"[\s，。！？、:：;；,.!?()（）]+")
_ZH_CHAR_RE = re.compile(r"[\u4e00-\u9fff]")
_ZH_RUN_RE = re.compile(r"[\u4e00-\u9fff]+")

_FOCUS_FILLER_RE = re.compile(
    r"我想出?|想要|帮我|只出|围绕|结合|关于|有关|相关|方面|领域|话题|主题|方向|范围|内容|资料|"
    r"题目|例题|练习|文章|笔记|教程|指南|方法|技巧|总结|整理|汇总|推荐|建议|生成|挑选|适合|"
    r"针对|一下|一些|几道|几篇|几个|什么|怎么|如何|为什么"
)
_FOCUS_PARTICLE_RE = re.compile(r"[的了和与或在从对把被给让用做讲写出看偏类型中里上下]+")


def _json_utf8_bytes(obj: Any) -> int:
    return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _count_occurrences(haystack: str, needle: str) -> int:
    if not needle:
        return 0
    return haystack.count(needle)


def normalize_queries(queries: str | Sequence[str] | None) -> list[str]:
    if queries is None:
        return []
    raw_list = [queries] if isinstance(queries, str) else list(queries)
    deduped: list[str] = []
    for q in raw_list:
        clean = str(q or "").strip()
        if clean and clean not in deduped:
            deduped.append(clean)
    return deduped


def terms_of(query_input: str | Sequence[str] | None) -> list[str]:
    """Extract normalized tokens + Chinese 2-char bigrams (length >= 2), preserving order."""
    if query_input is None:
        combined = ""
    elif isinstance(query_input, str):
        combined = query_input
    else:
        combined = " ".join(str(x) for x in query_input if x)

    terms: list[str] = []
    seen: set[str] = set()

    for part in _TERM_SPLIT_RE.split(combined.lower()):
        if not part:
            continue
        if (len(part) > 1 or _ZH_CHAR_RE.search(part)) and part not in seen:
            seen.add(part)
            terms.append(part)

    for word in _ZH_RUN_RE.findall(combined):
        w_low = word.lower()
        for i in range(len(w_low) - 1):
            bg = w_low[i : i + 2]
            if bg not in seen:
                seen.add(bg)
                terms.append(bg)

    return [t for t in terms if len(t) >= 2]


def extract_focus_signals(focus: str | None) -> list[str]:
    """Filter conversational fillers to extract high-signal topical keywords."""
    raw = str(focus or "").strip().lower()
    if not raw:
        return []
    cleaned = _FOCUS_FILLER_RE.sub(" ", raw)
    cleaned = _FOCUS_PARTICLE_RE.sub(" ", cleaned)
    tokens = terms_of(cleaned)
    return tokens if tokens else terms_of(raw)


def pick_missing_terms(
    focus_signals: Sequence[str],
    combined_lower: str,
    limit: int = 6,
) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for signal in focus_signals:
        clean = str(signal or "").strip()
        low = clean.lower()
        if not clean or len(clean) < 2 or low in seen or clean in _GENERIC_MISSING_STOPWORDS:
            continue
        if low in combined_lower:
            continue
        seen.add(low)
        out.append(clean)
        if len(out) >= limit:
            break
    return out


def classify_source_channel(source: Mapping[str, Any]) -> str:
    """Strictly classify a source into 'knowledge' or 'published' for isolation."""
    for key in ("evidenceSourceType", "evidence_source_type", "sourceType", "source_type", "kind"):
        val = str(source.get(key) or "").strip().lower()
        if val == SOURCE_TYPE_PUBLISHED:
            return SOURCE_TYPE_PUBLISHED
    return SOURCE_TYPE_KNOWLEDGE


def filter_sources_by_type(
    sources: Sequence[Mapping[str, Any]],
    source_type: str = SOURCE_TYPE_KNOWLEDGE,
) -> tuple[list[dict[str, Any]], int]:
    """Enforce knowledge/published isolation and return (kept_sources, isolated_out_count)."""
    target = str(source_type or SOURCE_TYPE_KNOWLEDGE).strip().lower()
    kept: list[dict[str, Any]] = []
    isolated_out = 0
    for src in sources:
        if not isinstance(src, Mapping):
            continue
        channel = classify_source_channel(src)
        if channel == target:
            kept.append(dict(src))
        else:
            isolated_out += 1
    return kept, isolated_out


def _prefer_user_sources(sources: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    user_sources = [s for s in sources if str(s.get("kind") or "").lower() in ("user", "knowledge")]
    return user_sources if user_sources else list(sources)


def build_parent_blocks(
    source: Mapping[str, Any],
    *,
    parent_size: int = 620,
) -> list[dict[str, Any]]:
    content = str(source.get("content") or "").strip()
    if not content:
        return []
    source_id = str(source.get("id") or "")
    sections = split_sections(content)
    parents: list[dict[str, Any]] = []
    current_text = ""
    current_heading = ""
    parent_index = 0

    def push_parent(heading: str, text: str) -> None:
        nonlocal parent_index
        clean = text.strip()
        if not clean:
            return
        if (
            heading
            and not clean.startswith(heading)
            and not clean.startswith(f"#{heading}")
            and f"[章节：{heading}]" not in clean
        ):
            final_text = f"[章节：{heading}]\n{clean}"
        else:
            final_text = clean
        parents.append(
            {
                "parentId": f"{source_id}#p{parent_index}",
                "heading": heading,
                "text": final_text,
            }
        )
        parent_index += 1

    for sec in sections:
        if len(sec.text) > parent_size:
            if current_text:
                push_parent(current_heading, current_text)
                current_text = ""
            parts = _split_fragments(sec.text)
            block = ""
            for part in parts:
                if len(part) > parent_size:
                    if block:
                        push_parent(sec.heading, block)
                        block = ""
                    for pos in range(0, len(part), parent_size):
                        push_parent(sec.heading, part[pos : pos + parent_size])
                    continue
                if block and len(block) + len(part) + 1 > parent_size:
                    push_parent(sec.heading, block)
                    block = part
                else:
                    block = f"{block}\n{part}" if block else part
            if block:
                push_parent(sec.heading, block)
            current_heading = sec.heading
            continue

        heading_changed = bool(sec.heading and current_heading and sec.heading != current_heading)
        if current_text and (heading_changed or len(current_text) + len(sec.text) + 2 > parent_size):
            push_parent(current_heading, current_text)
            current_text = sec.text
            current_heading = sec.heading
        else:
            current_text = f"{current_text}\n\n{sec.text}" if current_text else sec.text
            if not current_heading:
                current_heading = sec.heading

    if current_text:
        push_parent(current_heading, current_text)
    return parents


def score_bm25_items(
    items: Sequence[dict[str, Any]],
    terms: Sequence[str],
    get_text: Callable[[dict[str, Any]], str],
    get_title: Callable[[dict[str, Any]], str] | None = None,
) -> list[dict[str, Any]]:
    if not items or not terms:
        return []
    title_fn = get_title or (lambda _item: "")
    doc_count = len(items)
    parsed = []
    total_len = 0
    for idx, item in enumerate(items):
        text = str(get_text(item) or "").lower()
        title = str(title_fn(item) or "").lower()
        length = max(1, len(text))
        total_len += length
        parsed.append({"item": item, "idx": idx, "text": text, "title": title, "length": length})
    avg_len = total_len / doc_count
    k1 = 1.2
    b = 0.75

    df: dict[str, int] = {}
    for term in terms:
        docs_with_term = 0
        for doc in parsed:
            if term in doc["text"] or term in doc["title"]:
                docs_with_term += 1
        df[term] = docs_with_term

    scored: list[dict[str, Any]] = []
    for doc in parsed:
        score = 0.0
        matched_terms = 0
        for term in terms:
            freq = _count_occurrences(doc["text"], term) + (2 if term in doc["title"] else 0)
            if freq <= 0:
                continue
            matched_terms += 1
            doc_freq = df.get(term, 0)
            idf = math.log(1.0 + (doc_count - doc_freq + 0.5) / (doc_freq + 0.5))
            tf_norm = (freq * (k1 + 1.0)) / (freq + k1 * (1.0 - b + b * (doc["length"] / avg_len)))
            score += idf * tf_norm
        if matched_terms > 0:
            score *= 1.0 + 0.15 * (matched_terms - 1)
            entry = dict(doc["item"])
            entry["item"] = doc["item"]
            entry["score"] = score
            entry["idx"] = doc["idx"]
            scored.append(entry)
    return scored


def build_structured_excerpt(
    source: Mapping[str, Any],
    focus_signals: Sequence[str],
    max_chars: int,
    covered_parent_ids: set[str] | None = None,
) -> str:
    content = str(source.get("content") or "").strip()
    if len(content) <= max_chars:
        return content
    blocks = build_parent_blocks(source, parent_size=min(max_chars, 480))
    if not blocks:
        return content[:max_chars]

    title = str(source.get("title") or "")
    chosen: list[dict[str, Any]] = []
    if focus_signals:
        scored = score_bm25_items(blocks, focus_signals, lambda blk: blk["text"], lambda _blk: title)
        scored.sort(
            key=lambda blk: (
                1 if (covered_parent_ids and blk["parentId"] in covered_parent_ids) else 0,
                -blk["score"],
                blk["idx"],
            )
        )
        chosen = scored

    if not chosen:
        uncovered = [b for b in blocks if not (covered_parent_ids and b["parentId"] in covered_parent_ids)]
        sample_pool = uncovered if uncovered else blocks
        step = max(1, len(sample_pool) // 4) if len(sample_pool) > 4 else 1
        i = 0
        while i < len(sample_pool) and len(chosen) < 4:
            chosen.append(sample_pool[i])
            i += step

    out = ""
    seen: set[int] = set()
    for blk in chosen:
        idx = blk.get("idx")
        if idx is None:
            idx = next((i for i, b in enumerate(blocks) if b["parentId"] == blk["parentId"]), -1)
        if idx in seen:
            continue
        seen.add(idx)
        raw_piece = str(blk.get("text") or "").strip()
        if not raw_piece:
            continue
        piece = (
            f"[近期已写参考]\n{raw_piece}"
            if (covered_parent_ids and blk["parentId"] in covered_parent_ids)
            else raw_piece
        )
        candidate = f"{out}\n---\n{piece}" if out else piece
        if len(candidate) > max_chars:
            if not out:
                out = piece[:max_chars]
            break
        out = candidate

    return out or content[:max_chars]


def select_materials(
    sources: Sequence[dict[str, Any]],
    query_input: str | Sequence[str],
    *,
    per_source: int = 700,
) -> list[dict[str, Any]]:
    terms = terms_of(query_input)
    if not terms or not sources:
        return []
    pool = _prefer_user_sources(sources)

    candidates: list[dict[str, Any]] = []
    for index, source in enumerate(pool):
        blocks = build_parent_blocks(source, parent_size=min(per_source, 380))
        if not blocks:
            continue
        title = str(source.get("title") or "")
        scored_blocks = score_bm25_items(blocks, terms, lambda blk: blk["text"], lambda _blk: title)
        scored_blocks.sort(key=lambda blk: (-blk["score"], blk["idx"]))
        if not scored_blocks:
            continue

        picked_indices: set[int] = set()
        total_score = sum(hit["score"] for hit in scored_blocks)
        length_used = 0

        for hit in scored_blocks:
            hit_idx = int(hit["idx"])
            if hit_idx in picked_indices:
                continue
            hit_text = str(hit["text"])
            if length_used + len(hit_text) > per_source:
                continue
            picked_indices.add(hit_idx)
            length_used += len(hit_text)

            next_idx = hit_idx + 1
            if next_idx < len(blocks) and next_idx not in picked_indices:
                next_block = blocks[next_idx]
                same_section = not next_block["heading"] or next_block["heading"] == hit["heading"]
                if same_section and length_used + len(next_block["text"]) + 1 <= per_source:
                    picked_indices.add(next_idx)
                    length_used += len(next_block["text"]) + 1

        title_lower = title.lower()
        title_matches = any(t in title_lower for t in terms)
        ordered = "\n".join(blocks[i]["text"] for i in sorted(picked_indices)).strip()
        if title_matches and ordered and title_lower not in ordered.lower():
            ordered = f"{title}。\n{ordered}"
        ordered = ordered[:per_source].strip()

        if ordered:
            candidates.append(
                {
                    "source": source,
                    "index": index,
                    "score": total_score,
                    "excerpt": ordered,
                }
            )

    candidates.sort(key=lambda c: (-c["score"], c["index"]))
    return [
        {
            "id": str(c["source"].get("id") or ""),
            "title": str(c["source"].get("title") or ""),
            "excerpt": c["excerpt"],
            "kind": str(c["source"].get("kind") or "user"),
        }
        for c in candidates[:2]
    ]


def chunk_source(
    source: Mapping[str, Any],
    *,
    chunk_size: int = 220,
    overlap: int = 40,
    parent_size: int = 620,
) -> list[dict[str, Any]]:
    parents = build_parent_blocks(source, parent_size=max(parent_size, chunk_size))
    if not parents:
        return []
    source_id = str(source.get("id") or "")
    source_title = str(source.get("title") or "")
    chunks: list[dict[str, Any]] = []
    chunk_index = 0

    for parent in parents:
        clean = parent["text"]
        heading = parent["heading"]
        prefix = f"[章节：{heading}]\n" if heading else ""

        def slice_text(raw_slice: str, include_prefix: bool) -> str:
            trimmed = raw_slice.strip()
            if (
                not include_prefix
                or not prefix
                or trimmed.startswith(prefix)
                or (heading and trimmed.startswith(heading))
            ):
                return trimmed
            return f"{prefix}{trimmed}"

        if len(clean) <= chunk_size:
            chunks.append(
                {
                    "chunkId": f"{source_id}#c{chunk_index}",
                    "parentId": parent["parentId"],
                    "sourceId": source_id,
                    "sourceTitle": source_title,
                    "heading": heading,
                    "text": clean,
                    "parentText": parent["text"],
                }
            )
            chunk_index += 1
            continue

        sentences = _split_fragments(clean)
        current = ""
        for sentence in sentences:
            if len(sentence) > chunk_size:
                if current.strip():
                    chunks.append(
                        {
                            "chunkId": f"{source_id}#c{chunk_index}",
                            "parentId": parent["parentId"],
                            "sourceId": source_id,
                            "sourceTitle": source_title,
                            "heading": heading,
                            "text": slice_text(current, True),
                            "parentText": parent["text"],
                        }
                    )
                    chunk_index += 1
                    current = ""
                start = 0
                step = max(1, chunk_size - overlap)
                while start < len(sentence):
                    piece = sentence[start : start + chunk_size]
                    chunks.append(
                        {
                            "chunkId": f"{source_id}#c{chunk_index}",
                            "parentId": parent["parentId"],
                            "sourceId": source_id,
                            "sourceTitle": source_title,
                            "heading": heading,
                            "text": slice_text(piece, start > 0),
                            "parentText": parent["text"],
                        }
                    )
                    chunk_index += 1
                    start += step
                continue

            if len(current) + len(sentence) > chunk_size and len(current) > 0:
                chunks.append(
                    {
                        "chunkId": f"{source_id}#c{chunk_index}",
                        "parentId": parent["parentId"],
                        "sourceId": source_id,
                        "sourceTitle": source_title,
                        "heading": heading,
                        "text": slice_text(current, True),
                        "parentText": parent["text"],
                    }
                )
                chunk_index += 1
                overlap_text = current[-overlap:] if overlap > 0 else ""
                current = overlap_text + sentence
            else:
                current += sentence

        if current.strip():
            chunks.append(
                {
                    "chunkId": f"{source_id}#c{chunk_index}",
                    "parentId": parent["parentId"],
                    "sourceId": source_id,
                    "sourceTitle": source_title,
                    "heading": heading,
                    "text": slice_text(current, len(chunks) > 0),
                    "parentText": parent["text"],
                }
            )
            chunk_index += 1

    return chunks


def retrieve_chunks(
    sources: Sequence[dict[str, Any]],
    query_input: str | Sequence[str],
    *,
    top_k: int = 4,
    chunk_size: int = 220,
    overlap: int = 40,
    parent_size: int = 620,
    allowed_source_ids: set[str] | None = None,
    expand_parent: bool = False,
) -> list[dict[str, Any]]:
    terms = terms_of(query_input)
    if not terms or not sources:
        return []
    pool = _prefer_user_sources(sources)
    filtered_pool = [s for s in pool if str(s.get("id") or "") in allowed_source_ids] if allowed_source_ids is not None else pool

    all_children: list[dict[str, Any]] = []
    for source in filtered_pool:
        all_children.extend(
            chunk_source(source, chunk_size=chunk_size, overlap=overlap, parent_size=parent_size)
        )

    scored = score_bm25_items(
        all_children,
        terms,
        lambda c: c["text"],
        lambda c: c["sourceTitle"],
    )
    scored.sort(key=lambda c: -c["score"])

    if not expand_parent:
        return [
            {
                "chunkId": c["chunkId"],
                "sourceId": c["sourceId"],
                "sourceTitle": c["sourceTitle"],
                "text": c["text"],
                "score": c["score"],
            }
            for c in scored[:top_k]
        ]

    results: list[dict[str, Any]] = []
    seen_parents: set[str] = set()
    for hit in scored:
        dedupe_key = hit.get("parentId") or hit["chunkId"]
        if dedupe_key in seen_parents:
            continue
        seen_parents.add(dedupe_key)
        results.append(
            {
                "chunkId": hit["chunkId"],
                "parentId": hit.get("parentId"),
                "sourceId": hit["sourceId"],
                "sourceTitle": hit["sourceTitle"],
                "text": hit.get("parentText") or hit["text"],
                "score": hit["score"],
            }
        )
        if len(results) >= top_k:
            break
    return results


def pack_draft_context(
    sources: Sequence[dict[str, Any]],
    bound_sources: Sequence[dict[str, Any]],
    queries: Sequence[str],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    pool = _prefer_user_sources(sources)
    bound_ids = {str(s.get("id") or "") for s in bound_sources}
    selected: list[dict[str, Any]] = []
    bytes_used = 0
    max_selected_bytes = 4400

    if bound_sources:
        query_signals = extract_focus_signals(" ".join(queries))
        per_limit = min(1800, 3800 // min(len(bound_sources), 3))
        for source in list(bound_sources)[:3]:
            content = str(source.get("content") or "").strip()
            excerpt = content
            if len(content) > per_limit:
                picked = select_materials([source], queries, per_source=per_limit)
                excerpt = picked[0]["excerpt"] if picked else build_structured_excerpt(source, query_signals, per_limit)
            entry = {
                "id": str(source.get("id") or ""),
                "title": str(source.get("title") or ""),
                "excerpt": excerpt,
                "kind": str(source.get("kind") or "user"),
            }
            entry_bytes = _json_utf8_bytes(entry)
            if len(selected) >= 1 and bytes_used + entry_bytes > max_selected_bytes:
                break
            selected.append(entry)
            bytes_used += entry_bytes

        if bytes_used < 3200:
            extra_pool = [s for s in pool if str(s.get("id") or "") not in bound_ids]
            for extra in select_materials(extra_pool, queries, per_source=700)[:1]:
                entry_bytes = _json_utf8_bytes(extra)
                if bytes_used + entry_bytes <= max_selected_bytes:
                    selected.append(extra)
                    bytes_used += entry_bytes
    else:
        for entry in select_materials(sources, queries, per_source=1100):
            entry_bytes = _json_utf8_bytes(entry)
            if len(selected) >= 1 and bytes_used + entry_bytes > max_selected_bytes:
                break
            selected.append(entry)
            bytes_used += entry_bytes

    selected_id_set = {s["id"] for s in selected}
    selected_chunks = retrieve_chunks(
        sources,
        queries,
        top_k=4,
        parent_size=550,
        expand_parent=True,
        allowed_source_ids=selected_id_set,
    )
    if not selected_chunks and bound_sources:
        fallback_chunks: list[dict[str, Any]] = []
        for src in list(bound_sources)[:2]:
            first_chunks = chunk_source(src, chunk_size=220, parent_size=550)[:1]
            for c in first_chunks:
                fallback_chunks.append(
                    {
                        "chunkId": c["chunkId"],
                        "parentId": c["parentId"],
                        "sourceId": c["sourceId"],
                        "sourceTitle": c["sourceTitle"],
                        "text": c.get("parentText") or c["text"],
                        "score": 1,
                    }
                )
        selected_chunks = fallback_chunks

    packed_chunks: list[dict[str, Any]] = []
    chunk_bytes = 0
    for c in selected_chunks:
        compact = {
            "chunkId": c["chunkId"],
            "sourceId": c["sourceId"],
            "sourceTitle": c["sourceTitle"],
            "text": str(c.get("text") or "")[:550],
        }
        c_bytes = _json_utf8_bytes(compact)
        if bytes_used + chunk_bytes + c_bytes > 6600 and len(packed_chunks) >= 1:
            break
        packed_chunks.append(compact)
        chunk_bytes += c_bytes

    return selected, packed_chunks


def _build_grade_reason(
    *,
    grade: str,
    purpose: str,
    matched_count: int,
    total_terms: int,
    term_coverage: float,
    top_score: float,
    missing_terms: Sequence[str],
    has_bound_sources: bool,
) -> str:
    pct = round(term_coverage * 100)
    score_str = f"{top_score:.1f}"
    if grade == "none":
        if purpose == "plan":
            return "当前知识库中未检索到与该选题方向相关的参考资料。"
        if purpose == "diagnose":
            return "当前知识库中暂无与该新选题直接对应的参考资料。"
        return "当前知识库中未找到与本选题相关的参考片段。"
    if grade == "strong":
        prefix = "已绑定资料与选题匹配良好" if has_bound_sources else "知识库依据充分"
        return f"{prefix}（命中 {matched_count}/{max(1, total_terms)} 个词，覆盖率 {pct}%，最高相关度 {score_str}）。"
    missing_hint = (
        f"；可能缺少与「{'、'.join(missing_terms[:4])}」直接相关的具体依据"
        if missing_terms
        else ""
    )
    prefix = "已绑定资料与当前选题关键词重合偏弱" if has_bound_sources else "知识库只找到弱相关片段"
    return f"{prefix}（命中 {matched_count}/{max(1, total_terms)} 个词，覆盖率 {pct}%，最高相关度 {score_str}）{missing_hint}。"


def _merge_qualified_hybrid_hits(
    *,
    safe_sources: Sequence[dict[str, Any]],
    selected: list[dict[str, Any]],
    selected_chunks: list[dict[str, Any]],
    hybrid_hits: Sequence[ParentSearchHit],
    min_vector_score: float,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, ParentSearchHit]]:
    """
    Merge high-confidence PG hybrid hits into selected/selected_chunks without letting
    low-similarity HNSW tails pollute missing-material cases.
    """
    source_by_id = {str(s.get("id") or ""): s for s in safe_sources}
    hybrid_by_source: dict[str, ParentSearchHit] = {}

    qualified: list[ParentSearchHit] = []
    for hit in hybrid_hits:
        if hit.source_id not in source_by_id:
            continue
        has_bm25 = hit.bm25_rank is not None and (hit.bm25_score or 0.0) > 0.0
        has_strong_vec = hit.vector_score is not None and hit.vector_score >= min_vector_score
        if not (has_bm25 or has_strong_vec):
            continue
        qualified.append(hit)
        prev = hybrid_by_source.get(hit.source_id)
        if prev is None or hit.rrf_score > prev.rrf_score:
            hybrid_by_source[hit.source_id] = hit

    if not qualified:
        return selected, selected_chunks, hybrid_by_source

    merged_selected = list(selected)
    merged_chunks = list(selected_chunks)
    selected_ids = {s["id"] for s in merged_selected}
    chunk_keys = {(c["sourceId"], str(c.get("text") or "")[:120]) for c in merged_chunks}

    # If lexical pack found nothing, surface genuine semantic paraphrases (e.g. vector >= threshold)
    # so they can enter Evidence Gate evaluation (still gated by coverage/score thresholds!).
    if not merged_selected:
        for hit in qualified[:2]:
            src = source_by_id[hit.source_id]
            if hit.source_id not in selected_ids:
                merged_selected.append(
                    {
                        "id": hit.source_id,
                        "title": str(src.get("title") or hit.source_title),
                        "excerpt": hit.parent_content[:1100],
                        "kind": str(src.get("kind") or "user"),
                    }
                )
                selected_ids.add(hit.source_id)
            key = (hit.source_id, hit.parent_content[:120])
            if key not in chunk_keys and len(merged_chunks) < 4:
                merged_chunks.append(
                    {
                        "chunkId": hit.child_id,
                        "sourceId": hit.source_id,
                        "sourceTitle": str(src.get("title") or hit.source_title),
                        "text": hit.parent_content[:550],
                    }
                )
                chunk_keys.add(key)

    return merged_selected, merged_chunks, hybrid_by_source


def build_evidence_pack(
    sources: Sequence[Mapping[str, Any]],
    queries: str | Sequence[str],
    *,
    purpose: str = "draft",
    bound_sources: Sequence[Mapping[str, Any]] | None = None,
    subject_text: str = "",
    source_type: str = SOURCE_TYPE_KNOWLEDGE,
    thresholds: Mapping[str, float | int] | None = None,
    hybrid_hits: Sequence[ParentSearchHit] | None = None,
    synced_source_ids: Sequence[str] | None = None,
) -> dict[str, Any]:
    """
    Unified Evidence Gate builder (zero LLM calls).
    Returns E1..En numbered evidence items, strict knowledge/published source isolation,
    calibrated BM25 score + term/signal coverage, missing keyword extraction, and strong/weak/none grading.
    """
    t: dict[str, float | int] = dict(EVIDENCE_THRESHOLDS)
    if thresholds:
        t.update(thresholds)

    safe_sources, isolated_sources_out = filter_sources_by_type(sources or [], source_type)
    safe_bound, isolated_bound_out = filter_sources_by_type(bound_sources or [], source_type)
    isolated_out_count = isolated_sources_out + isolated_bound_out

    normalized_queries = normalize_queries(queries)
    eval_parts = [p for p in [subject_text, *normalized_queries] if p]
    eval_text = " ".join(eval_parts).strip()
    all_terms = terms_of(eval_text)
    focus_signals = extract_focus_signals(eval_text)
    has_bound_sources = len(safe_bound) > 0
    synced_list = list(synced_source_ids or [])

    if not safe_sources or (not normalized_queries and not safe_bound):
        missing_terms = pick_missing_terms(focus_signals, "", 6)
        return {
            "purpose": purpose,
            "sourceType": source_type,
            "grade": "none",
            "topScore": 0,
            "termCoverage": 0,
            "signalCoverage": 0,
            "matchedTerms": [],
            "missingTerms": missing_terms,
            "totalTerms": len(all_terms),
            "hasBoundSources": has_bound_sources,
            "isolatedOutCount": isolated_out_count,
            "syncedSourceIds": synced_list,
            "reason": _build_grade_reason(
                grade="none",
                purpose=purpose,
                matched_count=0,
                total_terms=len(all_terms),
                term_coverage=0.0,
                top_score=0.0,
                missing_terms=missing_terms,
                has_bound_sources=has_bound_sources,
            ),
            "items": [],
            "selected": [],
            "selectedChunks": [],
        }

    selected, selected_chunks = pack_draft_context(safe_sources, safe_bound, normalized_queries)

    hybrid_by_source: dict[str, ParentSearchHit] = {}
    if hybrid_hits:
        selected, selected_chunks, hybrid_by_source = _merge_qualified_hybrid_hits(
            safe_sources=safe_sources,
            selected=selected,
            selected_chunks=selected_chunks,
            hybrid_hits=hybrid_hits,
            min_vector_score=float(t["minVectorCandidateScore"]),
        )

    selected_ids = {s["id"] for s in selected}
    # Compute BM25 across the full eligible corpus so IDF scale stays stable, then filter to selected sources
    lexical_chunks = (
        [
            c
            for c in retrieve_chunks(
                safe_sources,
                normalized_queries,
                top_k=max(8, len(selected_chunks) * 2),
                parent_size=550,
                expand_parent=True,
            )
            if c["sourceId"] in selected_ids
        ]
        if normalized_queries
        else []
    )

    lexical_score_by_chunk_id: dict[str, float] = {}
    lexical_score_by_source_id: dict[str, float] = {}
    for chunk in lexical_chunks:
        score = float(chunk.get("score") or 0.0)
        cid = str(chunk["chunkId"])
        sid = str(chunk["sourceId"])
        lexical_score_by_chunk_id[cid] = max(lexical_score_by_chunk_id.get(cid, 0.0), score)
        lexical_score_by_source_id[sid] = max(lexical_score_by_source_id.get(sid, 0.0), score)

    source_map = {str(s.get("id") or ""): s for s in safe_sources}
    items: list[dict[str, Any]] = []
    for idx, chunk in enumerate(selected_chunks):
        sid = str(chunk["sourceId"])
        cid = str(chunk["chunkId"])
        source = source_map.get(sid, {})
        score = lexical_score_by_chunk_id.get(cid, 0.0)
        entry_lower = f"{chunk.get('sourceTitle') or ''} {chunk.get('text') or ''}".lower()
        entry_matched = [term for term in all_terms if term in entry_lower]
        entry_cov = (len(entry_matched) / len(all_terms)) if all_terms else 0.0
        snippet = re.sub(r"\s+", " ", str(chunk.get("text") or "")).strip()[:260]

        item_dict: dict[str, Any] = {
            "id": f"E{idx + 1}",
            "chunkId": cid,
            "sourceId": sid,
            "sourceTitle": str(chunk.get("sourceTitle") or ""),
            "sourceType": source_type,
            "sourceKind": str(source.get("kind") or "user"),
            "score": round(score, 2),
            "termCoverage": round(entry_cov, 3),
            "matchedTerms": entry_matched[:8],
            "snippet": snippet,
            "text": str(chunk.get("text") or ""),
        }
        hyb = hybrid_by_source.get(sid)
        if hyb is not None:
            item_dict["hybrid"] = {
                "rrfScore": hyb.rrf_score,
                "bm25Rank": hyb.bm25_rank,
                "bm25Score": hyb.bm25_score,
                "vectorRank": hyb.vector_rank,
                "vectorScore": round(hyb.vector_score, 4) if hyb.vector_score is not None else None,
            }
        items.append(item_dict)

    combined_parts = [
        *[f"{s.get('title') or ''} {s.get('excerpt') or ''}" for s in selected],
        *[f"{it.get('sourceTitle') or ''} {it.get('text') or ''}" for it in items],
    ]
    combined_lower = "\n".join(combined_parts).lower()

    matched_terms = [term for term in all_terms if term in combined_lower]
    term_coverage = (len(matched_terms) / len(all_terms)) if all_terms else 0.0

    title_seed = str(subject_text or (normalized_queries[0] if normalized_queries else "")).strip()
    title_terms = terms_of(title_seed)
    matched_title_terms = [term for term in title_terms if term in combined_lower]
    title_term_coverage = (len(matched_title_terms) / len(title_terms)) if title_terms else 0.0

    matched_signals = [sig for sig in focus_signals if sig.lower() in combined_lower]
    signal_coverage = (len(matched_signals) / len(focus_signals)) if focus_signals else 0.0
    missing_terms = pick_missing_terms(focus_signals, combined_lower, 6)

    top_chunk_score = max((it["score"] for it in items), default=0.0)
    top_lexical_source_score = max(lexical_score_by_source_id.values(), default=0.0)
    top_score = round(max(top_chunk_score, top_lexical_source_score), 2)

    grade = "none"
    if selected and items:
        is_short_query_hit = (
            len(all_terms) > 0
            and len(all_terms) <= int(t["shortQueryMaxTerms"])
            and term_coverage >= float(t["shortQueryMinCoverage"])
            and (top_score > 0 or len(matched_terms) >= 1)
        )
        is_short_title_hit = (
            len(title_terms) > 0
            and len(title_terms) <= int(t["shortTitleMaxTerms"])
            and title_term_coverage >= float(t["shortTitleMinCoverage"])
            and (top_score > 0 or len(matched_title_terms) >= 1)
        )
        high_cov_threshold = (
            float(t["boundHighCoverageStrong"])
            if (has_bound_sources or purpose == "diagnose")
            else float(t["highCoverageStrong"])
        )
        is_high_coverage_hit = (
            term_coverage >= high_cov_threshold
            and len(matched_terms) >= int(t["highCoverageMinMatched"])
            and (top_score > 0 or has_bound_sources)
        )

        if is_short_query_hit or is_short_title_hit or is_high_coverage_hit:
            grade = "strong"
        elif purpose == "plan":
            effective_plan_cov = max(term_coverage, signal_coverage)
            grade = (
                "strong"
                if (
                    (effective_plan_cov >= float(t["planFocusStrongMinCoverage"]) and len(matched_terms) >= 2)
                    or (
                        top_score >= float(t["planFocusStrongMinScore"])
                        and len(matched_terms) >= int(t["planFocusStrongMinMatchedTerms"])
                    )
                )
                else "weak"
            )
        elif purpose == "diagnose":
            grade = (
                "strong"
                if (
                    top_score >= float(t["diagnoseTopicStrongMinScore"])
                    and (
                        term_coverage >= float(t["diagnoseTopicStrongMinCoverage"])
                        or len(matched_terms) >= int(t["diagnoseTopicStrongMinMatchedTerms"])
                    )
                )
                else "weak"
            )
        elif has_bound_sources:
            grade = (
                "strong"
                if (
                    top_score >= float(t["boundStrongMinScore"])
                    and (
                        term_coverage >= float(t["boundStrongMinCoverage"])
                        or len(matched_terms) >= int(t["boundStrongMinMatchedTerms"])
                    )
                )
                else "weak"
            )
        else:
            grade = (
                "strong"
                if (
                    top_score >= float(t["strongMinScore"])
                    and (
                        term_coverage >= float(t["strongMinCoverage"])
                        or len(matched_terms) >= int(t["strongMinMatchedTerms"])
                    )
                )
                else "weak"
            )

    return {
        "purpose": purpose,
        "sourceType": source_type,
        "grade": grade,
        "topScore": top_score,
        "termCoverage": round(term_coverage, 3),
        "signalCoverage": round(signal_coverage, 3),
        "matchedTerms": matched_terms[:16],
        "missingTerms": missing_terms,
        "totalTerms": len(all_terms),
        "hasBoundSources": has_bound_sources,
        "isolatedOutCount": isolated_out_count,
        "syncedSourceIds": synced_list,
        "reason": _build_grade_reason(
            grade=grade,
            purpose=purpose,
            matched_count=len(matched_terms),
            total_terms=len(all_terms),
            term_coverage=term_coverage,
            top_score=top_score,
            missing_terms=missing_terms,
            has_bound_sources=has_bound_sources,
        ),
        "items": items,
        "selected": selected,
        "selectedChunks": selected_chunks,
    }


def summarize_evidence_for_persistence(
    pack: Mapping[str, Any] | None,
    *,
    groundedness: str | None = None,
) -> dict[str, Any] | None:
    """Compact evidence summary for persisting into item.ai.evidence or returning to frontend."""
    if not pack or not isinstance(pack, Mapping):
        return None
    grade = str(pack.get("grade") or "none")
    resolved_groundedness = groundedness or (
        "grounded" if grade == "strong" else ("weak" if grade == "weak" else "ungrounded")
    )
    raw_items = pack.get("items")
    compact_items = (
        [
            {
                "id": it["id"],
                "chunkId": it["chunkId"],
                "sourceId": it["sourceId"],
                "sourceTitle": it["sourceTitle"],
                "sourceType": it.get("sourceType") or SOURCE_TYPE_KNOWLEDGE,
                "score": it["score"],
                "termCoverage": it["termCoverage"],
                "snippet": it["snippet"],
            }
            for it in list(raw_items)[:6]
        ]
        if isinstance(raw_items, list)
        else []
    )
    raw_missing = pack.get("missingTerms")
    return {
        "grade": grade,
        "groundedness": resolved_groundedness,
        "sourceType": pack.get("sourceType") or SOURCE_TYPE_KNOWLEDGE,
        "topScore": float(pack.get("topScore") or 0),
        "termCoverage": float(pack.get("termCoverage") or 0),
        "reason": str(pack.get("reason") or ""),
        "missingTerms": list(raw_missing)[:6] if isinstance(raw_missing, list) else [],
        "items": compact_items,
    }


@dataclass(frozen=True)
class GateDecision:
    allowed: bool
    action: str  # "proceed" | "stop_none" | "stop_weak"
    http_status: int  # 200 | 422
    code: str | None  # None | "needs_materials" | "weak_evidence"
    groundedness: str  # "grounded" | "weak" | "ungrounded"
    can_proceed_with_weak_evidence: bool
    message: str
    details: dict[str, Any]


def evaluate_evidence_gate(
    pack: Mapping[str, Any],
    *,
    item_title: str = "",
    allow_weak_evidence: bool = False,
) -> GateDecision:
    """Apply hard Evidence Gate blocking policy (422 needs_materials / weak_evidence)."""
    selected = pack.get("selected") or []
    grade = str(pack.get("grade") or "none")
    missing_terms = list(pack.get("missingTerms") or [])

    if not selected or grade == "none":
        missing_hint = (
            f"建议补充包含「{'、'.join(missing_terms[:4])}」的资料后再试。"
            if missing_terms
            else "请先在「知识库」补充资料或在创作空间更换绑定资料后再试。"
        )
        title_part = f"「{item_title}」" if item_title else ""
        msg = f"现有资料中没有与本选题{title_part}相关的片段，已停止起草，没有生成通用内容。{missing_hint}"
        return GateDecision(
            allowed=False,
            action="stop_none",
            http_status=422,
            code="needs_materials",
            groundedness="ungrounded",
            can_proceed_with_weak_evidence=False,
            message=msg,
            details={
                "grade": "none",
                "missingTerms": missing_terms,
                "evidence": summarize_evidence_for_persistence(pack, groundedness="ungrounded"),
                "canProceedWithWeakEvidence": False,
            },
        )

    if grade == "weak" and not allow_weak_evidence:
        reason = str(pack.get("reason") or "知识库只找到弱相关片段。")
        msg = (
            f"{reason} 为避免脱离事实硬编，已暂停起草；"
            "你可以补充或更换绑定资料，或确认「仍然生成（标弱依据）」。"
        )
        return GateDecision(
            allowed=False,
            action="stop_weak",
            http_status=422,
            code="weak_evidence",
            groundedness="weak",
            can_proceed_with_weak_evidence=True,
            message=msg,
            details={
                "grade": "weak",
                "missingTerms": missing_terms,
                "evidence": summarize_evidence_for_persistence(pack, groundedness="weak"),
                "canProceedWithWeakEvidence": True,
            },
        )

    groundedness = "weak" if grade == "weak" else "grounded"
    return GateDecision(
        allowed=True,
        action="proceed",
        http_status=200,
        code=None,
        groundedness=groundedness,
        can_proceed_with_weak_evidence=(grade == "weak"),
        message=str(pack.get("reason") or ""),
        details={
            "grade": grade,
            "missingTerms": missing_terms,
            "evidence": summarize_evidence_for_persistence(pack, groundedness=groundedness),
            "canProceedWithWeakEvidence": (grade == "weak"),
        },
    )


def _fetch_tenant_sources(conn: Connection, user_id: int) -> list[dict[str, Any]]:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, title, content, url, source_type, kind, index_status
            FROM sources
            WHERE user_id = %s
            ORDER BY created_at ASC, id ASC
            """,
            (user_id,),
        )
        rows = cur.fetchall()
    return [
        {
            "id": str(r[0]),
            "title": str(r[1] or ""),
            "content": str(r[2] or ""),
            "url": str(r[3] or ""),
            "sourceType": str(r[4]) if r[4] is not None else None,
            "kind": str(r[5] or "user"),
            "indexStatus": str(r[6] or "pending"),
        }
        for r in rows
    ]


def build_evidence_pack_from_db(
    conn: Connection,
    user_id: int,
    queries: str | Sequence[str],
    *,
    purpose: str = "draft",
    bound_source_ids: Sequence[str] | None = None,
    subject_text: str = "",
    source_type: str = SOURCE_TYPE_KNOWLEDGE,
    thresholds: Mapping[str, float | int] | None = None,
    ensure_indexed: bool = True,
    top_k: int = 8,
    candidate_k: int = 20,
    provider: EmbeddingProvider | None = None,
) -> dict[str, Any]:
    """
    Runtime PostgreSQL Evidence Gate:
    1. Synchronously catches up any sources with index_status != 'indexed' (0.1s after save -> 100% hit).
    2. Runs PG hybrid search (GIN BM25 + pgvector HNSW + RRF + parent expansion).
    3. Applies strict knowledge/published isolation and CRAG Evidence Gate grading.
    """
    active_provider = provider or get_embedding_provider()
    normalized_queries = normalize_queries(queries)
    synced_ids: list[str] = []

    if ensure_indexed and source_type == SOURCE_TYPE_KNOWLEDGE:
        synced_ids = ensure_sources_indexed(
            conn,
            user_id=user_id,
            provider=active_provider,
        )

    all_sources = _fetch_tenant_sources(conn, user_id)
    source_by_id = {s["id"]: s for s in all_sources}
    bound_ids_clean = [str(sid).strip() for sid in (bound_source_ids or []) if str(sid).strip()]
    bound_sources = [source_by_id[sid] for sid in bound_ids_clean if sid in source_by_id]

    hybrid_hits: list[ParentSearchHit] = []
    hybrid_meta: dict[str, Any] = {
        "embeddingUsed": False,
        "embeddingProvider": active_provider.provider_name,
        "embeddingModel": active_provider.model_name if active_provider.enabled else "disabled",
        "bm25Count": 0,
        "vectorCount": 0,
        "hitCount": 0,
        "syncedSourceIds": synced_ids,
    }

    merged_query = " ".join(normalized_queries).strip()
    if merged_query and source_type == SOURCE_TYPE_KNOWLEDGE and all_sources:
        eligible_for_search, _ = filter_sources_by_type(all_sources, SOURCE_TYPE_KNOWLEDGE)
        preferred = _prefer_user_sources(eligible_for_search)
        search_source_ids = [s["id"] for s in preferred]
        if search_source_ids:
            hs = hybrid_search(
                conn,
                user_id=user_id,
                query=merged_query,
                source_ids=search_source_ids,
                top_k=top_k,
                candidate_k=candidate_k,
                ensure_indexed=False,
                provider=active_provider,
            )
            hybrid_hits = hs.hits
            hybrid_meta = {
                "embeddingUsed": hs.embedding_used,
                "embeddingProvider": hs.embedding_provider,
                "embeddingModel": hs.embedding_model,
                "embeddingDim": hs.embedding_dim,
                "embeddingFallbackReason": hs.embedding_fallback_reason,
                "embeddingUsage": hs.embedding_usage,
                "bm25Count": hs.bm25_count,
                "vectorCount": hs.vector_count,
                "hitCount": len(hs.hits),
                "syncedSourceIds": synced_ids,
            }

    pack = build_evidence_pack(
        all_sources,
        normalized_queries,
        purpose=purpose,
        bound_sources=bound_sources,
        subject_text=subject_text,
        source_type=source_type,
        thresholds=thresholds,
        hybrid_hits=hybrid_hits,
        synced_source_ids=synced_ids,
    )
    pack["hybridSearch"] = hybrid_meta
    return pack
