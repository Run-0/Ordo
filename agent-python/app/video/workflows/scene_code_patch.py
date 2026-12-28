from __future__ import annotations

import re
from typing import Any

from app.video.workflows.shot_recipes import CONCRETE_VISUAL_MODES
from app.video.workflows.storyboard_graph import _safe_float

_THINK_BLOCK_RE = re.compile(r"<think>[\s\S]*?</think>", re.IGNORECASE)
_SR_MARKER_RE = re.compile(r"<<<<<<<\s*SEARCH\b")
_SR_BLOCK_RE = re.compile(
    r"<<<<<<<\s*SEARCH\s*\n([\s\S]*?)\n=======\s*\n([\s\S]*?)(?:\n)?>>>>>>>\s*REPLACE",
    re.MULTILINE,
)
_INTERVAL_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:s|秒)?\s*[-–~至到]\s*(\d+(?:\.\d+)?)\s*(?:s|秒)?", re.IGNORECASE)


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
    base_samples = list(scene.get("sampleTimes") or []) or None
    duration = _safe_float(scene.get("durationSec"), 0.0)
    if duration <= 0.2 or not str(instruction or "").strip():
        return base_samples

    intervals: list[tuple[float, float]] = []
    for m in _INTERVAL_RE.finditer(str(instruction)):
        lo = max(0.05, min(duration - 0.05, _safe_float(m.group(1), 0.0)))
        hi = max(0.05, min(duration - 0.05, _safe_float(m.group(2), 0.0)))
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
    selected: list[float] = []
    for pt in [*focus_pts, *outside, *candidates]:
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
    del aspect_ratio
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
