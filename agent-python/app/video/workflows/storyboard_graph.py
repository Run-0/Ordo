from __future__ import annotations

import asyncio
import json
import re
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from app.llm.client import AsyncLlmClient, LlmConfig, WorkflowError
from app.video.audio.bgm_catalog import compute_scene_beats, get_bgm_info
from app.video.facts.factory import create_fact_provider
from app.video.facts.rag_kb_provider import RagRetrieverFn
from app.video.styles.builtins import BUILTIN_STYLES_BY_SLUG, recommend_builtin_style_slug
from app.video.workflows.shot_recipes import (
    CONCRETE_VISUAL_MODES,
    VALID_VISUAL_MODES,
    build_concept_recipe_catalog,
    build_storyboard_recipe_enum,
    normalize_visual_mode,
)


class StoryboardState(TypedDict, total=False):
    topic: str
    knowledge_mode: str
    content_track: str
    visual_mode: str
    audio_mode: str
    aspect_ratio: str
    world_preset: str
    concept_metaphors: list[dict[str, Any]]
    skip_concepts: bool
    direction_hint: str
    current_plan: dict[str, Any] | None
    avoid_metaphors: list[str]
    locked_metaphors: list[dict[str, Any]]
    regenerate_attempt: int
    one_line_thesis: str
    aha_moment: str
    reference_text: str
    user_id: int | None
    kb_sources: list[dict[str, Any]] | None
    bgm_id: str
    bgm_bpm: int
    bgm_beat_offset_ms: int
    voice_id: str
    scene_count: int
    target_duration_sec: int
    synthesize_tts: bool
    style_name: str
    style_meta: dict[str, Any]
    recommended_style_slug: str
    llm_config: LlmConfig | None
    fact_bundle: dict[str, Any]
    visual_bible: str
    scenes: list[dict[str, Any]]
    validation_warnings: list[str]
    usage_records: list[dict[str, Any]]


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
VALID_AUDIO_MODES = ("cinema_sfx", "beat_sync", "silent")
VALID_CONTENT_TRACKS = ("auto", "business_data", "tech_architecture", "thinking_cards")
FORBIDDEN_PPT_TERMS: tuple[str, ...] = ()
VALID_TARGET_DURATIONS = (0, 30, 60, 120, 180)
MAX_SCENES = 10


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


_THINK_BLOCK_RE = re.compile(r"<think>[\s\S]*?</think>", re.IGNORECASE)
_FENCED_JSON_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.IGNORECASE)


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
        # Prefer exc.doc so snippet aligns exactly with lineno/colno/pos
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

    # 1. Trim facts[].detail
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

    # 2. Trim conceptMetaphors[].whyItClicks / visualAnchor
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

    # 3. Trim visualBible
    if isinstance(data.get("visualBible"), str):
        for lim in (160, 90, 0):
            data["visualBible"] = data["visualBible"][:lim]
            msgs = _build()
            if _utf8_messages_bytes(msgs) <= max_bytes:
                return msgs

    # 3b. Trim avoidMetaphors and optional fields in lockedMetaphors (long 9-10 scene regen)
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

    # 4. Reduce facts count (keep at least 1) and shorten claim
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

    # 5. Last resort: trim validation error suffix and excess metaphors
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


def _extract_keyword(text: str, fallback: str = "核心要点") -> str:
    clean = re.sub(r"\s+", " ", str(text or "")).strip()
    if not clean:
        return fallback
    first = re.split(r"[。！？；;\n]", clean)[0].strip()
    return first[:22] if first else fallback


def _default_shot_type(idx_zero: int, total: int) -> str:
    if idx_zero == 0:
        return "hook_title"
    if idx_zero == total - 1:
        return "finale_punch"
    cycle = ("hero_demo", "split_compare", "data_reveal")
    return cycle[(idx_zero - 1) % len(cycle)]


def _default_camera_move(idx_zero: int) -> str:
    return VALID_CAMERA_MOVES[idx_zero % len(VALID_CAMERA_MOVES)]


def _infer_world_preset(topic: str, style_name: str = "", explicit: str = "") -> str:
    if explicit in ("nocturne", "fable"):
        return explicit
    if any(k in style_name for k in ("寓言", "暖纸", "纸感", "苹果", "纯白", "薄荷", "浅绿", "清新")):
        return "fable"
    if any(k in style_name for k in ("夜曲", "暗调", "深空", "蓝图", "海报", "胶片", "黑")):
        return "nocturne"
    if any(k in topic for k in ("心理", "偏差", "行为", "实验", "人性", "认知", "社交", "习惯", "寓言", "故事", "历史", "苹果", "极简", "效率")):
        return "fable"
    return "nocturne"


def compute_cinema_sample_times(subtitles: list[dict[str, Any]], duration_sec: float) -> list[float]:
    """Computes up to 6 keyframe timestamps covering non-blank subtitle peaks & >=2.0s silent reveal gaps."""
    dur = max(2.0, _safe_float(duration_sec, 14.0))
    candidates: list[float] = []
    ordered = sorted(
        [s for s in (subtitles or []) if isinstance(s, dict)],
        key=lambda x: _safe_float(x.get("startSec"), 0.0),
    )
    prev_end = 0.0
    for sub in ordered:
        start = max(0.0, _safe_float(sub.get("startSec"), 0.0))
        end = min(dur, _safe_float(sub.get("endSec"), start + 3.0))
        if start - prev_end >= 2.0:
            # Silent visual reveal gap midpoint
            candidates.append(round(prev_end + (start - prev_end) * 0.5, 2))
        if sub.get("mode") != "center_blank" and sub.get("drawMode") != "blank":
            candidates.append(round(start + (end - start) * 0.65, 2))
        elif not candidates:
            candidates.append(round(start + (end - start) * 0.55, 2))
        prev_end = max(prev_end, end)

    if dur - prev_end >= 2.0:
        candidates.append(round(prev_end + (dur - prev_end) * 0.5, 2))

    # Deduplicate close timestamps (< 0.45s apart) and clamp inside [0.15, dur - 0.15]
    dedup: list[float] = []
    for ts in sorted(candidates):
        clamped = round(max(0.15, min(dur - 0.15, ts)), 2)
        if not dedup or abs(clamped - dedup[-1]) >= 0.45:
            dedup.append(clamped)

    # Pad evenly to 6 timestamps if fewer than 6
    if len(dedup) < 6:
        fallback_fracs = (0.12, 0.28, 0.45, 0.62, 0.78, 0.92)
        for frac in fallback_fracs:
            if len(dedup) >= 6:
                break
            cand = round(max(0.15, min(dur - 0.15, dur * frac)), 2)
            if all(abs(cand - x) >= 0.35 for x in dedup):
                dedup.append(cand)
        dedup.sort()

    if len(dedup) > 6:
        # Pick 6 evenly spaced indices from candidates
        step = (len(dedup) - 1) / 5.0
        dedup = [dedup[round(i * step)] for i in range(6)]

    return dedup[:6]


def validate_cinema_storyboard(segments: list[dict[str, Any]]) -> list[str]:
    """Deterministic static gate ensuring continuous motion-graphics segments with enough pacing."""
    errors: list[str] = []
    if not segments:
        return ["未产出任何连续信息动效段落"]
    for idx, seg in enumerate(segments, start=1):
        subs = seg.get("subtitles") or []
        dur = _safe_float(seg.get("durationSec"), 0.0)
        if not isinstance(subs, list) or len(subs) < 2:
            errors.append(f"第 {idx} 段字幕句数不足（须 >= 2 句连续演进）")
        if dur < 10.0:
            errors.append(f"第 {idx} 段时长过短（{dur:.1f}s < 10s），禁止 3-4 秒硬切")
    return errors


_CONCEPT_CREATIVE_LENSES: tuple[tuple[str, str], ...] = (
    ("反常识实验推演流", "从违背直觉的现场异象切入，通过动态物理模拟或对照实验层层剥开底层机制"),
    ("微观因果放大流", "把看不见的微小触发点放大成连锁反应，让观众亲眼看见细微变化如何跨过临界点"),
    ("时空对比与演进流", "拉开时间或空间尺度做前后对照，用运动轨迹、波形或状态迁移揭示变化本质"),
    ("视角翻转与本质收束流", "先呈现大众习以为常的表象，再切换高维视角完成认知反转与克制而有余韵的收尾"),
)


