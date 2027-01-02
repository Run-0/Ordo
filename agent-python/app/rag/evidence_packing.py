from __future__ import annotations

from typing import Any, Mapping, Sequence

from app.rag.evidence_chunking import build_parent_blocks, chunk_source, score_bm25_items
from app.rag.evidence_text import (
    _json_utf8_bytes,
    _prefer_user_sources,
    extract_focus_signals,
    terms_of,
)
from app.rag.hybrid_search import ParentSearchHit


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
    filtered_pool = (
        [s for s in pool if str(s.get("id") or "") in allowed_source_ids]
        if allowed_source_ids is not None
        else pool
    )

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
