from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path
import re
from typing import Any, Callable, TypedDict

from langgraph.graph import END, START, StateGraph

from app.llm.client import AsyncLlmClient, LlmConfig, WorkflowError
from app.video.renderer_client import RenderWorkerError, SkiaRenderClient
from app.video.storage import get_video_tmp_dir
from app.video.styles.builtins import get_builtin_style
from app.video.workflows.scene_templates import (
    generate_deterministic_cinema_16x9_code,
    generate_deterministic_scene_code,
)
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
    m = _INTERVAL_RE.search(str(instruction))
    if not m:
        return base_samples
    lo = max(0.05, min(duration - 0.05, _safe_float(m.group(1), 0.0)))
    hi = max(0.05, min(duration - 0.05, _safe_float(m.group(2), 0.0)))
    if hi <= lo + 0.05:
        return base_samples
    span = hi - lo
    focus_pts = [
        round(lo + 0.15 * span, 3),
        round((lo + hi) * 0.5, 3),
        round(hi - 0.15 * span, 3),
    ]
    candidates = [round(max(0.05, min(duration - 0.05, duration * frac)), 3) for frac in (0.08, 0.22, 0.38, 0.54, 0.72, 0.90)]
    outside = [c for c in candidates if c < lo - 0.15 or c > hi + 0.15]
    selected = list(focus_pts)
    for pt in [*outside, *candidates]:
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
    force_whole_output: bool
    patch_error: str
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
    max_bytes: int | None = None,
) -> list[dict[str, str]]:
    """Progressively trims optional context; protects existing_code from partial truncation."""
    vb = visual_bible[:260]
    ps = prev_summary[:180]
    sm = style_md[:1000]
    ins = instruction[:260]
    fb = feedback[:600]
    ec = str(existing_code or "").strip()
    budget = max_bytes if max_bytes is not None else (28_000 if ec else 11_200)
    mp = json.loads(json.dumps(metaphors[:4], ensure_ascii=False))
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

    for lim in (600, 300, 120, 0):
        sm = style_md[:lim]
        msgs = _build()
        if _utf8_msg_bytes(msgs) <= budget:
            return msgs

    for lim in (90, 0):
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
        for count in (2, 1, 0):
            mp = mp[:count]
            msgs = _build()
            if _utf8_msg_bytes(msgs) <= budget:
                return msgs

    for lim in (120, 50, 0):
        vb = visual_bible[:lim]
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

    # Never send truncated JS code; drop existing_code entirely so the LLM rewrites cleanly.
    if ec:
        ec = ""
        msgs = _build()
        if _utf8_msg_bytes(msgs) <= budget:
            return msgs

    for lim in (360, 200, 120):
        fb = feedback[:lim]
        msgs = _build()
        if _utf8_msg_bytes(msgs) <= budget:
            return msgs

    for lim in (140, 80, 0):
        ins = instruction[:lim]
        msgs = _build()
        if _utf8_msg_bytes(msgs) <= budget:
            return msgs
    return _build()


