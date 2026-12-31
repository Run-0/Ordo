from __future__ import annotations

import json
import re
from typing import Any

from app.video.workflows.shot_recipes import normalize_visual_mode

VALID_SHOT_TYPES = ("hook_title", "hero_demo", "split_compare", "data_reveal", "finale_punch")
VALID_CAMERA_MOVES = ("push_in", "pull_out", "pan_right", "steady_pulse")
VALID_DRAW_MODES = (
    "blank",
    "metric_hero",
    "cost_breakdown",
    "compare_cards",
    "trend_chart",
    "bar_rank",
    "arch_flow",
    "key_points",
    "concrete_action",
    "camera_zoom",
    "split_experiment",
    "mass_simulation",
    "curve_reveal",
)
VALID_AUDIO_MODES = ("cinema_sfx", "beat_sync", "narrated", "silent")
VALID_CONTENT_TRACKS = ("auto", "business_data", "tech_architecture", "thinking_cards")
FORBIDDEN_PPT_TERMS: tuple[str, ...] = ()
VALID_TARGET_DURATIONS = (0, 30, 60, 120, 180)
MAX_SCENES = 10

_THINK_BLOCK_RE = re.compile(r"<think>[\s\S]*?</think>", re.IGNORECASE)
_FENCED_JSON_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.IGNORECASE)


def _normalize_target_duration(val: Any) -> int:
    try:
        num = int(val or 0)
    except (TypeError, ValueError):
        return 0
    return num if num in VALID_TARGET_DURATIONS else 0


def _resolve_target_scene_plan(
    target_duration_sec: int,
    *,
    reference_text: str = "",
    facts_count: int = 0,
) -> tuple[int, int, int, str]:
    """
    Maps target duration tier (0=auto, 30, 60, 120, 180s) to (min_count, default_count, max_count, prompt_guidance).
    Each segment stays in the 15-22s golden cinema range for code reliability and cue-locked editing.
    """
    dur = _normalize_target_duration(target_duration_sec)
    if dur == 30:
        return (2, 2, 2, "目标时长约 30 秒快剪：精准拆成 2 个高密度段落（每段约 14–16 秒）。")
    if dur == 60:
        return (3, 3, 4, "目标时长约 1 分钟标准片：拆成 3–4 个节奏饱满的段落（每段约 16–20 秒）。")
    if dur == 120:
        return (6, 6, 7, "目标时长约 2 分钟详解片：拆成 6–7 个层层递进的段落（每段约 17–20 秒）。")
    if dur == 180:
        return (9, 9, 10, "目标时长约 3 分钟深度解说片：拆成 9–10 个完整递进的段落（每段约 18–20 秒）。")
    ref_len = len(str(reference_text or "").strip())
    if ref_len >= 1200 or facts_count >= 7:
        auto_default = 5
    elif ref_len >= 400 or facts_count >= 5:
        auto_default = 4
    else:
        auto_default = 3
    return (
        2,
        auto_default,
        6,
        "目标时长为自动档：请根据选题复杂度与参考资料信息量，在 2–6 个段落（约 35 秒–2 分钟，简单观点 2–3 段、常规科普 3–4 段、深度机制 5–6 段）间自主决定最合适的段数，每段约 15–22 秒。",
    )


def _normalize_content_track(val: Any) -> str:
    clean = str(val or "").strip().lower()
    return clean if clean in VALID_CONTENT_TRACKS else "auto"


def _normalize_visual_mode(val: Any) -> str:
    return normalize_visual_mode(val)


def _safe_float(val: Any, default: float) -> float:
    if val is None or isinstance(val, bool):
        return default
    if isinstance(val, (int, float)):
        return float(val)
    cleaned = str(val).strip().lower()
    cleaned = re.sub(r"(?:sec|secs|seconds|s|秒)+$", "", cleaned).strip()
    if not cleaned:
        return default
    try:
        return float(cleaned)
    except (TypeError, ValueError):
        return default


def _slice_balanced_json(text: str) -> str:
    start_idx = -1
    open_ch = ""
    for i, ch in enumerate(text):
        if ch in ("{", "["):
            start_idx = i
            open_ch = ch
            break
    if start_idx < 0:
        return text.strip()
    close_ch = "}" if open_ch == "{" else "]"
    depth = 0
    in_string = False
    escaped = False
    for i in range(start_idx, len(text)):
        ch = text[i]
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return text[start_idx : i + 1]
    return text[start_idx:].strip()


def _sanitize_llm_json(text: str) -> str:
    """Repair common LLM JSON glitches: raw newlines in strings, unescaped inner quotes, trailing commas, // comments."""
    out: list[str] = []
    in_str = False
    escaped = False
    n = len(text)
    i = 0
    while i < n:
        ch = text[i]
        if in_str:
            if escaped:
                out.append(ch)
                escaped = False
            elif ch == "\\":
                out.append(ch)
                escaped = True
            elif ch == "\n":
                out.append("\\n")
            elif ch == "\r":
                out.append("\\r")
            elif ch == "\t":
                out.append("\\t")
            elif ch == '"':
                j = i + 1
                while j < n and text[j] in " \t\r\n":
                    j += 1
                if j >= n or text[j] in ",:}]":
                    out.append('"')
                    in_str = False
                else:
                    out.append('\\"')
            else:
                out.append(ch)
        else:
            if ch == '"':
                in_str = True
                out.append(ch)
            elif ch == "/" and i + 1 < n and text[i + 1] == "/":
                while i < n and text[i] != "\n":
                    i += 1
                continue
            else:
                out.append(ch)
        i += 1
    repaired = "".join(out)
    return re.sub(r",(\s*[}\]])", r"\1", repaired)


