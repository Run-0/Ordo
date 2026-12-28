"""
Remotion <Sequence>-inspired cue block parser & server-side hard-lock splicer.

Protocol markers inside a single self-contained HTML scene document:
- Persistent backdrop (continuous stage / ambient layer):
    <!-- @ordo-backdrop-start -->
    ...
    <!-- @ordo-backdrop-end -->
- Isolated per-cue blocks (1:1 aligned with scene.subtitles[i]):
    <!-- @ordo-cue-start:0 -->
    <section data-ordo-cue="0" class="ordo-cue">...</section>
    <script>(() => { OrdoMotion.registerCue(0, ...); })();</script>
    <!-- @ordo-cue-end:0 -->

When a user selects specific cue indices for partial edit or VLM visual refinement,
the server locks the backdrop and all unselected cues byte-for-byte, sends ONLY the
selected cue block(s) to the LLM, and splices only whitelisted blocks back in.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any

_THINK_RE = re.compile(r"<think>[\s\S]*?</think>", re.IGNORECASE)
_FENCE_RE = re.compile(r"```(?:html|htm|js|javascript|mjs)?\s*([\s\S]*?)```", re.IGNORECASE)

_BACKDROP_RE = re.compile(
    r"(<!--\s*@ordo-backdrop-start\s*-->)([\s\S]*?)(<!--\s*@ordo-backdrop-end\s*-->)",
    re.IGNORECASE,
)
_CUE_BLOCK_RE = re.compile(
    r"(<!--\s*@ordo-cue-start:(\d+)\s*-->)([\s\S]*?)(<!--\s*@ordo-cue-end:\2\s*-->)",
    re.IGNORECASE,
)
_SCRIPT_TAG_RE = re.compile(r"(<script\b([^>]*)>)([\s\S]*?)(</script>)", re.IGNORECASE)
_STYLE_TAG_RE = re.compile(r"<style\b[^>]*>[\s\S]*?</style>", re.IGNORECASE)
_SECTION_TOKEN_RE = re.compile(r"<section\b[^>]*>|</section\s*>", re.IGNORECASE)
_ANY_MARKER_RE = re.compile(r"<!--\s*@ordo-(?:cue-(?:start|end):\d+|backdrop-(?:start|end))\s*-->", re.IGNORECASE)
_FOREIGN_CUE_ATTR_RE = re.compile(r'data-ordo-cue\s*=\s*["\'](\d+)["\']', re.IGNORECASE)
_REG_CUE_RE = re.compile(r"OrdoMotion\.registerCue\s*\(\s*(\d+)\b")
_REG_HIJACK_RE = re.compile(
    r"\bOrdoMotion\.(?:registerBackdrop|registerScene|registerSequence)\s*\(|\bwindow\.__renderAt\s*=",
)
_SCRIPT_TYPE_RE = re.compile(r'\btype\s*=\s*["\']?([^"\'\s>]+)', re.IGNORECASE)
_IIFE_HEAD_RE = re.compile(r"^\s*(?:/\*[\s\S]*?\*/\s*|//[^\n]*\n\s*)*\(\s*(?:async\s+)?(?:\(\s*\)\s*=>|function\b)")
_IIFE_TRAILING_CODE_RE = re.compile(r"\)\s*\(\s*\)\s*;?\s*\S")


def _safe_float_cue(val: Any, default: float = 0.0) -> float:
    if val is None or isinstance(val, bool):
        return default
    if isinstance(val, (int, float)):
        return float(val)
    raw = str(val).strip().lower()
    if raw.endswith("s"):
        raw = raw[:-1].strip()
    try:
        return float(raw)
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class CueSpan:
    index: int
    start: int
    end: int
    open_tag: str
    inner: str
    close_tag: str

    @property
    def raw(self) -> str:
        return f"{self.open_tag}{self.inner}{self.close_tag}"


@dataclass(frozen=True)
class BackdropSpan:
    start: int
    end: int
    open_tag: str
    inner: str
    close_tag: str

    @property
    def raw(self) -> str:
        return f"{self.open_tag}{self.inner}{self.close_tag}"


@dataclass(frozen=True)
class ParsedCueDocument:
    source: str
    backdrop: BackdropSpan | None
    cues: dict[int, CueSpan]

    @property
    def cue_indices(self) -> list[int]:
        return sorted(self.cues.keys())


def normalize_cue_indices(raw_indices: Any, total_cues: int | None = None) -> list[int]:
    """Server-side whitelist normalization of selected cue indices."""
    if not isinstance(raw_indices, (list, tuple, set)):
        return []
    seen: set[int] = set()
    out: list[int] = []
    for item in raw_indices:
        if isinstance(item, bool):
            continue
        try:
            idx = int(item)
        except (TypeError, ValueError):
            continue
        if idx < 0:
            continue
        if total_cues is not None and total_cues > 0 and idx >= total_cues:
            continue
        if idx not in seen:
            seen.add(idx)
            out.append(idx)
        if len(out) >= 12:
            break
    out.sort()
    return out


def parse_cue_document(code: str) -> ParsedCueDocument | None:
    """
    Parses a scene document into backdrop + indexed cue spans.
    Returns None if the document uses the legacy single-script format (no valid cue markers)
    or contains duplicate cue indices.
    """
    src = str(code or "")
    if not src.strip():
        return None
    cue_matches = list(_CUE_BLOCK_RE.finditer(src))
    if not cue_matches:
        return None

    cues: dict[int, CueSpan] = {}
    for m in cue_matches:
        idx = int(m.group(2))
        if idx in cues:
            # Ambiguous duplicate cue marker -> treat as non-structured to avoid corrupt splicing
            return None
        cues[idx] = CueSpan(
            index=idx,
            start=m.start(),
            end=m.end(),
            open_tag=m.group(1),
            inner=m.group(3),
            close_tag=m.group(4),
        )

    backdrop: BackdropSpan | None = None
    bg_matches = list(_BACKDROP_RE.finditer(src))
    if len(bg_matches) == 1:
        bm = bg_matches[0]
        backdrop = BackdropSpan(
            start=bm.start(),
            end=bm.end(),
            open_tag=bm.group(1),
            inner=bm.group(2),
            close_tag=bm.group(3),
        )

    return ParsedCueDocument(source=src, backdrop=backdrop, cues=cues)


def has_cue_blocks(code: str) -> bool:
    return parse_cue_document(code) is not None


def wrap_cue_scripts_iife(block_inner: str) -> str:
    """
    Ensures every inline <script> inside a cue block runs in its own IIFE scope so
    top-level const/let declarations in one cue can NEVER collide with another cue.
    """
    def _repl(m: re.Match[str]) -> str:
        open_tag, attrs, body, close_tag = m.group(1), m.group(2), m.group(3), m.group(4)
        if re.search(r"\bsrc\s*=", attrs or "", re.IGNORECASE):
            return m.group(0)
        type_m = _SCRIPT_TYPE_RE.search(attrs or "")
        if type_m:
            mime = type_m.group(1).strip().lower()
            if mime not in ("text/javascript", "application/javascript", "text/ecmascript", "application/ecmascript"):
                return m.group(0)
        stripped = body.strip()
        if not stripped:
            return m.group(0)
        if _IIFE_HEAD_RE.match(stripped) and not _IIFE_TRAILING_CODE_RE.search(stripped):
            return m.group(0)
        return f"{open_tag}\n(() => {{\n{stripped}\n}})();\n{close_tag}"

    return _SCRIPT_TAG_RE.sub(_repl, str(block_inner or ""))


def normalize_generated_cue_document(code: str) -> str:
    """
    Normalizes an entire newly generated cue-block HTML document so every cue block's
    <script> is safely IIFE-scoped without altering any cue boundaries.
    """
    doc = parse_cue_document(code)
    if doc is None:
        return code
    pieces: list[str] = []
    cursor = 0
    for idx in sorted(doc.cues.keys(), key=lambda i: doc.cues[i].start):
        span = doc.cues[idx]
        pieces.append(doc.source[cursor:span.start])
        safe_inner = wrap_cue_scripts_iife(span.inner)
        pieces.append(f"{span.open_tag}{safe_inner}{span.close_tag}")
        cursor = span.end
    pieces.append(doc.source[cursor:])
    return "".join(pieces)


def build_locked_cue_context(doc: ParsedCueDocument, selected_indices: list[int]) -> tuple[str, str]:
    """
    Builds:
      1) editable_blocks_text: ONLY the selected cue blocks' current source code.
      2) backdrop_readonly_summary: compact read-only summary of the locked backdrop
         so the LLM avoids clashing with background geometry while being unable to modify it.
    """
    editable_parts: list[str] = []
    for idx in selected_indices:
        span = doc.cues.get(idx)
        if span is not None:
            editable_parts.append(span.raw.strip())
    editable_blocks_text = "\n\n".join(editable_parts)

    backdrop_summary = ""
    if doc.backdrop is not None:
        raw_bg = doc.backdrop.inner.strip()
        if raw_bg:
            # Strip noisy whitespace for compact read-only reference
            compact_bg = re.sub(r"\n{3,}", "\n\n", raw_bg)
            backdrop_summary = compact_bg[:1200]
    return editable_blocks_text, backdrop_summary


def _find_balanced_cue_section_spans(html: str, cue_idx: int) -> list[tuple[int, int]]:
    """Finds balanced <section data-ordo-cue="idx">...</section> spans with nested <section> support."""
    open_re = re.compile(rf'<section\b[^>]*data-ordo-cue\s*=\s*["\']{cue_idx}["\'][^>]*>', re.IGNORECASE)
    spans: list[tuple[int, int]] = []
    pos = 0
    while pos < len(html):
        m = open_re.search(html, pos)
        if m is None:
            break
        depth = 1
        end_pos = -1
        for tok in _SECTION_TOKEN_RE.finditer(html, m.end()):
            if tok.group(0).lower().startswith("</section"):
                depth -= 1
                if depth == 0:
                    end_pos = tok.end()
                    break
            else:
                depth += 1
        if end_pos < 0:
            break
        spans.append((m.start(), end_pos))
        pos = end_pos
    return spans


def _strip_cue_sections(html: str, cue_idx: int) -> str:
    spans = _find_balanced_cue_section_spans(html, cue_idx)
    if not spans:
        return html
    out: list[str] = []
    cursor = 0
    for start, end in spans:
        out.append(html[cursor:start])
        cursor = end
    out.append(html[cursor:])
    return "".join(out)


def extract_updated_cue_blocks(
    raw_llm_output: str,
    allowed_indices: list[int],
) -> tuple[dict[int, str], str]:
    """
    Extracts ONLY whitelisted cue blocks from LLM output.
    Any unselected cue blocks or backdrop modifications emitted by the LLM are silently ignored.
    """
    allowed = sorted({int(i) for i in allowed_indices})
    if not allowed:
        return {}, "未指定允许修改的分句编号。"

    cleaned = _THINK_RE.sub("", str(raw_llm_output or "")).strip()
    found: dict[int, str] = {}
    # First scan cleaned directly so valid unfenced cue blocks are never discarded by an unrelated small fence
    for m in _CUE_BLOCK_RE.finditer(cleaned):
        idx = int(m.group(2))
        if idx in allowed:
            if idx in found:
                return {}, f"模型输出包含重复的第 {idx} 句分句区块，已拦截以防静默覆盖。"
            found[idx] = m.group(3)

    fence_matches = list(_FENCE_RE.finditer(cleaned))
    if len(found) < len(allowed) and fence_matches:
        fenced_candidate = "\n\n".join(m.group(1).strip() for m in fence_matches if m.group(1).strip())
        fenced_seen: set[int] = set()
        for m in _CUE_BLOCK_RE.finditer(fenced_candidate):
            idx = int(m.group(2))
            if idx in allowed:
                if idx in fenced_seen:
                    return {}, f"模型输出包含重复的第 {idx} 句分句区块，已拦截以防静默覆盖。"
                fenced_seen.add(idx)
                if idx not in found:
                    found[idx] = m.group(3)
        candidate = fenced_candidate
    else:
        candidate = cleaned

    # Ergonomic single-cue fallback: if exactly 1 cue was requested and the LLM omitted the
    # outer comment markers, extract ONLY the balanced <section>...</section> and optional <script>...</script>
    # (never splicing surrounding chat prose into <body>).
    if not found and len(allowed) == 1:
        only_idx = allowed[0]
        has_full_doc = bool(re.search(r"<!doctype\s+html|<html\b|<body\b", candidate, re.IGNORECASE))
        other_cue_attrs = [
            int(m.group(1))
            for m in _FOREIGN_CUE_ATTR_RE.finditer(candidate)
            if int(m.group(1)) != only_idx
        ]
        sec_spans = _find_balanced_cue_section_spans(candidate, only_idx)
        if not has_full_doc and not other_cue_attrs and len(sec_spans) == 1:
            sec_start, sec_end = sec_spans[0]
            trailing = candidate[sec_end:]
            scripts = [m.group(0) for m in _SCRIPT_TAG_RE.finditer(trailing)]
            extracted = candidate[sec_start:sec_end] + ("\n" + "\n".join(scripts) if scripts else "")
            found[only_idx] = f"\n{extracted.strip()}\n"

    missing = [i for i in allowed if i not in found]
    if missing:
        labels = ", ".join(f"<!-- @ordo-cue-start:{i} -->...<!-- @ordo-cue-end:{i} -->" for i in missing)
        return {}, f"模型输出缺少目标分句区块：{labels}。请严格仅输出已选分句区块。"

    return found, ""


def splice_locked_cue_blocks(
    base_code: str,
    updated_blocks: dict[int, str],
    allowed_indices: list[int],
) -> tuple[str | None, str]:
    """
    Splices updated whitelisted cue blocks into base_code while guaranteeing byte-for-byte
    immutability of the backdrop and every unselected cue block.
    """
    doc = parse_cue_document(base_code)
    if doc is None:
        return None, "原代码不包含分句隔离区块标记，无法执行分句硬锁拼装。"

    allowed = sorted({int(i) for i in allowed_indices})
    for idx in allowed:
        if idx not in doc.cues:
            return None, f"原代码中不存在第 {idx} 句分句区块。"
        if idx not in updated_blocks:
            return None, f"缺少第 {idx} 句的更新内容。"

    # Structural isolation validation BEFORE splicing so an unlocked cue can never leak CSS/JS
    # into locked cues or the persistent backdrop.
    for idx in allowed:
        raw_inner = str(updated_blocks[idx] or "")
        if _ANY_MARKER_RE.search(raw_inner):
            return None, f"第 {idx} 句输出包含非法嵌套的分句/底轨标记，已拦截以防破坏锁区结构。"
        foreign_attrs = [int(m.group(1)) for m in _FOREIGN_CUE_ATTR_RE.finditer(raw_inner) if int(m.group(1)) != idx]
        if foreign_attrs:
            return None, f"第 {idx} 句输出试图包含其他分句节点（data-ordo-cue={foreign_attrs[0]}），已拦截。"
        without_own_section = _strip_cue_sections(raw_inner, idx)
        if _STYLE_TAG_RE.search(without_own_section):
            return None, f"第 {idx} 句存在位于 <section data-ordo-cue=\"{idx}\"> 之外的全局 <style>，会污染其他分句，已拦截。"
        for sm in _SCRIPT_TAG_RE.finditer(raw_inner):
            js_body = sm.group(3)
            if _REG_HIJACK_RE.search(js_body):
                return None, f"第 {idx} 句脚本试图改写底轨或全局渲染器（registerBackdrop/registerScene/__renderAt），已拦截。"
            foreign_regs = [int(m.group(1)) for m in _REG_CUE_RE.finditer(js_body) if int(m.group(1)) != idx]
            if foreign_regs:
                return None, f"第 {idx} 句脚本试图改写已锁定的第 {foreign_regs[0]} 句（registerCue({foreign_regs[0]})），已拦截。"

    # Snapshot untouched regions before splicing for post-splice byte-for-byte invariant check
    untouched_backdrop_raw = doc.backdrop.raw if doc.backdrop is not None else None
    untouched_cues_raw = {
        idx: span.raw
        for idx, span in doc.cues.items()
        if idx not in allowed
    }

    spliced = doc.source
    # Replace in reverse character order so earlier offsets stay valid
    target_spans = sorted((doc.cues[idx] for idx in allowed), key=lambda s: s.start, reverse=True)
    for span in target_spans:
        raw_inner = str(updated_blocks[span.index])
        if not raw_inner.startswith("\n"):
            raw_inner = "\n" + raw_inner
        if not raw_inner.endswith("\n"):
            raw_inner = raw_inner + "\n"
        safe_inner = wrap_cue_scripts_iife(raw_inner)
        replacement = f"{span.open_tag}{safe_inner}{span.close_tag}"
        spliced = spliced[:span.start] + replacement + spliced[span.end:]

    # Hard post-splice invariant verification: untouched cues & backdrop MUST be byte-identical
    verified = parse_cue_document(spliced)
    if verified is None:
        return None, "拼装后分句区块结构损坏，已拦截并保留原代码。"
    if set(verified.cues.keys()) != set(doc.cues.keys()):
        return None, "拼装后分句编号集合发生变化，已拦截并保留原代码。"
    if untouched_backdrop_raw is not None:
        if verified.backdrop is None or verified.backdrop.raw != untouched_backdrop_raw:
            return None, "检测到持久底轨被意外改动，已拦截并保留原代码。"
    for idx, expected_raw in untouched_cues_raw.items():
        actual = verified.cues.get(idx)
        if actual is None or actual.raw != expected_raw:
            return None, f"检测到未选中的第 {idx} 句被意外改动，已拦截并保留原代码。"

    return spliced, ""


def resolve_cue_sample_times(
    scene: dict[str, Any],
    selected_indices: list[int],
    total_frames: int = 6,
) -> list[float] | None:
    """
    Computes up to `total_frames` sample timestamps strictly inside the selected cue windows
    (inset from transition fade edges), used for locked-cue Level 1 QC and VLM visual audit.
    """
    duration = _safe_float_cue(scene.get("durationSec"), 0.0)
    raw_subs = scene.get("subtitles") or []
    if duration <= 0.2 or not isinstance(raw_subs, list) or not raw_subs:
        return None
    norm = normalize_cue_indices(selected_indices, len(raw_subs))
    if not norm:
        return None

    windows: list[tuple[float, float]] = []
    for idx in norm:
        sub = raw_subs[idx]
        if not isinstance(sub, dict):
            continue
        start_sec = 0.0 if idx == 0 else max(0.0, _safe_float_cue(sub.get("startSec"), 0.0))
        if idx + 1 < len(raw_subs) and isinstance(raw_subs[idx + 1], dict):
            next_start = _safe_float_cue(
                raw_subs[idx + 1].get("startSec"),
                _safe_float_cue(sub.get("endSec"), duration),
            )
            end_sec = max(start_sec + 0.25, min(duration, next_start))
        else:
            end_sec = max(start_sec + 0.25, duration)
        span = end_sec - start_sec
        margin = min(0.18, span * 0.16)
        lo = max(0.05, min(duration - 0.05, start_sec + margin))
        hi = max(lo + 0.05, min(duration - 0.05, end_sec - margin))
        windows.append((lo, hi))

    if not windows:
        return None

    # If more windows than total_frames were selected, evenly subsample windows so tail cues are never dropped
    if len(windows) > total_frames and total_frames > 1:
        step = (len(windows) - 1) / float(total_frames - 1)
        windows = [windows[round(i * step)] for i in range(total_frames)]

    pts: list[float] = []
    n_win = len(windows)
    base_per = total_frames // n_win
    extra = total_frames % n_win
    for i, (lo, hi) in enumerate(windows):
        count = max(1, base_per + (1 if i < extra else 0))
        if count == 1:
            pts.append(round((lo + hi) * 0.5, 3))
        else:
            for k in range(count):
                frac = k / float(count - 1)
                pts.append(round(lo + (hi - lo) * frac, 3))

    min_gap = 0.04
    total_span = max(0.05, max(hi for _, hi in windows) - min(lo for lo, _ in windows))
    if total_span / max(1, total_frames) < min_gap:
        min_gap = max(0.005, total_span / float(total_frames + 1))

    deduped: list[float] = []
    for p in sorted(pts):
        if not deduped or abs(p - deduped[-1]) >= min_gap:
            deduped.append(p)
    return deduped[:total_frames] or None
