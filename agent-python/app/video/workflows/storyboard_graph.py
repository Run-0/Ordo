from __future__ import annotations

import asyncio
import base64
import hashlib
import json
from pathlib import Path
import re
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from app.llm.client import AsyncLlmClient, LlmConfig, WorkflowError
from app.tts.edge_tts_service import synthesize_speech
from app.video.audio.bgm_catalog import compute_scene_beats, get_bgm_info
from app.video.facts.factory import create_fact_provider
from app.video.facts.rag_kb_provider import RagRetrieverFn
from app.video.storage import get_video_tmp_dir


class StoryboardState(TypedDict, total=False):
    topic: str
    knowledge_mode: str
    audio_mode: str
    aspect_ratio: str
    world_preset: str
    concept_metaphors: list[dict[str, Any]]
    skip_concepts: bool
    direction_hint: str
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
    synthesize_tts: bool
    style_name: str
    style_meta: dict[str, Any]
    llm_config: LlmConfig | None
    fact_bundle: dict[str, Any]
    visual_bible: str
    scenes: list[dict[str, Any]]
    validation_warnings: list[str]
    usage_records: list[dict[str, Any]]


VALID_SHOT_TYPES = ("hook_title", "hero_demo", "split_compare", "data_reveal", "finale_punch")
VALID_CAMERA_MOVES = ("push_in", "pull_out", "pan_right", "steady_pulse")
VALID_DRAW_MODES = ("blank", "concrete_action", "camera_zoom", "split_experiment", "mass_simulation", "curve_reveal")
VALID_AUDIO_MODES = ("cinema_sfx", "beat_sync", "narrated")
FORBIDDEN_PPT_TERMS = ("卡片", "柱状图卡", "STEP 角标", "灰框", "灰色框", "对比框", "流程图节点", "顶部大标题盒")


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
    if any(k in style_name for k in ("寓言", "暖纸", "纸感")):
        return "fable"
    if any(k in style_name for k in ("夜曲", "暗调", "蓝图", "黑")):
        return "nocturne"
    if any(k in topic for k in ("心理", "偏差", "行为", "实验", "人性", "认知", "社交", "习惯", "寓言", "故事", "历史")):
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
    """Deterministic static gate blocking PPT vocabulary and micro-cut regressions."""
    errors: list[str] = []
    if not segments:
        return ["未产出任何连续电影段落"]
    for idx, seg in enumerate(segments, start=1):
        subs = seg.get("subtitles") or []
        dur = _safe_float(seg.get("durationSec"), 0.0)
        if not isinstance(subs, list) or len(subs) < 2:
            errors.append(f"第 {idx} 段字幕句数不足（须 >= 2 句连续演进）")
        if dur < 10.0:
            errors.append(f"第 {idx} 段时长过短（{dur:.1f}s < 10s），禁止 3-4 秒硬切")
        blob = json.dumps(seg, ensure_ascii=False)
        for bad in FORBIDDEN_PPT_TERMS:
            if bad in blob:
                errors.append(f"第 {idx} 段包含禁止的 PPT 词汇「{bad}」，必须改为具体日常物体与连续物理动作")
                break
    return errors


_CONCEPT_CREATIVE_LENSES: tuple[tuple[str, str], ...] = (
    ("宏观生活器物与机械机关流", "优先使用日常可见的实体机械、杠杆、钟表齿轮、弹簧轨道、厨房或工坊真实器物，彻底避开微观小圆球/小磁针套路"),
    ("群体互动与游戏规则类比流", "用多米诺骨牌、拔河绳阵、乐队节拍器、安检通道、弹珠迷宫等“看得见的群体动作与规则”演绎机制"),
    ("透明实验容器与流体热力剖面流", "用玻璃水槽、沙漏、连通器、气压活塞、色彩扩散分层缸等透明剖面实验装置呈现因果过程"),
    ("极限尺度反差与建筑电影道具流", "把看不见的机制放大成桥梁承重、铁路道岔、城市管道阀门或剧场聚光灯机关等巨型触感道具"),
)


