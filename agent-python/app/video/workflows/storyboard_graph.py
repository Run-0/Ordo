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
    content_track: str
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
VALID_AUDIO_MODES = ("cinema_sfx", "beat_sync", "narrated")
VALID_CONTENT_TRACKS = ("business_data", "tech_architecture", "thinking_cards")
FORBIDDEN_PPT_TERMS: tuple[str, ...] = ()


def _normalize_content_track(val: Any) -> str:
    clean = str(val or "").strip().lower()
    return clean if clean in VALID_CONTENT_TRACKS else "business_data"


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
    ("单笔经济账与瀑布拆解流", "优先拆解单价构成、固定/变动成本、盈亏平衡点与净利留存，用大数字滚动和横向成本拆解条把账算明白"),
    ("双模型对照与效率差流", "把传统方案与新模式并排摆上双栏 KPI 对比卡，突出面积、人效、毛利或延迟的数量级差异"),
    ("趋势拐点与规模复利流", "用双折线趋势图或柱状排行揭示临界点、复购率、规模效应与边际成本曲线拐点"),
    ("结构化结论与极简清单流", "提炼 3–4 条可记忆的核心判断，用 Apple 发布会级大字动效与编号要点卡片利落收束"),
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
    content_track: str = "business_data",
    regenerate_attempt: int = 0,
    locked_metaphors: list[dict[str, Any]] | None = None,
    direction_hint: str = "",
) -> dict[str, Any]:
    track = _normalize_content_track(content_track)
    preset = _infer_world_preset(topic, style_name=style_name, explicit=explicit_preset)
    locked_norm = _normalize_locked_metaphors(locked_metaphors)
    metaphors: list[dict[str, Any]] = []
    if track == "tech_architecture":
        sample_objects = (
            ("请求链路与分层架构图", "客户端 → 网关 → 缓存 → 数据库 4 节点动态脉冲流动", "数据包流向与瓶颈位置一眼看清"),
            ("双方案性能对比卡", "传统同步方案 vs 优化并发方案延迟与吞吐指标", "数量级差异比纯文字讲解直观十倍"),
            ("负载与延迟趋势图", "并发 QPS 攀升时 P99 延迟双折线拐点标注", "精准揭示临界阈值与优化收益"),
        )
        thesis = f"{topic[:24]}：看懂核心链路与瓶颈拐点"
        aha = "动态数据包穿过架构节点后，优化曲线在高并发区平稳贴地"
    elif track == "thinking_cards":
        sample_objects = (
            ("核心论点大字开篇", "居中高对比度标题 + 关键问题留白定格", "先抓住注意力，再展开结构化框架"),
            ("三步方法论要点清单", "编号徽章 + 粗体原则 + 一句话行动说明", "信息密度高、记忆成本低，方便截屏收藏"),
            ("常见误区 vs 正确做法", "双栏对照卡片突出关键认知差异", "一眼分清低效习惯与高杠杆动作"),
        )
        thesis = f"{topic[:24]}：拆成 3 个可直接照做的框架"
        aha = "从模糊直觉切换到清晰编号清单，结论简洁有力"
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

    if track == "business_data" and any(k in topic for k in ("咖啡", "9.9", "饮品", "奶茶")):
        concepts_seed = ["单杯到底赚多少钱？", "快取模型改写了什么？", "规模拐点与复购护城河"]
        for i, c_title in enumerate(concepts_seed):
            obj_name, anchor, why = sample_objects[i % len(sample_objects)]
            metaphors.append({
                "concept": c_title,
                "everydayMetaphor": obj_name,
                "visualAnchor": anchor,
                "whyItClicks": why,
                "locked": False,
            })
    else:
        src_facts = facts[:3] if facts else [{"claim": topic}, {"claim": "关键差异对比"}, {"claim": "拐点与行动结论"}]
        for i, f in enumerate(src_facts):
            obj_name, anchor, why = sample_objects[i % len(sample_objects)]
            metaphors.append({
                "concept": _extract_keyword(str(f.get("claim") or f"核心模块 {i + 1}"), f"核心模块 {i + 1}"),
                "everydayMetaphor": obj_name,
                "visualAnchor": anchor,
                "whyItClicks": why,
                "locked": False,
            })

    merged_metaphors = _merge_locked_metaphors(locked_norm, metaphors, limit=6)
    hint_tag = f"（结合方向：{direction_hint.strip()[:28]}）" if direction_hint.strip() else ""
    track_label = {"business_data": "商业与数据对比", "tech_architecture": "技术与原理拆解", "thinking_cards": "思维模型与干货"}.get(track, "商业与数据对比")
    return {
        "worldPreset": preset,
        "oneLineThesis": thesis,
        "ahaMoment": aha,
        "visualBible": (
            f"采用{'经济学人暖纸杂志风' if preset == 'fable' else '深空金融终端风'} · {track_label}{hint_tag}。"
            "全程使用高对比度磨砂数据卡、大数字滚动、成本拆解条与平滑趋势折线；"
            "严格保持单屏一个主视觉模块、右上角标注数据口径角标、底部 80%–95% 留给单行电影字幕。"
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
) -> list[dict[str, Any]]:
    track = _normalize_content_track(content_track)
    target = max(2, min(5, scene_count or 3))
    verify_tag = "知识库证据已关联" if knowledge_mode == "KB" else "行业测算示意"
    is_coffee = any(k in topic for k in ("咖啡", "9.9", "饮品", "奶茶"))

    if track == "business_data" and is_coffee:
        presets = [
            (
                "单杯成本拆解",
                "cost_breakdown",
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
                "compare_cards",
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
                "trend_chart",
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
            segments.append({
                "sceneOrder": idx + 1,
                "shotType": _default_shot_type(idx, target),
                "cameraMove": "steady_pulse",
                "drawMode": dmode,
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
        segments.append({
            "sceneOrder": idx + 1,
            "shotType": _default_shot_type(idx, target),
            "cameraMove": "steady_pulse",
            "drawMode": subs[1]["drawMode"] if len(subs) > 1 else "metric_hero",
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

    track = _normalize_content_track(state.get("content_track"))
    if llm_config is None:
        det = _build_deterministic_concepts(
            topic=topic,
            facts=facts,
            style_name=style_name,
            explicit_preset=explicit_preset,
            content_track=track,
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
        creative_lens_block = f"本轮强制策划视角（第 {max(1, regenerate_attempt)} 次重规划）：【{lens_name}】——{lens_desc}。"
        regen_rules = (
            "\n\n【重新规划防重复铁律】\n"
            "- 用户正在点击「重新规划」寻找全新的论点拆解与图表组合。\n"
            "- 严禁复述 `avoidMetaphors` 里已否决的结构或文案，请换一个更锐利的分析切角。\n"
            "- 若提供了 `directionHint`，必须将其视为最高优先级规划方向。\n"
            "- 若提供了 `lockedMetaphors`，必须原样保留这些已锁定卡片，并围绕它们补全其余未锁定模块。"
        )

    track_guidance = {
        "business_data": "聚焦商业与数据对比：拆解单价/成本瀑布条、双栏商业模式 KPI 对比卡、规模效应与复购趋势折线图。有参考资料/知识库数字时严格引用原文；无财报时可做合理行业测算并明确标注「行业测算示意」。",
        "tech_architecture": "聚焦技术与原理拆解：拆解分层架构节点与动态数据流、传统 vs 优化方案性能对比卡、QPS/延迟拐点折线图。",
        "thinking_cards": "聚焦思维模型与干货卡片：提炼高冲击大字开篇、3–5 步编号要点清单、常见误区 vs 正确做法双栏对比卡。",
    }[track]

    system_prompt = (
        "你是 16:9 信息动效短片（对标 Bloomberg / Apple 发布会 / ByteByteGo）的内容总策划与数据视觉导演。\n"
        f"当前赛道：{track} —— {track_guidance}\n"
        "核心法则：代码天生擅长排版、数字、图表、连线与精准动效，绝不安排手绘人物、人脸、手掌或复杂写实物体。\n\n"
        "请根据选题与事实包，输出严格 JSON：\n"
        "{\n"
        "  \"worldPreset\": \"nocturne\" | \"fable\",\n"
        "  \"oneLineThesis\": \"一句话核心论点（<=28字）\",\n"
        "  \"ahaMoment\": \"全片最让人恍然大悟的数据反转或结构结论是什么\",\n"
        "  \"visualBible\": \"全片统一的排版视觉基调、主色、核心数据口径与图表节奏（80-150字）\",\n"
        "  \"conceptMetaphors\": [\n"
        "    {\n"
        "      \"concept\": \"本段核心拆解维度/论点标题\",\n"
        "      \"everydayMetaphor\": \"推荐视觉模块（如：大数字滚动+横向成本拆解条 / 双栏商业模式对比卡 / 规模趋势双折线图 / 分层架构数据流 / 编号要点清单）\",\n"
        "      \"visualAnchor\": \"具体要上屏的数字、对比项、节点清单或关键标注（无真财报时注明『行业测算示意』）\",\n"
        "      \"whyItClicks\": \"观众一眼看懂这个图表或结构后的认知反转\"\n"
        "    }\n"
        "  ]\n"
        "}\n\n"
        "选择风格基调规则：\n"
        "- nocturne（深空金融终端风/工程蓝图风）：商业数据对比、财经拆解、科技架构（深石板蓝/石墨底 + 磨砂卡片 + 琥珀金或薄荷绿焦点）\n"
        "- fable（经济学人暖纸杂志风）：人文认知、极简思维框架、清爽刊物感（暖米白纸底 + 深墨排印 + 朱砂红重点）\n"
        "- 若用户输入中指定了 `requiredWorldPreset`，则 `worldPreset` 必须严格遵从该值。\n\n"
        "硬性门槛：\n"
        "1. 产出 3–5 个模块，信息层级清晰，每屏只聚焦 1 个主视觉模块，禁止塞满长段小字。\n"
        "2. 严禁虚构权威财报出处；无用户数据时使用合理估算值并明确写明「行业测算示意」。\n"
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
            content_track=track,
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

        # --- V3 16:9 Pure-Caption Motion Graphics Mode ---
        if aspect_ratio == "16:9":
            track = _normalize_content_track(state.get("content_track"))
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
                    content_track=track,
                )
                return {
                    "scenes": segments,
                    "visual_bible": visual_bible,
                    "world_preset": world_preset,
                    "usage_records": usage_records,
                }

            system_prompt = (
                "你是 16:9 信息动效短片导演（对标 Bloomberg / Apple 发布会 / ByteByteGo）。"
                f"当前内容模板：{track}。观众读底部单行极简字幕，同时看上方 80% 高质感数据图表、对比卡片或大字动效清晰演化。\n\n"
                f"请基于给定的 worldPreset（{world_preset}）与 conceptMetaphors，编写 {max(2, min(5, scene_count))} 个【连续信息动效段落（segments）】，"
                "每段时长 14-22 秒，每段围绕 1 个核心视觉模块演进 3-5 句短字幕，禁止 3-4 秒就硬切。\n\n"
                "严格输出 JSON：{\"segments\": [...]}\n"
                "每个 segment 包含：\n"
                "- segmentOrder (1..N)\n"
                "- title (段落简短标题，如：单杯成本拆解)\n"
                "- durationSec (14.0 - 22.0)\n"
                "- visualStage (本段核心图表/卡片模块与具体数据清单，无财报时注明行业测算示意)\n"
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
                "2. 禁止规划手绘人物、人脸、手掌或复杂写实物体。\n"
                "3. 仅输出合法 JSON，不要任何解释文字；JSON 字符串值内部严禁使用英文双引号 \"，如需引用请统一用中文「」，严禁尾逗号。"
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
    content_track: str = "business_data",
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
    """Node 0 + Node 1A standalone pipeline for user review/editing of thesis and visual module plan."""
    base_state: StoryboardState = {
        "topic": topic,
        "knowledge_mode": knowledge_mode,
        "content_track": _normalize_content_track(content_track),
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
    content_track: str = "business_data",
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
            "content_track": _normalize_content_track(content_track),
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
