from __future__ import annotations

from dataclasses import dataclass
import hashlib
import logging
import re

import jieba

# Suppress noisy jieba initialization logs in test/service output
jieba.setLogLevel(logging.WARNING)

_MD_HEADING_RE = re.compile(r"^#{1,6}\s+\S")
_STRUCTURED_HEADING_RE = re.compile(
    r"^(?:第[一二三四五六七八九十百\d]+[章节部分讲题篇](?:[：:\s].*)?"
    r"|[一二三四五六七八九十]+[、.．]\s*\S.*"
    r"|\d+[、.]\s+\S.*"
    r"|【[^】]{1,24}】\s*)$"
)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[。！？；\n])")
_TOKEN_KEEP_RE = re.compile(r"[0-9a-zA-Z\u4e00-\u9fff]+")

# Single-character Chinese particles/fillers filtered when building OR tsquery
_QUERY_STOP_SINGLE_ZH = frozenset(
    "的了和与或在是有我你他她它这那吗呢吧啊哦个之把被给让就都也还很太不没中里上下去来到对从为向于以"
)


@dataclass(frozen=True)
class Section:
    heading: str
    text: str


@dataclass(frozen=True)
class ChunkRecord:
    id: str
    parent_id: str | None
    chunk_type: str  # "parent" | "child"
    section_title: str
    content: str
    tokens: str


@dataclass(frozen=True)
class ChunkingResult:
    parents: list[ChunkRecord]
    children: list[ChunkRecord]


def is_heading_line(line: str) -> bool:
    trimmed = line.strip()
    if not trimmed or len(trimmed) > 60:
        return False
    if _MD_HEADING_RE.match(trimmed):
        return True
    if trimmed[-1] in "。！？":
        return False
    return bool(_STRUCTURED_HEADING_RE.match(trimmed))


def split_sections(content: str) -> list[Section]:
    lines = (content or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    sections: list[Section] = []
    current_heading = ""
    buffer: list[str] = []

    def flush() -> None:
        nonlocal buffer
        text = "\n".join(buffer).strip()
        if text:
            sections.append(Section(heading=current_heading, text=text))
        buffer = []

    for raw_line in lines:
        trimmed = raw_line.strip()
        if not trimmed:
            flush()
            continue
        if is_heading_line(trimmed):
            flush()
            current_heading = re.sub(r"^#{1,6}\s+", "", trimmed).strip()
            buffer.append(trimmed)
            continue
        buffer.append(raw_line)
    flush()
    return sections


def _split_fragments(text: str) -> list[str]:
    return [part.strip() for part in _SENTENCE_SPLIT_RE.split(text) if part.strip()]


def _slice_with_overlap(text: str, max_size: int, overlap: int) -> list[str]:
    if len(text) <= max_size:
        return [text]
    step = max(1, max_size - min(overlap, max_size // 2))
    pieces: list[str] = []
    pos = 0
    while pos < len(text):
        piece = text[pos : pos + max_size].strip()
        if piece:
            pieces.append(piece)
        if pos + max_size >= len(text):
            break
        pos += step
    return pieces


def _split_parent_into_children(
    parent_text: str,
    *,
    child_size: int = 240,
    child_overlap: int = 50,
) -> list[str]:
    clean = parent_text.strip()
    if not clean:
        return []
    if len(clean) <= child_size:
        return [clean]

    frags = _split_fragments(clean)
    if not frags:
        return _slice_with_overlap(clean, child_size, child_overlap)

    children: list[str] = []
    buf = ""
    for frag in frags:
        if len(frag) > child_size:
            if buf:
                children.append(buf.strip())
                buf = ""
            children.extend(_slice_with_overlap(frag, child_size, child_overlap))
            continue

        candidate = f"{buf}\n{frag}" if buf else frag
        if len(candidate) > child_size and buf:
            children.append(buf.strip())
            # Keep trailing overlap tail from previous buffer for context continuity
            tail = buf[-child_overlap:].strip() if child_overlap > 0 else ""
            if tail and len(tail) + len(frag) + 1 <= child_size:
                buf = f"{tail}\n{frag}"
            else:
                buf = frag
        else:
            buf = candidate

    if buf.strip():
        children.append(buf.strip())
    return children


def tokenize_chinese(text: str) -> str:
    """Pre-tokenize Chinese/English text with jieba search mode for PG 'simple' tsvector."""
    raw = (text or "").strip().lower()
    if not raw:
        return ""
    tokens: list[str] = []
    for seg in jieba.cut_for_search(raw):
        seg = seg.strip()
        if not seg:
            continue
        for match in _TOKEN_KEEP_RE.findall(seg):
            if match:
                tokens.append(match)
    return " ".join(tokens)


def build_or_tsquery(query: str, *, max_terms: int = 24) -> str:
    """Convert a natural-language query into a safe PG to_tsquery('simple', ...) OR expression."""
    tokenized = tokenize_chinese(query)
    if not tokenized:
        return ""
    raw_terms = tokenized.split()
    filtered: list[str] = []
    seen: set[str] = set()
    for term in raw_terms:
        if term in seen:
            continue
        if len(term) == 1 and term in _QUERY_STOP_SINGLE_ZH:
            continue
        seen.add(term)
        filtered.append(term)
        if len(filtered) >= max_terms:
            break

    if not filtered:
        # Fallback if every token was a single-char filler
        seen.clear()
        for term in raw_terms:
            if term not in seen:
                seen.add(term)
                filtered.append(term)
                if len(filtered) >= max_terms:
                    break

    return " | ".join(filtered)


def build_parent_child_chunks(
    user_id: int,
    source_id: str,
    title: str,
    content: str,
    *,
    parent_size: int = 620,
    child_size: int = 240,
    child_overlap: int = 50,
) -> ChunkingResult:
    """Section/paragraph-aware Small-to-Big parent-child chunker."""
    text = (content or "").strip()
    clean_title = (title or "").strip()
    if not text and clean_title:
        text = clean_title
    if not text:
        return ChunkingResult(parents=[], children=[])

    # Globally unique deterministic prefix <= 16 hex chars -> chunk IDs always well under VARCHAR(64)
    key_hash = hashlib.sha1(f"{user_id}:{source_id}".encode("utf-8")).hexdigest()[:16]

    sections = split_sections(text)
    raw_parents: list[tuple[str, str]] = []
    current_text = ""
    current_heading = ""

    def push_parent(heading: str, body: str) -> None:
        clean = body.strip()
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
        raw_parents.append((heading, final_text))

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

    parents: list[ChunkRecord] = []
    children: list[ChunkRecord] = []

    for p_idx, (heading, p_text) in enumerate(raw_parents):
        parent_id = f"p_{key_hash}_{p_idx}"
        parent_tokens = tokenize_chinese(f"{clean_title} {heading} {p_text}")
        parents.append(
            ChunkRecord(
                id=parent_id,
                parent_id=None,
                chunk_type="parent",
                section_title=heading,
                content=p_text,
                tokens=parent_tokens,
            )
        )

        child_texts = _split_parent_into_children(
            p_text,
            child_size=child_size,
            child_overlap=child_overlap,
        )
        for c_idx, c_text in enumerate(child_texts):
            child_id = f"c_{key_hash}_{p_idx}_{c_idx}"
            child_tokens = tokenize_chinese(f"{clean_title} {heading} {c_text}")
            children.append(
                ChunkRecord(
                    id=child_id,
                    parent_id=parent_id,
                    chunk_type="child",
                    section_title=heading,
                    content=c_text,
                    tokens=child_tokens,
                )
            )

    return ChunkingResult(parents=parents, children=children)