def _resolve_dimensions(aspect_ratio: str) -> tuple[int, int]:
    return (1080, 1920) if str(aspect_ratio or "").strip() == "9:16" else (1920, 1080)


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

    b64 = base64.b64encode(contact_sheet_path.read_bytes()).decode("ascii")
    try:
        client = AsyncLlmClient(vlm_config)
        if is_blind_16x9:
            sys_prompt = (
                "你是 16:9 无旁白科普短片导演，正在做“遮住字幕盲测审片”。\n"
                "请看这张按段落关键时刻抽取的 6 帧无字幕拼图，对照分镜意图回答四个硬问题：\n"
                "1. 【具象度】遮住字幕，你能一眼认出屏上画的是什么具体物体吗？有没有退化成看不懂的抽象圆圈/方块/PPT 卡片？\n"
                "2. 【动词发生】相邻几帧之间，分镜要求的动作变化与推拉运镜是否真实可见？\n"
                "3. 【主体与构图】主体是否够大（缩到手机横屏能否分清）？有没有发白糊成一团、文字压在图形上或元素侵入底部 80%-95% 字幕区？\n"
                "4. 【纯画节奏】无字幕揭晓帧是否干净有力？\n\n"
                "严格输出 JSON：\n"
                "{\"passed\": true|false, \"severity\": \"none\"|\"warn\"|\"critical\", "
                "\"defects\": [{\"frame\": \"02\", \"issue\": \"具体毛病\", \"fixInstruction\": \"精确坐标/比例/绘制修改指令\"}], "
                "\"feedback\": \"汇总给下一轮代码生成的精简修改清单（<=220字）\"}"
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
                            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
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
        return {
            "enabled": True,
            "passed": bool(parsed.get("passed", True)),
            "severity": str(parsed.get("severity") or ("none" if parsed.get("passed", True) else "critical")),
            "defects": defects[:6],
            "feedback": str(parsed.get("feedback") or ""),
            "usage": {"provider": res.provider, "model": res.model, "estimatedCny": res.estimated_cny},
            "usageRecord": usage_record,
        }
    except Exception as exc:
        return {
            "enabled": True,
            "passed": True,
            "severity": "warn",
            "defects": [],
            "feedback": f"VLM 终审调用异常已降级放行：{exc}",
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

        if llm_config is not None:
            s_idx = int(state.get("scene_index") or 0)
            total_scenes = int(state.get("total_scenes") or 3)
            visual_bible = str(state.get("visual_bible") or "").strip()
            prev_summary = str(state.get("prev_scene_summary") or "").strip()
            metaphors = list(state.get("concept_metaphors") or [])
            base_code = str(state.get("existing_code") or "").strip() if attempt == 1 else str(state.get("code") or "").strip()
            force_whole = bool(state.get("force_whole_output"))
            is_partial_intent = bool(base_code and (instruction.strip() or feedback.strip()))
            partial_rules = ""
            if is_partial_intent:
                if force_whole:
                    partial_rules = (
                        "\n\n【局部精修模式铁律（整文件输出）】\n"
                        "- 严禁推倒重画：未提及的时间区间、舞台布局、道具几何、镜头节奏与配色必须原样保留。\n"
                        "- 上一轮补丁匹配失败，本次必须直接输出一个完整可运行的 ```js ... ``` ES Module 代码块。"
                    )
                else:
                    partial_rules = (
                        "\n\n【局部精修模式铁律】\n"
                        "- 严禁推倒重画：未提及的时间区间、舞台布局、道具几何、镜头节奏与配色必须原样保留。\n"
                        "- 优先使用一个或多个以下格式的补丁块，只修改涉及的区块（确保未改区间字节级不变）：\n"
                        "<<<<<<< SEARCH\n原代码精确片段\n=======\n修改后代码片段\n>>>>>>> REPLACE\n"
                        "- 若改动跨越多处不便切块，也可直接输出一个完整可运行的 ```js ... ``` ES Module 代码块。"
                    )

            if aspect_ratio == "16:9":
                base_system_prompt = (
                    "你是抖音 #Vibe知识大赏（16:9 纯无旁白代码知识短片）的顶级 Canvas 2D 动画导演工程师。\n"
                    "只输出一个可直接运行的紧凑 ES Module 代码块（严禁代码外任何解释；目标 120–220 行精炼确定性 Canvas 2D 代码，少写注释、勿展开冗长字面量数组、用循环和公式计算钉阵与轨迹，避免超出输出上限）：\n"
                    "```js\n"
                    "export default {\n"
                    "  render(ctx, t, duration, lib, beats = [], style = lib.style) { ... },\n"
                    "  sfxEvents(duration, beats = []) { return [{ at: 4.55, type: 'click', gain: 0.48 }]; }\n"
                    "};\n"
                    "```\n\n"
                    "【16:9 纯无旁白电影铁律】\n"
                    "1. 画布尺寸为 `lib.W = 1920`, `lib.H = 1080`：\n"
                    "   - 纵向 **0%–78%（y: 40..840）** 是纯粹的视觉舞台，主体物理道具宽度必须占画幅 **40%–65%**，缩到手机横屏也能一眼认清。\n"
                    "   - 纵向 **80%–95%（y: 864..1026）** 严禁绘制任何图形、底座、刻度或标签，仅在 `render` 最后调用 `lib.drawCinemaSubtitle(ctx, null, t, style)` 输出单行极简电影字幕（渲染器已注入字幕时间轴，勿在代码里重复定义 `SUBTITLES` 数组；`narrated` 模式勿调用）。\n"
                    "2. **严禁调用任何 PPT 模板组件**：禁止 `drawStageChrome`、`drawStepHeader`、`drawComparePanel`、`drawFlowChain`、`drawMetricBars`、`drawTrendLine`、`drawCalloutCard`、`drawParallaxStage`、`drawSilhouetteFigure`。所有道具（钉板、钢珠、漏斗、细胞、珠链、天平、折纸、齿轮、水槽等）必须用标准 Canvas 2D 矢量路径、多层渐变、高光描边、阴影与 `lib.drawRadialGlow` 从零精绘，画得像它本身！\n"
                    "3. **消费语义配色 Token（支持 0-Token 换肤）**：背景使用 `lib.drawGradientSky(ctx, style.bgStops, 180)`，高光/强调色使用 `style.accent`，主墨/线框使用 `style.ink`，次级辅助线使用 `style.muted`。\n"
                    "4. **连续运镜与真实物理**：\n"
                    "   - 使用 `lib.withCamera(ctx, { zoom, panX, panY, tilt, pivotX, pivotY }, () => { ... })` 实现 0.25x–4.0x 平滑大幅推拉（如 2.1x 特写拉远至 1.0x 全景），段内绝不硬切。\n"
                    "   - 在 `render` 内按 `subtitles` 时间轴用简洁区块注释划分阶段（如 `// [SEG 1: 0.0s-3.5s]`），方便后续局部微调精准定位。\n"
                    "   - 所有粒子、弹跳、折叠、波纹必须基于确定性随机 `lib.mulberry32(seed)` 在模块顶层预计算轨迹，保证任意 `t` 完全确定、零闪烁。\n"
                    "   - 字幕出现后 0.3s 内画面必须有清晰对应的动作变化；无字幕空档期保留核心揭示动效（如 `lib.drawPathProgress(ctx, points, progress, { stroke: style.accent, lineWidth: 5 })` 曲线显影）。\n"
                    "   - 纯数学缓动已内置全局与 `lib`：`clamp01`, `clamp`, `lerp`, `invLerp`, `remap`, `smoothstep`, `seg`, `easeInQuad`, `easeOutQuad`, `easeInOutQuad`, `easeOutCubic`, `easeInOutCubic`, `easeOutQuart`, `easeOutExpo`, `easeOutBack`, `spring`。\n"
                    "5. **声音事件精准对齐**：在 `sfxEvents(duration)` 中按画面精确时刻注册拟音：`click`（碰撞/落点）、`riser`（拉镜/推进）、`reveal`（曲线或结构揭晓）、`bass_drop`（核心结论落定）、`whoosh`（快速位移）。提问留白句不加嘈杂音效。\n"
                    "6. **安全红线**：严禁 import/require/window/document/fetch/Math.random()/setTimeout/手写 texts()。"
                )
                segment_brief = {
                    "segmentOrder": scene.get("sceneOrder", s_idx + 1),
                    "title": scene.get("keyword", ""),
                    "durationSec": scene.get("durationSec", 16.0),
                    "visualStage": scene.get("visualIntent", ""),
                    "subtitles": list(scene.get("subtitles") or [])[:8],
                }
                fit_kwargs = dict(
                    header=f"当前第 {s_idx + 1} / {total_scenes} 连续段 | 世界观 worldPreset={world_preset} | 音频模式={audio_mode}\n",
                    visual_bible=visual_bible,
                    metaphors=metaphors,
                    prev_summary=prev_summary,
                    style_md=style_md,
                    brief_label="本段连续分镜（字幕已由渲染器注入，代码中勿重复抄写 SUBTITLES 数组，末尾直接调用 lib.drawCinemaSubtitle(ctx, null, t, style)）：\n",
                    brief_obj=segment_brief,
                    instruction=instruction,
                    feedback=feedback,
                    existing_code=base_code if is_partial_intent else "",
                )
            else:
                shot_type = str(scene.get("shotType") or ("hook_title" if s_idx == 0 else ("finale_punch" if s_idx == total_scenes - 1 else "hero_demo"))).strip()
                camera_move = str(scene.get("cameraMove") or "push_in").strip()
                base_system_prompt = (
                    "你是抖音 #Vibe知识大赏的 Canvas 2D 动画导演工程师。\n"
                    "只输出一个可直接运行的 ES Module 代码块（严禁代码外任何解释）：\n"
                    "```js\n"
                    "export default {\n"
                    "  render(ctx, t, duration, lib, beats = [], style = lib.style) { ... },\n"
                    "  sfxEvents(duration, beats = []) { return [{ at: 0, type: 'whoosh', gain: 0.45 }]; }\n"
                    "};\n"
                    "```\n"
                    "使用 style.ink/style.muted/style.accent 与 lib.safeRect()；严禁 import/require/window/document/fetch/Math.random()。"
                )
                scene_brief = {
                    "sceneOrder": scene.get("sceneOrder", s_idx + 1),
                    "shotType": shot_type,
                    "cameraMove": camera_move,
                    "badge": scene.get("badge", ""),
                    "keyword": scene.get("keyword", ""),
                    "narration": scene.get("narration", ""),
                    "visualIntent": scene.get("visualIntent", ""),
                    "durationSec": scene.get("durationSec", 4.0),
                    "beats": list(scene.get("beats") or [])[:16],
                }
                fit_kwargs = dict(
                    header=f"第 {s_idx + 1} / {total_scenes} 幕 | shotType={shot_type} | cameraMove={camera_move}\n",
                    visual_bible=visual_bible,
                    metaphors=[],
                    prev_summary="",
                    style_md=style_md,
                    brief_label="本幕分镜：",
                    brief_obj=scene_brief,
                    instruction=instruction,
                    feedback=feedback,
                    existing_code=base_code if is_partial_intent else "",
                )

            chat_messages = _fit_scene_messages_to_byte_budget(base_system_prompt + partial_rules, **fit_kwargs)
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
                    "force_whole_output": True,
                    "feedback": patch_err,
                    "usage_records": usage_records,
                }
            code = cleaned
            fence = re.search(r"```(?:js|javascript|mjs)?\s*([\s\S]*?)```", code, re.IGNORECASE)
            if fence:
                code = fence.group(1).strip()
            return {
                "attempt": attempt,
                "code": code,
                "patch_error": "",
                "force_whole_output": force_whole,
                "usage_records": usage_records,
            }

        if aspect_ratio == "16:9":
            code = generate_deterministic_cinema_16x9_code(
                scene=scene,
                style_meta=style_meta,
                world_preset=world_preset,
                audio_mode=audio_mode,
                scene_index=int(state.get("scene_index") or 0),
                instruction=f"{instruction} {feedback}".strip(),
            )
        else:
            code = generate_deterministic_scene_code(
                scene=scene,
                style_meta=style_meta,
                audio_mode=audio_mode,
                scene_index=int(state.get("scene_index") or 0),
                instruction=f"{instruction} {feedback}".strip(),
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
        aspect_ratio = state.get("aspect_ratio") or "16:9"
        width, height = _resolve_dimensions(aspect_ratio)
        reserve_band = (state.get("audio_mode") == "narrated")
        burn_subtitles = bool(state.get("burn_subtitles", True)) and reserve_band
        sample_times = (
            _resolve_focus_sample_times(scene, state.get("instruction") or "")
            if aspect_ratio == "16:9"
            else (list(scene.get("sampleTimes") or []) or None)
        )

        try:
            res = render_client.run_qc(
                code=state["code"],
                duration=_safe_float(scene.get("durationSec"), 4.0),
                beats=list(scene.get("beats") or []),
                width=width,
                height=height,
                style_meta=state.get("style_meta") or {},
                reserve_subtitle_band=reserve_band,
                burn_subtitles=burn_subtitles,
                audio_words=list(scene.get("audioWords") or []),
                sample_times=sample_times,
                subtitles=list(scene.get("subtitles") or []) or None,
                output_dir=out_dir,
            )
            qc = res.get("qcReport") or {"passed": False, "issues": [{"code": "UNKNOWN", "message": "质检结果为空"}]}
            feedback = "; ".join(i.get("message", "") for i in qc.get("issues", []))
            return {
                "qc_report": qc,
                "sfx_events": res.get("sfxEvents") or [],
                "keyframes": res.get("keyframes") or [],
                "contact_sheet_path": res.get("contactSheetPath") or "",
                "blind_contact_sheet_path": res.get("blindContactSheetPath") or "",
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
                "qc_report": {
                    "passed": False,
                    "issues": [{"code": "RUNTIME_ERROR", "message": str(exc)}],
                    "warnings": [],
                },
                "sfx_events": [],
                "keyframes": [],
                "contact_sheet_path": "",
                "blind_contact_sheet_path": "",
                "feedback": str(exc),
            }

    def level2_vlm_qc(state: SceneCodeState) -> SceneCodeState:
        qc = state.get("qc_report") or {}
        if not qc.get("passed"):
            return {"vlm_report": {"enabled": False, "passed": False, "skipped": True}}

        is_16x9 = (state.get("aspect_ratio") or "16:9") == "16:9"
        blind_path = Path(state.get("blind_contact_sheet_path") or "")
        sheet = blind_path if (is_16x9 and blind_path.exists()) else Path(state.get("contact_sheet_path") or "")

        if vlm_review_fn is not None:
            vlm_res = vlm_review_fn(sheet, state["style_markdown"], state["scene"])
        else:
            vlm_res = _default_vlm_review(
                sheet,
                state["style_markdown"],
                state["scene"],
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
            if aspect_ratio == "16:9":
                code = generate_deterministic_cinema_16x9_code(
                    scene=state["scene"],
                    style_meta=state["style_meta"],
                    world_preset=state.get("world_preset") or "nocturne",
                    audio_mode=state.get("audio_mode") or "cinema_sfx",
                    scene_index=int(state.get("scene_index") or 0),
                    instruction=state.get("instruction") or "",
                )
            else:
                code = generate_deterministic_scene_code(
                    scene=state["scene"],
                    style_meta=state["style_meta"],
                    audio_mode=state.get("audio_mode") or "beat_sync",
                    scene_index=int(state.get("scene_index") or 0),
                    instruction=state.get("instruction") or "",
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
        reserve_band = (state.get("audio_mode") == "narrated")
        burn_subtitles = bool(state.get("burn_subtitles", True)) and reserve_band
        sample_times = (
            _resolve_focus_sample_times(scene, state.get("instruction") or "")
            if aspect_ratio == "16:9"
            else (list(scene.get("sampleTimes") or []) or None)
        )

        try:
            res = render_client.run_qc(
                code=code,
                duration=_safe_float(scene.get("durationSec"), 4.0),
                beats=list(scene.get("beats") or []),
                width=width,
                height=height,
                style_meta=state.get("style_meta") or {},
                reserve_subtitle_band=reserve_band,
                burn_subtitles=burn_subtitles,
                audio_words=list(scene.get("audioWords") or []),
                sample_times=sample_times,
                subtitles=list(scene.get("subtitles") or []) or None,
                output_dir=work_dir / "final_kf",
                preview_output_path=preview_mp4,
                preview_fps=30,
                force_preview=True,
            )
        except RenderWorkerError as exc:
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
        }

    def route_after_vlm(state: SceneCodeState) -> str:
        qc_passed = bool((state.get("qc_report") or {}).get("passed"))
        vlm_passed = bool((state.get("vlm_report") or {}).get("passed", True))
        if qc_passed and vlm_passed:
            return "finalize_and_preview"
        if int(state.get("attempt") or 1) < int(state.get("max_retries") or 3):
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

    client = render_client or SkiaRenderClient()
    compiled = _build_scene_code_graph(render_client=client, vlm_review_fn=vlm_review_fn)
    out = compiled.invoke(
        {
            "scene": scene,
            "scene_index": scene_index,
            "total_scenes": max(1, int(total_scenes or 3)),
            "aspect_ratio": effective_aspect,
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
            "force_whole_output": False,
            "patch_error": "",
            "max_retries": max(1, min(3, effective_retries)),
            "attempt": 0,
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
            "level1": out.get("qc_report") or {},
            "level2Vlm": out.get("vlm_report") or {},
        },
        "sfxEvents": out.get("sfx_events") or [],
        "keyframes": out.get("keyframes") or [],
        "contactSheetPath": out.get("contact_sheet_path") or "",
        "blindContactSheetPath": out.get("blind_contact_sheet_path") or "",
        "previewClipPath": out.get("preview_clip_path") or "",
        "usageRecords": out.get("usage_records") or [],
    }
