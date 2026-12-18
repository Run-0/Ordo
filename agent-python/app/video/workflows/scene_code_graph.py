from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path
import re
from typing import Any, Callable, TypedDict

from langgraph.graph import END, START, StateGraph

from app.llm.client import AsyncLlmClient, LlmConfig, MAX_VIDEO_CODE_OUTPUT_TOKENS, WorkflowError
from app.video.renderer_client import RenderWorkerError, SkiaRenderClient
from app.video.storage import get_video_tmp_dir
from app.video.styles.builtins import get_builtin_style
from app.video.workflows.scene_templates import generate_deterministic_scene_code

VlmReviewFn = Callable[[Path, str, dict[str, Any]], dict[str, Any]]


class SceneCodeState(TypedDict, total=False):
    scene: dict[str, Any]
    scene_index: int
    total_scenes: int
    visual_bible: str
    prev_scene_summary: str
    style_markdown: str
    style_meta: dict[str, Any]
    audio_mode: str
    burn_subtitles: bool
    instruction: str
    max_retries: int
    attempt: int
    code: str
    feedback: str
    qc_report: dict[str, Any]
    vlm_report: dict[str, Any]
    sfx_events: list[dict[str, Any]]
    keyframes: list[str]
    contact_sheet_path: str
    preview_clip_path: str
    status: str  # CODE_READY | QC_WARN | QC_FAILED
    work_dir: str
    llm_config: LlmConfig | None
    vlm_config: LlmConfig | None
    usage_records: list[dict[str, Any]]


def _default_vlm_review(
    contact_sheet_path: Path,
    style_markdown: str,
    scene: dict[str, Any],
    vlm_config: LlmConfig | None,
) -> dict[str, Any]:
    """
    Level 2 lightweight VLM contact-sheet review (0.2 / 0.5 / 0.8 stitched into one 1080x640 PNG).
    Zero-cost pass-through when `vlm_config` is not configured.
    """
    if vlm_config is None or not contact_sheet_path.exists():
        return {"enabled": False, "passed": True, "severity": "none", "notes": ["未配置视觉审核模型，跳过二级 VLM 抽帧终审"]}

    b64 = base64.b64encode(contact_sheet_path.read_bytes()).decode("ascii")
    try:
        client = AsyncLlmClient(vlm_config)
        res = asyncio.run(
            client.chat(
                [
                    {
                        "role": "system",
                        "content": (
                            "你是短视频画面质检员。请审查这张由 20%/50%/80% 时刻拼成的三联图，仅检查严重视觉缺陷："
                            "1) 实心图形是否遮挡文字；2) 文字与背景对比度是否过低；3) 是否严重偏离 <style_spec>。"
                            "仅返回 JSON：{\"passed\":true/false,\"severity\":\"none|warn|critical\",\"feedback\":\"...\"}"
                        ),
                    },
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": f"分镜意图：{scene.get('visualIntent', '')}\n<style_spec>\n{style_markdown[:1500]}\n</style_spec>"},
                            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
                        ],
                    },
                ],
                task_label="video_vlm_qc",
            )
        )
        raw = re.sub(r"^```(?:json)?\s*", "", res.content.strip()).rstrip("`").strip()
        parsed = json.loads(raw)
        return {
            "enabled": True,
            "passed": bool(parsed.get("passed", True)),
            "severity": str(parsed.get("severity") or ("none" if parsed.get("passed", True) else "critical")),
            "feedback": str(parsed.get("feedback") or ""),
            "usage": {"provider": res.provider, "model": res.model, "estimatedCny": res.estimated_cny},
        }
    except Exception as exc:
        return {"enabled": True, "passed": True, "severity": "warn", "feedback": f"VLM 终审调用异常已降级放行：{exc}"}


