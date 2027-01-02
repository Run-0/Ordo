from __future__ import annotations

from fastapi import APIRouter

from app.llm.client import WorkflowError
from app.video.audio.bgm_catalog import BUILTIN_BGM_CATALOG, analyze_bgm_beats
from app.video.audio.mux import mux_final_video, resolve_ffmpeg_bin
from app.video.media_helpers import (
    cleanup_work_dir,
    resolve_media_url_to_local_path,
    resolve_mux_scenes,
    save_if_file,
    save_scene_media_bundle,
)
from app.video.path_guard import make_safe_work_dir, resolve_within_media_root
from app.video.progress_reporter import make_job_progress_callback
from app.video.renderer_client import HtmlRenderClient, RenderWorkerError
from app.video.schemas import (
    AnalyzeBgmRequest,
    ConceptsRequest,
    GenerateSceneCodeRequest,
    MuxProjectRequest,
    PreviewSceneOnlyRequest,
    RefreshSceneTimingRequest,
    RenderSceneRequest,
    StoryboardRequest,
    StyleCompileRequest,
    StylePreviewRequest,
    VlmRefineSceneRequest,
    parse_llm_config,
)
from app.video.storage import get_default_storage
from app.video.styles.builtins import BUILTIN_STYLES, get_builtin_style
from app.video.styles.style_compiler import compile_style_spec
from app.video.workflows.scene_code_graph import generate_scene_code_with_qc, refine_scene_with_vlm_audit
from app.video.workflows.scene_templates import generate_deterministic_cinema_16x9_code
from app.video.workflows.storyboard_graph import refresh_scene_timing, run_concepts_pipeline, run_storyboard_pipeline

router = APIRouter(prefix="/internal/video", tags=["video"])


@router.get("/styles/builtins")
def list_builtin_styles():
    return {"ok": True, "styles": list(BUILTIN_STYLES)}


@router.get("/bgm/catalog")
def list_bgm_catalog():
    return {"ok": True, "tracks": list(BUILTIN_BGM_CATALOG)}


@router.post("/bgm/analyze")
def analyze_bgm(req: AnalyzeBgmRequest):
    p = resolve_within_media_root(req.filePath, get_default_storage(), "音频文件路径")
    if not p.exists() or not p.is_file():
        raise WorkflowError("音频文件不存在，无法测算节拍。", status_code=400)
    res = analyze_bgm_beats(p, ffmpeg_bin=resolve_ffmpeg_bin())
    return {"ok": True, **res}


@router.post("/styles/compile")
def compile_style(req: StyleCompileRequest):
    compiled = compile_style_spec(
        req.rawInput,
        name=req.name,
        llm_config=parse_llm_config(req.llmConfig),
    )
    return {"ok": True, **compiled}


@router.post("/styles/preview")
def preview_style(req: StylePreviewRequest):
    """Renders 1 static keyframe PNG + 1 5-second 30fps try-on MP4 via headless HTML render worker."""
    storage = get_default_storage()
    work_dir = make_safe_work_dir("style_preview", entity_id=req.styleId)
    try:
        meta = req.meta or get_builtin_style("ordo-swiss-cinema")["meta"]

        demo_scene = {
            "badge": "STYLE TRY-ON · 5S",
            "keyword": f"{req.name} · 质感试妆",
            "narration": "无头 HTML 16:9 电影渲染 · 配色与字幕质感预览",
            "visualIntent": "高尔顿钉板与钟形曲线动态演进",
            "durationSec": 5.0,
            "subtitles": [
                {"startSec": 0.2, "endSec": 1.8, "text": f"{req.name} · 质感试妆预览", "mode": "center_blank", "drawMode": "blank"},
                {"startSec": 2.1, "endSec": 4.7, "text": "16:9 无头 HTML 电影舞台质感效果", "mode": "bottom", "drawMode": "concrete_action"},
            ],
        }
        is_light = bool(meta.get("isLight")) or str((meta.get("bgStops") or [""])[0]).lower().startswith(("#f", "#e"))
        code = generate_deterministic_cinema_16x9_code(
            scene=demo_scene,
            style_meta=meta,
            world_preset="fable" if is_light else "nocturne",
            scene_index=0,
        )
        preview_mp4 = work_dir / "tryon_5s_30fps.mp4"

        client = HtmlRenderClient()
        try:
            res = client.run_qc(
                code=code,
                duration=5.0,
                width=1920,
                height=1080,
                bpm=int(meta.get("defaultBpm") or 120),
                style_meta=meta,
                subtitles=demo_scene["subtitles"],
                output_dir=work_dir / "kf",
                preview_output_path=preview_mp4,
                preview_fps=30,
                force_preview=True,
            )
        except RenderWorkerError as exc:
            raise WorkflowError(
                f"风格试妆渲染失败：{exc}",
                status_code=503 if exc.is_infra_error else 422,
                code="RENDER_WORKER_UNAVAILABLE" if exc.is_infra_error else "STYLE_PREVIEW_FAILED",
            ) from exc
        kfs = res.get("keyframes") or []
        frame_url = ""
        if kfs:
            frame_url = save_if_file(storage, kfs[min(1, len(kfs) - 1)], f"u_{req.userId}/styles/{req.styleId}/preview_frame.png")
        clip_url = save_if_file(storage, preview_mp4, f"u_{req.userId}/styles/{req.styleId}/preview_5s.mp4")

        return {
            "ok": True,
            "previewFrameUrl": frame_url,
            "previewClipUrl": clip_url,
            "qcReport": res.get("qcReport") or {},
        }
    finally:
        cleanup_work_dir(work_dir)


