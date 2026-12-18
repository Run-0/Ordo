from __future__ import annotations

from dataclasses import dataclass
import hashlib
import logging
import re

import jieba

# Suppress noisy jieba initialization logs in test/service output
jieba.setLogLevel(logging.WARNING)

_MD_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+)$")
_STRUCTURED_HEADING_RE = re.compile(
    r"^(?:第[一二三四五六七八九十百\d]+[章节部分讲题篇](?:[：:\s].*)?"
    r"|[一二三四五六七八九十]+[、.．]\s*\S.*"
    r"|\d+[、.]\s+\S.*"
    r"|【[^】]{1,24}】\s*)$"
)
_ZH_CHAPTER_RE = re.compile(r"^第[一二三四五六七八九十百\d]+[篇部章]")
_ZH_SECTION_RE = re.compile(r"^第[一二三四五六七八九十百\d]+[节讲]")
_ZH_CN_NUM_RE = re.compile(r"^[一二三四五六七八九十]+[、.．]\s*\S")
_ARABIC_NUM_HEADING_RE = re.compile(r"^\d+[、.]\s+\S")
_BRACKET_HEADING_RE = re.compile(r"^【[^】]{1,24}】\s*$")

_FENCE_RE = re.compile(r"^\s*(```|~~~)")
_LIST_ITEM_RE = re.compile(r"^\s*(?:[-*+•]\s+|\d+[.)、]\s+|\(\d+\)\s+|（\d+）\s+)")
_TABLE_SEP_RE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)+\|?\s*$")
_QA_QUESTION_RE = re.compile(r"^(?:例题|题目|问题|原题|案例|问|Q)[\d\s：:.、]*")
_QA_ANSWER_RE = re.compile(r"^(?:解析|解答|答案|思路|解|答|A|结论|方法)[\d\s：:.、]*")

_TRANSITION_CUE_RE = re.compile(
    r"^(?:其次|此外|另外|与此同时|另一方面|相比之下|综上所述|总结来说|总的来说|最后|"
    r"第一|第二|第三|第四|第五|步骤[一二三四五\d]|举个例子|例如|比如|但是|然而|不过|"
    r"需要注意|值得注意的是|核心要点|关键在于|接下来|再来看|回到|"
    r"However|Furthermore|Moreover|In summary|For example|Next|Finally|Second|Third)",
    re.IGNORECASE,
)
_ANAPHORA_RE = re.compile(
    r"^(?:它|它们|他|她|这|这个|这种|这些|这一|这里|此时|该|该方法|该方案|上述|以上|前述|"
    r"因此|所以|由此可见|也就是说|换句话说|即|进而|从而|并且|而且|"
    r"Its|This|These|That|Those|Therefore|Thus|Hence)",
    re.IGNORECASE,
)

_TOKEN_KEEP_RE = re.compile(r"[0-9a-zA-Z\u4e00-\u9fff]+")

# Single-character Chinese particles/fillers filtered when building OR tsquery or TextTiling sets
_QUERY_STOP_SINGLE_ZH = frozenset(
    "的了和与或在是有我你他她它这那吗呢吧啊哦个之把被给让就都也还很太不没中里上下去来到对从为向于以"
)

# Adaptive sizing thresholds
LONG_DOC_CHAR_THRESHOLD = 2500
DEFAULT_PARENT_SIZE = 620
DEFAULT_CHILD_SIZE = 240
DEFAULT_CHILD_OVERLAP = 50
LONG_DOC_PARENT_TARGET = 850
LONG_DOC_PARENT_MAX = 1150
LONG_DOC_CHILD_TARGET = 300
LONG_DOC_CHILD_MAX = 380
LONG_DOC_CHILD_OVERLAP = 65


@dataclass(frozen=True)
class Section:
    heading: str
    text: str


@dataclass(frozen=True)
class _AtomicBlock:
    kind: str  # "code" | "math" | "table" | "list" | "qa" | "paragraph"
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