def _normalize_current_plan(raw_plan: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(raw_plan, dict):
        return None
    raw_cards = raw_plan.get("conceptMetaphors")
    cards: list[dict[str, Any]] = []
    if isinstance(raw_cards, list):
        for item in raw_cards[:MAX_SCENES]:
            if not isinstance(item, dict):
                continue
            concept = str(item.get("concept") or "").strip()[:40]
            everyday = str(item.get("everydayMetaphor") or "").strip()[:60]
            if not concept and not everyday:
                continue
            entry: dict[str, Any] = {
                "concept": concept,
                "everydayMetaphor": everyday,
                "visualAnchor": str(item.get("visualAnchor") or "").strip()[:100],
                "whyItClicks": str(item.get("whyItClicks") or "").strip()[:120],
                "locked": bool(item.get("locked")),
            }
            vmode = str(item.get("visualMode") or "").strip().lower()
            if vmode in CONCRETE_VISUAL_MODES:
                entry["visualMode"] = vmode
            cards.append(entry)
    if not cards:
        return None
    out: dict[str, Any] = {"conceptMetaphors": cards}
    thesis = str(raw_plan.get("oneLineThesis") or "").strip()[:60]
    aha = str(raw_plan.get("ahaMoment") or "").strip()[:140]
    bible = str(raw_plan.get("visualBible") or "").strip()[:300]
    if thesis:
        out["oneLineThesis"] = thesis
    if aha:
        out["ahaMoment"] = aha
    if bible:
        out["visualBible"] = bible
    return out


def _normalize_locked_metaphors(raw_locked: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in (raw_locked or [])[:MAX_SCENES]:
        if not isinstance(item, dict):
            continue
        concept = str(item.get("concept") or "").strip()[:40]
        everyday = str(item.get("everydayMetaphor") or "").strip()[:60]
        anchor = str(item.get("visualAnchor") or "").strip()[:100]
        why = str(item.get("whyItClicks") or "").strip()[:120]
        vmode = str(item.get("visualMode") or "").strip().lower()
        if not concept and not everyday:
            continue
        entry: dict[str, Any] = {
            "concept": concept,
            "everydayMetaphor": everyday,
            "visualAnchor": anchor,
            "whyItClicks": why,
            "locked": True,
        }
        if vmode in CONCRETE_VISUAL_MODES:
            entry["visualMode"] = vmode
        out.append(entry)
    return out


def _merge_locked_metaphors(
    locked: list[dict[str, Any]],
    generated: list[dict[str, Any]],
    *,
    limit: int = MAX_SCENES,
) -> list[dict[str, Any]]:
    if not locked:
        return generated[:limit]
    merged: list[dict[str, Any]] = [dict(x) for x in locked[:limit]]
    seen_keys = {
        (str(x.get("concept") or "").strip().lower(), str(x.get("everydayMetaphor") or "").strip().lower())
        for x in merged
    }
    seen_concepts = {str(x.get("concept") or "").strip().lower() for x in merged if str(x.get("concept") or "").strip()}
    for item in generated:
        if len(merged) >= limit:
            break
        c_key = str(item.get("concept") or "").strip().lower()
        m_key = str(item.get("everydayMetaphor") or "").strip().lower()
        if (c_key, m_key) in seen_keys or (c_key and c_key in seen_concepts):
            continue
        merged.append({**item, "locked": False})
        seen_keys.add((c_key, m_key))
        if c_key:
            seen_concepts.add(c_key)
    return merged


def _build_deterministic_concepts(
    *,
    topic: str,
    facts: list[dict[str, Any]],
    style_name: str = "",
    explicit_preset: str = "",
    content_track: str = "auto",
    visual_mode: str = "auto",
    regenerate_attempt: int = 0,
    locked_metaphors: list[dict[str, Any]] | None = None,
    direction_hint: str = "",
    target_duration_sec: int = 0,
    reference_text: str = "",
) -> dict[str, Any]:
    track = _normalize_content_track(content_track)
    rec_slug = recommend_builtin_style_slug(topic, direction_hint)
    rec_style = BUILTIN_STYLES_BY_SLUG.get(rec_slug) or {}
    rec_tone = str((rec_style.get("meta") or {}).get("tone") or "dark").lower()
    inferred_from_style = "fable" if rec_tone == "light" else "nocturne"
    preset = (
        explicit_preset
        if explicit_preset in ("nocturne", "fable")
        else (_infer_world_preset(topic, style_name=style_name) if style_name else inferred_from_style)
    )
    locked_norm = _normalize_locked_metaphors(locked_metaphors)
    metaphors: list[dict[str, Any]] = []
    topic_blob = f"{topic} {direction_hint}".lower()
    eff_track = track
    if track == "auto":
        if any(k in topic_blob for k in ("redis", "架构", "算法", "源码", "协议", "数据库", "原理", "并发", "芯片")):
            eff_track = "tech_architecture"
        elif any(k in topic_blob for k in ("咖啡", "9.9", "赚钱", "营收", "成本", "毛利", "商业", "市场", "定价")):
            eff_track = "business_data"
        else:
            eff_track = "auto"

    if eff_track == "tech_architecture":
        sample_objects = (
            ("请求链路与分层架构图", "客户端 → 网关 → 缓存 → 数据库 4 节点动态脉冲流动", "数据包流向与瓶颈位置一眼看清"),
            ("双方案性能对比卡", "传统同步方案 vs 优化并发方案延迟与吞吐指标", "数量级差异比纯文字讲解直观十倍"),
            ("负载与延迟趋势图", "并发 QPS 攀升时 P99 延迟双折线拐点标注", "精准揭示临界阈值与优化收益"),
        )
        thesis = f"{topic[:24]}：看懂核心链路与瓶颈拐点"
        aha = "动态数据包穿过架构节点后，优化曲线在高并发区平稳贴地"
    elif eff_track == "thinking_cards":
        sample_objects = (
            ("核心论点大字开篇", "居中高对比度标题 + 关键问题留白定格", "先抓住注意力，再展开结构化框架"),
            ("三步方法论要点清单", "编号徽章 + 粗体原则 + 一句话行动说明", "信息密度高、记忆成本低，方便截屏收藏"),
            ("常见误区 vs 正确做法", "双栏对照卡片突出关键认知差异", "一眼分清低效习惯与高杠杆动作"),
        )
        thesis = f"{topic[:24]}：拆成 3 个可直接照做的框架"
        aha = "从模糊直觉切换到清晰编号清单，结论简洁有力"
    elif eff_track == "auto":
        sample_objects = (
            ("全屏反常识大字钩子", "巨型标题逐词放大撞击 + 核心关键词高亮定格（零卡片框）", "开场 3 秒制造强烈反差，立刻抓住注意力", "kinetic_typo"),
            ("全屏动态现象仿真舞台", "无边框全屏 SVG/Canvas 演进真实运动、传播或因果机制 + 镜头推拉", "演出来给观众看，而不是写 4 个文字盒子让人读", "simulation_stage"),
            ("系统拓扑与数据流拆解", "分层节点与发光脉冲沿路径流动，高亮关键瓶颈与放大链路", "把看不见的内部流转变成一眼看清的动态链路", "architecture_flow"),
            ("左右对照 / AB 实验", "全屏中轴对比旧思路与新机制的关键指标差值", "正面对比立刻放大反差感与说服力", "split_comparison"),
            ("时间长河与演进节点", "横向时间轴跟拍关键转折点与阶段跃迁", "按演进顺序把因果连成一条清晰时间线", "timeline_journey"),
            ("手绘白板机制收束", "手绘抖动线条、箭头与荧光笔划重点，一步步把底层逻辑画透", "把复杂规律沉淀成一眼记住的视觉草图", "whiteboard_sketch"),
        )
        thesis = f"{topic[:24]}：从直觉现象演透底层机制"
        aha = "跳过枯燥文字卡片，用连续动态舞台直观演透核心反转"
    else:
        is_coffee = any(k in topic for k in ("咖啡", "9.9", "饮品", "奶茶"))
        if is_coffee:
            sample_objects = (
                ("单杯成本拆解瀑布条", "¥9.9 售价拆分：咖啡豆 ¥1.8 / 牛奶糖浆 ¥2.1 / 杯材 ¥0.9 / 房租人工 ¥3.5 / 营销 ¥1.2 / 净利 ¥0.4（行业测算示意）", "观众一眼看到单杯毛利极薄，悬念立刻拉满"),
                ("传统堂食 vs 快取模型", "双栏 KPI 对比卡：门店面积 120㎡ vs 28㎡、日销 180 杯 vs 560 杯、人效翻倍（行业测算示意）", "把「靠什么赚钱」从玄学变成清晰的效率账"),
                ("规模摊薄与复购曲线", "双折线趋势图：日销从 150 杯爬坡到 600 杯，单杯固定成本从 ¥5.2 骤降至 ¥1.7（行业测算示意）", "在盈亏拐点标注上揭晓真正的赚钱杠杆"),
            )
            thesis = "9.9 元不是靠单杯赚暴利，而是靠周转摊薄固定成本"
            aha = "单杯成本随日销破 350 杯陡然下行，规模杠杆瞬间浮现"
        else:
            sample_objects = (
                ("核心账本与瀑布拆解条", "单笔售价/总盘子拆分关键成本项与留存净利（行业测算示意）", "大数字滚动叠加分段占比条，一眼看清钱花在哪里"),
                ("双模式 KPI 对比卡", "传统高成本路径 vs 新模型高周转路径核心指标对照", "左右并排直接量化效率差距与盈亏逻辑"),
                ("规模与趋势拐点折线图", "关键变量爬坡后的边际成本下降与复购增长曲线", "用可视化拐点揭示真正决定胜负的核心变量"),
            )
            thesis = f"{topic[:24]}：算清成本结构与核心杠杆"
            aha = "成本拆解条与规模趋势曲线同时揭晓盈亏反转点"

    _, default_cnt, max_cnt, _ = _resolve_target_scene_plan(
        target_duration_sec,
        reference_text=reference_text,
        facts_count=len(facts),
    )
    desired_cnt = max(1, min(MAX_SCENES, max(default_cnt, len(locked_norm))))

    req_vmode = _normalize_visual_mode(visual_mode)
    if eff_track == "business_data" and any(k in topic for k in ("咖啡", "9.9", "饮品", "奶茶")) and desired_cnt <= 3:
        concepts_seed = ["单杯到底赚多少钱？", "快取模型改写了什么？", "规模拐点与复购护城河"][:desired_cnt]
        coffee_modes = ("editorial_infographic", "split_comparison", "editorial_infographic")
        for i, c_title in enumerate(concepts_seed):
            obj_name, anchor, why = sample_objects[i % len(sample_objects)]
            metaphors.append({
                "concept": c_title,
                "everydayMetaphor": obj_name,
                "visualAnchor": anchor,
                "whyItClicks": why,
                "visualMode": req_vmode if req_vmode in CONCRETE_VISUAL_MODES else coffee_modes[i % len(coffee_modes)],
                "locked": False,
            })
    else:
        fallback_titles = [
            topic,
            "核心触发机制",
            "关键变量拆解",
            "真实案例对照",
            "反常识反转点",
            "系统放大效应",
            "边界条件与误区",
            "实战落地路径",
            "长期复利演进",
            "核心结论收束",
        ]
        src_facts: list[dict[str, Any]] = []
        for i in range(desired_cnt):
            if i < len(facts) and isinstance(facts[i], dict) and str(facts[i].get("claim") or "").strip():
                src_facts.append(facts[i])
            else:
                src_facts.append({"claim": fallback_titles[i % len(fallback_titles)]})
        for i, f in enumerate(src_facts):
            tup = sample_objects[i % len(sample_objects)]
            obj_name, anchor, why = tup[0], tup[1], tup[2]
            seg_vmode = (
                req_vmode
                if req_vmode in CONCRETE_VISUAL_MODES
                else (tup[3] if len(tup) > 3 else ("architecture_flow" if eff_track == "tech_architecture" else "editorial_infographic"))
            )
            metaphors.append({
                "concept": _extract_keyword(str(f.get("claim") or f"核心段落 {i + 1}"), f"核心段落 {i + 1}"),
                "everydayMetaphor": obj_name,
                "visualAnchor": anchor,
                "whyItClicks": why,
                "visualMode": seg_vmode,
                "locked": False,
            })

    merged_metaphors = _merge_locked_metaphors(locked_norm, metaphors, limit=desired_cnt)
    hint_tag = f"（方向：{direction_hint.strip()[:28]}）" if direction_hint.strip() else ""
    track_label = {
        "auto": "按段自动配版",
        "business_data": "商业与数据对比",
        "tech_architecture": "技术与原理拆解",
        "thinking_cards": "思维模型与干货",
    }.get(track, "按段自动配版")
    display_style = style_name or str(rec_style.get("name") or ("经济学人暖纸" if preset == "fable" else "深空金融终端"))
    return {
        "worldPreset": preset,
        "recommendedStyleSlug": rec_slug,
        "oneLineThesis": thesis,
        "ahaMoment": aha,
        "visualBible": (
            f"采用{display_style} · {track_label}{hint_tag}。"
            "按每段内容自由匹配最合适的图表、流程图、对比卡或大字排印，单屏聚焦 1 个核心视觉模块，保持大留白呼吸感。"
        ),
        "conceptMetaphors": merged_metaphors,
    }


def _build_deterministic_cinema_segments(
    *,
    topic: str,
    facts: list[dict[str, Any]],
    concept_metaphors: list[dict[str, Any]],
    scene_count: int = 3,
    knowledge_mode: str = "NONE",
    content_track: str = "business_data",
    visual_mode: str = "auto",
) -> list[dict[str, Any]]:
    track = _normalize_content_track(content_track)
    req_vmode = _normalize_visual_mode(visual_mode)
    target = max(1, min(MAX_SCENES, scene_count or 3))
    verify_tag = "知识库证据已关联" if knowledge_mode == "KB" else "行业测算示意"
    is_coffee = any(k in topic for k in ("咖啡", "9.9", "饮品", "奶茶"))

    if track == "business_data" and is_coffee:
        presets = [
            (
                "单杯成本拆解",
                "editorial_infographic",
                "大数字滚动展示 ¥9.9 售价与 ¥0.4 净利，下方横向瀑布条依次展开各项成本",
                [
                    {"index": 1, "startSec": 0.2, "endSec": 3.0, "text": "一杯卖 9.9 元的咖啡，到底能不能赚钱？", "mode": "center_blank", "drawMode": "blank", "subject": "极简大字开篇", "verb": "居中标题轻柔浮现并留出停顿", "camera": "微呼吸", "sfxHint": "silent"},
                    {"index": 2, "startSec": 3.4, "endSec": 7.6, "text": "先看单杯账本，光原料和杯材就接近五元。", "mode": "bottom", "drawMode": "metric_hero", "subject": "大数字卡与成本拆解条", "verb": "¥9.9 与 ¥0.4 大数字滚动落定，原料成本段依次展开", "camera": "平滑微推进 1.0x→1.03x", "sfxHint": "click"},
                    {"index": 3, "startSec": 8.0, "endSec": 12.2, "text": "再摊上房租人工和营销，单杯净利薄如纸片。", "mode": "bottom", "drawMode": "cost_breakdown", "subject": "横向成本拆解瀑布条", "verb": "房租人工与营销占比柱条高亮展开，净利段以琥珀金标出", "camera": "稳态定格", "sfxHint": "whoosh"},
                    {"index": 4, "startSec": 14.4, "endSec": 17.6, "text": "只算这一杯，几乎是在贴着成本线奔跑。", "mode": "bottom", "drawMode": "cost_breakdown", "subject": "单杯账本收束", "verb": "经过 2.2s 无字幕看图空档，关键数字与角标定格", "camera": "稳态收束", "sfxHint": "reveal"},
                ],
                18.2,
            ),
            (
                "传统店 vs 快取模型",
                "split_comparison",
                "双栏 KPI 对比卡片并排展示传统堂食店与 9.9 快取模型效率差",
                [
                    {"index": 1, "startSec": 0.3, "endSec": 4.1, "text": "既然单杯这么薄，它靠什么活下来？", "mode": "bottom", "drawMode": "compare_cards", "subject": "传统堂食店卡片", "verb": "左侧传统店卡片滑入并展示大面积高房租指标", "camera": "微推进", "sfxHint": "whoosh"},
                    {"index": 2, "startSec": 4.5, "endSec": 8.8, "text": "答案是砍掉座位面积，把出杯效率翻三倍。", "mode": "bottom", "drawMode": "compare_cards", "subject": "9.9 快取模型卡片", "verb": "右侧高亮对比卡与中央 VS 徽章弹性入场", "camera": "稳态对焦", "sfxHint": "click"},
                    {"index": 3, "startSec": 11.2, "endSec": 14.8, "text": "同一块商圈，卖的不是空间，而是周转速度。", "mode": "bottom", "drawMode": "compare_cards", "subject": "双栏效率差值", "verb": "两侧核心指标完成对照并定格留白", "camera": "稳态收束", "sfxHint": "reveal"},
                ],
                15.4,
            ),
            (
                "规模拐点与复购曲线",
                "editorial_infographic",
                "双折线趋势图展示日销杯数爬坡时单杯固定成本骤降并标注盈亏拐点",
                [
                    {"index": 1, "startSec": 0.3, "endSec": 4.2, "text": "真正的反转，发生在单店日销冲破 350 杯之后。", "mode": "bottom", "drawMode": "trend_chart", "subject": "单杯固定成本折线图", "verb": "折线随日销 150→600 杯平滑向下显影", "camera": "微推进", "sfxHint": "riser"},
                    {"index": 2, "startSec": 4.6, "endSec": 8.8, "text": "房租和人工不变，多卖的每一杯都在摊薄成本。", "mode": "bottom", "drawMode": "trend_chart", "subject": "盈亏平衡拐点气泡", "verb": "拐点标注气泡弹出并高亮末端成本值", "camera": "稳态", "sfxHint": "reveal"},
                    {"index": 3, "startSec": 11.2, "endSec": 14.4, "text": "低价引流是入口，高频复购和规模才是利润引擎。", "mode": "center_blank", "drawMode": "blank", "subject": "收尾核心结论", "verb": "图表柔和隐去，居中结论句定格", "camera": "静止收束", "sfxHint": "bass_drop"},
                ],
                15.0,
            ),
        ]
        segments: list[dict[str, Any]] = []
        for idx in range(target):
            title, dmode, intent, subs, dur = presets[idx % len(presets)]
            m_vmode = (
                str(concept_metaphors[idx].get("visualMode") or "").strip().lower()
                if idx < len(concept_metaphors) and isinstance(concept_metaphors[idx], dict)
                else ""
            )
            eff_mode = (
                req_vmode if req_vmode in CONCRETE_VISUAL_MODES
                else (m_vmode if m_vmode in CONCRETE_VISUAL_MODES else dmode)
            )
            segments.append({
                "sceneOrder": idx + 1,
                "shotType": _default_shot_type(idx, target),
                "cameraMove": "steady_pulse",
                "drawMode": eff_mode,
                "visualMode": eff_mode,
                "stepTag": f"PART {idx + 1:02d}",
                "badge": f"第 {idx + 1} 段 · 数据拆解",
                "keyword": title,
                "narration": " ".join(s["text"] for s in subs if s.get("text"))[:120],
                "visualIntent": intent,
                "transitionHint": "段首尾 0.35s 柔和淡入淡出",
                "durationSec": dur,
                "subtitles": subs,
                "sampleTimes": compute_cinema_sample_times(subs, dur),
                "evidenceIds": [],
                "citation": "",
                "factVerificationTag": verify_tag,
                "beatCount": max(8, int(round(dur * 2))),
            })
        return segments

    segments = []
    for idx in range(target):
        fact = facts[min(idx, len(facts) - 1)] if facts else {}
        metaphor = concept_metaphors[min(idx, len(concept_metaphors) - 1)] if concept_metaphors else {
            "concept": topic[:16],
            "everydayMetaphor": "核心数据拆解模块",
            "visualAnchor": "大数字滚动与趋势折线",
        }
        claim = str(fact.get("claim") or f"{topic}的核心拆解").strip()
        obj = str(metaphor.get("everydayMetaphor") or "信息动效模块")
        anchor = str(metaphor.get("visualAnchor") or obj)

        if idx == 0:
            default_mode = "cost_breakdown" if track == "business_data" else ("arch_flow" if track == "tech_architecture" else "key_points")
            subs = [
                {"index": 1, "startSec": 0.2, "endSec": 3.0, "text": f"看懂{topic[:14]}，先拆开最关键的那笔账。", "mode": "center_blank", "drawMode": "blank", "subject": "大字开篇", "verb": "居中标题轻柔浮现并留出停顿", "camera": "微呼吸", "sfxHint": "silent"},
                {"index": 2, "startSec": 3.5, "endSec": 7.5, "text": f"先用{obj[:12]}看清整体盘面。", "mode": "bottom", "drawMode": "metric_hero", "subject": obj, "verb": f"{anchor}以大数字和主模块展开", "camera": "微推进", "sfxHint": "click"},
                {"index": 3, "startSec": 7.9, "endSec": 11.8, "text": claim[:20] if len(claim) >= 8 else "关键占比决定最终结果走向。", "mode": "bottom", "drawMode": default_mode, "subject": obj, "verb": "子项依次展开并高亮核心项", "camera": "稳态", "sfxHint": "whoosh"},
                {"index": 4, "startSec": 14.2, "endSec": 17.4, "text": "表象数字之下，结构才是关键。", "mode": "bottom", "drawMode": default_mode, "subject": obj, "verb": "经过无字幕留白后定格收束", "camera": "稳态收束", "sfxHint": "reveal"},
            ]
            dur = 18.0
        elif idx == target - 1:
            subs = [
                {"index": 1, "startSec": 0.3, "endSec": 4.2, "text": f"把{obj[:10]}拉长时间维度看变化。", "mode": "bottom", "drawMode": "trend_chart", "subject": "趋势折线图", "verb": "双曲线平滑显影展开", "camera": "微推进", "sfxHint": "riser"},
                {"index": 2, "startSec": 4.6, "endSec": 8.6, "text": claim[:20] if len(claim) >= 8 else "越过临界点后效率加速释放。", "mode": "bottom", "drawMode": "trend_chart", "subject": "关键拐点标注", "verb": "拐点气泡高亮弹出", "camera": "稳态", "sfxHint": "reveal"},
                {"index": 3, "startSec": 11.2, "endSec": 14.4, "text": f"记住{topic[:12]}背后这一个核心杠杆。", "mode": "center_blank", "drawMode": "blank", "subject": "收尾结论", "verb": "图表淡出，居中结论句定格", "camera": "静止收束", "sfxHint": "bass_drop"},
            ]
            dur = 15.0
        else:
            subs = [
                {"index": 1, "startSec": 0.3, "endSec": 4.2, "text": "把两种常见做法摆在一起直接比。", "mode": "bottom", "drawMode": "compare_cards", "subject": "双栏对比卡片", "verb": "左侧基准卡滑入", "camera": "居中稳态", "sfxHint": "whoosh"},
                {"index": 2, "startSec": 4.6, "endSec": 8.8, "text": claim[:20] if len(claim) >= 8 else "效率差往往不在努力，而在结构设计。", "mode": "bottom", "drawMode": "compare_cards", "subject": "对比差值高亮", "verb": "右侧高亮卡与 VS 徽章弹出", "camera": "微推进", "sfxHint": "click"},
                {"index": 3, "startSec": 11.4, "endSec": 14.8, "text": "关键指标差出一个量级。", "mode": "bottom", "drawMode": "compare_cards", "subject": "KPI 指标收束", "verb": "数值与角标清晰定格", "camera": "稳态", "sfxHint": "reveal"},
            ]
            dur = 15.4

        sample_times = compute_cinema_sample_times(subs, dur)
        raw_cite = str(fact.get("citation") or "").strip()[:32]
        if raw_cite == verify_tag:
            raw_cite = ""
        m_vmode = str(metaphor.get("visualMode") or "").strip().lower()
        fallback_recipe = "architecture_flow" if track == "tech_architecture" else "editorial_infographic"
        seg_recipe = (
            req_vmode if req_vmode in CONCRETE_VISUAL_MODES
            else (m_vmode if m_vmode in CONCRETE_VISUAL_MODES else fallback_recipe)
        )
        segments.append({
            "sceneOrder": idx + 1,
            "shotType": _default_shot_type(idx, target),
            "cameraMove": "steady_pulse",
            "drawMode": seg_recipe,
            "visualMode": seg_recipe,
            "stepTag": f"PART {idx + 1:02d}",
            "badge": f"第 {idx + 1} 段 · 信息动效",
            "keyword": str(metaphor.get("concept") or f"段落 {idx + 1}")[:24],
            "narration": " ".join(s["text"] for s in subs if s.get("text"))[:120],
            "visualIntent": f"信息模块：{obj}（{anchor}），连续动效演绎 {len(subs)} 句字幕",
            "transitionHint": "段首尾 0.35s 柔和淡入淡出",
            "durationSec": dur,
            "subtitles": subs,
            "sampleTimes": sample_times,
            "evidenceIds": list(fact.get("evidenceIds") or []),
            "citation": raw_cite,
            "factVerificationTag": verify_tag,
            "beatCount": max(8, int(round(dur * 2))),
        })
    return segments


def _run_layer0_facts(state: StoryboardState, rag_retriever: RagRetrieverFn | None = None) -> dict[str, Any]:
    provider = create_fact_provider(state.get("knowledge_mode"), rag_retriever=rag_retriever)
    ctx: dict[str, Any] = {
        "referenceText": state.get("reference_text") or "",
        "userId": state.get("user_id"),
    }
    if state.get("kb_sources") is not None:
        ctx["kbSources"] = state["kb_sources"]
    bundle = provider.build_facts(state.get("topic") or "", ctx)
    if state.get("knowledge_mode") == "KB" and not bundle.facts:
        raise WorkflowError(
            "当前工作区知识库无可用资料或未命中相关证据，请先上传资料或改选「独立创作」模式。",
            status_code=422,
            code="EMPTY_KNOWLEDGE_BASE",
            details={"warnings": list(bundle.warnings)},
        )
    return bundle.to_dict()


def _run_layer1a_concepts(state: StoryboardState) -> StoryboardState:
    bundle = state["fact_bundle"]
    facts = bundle.get("facts") or []
    topic = str(state.get("topic") or "未命名选题")
    style_name = str(state.get("style_name") or "").strip()
    explicit_preset = str(state.get("world_preset") or "").strip().lower()
    direction_hint = str(state.get("direction_hint") or "").strip()[:300]
    current_plan = _normalize_current_plan(state.get("current_plan"))
    avoid_metaphors = [str(x).strip()[:160] for x in (state.get("avoid_metaphors") or []) if str(x or "").strip()][:16]
    locked_metaphors = _normalize_locked_metaphors(state.get("locked_metaphors"))
    regenerate_attempt = max(0, int(state.get("regenerate_attempt") or 0))
    is_refining_current = bool(current_plan and direction_hint)
    is_regenerate = regenerate_attempt >= 1 or bool(avoid_metaphors) or bool(direction_hint) or bool(locked_metaphors) or is_refining_current
    llm_config = state.get("llm_config")
    usage_records = list(state.get("usage_records") or [])

    track = _normalize_content_track(state.get("content_track"))
    vmode = _normalize_visual_mode(state.get("visual_mode"))
    target_duration_sec = _normalize_target_duration(state.get("target_duration_sec"))
    min_cnt, default_cnt, max_cnt, duration_guidance = _resolve_target_scene_plan(
        target_duration_sec,
        reference_text=str(state.get("reference_text") or ""),
        facts_count=len(facts),
    )
    if llm_config is None:
        det = _build_deterministic_concepts(
            topic=topic,
            facts=facts,
            style_name=style_name,
            explicit_preset=explicit_preset,
            content_track=track,
            visual_mode=vmode,
            regenerate_attempt=regenerate_attempt,
            locked_metaphors=locked_metaphors,
            direction_hint=direction_hint,
            target_duration_sec=target_duration_sec,
            reference_text=str(state.get("reference_text") or ""),
        )
        if vmode in CONCRETE_VISUAL_MODES:
            for item in det.get("conceptMetaphors") or []:
                item["visualMode"] = vmode
        return {
            "world_preset": det["worldPreset"],
            "recommended_style_slug": det.get("recommendedStyleSlug", ""),
            "one_line_thesis": det["oneLineThesis"],
            "aha_moment": det["ahaMoment"],
            "visual_bible": det["visualBible"],
            "concept_metaphors": det["conceptMetaphors"],
            "usage_records": usage_records,
        }

    regen_rules = ""
    creative_lens_block = ""
    if is_refining_current:
        regen_rules = (
            "\n\n【按用户想法改写主线规则】\n"
            "- 用户希望在当前方案（`currentPlan`）的基础上，按照 `directionHint` 调整整条视频的主线走向与段落拆解。\n"
            "- `directionHint` 是最高优先级指令：请保留或顺势微调与新方向契合的前半段/核心机制，并按新方向自然重排转折、铺垫与结尾升华（允许在目标时长范围内增减段数）。\n"
            "- 同步更新 `oneLineThesis`、`ahaMoment` 与 `visualBible`，确保全片基调与新结局衔接顺畅、不割裂。\n"
            "- 若提供了 `lockedMetaphors`，必须原样保留这些已锁定卡片，并围绕它们衔接和重写未锁定段落。"
        )
    elif is_regenerate:
        if not direction_hint:
            lens_name, lens_desc = _CONCEPT_CREATIVE_LENSES[(max(1, regenerate_attempt) - 1) % len(_CONCEPT_CREATIVE_LENSES)]
            creative_lens_block = f"本轮策划视角（第 {max(1, regenerate_attempt)} 次换切角）：【{lens_name}】——{lens_desc}。"
        regen_rules = (
            "\n\n【重新规划防重复铁律】\n"
            "- 用户正在点击「重新规划」寻找全新的论点拆解与视觉结构。\n"
            "- 严禁复述 `avoidMetaphors` 里已否决的结构或文案，请换一个更锐利的分析切角。\n"
            "- 若提供了 `directionHint`，必须将其视为最高优先级规划方向。\n"
            "- 若提供了 `lockedMetaphors`，必须原样保留这些已锁定卡片，并围绕它们补全其余未锁定模块。"
        )

    track_guidance = {
        "auto": (
            "采用【按段自由配版（Content-Aware Layout）】原则：不把整条视频锁死在单一题材模板里。"
            "请按每段内容本身最容易让人秒懂的方式，逐段自由组合视觉模块——例如第 1 段用大字钩子/核心指标，"
            "第 2 段用流程图/因果机制或时间轴，第 3 段用双栏对比卡/瀑布拆解条/折线图，第 4 段用要点收束清单。"
            "若用户提供了 directionHint，则顺着该表达倾向组织切角。"
        ),
        "business_data": "偏商业与数据拆解倾向：可灵活组合大数字滚动、成本/占比瀑布条、双栏对比卡、趋势折线图与结论清单（不强求每段都用同一种图表）。无财报时可做合理测算并注明「行业测算示意」。",
        "tech_architecture": "偏技术与原理拆解倾向：可灵活组合分层架构与流动数据包、状态切换对照、延迟/吞吐曲线与要点总结。",
        "thinking_cards": "偏思维框架与观点干货倾向：可灵活组合高冲击大字开篇、编号步骤清单、误区 vs 正确双栏对照与金句收束。",
    }[track]

    style_slug_choices = (
        "ordo-swiss-cinema（深空金融终端：商业/数据/发布会） | "
        "ordo-paper-explainer（经济学人暖纸：人文/经济/认知） | "
        "ordo-data-brief（工程蓝图暗格：技术/代码/系统架构） | "
        "ordo-apple-light（极简苹果纯白：产品/数码/极简评测） | "
        "ordo-editorial-poster（高对比杂志海报：锐利观点/反常识反转） | "
        "ordo-warm-film（复古胶片纪实：历史/人物/故事叙事） | "
        "ordo-fresh-studio（清爽薄荷浅绿：效率/学习/轻盈干货）"
    )

    vmode_lock_rule = (
        f"用户已指定全片统一镜头配方为【{vmode}】，所有段落的 visualMode 必须严格设为 \"{vmode}\"。"
        if vmode in CONCRETE_VISUAL_MODES
        else f"用户选择了「AI 按段自动混搭」：请根据每段内容性质，从下方 {len(CONCRETE_VISUAL_MODES)} 张非卡片镜头配方卡中挑选最贴题、最直观的 visualMode，且相邻段落尽量切换不同配方，绝不整片都做成同一种卡片。"
    )
    recipe_catalog_text = build_concept_recipe_catalog()
    recipe_enum_text = build_storyboard_recipe_enum()

    system_prompt = (
        "你是 16:9 电影感知识短片（对标 3Blue1Brown / Kurzgesagt 极简几何 / Vox / Apple 广告 / lemo-opuscar）的总导演与视觉策划。\n"
        f"{vmode_lock_rule}\n"
        "【反卡片铁律（Show, Don't Tell）】\n"
        "- 严禁把科普、物理、交通、原理或故事拆成「3–4 个并排空心文字卡片盒子」来糊弄观众！\n"
        "- 讲现象和原理必须把真实过程「演出来」（例如幽灵堵车就画一条公路上十几辆运动的俯视小车和向后扩散的红色刹车波；系统拥堵就画密密麻麻奔涌的脉冲数据包撞向瓶颈），而不是放 4 个写满说明字的方框！\n\n"
        f"{recipe_catalog_text}\n\n"
        "请根据选题与事实包，输出严格 JSON：\n"
        "{\n"
        "  \"worldPreset\": \"nocturne\" | \"fable\",\n"
        "  \"recommendedStyleSlug\": \"从下方 7 个风格标识中挑选最贴合本选题的 1 个\",\n"
        "  \"oneLineThesis\": \"一句话核心论点（<=28字）\",\n"
        "  \"ahaMoment\": \"全片最让人恍然大悟的视觉反转或结构结论是什么\",\n"
        "  \"visualBible\": \"全片统一的视觉舞台语言、镜头节奏与数据口径（80-150字）\",\n"
        "  \"conceptMetaphors\": [\n"
        "    {\n"
        "      \"concept\": \"本段核心论点标题\",\n"
        f"      \"visualMode\": {recipe_enum_text},\n"
        "      \"everydayMetaphor\": \"本段具体的画面演法（如：俯视公路 15 辆几何小车依次刹车形成逆向红波 / 分层架构发光数据包流 / 左右对比实验台 / 代码逐行高亮演示）\",\n"
        "      \"visualAnchor\": \"屏上真正要画出来的具体视觉元素、运动状态、关键数字或手绘草图要素\",\n"
        "      \"whyItClicks\": \"观众不看小字光看画面就能秒懂的亮点\"\n"
        "    }\n"
        "  ]\n"
        "}\n\n"
        f"可选视觉风格（recommendedStyleSlug）：{style_slug_choices}\n"
        "- 若选浅色风格（ordo-paper-explainer / ordo-apple-light / ordo-fresh-studio），worldPreset 填 fable；其余深色风格填 nocturne。\n"
        "- 若用户输入中指定了 `requiredWorldPreset`，则 `worldPreset` 须遵从该值。\n\n"
        "硬性门槛：\n"
        f"1. {duration_guidance} 每段只聚焦 1 个充满生命力的动态主角，禁止设计 3–4 个并排空心文字卡片。\n"
        "2. 严禁虚构权威财报出处；无用户数据时使用合理估算值并注明「行业测算示意」。\n"
        f"{regen_rules}\n"
        "仅输出合法 JSON，不要任何解释文字。"
    )
    user_payload: dict[str, Any] = {
        "topic": topic,
        "preferredStyle": style_name or "无（由导演自动推荐世界观）",
        "facts": facts[:8],
    }
    if explicit_preset in ("nocturne", "fable"):
        user_payload["requiredWorldPreset"] = explicit_preset
    if creative_lens_block:
        user_payload["creativeLens"] = creative_lens_block
    if direction_hint:
        user_payload["directionHint"] = direction_hint
    if current_plan:
        user_payload["currentPlan"] = current_plan
    if avoid_metaphors:
        user_payload["avoidMetaphors"] = avoid_metaphors
    if locked_metaphors:
        user_payload["lockedMetaphors"] = [
            {k: v for k, v in item.items() if k != "locked"} for item in locked_metaphors
        ]

    concepts_msgs = _fit_messages_to_byte_budget(system_prompt, user_payload, max_bytes=22_000)
    client = AsyncLlmClient(llm_config)
    try:
        res = asyncio.run(
            client.chat(
                concepts_msgs,
                task_label="video_concepts",
                temperature=0.75 if is_refining_current else (0.9 if is_regenerate else None),
            )
        )
    except WorkflowError as exc:
        exc.usage_records = [*usage_records, *client.usage_records]
        raise
    finally:
        usage_records.extend(client.usage_records)
    raw = str(res.content or "").strip()
    try:
        parsed = extract_json_object(raw)
    except Exception as exc:
        raise WorkflowError(
            f"模型返回的概念隐喻 JSON 无法解析，请重试。（{_format_json_parse_error(raw, exc)}）",
            status_code=502,
            code="CONCEPTS_PARSE_ERROR",
            usage_records=usage_records,
        ) from exc

    raw_rec_slug = str(parsed.get("recommendedStyleSlug") or "").strip()
    recommended_style_slug = (
        raw_rec_slug
        if raw_rec_slug in BUILTIN_STYLES_BY_SLUG
        else recommend_builtin_style_slug(topic, direction_hint)
    )
    raw_preset = str(parsed.get("worldPreset") or "").strip().lower()
    if explicit_preset in ("nocturne", "fable"):
        world_preset = explicit_preset
    elif raw_preset in ("nocturne", "fable"):
        world_preset = raw_preset
    else:
        rec_tone = str((BUILTIN_STYLES_BY_SLUG.get(recommended_style_slug, {}).get("meta") or {}).get("tone") or "dark").lower()
        world_preset = "fable" if rec_tone == "light" else _infer_world_preset(topic, style_name, explicit_preset)
    metaphors_raw = parsed.get("conceptMetaphors") if isinstance(parsed, dict) else []
    metaphors: list[dict[str, Any]] = []
    if isinstance(metaphors_raw, list):
        for idx_m, m in enumerate(metaphors_raw[:MAX_SCENES]):
            if not isinstance(m, dict):
                continue
            raw_seg_vm = str(m.get("visualMode") or "").strip().lower()
            seg_vm = (
                vmode
                if vmode in CONCRETE_VISUAL_MODES
                else (raw_seg_vm if raw_seg_vm in CONCRETE_VISUAL_MODES else CONCRETE_VISUAL_MODES[idx_m % len(CONCRETE_VISUAL_MODES)])
            )
            metaphors.append(
                {
                    "concept": str(m.get("concept") or "")[:40],
                    "visualMode": seg_vm,
                    "everydayMetaphor": str(m.get("everydayMetaphor") or "")[:60],
                    "visualAnchor": str(m.get("visualAnchor") or "")[:100],
                    "whyItClicks": str(m.get("whyItClicks") or "")[:120],
                    "locked": False,
                }
            )
    if not metaphors:
        metaphors = _build_deterministic_concepts(
            topic=topic,
            facts=facts,
            style_name=style_name,
            explicit_preset=explicit_preset,
            content_track=track,
            visual_mode=vmode,
            regenerate_attempt=regenerate_attempt,
            locked_metaphors=locked_metaphors,
            direction_hint=direction_hint,
            target_duration_sec=target_duration_sec,
            reference_text=str(state.get("reference_text") or ""),
        )["conceptMetaphors"]
    else:
        cap = max(max_cnt, len(locked_metaphors), min_cnt)
        metaphors = _merge_locked_metaphors(locked_metaphors, metaphors, limit=min(MAX_SCENES, cap))

    return {
        "world_preset": world_preset,
        "recommended_style_slug": recommended_style_slug,
        "one_line_thesis": str(parsed.get("oneLineThesis") or "")[:60],
        "aha_moment": str(parsed.get("ahaMoment") or "")[:140],
        "visual_bible": str(parsed.get("visualBible") or "")[:300],
        "concept_metaphors": metaphors,
        "usage_records": usage_records,
    }


def _normalize_cinema_segments(
    raw_segments: list[Any],
    *,
    knowledge_mode: str,
    visual_mode: str = "auto",
    concept_metaphors: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    verify_tag = "知识库证据已关联" if knowledge_mode == "KB" else "公开通识/待核实"
    locked_vmode = _normalize_visual_mode(visual_mode)
    metaphors_list = list(concept_metaphors or [])
    normalized: list[dict[str, Any]] = []
    total_n = min(MAX_SCENES, max(1, len(raw_segments)))

    def _seg_sort_key(pair: tuple[int, Any]) -> tuple[int, int]:
        idx0, seg = pair
        if isinstance(seg, dict) and seg.get("segmentOrder") is not None:
            try:
                return (0, int(seg["segmentOrder"]))
            except (TypeError, ValueError):
                pass
        return (1, idx0)

    ordered_segs = [seg for _, seg in sorted(enumerate(raw_segments), key=_seg_sort_key)]
    for idx, seg in enumerate(ordered_segs[:MAX_SCENES], start=1):
        if not isinstance(seg, dict):
            continue
        raw_subs = seg.get("subtitles") or []
        subs: list[dict[str, Any]] = []
        cursor = 0.2
        if isinstance(raw_subs, list):
            for s_i, s in enumerate(raw_subs[:8], start=1):
                if not isinstance(s, dict):
                    continue
                text = str(s.get("text") or "").strip()[:48]
                if not text:
                    continue
                start_sec = round(max(0.0, _safe_float(s.get("startSec"), cursor)), 2)
                end_sec = round(_safe_float(s.get("endSec"), start_sec + 3.4), 2)
                if end_sec <= start_sec + 0.6:
                    end_sec = round(start_sec + 3.0, 2)
                raw_draw = str(s.get("drawMode") or "concrete_action").strip().lower()
                draw_mode = raw_draw if raw_draw in VALID_DRAW_MODES else "concrete_action"
                raw_mode = str(s.get("mode") or ("center_blank" if draw_mode == "blank" else "bottom")).strip().lower()
                mode = "center_blank" if raw_mode == "center_blank" else "bottom"
                subs.append(
                    {
                        "index": len(subs) + 1,
                        "startSec": start_sec,
                        "endSec": end_sec,
                        "text": text,
                        "mode": mode,
                        "drawMode": draw_mode,
                        "subject": str(s.get("subject") or "")[:64],
                        "verb": str(s.get("verb") or "")[:120],
                        "camera": str(s.get("camera") or "稳态推进")[:64],
                        "sfxHint": str(s.get("sfxHint") or "click")[:40],
                    }
                )
                cursor = round(end_sec + 0.4, 2)

        last_end = max((s["endSec"] for s in subs), default=12.0)
        dur = round(max(10.0, min(32.0, _safe_float(seg.get("durationSec"), last_end + 0.8))), 2)
        if dur < last_end + 0.4:
            dur = round(min(34.0, last_end + 0.6), 2)
        if subs:
            subs.sort(key=lambda item: float(item.get("startSec") or 0.0))
            for idx_s in range(len(subs)):
                subs[idx_s]["index"] = idx_s + 1
                if idx_s < len(subs) - 1:
                    next_start = float(subs[idx_s + 1].get("startSec") or 0.0)
                    if next_start > float(subs[idx_s].get("endSec") or 0.0):
                        subs[idx_s]["endSec"] = round(next_start, 2)
                else:
                    if dur > float(subs[idx_s].get("endSec") or 0.0):
                        subs[idx_s]["endSec"] = round(dur, 2)

        sample_times = compute_cinema_sample_times(subs, dur)
        raw_seg_vmode = str(seg.get("visualMode") or "").strip().lower()
        meta_vm = (
            str(metaphors_list[idx - 1].get("visualMode") or "").strip().lower()
            if 0 <= idx - 1 < len(metaphors_list) and isinstance(metaphors_list[idx - 1], dict)
            else ""
        )
        eff_vmode = (
            locked_vmode if locked_vmode in CONCRETE_VISUAL_MODES
            else (
                raw_seg_vmode if raw_seg_vmode in CONCRETE_VISUAL_MODES
                else (meta_vm if meta_vm in CONCRETE_VISUAL_MODES else "")
            )
        )
        dominant_draw = (
            eff_vmode
            if eff_vmode in CONCRETE_VISUAL_MODES
            else next((s["drawMode"] for s in subs if s["drawMode"] != "blank"), "concrete_action")
        )
        raw_cite = str(seg.get("citation") or "").strip()[:32]
        if raw_cite == verify_tag:
            raw_cite = ""

        normalized.append(
            {
                "sceneOrder": idx,
                "shotType": _default_shot_type(idx - 1, total_n),
                "cameraMove": "pull_out" if idx == 1 else "push_in",
                "drawMode": dominant_draw,
                "visualMode": eff_vmode,
                "stepTag": f"PART {idx:02d}",
                "badge": f"第 {idx} 段 · 连续镜头",
                "keyword": str(seg.get("title") or seg.get("keyword") or f"第 {idx} 段")[:24],
                "narration": " ".join(s["text"] for s in subs)[:120],
                "visualIntent": str(seg.get("visualStage") or seg.get("visualIntent") or "统一连续舞台")[:220],
                "transitionHint": "段首尾 0.35s 柔和黑场淡入淡出",
                "durationSec": dur,
                "subtitles": subs,
                "sampleTimes": sample_times,
                "evidenceIds": list(seg.get("evidenceIds") or []),
                "citation": raw_cite,
                "factVerificationTag": verify_tag,
                "beatCount": max(8, int(round(dur * 2))),
            }
        )
    return normalized


def _build_storyboard_graph(rag_retriever: RagRetrieverFn | None = None):
    def layer0_facts(state: StoryboardState) -> StoryboardState:
        return {"fact_bundle": _run_layer0_facts(state, rag_retriever=rag_retriever)}

    def layer1a_concepts_and_metaphors(state: StoryboardState) -> StoryboardState:
        if state.get("aspect_ratio") != "16:9":
            return {}
        if state.get("concept_metaphors") or state.get("skip_concepts"):
            return {
                "world_preset": _infer_world_preset(
                    str(state.get("topic") or ""),
                    style_name=str(state.get("style_name") or ""),
                    explicit=str(state.get("world_preset") or ""),
                ),
                "concept_metaphors": list(state.get("concept_metaphors") or []),
            }
        return _run_layer1a_concepts(state)

    def layer1b_storyboard(state: StoryboardState) -> StoryboardState:
        bundle = state["fact_bundle"]
        facts = bundle.get("facts") or []
        raw_scene_count = int(state.get("scene_count") or 0)
        target_duration_sec = _normalize_target_duration(state.get("target_duration_sec"))
        metaphors = list(state.get("concept_metaphors") or [])
        min_cnt, default_cnt, max_cnt, duration_guidance = _resolve_target_scene_plan(
            target_duration_sec,
            reference_text=str(state.get("reference_text") or ""),
            facts_count=len(facts),
        )
        if raw_scene_count > 0:
            resolved_count = max(1, min(MAX_SCENES, raw_scene_count))
            count_instruction = f"严格编写 {resolved_count} 个【连续段落（segments）】"
        elif metaphors:
            resolved_count = max(1, min(MAX_SCENES, len(metaphors)))
            count_instruction = f"严格对照给定的 {resolved_count} 项 conceptMetaphors，一一对应编写 {resolved_count} 个【连续段落（segments）】"
        elif target_duration_sec == 0:
            resolved_count = default_cnt
            count_instruction = f"根据选题复杂度与参考素材信息量，在 {min_cnt}–{max_cnt} 个【连续段落（segments）】之间自主决定最合适的段数"
        else:
            resolved_count = default_cnt
            count_instruction = f"编写 {resolved_count} 个【连续段落（segments）】（{duration_guidance}）"

        llm_config = state.get("llm_config")
        usage_records = list(state.get("usage_records") or [])

        # Single-track 16:9 Pure-Caption Motion Graphics Mode
        track = _normalize_content_track(state.get("content_track"))
        world_preset = state.get("world_preset") or _infer_world_preset(
            str(state.get("topic") or ""),
            style_name=str(state.get("style_name") or ""),
        )
        visual_bible = str(state.get("visual_bible") or "")
        vmode = _normalize_visual_mode(state.get("visual_mode"))
        if llm_config is None:
            segments = _build_deterministic_cinema_segments(
                topic=str(state.get("topic") or "未命名选题"),
                facts=facts,
                concept_metaphors=metaphors,
                scene_count=resolved_count,
                knowledge_mode=str(state.get("knowledge_mode") or "NONE"),
                content_track=track,
                visual_mode=vmode,
            )
            return {
                "scenes": segments,
                "visual_bible": visual_bible,
                "world_preset": world_preset,
                "usage_records": usage_records,
            }

        sb_recipe_enum = build_storyboard_recipe_enum()
        vmode_desc = (
            f"全片锁定镜头配方为【{vmode}】"
            if vmode in CONCRETE_VISUAL_MODES
            else f"按每段 conceptMetaphors[i].visualMode 混搭 {len(CONCRETE_VISUAL_MODES)} 种非卡片镜头配方"
        )
        seg_dur_hint = "14-16 秒" if target_duration_sec == 30 else "15-22 秒"
        system_prompt = (
            "你是 16:9 电影感知识短片导演（对标 3Blue1Brown / Kurzgesagt 极简几何 / Vox / lemo-opuscar）。"
            f"{vmode_desc}。观众读底部单行极简字幕，同时看上方 80% 真正会动、有生命力的视觉舞台演进，**严禁设计 3–4 个并排空心文字卡片**！\n\n"
            f"请基于给定的 worldPreset（{world_preset}）与 conceptMetaphors，{count_instruction}，"
            f"每段时长 {seg_dur_hint}，每段围绕 1 个核心动态舞台演进 3-5 句短字幕，禁止 3-4 秒就硬切。\n\n"
            "严格输出 JSON：{\"segments\": [...]}\n"
            "每个 segment 包含：\n"
            "- segmentOrder (1..N)\n"
            "- title (段落简短标题，如：幽灵刹车波扩散)\n"
            f"- visualMode ({sb_recipe_enum}，严格承接对应 conceptMetaphors 的 visualMode)\n"
            "- durationSec (14.0 - 22.0)\n"
            "- visualStage (详细描述屏上真正要画出来的动态舞台、运动主体/手绘草图/大字编排与镜头推拉，严禁写成多列文字卡片)\n"
            "- subtitles (3-5 项，按时间顺序排列)：\n"
            "  - startSec, endSec (单句停留 2.8-4.8s；每段结尾或中后段留一次 2.0-3.2s 无字幕看图/揭晓空档)\n"
            "  - text (单行极简电影字幕，10-20 个中文字，口语利落)\n"
            "  - mode (\"center_blank\" 仅用于开篇提问或结尾核心结论 | \"bottom\" 底部单行)\n"
            "  - drawMode (\"blank\" | \"metric_hero\" | \"cost_breakdown\" | \"compare_cards\" | \"trend_chart\" | \"bar_rank\" | \"arch_flow\" | \"key_points\")\n"
            "  - subject (屏上可见的核心模块：如大数字卡 / 成本拆解条 / 双栏对比卡 / 折线趋势图 / 架构节点流)\n"
            "  - verb (字幕出现后 0.3s 内发生的具体动效：如数字滚动落定、成本分段展开、对比卡弹性入场、折线拐点显影)\n"
            "  - camera (如：微推进 1.0x→1.03x / 稳态定格)\n"
            "  - sfxHint (事件音效提示：click / riser / reveal / bass_drop / whoosh / silent)\n"
            "- evidenceIds (字符串数组), citation (出处或『行业测算示意』)\n\n"
            "硬性自查：\n"
            "1. 每段只突出 1 个核心图表/对比模块，保留大留白呼吸感，绝不堆满小字。\n"
            "2. 若输入中提供了 directionHint，全片旁白立意、转折铺垫与结尾升华必须严格呼应该方向。\n"
            "3. 禁止规划手绘人物、人脸、手掌或复杂写实物体。\n"
            "4. 仅输出合法 JSON，不要任何解释文字；JSON 字符串值内部严禁使用英文双引号 \"，如需引用请统一用中文「」，严禁尾逗号。"
        )
        user_payload = {
            "topic": state.get("topic"),
            "worldPreset": world_preset,
            "styleName": state.get("style_name") or "",
            "visualBible": visual_bible,
            "conceptMetaphors": metaphors,
            "facts": facts[:8],
        }
        if str(state.get("direction_hint") or "").strip():
            user_payload["directionHint"] = str(state.get("direction_hint") or "").strip()[:300]
        client = AsyncLlmClient(llm_config)
        validation_err_text = ""
        errs: list[str] = []
        normalized: list[dict[str, Any]] = []
        for sb_try in range(2):
            suffix = f"上次输出未通过静态校验，请立即修正：{validation_err_text}" if validation_err_text else ""
            messages = _fit_messages_to_byte_budget(
                system_prompt,
                user_payload,
                max_bytes=22_000,
                extra_suffix=suffix,
            )
            try:
                res = asyncio.run(
                    client.chat(
                        messages,
                        task_label=f"video_storyboard_try{sb_try + 1}",
                    )
                )
            except WorkflowError as exc:
                exc.usage_records = [*usage_records, *client.usage_records]
                raise
            finally:
                usage_records.extend(client.usage_records)
                client.usage_records.clear()
            raw = str(res.content or "").strip()
            try:
                parsed = extract_json_object(raw)
            except Exception as exc:
                err_detail = _format_json_parse_error(raw, exc)
                if sb_try == 0:
                    validation_err_text = (
                        f"JSON 语法解析失败：{err_detail}。"
                        "请输出严格合法的 JSON，字符串内部引号请统一改用中文「」且不要出现尾逗号或注释。"
                    )
                    continue
                raise WorkflowError(
                    f"模型返回的 16:9 电影分镜 JSON 无法解析，请重试。（{err_detail}）",
                    status_code=502,
                    code="STORYBOARD_PARSE_ERROR",
                    usage_records=usage_records,
                ) from exc

            raw_segs = parsed.get("segments") if isinstance(parsed, dict) else parsed
            fell_back_to_scenes = False
            if not isinstance(raw_segs, list) or not raw_segs:
                raw_segs = parsed.get("scenes") if isinstance(parsed, dict) else []
                fell_back_to_scenes = True
            if not isinstance(raw_segs, list) or not raw_segs:
                raise WorkflowError(
                    "模型未返回有效的电影段落分镜，请重试。",
                    status_code=502,
                    code="STORYBOARD_EMPTY",
                    usage_records=usage_records,
                )
            normalized = _normalize_cinema_segments(
                raw_segs,
                knowledge_mode=str(state.get("knowledge_mode") or "NONE"),
                visual_mode=vmode,
                concept_metaphors=metaphors,
            )
            if not normalized or (fell_back_to_scenes and not any(s.get("subtitles") for s in normalized)):
                raise WorkflowError(
                    "模型返回的分镜缺少 16:9 连续电影字幕数组（subtitles），请重试。",
                    status_code=502,
                    code="STORYBOARD_EMPTY",
                    usage_records=usage_records,
                )
            errs = validate_cinema_storyboard(normalized)
            if not errs:
                break
            validation_err_text = "；".join(errs)

        out_state: StoryboardState = {
            "scenes": normalized,
            "visual_bible": visual_bible,
            "world_preset": world_preset,
            "usage_records": usage_records,
        }
        if errs:
            out_state["validation_warnings"] = errs
        return out_state

    def layer2_timing(state: StoryboardState) -> StoryboardState:
        audio_mode = state.get("audio_mode") or "cinema_sfx"
        bgm = get_bgm_info(state.get("bgm_id"))
        bpm = int(state.get("bgm_bpm") or bgm["bpm"])
        beat_offset_ms = int(state.get("bgm_beat_offset_ms") if state.get("bgm_beat_offset_ms") is not None else bgm["beatOffsetMs"])
        beat_sec = 60.0 / max(40, min(240, bpm))

        timed_scenes: list[dict[str, Any]] = []
        for s in state["scenes"]:
            item = dict(s)
            subs = item.get("subtitles") or []
            if audio_mode == "beat_sync":
                if subs and item.get("durationSec"):
                    dur_sec = round(float(item["durationSec"]), 3)
                    item["beatCount"] = max(4, int(round(dur_sec / beat_sec)))
                else:
                    beat_count = max(4, min(64, int(item.get("beatCount") or 8)))
                    dur_sec = round(beat_count * beat_sec, 3)
                    item["beatCount"] = beat_count
                item["durationSec"] = dur_sec
                item["audioDurationMs"] = int(round(dur_sec * 1000))
                item["beats"] = compute_scene_beats(dur_sec, bpm, beat_offset_ms)
                item["audioWords"] = []
                item["audioPath"] = ""
                if subs:
                    item["sampleTimes"] = compute_cinema_sample_times(subs, dur_sec)
            else:
                max_end = max((_safe_float(x.get("endSec"), 0.0) for x in subs if isinstance(x, dict)), default=0.0)
                base_dur = _safe_float(item.get("durationSec"), 0.0)
                dur_sec = round(max(base_dur, max_end) if base_dur > 0 else max(14.0, max_end + 0.4), 3)
                item["beatCount"] = max(4, int(round(dur_sec / beat_sec)))
                item["durationSec"] = dur_sec
                item["audioDurationMs"] = int(round(dur_sec * 1000))
                item["beats"] = compute_scene_beats(dur_sec, bpm, beat_offset_ms)
                item["audioWords"] = []
                item["audioPath"] = ""
                if subs:
                    item["sampleTimes"] = compute_cinema_sample_times(subs, dur_sec)
            timed_scenes.append(item)

        return {"scenes": timed_scenes}

    graph = StateGraph(StoryboardState)
    graph.add_node("layer0_facts", layer0_facts)
    graph.add_node("layer1a_concepts_and_metaphors", layer1a_concepts_and_metaphors)
    graph.add_node("layer1b_storyboard", layer1b_storyboard)
    graph.add_node("layer2_timing", layer2_timing)
    graph.add_edge(START, "layer0_facts")
    graph.add_edge("layer0_facts", "layer1a_concepts_and_metaphors")
    graph.add_edge("layer1a_concepts_and_metaphors", "layer1b_storyboard")
    graph.add_edge("layer1b_storyboard", "layer2_timing")
    graph.add_edge("layer2_timing", END)
    return graph.compile()


def refresh_scene_timing(
    *,
    audio_mode: str,
    narration: str = "",
    beat_count: int = 8,
    bgm_bpm: int = 120,
    bgm_beat_offset_ms: int = 0,
    subtitles: list[dict[str, Any]] | None = None,
    duration_sec: float | None = None,
) -> dict[str, Any]:
    """Recomputes single-scene timing after subtitle/beat edits."""
    del narration
    bpm = max(40, min(240, int(bgm_bpm or 120)))
    offset_ms = max(0, int(bgm_beat_offset_ms or 0))
    if audio_mode == "beat_sync" and not subtitles:
        bc = max(4, min(64, int(beat_count or 8)))
        dur_sec = round(bc * (60.0 / bpm), 3)
        return {
            "beatCount": bc,
            "durationSec": dur_sec,
            "audioDurationMs": int(round(dur_sec * 1000)),
            "beats": compute_scene_beats(dur_sec, bpm, offset_ms),
            "audioWords": [],
            "audioPath": "",
        }
    subs = list(subtitles or [])
    max_end = max((_safe_float(s.get("endSec"), 0.0) for s in subs if isinstance(s, dict)), default=0.0)
    base_dur = _safe_float(duration_sec, 0.0)
    if base_dur >= max_end and base_dur >= 4.0:
        dur = round(base_dur, 3)
    else:
        dur = round(max(4.0, base_dur, max_end + 0.4), 3)
    beat_sec = 60.0 / bpm
    return {
        "beatCount": max(4, int(round(dur / beat_sec))),
        "durationSec": dur,
        "audioDurationMs": int(round(dur * 1000)),
        "beats": compute_scene_beats(dur, bpm, offset_ms),
        "sampleTimes": compute_cinema_sample_times(subs, dur) if subs else [],
        "audioWords": [],
        "audioPath": "",
    }


def run_concepts_pipeline(
    *,
    topic: str,
    knowledge_mode: str,
    content_track: str = "auto",
    visual_mode: str = "auto",
    reference_text: str = "",
    user_id: int | None = None,
    kb_sources: list[dict[str, Any]] | None = None,
    style_name: str = "",
    world_preset: str = "",
    direction_hint: str = "",
    current_plan: dict[str, Any] | None = None,
    avoid_metaphors: list[str] | None = None,
    locked_metaphors: list[dict[str, Any]] | None = None,
    regenerate_attempt: int = 0,
    target_duration_sec: int = 0,
    llm_config: LlmConfig | None = None,
    rag_retriever: RagRetrieverFn | None = None,
) -> dict[str, Any]:
    """Node 0 + Node 1A standalone pipeline for user review/editing of thesis and visual module plan."""
    base_state: StoryboardState = {
        "topic": topic,
        "knowledge_mode": knowledge_mode,
        "content_track": _normalize_content_track(content_track),
        "visual_mode": _normalize_visual_mode(visual_mode),
        "reference_text": reference_text,
        "user_id": user_id,
        "kb_sources": kb_sources,
        "style_name": style_name,
        "world_preset": world_preset,
        "direction_hint": direction_hint,
        "current_plan": current_plan,
        "avoid_metaphors": list(avoid_metaphors or []),
        "locked_metaphors": list(locked_metaphors or []),
        "regenerate_attempt": max(0, int(regenerate_attempt or 0)),
        "target_duration_sec": _normalize_target_duration(target_duration_sec),
        "llm_config": llm_config,
        "usage_records": [],
    }
    fact_bundle = _run_layer0_facts(base_state, rag_retriever=rag_retriever)
    base_state["fact_bundle"] = fact_bundle
    concepts = _run_layer1a_concepts(base_state)
    return {
        "factBundle": fact_bundle,
        "worldPreset": concepts.get("world_preset", "nocturne"),
        "recommendedStyleSlug": concepts.get("recommended_style_slug", ""),
        "oneLineThesis": concepts.get("one_line_thesis", ""),
        "ahaMoment": concepts.get("aha_moment", ""),
        "visualBible": concepts.get("visual_bible", ""),
        "conceptMetaphors": concepts.get("concept_metaphors", []),
        "usageRecords": concepts.get("usage_records", []),
    }


def run_storyboard_pipeline(
    *,
    topic: str,
    knowledge_mode: str,
    content_track: str = "auto",
    visual_mode: str = "auto",
    audio_mode: str = "cinema_sfx",
    aspect_ratio: str = "16:9",
    world_preset: str = "",
    concept_metaphors: list[dict[str, Any]] | None = None,
    skip_concepts: bool = False,
    visual_bible: str = "",
    direction_hint: str = "",
    reference_text: str = "",
    user_id: int | None = None,
    kb_sources: list[dict[str, Any]] | None = None,
    bgm_id: str = "",
    bgm_bpm: int | None = None,
    bgm_beat_offset_ms: int | None = None,
    voice_id: str = "zh-CN-XiaoxiaoNeural",
    scene_count: int = 0,
    target_duration_sec: int = 0,
    synthesize_tts: bool = False,
    style_name: str = "",
    style_meta: dict[str, Any] | None = None,
    llm_config: LlmConfig | None = None,
    rag_retriever: RagRetrieverFn | None = None,
) -> dict[str, Any]:
    norm_audio = "cinema_sfx" if audio_mode == "narrated" else audio_mode
    if norm_audio not in VALID_AUDIO_MODES:
        raise WorkflowError(
            "audio_mode 必须为 cinema_sfx、beat_sync 或 silent。",
            status_code=400,
            code="INVALID_AUDIO_MODE",
        )
    audio_mode = norm_audio
    bgm = get_bgm_info(bgm_id)
    compiled = _build_storyboard_graph(rag_retriever=rag_retriever)
    final_state = compiled.invoke(
        {
            "topic": topic,
            "knowledge_mode": knowledge_mode,
            "content_track": _normalize_content_track(content_track),
            "visual_mode": _normalize_visual_mode(visual_mode),
            "audio_mode": audio_mode,
            "aspect_ratio": aspect_ratio or "16:9",
            "world_preset": world_preset,
            "concept_metaphors": list(concept_metaphors or []),
            "skip_concepts": bool(skip_concepts),
            "visual_bible": visual_bible,
            "direction_hint": direction_hint,
            "reference_text": reference_text,
            "user_id": user_id,
            "kb_sources": kb_sources,
            "bgm_id": bgm["id"],
            "bgm_bpm": int(bgm_bpm or bgm["bpm"]),
            "bgm_beat_offset_ms": int(bgm_beat_offset_ms if bgm_beat_offset_ms is not None else bgm["beatOffsetMs"]),
            "voice_id": voice_id,
            "scene_count": max(0, min(MAX_SCENES, int(scene_count or 0))),
            "target_duration_sec": _normalize_target_duration(target_duration_sec),
            "synthesize_tts": synthesize_tts,
            "style_name": style_name,
            "style_meta": style_meta or {},
            "llm_config": llm_config,
            "usage_records": [],
        }
    )
    return {
        "factBundle": final_state["fact_bundle"],
        "worldPreset": final_state.get("world_preset", world_preset or "nocturne"),
        "recommendedStyleSlug": final_state.get("recommended_style_slug", ""),
        "oneLineThesis": final_state.get("one_line_thesis", ""),
        "ahaMoment": final_state.get("aha_moment", ""),
        "visualBible": final_state.get("visual_bible", ""),
        "conceptMetaphors": final_state.get("concept_metaphors", []),
        "scenes": final_state["scenes"],
        "validationWarnings": final_state.get("validation_warnings", []),
        "bgm": {
            "id": bgm["id"],
            "bpm": int(bgm_bpm or bgm["bpm"]),
            "beatOffsetMs": int(bgm_beat_offset_ms if bgm_beat_offset_ms is not None else bgm["beatOffsetMs"]),
        },
        "usageRecords": final_state.get("usage_records", []),
    }