@router.post("/concepts")
def generate_concepts(req: ConceptsRequest):
    if str(req.knowledgeMode or "").strip().upper() not in ("NONE", "KB"):
        raise WorkflowError(
            "必须显式选择知识库模式（NONE 独立创作 或 KB 关联我的知识库）。",
            status_code=400,
            code="KNOWLEDGE_MODE_REQUIRED",
        )
    result = run_concepts_pipeline(
        topic=req.topic, knowledge_mode=str(req.knowledgeMode).strip().upper(), content_track=req.contentTrack, visual_mode=req.visualMode,
        aspect_ratio=req.aspectRatio, reference_text=req.referenceText, user_id=req.userId, kb_sources=req.kbSources,
        style_name=req.styleName, world_preset=req.worldPreset, direction_hint=req.directionHint, current_plan=req.currentPlan,
        avoid_metaphors=req.avoidMetaphors, locked_metaphors=req.lockedMetaphors, regenerate_attempt=req.regenerateAttempt,
        target_duration_sec=req.targetDurationSec, llm_config=parse_llm_config(req.llmConfig),
    )
    return {"ok": True, **result}


@router.post("/storyboard")
def generate_storyboard(req: StoryboardRequest):
    if str(req.knowledgeMode or "").strip().upper() not in ("NONE", "KB"):
        raise WorkflowError("必须显式选择知识库模式（NONE 独立创作 或 KB 关联我的知识库）。", status_code=400, code="KNOWLEDGE_MODE_REQUIRED")
    result = run_storyboard_pipeline(
        topic=req.topic, knowledge_mode=str(req.knowledgeMode).strip().upper(), content_track=req.contentTrack,
        visual_mode=req.visualMode, audio_mode=req.audioMode, aspect_ratio=req.aspectRatio, world_preset=req.worldPreset,
        concept_metaphors=req.conceptMetaphors, skip_concepts=req.skipConcepts, visual_bible=req.visualBible,
        direction_hint=req.directionHint, reference_text=req.referenceText, user_id=req.userId, project_id=req.projectId,
        kb_sources=req.kbSources, bgm_id=req.bgmId, bgm_bpm=req.bgmBpm, bgm_beat_offset_ms=req.bgmBeatOffsetMs,
        voice_id=req.voiceId, scene_count=req.sceneCount, target_duration_sec=req.targetDurationSec,
        synthesize_tts=req.synthesizeTts, style_name=req.styleName, style_meta=req.styleMeta,
        llm_config=parse_llm_config(req.llmConfig),
    )
    return {"ok": True, **result}


@router.post("/scenes/refresh-timing")
def refresh_timing(req: RefreshSceneTimingRequest):
    out = refresh_scene_timing(
        audio_mode=req.audioMode, narration=req.narration, beat_count=req.beatCount, bgm_bpm=req.bgmBpm,
        bgm_beat_offset_ms=req.bgmBeatOffsetMs, subtitles=req.subtitles, duration_sec=req.durationSec,
        user_id=req.userId, project_id=req.projectId, scene_id=req.sceneId, voice_id=req.voiceId,
        synthesize_tts=req.synthesizeTts,
    )
    return {"ok": True, "audioUrl": "", **out}


