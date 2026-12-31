from __future__ import annotations

import re
from typing import Any

from app.video.workflows.shot_recipes import CONCRETE_VISUAL_MODES
from app.video.workflows.storyboard_graph import _safe_float
from app.video.workflows.storyboard_normalize import compute_cinema_sample_times

_THINK_BLOCK_RE = re.compile(r"<think>[\s\S]*?</think>", re.IGNORECASE)
_SR_MARKER_RE = re.compile(r"<<<<<<<\s*SEARCH\b")
_SR_BLOCK_RE = re.compile(
    r"<<<<<<<\s*SEARCH\s*\n([\s\S]*?)\n=======\s*\n([\s\S]*?)(?:\n)?>>>>>>>\s*REPLACE",
    re.MULTILINE,
)
# Require explicit time unit ('s' or '秒') on at least one endpoint so frame indices, font sizes,
# or math intervals like "帧1-3" or "[0,1]" are never misparsed as seconds.
_INTERVAL_RE = re.compile(
    r"(?<![帧第\d])(?:(\d+(?:\.\d+)?)\s*(?:s|秒)\s*[-–~至到]\s*(\d+(?:\.\d+)?)\s*(?:s|秒)?|(\d+(?:\.\d+)?)\s*[-–~至到]\s*(\d+(?:\.\d+)?)\s*(?:s|秒))",
    re.IGNORECASE,
)
_SCRIPT_OR_STYLE_RE = re.compile(r"(<script\b[^>]*>[\s\S]*?</script>|<style\b[^>]*>[\s\S]*?</style>)", re.IGNORECASE)
_UNICODE_SURROGATE_RE = re.compile(r"\\u([dD][89aAbB][0-9a-fA-F]{2})\\u([dD][c-fC-F][0-9a-fA-F]{2})")
_UNICODE_BMP_RE = re.compile(r"\\u([0-9a-fA-F]{4})")


def decode_html_unicode_escapes(code: str) -> str:
    """
    Decodes accidental JSON/JS-style non-ASCII \\uXXXX escapes emitted by LLMs inside HTML markup
    (e.g., '\\u222b' -> '∫', '\\u5206\\u90e8' -> '分部') while keeping <script>/<style> and ASCII
    metacharacters (<, >, &, quotes) untouched.
    """
    raw = str(code or "")
    if "\\u" not in raw:
        return raw

    def _decode_chunk(chunk: str) -> str:
        if "\\u" not in chunk:
            return chunk

        def _repl_surrogate(m: re.Match[str]) -> str:
            hi = int(m.group(1), 16)
            lo = int(m.group(2), 16)
            cp = 0x10000 + ((hi - 0xD800) << 10) + (lo - 0xDC00)
            return chr(cp)

        def _repl_bmp(m: re.Match[str]) -> str:
            cp = int(m.group(1), 16)
            # Only decode non-ASCII printable Unicode (>= 0x00A0, excluding lone surrogates)
            if cp >= 0x00A0 and not (0xD800 <= cp <= 0xDFFF):
                return chr(cp)
            return m.group(0)

        out = _UNICODE_SURROGATE_RE.sub(_repl_surrogate, chunk)
        return _UNICODE_BMP_RE.sub(_repl_bmp, out)

    parts = _SCRIPT_OR_STYLE_RE.split(raw)
    for idx in range(0, len(parts), 2):
        parts[idx] = _decode_chunk(parts[idx])
    return "".join(parts)