def _normalize_locked_metaphors(raw_locked: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in (raw_locked or [])[:5]:
        if not isinstance(item, dict):
            continue
        concept = str(item.get("concept") or "").strip()[:40]
        everyday = str(item.get("everydayMetaphor") or "").strip()[:60]
        anchor = str(item.get("visualAnchor") or "").strip()[:100]
        why = str(item.get("whyItClicks") or "").strip()[:120]
        if not concept and not everyday:
            continue
        out.append({
            "concept": concept,
            "everydayMetaphor": everyday,
            "visualAnchor": anchor,
            "whyItClicks": why,
            "locked": True,
        })
    return out


def _merge_locked_metaphors(
    locked: list[dict[str, Any]],
    generated: list[dict[str, Any]],
    *,
    limit: int = 6,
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
    regenerate_attempt: int = 0,
    locked_metaphors: list[dict[str, Any]] | None = None,
    direction_hint: str = "",
) -> dict[str, Any]:
    preset = _infer_world_preset(topic, style_name=style_name, explicit=explicit_preset)
    locked_norm = _normalize_locked_metaphors(locked_metaphors)
    metaphors: list[dict[str, Any]] = []
    object_pools = (
        (
            ("高尔顿钉板与滚落钢珠", "透明玻璃漏斗、7 层金属菱形钉阵与底部量筒", "单颗钢珠碰钉的偶然性与群体堆积成钟形曲线的必然性一眼可见"),
            ("精密铜制天平与砝码", "左右悬吊黄铜托盘、指针刻度与逐颗落下的金属砝码", "每次条件变化如何打破平衡并推向新稳态，外行看托盘倾斜瞬间就懂"),
            ("可折叠白纸与激光刻度尺", "悬浮折叠纸面、发光折痕折线与旁边垂直上升的高度标尺", "纸张每次对折厚度翻倍的视觉冲击比抽象数字直观十倍"),
            ("透明玻璃水槽与波纹浮标", "横截面水面、匀速下落的石子与扩散叠加的同心波纹", "干扰与共振的叠加规律在水面起伏中自然显现"),
        ),
        (
            ("钟表铜齿轮与发条摆轮", "咬合渐开线黄铜齿轮、发条卷簧与节拍擒纵叉", "能量如何一级级传递并放大频率，看齿牙啮合与回弹就能秒懂"),
            ("多米诺木牌与共振节拍器", "环形弧线排列的木牌阵、同频摆动的金属节拍器指针", "微小触发如何引发群体同步连锁反应，视觉节奏一目了然"),
            ("玻璃连通器与双色液柱", "透明 U 型玻璃管、可调活塞阀门与上升下降的彩液液面", "压力差和能量守恒在液面一升一降间直接可见"),
            ("木质弹珠轨道与分流闸门", "倾斜木槽、双档翻板道岔与不同颜色的玻璃弹珠流", "筛选机制与反馈回路通过翻板切换直观演出来"),
        ),
        (
            ("透明沙漏与双层筛网", "细颈玻璃沙漏、中层铜丝滤网与粗细分层落下的彩砂", "过滤、累积与阈值突破在砂粒分层堆积中清晰呈现"),
            ("弹簧振子与共振音叉", "等距悬挂的铜球弹簧列、亮起波纹的金属音叉", "只有频率对上才会剧烈起振，对比静止振子一眼看穿原理"),
            ("桥梁桁架与滑移重锤", "三角钢梁模型、沿桥面滑动的铸铁重锤与受力变色连杆", "隐藏在内部的结构张力通过连杆明暗变化直观显现"),
            ("光学三棱镜与可调狭缝", "切面水晶棱镜、黑色遮光狭缝与分束展开的彩色光带", "原本混在一起的成分经过狭缝和棱镜瞬间清晰分离"),
        ),
    )
    sample_objects = object_pools[max(0, int(regenerate_attempt or 0)) % len(object_pools)]
    src_facts = facts[:4] if facts else [{"claim": topic}, {"claim": "底层驱动机制"}, {"claim": "边界与收束结论"}]
    for i, f in enumerate(src_facts):
        obj_name, anchor, why = sample_objects[i % len(sample_objects)]
        metaphors.append(
            {
                "concept": _extract_keyword(str(f.get("claim") or f"核心机制 {i + 1}"), f"核心概念 {i + 1}"),
                "everydayMetaphor": obj_name,
                "visualAnchor": anchor,
                "whyItClicks": why,
                "locked": False,
            }
        )
    merged_metaphors = _merge_locked_metaphors(locked_norm, metaphors, limit=6)
    hint_tag = f"（结合方向：{direction_hint.strip()[:28]}）" if direction_hint.strip() else ""
    return {
        "worldPreset": preset,
        "oneLineThesis": f"{topic[:24]}的本质：看得见的日常物理演变",
        "ahaMoment": f"镜头从{merged_metaphors[0]['everydayMetaphor']}局部特写平滑拉远，全局秩序在无字幕留白中自然浮现",
        "visualBible": (
            f"采用{'寓言暖纸插画舞台' if preset == 'fable' else '夜曲深邃石板蓝机制空间'}{hint_tag}，"
            f"以「{merged_metaphors[0]['everydayMetaphor']}」为核心物理道具贯穿全片，主体宽占 45%–62%，"
            "通过连续推拉运镜在底部极简单行电影字幕伴随下把规律直接演出来。"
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
) -> list[dict[str, Any]]:
    target = max(2, min(5, scene_count or 3))
    verify_tag = "知识库证据已关联" if knowledge_mode == "KB" else "公开通识/待核实"
    segments: list[dict[str, Any]] = []
    for idx in range(target):
        fact = facts[min(idx, len(facts) - 1)] if facts else {}
        metaphor = concept_metaphors[min(idx, len(concept_metaphors) - 1)] if concept_metaphors else {
            "concept": topic[:16],
            "everydayMetaphor": "7 层高尔顿钉板与滚落钢珠",
            "visualAnchor": "玻璃漏斗、金属菱形钉阵与底部透明量筒",
        }
        claim = str(fact.get("claim") or f"{topic}的核心拆解").strip()
        obj = str(metaphor.get("everydayMetaphor") or "日常物理道具")
        anchor = str(metaphor.get("visualAnchor") or obj)

        if idx == 0:
            subs = [
                {
                    "index": 1,
                    "startSec": 0.2,
                    "endSec": 3.0,
                    "text": f"关于{topic[:12]}，为什么直觉总会骗我们？",
                    "mode": "center_blank",
                    "drawMode": "blank",
                    "subject": "纯净舞台微光底色",
                    "verb": "居中衬线提问轻柔浮现并留出呼吸停顿",
                    "camera": "静止微呼吸",
                    "sfxHint": "silent",
                },
                {
                    "index": 2,
                    "startSec": 3.5,
                    "endSec": 7.5,
                    "text": f"先只看眼前的{obj[:12]}。",
                    "mode": "bottom",
                    "drawMode": "concrete_action",
                    "subject": obj,
                    "verb": f"{anchor}在舞台中央显现，第一颗高亮物体落下并触发清晰碰撞涟漪",
                    "camera": "1.85x 局部特写锁定关键接触点",
                    "sfxHint": "click",
                },
                {
                    "index": 3,
                    "startSec": 7.9,
                    "endSec": 11.8,
                    "text": claim[:20] if len(claim) >= 8 else "一次次微小选择开始不断累积。",
                    "mode": "bottom",
                    "drawMode": "camera_zoom",
                    "subject": obj,
                    "verb": "更多粒子沿结构连续运动并叠加出可见分布轮廓",
                    "camera": "从 1.85x 平滑拉远至 1.0x 全景",
                    "sfxHint": "riser",
                },
                {
                    "index": 4,
                    "startSec": 14.4,
                    "endSec": 17.6,
                    "text": "混乱背后，秩序其实早已写好。",
                    "mode": "bottom",
                    "drawMode": "curve_reveal",
                    "subject": f"{obj}与高亮包络曲线",
                    "verb": "经过 2.6s 无字幕纯画演进后，金色曲线沿轮廓平滑显影定格",
                    "camera": "1.0x 全景稳态定格",
                    "sfxHint": "reveal",
                },
            ]
            dur = 18.2
        elif idx == target - 1:
            subs = [
                {
                    "index": 1,
                    "startSec": 0.3,
                    "endSec": 4.2,
                    "text": f"回到最初的{obj[:10]}，全局答案已清晰。",
                    "mode": "bottom",
                    "drawMode": "mass_simulation",
                    "subject": obj,
                    "verb": "完整物理结构全速收敛至最终稳态形态",
                    "camera": "1.15x 缓慢拉远至 0.95x 全局俯瞰",
                    "sfxHint": "riser",
                },
                {
                    "index": 2,
                    "startSec": 4.6,
                    "endSec": 8.6,
                    "text": claim[:20] if len(claim) >= 8 else "抓住决定性的那一层变量即可。",
                    "mode": "bottom",
                    "drawMode": "curve_reveal",
                    "subject": f"{obj}核心边界线",
                    "verb": "主曲线与关键拐点发亮收束",
                    "camera": "稳态推进",
                    "sfxHint": "reveal",
                },
                {
                    "index": 3,
                    "startSec": 11.2,
                    "endSec": 14.4,
                    "text": f"看懂{topic[:12]}，只需记住这一幕。",
                    "mode": "center_blank",
                    "drawMode": "blank",
                    "subject": "纯底微光余韵",
                    "verb": "物体渐隐，居中衬线收尾句落地定格",
                    "camera": "静止收束",
                    "sfxHint": "bass_drop",
                },
            ]
            dur = 15.0
        else:
            subs = [
                {
                    "index": 1,
                    "startSec": 0.3,
                    "endSec": 4.2,
                    "text": f"如果改变{obj[:10]}里的一个条件呢？",
                    "mode": "bottom",
                    "drawMode": "split_experiment",
                    "subject": obj,
                    "verb": "舞台左右同时展开对照实验，左侧保持原态、右侧注入变量",
                    "camera": "1.0x 居中全景",
                    "sfxHint": "whoosh",
                },
                {
                    "index": 2,
                    "startSec": 4.6,
                    "endSec": 8.8,
                    "text": claim[:20] if len(claim) >= 8 else "微小差异会被结构迅速放大。",
                    "mode": "bottom",
                    "drawMode": "mass_simulation",
                    "subject": obj,
                    "verb": "两侧轨迹分化越来越大，关键差值以发光路径高亮",
                    "camera": "平滑推至 1.25x 聚焦分化区",
                    "sfxHint": "click",
                },
                {
                    "index": 3,
                    "startSec": 11.4,
                    "endSec": 14.8,
                    "text": "这才是表象之下真正的杠杆。",
                    "mode": "bottom",
                    "drawMode": "curve_reveal",
                    "subject": f"{obj}收敛轨迹",
                    "verb": "经过 2.6s 纯画面演化后，结果曲线高亮成型",
                    "camera": "1.25x 缓拉回 1.0x",
                    "sfxHint": "reveal",
                },
            ]
            dur = 15.4

        sample_times = compute_cinema_sample_times(subs, dur)
        raw_cite = str(fact.get("citation") or "").strip()[:32]
        if raw_cite == verify_tag:
            raw_cite = ""
        segments.append(
            {
                "sceneOrder": idx + 1,
                "shotType": _default_shot_type(idx, target),
                "cameraMove": "pull_out" if idx == 0 else ("push_in" if idx == 1 else "steady_pulse"),
                "drawMode": subs[1]["drawMode"] if len(subs) > 1 else "concrete_action",
                "stepTag": f"PART {idx + 1:02d}",
                "badge": f"第 {idx + 1} 段 · 连续镜头",
                "keyword": str(metaphor.get("concept") or f"段落 {idx + 1}")[:24],
                "narration": " ".join(s["text"] for s in subs if s.get("text"))[:120],
                "visualIntent": f"统一舞台：{obj}（{anchor}），段内连续运镜演绎 {len(subs)} 句字幕动作",
                "transitionHint": "段首尾 0.35s 柔和黑场淡入淡出",
                "durationSec": dur,
                "subtitles": subs,
                "sampleTimes": sample_times,
                "evidenceIds": list(fact.get("evidenceIds") or []),
                "citation": raw_cite,
                "factVerificationTag": verify_tag,
                "beatCount": max(8, int(round(dur * 2))),
            }
        )
    return segments


def _build_deterministic_scenes(
    *,
    topic: str,
    facts: list[dict[str, Any]],
    audio_mode: str,
    scene_count: int,
) -> list[dict[str, Any]]:
    """Legacy V2 9:16 deterministic storyboard fallback."""
    scenes: list[dict[str, Any]] = []
    target = max(3, min(8, scene_count or max(3, min(5, len(facts) + 1))))

    scenes.append(
        {
            "sceneOrder": 1,
            "shotType": "hook_title",
            "cameraMove": "push_in",
            "drawMode": "concrete_action",
            "stepTag": "OPENING HOOK",
            "badge": "01 · 开篇钩子",
            "keyword": topic[:22],
            "narration": f"30秒看懂：{topic}，为什么多数人第一步就做错了？",
            "visualIntent": "全屏电影感大字动效开场 + 柔和聚光灯与大比例几何剪影，微推镜头切入",
            "transitionHint": "鼓点硬切 + 幕内向上弹性推入",
            "evidenceIds": facts[0].get("evidenceIds", []) if facts else [],
            "citation": facts[0].get("citation", "") if facts else "",
            "factVerificationTag": facts[0].get("verificationTag", "公开通识/待核实") if facts else "公开通识/待核实",
            "beatCount": 8,
            "subtitles": [],
            "sampleTimes": [],
        }
    )

    transitions = (
        "鼓点硬切 + 左右对比卡片弹入",
        "鼓点硬切 + 关键数字计数推进",
        "鼓点硬切 + 增长曲线平滑展开",
        "鼓点硬切 + 核心结论定格收束",
    )

    for idx in range(1, target):
        fact = facts[min(idx - 1, len(facts) - 1)] if facts else {}
        claim = str(fact.get("claim") or f"核心拆解第 {idx} 步").strip()
        detail = str(fact.get("detail") or claim).strip()
        is_last = idx == target - 1
        badge = f"0{idx + 1} · 总结结论" if is_last else f"0{idx + 1} · 关键拆解"
        narration = (
            claim[:36]
            if audio_mode == "beat_sync"
            else (detail[:68] if len(detail) > len(claim) else f"{claim}。记住这个关键判断边界。")
        )
        scenes.append(
            {
                "sceneOrder": idx + 1,
                "shotType": _default_shot_type(idx, target),
                "cameraMove": _default_camera_move(idx),
                "drawMode": "concrete_action",
                "stepTag": f"STEP 0{idx + 1}",
                "badge": badge,
                "keyword": _extract_keyword(claim, f"要点 {idx}"),
                "narration": narration,
                "visualIntent": (
                    "左右分屏强对比误区与正确做法（主体占屏 60%+）" if idx == 1 else
                    ("动态数据柱状图与核心指标增长" if idx == 2 else
                     ("折线趋势图动态绘出与高亮节点" if idx == 3 else "全屏金句定格与核心主体收束"))
                ),
                "transitionHint": transitions[(idx - 1) % len(transitions)],
                "evidenceIds": list(fact.get("evidenceIds") or []),
                "citation": str(fact.get("citation") or ""),
                "factVerificationTag": str(fact.get("verificationTag") or "公开通识/待核实"),
                "beatCount": 8,
                "subtitles": [],
                "sampleTimes": [],
            }
        )

    return scenes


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
    avoid_metaphors = [str(x).strip()[:160] for x in (state.get("avoid_metaphors") or []) if str(x or "").strip()][:16]
    locked_metaphors = _normalize_locked_metaphors(state.get("locked_metaphors"))
    regenerate_attempt = max(0, int(state.get("regenerate_attempt") or 0))
    is_regenerate = regenerate_attempt >= 1 or bool(avoid_metaphors) or bool(direction_hint) or bool(locked_metaphors)
    llm_config = state.get("llm_config")
    usage_records = list(state.get("usage_records") or [])

    if llm_config is None:
        det = _build_deterministic_concepts(
            topic=topic,
            facts=facts,
            style_name=style_name,
            explicit_preset=explicit_preset,
            regenerate_attempt=regenerate_attempt,
            locked_metaphors=locked_metaphors,
            direction_hint=direction_hint,
        )
        return {
            "world_preset": det["worldPreset"],
            "one_line_thesis": det["oneLineThesis"],
            "aha_moment": det["ahaMoment"],
            "visual_bible": det["visualBible"],
            "concept_metaphors": det["conceptMetaphors"],
            "usage_records": usage_records,
        }

    regen_rules = ""
    creative_lens_block = ""
    if is_regenerate:
        lens_name, lens_desc = _CONCEPT_CREATIVE_LENSES[(max(1, regenerate_attempt) - 1) % len(_CONCEPT_CREATIVE_LENSES)]
        creative_lens_block = f"本轮强制创意视角（第 {max(1, regenerate_attempt)} 次重找）：【{lens_name}】——{lens_desc}。"
        regen_rules = (
            "\n\n【重新构思防重复铁律】\n"
            "- 用户正在点击「重新找形象」寻找全新的视觉表达方案。\n"
            "- 严禁复述或微调 `avoidMetaphors` 里已否决的核心物体、同义变体或视觉主线（例如已用过磁针/白瓷碗就绝不可换个颜色再给磁针/瓷碗，必须切换完全不同的物理载体与类比世界）。\n"
            "- 若提供了 `directionHint`，必须将其视为最高优先级创作方向。\n"
            "- 若提供了 `lockedMetaphors`，必须原样保留这些已锁定卡片（字段内容不变），并围绕它们为其余未锁定概念补全风格统一、绝不重复的新形象，同时重写 `visualBible` 与 `ahaMoment` 使其自然融合。"
        )

    system_prompt = (
        "你是抖音 #Vibe知识大赏（对标《折叠》《运气的形状》）的科普导演兼视觉总策划。\n"
        "核心法则：色、字、辉光都是皮；片子好不好，只看观众能不能一眼认出屏上的日常物体、看见它在变、看完讲得出“因为……所以……”。\n\n"
        "请根据选题与事实包，输出严格 JSON：\n"
        "{\n"
        "  \"worldPreset\": \"nocturne\" | \"fable\",\n"
        "  \"oneLineThesis\": \"一句话论点（<=28字）\",\n"
        "  \"ahaMoment\": \"全片最让观众发出『哦——』的那一幕画面是什么\",\n"
        "  \"visualBible\": \"贯通全片的核心物理道具、视觉主色与连续演进主线（80-150字）\",\n"
        "  \"conceptMetaphors\": [\n"
        "    {\n"
        "      \"concept\": \"要讲的抽象概念\",\n"
        "      \"everydayMetaphor\": \"外行一眼认得的日常具象物体（禁止点、线、圈、方块、卡片、流程图）\",\n"
        "      \"visualAnchor\": \"它在屏幕上的具体结构特征\",\n"
        "      \"whyItClicks\": \"为什么外行看这个东西动起来就懂了\"\n"
        "    }\n"
        "  ]\n"
        "}\n\n"
        "选择世界观规则：\n"
        "- nocturne（夜曲）：科学原理、数学概率、底层机制、工程系统（深午夜石板蓝空间 + 连续大幅缩放镜头 + 发光几何与物理模拟）\n"
        "- fable（寓言）：心理、行为实验、认知偏差、社会故事（暖米白纸感舞台 + 色块插画道具把实验直接演出来）\n"
        "- 若用户输入中指定了 `requiredWorldPreset`，则 `worldPreset` 必须严格遵从该值，不得擅自改回另一套画风。\n\n"
        "硬性门槛：\n"
        "1. 至少 3-6 个核心概念，每个概念的 everydayMetaphor 必须是叫得出日常名字的具体物理对象（按当前选题自然发明最贴切的机械装置、生活器物、流体容器、乐器/器械或场景道具，绝不套用固定陈词滥调）。\n"
        "2. 严禁出现“卡片”“对比框”“柱状图卡片”“流程图节点”等 PPT 词汇。\n"
        "3. 矢量造型友好原则：优先挑选几何轮廓清晰、结构辨识度高的实体器物作为核心道具；尽量避免用抽象悬空人手/复杂人体局部充当主角，优先用物理装置本身的运动把原理演出来。\n"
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
                temperature=0.9 if is_regenerate else None,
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

    raw_preset = str(parsed.get("worldPreset") or "").strip().lower()
    if explicit_preset in ("nocturne", "fable"):
        world_preset = explicit_preset
    else:
        world_preset = raw_preset if raw_preset in ("nocturne", "fable") else _infer_world_preset(topic, style_name, explicit_preset)
    metaphors_raw = parsed.get("conceptMetaphors") if isinstance(parsed, dict) else []
    metaphors: list[dict[str, Any]] = []
    if isinstance(metaphors_raw, list):
        for m in metaphors_raw[:6]:
            if not isinstance(m, dict):
                continue
            metaphors.append(
                {
                    "concept": str(m.get("concept") or "")[:40],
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
            regenerate_attempt=regenerate_attempt,
            locked_metaphors=locked_metaphors,
            direction_hint=direction_hint,
        )["conceptMetaphors"]
    else:
        metaphors = _merge_locked_metaphors(locked_metaphors, metaphors, limit=6)

    return {
        "world_preset": world_preset,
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
) -> list[dict[str, Any]]:
    verify_tag = "知识库证据已关联" if knowledge_mode == "KB" else "公开通识/待核实"
    normalized: list[dict[str, Any]] = []
    total_n = min(5, max(1, len(raw_segments)))

    def _seg_sort_key(pair: tuple[int, Any]) -> tuple[int, int]:
        idx0, seg = pair
        if isinstance(seg, dict) and seg.get("segmentOrder") is not None:
            try:
                return (0, int(seg["segmentOrder"]))
            except (TypeError, ValueError):
                pass
        return (1, idx0)

    ordered_segs = [seg for _, seg in sorted(enumerate(raw_segments), key=_seg_sort_key)]
    for idx, seg in enumerate(ordered_segs[:5], start=1):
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
                        "index": s_i,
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

        sample_times = compute_cinema_sample_times(subs, dur)
        dominant_draw = next((s["drawMode"] for s in subs if s["drawMode"] != "blank"), "concrete_action")
        raw_cite = str(seg.get("citation") or "").strip()[:32]
        if raw_cite == verify_tag:
            raw_cite = ""

        normalized.append(
            {
                "sceneOrder": idx,
                "shotType": _default_shot_type(idx - 1, total_n),
                "cameraMove": "pull_out" if idx == 1 else "push_in",
                "drawMode": dominant_draw,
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
        audio_mode = state.get("audio_mode") or "cinema_sfx"
        aspect_ratio = state.get("aspect_ratio") or "16:9"
        scene_count = int(state.get("scene_count") or (3 if aspect_ratio == "16:9" else 4))
        llm_config = state.get("llm_config")
        usage_records = list(state.get("usage_records") or [])

        # --- V3 16:9 Pure-Caption Cinema Mode ---
        if aspect_ratio == "16:9":
            world_preset = state.get("world_preset") or _infer_world_preset(
                str(state.get("topic") or ""),
                style_name=str(state.get("style_name") or ""),
            )
            metaphors = list(state.get("concept_metaphors") or [])
            visual_bible = str(state.get("visual_bible") or "")
            if llm_config is None:
                segments = _build_deterministic_cinema_segments(
                    topic=str(state.get("topic") or "未命名选题"),
                    facts=facts,
                    concept_metaphors=metaphors,
                    scene_count=scene_count,
                    knowledge_mode=str(state.get("knowledge_mode") or "NONE"),
                )
                return {
                    "scenes": segments,
                    "visual_bible": visual_bible,
                    "world_preset": world_preset,
                    "usage_records": usage_records,
                }

            system_prompt = (
                "你是 16:9 纯无旁白代码知识短片导演。观众读底部一行极简字幕，同时看上方 80% 纯净画面把这句话演出来。\n\n"
                f"请基于给定的 worldPreset（{world_preset}）与 conceptMetaphors，编写 {max(2, min(5, scene_count))} 个【连续电影段落（segments）】，"
                "每段时长 14-26 秒，每段内部撑 3-6 句字幕，禁止 3-4 秒就硬切场景。\n\n"
                "严格输出 JSON：{\"segments\": [...]}\n"
                "每个 segment 包含：\n"
                "- segmentOrder (1..N)\n"
                "- title (段落简短标题，如：单次随机与高尔顿钉板)\n"
                "- durationSec (14.0 - 26.0)\n"
                "- visualStage (本段统一舞台与核心物理道具，全段不硬切)\n"
                "- subtitles (3-6 项，按时间顺序排列)：\n"
                "  - startSec, endSec (单句停留 2.8-5.0s；全片每 20-30s 必须安排一次 2.5-3.5s 的无字幕纯画面揭晓空档)\n"
                "  - text (单行极简电影字幕，10-20 个中文字，口语、有画面感)\n"
                "  - mode (\"center_blank\" 仅用于全片开篇或重大提问留白 | \"bottom\" 底部单行)\n"
                "  - drawMode (\"blank\" | \"concrete_action\" | \"camera_zoom\" | \"split_experiment\" | \"mass_simulation\" | \"curve_reveal\")\n"
                "  - subject (屏上可见的具体日常物体)\n"
                "  - verb (字幕出现后 0.3s 内必须发生的一个具体可见动作；每句只推动画面改变一处)\n"
                "  - camera (如：2.1x 锁定钉尖特写 → 平滑拉远至 1.0x 全景)\n"
                "  - sfxHint (事件音效提示：click / riser / reveal / bass_drop / whoosh / silent)\n"
                "- evidenceIds (字符串数组), citation (出处，无则空串)\n\n"
                "硬性自查（不满足严禁输出）：\n"
                "1. \"blank\"（提问、命名、结论故意不画）约占全片句数的 15%-25%。\n"
                "2. 每一句非 blank 字幕里的核心名词，在 subject 里都能找到对应实体。\n"
                "3. 严禁出现顶部标题盒、STEP 角标、灰卡片、左右文字对比框。\n"
                "4. 矢量画面软约束：优先用本片核心物理道具演动作；若剧情需要“互搓双手/人物动作”等生活比喻，请在 subject/verb 中注明“干净平面剪影矢量插画（清晰五指与轮廓）”，避免复杂 3D 透视解剖特写。\n"
                "仅输出合法 JSON，不要任何解释文字；JSON 字符串值内部严禁使用英文双引号 \"，如需引用请统一用中文「」，严禁出现尾逗号。"
            )
            user_payload = {
                "topic": state.get("topic"),
                "worldPreset": world_preset,
                "styleName": state.get("style_name") or "",
                "visualBible": visual_bible,
                "conceptMetaphors": metaphors,
                "facts": facts[:8],
            }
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
                normalized = _normalize_cinema_segments(raw_segs, knowledge_mode=str(state.get("knowledge_mode") or "NONE"))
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

        # --- Legacy V2 9:16 Portrait Mode ---
        if llm_config is not None:
            style_name = str(state.get("style_name") or "").strip()
            style_meta = state.get("style_meta") or {}
            bg0 = str((style_meta.get("bgStops") or ["#FBF8F1"])[0]).lstrip("#")
            is_light_style = True
            if len(bg0) == 6:
                try:
                    lum = (0.299 * int(bg0[0:2], 16) + 0.587 * int(bg0[2:4], 16) + 0.114 * int(bg0[4:6], 16)) / 255.0
                    is_light_style = lum > 0.52
                except ValueError:
                    is_light_style = True
            if any(k in style_name for k in ("夜曲", "暗调", "蓝图", "黑")):
                is_light_style = False
            elif any(k in style_name for k in ("寓言", "暖纸", "纸感")):
                is_light_style = True

            mother_tone = (
                f"当前所选母版：【寓言 · 暖纸三层视差舞台】（{style_name or '默认暖白纸感'}）"
                if is_light_style
                else f"当前所选母版：【夜曲 · 深邃暗调机制空间】（{style_name or '夜曲暗调电影风'}）"
            )
            system_prompt = (
                "你是抖音 #Vibe知识大赏的顶级视觉短视频导演。\n"
                f"{mother_tone}\n"
                "严格输出 JSON 对象：{\"visualBible\":\"...\",\"scenes\":[...]}\n"
                "每幕包含 sceneOrder, shotType, cameraMove, stepTag, badge, keyword, narration, visualIntent, transitionHint, evidenceIds, citation, beatCount。\n"
                "仅输出合法 JSON。"
            )
            v2_messages = _fit_messages_to_byte_budget(
                system_prompt,
                {"topic": state.get("topic"), "sceneCount": scene_count, "facts": facts},
                max_bytes=22_000,
            )
            client = AsyncLlmClient(llm_config)
            try:
                res = asyncio.run(
                    client.chat(
                        v2_messages,
                        task_label="video_storyboard",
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
                    f"模型返回的分镜 JSON 无法解析，请重试。（{_format_json_parse_error(raw, exc)}）",
                    status_code=502,
                    code="STORYBOARD_PARSE_ERROR",
                    usage_records=usage_records,
                ) from exc

            items = parsed.get("scenes") if isinstance(parsed, dict) else parsed
            visual_bible = str(parsed.get("visualBible") or "").strip()[:300] if isinstance(parsed, dict) else ""
            if not isinstance(items, list) or len(items) < 1:
                raise WorkflowError("模型未返回有效的分镜列表，请重试。", status_code=502, code="STORYBOARD_EMPTY", usage_records=usage_records)
            normalized = []
            total_n = min(8, len(items))
            for i, s in enumerate(items[:8], start=1):
                verify_tag = str(
                    s.get("factVerificationTag")
                    or ("知识库证据已关联" if state.get("knowledge_mode") == "KB" else "公开通识/待核实")
                )
                raw_citation = str(s.get("citation") or "").strip()[:32]
                if raw_citation == verify_tag:
                    raw_citation = ""
                raw_shot = str(s.get("shotType") or "").strip().lower()
                shot_type = raw_shot if raw_shot in VALID_SHOT_TYPES else _default_shot_type(i - 1, total_n)
                raw_cam = str(s.get("cameraMove") or "").strip().lower()
                camera_move = raw_cam if raw_cam in VALID_CAMERA_MOVES else _default_camera_move(i - 1)
                normalized.append(
                    {
                        "sceneOrder": i,
                        "shotType": shot_type,
                        "cameraMove": camera_move,
                        "drawMode": "concrete_action",
                        "stepTag": str(s.get("stepTag") or f"STEP {i:02d}")[:20].upper(),
                        "badge": str(s.get("badge") or f"0{i} · 分镜")[:16],
                        "keyword": str(s.get("keyword") or _extract_keyword(s.get("narration", "")))[:24],
                        "narration": str(s.get("narration") or "").strip()[:120],
                        "visualIntent": str(s.get("visualIntent") or "中段大比例动态视觉演示")[:200],
                        "transitionHint": str(s.get("transitionHint") or "鼓点硬切 + 幕内弹性推入")[:60],
                        "evidenceIds": list(s.get("evidenceIds") or []),
                        "citation": raw_citation,
                        "factVerificationTag": verify_tag,
                        "beatCount": max(4, min(16, int(s.get("beatCount") or 6))),
                        "subtitles": [],
                        "sampleTimes": [],
                    }
                )
            return {"scenes": normalized, "visual_bible": visual_bible, "usage_records": usage_records}

        scenes = _build_deterministic_scenes(
            topic=state.get("topic") or "未命名选题",
            facts=facts,
            audio_mode=audio_mode,
            scene_count=scene_count,
        )
        return {"scenes": scenes, "visual_bible": "", "usage_records": usage_records}

    def layer2_timing(state: StoryboardState) -> StoryboardState:
        audio_mode = state.get("audio_mode") or "cinema_sfx"
        bgm = get_bgm_info(state.get("bgm_id"))
        bpm = int(state.get("bgm_bpm") or bgm["bpm"])
        beat_offset_ms = int(state.get("bgm_beat_offset_ms") if state.get("bgm_beat_offset_ms") is not None else bgm["beatOffsetMs"])
        beat_sec = 60.0 / max(40, min(240, bpm))
        voice_id = state.get("voice_id") or "zh-CN-XiaoxiaoNeural"
        do_tts = bool(state.get("synthesize_tts", False))

        tts_cache_dir = get_video_tmp_dir() / "tts_cache"
        tts_cache_dir.mkdir(parents=True, exist_ok=True)

        timed_scenes: list[dict[str, Any]] = []
        for s in state["scenes"]:
            item = dict(s)
            subs = item.get("subtitles") or []
            if audio_mode == "cinema_sfx":
                max_end = max((_safe_float(x.get("endSec"), 0.0) for x in subs if isinstance(x, dict)), default=0.0)
                dur_sec = round(max(_safe_float(item.get("durationSec"), 14.0), max_end + 0.6), 3)
                item["durationSec"] = dur_sec
                item["audioDurationMs"] = int(round(dur_sec * 1000))
                item["beats"] = compute_scene_beats(dur_sec, bpm, beat_offset_ms)
                item["audioWords"] = []
                item["audioPath"] = ""
                if subs:
                    item["sampleTimes"] = compute_cinema_sample_times(subs, dur_sec)
            elif audio_mode == "beat_sync":
                if subs and item.get("durationSec"):
                    dur_sec = round(float(item["durationSec"]), 3)
                    item["beatCount"] = max(4, int(round(dur_sec / beat_sec)))
                else:
                    beat_count = max(4, min(16, int(item.get("beatCount") or 8)))
                    dur_sec = round(beat_count * beat_sec, 3)
                    item["beatCount"] = beat_count
                item["durationSec"] = dur_sec
                item["audioDurationMs"] = int(round(dur_sec * 1000))
                item["beats"] = compute_scene_beats(dur_sec, bpm, beat_offset_ms)
                item["audioWords"] = []
                item["audioPath"] = ""
            else:
                narration = str(item.get("narration") or "").strip()
                text_hash = hashlib.sha256(f"{voice_id}|{narration}".encode("utf-8")).hexdigest()[:16]
                cached_mp3 = tts_cache_dir / f"{text_hash}.mp3"
                cached_meta = tts_cache_dir / f"{text_hash}.json"

                if do_tts and narration:
                    if cached_mp3.exists() and cached_meta.exists():
                        meta = json.loads(cached_meta.read_text(encoding="utf-8"))
                        item["audioPath"] = str(cached_mp3)
                        item["audioDurationMs"] = int(meta["durationMs"])
                        item["durationSec"] = round(int(meta["durationMs"]) / 1000.0, 3)
                        item["audioWords"] = meta.get("words") or []
                    else:
                        tts_res = None
                        for _attempt in range(2):
                            try:
                                tts_res = asyncio.run(synthesize_speech(text=narration, voice=voice_id))
                                break
                            except Exception:
                                tts_res = None
                        if tts_res:
                            cached_mp3.write_bytes(base64.b64decode(tts_res["audioBase64"]))
                            cached_meta.write_text(
                                json.dumps({"durationMs": tts_res["durationMs"], "words": tts_res["words"]}, ensure_ascii=False),
                                encoding="utf-8",
                            )
                            item["audioPath"] = str(cached_mp3)
                            item["audioDurationMs"] = int(tts_res["durationMs"])
                            item["durationSec"] = round(int(tts_res["durationMs"]) / 1000.0, 3)
                            item["audioWords"] = tts_res["words"]
                        else:
                            est_ms = max(2400, int(len(narration) * 230))
                            item["audioPath"] = ""
                            item["audioDurationMs"] = est_ms
                            item["durationSec"] = round(est_ms / 1000.0, 3)
                            item["audioWords"] = _synthetic_words(narration, est_ms)
                else:
                    est_ms = max(2400, int(len(narration) * 230))
                    item["audioPath"] = ""
                    item["audioDurationMs"] = est_ms
                    item["durationSec"] = round(est_ms / 1000.0, 3)
                    item["audioWords"] = _synthetic_words(narration, est_ms)

                item["beats"] = compute_scene_beats(item["durationSec"], bpm, beat_offset_ms)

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


def _synthetic_words(text: str, total_ms: int) -> list[dict[str, Any]]:
    chunks = [c for c in re.findall(r"[\u4e00-\u9fff]{1,3}|[A-Za-z0-9.%+-]+", text) if c]
    if not chunks:
        return []
    step = max(120, int((total_ms - 200) / len(chunks)))
    words = []
    for i, chunk in enumerate(chunks):
        words.append({"offsetMs": i * step, "durationMs": max(100, step - 20), "text": chunk})
    return words


def refresh_scene_timing(
    *,
    audio_mode: str,
    narration: str,
    beat_count: int = 8,
    bgm_bpm: int = 120,
    bgm_beat_offset_ms: int = 0,
    voice_id: str = "zh-CN-XiaoxiaoNeural",
    synthesize_tts: bool = True,
    subtitles: list[dict[str, Any]] | None = None,
    duration_sec: float | None = None,
) -> dict[str, Any]:
    """Recomputes single-scene timing after copy/subtitles/beat edits."""
    bpm = max(40, min(240, int(bgm_bpm or 120)))
    offset_ms = max(0, int(bgm_beat_offset_ms or 0))
    if audio_mode == "cinema_sfx":
        subs = list(subtitles or [])
        max_end = max((_safe_float(s.get("endSec"), 0.0) for s in subs if isinstance(s, dict)), default=0.0)
        dur = round(max(4.0, _safe_float(duration_sec, 0.0), max_end + 0.6), 3)
        return {
            "beatCount": max(4, int(round(dur * 2))),
            "durationSec": dur,
            "audioDurationMs": int(round(dur * 1000)),
            "beats": compute_scene_beats(dur, bpm, offset_ms),
            "sampleTimes": compute_cinema_sample_times(subs, dur) if subs else [],
            "audioWords": [],
            "audioPath": "",
        }
    if audio_mode == "beat_sync":
        bc = max(4, min(16, int(beat_count or 8)))
        dur_sec = round(bc * (60.0 / bpm), 3)
        return {
            "beatCount": bc,
            "durationSec": dur_sec,
            "audioDurationMs": int(round(dur_sec * 1000)),
            "beats": compute_scene_beats(dur_sec, bpm, offset_ms),
            "audioWords": [],
            "audioPath": "",
        }

    clean_nar = str(narration or "").strip()
    tts_cache_dir = get_video_tmp_dir() / "tts_cache"
    tts_cache_dir.mkdir(parents=True, exist_ok=True)
    text_hash = hashlib.sha256(f"{voice_id}|{clean_nar}".encode("utf-8")).hexdigest()[:16]
    cached_mp3 = tts_cache_dir / f"{text_hash}.mp3"
    cached_meta = tts_cache_dir / f"{text_hash}.json"

    audio_path = ""
    audio_ms = max(2400, int(len(clean_nar) * 230))
    words: list[dict[str, Any]] = []

    if synthesize_tts and clean_nar:
        if cached_mp3.exists() and cached_meta.exists():
            meta = json.loads(cached_meta.read_text(encoding="utf-8"))
            audio_path = str(cached_mp3)
            audio_ms = int(meta["durationMs"])
            words = meta.get("words") or []
        else:
            tts_res = None
            for _attempt in range(2):
                try:
                    tts_res = asyncio.run(synthesize_speech(text=clean_nar, voice=voice_id))
                    break
                except Exception:
                    tts_res = None
            if tts_res:
                cached_mp3.write_bytes(base64.b64decode(tts_res["audioBase64"]))
                cached_meta.write_text(
                    json.dumps({"durationMs": tts_res["durationMs"], "words": tts_res["words"]}, ensure_ascii=False),
                    encoding="utf-8",
                )
                audio_path = str(cached_mp3)
                audio_ms = int(tts_res["durationMs"])
                words = tts_res["words"]
            else:
                words = _synthetic_words(clean_nar, audio_ms)
    else:
        words = _synthetic_words(clean_nar, audio_ms)

    dur_sec = round(audio_ms / 1000.0, 3)
    return {
        "beatCount": max(4, min(16, int(beat_count or 8))),
        "durationSec": dur_sec,
        "audioDurationMs": audio_ms,
        "beats": compute_scene_beats(dur_sec, bpm, offset_ms),
        "audioWords": words,
        "audioPath": audio_path,
    }


def run_concepts_pipeline(
    *,
    topic: str,
    knowledge_mode: str,
    reference_text: str = "",
    user_id: int | None = None,
    kb_sources: list[dict[str, Any]] | None = None,
    style_name: str = "",
    world_preset: str = "",
    direction_hint: str = "",
    avoid_metaphors: list[str] | None = None,
    locked_metaphors: list[dict[str, Any]] | None = None,
    regenerate_attempt: int = 0,
    llm_config: LlmConfig | None = None,
    rag_retriever: RagRetrieverFn | None = None,
) -> dict[str, Any]:
    """Node 0 + Node 1A standalone pipeline for user review/editing of everyday concrete metaphors."""
    base_state: StoryboardState = {
        "topic": topic,
        "knowledge_mode": knowledge_mode,
        "reference_text": reference_text,
        "user_id": user_id,
        "kb_sources": kb_sources,
        "style_name": style_name,
        "world_preset": world_preset,
        "direction_hint": direction_hint,
        "avoid_metaphors": list(avoid_metaphors or []),
        "locked_metaphors": list(locked_metaphors or []),
        "regenerate_attempt": max(0, int(regenerate_attempt or 0)),
        "llm_config": llm_config,
        "usage_records": [],
    }
    fact_bundle = _run_layer0_facts(base_state, rag_retriever=rag_retriever)
    base_state["fact_bundle"] = fact_bundle
    concepts = _run_layer1a_concepts(base_state)
    return {
        "factBundle": fact_bundle,
        "worldPreset": concepts.get("world_preset", "nocturne"),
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
    audio_mode: str = "cinema_sfx",
    aspect_ratio: str = "16:9",
    world_preset: str = "",
    concept_metaphors: list[dict[str, Any]] | None = None,
    skip_concepts: bool = False,
    visual_bible: str = "",
    reference_text: str = "",
    user_id: int | None = None,
    kb_sources: list[dict[str, Any]] | None = None,
    bgm_id: str = "",
    bgm_bpm: int | None = None,
    bgm_beat_offset_ms: int | None = None,
    voice_id: str = "zh-CN-XiaoxiaoNeural",
    scene_count: int = 3,
    synthesize_tts: bool = False,
    style_name: str = "",
    style_meta: dict[str, Any] | None = None,
    llm_config: LlmConfig | None = None,
    rag_retriever: RagRetrieverFn | None = None,
) -> dict[str, Any]:
    if audio_mode not in VALID_AUDIO_MODES:
        raise WorkflowError(
            "audio_mode 必须为 cinema_sfx、beat_sync 或 narrated。",
            status_code=400,
            code="INVALID_AUDIO_MODE",
        )
    bgm = get_bgm_info(bgm_id)
    compiled = _build_storyboard_graph(rag_retriever=rag_retriever)
    final_state = compiled.invoke(
        {
            "topic": topic,
            "knowledge_mode": knowledge_mode,
            "audio_mode": audio_mode,
            "aspect_ratio": aspect_ratio or "16:9",
            "world_preset": world_preset,
            "concept_metaphors": list(concept_metaphors or []),
            "skip_concepts": bool(skip_concepts),
            "visual_bible": visual_bible,
            "reference_text": reference_text,
            "user_id": user_id,
            "kb_sources": kb_sources,
            "bgm_id": bgm["id"],
            "bgm_bpm": int(bgm_bpm or bgm["bpm"]),
            "bgm_beat_offset_ms": int(bgm_beat_offset_ms if bgm_beat_offset_ms is not None else bgm["beatOffsetMs"]),
            "voice_id": voice_id,
            "scene_count": scene_count,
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