def _build_scene_code_graph(
    render_client: SkiaRenderClient,
    vlm_review_fn: VlmReviewFn | None = None,
):
    def generate_code(state: SceneCodeState) -> SceneCodeState:
        attempt = int(state.get("attempt") or 0) + 1
        llm_config = state.get("llm_config")
        scene = state["scene"]
        style_md = state["style_markdown"]
        style_meta = state["style_meta"]
        audio_mode = state.get("audio_mode") or "beat_sync"
        instruction = state.get("instruction") or ""
        feedback = state.get("feedback") or ""
        usage_records = list(state.get("usage_records") or [])

        if llm_config is not None:
            s_idx = int(state.get("scene_index") or 0)
            total_scenes = int(state.get("total_scenes") or 4)
            visual_bible = str(state.get("visual_bible") or "").strip()
            prev_summary = str(state.get("prev_scene_summary") or "").strip()
            shot_type = str(scene.get("shotType") or ("hook_title" if s_idx == 0 else ("finale_punch" if s_idx == total_scenes - 1 else "hero_demo"))).strip()
            camera_move = str(scene.get("cameraMove") or "push_in").strip()
            system_prompt = (
                "你是抖音 #Vibe知识大赏（深度对标 HeyChengC/vibe-knowledge-film「夜曲/寓言」电影级短片）的 Canvas 2D 动画导演工程师。\n"
                "只输出一个紧凑可直接运行的 ES Module 代码块（严禁代码外任何解释、严禁代码注释，控制在 45–75 行）：\n"
                "```js\n"
                "export default {\n"
                "  render(ctx, t, duration, lib, beats = [], style = lib.style) { ... },\n"
                "  sfxEvents(duration, beats = []) { return [{ at: 0, type: 'whoosh', gain: 0.45 }]; }\n"
                "};\n"
                "```\n"
                "【核心电影法则（vibe-knowledge-film · 80% 纯净画面 + 底部一行极简字幕）】\n"
                "1. 开头统一铺三层视差舞台：`const stage = lib.drawParallaxStage(ctx, t, duration, { style });`（自动按亮/暗主题呈现「寓言三层视差暖纸剧场」或「夜曲深空光影舞台」，返回 `{ x, y, w, h, cx, cy, groundY, right, bottom }`）。\n"
                "2. **严禁在中间幕（hero_demo / split_compare / data_reveal）画顶部大标题盒、STEP 角标或灰色 CalloutCard！** 让 80% 画面像默片动画一样纯粹演故事，底部仅用 `lib.drawCinemaCaption(ctx, narration, t, duration, style)` 出一行极简电影字幕（`narrated` 模式勿调用）：\n"
                "   - `hook_title`（仅开场第 1 幕）：`drawParallaxStage` + `withCamera` 微推 + 大尺寸低透明视觉隐喻主体 + `drawKineticHeadline({ eyebrow, headline, subline, t, duration, style })` + `finishStage`。\n"
                "   - `hero_demo`（纯净电影演绎）：`drawParallaxStage` + `withCamera` 内画**占画幅宽度 55%–72% 的大比例动态道具/物理形变/色块剪影角色**（如 `lib.drawSilhouetteFigure(ctx, x, stage.groundY, 1.4, { pose:'stand'|'walk'|'think'|'reach', color: style.ink, accent: style.accent, t })` + `drawPoly`/`drawBezierTrace`/`drawArrow`/`drawAngleArc`），不要加顶部大标题盒！最后 `drawCinemaCaption` + `finishStage`。\n"
                "   - `split_compare`（纯净双栏对照）：`drawParallaxStage` + `drawComparePanel(ctx, stage, { leftTitle, leftBody, rightTitle, rightBody, progress, style })` + `drawCinemaCaption` + `finishStage`。\n"
                "   - `data_reveal`（纯净数据冲击）：`drawParallaxStage` + `drawMetricBars` / `drawTrendLine` / `drawFlowChain` + `drawCinemaCaption` + `finishStage`。\n"
                "   - `finale_punch`（电影定格收尾）：`drawParallaxStage` + `withCamera` 轻拉 + 收束图形 + `drawKineticHeadline({ eyebrow, headline, subline, t, duration, style })` + `finishStage`。\n"
                "3. 运镜与安全区：`lib.withCamera(ctx, { zoom, panX, panY, tilt }, () => { ... })`，缩放控制在 0.96–1.05，确保所有文字留在 `safeRect()` 内。\n"
                "4. 文字对比度与数学函数：\n"
                "   - `lib.drawWrappedText(ctx, text, x, y, maxW, { fontSize, weight, family, color, align, maxLines, alpha })`，文字色必须用 `style.ink` / `style.muted` / `style.accent`，严禁浅底画白字或写死纯黑纯白背景！\n"
                "   - 数学缓动已内置在全局和 `lib`：`clamp01`, `clamp`, `lerp`, `remap`, `smoothstep`, `seg`, `easeOutCubic`, `easeOutQuart`, `easeInOutCubic`, `easeOutExpo`, `spring`, `beatPulse`。\n"
                "5. 安全红线：严禁 import/require/window/document/fetch/Math.random()/手写 texts()；画面全程连续运动绝不静止。"
            )
            scene_brief = {
                "sceneOrder": scene.get("sceneOrder", s_idx + 1),
                "shotType": shot_type,
                "cameraMove": camera_move,
                "stepTag": scene.get("stepTag") or f"STEP {s_idx + 1:02d}",
                "badge": scene.get("badge", ""),
                "keyword": scene.get("keyword", ""),
                "narration": scene.get("narration", ""),
                "visualIntent": scene.get("visualIntent", ""),
                "transitionHint": scene.get("transitionHint", ""),
                "durationSec": scene.get("durationSec", 4.0),
                "beats": list(scene.get("beats") or [])[:16],
            }
            user_msg = (
                f"当前第 {s_idx + 1} / {total_scenes} 幕 | 镜头景别 shotType={shot_type} | 运镜 cameraMove={camera_move}\n"
                + (f"全片跨幕视觉圣经：{visual_bible[:260]}\n" if visual_bible else "")
                + (f"上一幕衔接：{prev_summary[:180]}\n" if prev_summary else "")
                + (f"<style_spec>\n{style_md[:1200]}\n</style_spec>\n" if style_md else "")
                + f"本幕分镜：{json.dumps(scene_brief, ensure_ascii=False)}\n"
                + f"音频模式：{audio_mode}（beat_sync 时请用 drawCinemaCaption 展示本幕解说文案；narrated 时勿画底部解说，留给系统词级字幕带）\n"
                + (f"微调指令：{instruction[:240]}\n" if instruction else "")
                + (f"上次 Skia 质检报错（请针对性修复）：{feedback[:320]}\n" if feedback else "")
            )
            client = AsyncLlmClient(llm_config)
            res = asyncio.run(
                client.chat(
                    [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_msg},
                    ],
                    task_label=f"video_scene_code_try{attempt}",
                    max_output_tokens=MAX_VIDEO_CODE_OUTPUT_TOKENS,
                )
            )
            usage_records.append(
                {
                    "requestId": res.request_id,
                    "provider": res.provider,
                    "model": res.model,
                    "status": "success",
                    "promptTokens": res.usage.get("prompt_tokens", 0),
                    "completionTokens": res.usage.get("completion_tokens", 0),
                    "totalTokens": res.usage.get("total_tokens", 0),
                    "estimatedCny": res.estimated_cny,
                    "latencyMs": res.latency_ms,
                    "taskLabel": f"video_scene_code_try{attempt}",
                }
            )
            code = res.content.strip()
            fence = re.search(r"```(?:js|javascript|mjs)?\s*([\s\S]*?)```", code, re.IGNORECASE)
            if fence:
                code = fence.group(1).strip()
            return {"attempt": attempt, "code": code, "usage_records": usage_records}

        code = generate_deterministic_scene_code(
            scene=scene,
            style_meta=style_meta,
            audio_mode=audio_mode,
            scene_index=int(state.get("scene_index") or 0),
            instruction=f"{instruction} {feedback}".strip(),
        )
        return {"attempt": attempt, "code": code, "usage_records": usage_records}

    def level1_skia_qc(state: SceneCodeState) -> SceneCodeState:
        scene = state["scene"]
        work_dir = Path(state["work_dir"])
        out_dir = work_dir / f"attempt_{state['attempt']}"
        reserve_band = (state.get("audio_mode") == "narrated")
        burn_subtitles = bool(state.get("burn_subtitles", True)) and reserve_band

        try:
            res = render_client.run_qc(
                code=state["code"],
                duration=float(scene.get("durationSec") or 4.0),
                beats=list(scene.get("beats") or []),
                style_meta=state.get("style_meta") or {},
                reserve_subtitle_band=reserve_band,
                burn_subtitles=burn_subtitles,
                audio_words=list(scene.get("audioWords") or []),
                output_dir=out_dir,
            )
            qc = res.get("qcReport") or {"passed": False, "issues": [{"code": "UNKNOWN", "message": "质检结果为空"}]}
            feedback = "; ".join(i.get("message", "") for i in qc.get("issues", []))
            return {
                "qc_report": qc,
                "sfx_events": res.get("sfxEvents") or [],
                "keyframes": res.get("keyframes") or [],
                "contact_sheet_path": res.get("contactSheetPath") or "",
                "feedback": feedback,
            }
        except RenderWorkerError as exc:
            return {
                "qc_report": {
                    "passed": False,
                    "issues": [{"code": "RUNTIME_ERROR", "message": str(exc)}],
                    "warnings": [],
                },
                "sfx_events": [],
                "keyframes": [],
                "contact_sheet_path": "",
                "feedback": str(exc),
            }

    def level2_vlm_qc(state: SceneCodeState) -> SceneCodeState:
        qc = state.get("qc_report") or {}
        if not qc.get("passed"):
            return {"vlm_report": {"enabled": False, "passed": False, "skipped": True}}

        sheet = Path(state.get("contact_sheet_path") or "")
        if vlm_review_fn is not None:
            vlm_res = vlm_review_fn(sheet, state["style_markdown"], state["scene"])
        else:
            vlm_res = _default_vlm_review(sheet, state["style_markdown"], state["scene"], state.get("vlm_config"))

        feedback = state.get("feedback") or ""
        if not vlm_res.get("passed", True):
            feedback = str(vlm_res.get("feedback") or "VLM 抽帧终审检测到视觉遮挡或风格偏离")
        return {"vlm_report": vlm_res, "feedback": feedback}

    def finalize_and_preview(state: SceneCodeState) -> SceneCodeState:
        qc_passed = bool((state.get("qc_report") or {}).get("passed"))
        vlm_passed = bool((state.get("vlm_report") or {}).get("passed", True))
        runtime_failed = any(
            i.get("code") == "RUNTIME_ERROR"
            for i in (state.get("qc_report") or {}).get("issues", [])
        )

        # Never silently replace real LLM code with a fake template!
        code = state["code"]
        status = "CODE_READY" if (qc_passed and vlm_passed) else ("QC_FAILED" if runtime_failed else "QC_WARN")
        if runtime_failed:
            if state.get("llm_config") is not None:
                raise WorkflowError(
                    f"单幕代码经自动修复后仍存在运行期错误：{state.get('feedback') or 'JS 执行失败'}。请点单幕重写或更换更强的代码模型。",
                    status_code=422,
                    code="SCENE_CODE_RUNTIME_ERROR",
                    usage_records=state.get("usage_records") or [],
                )
            code = generate_deterministic_scene_code(
                scene=state["scene"],
                style_meta=state["style_meta"],
                audio_mode=state.get("audio_mode") or "beat_sync",
                scene_index=int(state.get("scene_index") or 0),
                instruction=state.get("instruction") or "",
            )
            status = "QC_WARN"

        scene = state["scene"]
        work_dir = Path(state["work_dir"])
        preview_mp4 = work_dir / "preview_30fps.mp4"
        reserve_band = (state.get("audio_mode") == "narrated")
        burn_subtitles = bool(state.get("burn_subtitles", True)) and reserve_band

        res = render_client.run_qc(
            code=code,
            duration=float(scene.get("durationSec") or 4.0),
            beats=list(scene.get("beats") or []),
            style_meta=state.get("style_meta") or {},
            reserve_subtitle_band=reserve_band,
            burn_subtitles=burn_subtitles,
            audio_words=list(scene.get("audioWords") or []),
            output_dir=work_dir / "final_kf",
            preview_output_path=preview_mp4,
            preview_fps=30,
            force_preview=True,
        )
        return {
            "code": code,
            "status": status,
            "sfx_events": res.get("sfxEvents") or state.get("sfx_events") or [],
            "keyframes": res.get("keyframes") or state.get("keyframes") or [],
            "contact_sheet_path": res.get("contactSheetPath") or state.get("contact_sheet_path") or "",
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
    total_scenes: int = 4,
    visual_bible: str = "",
    prev_scene_summary: str = "",
    style_slug: str = "ordo-swiss-cinema",
    style_markdown: str | None = None,
    style_meta: dict[str, Any] | None = None,
    audio_mode: str = "beat_sync",
    burn_subtitles: bool = True,
    instruction: str = "",
    max_retries: int = 2,
    work_dir: Path | None = None,
    llm_config: LlmConfig | None = None,
    vlm_config: LlmConfig | None = None,
    render_client: SkiaRenderClient | None = None,
    vlm_review_fn: VlmReviewFn | None = None,
) -> dict[str, Any]:
    builtin = get_builtin_style(style_slug)
    resolved_md = style_markdown if style_markdown is not None else builtin["compiledStyleMarkdown"]
    resolved_meta = style_meta if (isinstance(style_meta, dict) and style_meta) else builtin["meta"]
    resolved_work = (work_dir or (get_video_tmp_dir() / f"scene_{scene_index + 1}")).resolve()
    resolved_work.mkdir(parents=True, exist_ok=True)

    client = render_client or SkiaRenderClient()
    compiled = _build_scene_code_graph(render_client=client, vlm_review_fn=vlm_review_fn)
    out = compiled.invoke(
        {
            "scene": scene,
            "scene_index": scene_index,
            "total_scenes": max(1, int(total_scenes or 4)),
            "visual_bible": visual_bible,
            "prev_scene_summary": prev_scene_summary,
            "style_markdown": resolved_md,
            "style_meta": resolved_meta,
            "audio_mode": audio_mode,
            "burn_subtitles": burn_subtitles,
            "instruction": instruction,
            "max_retries": max(1, min(3, max_retries)),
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
        "previewClipPath": out.get("preview_clip_path") or "",
        "usageRecords": out.get("usage_records") or [],
    }