def _heading_info(line: str) -> tuple[int, str] | None:
    """Return (level, clean_title) if line is a heading, else None."""
    trimmed = line.strip()
    if not trimmed or len(trimmed) > 60:
        return None
    md = _MD_HEADING_RE.match(trimmed)
    if md:
        return (len(md.group(1)), md.group(2).strip())
    if trimmed[-1] in "。！？":
        return None
    if not _STRUCTURED_HEADING_RE.match(trimmed):
        return None
    if _ZH_CHAPTER_RE.match(trimmed):
        return (1, trimmed)
    if _ZH_SECTION_RE.match(trimmed) or _ZH_CN_NUM_RE.match(trimmed):
        return (2, trimmed)
    if _ARABIC_NUM_HEADING_RE.match(trimmed):
        return (3, trimmed)
    if _BRACKET_HEADING_RE.match(trimmed):
        return (4, trimmed.strip("【】").strip() or trimmed)
    return (3, trimmed)


def is_heading_line(line: str) -> bool:
    return _heading_info(line) is not None


def _format_heading_path(stack: list[tuple[int, str]], max_chars: int = 120) -> str:
    if not stack:
        return ""
    parts = [title for _, title in stack if title]
    path = " > ".join(parts)
    if len(path) <= max_chars:
        return path
    # Keep the deepest 2 headings if path gets unusually deep
    tail = " > ".join(parts[-2:])
    return tail[:max_chars]


