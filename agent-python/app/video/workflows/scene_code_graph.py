from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from app.llm.client import LlmConfig, WorkflowError
from app.video.renderer_client import RenderWorkerError, SkiaRenderClient
from app.video.storage import get_video_tmp_dir
from app.video.styles.builtins import get_builtin_style
from app.video.workflows.cue_blocks import (
    normalize_cue_indices,
    parse_cue_document,
    resolve_cue_sample_times,
)
from app.video.workflows.scene_code_generator import generate_scene_code_step
from app.video.workflows.scene_code_patch import (
    _INTERVAL_RE,
    _SR_BLOCK_RE,
    _SR_MARKER_RE,
    _THINK_BLOCK_RE,
    _apply_search_replace_blocks,
    _extract_html_code_block,
    _resolve_dimensions,
    _resolve_effective_visual_mode,
    _resolve_focus_sample_times,
    _resolve_theme_tone,
    resolve_full_scene_sample_times,
)
from app.video.workflows.scene_code_prompts import (
    _fit_scene_messages_to_byte_budget,
    _trim_sub_brief_to_budget,
    _utf8_msg_bytes,
)
from app.video.workflows.scene_templates import generate_deterministic_cinema_16x9_code
from app.video.workflows.scene_vlm_audit import (
    VlmReviewFn,
    _default_vlm_review,
    _encode_vlm_sheet_data_url,
    run_vlm_refine_flow,
)
from app.video.workflows.storyboard_graph import _safe_float

__all__ = [
    "SceneCodeState",
    "VlmReviewFn",
    "_INTERVAL_RE",
    "_SR_BLOCK_RE",
    "_SR_MARKER_RE",
    "_THINK_BLOCK_RE",
    "_apply_search_replace_blocks",
    "_default_vlm_review",
    "_encode_vlm_sheet_data_url",
    "_extract_html_code_block",
    "_fit_scene_messages_to_byte_budget",
    "_resolve_dimensions",
    "_resolve_effective_visual_mode",
    "_resolve_focus_sample_times",
    "_resolve_theme_tone",
    "_trim_sub_brief_to_budget",
    "_utf8_msg_bytes",
    "generate_scene_code_with_qc",
    "refine_scene_with_vlm_audit",
]


class SceneCodeState(TypedDict, total=False):
    scene: dict[str, Any]
    scene_index: int
    total_scenes: int
    aspect_ratio: str
    shared_visual_code: str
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