@router.post("/scenes/preview-only")
def preview_scene_only(req: PreviewSceneOnlyRequest):
    """0-Token instant re-preview of existing scene HTML under a new styleMeta."""
    storage = get_default_storage()
    work_dir = make_safe_work_dir("prev", project_id=req.projectId, entity_id=req.sceneId)
    try:
        preview_mp4 = work_dir / "preview_30fps.mp4"
        safe_preview_fps = max(10, min(30, int(req.previewFps or 30)))
        w, h = (1080, 1920) if str(req.aspectRatio or "").strip() == "9:16" else (1920, 1080)
        client = HtmlRenderClient()
        try:
            res = client.run_qc(
                code=req.code, duration=req.durationSec, beats=req.beats, width=w, height=h,
                style_meta=req.styleMeta or {}, sample_times=req.sampleTimes or None, subtitles=req.subtitles or None,
                output_dir=work_dir / "kf", preview_output_path=preview_mp4, preview_fps=safe_preview_fps,
                force_preview=True, shared_visual_code=req.sharedVisualCode,
            )
        except RenderWorkerError as exc:
            raise WorkflowError(
                f"重新渲染预览失败：{exc}",
                status_code=503 if exc.is_infra_error else 422,
                code="RENDER_WORKER_UNAVAILABLE" if exc.is_infra_error else "SCENE_PREVIEW_FAILED",
            ) from exc
        media = save_scene_media_bundle(
            storage,
            user_id=req.userId,
            project_id=req.projectId,
            scene_id=req.sceneId,
            versioned=req.versioned,
            keyframes=res.get("keyframes"),
            contact_sheet_path=res.get("contactSheetPath"),
            blind_contact_sheet_path=res.get("blindContactSheetPath"),
            preview_clip_path=preview_mp4,
        )
        return {
            "ok": True,
            **media,
            "qcReport": {"level1": res.get("qcReport") or {}},
        }
    finally:
        cleanup_work_dir(work_dir)


@router.post("/scenes/generate-code")
def generate_scene_code(req: GenerateSceneCodeRequest):
    storage = get_default_storage()
    work_dir = make_safe_work_dir("s", project_id=req.projectId, entity_id=req.sceneId, create=False)
    try:
        result = generate_scene_code_with_qc(
            scene=req.scene, scene_index=req.sceneIndex, total_scenes=req.totalScenes,
            aspect_ratio=req.aspectRatio, shared_visual_code=req.sharedVisualCode,
            content_track=req.contentTrack, visual_mode=req.visualMode, world_preset=req.worldPreset,
            concept_metaphors=req.conceptMetaphors, visual_bible=req.visualBible, prev_scene_summary=req.prevSceneSummary,
            style_slug=req.styleSlug, style_markdown=req.styleMarkdown, style_meta=req.styleMeta, audio_mode=req.audioMode,
            instruction=req.instruction, existing_code=req.existingCode, selected_cue_indices=req.selectedCueIndices,
            edit_memory_positive=req.editMemoryPositive, edit_memory_negative=req.editMemoryNegative, max_retries=req.maxRetries,
            work_dir=work_dir, llm_config=parse_llm_config(req.llmConfig), vlm_config=parse_llm_config(req.vlmConfig),
            progress_cb=make_job_progress_callback(req.progressJobId),
        )
        media = save_scene_media_bundle(
            storage,
            user_id=req.userId,
            project_id=req.projectId,
            scene_id=req.sceneId,
            versioned=True,
            keyframes=result.get("keyframes"),
            contact_sheet_path=result.get("contactSheetPath"),
            blind_contact_sheet_path=result.get("blindContactSheetPath"),
            preview_clip_path=result.get("previewClipPath"),
        )
        return {
            "ok": True,
            "code": result["code"],
            "status": result["status"],
            "attempts": result["attempts"],
            "qcReport": result["qcReport"],
            "sfxEvents": result["sfxEvents"],
            **media,
            "previewWarning": result.get("previewWarning", ""),
            "usageRecords": result.get("usageRecords", []),
        }
    finally:
        cleanup_work_dir(work_dir)