def split_sections(content: str) -> list[Section]:
    """Split document into sections while preserving multi-level heading breadcrumb paths and fenced blocks."""
    lines = (content or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    sections: list[Section] = []
    heading_stack: list[tuple[int, str]] = []
    current_path = ""
    buffer: list[str] = []
    in_fence = False
    fence_marker = ""
    in_math = False

    def flush() -> None:
        nonlocal buffer
        text = "\n".join(buffer).strip()
        if text:
            sections.append(Section(heading=current_path, text=text))
        buffer = []

    for raw_line in lines:
        trimmed = raw_line.strip()

        # Never treat lines inside fenced code blocks or display math blocks as headings
        fence_m = _FENCE_RE.match(raw_line)
        if fence_m and not in_math:
            marker = fence_m.group(1)
            if not in_fence:
                in_fence = True
                fence_marker = marker
            elif trimmed.startswith(fence_marker):
                in_fence = False
                fence_marker = ""
            buffer.append(raw_line)
            continue

        if trimmed == "$$" and not in_fence:
            in_math = not in_math
            buffer.append(raw_line)
            continue

        if in_fence or in_math:
            buffer.append(raw_line)
            continue

        info = _heading_info(trimmed)
        if info is not None:
            flush()
            level, clean_title = info
            while heading_stack and heading_stack[-1][0] >= level:
                heading_stack.pop()
            heading_stack.append((level, clean_title))
            current_path = _format_heading_path(heading_stack)
            buffer.append(trimmed)
            continue

        buffer.append(raw_line)

    flush()
    return sections


def _is_table_line(line: str) -> bool:
    stripped = line.strip()
    return stripped.count("|") >= 2 or (stripped.startswith("|") and stripped.endswith("|") and len(stripped) > 2)


def _parse_atomic_blocks(section_text: str) -> list[_AtomicBlock]:
    """Parse a section body into structure-preserving atomic blocks (code, math, table, list, qa, paragraph)."""
    lines = section_text.split("\n")
    blocks: list[_AtomicBlock] = []
    i = 0
    n = len(lines)

    while i < n:
        raw = lines[i]
        stripped = raw.strip()
        if not stripped:
            i += 1
            continue

        # 1. Fenced code block
        fence_m = _FENCE_RE.match(raw)
        if fence_m:
            marker = fence_m.group(1)
            buf = [raw]
            i += 1
            while i < n:
                buf.append(lines[i])
                if lines[i].strip().startswith(marker):
                    i += 1
                    break
                i += 1
            blocks.append(_AtomicBlock("code", "\n".join(buf).strip()))
            continue

        # 2. Multi-line display math block $$...$$
        if stripped == "$$":
            buf = [raw]
            i += 1
            while i < n:
                buf.append(lines[i])
                if lines[i].strip() == "$$":
                    i += 1
                    break
                i += 1
            blocks.append(_AtomicBlock("math", "\n".join(buf).strip()))
            continue

        # 3. Markdown table (at least 2 table-like lines)
        if _is_table_line(raw) and i + 1 < n and (_is_table_line(lines[i + 1]) or _TABLE_SEP_RE.match(lines[i + 1])):
            buf = [raw]
            i += 1
            while i < n and lines[i].strip() and _is_table_line(lines[i]):
                buf.append(lines[i])
                i += 1
            blocks.append(_AtomicBlock("table", "\n".join(buf).strip()))
            continue

        # 4. List block
        if _LIST_ITEM_RE.match(raw):
            buf = [raw]
            i += 1
            while i < n and lines[i].strip():
                if _FENCE_RE.match(lines[i]) or lines[i].strip() == "$$" or _is_table_line(lines[i]):
                    break
                buf.append(lines[i])
                i += 1
            blocks.append(_AtomicBlock("list", "\n".join(buf).strip()))
            continue

        # 5. Normal paragraph (until blank line or another structured block)
        buf = [raw]
        i += 1
        while i < n and lines[i].strip():
            nxt = lines[i]
            if (
                _FENCE_RE.match(nxt)
                or nxt.strip() == "$$"
                or (_is_table_line(nxt) and i + 1 < n and _is_table_line(lines[i + 1]))
                or _LIST_ITEM_RE.match(nxt)
            ):
                break
            buf.append(nxt)
            i += 1
        blocks.append(_AtomicBlock("paragraph", "\n".join(buf).strip()))

    # 6. Pair adjacent Q&A / Example + Solution paragraphs so they stay together when possible
    paired: list[_AtomicBlock] = []
    idx = 0
    while idx < len(blocks):
        cur = blocks[idx]
        if (
            cur.kind == "paragraph"
            and idx + 1 < len(blocks)
            and blocks[idx + 1].kind in ("paragraph", "list", "math")
            and _QA_QUESTION_RE.match(cur.text)
            and _QA_ANSWER_RE.match(blocks[idx + 1].text)
        ):
            paired.append(_AtomicBlock("qa", f"{cur.text}\n\n{blocks[idx + 1].text}"))
            idx += 2
            continue
        paired.append(cur)
        idx += 1

    return paired


def split_sentences_safe(text: str) -> list[str]:
    """Split text into complete sentences without breaking inside parentheses, quotes, or inline math $...$."""
    clean = (text or "").strip()
    if not clean:
        return []

    sentences: list[str] = []
    buf: list[str] = []
    paren_depth = 0
    in_inline_math = False
    in_cn_quote = False
    n = len(clean)

    for idx, ch in enumerate(clean):
        buf.append(ch)
        if ch == "$" and (idx == 0 or clean[idx - 1] != "\\"):
            in_inline_math = not in_inline_math
            continue
        if ch in "（([【":
            paren_depth += 1
            continue
        if ch in "）)]】":
            paren_depth = max(0, paren_depth - 1)
            continue
        if ch == "“":
            in_cn_quote = True
            continue
        if ch == "”":
            in_cn_quote = False
            continue

        if in_inline_math or paren_depth > 0 or in_cn_quote:
            continue

        is_boundary = False
        if ch in "。！？；\n":
            is_boundary = True
        elif ch in "!?":
            is_boundary = True
        elif ch == ".":
            prev_c = clean[idx - 1] if idx > 0 else ""
            next_c = clean[idx + 1] if idx + 1 < n else ""
            # Avoid splitting decimals (3.14), versions (v1.5), or URLs/abbreviations
            if not (prev_c.isdigit() and next_c.isdigit()) and (
                next_c == "" or next_c.isspace() or "\u4e00" <= next_c <= "\u9fff"
            ):
                if not (prev_c.isascii() and prev_c.isalpha() and len(buf) <= 4):
                    is_boundary = True

        if is_boundary:
            seg = "".join(buf).strip()
            if seg:
                sentences.append(seg)
            buf = []

    tail = "".join(buf).strip()
    if tail:
        sentences.append(tail)
    return sentences


def _split_fragments(text: str) -> list[str]:
    """Backwards-compatible alias used by evidence_gate in-memory fallback."""
    return split_sentences_safe(text)


def _token_set_for_tiling(text: str) -> set[str]:
    tokens = tokenize_chinese(text).split()
    return {t for t in tokens if len(t) > 1 or t not in _QUERY_STOP_SINGLE_ZH}


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    union = len(a | b)
    return (len(a & b) / union) if union > 0 else 0.0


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


def split_long_prose_texttiling(
    text: str,
    *,
    target_size: int,
    max_size: int,
    overlap_chars: int = 80,
) -> list[str]:
    """
    Split an oversized unstructured prose block using TextTiling lexical cohesion valleys
    combined with Chinese/English discourse transition cues and anaphora avoidance.
    """
    clean = (text or "").strip()
    if not clean:
        return []
    if len(clean) <= max_size:
        return [clean]

    sentences = split_sentences_safe(clean)
    if len(sentences) <= 1:
        return _slice_with_overlap(clean, max_size, overlap_chars)

    sent_tokens = [_token_set_for_tiling(s) for s in sentences]
    n = len(sentences)
    min_split = max(int(target_size * 0.6), min(120, target_size))

    chunks: list[str] = []
    start = 0

    while start < n:
        # Handle a single ultra-long sentence without punctuation
        if len(sentences[start]) > max_size:
            chunks.extend(_slice_with_overlap(sentences[start], max_size, overlap_chars))
            start += 1
            continue

        # Check if remaining sentences fit cleanly inside max_size
        remaining_len = sum(len(sentences[j]) + (1 if j > start else 0) for j in range(start, n))
        if remaining_len <= max_size:
            chunks.append("\n".join(sentences[start:n]).strip())
            break

        # Collect candidate split indices k (slice is sentences[start:k])
        acc_len = 0
        candidates: list[tuple[int, int]] = []  # (k, char_len)
        last_fit_k = start + 1
        for j in range(start, n):
            added = len(sentences[j]) + (1 if j > start else 0)
            if acc_len + added > max_size and j > start:
                break
            acc_len += added
            last_fit_k = j + 1
            if acc_len >= min_split and last_fit_k < n:
                candidates.append((last_fit_k, acc_len))

        if not candidates:
            split_k = last_fit_k
        else:
            best_score = -1e9
            split_k = candidates[-1][0]
            span = max(1, max_size - min_split)
            for k, char_len in candidates:
                # 1. TextTiling lexical valley score (low overlap between left/right 2-sentence windows -> high score)
                left_set: set[str] = set()
                for li in range(max(start, k - 2), k):
                    left_set |= sent_tokens[li]
                right_set: set[str] = set()
                for ri in range(k, min(n, k + 2)):
                    right_set |= sent_tokens[ri]
                overlap_ratio = _jaccard(left_set, right_set)
                score = (1.0 - overlap_ratio) * 2.5

                # 2. Next-sentence discourse transition cue bonus / back-reference penalty
                next_sent = sentences[k].lstrip()
                if _TRANSITION_CUE_RE.match(next_sent):
                    score += 1.8
                if _ANAPHORA_RE.match(next_sent):
                    score -= 1.6

                # 3. Strong sentence-ending punctuation bonus
                prev_end = sentences[k - 1].rstrip()[-1:]
                if prev_end in "。！？!?":
                    score += 0.5

                # 4. Gentle preference for staying close to target_size
                dist = abs(char_len - target_size) / span
                score += max(0.0, 0.8 * (1.0 - dist))

                if score > best_score:
                    best_score = score
                    split_k = k

        chunk_text = "\n".join(sentences[start:split_k]).strip()
        if chunk_text:
            chunks.append(chunk_text)

        if split_k >= n:
            break

        # Sentence-aligned overlap (keep 1 trailing sentence if within overlap_chars budget)
        next_start = split_k
        if overlap_chars > 0 and split_k - start >= 2:
            prev_sent = sentences[split_k - 1]
            if len(prev_sent) <= max(overlap_chars, 140) and len(prev_sent) < target_size // 2:
                next_start = split_k - 1
        if next_start <= start:
            next_start = split_k
        start = next_start

    return chunks


def _split_oversized_table(table_text: str, max_size: int) -> list[str]:
    """Split an oversized Markdown table at row boundaries while repeating the header on every piece."""
    lines = [ln for ln in table_text.split("\n") if ln.strip()]
    if len(lines) <= 3 or len(table_text) <= max_size:
        return [table_text]

    if _TABLE_SEP_RE.match(lines[1]):
        header_lines = lines[:2]
        body_lines = lines[2:]
    else:
        header_lines = lines[:1]
        body_lines = lines[1:]

    header_block = "\n".join(header_lines)
    if len(header_block) >= max_size - 40:
        return _slice_with_overlap(table_text, max_size, 60)

    pieces: list[str] = []
    buf = list(header_lines)
    buf_len = len(header_block)

    for row in body_lines:
        row_len = len(row) + 1
        if buf_len + row_len > max_size and len(buf) > len(header_lines):
            pieces.append("\n".join(buf))
            buf = [*header_lines, row]
            buf_len = len(header_block) + row_len
        else:
            buf.append(row)
            buf_len += row_len

    if len(buf) > len(header_lines) or not pieces:
        pieces.append("\n".join(buf))
    return pieces


def _split_oversized_code(code_text: str, max_size: int) -> list[str]:
    """Split an oversized fenced code block at line boundaries while keeping fences balanced."""
    lines = code_text.split("\n")
    if len(lines) <= 2 or len(code_text) <= max_size:
        return [code_text]
    open_fence = lines[0]
    close_fence = lines[-1] if _FENCE_RE.match(lines[-1]) else "```"
    body = lines[1:-1] if _FENCE_RE.match(lines[-1]) else lines[1:]
    shell_len = len(open_fence) + len(close_fence) + 2
    if shell_len >= max_size - 40:
        return _slice_with_overlap(code_text, max_size, 50)

    pieces: list[str] = []
    cur: list[str] = []
    cur_len = shell_len
    for ln in body:
        add = len(ln) + 1
        if cur and cur_len + add > max_size:
            pieces.append("\n".join([open_fence, *cur, close_fence]))
            cur = [ln]
            cur_len = shell_len + add
        else:
            cur.append(ln)
            cur_len += add
    if cur:
        pieces.append("\n".join([open_fence, *cur, close_fence]))
    return pieces


def _split_oversized_list(list_text: str, target_size: int, max_size: int) -> list[str]:
    """Split an oversized list block strictly at list-item boundaries."""
    raw_lines = list_text.split("\n")
    items: list[str] = []
    buf: list[str] = []
    for ln in raw_lines:
        if _LIST_ITEM_RE.match(ln) and buf:
            items.append("\n".join(buf))
            buf = [ln]
        else:
            buf.append(ln)
    if buf:
        items.append("\n".join(buf))

    if len(items) <= 1:
        return split_long_prose_texttiling(list_text, target_size=target_size, max_size=max_size)

    pieces: list[str] = []
    cur: list[str] = []
    cur_len = 0
    for item in items:
        if len(item) > max_size:
            if cur:
                pieces.append("\n".join(cur))
                cur = []
                cur_len = 0
            pieces.extend(split_long_prose_texttiling(item, target_size=target_size, max_size=max_size))
            continue
        add = len(item) + (1 if cur else 0)
        if cur and cur_len + add > max_size:
            pieces.append("\n".join(cur))
            cur = [item]
            cur_len = len(item)
        else:
            cur.append(item)
            cur_len += add
    if cur:
        pieces.append("\n".join(cur))
    return pieces


def _split_atomic_block(
    block: _AtomicBlock,
    *,
    target_size: int,
    max_size: int,
    overlap_chars: int,
) -> list[str]:
    if len(block.text) <= max_size:
        return [block.text]
    if block.kind == "table":
        return _split_oversized_table(block.text, max_size)
    if block.kind == "code":
        return _split_oversized_code(block.text, max_size)
    if block.kind == "list":
        return _split_oversized_list(block.text, target_size, max_size)
    if block.kind == "math":
        return _slice_with_overlap(block.text, max_size, min(overlap_chars, 60))
    return split_long_prose_texttiling(
        block.text,
        target_size=target_size,
        max_size=max_size,
        overlap_chars=overlap_chars,
    )


def _trailing_overlap_sentence(text: str, max_overlap_chars: int) -> str:
    if max_overlap_chars <= 0:
        return ""
    stripped = text.strip()
    # Do not pull overlap from fenced code or table blocks (would produce broken syntax)
    if stripped.endswith("```") or stripped.endswith("~~~") or stripped.endswith("$$"):
        return ""
    last_line = stripped.split("\n")[-1].strip()
    if _is_table_line(last_line):
        return ""
    sents = split_sentences_safe(stripped)
    if not sents:
        return ""
    tail = sents[-1].strip()
    if 12 <= len(tail) <= max_overlap_chars:
        return tail
    return ""


def _split_parent_into_children(
    parent_text: str,
    *,
    child_size: int = DEFAULT_CHILD_SIZE,
    child_max: int | None = None,
    child_overlap: int = DEFAULT_CHILD_OVERLAP,
) -> list[str]:
    clean = parent_text.strip()
    if not clean:
        return []
    effective_max = max(child_size, child_max or int(child_size * 1.25))
    if len(clean) <= effective_max:
        return [clean]

    blocks = _parse_atomic_blocks(clean)
    if not blocks:
        return split_long_prose_texttiling(
            clean,
            target_size=child_size,
            max_size=effective_max,
            overlap_chars=child_overlap,
        )

    children: list[str] = []
    buf = ""

    def flush_buf() -> None:
        nonlocal buf
        if buf.strip():
            children.append(buf.strip())
        buf = ""

    for block in blocks:
        if len(block.text) > effective_max:
            flush_buf()
            children.extend(
                _split_atomic_block(
                    block,
                    target_size=child_size,
                    max_size=effective_max,
                    overlap_chars=child_overlap,
                )
            )
            continue

        candidate = f"{buf}\n\n{block.text}" if buf else block.text
        if len(candidate) <= child_size:
            buf = candidate
        elif buf and len(candidate) <= effective_max and block.kind in ("table", "code", "math", "qa"):
            # Elastic pull-in to keep structured block with its short lead-in
            buf = candidate
            flush_buf()
        else:
            prev_text = buf
            flush_buf()
            tail = _trailing_overlap_sentence(prev_text, child_overlap) if block.kind == "paragraph" else ""
            if tail and len(tail) + len(block.text) + 1 <= effective_max:
                buf = f"{tail}\n{block.text}"
            else:
                buf = block.text

    flush_buf()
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


def format_embedding_input(title: str, section_title: str, content: str) -> str:
    """
    Zero-cost contextual header injection for child chunk embedding:
    prepends document title and multi-level section breadcrumb so pronouns/references stay grounded.
    """
    clean_title = (title or "").strip()
    clean_section = (section_title or "").strip()
    body = (content or "").strip()
    prefix_parts: list[str] = []
    if clean_title and clean_title not in body[:160]:
        prefix_parts.append(f"《{clean_title}》")
    if clean_section and clean_section not in body[:160]:
        prefix_parts.append(f"章节：{clean_section}")
    if not prefix_parts:
        return body
    return f"[{' | '.join(prefix_parts)}]\n{body}"


def resolve_adaptive_window(
    doc_length: int,
    *,
    parent_size: int = DEFAULT_PARENT_SIZE,
    child_size: int = DEFAULT_CHILD_SIZE,
    child_overlap: int = DEFAULT_CHILD_OVERLAP,
    adaptive: bool = True,
) -> tuple[int, int, int, int, int, int]:
    """
    Returns (target_parent, max_parent, parent_overlap, target_child, max_child, child_overlap).
    Automatically widens elastic bounds for long documents (>2500 chars) when default parameters are used,
    while respecting explicit caller overrides (e.g. unit tests) and staying within 12KB draft guardrails.
    """
    using_defaults = (
        parent_size == DEFAULT_PARENT_SIZE
        and child_size == DEFAULT_CHILD_SIZE
        and child_overlap == DEFAULT_CHILD_OVERLAP
    )
    if adaptive and using_defaults and doc_length > LONG_DOC_CHAR_THRESHOLD:
        return (
            LONG_DOC_PARENT_TARGET,
            LONG_DOC_PARENT_MAX,
            110,
            LONG_DOC_CHILD_TARGET,
            LONG_DOC_CHILD_MAX,
            LONG_DOC_CHILD_OVERLAP,
        )
    max_parent = max(parent_size, int(parent_size * 1.28))
    max_child = max(child_size, int(child_size * 1.25))
    parent_overlap = min(90, max(40, parent_size // 8))
    return (parent_size, max_parent, parent_overlap, child_size, max_child, child_overlap)


def build_parent_child_chunks(
    user_id: int,
    source_id: str,
    title: str,
    content: str,
    *,
    parent_size: int = DEFAULT_PARENT_SIZE,
    child_size: int = DEFAULT_CHILD_SIZE,
    child_overlap: int = DEFAULT_CHILD_OVERLAP,
    adaptive: bool = True,
) -> ChunkingResult:
    """Structure-aware elastic Small-to-Big parent-child chunker with heading breadcrumbs and TextTiling fallback."""
    text = (content or "").strip()
    clean_title = (title or "").strip()
    if not text and clean_title:
        text = clean_title
    if not text:
        return ChunkingResult(parents=[], children=[])

    target_parent, max_parent, parent_overlap, target_child, max_child, eff_child_overlap = (
        resolve_adaptive_window(
            len(text),
            parent_size=parent_size,
            child_size=child_size,
            child_overlap=child_overlap,
            adaptive=adaptive,
        )
    )

    # Globally unique deterministic prefix <= 16 hex chars -> chunk IDs always well under VARCHAR(64)
    key_hash = hashlib.sha1(f"{user_id}:{source_id}".encode("utf-8")).hexdigest()[:16]

    sections = split_sections(text)
    raw_parents: list[tuple[str, str]] = []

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
        atomic_blocks = _parse_atomic_blocks(sec.text)
        if not atomic_blocks:
            continue

        cur_parts: list[str] = []
        cur_len = 0

        def flush_section_parent() -> str:
            nonlocal cur_parts, cur_len
            if not cur_parts:
                return ""
            # Never emit an orphan heading-only parent chunk when the body starts with an oversized table/code block
            if all(is_heading_line(part) for part in cur_parts):
                cur_parts = []
                cur_len = 0
                return ""
            joined = "\n\n".join(cur_parts).strip()
            push_parent(sec.heading, joined)
            cur_parts = []
            cur_len = 0
            return joined

        for block in atomic_blocks:
            if len(block.text) > max_parent:
                prev_text = flush_section_parent()
                pieces = _split_atomic_block(
                    block,
                    target_size=target_parent,
                    max_size=max_parent,
                    overlap_chars=parent_overlap,
                )
                for p_i, piece in enumerate(pieces):
                    if p_i == 0 and prev_text and block.kind == "paragraph":
                        ov = _trailing_overlap_sentence(prev_text, parent_overlap)
                        if ov and ov not in piece and len(ov) + len(piece) + 1 <= max_parent:
                            piece = f"{ov}\n{piece}"
                    push_parent(sec.heading, piece)
                continue

            sep_len = 2 if cur_parts else 0
            next_len = cur_len + sep_len + len(block.text)

            if not cur_parts or next_len <= target_parent:
                cur_parts.append(block.text)
                cur_len = next_len
            elif next_len <= max_parent:
                # Elastic pull-in: keep intact paragraph / table / code / qa inside elastic ceiling
                cur_parts.append(block.text)
                cur_len = next_len
                flush_section_parent()
            else:
                prev_text = flush_section_parent()
                ov = _trailing_overlap_sentence(prev_text, parent_overlap) if block.kind == "paragraph" else ""
                if ov and len(ov) + len(block.text) + 2 <= max_parent:
                    cur_parts = [ov, block.text]
                    cur_len = len(ov) + 2 + len(block.text)
                else:
                    cur_parts = [block.text]
                    cur_len = len(block.text)

        flush_section_parent()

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
            child_size=target_child,
            child_max=max_child,
            child_overlap=eff_child_overlap,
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
