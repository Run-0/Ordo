from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any, Callable, TypedDict

from langgraph.graph import END, START, StateGraph

from app.llm.client import AsyncLlmClient, LlmConfig, WorkflowError
from app.video.renderer_client import RenderWorkerError, SkiaRenderClient
from app.video.storage import get_video_tmp_dir
from app.video.styles.builtins import get_builtin_style
from app.video.workflows.cue_blocks import (
    build_locked_cue_context,
    extract_updated_cue_blocks,
    normalize_cue_indices,
    normalize_generated_cue_document,
    parse_cue_document,
    resolve_cue_sample_times,
    splice_locked_cue_blocks,
)
from app.video.workflows.scene_templates import generate_deterministic_cinema_16x9_code
from app.video.workflows.shot_recipes import CONCRETE_VISUAL_MODES, build_scene_recipe_rule
from app.video.workflows.storyboard_graph import _safe_float, extract_json_object

VlmReviewFn = Callable[[Path, str, dict[str, Any]], dict[str, Any]]
_THINK_BLOCK_RE = re.compile(r"<think>[\s\S]*?</think>", re.IGNORECASE)
_SR_MARKER_RE = re.compile(r"<<<<<<<\s*SEARCH\b")
_SR_BLOCK_RE = re.compile(
    r"<<<<<<<\s*SEARCH\s*\n([\s\S]*?)\n=======\s*\n([\s\S]*?)\n>>>>>>>\s*REPLACE",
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

    candidates = [round(max(0.05, min(duration - 0.05, duration * frac)), 3) for frac in (0.08, 0.22, 0.38, 0.54, 0.72, 0.90)]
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


class SceneCodeState(TypedDict, total=False):
    scene: dict[str, Any]
    scene_index: int
    total_scenes: int
    aspect_ratio: str
    content_track: str
    visual_mode: str
    world_preset: str
    concept_metaphors: list[dict[str, Any]]
    visual_bible: str
    prev_scene_summary: str
    style_markdown: str
    style_meta: dict[str, Any]
    audio_mode: str
    burn_subtitles: bool
    instruction: str
    existing_code: str
    selected_cue_indices: list[int]
    locked_cue_mode: bool
    legacy_cue_lock: bool
    edit_memory_positive: list[str]
    edit_memory_negative: list[str]
    force_whole_output: bool
    patch_error: str
    patch_retries: int
    qc_attempts: int
    preview_warning: str
    max_retries: int
    attempt: int
    code: str
    feedback: str
    qc_report: dict[str, Any]
    vlm_report: dict[str, Any]
    sfx_events: list[dict[str, Any]]
    keyframes: list[str]
    contact_sheet_path: str
    blind_contact_sheet_path: str
    vlm_anchor_sheet_path: str
    preview_clip_path: str
    status: str  # CODE_READY | QC_WARN | QC_FAILED
    work_dir: str
    llm_config: LlmConfig | None
    vlm_config: LlmConfig | None
    usage_records: list[dict[str, Any]]


def _trim_sub_brief_to_budget(sub_brief: list[dict[str, Any]], max_json_chars: int = 1400) -> str:
    items = [dict(x) for x in sub_brief]
    raw = json.dumps(items, ensure_ascii=False)
    if len(raw) <= max_json_chars:
        return raw
    for verb_lim, subj_lim in ((64, 36), (36, 24), (20, 16)):
        for it in items:
            it["verb"] = str(it.get("verb") or "")[:verb_lim]
            it["subject"] = str(it.get("subject") or "")[:subj_lim]
        raw = json.dumps(items, ensure_ascii=False)
        if len(raw) <= max_json_chars:
            return raw
    while len(items) > 1 and len(json.dumps(items, ensure_ascii=False)) > max_json_chars:
        items.pop()
    return json.dumps(items, ensure_ascii=False)


def _utf8_msg_bytes(messages: list[dict[str, str]]) -> int:
    return len(json.dumps(messages, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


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


def _fit_scene_messages_to_byte_budget(
    system_prompt: str,
    *,
    header: str,
    visual_bible: str,
    metaphors: list[dict[str, Any]],
    prev_summary: str,
    style_md: str,
    brief_label: str,
    brief_obj: dict[str, Any],
    instruction: str,
    feedback: str,
    existing_code: str = "",
    edit_memory_positive: list[str] | None = None,
    edit_memory_negative: list[str] | None = None,
    max_bytes: int | None = None,
    scene_index: int = 0,
) -> list[dict[str, str]]:
    """Progressively trims optional context; NEVER silently drops existing_code or user instructions."""
    vb = visual_bible[:600]
    ps = prev_summary[:500]
    sm = style_md[:2400]
    ins = instruction[:2000]
    fb = feedback[:1200]
    ec = str(existing_code or "").strip()
    mem_pos = [str(x).strip()[:280] for x in (edit_memory_positive or []) if str(x or "").strip()][:5]
    mem_neg = [str(x).strip()[:280] for x in (edit_memory_negative or []) if str(x or "").strip()][:3]
    budget = max_bytes if max_bytes is not None else (58_000 if ec else 22_000)
    mp = json.loads(json.dumps(metaphors[:10], ensure_ascii=False))
    brief = json.loads(json.dumps(brief_obj, ensure_ascii=False))

    def _build() -> list[dict[str, str]]:
        parts = [header]
        if vb:
            parts.append(f"全片视觉圣经：{vb}\n")
        if mp:
            parts.append(f"核心日常具象物：{json.dumps(mp, ensure_ascii=False)}\n")
        if ps:
            parts.append(f"上一段衔接：{ps}\n")
        if sm:
            parts.append(f"<style_spec>\n{sm}\n</style_spec>\n")
        parts.append(f"{brief_label}{json.dumps(brief, ensure_ascii=False)}\n")
        if mem_pos:
            lines = "\n".join(f"- {item}" for item in mem_pos)
            parts.append(
                "<edit_memory_positive>\n"
                "本段历史已确认生效的微调要求（除非本轮明确要求推翻，否则必须保留）：\n"
                f"{lines}\n"
                "</edit_memory_positive>\n"
            )
        if mem_neg:
            lines = "\n".join(f"- {item}" for item in mem_neg)
            parts.append(
                "<edit_memory_negative>\n"
                "本段历史已否决或触发报错/慢帧的避坑清单（严禁重复）：\n"
                f"{lines}\n"
                "</edit_memory_negative>\n"
            )
        if ec:
            parts.append(f"<existing_code>\n{ec}\n</existing_code>\n")
        if ins:
            parts.append(f"用户微调指令：{ins}\n")
        if fb:
            parts.append(f"上一轮质检/VLM盲测缺陷清单（必须逐项修复）：{fb}\n")
        return [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": "".join(parts)},
        ]

    msgs = _build()
    if _utf8_msg_bytes(msgs) <= budget:
        return msgs

    for lim in (1200, 600, 300, 0):
        sm = style_md[:lim]
        msgs = _build()
        if _utf8_msg_bytes(msgs) <= budget:
            return msgs

    for lim in (240, 120, 0):
        ps = prev_summary[:lim]
        msgs = _build()
        if _utf8_msg_bytes(msgs) <= budget:
            return msgs

    if mp:
        for m in mp:
            if isinstance(m, dict):
                m.pop("whyItClicks", None)
                if "visualAnchor" in m:
                    m["visualAnchor"] = str(m.get("visualAnchor") or "")[:40]
        msgs = _build()
        if _utf8_msg_bytes(msgs) <= budget:
            return msgs
        for count in (3, 1, 0):
            if count == 0:
                mp = []
            elif 0 <= scene_index < len(mp):
                current_m = mp[scene_index]
                others = [m for idx_m, m in enumerate(mp) if idx_m != scene_index]
                mp = [current_m, *others[: max(0, count - 1)]]
            else:
                mp = mp[:count]
            msgs = _build()
            if _utf8_msg_bytes(msgs) <= budget:
                return msgs

    for lim in (200, 80, 0):
        vb = visual_bible[:lim]
        msgs = _build()
        if _utf8_msg_bytes(msgs) <= budget:
            return msgs

    for pos_cnt, neg_cnt in ((3, 2), (2, 1), (0, 0)):
        mem_pos = mem_pos[:pos_cnt]
        mem_neg = mem_neg[:neg_cnt]
        msgs = _build()
        if _utf8_msg_bytes(msgs) <= budget:
            return msgs

    subs = brief.get("subtitles")
    if isinstance(subs, list):
        for verb_lim, cam_lim in ((50, 24), (24, 16), (0, 0)):
            for s in subs:
                if isinstance(s, dict):
                    if verb_lim == 0:
                        s.pop("verb", None)
                    elif "verb" in s:
                        s["verb"] = str(s.get("verb") or "")[:verb_lim]
                    if cam_lim == 0:
                        s.pop("camera", None)
                    elif "camera" in s:
                        s["camera"] = str(s.get("camera") or "")[:cam_lim]
            msgs = _build()
            if _utf8_msg_bytes(msgs) <= budget:
                return msgs

    for lim in (600, 300, 160):
        fb = feedback[:lim]
        msgs = _build()
        if _utf8_msg_bytes(msgs) <= budget:
            return msgs

    # Never silently drop or truncate existing_code in partial-edit mode!
    if ec and _utf8_msg_bytes(msgs) > budget:
        raise WorkflowError(
            "当前单段代码与微调上下文超出 64KB 安全上限，为防止误删原画面已拦截。请精简微调指令或改用「整段重写」。",
            status_code=400,
            code="SCENE_CODE_CONTEXT_TOO_LARGE",
        )

    for lim in (800, 360, 160):
        ins = instruction[:lim]
        msgs = _build()
        if _utf8_msg_bytes(msgs) <= budget:
            return msgs
    return _build()


def _resolve_dimensions(aspect_ratio: str) -> tuple[int, int]:
    del aspect_ratio
    return (1920, 1080)


def _resolve_theme_tone(style_meta: dict[str, Any] | None, world_preset: str) -> tuple[bool, str]:
    meta = style_meta if isinstance(style_meta, dict) else {}
    bg_stops = meta.get("bgStops")
    is_light: bool | None = None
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


def _encode_vlm_sheet_data_url(contact_sheet_path: Path) -> str:
    """Encodes VLM contact sheet as a data URL, transcoding legacy >900KB PNGs via ffmpeg to JPEG."""
    raw = contact_sheet_path.read_bytes()
    suffix = contact_sheet_path.suffix.lower()
    mime = "image/jpeg" if suffix in (".jpg", ".jpeg") else "image/png"

    if mime != "image/jpeg" and len(raw) > 900_000:
        from app.video.audio.mux import resolve_ffmpeg_bin

        ffmpeg_bin = resolve_ffmpeg_bin()
        if ffmpeg_bin:
            try:
                proc = subprocess.run(
                    [
                        ffmpeg_bin,
                        "-hide_banner",
                        "-loglevel",
                        "error",
                        "-y",
                        "-i",
                        str(contact_sheet_path),
                        "-frames:v",
                        "1",
                        "-f",
                        "image2pipe",
                        "-vcodec",
                        "mjpeg",
                        "-q:v",
                        "4",
                        "pipe:1",
                    ],
                    capture_output=True,
                    timeout=15,
                    check=False,
                )
                if proc.returncode == 0 and len(proc.stdout) > 1000 and len(proc.stdout) < len(raw):
                    raw = proc.stdout
                    mime = "image/jpeg"
            except Exception:
                pass

    b64 = base64.b64encode(raw).decode("ascii")
    return f"data:{mime};base64,{b64}"


def _default_vlm_review(
    contact_sheet_path: Path,
    style_markdown: str,
    scene: dict[str, Any],
    vlm_config: LlmConfig | None,
    *,
    is_blind_16x9: bool = True,
) -> dict[str, Any]:
    """
    Level 2 VLM review:
    - V3 16:9 cinema mode: subtitle-free 6-frame 3x2 contact sheet blind 4-question director audit.
    - Legacy V2 9:16 mode: 3-frame contact sheet review.
    Zero-cost pass-through when `vlm_config` is not configured.
    """
    if vlm_config is None or not contact_sheet_path.exists():
        return {
            "enabled": False,
            "passed": True,
            "severity": "none",
            "defects": [],
            "notes": ["未配置视觉审片模型，建议人工抽查 6 帧关键帧拼图后决定是否重写"],
        }

    data_url = _encode_vlm_sheet_data_url(contact_sheet_path)
    try:
        client = AsyncLlmClient(vlm_config)
        if is_blind_16x9:
            sys_prompt = (
                "你是 16:9 信息动效短片视觉总监（对标 Bloomberg / Apple 发布会 / ByteByteGo），正在做“6 帧无字幕拼图排版与可读性审计”。\n"
                "图中已叠加仅用于审片的极淡坐标锚点参考线（蓝虚线为 x=220/960/1700 与 y=420 中心线，红虚线为 y=840 底部字幕警戒线），"
                "切勿把参考线误判为画面缺陷，而是借助它们给出精确的坐标与间距修正指令。\n"
                "请看这 6 帧无字幕拼图，对照分镜意图严格排查五个硬问题：\n"
                "1. 【排版对齐与层级】标题、大数字、图表、对比卡、角标是否整齐对齐且留白充足？有无拥挤、截断或廉价简笔画？\n"
                "2. 【数值可读与对比度】深浅底上文字与数字对比度是否足够清晰？有无文字互相重叠或超出安全区？\n"
                "3. 【字幕带隔离】内容底边是否控制在 y <= 840 红虚线以上，不侵入底部 80%–95% 字幕带？\n"
                "4. 【动效推进】相邻帧之间，大数字滚动、成本条分段展开、折线轨迹显影或对比卡片入场是否清晰可见？\n"
                "5. 【数据口径角标】若为测算数据，角落是否安静标明口径说明而不喧宾夺主？\n\n"
                "严重度分级与聚焦铁律：\n"
                "- `critical`：仅用于硬伤（文字重叠/裁切/低对比度看不清、严重侵入字幕带、全程完全静止、主体空屏）；存在 `critical` 才设 `passed: false`。\n"
                "- `warn`：仅剩轻微间距或配色润色建议时，直接设 `passed: true` 放行。\n"
                "- `defects` 最多只列 **Top 3 最优先核心问题**。\n\n"
                "严格输出 JSON：\n"
                "{\"passed\": true|false, \"severity\": \"none\"|\"warn\"|\"critical\", "
                "\"defects\": [{\"frame\": \"02\", \"issue\": \"具体排版/数据可读性问题（<=40字）\", \"fixInstruction\": \"精确坐标/字号/间距/lib组件修改指令\"}], "
                "\"feedback\": \"汇总给下一轮代码生成的精简修改清单（<=200字）\"}"
            )
            sub_brief = [
                {
                    "t": f"{s.get('startSec', 0)}-{s.get('endSec', 0)}s",
                    "drawMode": s.get("drawMode", ""),
                    "subject": s.get("subject", ""),
                    "verb": s.get("verb", ""),
                }
                for s in (scene.get("subtitles") or [])[:6]
                if isinstance(s, dict)
            ]
            user_text = (
                f"段落舞台：{scene.get('visualIntent', '')}\n"
                f"逐句画面预期：{_trim_sub_brief_to_budget(sub_brief, 1400)}\n"
                f"<style_spec>\n{style_markdown[:1000]}\n</style_spec>"
            )
        else:
            sys_prompt = (
                "你是短视频画面质检员。请审查这张由 20%/50%/80% 时刻拼成的三联图，仅检查严重视觉缺陷："
                "1) 实心图形是否遮挡文字；2) 文字与背景对比度是否过低；3) 是否严重偏离 <style_spec>。"
                "仅返回 JSON：{\"passed\":true/false,\"severity\":\"none|warn|critical\",\"feedback\":\"...\"}"
            )
            user_text = f"分镜意图：{scene.get('visualIntent', '')}\n<style_spec>\n{style_markdown[:1500]}\n</style_spec>"

        res = asyncio.run(
            client.chat(
                [
                    {"role": "system", "content": sys_prompt},
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": user_text},
                            {"type": "image_url", "image_url": {"url": data_url}},
                        ],
                    },
                ],
                task_label="video_vlm_qc",
            )
        )
        parsed = extract_json_object(res.content)
        defects = parsed.get("defects") if isinstance(parsed.get("defects"), list) else []
        usage_record = {
            "requestId": res.request_id,
            "provider": res.provider,
            "model": res.model,
            "status": "success",
            "promptTokens": res.usage.get("prompt_tokens", 0),
            "completionTokens": res.usage.get("completion_tokens", 0),
            "totalTokens": res.usage.get("total_tokens", 0),
            "estimatedCny": res.estimated_cny,
            "latencyMs": res.latency_ms,
            "taskLabel": "video_vlm_qc",
        }
        raw_passed = bool(parsed.get("passed", True))
        severity = str(parsed.get("severity") or ("none" if raw_passed else "critical")).strip().lower()
        if severity not in ("none", "warn", "critical"):
            severity = "none" if raw_passed else "critical"
        # Code2Video/TheoremExplainAgent severity gating: minor 'warn' polish suggestions pass cleanly;
        # only 'critical' defects trigger auto-fix loops or QC_WARN banners.
        effective_passed = True if severity in ("none", "warn") else raw_passed
        return {
            "enabled": True,
            "passed": effective_passed,
            "severity": severity,
            "defects": defects[:3],
            "feedback": str(parsed.get("feedback") or ""),
            "usage": {"provider": res.provider, "model": res.model, "estimatedCny": res.estimated_cny},
            "usageRecord": usage_record,
        }
    except Exception as exc:
        return {
            "enabled": True,
            "degraded": True,
            "passed": True,
            "severity": "warn",
            "defects": [],
            "feedback": f"VLM 终审调用异常已降级放行（本轮未完成视觉校验）：{exc}",
        }


def _build_scene_code_graph(
    render_client: SkiaRenderClient,
    vlm_review_fn: VlmReviewFn | None = None,
):
    def generate_code(state: SceneCodeState) -> SceneCodeState:
        attempt = int(state.get("attempt") or 0) + 1
        llm_config = state.get("llm_config")
        scene = state["scene"]
        aspect_ratio = state.get("aspect_ratio") or "16:9"
        world_preset = state.get("world_preset") or "nocturne"
        style_md = state["style_markdown"]
        style_meta = state["style_meta"]
        audio_mode = state.get("audio_mode") or "cinema_sfx"
        instruction = state.get("instruction") or ""
        feedback = state.get("feedback") or ""
        usage_records = list(state.get("usage_records") or [])
        selected_cues = list(state.get("selected_cue_indices") or [])
        locked_cue_mode = bool(state.get("locked_cue_mode"))
        legacy_cue_lock = bool(state.get("legacy_cue_lock"))

        if locked_cue_mode and selected_cues:
            base_code = str(state.get("existing_code") or "").strip() if attempt == 1 else str(state.get("code") or "").strip()
            doc = parse_cue_document(base_code)
            if doc is not None and all(idx in doc.cues for idx in selected_cues):
                if llm_config is not None:
                    s_idx = int(state.get("scene_index") or 0)
                    total_scenes = int(state.get("total_scenes") or 3)
                    metaphors = list(state.get("concept_metaphors") or [])
                    resolved_vm = _resolve_effective_visual_mode(state.get("visual_mode"), scene, metaphors, s_idx)
                    _, theme_label = _resolve_theme_tone(style_meta, world_preset)
                    editable_blocks_text, backdrop_summary = build_locked_cue_context(doc, selected_cues)
                    raw_subs = list(scene.get("subtitles") or [])
                    target_subs = [
                        {"cueIndex": i, **(raw_subs[i] if i < len(raw_subs) and isinstance(raw_subs[i], dict) else {})}
                        for i in selected_cues
                    ]
                    marker_examples = "\n".join(
                        f"<!-- @ordo-cue-start:{i} -->\n<section data-ordo-cue=\"{i}\" class=\"ordo-cue\">\n  <style>[data-ordo-cue=\"{i}\"] ... {{ ... }}</style>\n  ...\n</section>\n<script>\n(() => {{\n  OrdoMotion.registerCue({i}, (localT, cueDuration, el, ctx) => {{\n    // localT 永远从 0 开始，仅操作 el 内部节点\n  }});\n}})();\n</script>\n<!-- @ordo-cue-end:{i} -->"
                        for i in selected_cues
                    )
                    recipe_rule = build_scene_recipe_rule(resolved_vm)
                    locked_system_prompt = (
                        "你是 16:9 动态视觉短片的定点分句精修工程师。当前处于【后端分句硬锁定模式】。\n"
                        f"- 仅允许修改并输出以下分句区块（编号：{selected_cues}）；持久底轨与所有未选分句已被服务端物理锁死，**严禁输出 `<!doctype>`、`<html>`、`<head>`、`<body>`、持久底轨或任何未选分句**。\n"
                        "- 严格使用以下起止注释包裹每个已选分句区块（代码块外不写任何解释）：\n"
                        "```html\n"
                        f"{marker_examples}\n"
                        "```\n\n"
                        f"{recipe_rule}\n\n"
                        "【分句独立块铁律】\n"
                        "1. `<style>` 必须放在 `<section data-ordo-cue=\"k\">` 内部，并用 `[data-ordo-cue=\"k\"]` 限定选择器前缀；离开本句窗口时引擎会自动隐藏容器并禁用内部 `<style>`，彻底防止残留与串场。\n"
                        "2. `OrdoMotion.registerCue(k, (localT, cueDuration, el, ctx) => { ... })` 中 `localT` 永远从 `0` 开始到 `cueDuration`；只通过 `el.querySelector(...)` 操作本句容器内的元素，严禁修改底轨或全局节点。\n"
                        "3. 严禁重写 `:root` 或写死固定背景色，全部使用 `var(--ink)` / `var(--muted)` / `var(--accent)` / `var(--accent-soft)` / `var(--border)` 等主题变量；仔细保证 CSS 括号与花括号成对闭合。\n"
                        "4. 舞台底部 148px 留给托管字幕（`bottom >= 180px`，内容底边 `y <= 900px`），严禁手写 `.subtitle-zone` / `#subtitlePill` / `OrdoMotion.renderSubtitle`；禁止 `transition` / `@keyframes` / `backdrop-filter` 与外网请求。\n"
                    )
                    locked_brief = {
                        "segmentOrder": scene.get("sceneOrder", s_idx + 1),
                        "title": scene.get("keyword", ""),
                        "durationSec": scene.get("durationSec", 16.0),
                        "visualMode": resolved_vm,
                        "lockedCueIndices": selected_cues,
                        "targetSubtitles": target_subs,
                    }
                    readonly_bg = f"【持久底轨只读参考（已锁死禁止修改，仅用于避免构图遮挡）】\n{backdrop_summary}" if backdrop_summary else ""
                    try:
                        chat_messages = _fit_scene_messages_to_byte_budget(
                            locked_system_prompt,
                            header=f"当前第 {s_idx + 1} / {total_scenes} 连续段 | 分句硬锁精修（仅解锁分句 {selected_cues}） | 画法={resolved_vm} | 主题明暗={theme_label}\n",
                            visual_bible="",
                            metaphors=[],
                            prev_summary=readonly_bg,
                            style_md=style_md,
                            brief_label="仅需修改的目标分句信息（其他分句已锁定不可动）：\n",
                            brief_obj=locked_brief,
                            instruction=instruction,
                            feedback=feedback,
                            existing_code=editable_blocks_text,
                            edit_memory_positive=list(state.get("edit_memory_positive") or []),
                            edit_memory_negative=list(state.get("edit_memory_negative") or []),
                            scene_index=s_idx,
                        )
                    except WorkflowError as exc:
                        exc.usage_records = [*usage_records, *(exc.usage_records or [])]
                        raise
                    client = AsyncLlmClient(llm_config)
                    try:
                        res = asyncio.run(
                            client.chat_stream(
                                chat_messages,
                                task_label=f"video_scene_code_cue_try{attempt}",
                            )
                        )
                    except WorkflowError as exc:
                        exc.usage_records = [*usage_records, *client.usage_records]
                        raise
                    finally:
                        usage_records.extend(client.usage_records)
                    cleaned = _THINK_BLOCK_RE.sub("", str(res.content or "")).strip()
                    updated_blocks, extract_err = extract_updated_cue_blocks(cleaned, selected_cues)
                    if extract_err:
                        return {
                            "attempt": attempt,
                            "code": base_code,
                            "patch_error": extract_err,
                            "patch_retries": int(state.get("patch_retries") or 0) + 1,
                            "force_whole_output": False,
                            "feedback": extract_err,
                            "usage_records": usage_records,
                        }
                    spliced, splice_err = splice_locked_cue_blocks(base_code, updated_blocks, selected_cues)
                    if splice_err or spliced is None:
                        return {
                            "attempt": attempt,
                            "code": base_code,
                            "patch_error": splice_err or "分句硬锁拼装失败",
                            "patch_retries": int(state.get("patch_retries") or 0) + 1,
                            "force_whole_output": False,
                            "feedback": splice_err or "分句硬锁拼装失败",
                            "usage_records": usage_records,
                        }
                    return {
                        "attempt": attempt,
                        "code": spliced,
                        "patch_error": "",
                        "force_whole_output": False,
                        "usage_records": usage_records,
                    }

                # Deterministic zero-cost locked cue edit: regenerate only selected cues and splice back
                det_vm = _resolve_effective_visual_mode(
                    state.get("visual_mode"),
                    scene,
                    list(state.get("concept_metaphors") or []),
                    int(state.get("scene_index") or 0),
                )
                fresh_doc_code = generate_deterministic_cinema_16x9_code(
                    scene=scene,
                    style_meta=style_meta,
                    world_preset=world_preset,
                    audio_mode=audio_mode,
                    scene_index=int(state.get("scene_index") or 0),
                    instruction=f"{instruction} {feedback}".strip(),
                    content_track=str(state.get("content_track") or "auto"),
                    visual_mode=det_vm,
                )
                fresh_doc = parse_cue_document(fresh_doc_code)
                if fresh_doc is not None and all(idx in fresh_doc.cues for idx in selected_cues):
                    note_tag = re.sub(r"[\"'<>`\\]", "", instruction.strip())[:48]
                    upd = {}
                    for idx in selected_cues:
                        inner = fresh_doc.cues[idx].inner
                        if note_tag:
                            inner = re.sub(
                                rf'(<section\b[^>]*data-ordo-cue="{idx}"[^>]*)>',
                                lambda m, _tag=note_tag: f'{m.group(1)} data-ordo-tuned="{_tag}">',
                                inner,
                                count=1,
                            )
                        upd[idx] = inner
                    spliced, splice_err = splice_locked_cue_blocks(base_code, upd, selected_cues)
                    if spliced is not None and not splice_err:
                        return {"attempt": attempt, "code": spliced, "patch_error": "", "usage_records": usage_records}

        if llm_config is not None:
            s_idx = int(state.get("scene_index") or 0)
            total_scenes = int(state.get("total_scenes") or 3)
            visual_bible = str(state.get("visual_bible") or "").strip()
            prev_summary = str(state.get("prev_scene_summary") or "").strip()
            metaphors = list(state.get("concept_metaphors") or [])
            base_code = str(state.get("existing_code") or "").strip() if attempt == 1 else str(state.get("code") or "").strip()
            force_whole = bool(state.get("force_whole_output"))
            is_partial_intent = bool(base_code and (instruction.strip() or feedback.strip()))
            fix_hint_blob = f"{instruction}\n{feedback}"
            is_layout_fix_intent = bool(
                is_partial_intent
                and not legacy_cue_lock
                and any(
                    kw in fix_hint_blob
                    for kw in (
                        "重叠",
                        "TEXT_OVERLAP",
                        "超出安全区",
                        "SAFE_AREA_OVERFLOW",
                        "字幕带",
                        "SUBTITLE_BAND_POLLUTION",
                        "裁切",
                        "HERO_EDGE_CLIPPED",
                        "空心文字卡片",
                        "LAZY_CARD_LAYOUT",
                        "MISSING_VISUAL_STAGE",
                        "无框动态舞台",
                    )
                )
            )
            partial_rules = ""
            if is_partial_intent:
                if legacy_cue_lock:
                    raw_subs = list(scene.get("subtitles") or [])
                    locked_ranges = []
                    for i, s in enumerate(raw_subs):
                        if i not in selected_cues and isinstance(s, dict):
                            locked_ranges.append(f"第 {i + 1} 句({float(s.get('startSec') or 0):.1f}s–{float(s.get('endSec') or 0):.1f}s)")
                    locked_desc = "、".join(locked_ranges) if locked_ranges else "所有未勾选分句"
                    output_fmt_rule = (
                        "- 上一轮补丁匹配失败，本次请直接输出完整可运行的 ```html ... ``` 文档，但必须逐字原样保留上述所有未选区间的代码与逻辑。"
                        if force_whole
                        else (
                            "- 必须输出一个或多个精确补丁块（严禁跳过补丁直接整段重写）：\n"
                            "<<<<<<< SEARCH\n原代码精确片段\n=======\n修改后代码片段\n>>>>>>> REPLACE"
                        )
                    )
                    partial_rules = (
                        "\n\n【旧片段局部锁区精修铁律（禁止改动未选分句）】\n"
                        f"- 本次仅允许修改已选分句（索引 {selected_cues}），以下未选区间严格禁止改动：{locked_desc}。\n"
                        "- 即使存在文字重叠或安全区告警，也只能修改已选分句对应的 DOM/CSS/时间分支，严禁顺手改写其他分句的布局、文案或退场逻辑。\n"
                        f"{output_fmt_rule}"
                    )
                elif is_layout_fix_intent:
                    partial_rules = (
                        "\n\n【布局硬伤修复授权（整文件输出）】\n"
                        "- 检测到本次修复清单包含文字重叠 / 超安全区 / 压字幕带 / 裁切等布局硬伤。\n"
                        "- 明确授权你调整 CSS Grid / Flexbox 布局与 SVG viewBox 间距，确保主体全部留在 `padding: 56px 88px 148px 88px` 安全区内、上下模块间距 `>= 24px`。\n"
                        "- 若质检指出 `SUBTITLE_BAND_POLLUTION` 或元素使用了 `position: absolute` / `bottom`，**不要只缩小字号**——必须把该容器 `bottom` 改为 `>= 180px` 或取消绝对定位放回 `.stage` 的 Grid/Flex 正常流内，确保底边 `y <= 900px`。\n"
                        "- 底部字幕由渲染引擎自动托管，严禁手写 `.subtitle-zone` / `#subtitlePill` 或调用 `OrdoMotion.renderSubtitle`；保留原分段主题、数据口径、文案与 CSS 变量配色（严禁重写 `:root` 或写死反向底色），并确保 CSS 括号与花括号成对闭合。\n"
                        "- 直接输出一个完整可运行的 ```html ... ``` 单文件文档。"
                    )
                elif force_whole:
                    partial_rules = (
                        "\n\n【局部精修模式铁律（整文件输出）】\n"
                        "- 严禁推倒重画：未提及的时间区间、布局结构、配色与节奏必须原样保留。\n"
                        "- 上一轮补丁匹配失败，本次必须直接输出一个完整可运行的 ```html ... ``` 单文件文档。"
                    )
                else:
                    partial_rules = (
                        "\n\n【局部精修模式铁律】\n"
                        "- 严禁推倒重画：未提及的时间区间、布局结构、配色与节奏必须原样保留。\n"
                        "- 优先使用一个或多个以下格式的补丁块，只修改涉及的区块（确保未改区间字节级不变）：\n"
                        "<<<<<<< SEARCH\n原代码精确片段\n=======\n修改后代码片段\n>>>>>>> REPLACE\n"
                        "- 若改动跨越多处不便切块，也可直接输出一个完整可运行的 ```html ... ``` 单文件文档。"
                    )

            resolved_vm = _resolve_effective_visual_mode(state.get("visual_mode"), scene, metaphors, s_idx)
            _, theme_label = _resolve_theme_tone(style_meta, world_preset)
            visual_mode_rules = build_scene_recipe_rule(resolved_vm)
            base_system_prompt = (
                "你是 16:9 电影感动态视觉短片（对标 3Blue1Brown / Kurzgesagt 极简几何 / Vox / Apple 广告 / lemo-opuscar）的顶级 HTML + SVG + Canvas 动效导演工程师。\n"
                "只输出一个可直接运行的自包含单文件 HTML 代码块（严禁代码块外任何开场白或解释文字；目标 160–320 行、总长 ≤12KB 精简代码，确保 8K 输出上限模型也能一次完整输出至 `</html>`），**统一采用「持久底轨 + 分句独立块」结构（借鉴 Remotion `<Sequence>` 隔离思想）**：\n"
                "```html\n"
                "<!doctype html>\n"
                "<html lang=\"zh-CN\">\n"
                "<head><meta charset=\"UTF-8\" /></head>\n"
                "<body>\n"
                "<!-- @ordo-backdrop-start -->\n"
                "<style data-ordo-scope=\"backdrop\">/* 全局底色/持久底轨样式；直接使用 var(--bg) / var(--ink) / var(--accent) 等语义 Token，严禁重写 :root */</style>\n"
                "<div id=\"ordo-backdrop\" class=\"ordo-backdrop\"><!-- 贯穿全段的唯一共享舞台（如连续公路车流/坐标系与函数曲线/拓扑图/时间轴/主图表/整页白板底图），只写 1 份，切勿在分句里重复复制 --></div>\n"
                "<script>\n"
                "(() => {\n"
                "  OrdoMotion.registerSfx((duration, beats) => [{ at: 2.6, type: 'whoosh', gain: 0.42 }]);\n"
                "  OrdoMotion.registerBackdrop((t, duration, el, ctx) => { /* 100% 由 t 驱动连续背景与主舞台演化；网格/刻度/多元素请用 JS 循环生成 */ });\n"
                "})();\n"
                "</script>\n"
                "<!-- @ordo-backdrop-end -->\n\n"
                "<!-- @ordo-cue-start:0 -->\n"
                "<section data-ordo-cue=\"0\" class=\"ordo-cue\">\n"
                "  <style>[data-ordo-cue=\"0\"] .hero { /* 仅限第 0 句样式，离场时引擎自动禁用 */ }</style>\n"
                "  <!-- 仅属于 subtitles[0] 的轻量叠加标注/引线/读数或独立切幕（建议 ≤35 行；底部 148px 留给托管字幕） -->\n"
                "</section>\n"
                "<script>\n"
                "(() => {\n"
                "  OrdoMotion.registerCue(0, (localT, cueDuration, el, ctx) => {\n"
                "    // localT 永远从 0 到 cueDuration；仅通过 el.querySelector(...) 操作本句 DOM，离场时引擎自动清场\n"
                "  });\n"
                "})();\n"
                "</script>\n"
                "<!-- @ordo-cue-end:0 -->\n"
                "<!-- 按 subtitles 索引 0, 1, 2... 为每一句输出一个独立 @ordo-cue-start:i 区块 -->\n"
                "</body>\n"
                "</html>\n"
                "```\n\n"
                f"{visual_mode_rules}\n\n"
                "【核心引擎规范】\n"
                "0. **分句物理隔离与防膨胀铁律（消灭跨句残留与 8K 截断）**：\n"
                "   - 按 `subtitles` 顺序 0..N-1 为每一句分别输出 `<!-- @ordo-cue-start:i --> ... <!-- @ordo-cue-end:i -->` 区块，每个区块自包含 `<section data-ordo-cue=\"i\" class=\"ordo-cue\">`、局部 `<style>` 与 IIFE 包裹的 `OrdoMotion.registerCue(i, ...)`。\n"
                "   - **共享主舞台唯一化**：凡是贯穿全段的连续舞台（公路仿真、**坐标系与函数曲线**、拓扑架构、时间轴、主图表、整页白板底图），**必须只写 1 份放进 `<!-- @ordo-backdrop-start -->`** 并由 `OrdoMotion.registerBackdrop(t, ...)` 按全局时间 `t` 连续推进；各分句块只放本句独有的轻量标注/引线/读数/局部切幕（每句 ≤35 行），**严禁在每个分句里把整张 `<svg>`、`<defs>`、渐变、网格或坐标轴复制粘贴 N 遍**！\n"
                "   - **程序化生成防冗余**：网格线、刻度标签、车队、粒子、柱条等重复图形必须用 JS `for` 循环或 `<canvas>` 生成，严禁手写几十行重复 `<line>`/`<text>`/`<g>` 标签；整份输出严格精简（目标 160–320 行、≤12KB），禁止输出代码块外任何说明文字。\n"
                "   - 引擎会自动按时间窗显隐对应分句并禁用非激活分句的 `<style>`，各分句 `localT` 从 0 起算（老片段仍兼容 `OrdoMotion.registerScene`，新片段统一使用 `registerBackdrop` + `registerCue`）。\n"
                "1. **语义主题 Token（自动适配全部深浅配色皮肤，0-Token 换肤）**：\n"
                "   - 渲染器已自动注入 CSS 变量：`--bg`、`--bg-2`、`--bg-3`、`--surface`、`--border`、`--grid`、`--radius`、`--ink`、`--muted`、`--dim`、`--accent`、`--accent-soft`、`--ok`、`--warn`、`--danger`、`--font-sans`、`--font-display`、`--font-mono`。\n"
                "   - **严禁在 `<style>` 中重写 `:root { --bg: ... }` 或写死固定十六进制背景色**，所有颜色使用上述 CSS 变量，保证深浅风格切换都协调。\n"
                "   - 仔细检查 CSS 括号与花括号成对闭合。\n"
                "2. **1920×1080 舞台安全区与引擎托管字幕**：\n"
                "   - 舞台主容器用 `position: absolute; inset: 0; padding: 48px 72px 148px 72px; box-sizing: border-box;`（底部 148px 严格留给引擎托管字幕）。\n"
                "   - **严禁在底部放 `position: absolute; bottom: <小于180px>` 的文字/标签**（若确需定位请设 `bottom >= 180px`，确保底边 `y <= 900px`）；底部字幕由渲染引擎自动托管，**严禁手写 `.subtitle-zone` / `#subtitlePill` 或调用 `OrdoMotion.renderSubtitle`**。\n"
                "   - 视觉主体必须占满舞台中央核心区，杜绝“几个高大空盒子顶部两行小字、中间一大片空白”的偷懒布局。\n"
                "3. **确定性动效与画法原语（`window.OrdoMotion` 已全局注入，零依赖）**：\n"
                "   - 时间与缓动：`clamp`, `clamp01`, `lerp`, `seg(t,start,end)`, `easeOutCubic`, `easeInOutCubic`, `easeOutQuart`, `easeOutExpo`, `easeOutBack`, `spring`, `countTo`, `formatInt`。\n"
                "   - 电影运镜与手绘原语：`OrdoMotion.camera(el, { zoom, x, y, rotate })`（2D 镜头推拉跟拍）、`OrdoMotion.drawStroke(pathEl, progress)`（SVG 路径逐笔画出）、`OrdoMotion.highlightSweep(el, progress)`（荧光笔扫过高亮）、`OrdoMotion.sketchLine(x1,y1,x2,y2)` / `sketchRect(x,y,w,h)` / `sketchCircle(cx,cy,r)` / `sketchArrow(x1,y1,x2,y2)`（确定性手绘抖动 SVG 路径 `d` 字符串）。\n"
                "   - **禁止 CSS `transition`、`@keyframes`、`backdrop-filter`**，所有帧动画 100% 由 `t` 纯函数计算。\n"
                "4. **节奏与声音联动**：\n"
                "   - 紧跟 `subtitles` 的 `startSec..endSec` 推进动作（诱因发生 → 连续演化/放大冲突 → 反转揭示），严禁整段静止，不要开场剧透结局。\n"
                "   - 在 `OrdoMotion.registerSfx((duration, beats) => [...])` 注册精准拟音：`click`/`whoosh`/`riser`/`reveal`/`bass_drop`。\n"
                "5. **安全红线（离线沙箱）**：严禁外网 `<script src>`、`<link href=\"https://...\">`、`fetch`/`XMLHttpRequest`/`WebSocket`/`eval`/`new Function`/`import()`/`<iframe>`。"
            )
            segment_brief = {
                "segmentOrder": scene.get("sceneOrder", s_idx + 1),
                "title": scene.get("keyword", ""),
                "durationSec": scene.get("durationSec", 16.0),
                "visualMode": resolved_vm,
                "visualStage": scene.get("visualIntent", ""),
                "subtitles": list(scene.get("subtitles") or [])[:8],
            }
            fit_kwargs = dict(
                header=f"当前第 {s_idx + 1} / {total_scenes} 连续段 | 画法={resolved_vm} | 主题明暗={theme_label}（严禁空心卡片与写死底色） | 音频={audio_mode}\n",
                visual_bible=visual_bible,
                metaphors=metaphors,
                prev_summary=prev_summary,
                style_md=style_md,
                brief_label="本段导演分镜（底部字幕已由引擎托管，请围绕 subtitles 时间轴用指定画法全力演活上方 80% 舞台）：\n",
                brief_obj=segment_brief,
                instruction=instruction,
                feedback=feedback,
                existing_code=base_code if is_partial_intent else "",
                edit_memory_positive=list(state.get("edit_memory_positive") or []),
                edit_memory_negative=list(state.get("edit_memory_negative") or []),
                scene_index=s_idx,
            )

            try:
                chat_messages = _fit_scene_messages_to_byte_budget(base_system_prompt + partial_rules, **fit_kwargs)
            except WorkflowError as exc:
                exc.usage_records = [*usage_records, *(exc.usage_records or [])]
                raise
            used_existing = is_partial_intent and ("<existing_code>" in chat_messages[1]["content"])
            if is_partial_intent and not used_existing:
                # Existing code was dropped to respect budget; revert system prompt to whole-file mode.
                chat_messages[0]["content"] = base_system_prompt

            client = AsyncLlmClient(llm_config)
            try:
                res = asyncio.run(
                    client.chat_stream(
                        chat_messages,
                        task_label=f"video_scene_code_try{attempt}",
                    )
                )
            except WorkflowError as exc:
                exc.usage_records = [*usage_records, *client.usage_records]
                raise
            finally:
                usage_records.extend(client.usage_records)
            cleaned = _THINK_BLOCK_RE.sub("", str(res.content or "")).strip()
            if used_existing and not force_whole and _SR_MARKER_RE.search(cleaned):
                patched, patch_err = _apply_search_replace_blocks(base_code, cleaned)
                if patched is not None:
                    return {
                        "attempt": attempt,
                        "code": patched,
                        "patch_error": "",
                        "force_whole_output": False,
                        "usage_records": usage_records,
                    }
                return {
                    "attempt": attempt,
                    "code": base_code,
                    "patch_error": patch_err,
                    "patch_retries": int(state.get("patch_retries") or 0) + 1,
                    "force_whole_output": True,
                    "feedback": patch_err,
                    "usage_records": usage_records,
                }
            if used_existing and legacy_cue_lock and not force_whole:
                # Reject unpatched whole-file overwrite on attempt 1 of legacy cue lock
                lock_err = "旧片段锁区模式必须输出 SEARCH/REPLACE 精确补丁块，已拦截整段重写。"
                return {
                    "attempt": attempt,
                    "code": base_code,
                    "patch_error": lock_err,
                    "patch_retries": int(state.get("patch_retries") or 0) + 1,
                    "force_whole_output": True,
                    "feedback": lock_err,
                    "usage_records": usage_records,
                }
            code = _extract_html_code_block(cleaned)
            code = normalize_generated_cue_document(code)
            return {
                "attempt": attempt,
                "code": code,
                "patch_error": "",
                "force_whole_output": force_whole,
                "usage_records": usage_records,
            }

        det_vm = _resolve_effective_visual_mode(
            state.get("visual_mode"),
            scene,
            list(state.get("concept_metaphors") or []),
            int(state.get("scene_index") or 0),
        )
        code = generate_deterministic_cinema_16x9_code(
            scene=scene,
            style_meta=style_meta,
            world_preset=world_preset,
            audio_mode=audio_mode,
            scene_index=int(state.get("scene_index") or 0),
            instruction=f"{instruction} {feedback}".strip(),
            content_track=str(state.get("content_track") or "auto"),
            visual_mode=det_vm,
        )
        return {"attempt": attempt, "code": code, "usage_records": usage_records}

    def level1_skia_qc(state: SceneCodeState) -> SceneCodeState:
        patch_err = str(state.get("patch_error") or "").strip()
        if patch_err:
            return {
                "qc_report": {
                    "passed": False,
                    "issues": [{"code": "PATCH_APPLY_FAILED", "message": patch_err}],
                    "warnings": [],
                },
                "sfx_events": [],
                "keyframes": [],
                "contact_sheet_path": "",
                "blind_contact_sheet_path": "",
                "feedback": patch_err,
            }

        scene = state["scene"]
        work_dir = Path(state["work_dir"])
        out_dir = work_dir / f"attempt_{state['attempt']}"
        width, height = _resolve_dimensions(state.get("aspect_ratio") or "16:9")
        selected_cues = list(state.get("selected_cue_indices") or [])
        is_cue_locked = bool(selected_cues and (state.get("locked_cue_mode") or state.get("legacy_cue_lock")))
        sample_times = (
            resolve_cue_sample_times(scene, selected_cues)
            if is_cue_locked
            else _resolve_focus_sample_times(scene, state.get("instruction") or "")
        )

        qc_attempts = int(state.get("qc_attempts") or 0) + 1
        eff_vm = _resolve_effective_visual_mode(
            state.get("visual_mode"),
            scene,
            list(state.get("concept_metaphors") or []),
            int(state.get("scene_index") or 0),
        )
        try:
            res = render_client.run_qc(
                code=state["code"],
                duration=_safe_float(scene.get("durationSec"), 4.0),
                beats=list(scene.get("beats") or []),
                width=width,
                height=height,
                style_meta=state.get("style_meta") or {},
                sample_times=sample_times,
                subtitles=list(scene.get("subtitles") or []) or None,
                output_dir=out_dir,
                visual_mode=eff_vm,
            )
            qc = res.get("qcReport") or {"passed": False, "issues": [{"code": "UNKNOWN", "message": "质检结果为空"}]}
            feedback = "; ".join(i.get("fixHint") or i.get("message", "") for i in qc.get("issues", []))
            return {
                "qc_attempts": qc_attempts,
                "qc_report": qc,
                "sfx_events": res.get("sfxEvents") or [],
                "keyframes": res.get("keyframes") or [],
                "contact_sheet_path": res.get("contactSheetPath") or "",
                "blind_contact_sheet_path": res.get("blindContactSheetPath") or "",
                "vlm_anchor_sheet_path": res.get("vlmAnchorSheetPath") or "",
                "feedback": feedback,
            }
        except RenderWorkerError as exc:
            if exc.is_infra_error:
                raise WorkflowError(
                    f"渲染服务暂时不可用或超时：{exc}",
                    status_code=503,
                    code="RENDER_WORKER_UNAVAILABLE",
                    usage_records=state.get("usage_records") or [],
                ) from exc
            return {
                "qc_attempts": qc_attempts,
                "qc_report": {
                    "passed": False,
                    "issues": [{"code": "RUNTIME_ERROR", "message": str(exc)}],
                    "warnings": [],
                },
                "sfx_events": [],
                "keyframes": [],
                "contact_sheet_path": "",
                "blind_contact_sheet_path": "",
                "vlm_anchor_sheet_path": "",
                "feedback": str(exc),
            }

    def level2_vlm_qc(state: SceneCodeState) -> SceneCodeState:
        qc = state.get("qc_report") or {}
        if not qc.get("passed"):
            return {"vlm_report": {"enabled": False, "passed": False, "skipped": True}}

        is_16x9 = (state.get("aspect_ratio") or "16:9") == "16:9"
        raw_anchor = str(state.get("vlm_anchor_sheet_path") or "").strip()
        raw_blind = str(state.get("blind_contact_sheet_path") or "").strip()
        raw_contact = str(state.get("contact_sheet_path") or "").strip()
        if is_16x9 and raw_anchor and Path(raw_anchor).is_file():
            sheet = Path(raw_anchor)
        elif is_16x9 and raw_blind and Path(raw_blind).is_file():
            sheet = Path(raw_blind)
        elif raw_contact and Path(raw_contact).is_file():
            sheet = Path(raw_contact)
        else:
            return {"vlm_report": {"enabled": False, "passed": True, "skipped": True}}

        selected_cues = list(state.get("selected_cue_indices") or [])
        is_cue_locked = bool(selected_cues and (state.get("locked_cue_mode") or state.get("legacy_cue_lock")))
        vlm_scene = state["scene"]
        if is_cue_locked:
            raw_subs = list(vlm_scene.get("subtitles") or [])
            scoped_subs = [raw_subs[i] for i in selected_cues if 0 <= i < len(raw_subs)]
            cue_labels = "、".join(f"第{i + 1}句" for i in selected_cues)
            vlm_scene = dict(vlm_scene)
            vlm_scene["subtitles"] = scoped_subs
            vlm_scene["visualIntent"] = f"【仅审片已选 {cue_labels}】{vlm_scene.get('visualIntent', '')}"

        if vlm_review_fn is not None:
            vlm_res = vlm_review_fn(sheet, state["style_markdown"], vlm_scene)
        else:
            vlm_res = _default_vlm_review(
                sheet,
                state["style_markdown"],
                vlm_scene,
                state.get("vlm_config"),
                is_blind_16x9=is_16x9,
            )

        usage_records = list(state.get("usage_records") or [])
        if isinstance(vlm_res, dict) and isinstance(vlm_res.get("usageRecord"), dict):
            usage_records.append(vlm_res["usageRecord"])
            vlm_res = {k: v for k, v in vlm_res.items() if k != "usageRecord"}

        feedback = state.get("feedback") or ""
        if not vlm_res.get("passed", True):
            defect_lines = [
                f"[帧{d.get('frame', '?')}] {d.get('issue', '')} -> {d.get('fixInstruction', '')}"
                for d in (vlm_res.get("defects") or [])
                if isinstance(d, dict)
            ]
            summary = str(vlm_res.get("feedback") or "VLM 盲测检测到具象度或构图缺陷")
            feedback = "；".join([summary, *defect_lines[:4]])
        return {"vlm_report": vlm_res, "feedback": feedback, "usage_records": usage_records}

    def finalize_and_preview(state: SceneCodeState) -> SceneCodeState:
        qc_passed = bool((state.get("qc_report") or {}).get("passed"))
        vlm_passed = bool((state.get("vlm_report") or {}).get("passed", True))
        runtime_failed = any(
            i.get("code") == "RUNTIME_ERROR"
            for i in (state.get("qc_report") or {}).get("issues", [])
        )
        aspect_ratio = state.get("aspect_ratio") or "16:9"
        width, height = _resolve_dimensions(aspect_ratio)

        # Never silently replace real LLM code with a fake template!
        code = state["code"]
        status = "CODE_READY" if (qc_passed and vlm_passed) else ("QC_FAILED" if runtime_failed else "QC_WARN")
        if runtime_failed:
            if state.get("llm_config") is not None:
                raise WorkflowError(
                    f"单段代码经自动修复后仍存在运行期错误：{state.get('feedback') or 'JS 执行失败'}。请点单段重写或更换更强的代码模型。",
                    status_code=422,
                    code="SCENE_CODE_RUNTIME_ERROR",
                    usage_records=state.get("usage_records") or [],
                )
            det_vm = _resolve_effective_visual_mode(
                state.get("visual_mode"),
                state["scene"],
                list(state.get("concept_metaphors") or []),
                int(state.get("scene_index") or 0),
            )
            code = generate_deterministic_cinema_16x9_code(
                scene=state["scene"],
                style_meta=state["style_meta"],
                world_preset=state.get("world_preset") or "nocturne",
                audio_mode=state.get("audio_mode") or "cinema_sfx",
                scene_index=int(state.get("scene_index") or 0),
                instruction=state.get("instruction") or "",
                content_track=str(state.get("content_track") or "auto"),
                visual_mode=det_vm,
            )
            status = "QC_WARN"

        patch_err = str(state.get("patch_error") or "").strip()
        if patch_err and state.get("llm_config") is not None:
            raise WorkflowError(
                f"局部补丁未能匹配原代码：{patch_err}。原代码已安全保留，请重试或改用整段重新生成。",
                status_code=422,
                code="SCENE_CODE_PATCH_FAILED",
                usage_records=state.get("usage_records") or [],
            )

        scene = state["scene"]
        work_dir = Path(state["work_dir"])
        preview_mp4 = work_dir / "preview_30fps.mp4"
        selected_cues = list(state.get("selected_cue_indices") or [])
        is_cue_locked = bool(selected_cues and (state.get("locked_cue_mode") or state.get("legacy_cue_lock")))
        full_scene_samples = _resolve_focus_sample_times(scene, "") if is_cue_locked else _resolve_focus_sample_times(scene, state.get("instruction") or "")

        try:
            raw_existing_cs = str(state.get("contact_sheet_path") or "").strip()
            # When this run was cue-locked, the QC sheet only captured frames inside the edited cue(s).
            # Always recapture a fresh FULL-SCENE 6-frame sheet together with the 30fps preview so
            # future full-scene VLM audits and the 6-frame inspection tab never see a single-cue sheet.
            has_reusable_full_sheet = (
                not runtime_failed
                and not is_cue_locked
                and bool(raw_existing_cs)
                and Path(raw_existing_cs).is_file()
            )
            if has_reusable_full_sheet and hasattr(render_client, "render_preview"):
                res = render_client.render_preview(
                    code=code,
                    duration=_safe_float(scene.get("durationSec"), 4.0),
                    preview_output_path=preview_mp4,
                    preview_fps=30,
                    render_scale=(2 / 3),
                    beats=list(scene.get("beats") or []),
                    width=width,
                    height=height,
                    style_meta=state.get("style_meta") or {},
                    subtitles=list(scene.get("subtitles") or []) or None,
                )
            else:
                res = render_client.run_qc(
                    code=code,
                    duration=_safe_float(scene.get("durationSec"), 4.0),
                    beats=list(scene.get("beats") or []),
                    width=width,
                    height=height,
                    style_meta=state.get("style_meta") or {},
                    sample_times=full_scene_samples,
                    subtitles=list(scene.get("subtitles") or []) or None,
                    output_dir=work_dir / "final_kf",
                    preview_output_path=preview_mp4,
                    preview_fps=30,
                    force_preview=True,
                )
        except RenderWorkerError as exc:
            # Partial-result preservation: if Level 1 QC already produced valid code + 6-frame sheet,
            # do NOT discard the user's paid LLM output when only preview MP4 encoding fails/times out.
            has_preserved_qc = bool(state.get("contact_sheet_path")) or bool(state.get("keyframes"))
            if has_preserved_qc and not runtime_failed:
                return {
                    "code": code,
                    "status": "QC_WARN",
                    "sfx_events": state.get("sfx_events") or [],
                    "keyframes": state.get("keyframes") or [],
                    "contact_sheet_path": state.get("contact_sheet_path") or "",
                    "blind_contact_sheet_path": state.get("blind_contact_sheet_path") or "",
                    "preview_clip_path": "",
                    "preview_warning": f"新代码与 6 帧抽查图已安全保留，仅 30fps 预览片编码超时或失败（{exc}）。可点击「0 Token 重渲预览」或「让 AI 精简绘制开销」。",
                }
            if exc.is_infra_error:
                raise WorkflowError(
                    f"渲染服务暂时不可用或超时：{exc}",
                    status_code=503,
                    code="RENDER_WORKER_UNAVAILABLE",
                    usage_records=state.get("usage_records") or [],
                ) from exc
            raise
        return {
            "code": code,
            "status": status,
            "sfx_events": res.get("sfxEvents") or state.get("sfx_events") or [],
            "keyframes": res.get("keyframes") or state.get("keyframes") or [],
            "contact_sheet_path": res.get("contactSheetPath") or state.get("contact_sheet_path") or "",
            "blind_contact_sheet_path": res.get("blindContactSheetPath") or state.get("blind_contact_sheet_path") or "",
            "preview_clip_path": str(preview_mp4),
            "preview_warning": "",
        }

    def route_after_vlm(state: SceneCodeState) -> str:
        qc_passed = bool((state.get("qc_report") or {}).get("passed"))
        vlm_passed = bool((state.get("vlm_report") or {}).get("passed", True))
        if qc_passed and vlm_passed:
            return "finalize_and_preview"
        max_ret = int(state.get("max_retries") or 3)
        total_attempts = int(state.get("attempt") or 1)
        patch_err = str(state.get("patch_error") or "").strip()
        if patch_err:
            # TheoremExplainAgent-inspired decoupling: allow 1 whole-file fallback recovery
            # without consuming the rendered visual-QC retry budget (bounded to max_retries + 1 total calls).
            if int(state.get("patch_retries") or 0) <= 1 and total_attempts < max_ret + 1:
                return "generate_code"
            return "finalize_and_preview"
        qc_attempts = int(state.get("qc_attempts") or total_attempts)
        if qc_attempts < max_ret and total_attempts < max_ret + 1:
            return "generate_code"
        return "finalize_and_preview"

    graph = StateGraph(SceneCodeState)
    graph.add_node("generate_code", generate_code)
    graph.add_node("level1_skia_qc", level1_skia_qc)
    graph.add_node("level2_vlm_qc", level2_vlm_qc)
    graph.add_node("finalize_and_preview", finalize_and_preview)
    graph.add_edge(START, "generate_code")
    graph.add_edge("generate_code", "level1_skia_qc")
    graph.add_edge("level1_skia_qc", "level2_vlm_qc")
    graph.add_conditional_edges(
        "level2_vlm_qc",
        route_after_vlm,
        {
            "generate_code": "generate_code",
            "finalize_and_preview": "finalize_and_preview",
        },
    )
    graph.add_edge("finalize_and_preview", END)
    return graph.compile()


def generate_scene_code_with_qc(
    *,
    scene: dict[str, Any],
    scene_index: int = 0,
    total_scenes: int = 3,
    aspect_ratio: str = "16:9",
    content_track: str = "auto",
    visual_mode: str = "auto",
    world_preset: str = "nocturne",
    concept_metaphors: list[dict[str, Any]] | None = None,
    visual_bible: str = "",
    prev_scene_summary: str = "",
    style_slug: str = "ordo-swiss-cinema",
    style_markdown: str | None = None,
    style_meta: dict[str, Any] | None = None,
    audio_mode: str = "cinema_sfx",
    burn_subtitles: bool = True,
    instruction: str = "",
    existing_code: str = "",
    selected_cue_indices: list[int] | None = None,
    edit_memory_positive: list[str] | None = None,
    edit_memory_negative: list[str] | None = None,
    max_retries: int | None = None,
    work_dir: Path | None = None,
    llm_config: LlmConfig | None = None,
    vlm_config: LlmConfig | None = None,
    render_client: SkiaRenderClient | None = None,
    vlm_review_fn: VlmReviewFn | None = None,
) -> dict[str, Any]:
    effective_aspect = aspect_ratio or "16:9"
    default_slug = "ordo-paper-explainer" if world_preset == "fable" else "ordo-swiss-cinema"
    builtin = get_builtin_style(style_slug or default_slug)
    resolved_md = style_markdown if style_markdown is not None else builtin["compiledStyleMarkdown"]
    resolved_meta = style_meta if (isinstance(style_meta, dict) and style_meta) else builtin["meta"]
    resolved_work = (work_dir or (get_video_tmp_dir() / f"scene_{scene_index + 1}")).resolve()
    resolved_work.mkdir(parents=True, exist_ok=True)
    effective_retries = max_retries if max_retries is not None else (3 if effective_aspect == "16:9" else 2)
    raw_subs = list(scene.get("subtitles") or [])
    norm_selected_cues = normalize_cue_indices(selected_cue_indices, len(raw_subs) if raw_subs else None)
    parsed_existing = parse_cue_document(existing_code) if (existing_code and norm_selected_cues) else None
    locked_cue_mode = bool(
        parsed_existing is not None
        and norm_selected_cues
        and all(idx in parsed_existing.cues for idx in norm_selected_cues)
    )
    legacy_cue_lock = bool(existing_code and norm_selected_cues and not locked_cue_mode)

    client = render_client or SkiaRenderClient()
    compiled = _build_scene_code_graph(render_client=client, vlm_review_fn=vlm_review_fn)
    out = compiled.invoke(
        {
            "scene": scene,
            "scene_index": scene_index,
            "total_scenes": max(1, int(total_scenes or 3)),
            "aspect_ratio": effective_aspect,
            "content_track": str(content_track or "auto").strip().lower(),
            "visual_mode": str(visual_mode or "auto").strip().lower(),
            "world_preset": world_preset or "nocturne",
            "concept_metaphors": list(concept_metaphors or []),
            "visual_bible": visual_bible,
            "prev_scene_summary": prev_scene_summary,
            "style_markdown": resolved_md,
            "style_meta": resolved_meta,
            "audio_mode": audio_mode,
            "burn_subtitles": burn_subtitles,
            "instruction": instruction,
            "existing_code": existing_code,
            "selected_cue_indices": norm_selected_cues,
            "locked_cue_mode": locked_cue_mode,
            "legacy_cue_lock": legacy_cue_lock,
            "edit_memory_positive": list(edit_memory_positive or []),
            "edit_memory_negative": list(edit_memory_negative or []),
            "force_whole_output": False,
            "patch_error": "",
            "patch_retries": 0,
            "qc_attempts": 0,
            "preview_warning": "",
            "max_retries": max(1, min(3, effective_retries)),
            "attempt": 0,
            "vlm_anchor_sheet_path": "",
            "work_dir": str(resolved_work),
            "llm_config": llm_config,
            "vlm_config": vlm_config,
            "usage_records": [],
        }
    )
    return {
        "code": out["code"],
        "status": out["status"],
        "attempts": out["attempt"],
        "qcReport": {
            "attempts": out["attempt"],
            "qcAttempts": int(out.get("qc_attempts") or out["attempt"]),
            "level1": out.get("qc_report") or {},
            "level2Vlm": out.get("vlm_report") or {},
        },
        "sfxEvents": out.get("sfx_events") or [],
        "keyframes": out.get("keyframes") or [],
        "contactSheetPath": out.get("contact_sheet_path") or "",
        "blindContactSheetPath": out.get("blind_contact_sheet_path") or "",
        "previewClipPath": out.get("preview_clip_path") or "",
        "previewWarning": out.get("preview_warning") or "",
        "usageRecords": out.get("usage_records") or [],
    }


def refine_scene_with_vlm_audit(
    *,
    scene: dict[str, Any],
    existing_code: str,
    scene_index: int = 0,
    total_scenes: int = 3,
    aspect_ratio: str = "16:9",
    content_track: str = "auto",
    visual_mode: str = "auto",
    world_preset: str = "nocturne",
    concept_metaphors: list[dict[str, Any]] | None = None,
    visual_bible: str = "",
    prev_scene_summary: str = "",
    style_slug: str = "ordo-swiss-cinema",
    style_markdown: str | None = None,
    style_meta: dict[str, Any] | None = None,
    audio_mode: str = "cinema_sfx",
    burn_subtitles: bool = True,
    user_focus: str = "",
    selected_cue_indices: list[int] | None = None,
    edit_memory_positive: list[str] | None = None,
    edit_memory_negative: list[str] | None = None,
    existing_blind_sheet_path: Path | None = None,
    work_dir: Path | None = None,
    llm_config: LlmConfig | None = None,
    vlm_config: LlmConfig | None = None,
    render_client: SkiaRenderClient | None = None,
    vlm_review_fn: VlmReviewFn | None = None,
) -> dict[str, Any]:
    """
    On-demand ManimAgent RITL refinement:
    1. Inspects the scene's 6-frame blind contact sheet with VLM (re-rendering the sheet at 0 Token if absent).
    2. Feeds VLM's concrete visual/geometry defects straight into targeted code refinement.
    """
    if not str(existing_code or "").strip():
        raise WorkflowError("当前段落还没有可审片的代码，请先生成预览。", status_code=400, code="SCENE_CODE_REQUIRED")
    if vlm_config is None and vlm_review_fn is None:
        raise WorkflowError("请先在右侧「生成设置」中选择一个多模态视觉模型（VLM），再点击「VLM 看图精修」。", status_code=400, code="VLM_NOT_CONFIGURED")

    effective_aspect = aspect_ratio or "16:9"
    default_slug = "ordo-paper-explainer" if world_preset == "fable" else "ordo-swiss-cinema"
    builtin = get_builtin_style(style_slug or default_slug)
    resolved_md = style_markdown if style_markdown is not None else builtin["compiledStyleMarkdown"]
    resolved_meta = style_meta if (isinstance(style_meta, dict) and style_meta) else builtin["meta"]
    resolved_work = (work_dir or (get_video_tmp_dir() / f"vlm_refine_{scene_index + 1}")).resolve()
    resolved_work.mkdir(parents=True, exist_ok=True)
    client = render_client or SkiaRenderClient()

    raw_subs = list(scene.get("subtitles") or [])
    norm_selected_cues = normalize_cue_indices(selected_cue_indices, len(raw_subs) if raw_subs else None)

    # When specific cues are selected, NEVER reuse the full-scene contact sheet;
    # always capture a fresh 6-frame sheet sampled strictly inside the selected cue window(s).
    sheet_path = (
        None
        if norm_selected_cues
        else (existing_blind_sheet_path if (existing_blind_sheet_path and existing_blind_sheet_path.exists()) else None)
    )
    audit_sheet_path: Path | None = None
    if sheet_path is None:
        width, height = _resolve_dimensions(effective_aspect)
        audit_samples = (
            resolve_cue_sample_times(scene, norm_selected_cues)
            if norm_selected_cues
            else _resolve_focus_sample_times(scene, user_focus)
        )
        try:
            qc_res = client.run_qc(
                code=existing_code,
                duration=_safe_float(scene.get("durationSec"), 14.0),
                beats=list(scene.get("beats") or []),
                width=width,
                height=height,
                style_meta=resolved_meta,
                sample_times=audit_samples,
                subtitles=list(scene.get("subtitles") or []) or None,
                output_dir=resolved_work / "audit_kf",
            )
        except RenderWorkerError as exc:
            raise WorkflowError(
                f"渲染服务未能生成视觉审片抽查图：{exc}",
                status_code=503 if exc.is_infra_error else 422,
                code="RENDER_WORKER_UNAVAILABLE" if exc.is_infra_error else "CONTACT_SHEET_FAILED",
            ) from exc
        raw_cand = str(qc_res.get("blindContactSheetPath") or qc_res.get("contactSheetPath") or "").strip()
        if raw_cand and Path(raw_cand).is_file():
            sheet_path = Path(raw_cand)
        raw_anchor = str(qc_res.get("vlmAnchorSheetPath") or "").strip()
        if effective_aspect == "16:9" and raw_anchor and Path(raw_anchor).is_file():
            audit_sheet_path = Path(raw_anchor)

    if sheet_path is None or not sheet_path.is_file():
        raise WorkflowError("未能生成本段 6 帧抽查图，无法执行 VLM 视觉审片。", status_code=422, code="CONTACT_SHEET_MISSING")

    if audit_sheet_path is None:
        audit_sheet_path = sheet_path
        if effective_aspect == "16:9" and hasattr(client, "annotate_vlm_sheet"):
            try:
                tmp_src = resolved_work / "audit_src_blind.png"
                tmp_out = resolved_work / "audit_vlm_anchor.jpg"
                shutil.copy2(sheet_path, tmp_src)
                annotated = client.annotate_vlm_sheet(input_path=tmp_src, output_path=tmp_out)
                if annotated and annotated.exists():
                    audit_sheet_path = annotated
            except Exception:
                audit_sheet_path = sheet_path

    audit_scene = scene
    if norm_selected_cues:
        scoped_subs = [raw_subs[i] for i in norm_selected_cues if 0 <= i < len(raw_subs)]
        cue_labels = "、".join(f"第{i + 1}句" for i in norm_selected_cues)
        audit_scene = dict(scene)
        audit_scene["subtitles"] = scoped_subs
        audit_scene["visualIntent"] = f"【仅审片已选 {cue_labels}，严禁对未选分句或持久底轨提改动要求】{scene.get('visualIntent', '')}"

    if vlm_review_fn is not None:
        audit = vlm_review_fn(audit_sheet_path, resolved_md, audit_scene)
    else:
        audit = _default_vlm_review(
            audit_sheet_path,
            resolved_md,
            audit_scene,
            vlm_config,
            is_blind_16x9=(effective_aspect == "16:9"),
        )

    audit_usage: list[dict[str, Any]] = []
    if isinstance(audit, dict) and isinstance(audit.get("usageRecord"), dict):
        audit_usage.append(audit["usageRecord"])
        audit = {k: v for k, v in audit.items() if k != "usageRecord"}

    defects = [d for d in (audit.get("defects") or []) if isinstance(d, dict)]
    audit_feedback = str(audit.get("feedback") or "").strip()
    defect_lines = [
        f"[帧{d.get('frame', '?')}] {d.get('issue', '')} -> {d.get('fixInstruction', '')}"
        for d in defects[:5]
    ]
    focus_clean = str(user_focus or "").strip()

    audit_degraded = bool(audit.get("degraded"))
    if (audit.get("passed", True) and not defect_lines and not focus_clean) or (audit_degraded and not focus_clean):
        return {
            "refined": False,
            "vlmAudit": audit,
            "code": existing_code,
            "status": "CODE_READY",
            "attempts": 0,
            "qcReport": {"level2Vlm": audit},
            "sfxEvents": [],
            "keyframes": [],
            "contactSheetPath": "",
            "blindContactSheetPath": str(sheet_path),
            "previewClipPath": "",
            "previewWarning": "",
            "appliedInstruction": "",
            "usageRecords": audit_usage,
        }

    parts = ["【VLM 视觉导演看图精修指令（仅针对以下造型/构图毛病精准修正，保留原有正常镜头）】"]
    if focus_clean:
        parts.append(f"用户重点关注：{focus_clean}")
    if audit_feedback and not audit_degraded:
        parts.append(f"视觉审片结论：{audit_feedback}")
    if defect_lines:
        parts.extend(defect_lines)
    combined_instruction = "\n".join(parts)[:1800]

    try:
        refined_out = generate_scene_code_with_qc(
            scene=scene,
            scene_index=scene_index,
            total_scenes=total_scenes,
            aspect_ratio=effective_aspect,
            content_track=content_track,
            visual_mode=visual_mode,
            world_preset=world_preset,
            concept_metaphors=concept_metaphors,
            visual_bible=visual_bible,
            prev_scene_summary=prev_scene_summary,
            style_slug=style_slug,
            style_markdown=resolved_md,
            style_meta=resolved_meta,
            audio_mode=audio_mode,
            burn_subtitles=burn_subtitles,
            instruction=combined_instruction,
            existing_code=existing_code,
            selected_cue_indices=norm_selected_cues,
            edit_memory_positive=edit_memory_positive,
            edit_memory_negative=edit_memory_negative,
            max_retries=2,
            work_dir=resolved_work / "refined",
            llm_config=llm_config,
            vlm_config=vlm_config,
            render_client=client,
            vlm_review_fn=vlm_review_fn,
        )
    except WorkflowError as exc:
        exc.usage_records = [*audit_usage, *(exc.usage_records or [])]
        raise
    refined_out["refined"] = True
    refined_out["vlmAudit"] = audit
    refined_out["appliedInstruction"] = combined_instruction[:240]
    refined_out["usageRecords"] = [*audit_usage, *(refined_out.get("usageRecords") or [])]
    return refined_out