@router.post("/scenes/vlm-refine")
def vlm_refine_scene(req: VlmRefineSceneRequest):
    storage = get_default_storage()
    work_dir = make_safe_work_dir("vlm", project_id=req.projectId, entity_id=req.sceneId, create=False)
    try:
        existing_sheet_path = resolve_media_url_to_local_path(storage, req.existingBlindSheetUrl)
        result = refine_scene_with_vlm_audit(
            scene=req.scene, existing_code=req.existingCode, scene_index=req.sceneIndex, total_scenes=req.totalScenes,
            aspect_ratio=req.aspectRatio, shared_visual_code=req.sharedVisualCode,
            content_track=req.contentTrack, visual_mode=req.visualMode, world_preset=req.worldPreset,
            concept_metaphors=req.conceptMetaphors, visual_bible=req.visualBible, prev_scene_summary=req.prevSceneSummary,
            style_slug=req.styleSlug, style_markdown=req.styleMarkdown, style_meta=req.styleMeta, audio_mode=req.audioMode,
            user_focus=req.userFocus, selected_cue_indices=req.selectedCueIndices,
            edit_memory_positive=req.editMemoryPositive, edit_memory_negative=req.editMemoryNegative,
            existing_blind_sheet_path=existing_sheet_path, work_dir=work_dir,
            llm_config=parse_llm_config(req.llmConfig), vlm_config=parse_llm_config(req.vlmConfig),
            progress_cb=make_job_progress_callback(req.progressJobId),
        )

        if not result.get("refined"):
            return {
                "ok": True,
                "refined": False,
                "vlmAudit": result.get("vlmAudit") or {},
                "usageRecords": result.get("usageRecords", []),
            }

        media = save_scene_media_bundle(
            storage,
            user_id=req.userId,
            project_id=req.projectId,
            scene_id=req.sceneId,
            versioned=True,
            keyframes=result.get("keyframes"),
            contact_sheet_path=result.get("contactSheetPath"),
            blind_contact_sheet_path=result.get("blindContactSheetPath"),
            preview_clip_path=result.get("previewClipPath"),
        )
        return {
            "ok": True,
            "refined": True,
            "vlmAudit": result.get("vlmAudit") or {},
            "appliedInstruction": result.get("appliedInstruction", ""),
            "code": result["code"],
            "status": result["status"],
            "attempts": result["attempts"],
            "qcReport": result["qcReport"],
            "sfxEvents": result["sfxEvents"],
            **media,
            "previewWarning": result.get("previewWarning", ""),
            "usageRecords": result.get("usageRecords", []),
        }
    finally:
        cleanup_work_dir(work_dir)


@router.post("/scenes/render")
def render_scene_clip(req: RenderSceneRequest):
    if req.fps not in (30, 60):
        raise WorkflowError("仅支持 30fps（预览）或 60fps（发布成片）。", status_code=400, code="UNSUPPORTED_FPS")

    storage = get_default_storage()
    work_dir = make_safe_work_dir("render", project_id=req.projectId, entity_id=req.sceneId)
    try:
        out_mp4 = work_dir / f"scene_{req.fps}fps.mp4"
        w, h = (1080, 1920) if str(req.aspectRatio or "").strip() == "9:16" else (1920, 1080)
        client = HtmlRenderClient()
        try:
            res = client.render_scene(
                code=req.code, duration=req.durationSec, output_path=out_mp4, fps=req.fps, beats=req.beats,
                width=w, height=h, style_meta=req.styleMeta, hide_subtitles=req.hideSubtitles,
                subtitles=req.subtitles or None, shared_visual_code=req.sharedVisualCode,
            )
        except RenderWorkerError as exc:
            raise WorkflowError(
                f"单段视频渲染失败：{exc}",
                status_code=503 if exc.is_infra_error else 422,
                code="RENDER_WORKER_UNAVAILABLE" if exc.is_infra_error else "SCENE_RENDER_FAILED",
            ) from exc
        suffix = "_nosub" if req.hideSubtitles else ""
        clip_url = storage.save_file(
            out_mp4, f"u_{req.userId}/projects/{req.projectId}/scenes/{req.sceneId}/clip_{req.fps}fps{suffix}.mp4"
        )
        return {
            "ok": True,
            "renderedClipUrl": clip_url,
            "renderedClipPath": "",
            "renderedFps": req.fps,
            "totalFrames": res.get("totalFrames", 0),
            "sfxEvents": res.get("sfxEvents", []),
        }
    finally:
        cleanup_work_dir(work_dir)