def _format_json_parse_error(raw: str, exc: Exception) -> str:
    if isinstance(exc, json.JSONDecodeError):
        pos = getattr(exc, "pos", 0) or 0
        target = exc.doc if getattr(exc, "doc", None) else ""
        if not target:
            cleaned = _THINK_BLOCK_RE.sub("", str(raw or "")).strip()
            fence = _FENCED_JSON_RE.search(cleaned)
            target = fence.group(1).strip() if fence else cleaned
        snippet = target[max(0, pos - 40) : pos + 60].replace("\n", " ")
        return f"第 {exc.lineno} 行第 {exc.colno} 列（{exc.msg}），附近片段：{snippet}"
    return f"摘要：{str(raw or '')[:120]}"


def extract_json_object(text: str) -> Any:
    """Strips <think> blocks, extracts fenced or outermost balanced JSON, and parses it with repair fallback."""
    cleaned = _THINK_BLOCK_RE.sub("", str(text or "")).strip()
    fence = _FENCED_JSON_RE.search(cleaned)
    raw_candidate = fence.group(1).strip() if fence else cleaned
    balanced = _slice_balanced_json(raw_candidate)

    last_exc: Exception | None = None
    for candidate in (raw_candidate, balanced, _sanitize_llm_json(balanced)):
        try:
            return json.loads(candidate)
        except json.JSONDecodeError as exc:
            last_exc = exc
    assert last_exc is not None
    raise last_exc


_extract_json_object = extract_json_object


def _utf8_messages_bytes(messages: list[dict[str, str]]) -> int:
    return len(json.dumps(messages, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _fit_messages_to_byte_budget(
    system_prompt: str,
    user_payload: dict[str, Any],
    *,
    max_bytes: int = 11_200,
    extra_suffix: str = "",
) -> list[dict[str, str]]:
    """Progressively trims lower-priority payload fields so serialized messages stay <= max_bytes UTF-8."""
    data = json.loads(json.dumps(user_payload, ensure_ascii=False))
    suffix = str(extra_suffix or "")

    def _build() -> list[dict[str, str]]:
        content = json.dumps(data, ensure_ascii=False)
        if suffix:
            content = f"{content}\n\n{suffix}"
        return [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": content},
        ]

    msgs = _build()
    if _utf8_messages_bytes(msgs) <= max_bytes:
        return msgs

    if isinstance(data.get("facts"), list):
        for limit in (120, 60, 0):
            for f in data["facts"]:
                if isinstance(f, dict) and "detail" in f:
                    if limit == 0:
                        f.pop("detail", None)
                    else:
                        f["detail"] = str(f.get("detail") or "")[:limit]
            msgs = _build()
            if _utf8_messages_bytes(msgs) <= max_bytes:
                return msgs

    if isinstance(data.get("conceptMetaphors"), list):
        for why_lim, anc_lim in ((60, 60), (24, 40), (0, 32)):
            for m in data["conceptMetaphors"]:
                if isinstance(m, dict):
                    if why_lim == 0:
                        m.pop("whyItClicks", None)
                    elif "whyItClicks" in m:
                        m["whyItClicks"] = str(m.get("whyItClicks") or "")[:why_lim]
                    if "visualAnchor" in m:
                        m["visualAnchor"] = str(m.get("visualAnchor") or "")[:anc_lim]
            msgs = _build()
            if _utf8_messages_bytes(msgs) <= max_bytes:
                return msgs

    if isinstance(data.get("visualBible"), str):
        for lim in (160, 90, 0):
            data["visualBible"] = data["visualBible"][:lim]
            msgs = _build()
            if _utf8_messages_bytes(msgs) <= max_bytes:
                return msgs

    if isinstance(data.get("avoidMetaphors"), list):
        for lim in (80, 40):
            data["avoidMetaphors"] = [str(x)[:lim] for x in data["avoidMetaphors"]]
            msgs = _build()
            if _utf8_messages_bytes(msgs) <= max_bytes:
                return msgs
        while data["avoidMetaphors"]:
            data["avoidMetaphors"].pop()
            msgs = _build()
            if _utf8_messages_bytes(msgs) <= max_bytes:
                return msgs

    if isinstance(data.get("lockedMetaphors"), list):
        for why_lim, anc_lim in ((40, 60), (0, 36)):
            for m in data["lockedMetaphors"]:
                if isinstance(m, dict):
                    if why_lim == 0:
                        m.pop("whyItClicks", None)
                    elif "whyItClicks" in m:
                        m["whyItClicks"] = str(m.get("whyItClicks") or "")[:why_lim]
                    if "visualAnchor" in m:
                        m["visualAnchor"] = str(m.get("visualAnchor") or "")[:anc_lim]
            msgs = _build()
            if _utf8_messages_bytes(msgs) <= max_bytes:
                return msgs

    if isinstance(data.get("facts"), list):
        while len(data["facts"]) > 1:
            data["facts"].pop()
            msgs = _build()
            if _utf8_messages_bytes(msgs) <= max_bytes:
                return msgs
        for claim_lim in (100, 60):
            for f in data["facts"]:
                if isinstance(f, dict) and "claim" in f:
                    f["claim"] = str(f.get("claim") or "")[:claim_lim]
            msgs = _build()
            if _utf8_messages_bytes(msgs) <= max_bytes:
                return msgs

    if suffix:
        suffix = suffix[:300]
        msgs = _build()
        if _utf8_messages_bytes(msgs) <= max_bytes:
            return msgs
    if isinstance(data.get("conceptMetaphors"), list):
        while len(data["conceptMetaphors"]) > 1:
            data["conceptMetaphors"].pop()
            msgs = _build()
            if _utf8_messages_bytes(msgs) <= max_bytes:
                return msgs
    return _build()
