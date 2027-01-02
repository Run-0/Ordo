from __future__ import annotations

import math
from typing import Any, Callable, Mapping, Sequence

from app.rag.chunker import _split_fragments, split_sections
from app.rag.evidence_text import _count_occurrences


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