@router.post("/projects/mux")
def mux_project(req: MuxProjectRequest):
    if not req.scenes:
        raise WorkflowError("缺少可拼接的分镜列表。", status_code=400, code="SCENES_EMPTY")
    storage = get_default_storage()
    work_dir = make_safe_work_dir("mux", project_id=req.projectId)
    try:
        resolved_scenes = resolve_mux_scenes(req.scenes, storage, prefer_preview_clip=False)
        out_mp4 = work_dir / "final_1080p.mp4"
        out_srt = work_dir / "final_1080p.srt"
        bgm_file = resolve_within_media_root(req.bgmPath, storage, "配乐文件路径") if req.bgmPath else None
        try:
            mux_res = mux_final_video(
                scenes=resolved_scenes,
                output_mp4_path=out_mp4,
                output_srt_path=out_srt,
                audio_mode=req.audioMode,
                world_preset=req.worldPreset,
                bgm_id=req.bgmId,
                bgm_path=bgm_file if (bgm_file and bgm_file.exists()) else None,
                bgm_bpm=req.bgmBpm,
                bgm_beat_offset_ms=req.bgmBeatOffsetMs,
                work_dir=work_dir,
            )
        except (RuntimeError, ValueError) as exc:
            raise WorkflowError(str(exc), status_code=500, code="MUX_FAILED") from exc
        is_silent_export = bool(req.silentExport)
        mp4_key = (
            f"u_{req.userId}/projects/{req.projectId}/output_silent.mp4"
            if is_silent_export
            else f"u_{req.userId}/projects/{req.projectId}/output.mp4"
        )
        srt_key = (
            f"u_{req.userId}/projects/{req.projectId}/output_silent.srt"
            if is_silent_export
            else f"u_{req.userId}/projects/{req.projectId}/output.srt"
        )
        return {
            "ok": True,
            "outputVideoUrl": storage.save_file(out_mp4, mp4_key),
            "outputSrtUrl": storage.save_file(out_srt, srt_key),
            "silentExport": is_silent_export,
            **mux_res,
        }
    finally:
        cleanup_work_dir(work_dir)


@router.post("/projects/preview-mux")
def preview_mux_project(req: MuxProjectRequest):
    """Fast (~1s) lossless `-c:v copy` concat of per-scene 30fps preview clips + audio for full-film preview."""
    if not req.scenes:
        raise WorkflowError("缺少可拼接的分镜列表。", status_code=400, code="SCENES_EMPTY")
    storage = get_default_storage()
    work_dir = make_safe_work_dir("prevmux", project_id=req.projectId)
    try:
        resolved_scenes = resolve_mux_scenes(req.scenes, storage, prefer_preview_clip=True)
        out_mp4 = work_dir / "preview_full_30fps.mp4"
        out_srt = work_dir / "preview_full_30fps.srt"
        bgm_file = resolve_within_media_root(req.bgmPath, storage, "配乐文件路径") if req.bgmPath else None
        try:
            mux_res = mux_final_video(
                scenes=resolved_scenes,
                output_mp4_path=out_mp4,
                output_srt_path=out_srt,
                audio_mode=req.audioMode,
                world_preset=req.worldPreset,
                bgm_id=req.bgmId,
                bgm_path=bgm_file if (bgm_file and bgm_file.exists()) else None,
                bgm_bpm=req.bgmBpm,
                bgm_beat_offset_ms=req.bgmBeatOffsetMs,
                work_dir=work_dir,
            )
        except (RuntimeError, ValueError) as exc:
            raise WorkflowError(str(exc), status_code=500, code="PREVIEW_MUX_FAILED") from exc
        preview_url = storage.save_file(out_mp4, f"u_{req.userId}/projects/{req.projectId}/preview_full_30fps.mp4")
        return {
            "ok": True,
            "previewVideoUrl": preview_url,
            **mux_res,
        }
    finally:
        cleanup_work_dir(work_dir)