def resolve_full_scene_sample_times(scene: dict[str, Any]) -> list[float] | None:
    """
    Returns full-duration 6-frame timestamps when `scene.sampleTimes` is provided.
    Auto-heals stale short-window sampleTimes (e.g. only covering the first ~7s of a 20s scene);
    returns None when `sampleTimes` is unset so the renderer uses its full-duration 12%..92% grid.
    """
    raw_list = list(scene.get("sampleTimes") or [])
    if not raw_list:
        return None
    duration = _safe_float(scene.get("durationSec"), 0.0)
    raw = [round(_safe_float(v, -1.0), 3) for v in raw_list]
    valid = sorted(v for v in raw if v >= 0.0 and (duration <= 0.2 or v <= duration))
    if duration > 0.2:
        if len(valid) >= 4 and max(valid) >= duration * 0.62 and (max(valid) - min(valid)) >= duration * 0.45:
            return valid[:6]
        subs = list(scene.get("subtitles") or [])
        if subs:
            return compute_cinema_sample_times(subs, duration)
        return [round(max(0.05, min(duration - 0.05, duration * frac)), 3) for frac in (0.12, 0.28, 0.45, 0.62, 0.78, 0.92)]
    return valid[:6] if valid else None


def _apply_search_replace_blocks(base_code: str, raw_output: str) -> tuple[str | None, str]:
    if not _SR_MARKER_RE.search(raw_output or ""):
        return None, ""
    blocks = _SR_BLOCK_RE.findall(raw_output)
    if not blocks:
        return None, "检测到未闭合的 SEARCH/REPLACE 补丁块，请改用完整 ES Module 代码块输出。"
    patched = base_code
    for idx, (search_txt, replace_txt) in enumerate(blocks, 1):
        if not search_txt:
            return None, f"第 {idx} 个 SEARCH 块为空，请直接输出完整 ES Module 代码块。"
        if patched.count(search_txt) == 1:
            patched = patched.replace(search_txt, replace_txt, 1)
            continue
        s_lines = [ln.rstrip() for ln in search_txt.splitlines()]
        p_lines = patched.splitlines()
        matches = [
            i for i in range(len(p_lines) - len(s_lines) + 1)
            if [ln.rstrip() for ln in p_lines[i : i + len(s_lines)]] == s_lines
        ]
        if len(matches) == 1:
            start = matches[0]
            p_lines[start : start + len(s_lines)] = replace_txt.splitlines()
            patched = "\n".join(p_lines)
        else:
            return None, f"第 {idx} 个 SEARCH 块匹配数量为 {len(matches)}（需唯一匹配），请直接输出完整 ES Module 代码块。"
    return patched, ""


def _resolve_focus_sample_times(scene: dict[str, Any], instruction: str) -> list[float] | None:
    base_samples = resolve_full_scene_sample_times(scene)
    duration = _safe_float(scene.get("durationSec"), 0.0)
    if duration <= 0.2 or not str(instruction or "").strip():
        return base_samples

    intervals: list[tuple[float, float]] = []
    for m in _INTERVAL_RE.finditer(str(instruction)):
        raw_lo = m.group(1) if m.group(1) is not None else m.group(3)
        raw_hi = m.group(2) if m.group(2) is not None else m.group(4)
        lo = max(0.05, min(duration - 0.05, _safe_float(raw_lo, 0.0)))
        hi = max(0.05, min(duration - 0.05, _safe_float(raw_hi, 0.0)))
        if hi <= lo + 0.05:
            continue
        intervals.append((lo, hi))
    if not intervals:
        return base_samples

    intervals.sort()
    deduped: list[tuple[float, float]] = []
    for lo, hi in intervals:
        if deduped and abs(lo - deduped[-1][0]) < 0.05 and abs(hi - deduped[-1][1]) < 0.05:
            continue
        deduped.append((lo, hi))

    focus_pts: list[float] = []
    if len(deduped) == 1:
        lo, hi = deduped[0]
        span = hi - lo
        focus_pts = [
            round(lo + 0.15 * span, 3),
            round((lo + hi) * 0.5, 3),
            round(hi - 0.15 * span, 3),
        ]
    elif len(deduped) == 2:
        for lo, hi in deduped:
            span = hi - lo
            focus_pts.extend([
                round(lo + 0.28 * span, 3),
                round(hi - 0.28 * span, 3),
            ])
    else:
        for lo, hi in deduped[:6]:
            focus_pts.append(round((lo + hi) * 0.5, 3))

    candidates = [
        round(max(0.05, min(duration - 0.05, duration * frac)), 3)
        for frac in (0.08, 0.22, 0.38, 0.54, 0.72, 0.90)
    ]
    outside = [
        c for c in candidates
        if all(c < lo - 0.15 or c > hi + 0.15 for lo, hi in deduped)
    ]
    # Evenly spread outside anchors across the full scene duration instead of front-loading early frames
    slots_left = max(0, 6 - len(focus_pts))
    if slots_left > 0 and len(outside) > slots_left:
        if slots_left == 1:
            spread_outside = [outside[-1]]
        else:
            step = (len(outside) - 1) / float(slots_left - 1)
            spread_outside = [outside[round(i * step)] for i in range(slots_left)]
    else:
        spread_outside = outside
    selected: list[float] = []
    for pt in [*focus_pts, *spread_outside, *outside, *candidates]:
        if len(selected) >= 6:
            break
        if all(abs(pt - existing) >= 0.05 for existing in selected):
            selected.append(pt)
    selected.sort()
    return selected[:6]