def _build_scene_code_graph(
    render_client: SkiaRenderClient,
    vlm_review_fn: VlmReviewFn | None = None,
    progress_cb: Callable[[int, str], None] | None = None,
):
    def _emit(pct: int, msg: str) -> None:
        if progress_cb is not None:
            try:
                progress_cb(pct, msg)
            except Exception:
                pass

    def generate_code(state: SceneCodeState) -> SceneCodeState:
        next_attempt = int(state.get("attempt") or 0) + 1
        if next_attempt <= 1:
            is_partial = bool(str(state.get("existing_code") or "").strip() and str(state.get("instruction") or "").strip())
            _emit(18, "正在调用大模型局部微调代码…" if is_partial else "正在调用大模型编写本段动画代码…")
        else:
            _emit(min(68, 46 + next_attempt * 8), f"质检发现可优化项，正在进行第 {next_attempt} 轮自动修复…")
        return generate_scene_code_step(state)

    def level1_skia_qc(state: SceneCodeState) -> SceneCodeState:
        patch_err = str(state.get("patch_error") or "").strip()
        if patch_err:
            return {
                "qc_report": {"passed": False, "issues": [{"code": "PATCH_APPLY_FAILED", "message": patch_err}], "warnings": []},
                "sfx_events": [],
                "keyframes": [],
                "contact_sheet_path": "",
                "blind_contact_sheet_path": "",
                "feedback": patch_err,
            }
        attempt_no = int(state.get("attempt") or 1)
        _emit(min(72, 48 + (attempt_no - 1) * 10), "代码已生成，正在无头浏览器渲染并执行画面质检…")
        scene = state["scene"]
        out_dir = Path(state["work_dir"]) / f"attempt_{state['attempt']}"
        width, height = _resolve_dimensions(state.get("aspect_ratio") or "16:9")
        selected_cues = list(state.get("selected_cue_indices") or [])
        is_cue_locked = bool(selected_cues and state.get("locked_cue_mode"))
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
                shared_visual_code=str(state.get("shared_visual_code") or ""),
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
                "qc_report": {"passed": False, "issues": [{"code": "RUNTIME_ERROR", "message": str(exc)}], "warnings": []},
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

        aspect_ratio = str(state.get("aspect_ratio") or "16:9").strip()
        raw_anchor = str(state.get("vlm_anchor_sheet_path") or "").strip()
        raw_blind = str(state.get("blind_contact_sheet_path") or "").strip()
        raw_contact = str(state.get("contact_sheet_path") or "").strip()
        if raw_anchor and Path(raw_anchor).is_file():
            sheet = Path(raw_anchor)
        elif raw_blind and Path(raw_blind).is_file():
            sheet = Path(raw_blind)
        elif raw_contact and Path(raw_contact).is_file():
            sheet = Path(raw_contact)
        else:
            return {"vlm_report": {"enabled": False, "passed": True, "skipped": True}}

        selected_cues = list(state.get("selected_cue_indices") or [])
        is_cue_locked = bool(selected_cues and state.get("locked_cue_mode"))
        vlm_scene = state["scene"]
        if is_cue_locked:
            raw_subs = list(vlm_scene.get("subtitles") or [])
            scoped_subs = [raw_subs[i] for i in selected_cues if 0 <= i < len(raw_subs)]
            cue_labels = "、".join(f"第{i + 1}句" for i in selected_cues)
            vlm_scene = dict(vlm_scene)
            vlm_scene["subtitles"] = scoped_subs
            vlm_scene["visualIntent"] = f"【仅审片已选 {cue_labels}】{vlm_scene.get('visualIntent', '')}"

        if state.get("vlm_config") is not None or vlm_review_fn is not None:
            _emit(68, "画面初检通过，正在调用视觉模型审片…")
        vlm_res = (
            vlm_review_fn(sheet, state["style_markdown"], vlm_scene)
            if vlm_review_fn is not None
            else _default_vlm_review(sheet, state["style_markdown"], vlm_scene, state.get("vlm_config"), aspect_ratio=aspect_ratio)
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
        _emit(78, "质检完成，正在编码 30fps 预览视频…")
        qc_passed = bool((state.get("qc_report") or {}).get("passed"))
        vlm_passed = bool((state.get("vlm_report") or {}).get("passed", True))
        runtime_failed = any(i.get("code") == "RUNTIME_ERROR" for i in (state.get("qc_report") or {}).get("issues", []))
        width, height = _resolve_dimensions(state.get("aspect_ratio") or "16:9")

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
        is_cue_locked = bool(selected_cues and state.get("locked_cue_mode"))
        full_scene_samples = _resolve_focus_sample_times(scene, "" if is_cue_locked else (state.get("instruction") or ""))
        shared_visual_code = str(state.get("shared_visual_code") or "")

        try:
            raw_existing_cs = str(state.get("contact_sheet_path") or "").strip()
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
                    shared_visual_code=shared_visual_code,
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
                    shared_visual_code=shared_visual_code,
                )
        except RenderWorkerError as exc:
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
        if str(state.get("patch_error") or "").strip():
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
        {"generate_code": "generate_code", "finalize_and_preview": "finalize_and_preview"},
    )
    graph.add_edge("finalize_and_preview", END)
    return graph.compile()


def generate_scene_code_with_qc(
    *,
    scene: dict[str, Any],
    scene_index: int = 0,
    total_scenes: int = 3,
    aspect_ratio: str = "16:9",
    shared_visual_code: str = "",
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
    progress_cb: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    effective_aspect = aspect_ratio or "16:9"
    default_slug = "ordo-paper-explainer" if world_preset == "fable" else "ordo-swiss-cinema"
    builtin = get_builtin_style(style_slug or default_slug)
    resolved_md = style_markdown if style_markdown is not None else builtin["compiledStyleMarkdown"]
    resolved_meta = style_meta if (isinstance(style_meta, dict) and style_meta) else builtin["meta"]
    resolved_work = (work_dir or (get_video_tmp_dir() / f"scene_{scene_index + 1}")).resolve()
    resolved_work.mkdir(parents=True, exist_ok=True)
    effective_retries = max_retries if max_retries is not None else 3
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
    compiled = _build_scene_code_graph(render_client=client, vlm_review_fn=vlm_review_fn, progress_cb=progress_cb)
    out = compiled.invoke(
        {
            "scene": scene,
            "scene_index": scene_index,
            "total_scenes": max(1, int(total_scenes or 3)),
            "aspect_ratio": effective_aspect,
            "shared_visual_code": str(shared_visual_code or "").strip(),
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


def refine_scene_with_vlm_audit(**kwargs: Any) -> dict[str, Any]:
    return run_vlm_refine_flow(generate_scene_fn=generate_scene_code_with_qc, **kwargs)