def _resolve_effective_visual_mode(
    state_visual_mode: Any,
    scene: dict[str, Any],
    metaphors: list[dict[str, Any]] | None = None,
    scene_index: int = 0,
) -> str:
    scene_vm = str(scene.get("visualMode") or "").strip().lower()
    if scene_vm in CONCRETE_VISUAL_MODES:
        return scene_vm
    scene_dm = str(scene.get("drawMode") or "").strip().lower()
    if scene_dm in CONCRETE_VISUAL_MODES:
        return scene_dm
    if metaphors and 0 <= scene_index < len(metaphors) and isinstance(metaphors[scene_index], dict):
        meta_vm = str(metaphors[scene_index].get("visualMode") or "").strip().lower()
        if meta_vm in CONCRETE_VISUAL_MODES:
            return meta_vm
    raw_vm = str(state_visual_mode or "").strip().lower()
    if raw_vm in CONCRETE_VISUAL_MODES:
        return raw_vm
    return "auto"


def _extract_html_code_block(cleaned: str) -> str:
    fences = [
        m.group(1).strip()
        for m in re.finditer(r"```(?:html|htm|js|javascript|mjs)?\s*([\s\S]*?)```", cleaned, re.IGNORECASE)
        if m.group(1).strip()
    ]
    if not fences:
        return cleaned
    html_fences = [
        f for f in fences
        if re.search(r"<!doctype\s+html|<html\b|@ordo-cue-start:|OrdoMotion\.register", f, re.IGNORECASE)
    ]
    if html_fences:
        return max(html_fences, key=len)
    return max(fences, key=len)


def _resolve_dimensions(aspect_ratio: str) -> tuple[int, int]:
    clean = str(aspect_ratio or "16:9").strip()
    if clean == "9:16":
        return (1080, 1920)
    return (1920, 1080)


def _resolve_theme_tone(style_meta: dict[str, Any] | None, world_preset: str) -> tuple[bool, str]:
    meta = style_meta if isinstance(style_meta, dict) else {}
    tone = str(meta.get("tone") or "").strip().lower()
    is_light: bool | None = None
    if tone == "light":
        is_light = True
    elif tone == "dark":
        is_light = False
    elif isinstance(meta.get("isLight"), bool):
        is_light = bool(meta["isLight"])
    else:
        bg_stops = meta.get("bgStops")
        if isinstance(bg_stops, list) and bg_stops:
            raw = str(bg_stops[0] or "").strip().lstrip("#")
            if len(raw) == 3:
                raw = "".join(ch * 2 for ch in raw)
            if len(raw) == 6:
                try:
                    r = int(raw[0:2], 16) / 255.0
                    g = int(raw[2:4], 16) / 255.0
                    b = int(raw[4:6], 16) / 255.0
                    lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
                    is_light = lum > 0.55
                except ValueError:
                    is_light = None
    if is_light is None:
        is_light = str(world_preset or "").strip().lower() == "fable"
    return is_light, ("浅色暖纸主题 (Light Paper)" if is_light else "深色暗调主题 (Dark Mode)")
