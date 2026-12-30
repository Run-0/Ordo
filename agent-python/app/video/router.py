from __future__ import annotations

from pathlib import Path
import shutil
from typing import Any
import uuid

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.llm.client import LlmConfig, WorkflowError
from app.video.audio.bgm_catalog import BUILTIN_BGM_CATALOG, analyze_bgm_beats
from app.video.audio.mux import mux_final_video, resolve_ffmpeg_bin
from app.video.path_guard import make_safe_work_dir, resolve_within_media_root
from app.video.progress_reporter import make_job_progress_callback
from app.video.renderer_client import RenderWorkerError, SkiaRenderClient
from app.video.storage import get_default_storage
from app.video.styles.builtins import BUILTIN_STYLES, get_builtin_style
from app.video.styles.style_compiler import compile_style_spec
from app.video.workflows.scene_code_graph import generate_scene_code_with_qc, refine_scene_with_vlm_audit
from app.video.workflows.scene_templates import generate_deterministic_cinema_16x9_code
from app.video.workflows.storyboard_graph import refresh_scene_timing, run_concepts_pipeline, run_storyboard_pipeline

router = APIRouter(prefix="/internal/video", tags=["video"])


def _parse_llm_config(raw: dict[str, Any] | None) -> LlmConfig | None:
    if not isinstance(raw, dict):
        return None
    base_url = str(raw.get("baseUrl") or "").strip()
    model = str(raw.get("model") or "").strip()
    if not base_url or not model:
        return None
    return LlmConfig(
        provider_id=str(raw.get("providerId") or "custom"),
        provider_name=str(raw.get("providerName") or "Custom"),
        base_url=base_url,
        model=model,
        api_key=str(raw.get("apiKey") or ""),
        allow_local_http=bool(raw.get("allowLocalHttp", False)),
        check_balance=bool(raw.get("checkBalance", True)),
        thinking_mode=str(raw.get("thinkingMode") or "default").strip(),
        thinking_dialect=str(raw.get("thinkingDialect") or "none").strip(),
        api_protocol=str(raw.get("apiProtocol") or "openai_chat").strip(),
    )


class StyleCompileRequest(BaseModel):
    name: str = ""
    rawInput: str = ""
    llmConfig: dict[str, Any] | None = None


class StylePreviewRequest(BaseModel):
    userId: int
    styleId: str
    name: str = "自定义风格"
    compiledStyleMarkdown: str = ""
    meta: dict[str, Any] = Field(default_factory=dict)


class ConceptsRequest(BaseModel):
    userId: int | None = None
    topic: str
    knowledgeMode: str | None = None
    contentTrack: str = "auto"
    visualMode: str = "auto"
    referenceText: str = ""
    kbSources: list[dict[str, Any]] | None = None
    styleName: str = ""
    worldPreset: str = ""
    directionHint: str = ""
    currentPlan: dict[str, Any] | None = None
    avoidMetaphors: list[str] = Field(default_factory=list)
    lockedMetaphors: list[dict[str, Any]] = Field(default_factory=list)
    regenerateAttempt: int = 0
    targetDurationSec: int = 0
    llmConfig: dict[str, Any] | None = None


class StoryboardRequest(BaseModel):
    userId: int | None = None
    topic: str
    knowledgeMode: str | None = None
    contentTrack: str = "auto"
    visualMode: str = "auto"
    audioMode: str = "cinema_sfx"
    aspectRatio: str = "16:9"
    worldPreset: str = ""
    conceptMetaphors: list[dict[str, Any]] | None = None
    skipConcepts: bool = False
    visualBible: str = ""
    directionHint: str = ""
    referenceText: str = ""
    kbSources: list[dict[str, Any]] | None = None
    bgmId: str = ""
    bgmBpm: int | None = None
    bgmBeatOffsetMs: int | None = None
    voiceId: str = "zh-CN-XiaoxiaoNeural"
    sceneCount: int = 0
    targetDurationSec: int = 0
    synthesizeTts: bool = False
    styleName: str = ""
    styleMeta: dict[str, Any] | None = None
    llmConfig: dict[str, Any] | None = None


class GenerateSceneCodeRequest(BaseModel):
    userId: int
    projectId: str
    sceneId: str
    sceneIndex: int = 0
    totalScenes: int = 3
    aspectRatio: str = "16:9"
    contentTrack: str = "auto"
    visualMode: str = "auto"
    worldPreset: str = "nocturne"
    conceptMetaphors: list[dict[str, Any]] | None = None
    visualBible: str = ""
    prevSceneSummary: str = ""
    scene: dict[str, Any]
    styleSlug: str = "ordo-swiss-cinema"
    styleMarkdown: str | None = None
    styleMeta: dict[str, Any] | None = None
    audioMode: str = "cinema_sfx"
    instruction: str = ""
    existingCode: str = ""
    selectedCueIndices: list[int] = Field(default_factory=list)
    editMemoryPositive: list[str] = Field(default_factory=list)
    editMemoryNegative: list[str] = Field(default_factory=list)
    maxRetries: int | None = None
    progressJobId: str = ""
    llmConfig: dict[str, Any] | None = None
    vlmConfig: dict[str, Any] | None = None


class VlmRefineSceneRequest(BaseModel):
    userId: int
    projectId: str
    sceneId: str
    sceneIndex: int = 0
    totalScenes: int = 3
    aspectRatio: str = "16:9"
    contentTrack: str = "auto"
    visualMode: str = "auto"
    worldPreset: str = "nocturne"
    conceptMetaphors: list[dict[str, Any]] | None = None
    visualBible: str = ""
    prevSceneSummary: str = ""
    scene: dict[str, Any]
    styleSlug: str = "ordo-swiss-cinema"
    styleMarkdown: str | None = None
    styleMeta: dict[str, Any] | None = None
    audioMode: str = "cinema_sfx"
    existingCode: str
    existingBlindSheetUrl: str = ""
    userFocus: str = ""
    selectedCueIndices: list[int] = Field(default_factory=list)
    editMemoryPositive: list[str] = Field(default_factory=list)
    editMemoryNegative: list[str] = Field(default_factory=list)
    progressJobId: str = ""
    llmConfig: dict[str, Any] | None = None
    vlmConfig: dict[str, Any] | None = None


class RenderSceneRequest(BaseModel):
    userId: int
    projectId: str
    sceneId: str
    code: str
    aspectRatio: str = "16:9"
    durationSec: float = 14.0
    fps: int = 60
    beats: list[float] = Field(default_factory=list)
    subtitles: list[dict[str, Any]] = Field(default_factory=list)
    styleMeta: dict[str, Any] | None = None
    audioMode: str = "cinema_sfx"
    hideSubtitles: bool = False


class MuxProjectRequest(BaseModel):
    userId: int
    projectId: str
    audioMode: str = "cinema_sfx"
    worldPreset: str = "nocturne"
    bgmId: str = ""
    bgmPath: str | None = None
    bgmBpm: int | None = None
    bgmBeatOffsetMs: int = 0
    silentExport: bool = False
    scenes: list[dict[str, Any]]


class AnalyzeBgmRequest(BaseModel):
    filePath: str


class RefreshSceneTimingRequest(BaseModel):
    userId: int
    projectId: str
    sceneId: str
    audioMode: str = "cinema_sfx"
    narration: str = ""
    beatCount: int = 8
    bgmBpm: int = 120
    bgmBeatOffsetMs: int = 0
    voiceId: str = "zh-CN-XiaoxiaoNeural"
    synthesizeTts: bool = True
    subtitles: list[dict[str, Any]] | None = None
    durationSec: float | None = None


class PreviewSceneOnlyRequest(BaseModel):
    userId: int
    projectId: str
    sceneId: str
    code: str
    aspectRatio: str = "16:9"
    durationSec: float = 14.0
    beats: list[float] = Field(default_factory=list)
    sampleTimes: list[float] = Field(default_factory=list)
    subtitles: list[dict[str, Any]] = Field(default_factory=list)
    styleMeta: dict[str, Any] | None = None
    audioMode: str = "cinema_sfx"
    previewFps: int = 30
    versioned: bool = False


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
        llm_config=_parse_llm_config(req.llmConfig),
    )
    return {"ok": True, **compiled}


def _cleanup_work_dir(work_dir: Path) -> None:
    shutil.rmtree(work_dir, ignore_errors=True)
    parent = work_dir.parent
    try:
        if parent.name.startswith("p_") and parent.exists() and not any(parent.iterdir()):
            parent.rmdir()
    except OSError:
        pass


def _save_if_file(storage, raw_path: Any, key: str) -> str:
    clean = str(raw_path or "").strip()
    if not clean:
        return ""
    p = Path(clean)
    if p.is_file():
        return storage.save_file(p, key)
    return ""


@router.post("/styles/preview")
def preview_style(req: StylePreviewRequest):
    """Renders 1 static keyframe PNG + 1 5-second 30fps try-on MP4 via native Skia Worker."""
    storage = get_default_storage()
    work_dir = make_safe_work_dir("style_preview", entity_id=req.styleId)
    try:
        meta = req.meta or get_builtin_style("ordo-swiss-cinema")["meta"]

        demo_scene = {
            "badge": "STYLE TRY-ON · 5S",
            "keyword": f"{req.name} · 质感试妆",
            "narration": "原生 Skia 16:9 电影渲染 · 配色与字幕质感预览",
            "visualIntent": "高尔顿钉板与钟形曲线动态演进",
            "durationSec": 5.0,
            "subtitles": [
                {"startSec": 0.2, "endSec": 1.8, "text": f"{req.name} · 质感试妆预览", "mode": "center_blank", "drawMode": "blank"},
                {"startSec": 2.1, "endSec": 4.7, "text": "16:9 原生 Skia 纯无旁白电影舞台效果", "mode": "bottom", "drawMode": "concrete_action"},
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

        client = SkiaRenderClient()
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
            frame_url = _save_if_file(storage, kfs[min(1, len(kfs) - 1)], f"u_{req.userId}/styles/{req.styleId}/preview_frame.png")
        clip_url = _save_if_file(storage, preview_mp4, f"u_{req.userId}/styles/{req.styleId}/preview_5s.mp4")

        return {
            "ok": True,
            "previewFrameUrl": frame_url,
            "previewClipUrl": clip_url,
            "qcReport": res.get("qcReport") or {},
        }
    finally:
        _cleanup_work_dir(work_dir)


@router.post("/concepts")
def generate_concepts(req: ConceptsRequest):
    if str(req.knowledgeMode or "").strip().upper() not in ("NONE", "KB"):
        raise WorkflowError(
            "必须显式选择知识库模式（NONE 独立创作 或 KB 关联我的知识库）。",
            status_code=400,
            code="KNOWLEDGE_MODE_REQUIRED",
        )
    result = run_concepts_pipeline(
        topic=req.topic,
        knowledge_mode=str(req.knowledgeMode).strip().upper(),
        content_track=req.contentTrack,
        visual_mode=req.visualMode,
        reference_text=req.referenceText,
        user_id=req.userId,
        kb_sources=req.kbSources,
        style_name=req.styleName,
        world_preset=req.worldPreset,
        direction_hint=req.directionHint,
        current_plan=req.currentPlan,
        avoid_metaphors=req.avoidMetaphors,
        locked_metaphors=req.lockedMetaphors,
        regenerate_attempt=req.regenerateAttempt,
        target_duration_sec=req.targetDurationSec,
        llm_config=_parse_llm_config(req.llmConfig),
    )
    return {"ok": True, **result}


@router.post("/storyboard")
def generate_storyboard(req: StoryboardRequest):
    if str(req.knowledgeMode or "").strip().upper() not in ("NONE", "KB"):
        raise WorkflowError(
            "必须显式选择知识库模式（NONE 独立创作 或 KB 关联我的知识库）。",
            status_code=400,
            code="KNOWLEDGE_MODE_REQUIRED",
        )
    result = run_storyboard_pipeline(
        topic=req.topic,
        knowledge_mode=str(req.knowledgeMode).strip().upper(),
        content_track=req.contentTrack,
        visual_mode=req.visualMode,
        audio_mode=req.audioMode,
        aspect_ratio=req.aspectRatio,
        world_preset=req.worldPreset,
        concept_metaphors=req.conceptMetaphors,
        skip_concepts=req.skipConcepts,
        visual_bible=req.visualBible,
        direction_hint=req.directionHint,
        reference_text=req.referenceText,
        user_id=req.userId,
        kb_sources=req.kbSources,
        bgm_id=req.bgmId,
        bgm_bpm=req.bgmBpm,
        bgm_beat_offset_ms=req.bgmBeatOffsetMs,
        voice_id=req.voiceId,
        scene_count=req.sceneCount,
        target_duration_sec=req.targetDurationSec,
        synthesize_tts=req.synthesizeTts,
        style_name=req.styleName,
        style_meta=req.styleMeta,
        llm_config=_parse_llm_config(req.llmConfig),
    )
    return {"ok": True, **result}


@router.post("/scenes/refresh-timing")
def refresh_timing(req: RefreshSceneTimingRequest):
    out = refresh_scene_timing(
        audio_mode=req.audioMode,
        narration=req.narration,
        beat_count=req.beatCount,
        bgm_bpm=req.bgmBpm,
        bgm_beat_offset_ms=req.bgmBeatOffsetMs,
        subtitles=req.subtitles,
        duration_sec=req.durationSec,
    )
    return {"ok": True, **out, "audioUrl": ""}


@router.post("/scenes/preview-only")
def preview_scene_only(req: PreviewSceneOnlyRequest):
    """0-Token instant re-preview of existing scene HTML under a new styleMeta."""
    storage = get_default_storage()
    work_dir = make_safe_work_dir("prev", project_id=req.projectId, entity_id=req.sceneId)
    try:
        preview_mp4 = work_dir / "preview_30fps.mp4"
        safe_preview_fps = max(10, min(30, int(req.previewFps or 30)))
        client = SkiaRenderClient()
        try:
            res = client.run_qc(
                code=req.code,
                duration=req.durationSec,
                beats=req.beats,
                width=1920,
                height=1080,
                style_meta=req.styleMeta or {},
                sample_times=req.sampleTimes or None,
                subtitles=req.subtitles or None,
                output_dir=work_dir / "kf",
                preview_output_path=preview_mp4,
                preview_fps=safe_preview_fps,
                force_preview=True,
            )
        except RenderWorkerError as exc:
            raise WorkflowError(
                f"重新渲染预览失败：{exc}",
                status_code=503 if exc.is_infra_error else 422,
                code="RENDER_WORKER_UNAVAILABLE" if exc.is_infra_error else "SCENE_PREVIEW_FAILED",
            ) from exc
        key_prefix = f"u_{req.userId}/projects/{req.projectId}/scenes/{req.sceneId}" + (f"/v_{uuid.uuid4().hex[:8]}" if req.versioned else "")
        frame_urls: list[str] = []
        for idx, kf in enumerate(res.get("keyframes") or []):
            saved = _save_if_file(storage, kf, f"{key_prefix}/kf_{idx}.png")
            if saved:
                frame_urls.append(saved)
        contact_sheet_url = _save_if_file(storage, res.get("contactSheetPath"), f"{key_prefix}/contact_sheet.png")
        blind_contact_sheet_url = _save_if_file(storage, res.get("blindContactSheetPath"), f"{key_prefix}/blind_contact_sheet.png")
        preview_clip_url = _save_if_file(storage, preview_mp4, f"{key_prefix}/preview_30fps.mp4")
        return {
            "ok": True,
            "previewFrames": frame_urls,
            "contactSheetUrl": contact_sheet_url,
            "blindContactSheetUrl": blind_contact_sheet_url,
            "previewClipUrl": preview_clip_url,
            "qcReport": {"level1": res.get("qcReport") or {}},
        }
    finally:
        _cleanup_work_dir(work_dir)


@router.post("/scenes/generate-code")
def generate_scene_code(req: GenerateSceneCodeRequest):
    storage = get_default_storage()
    work_dir = make_safe_work_dir("s", project_id=req.projectId, entity_id=req.sceneId, create=False)
    try:
        result = generate_scene_code_with_qc(
            scene=req.scene,
            scene_index=req.sceneIndex,
            total_scenes=req.totalScenes,
            aspect_ratio="16:9",
            content_track=req.contentTrack,
            visual_mode=req.visualMode,
            world_preset=req.worldPreset,
            concept_metaphors=req.conceptMetaphors,
            visual_bible=req.visualBible,
            prev_scene_summary=req.prevSceneSummary,
            style_slug=req.styleSlug,
            style_markdown=req.styleMarkdown,
            style_meta=req.styleMeta,
            audio_mode=req.audioMode,
            instruction=req.instruction,
            existing_code=req.existingCode,
            selected_cue_indices=req.selectedCueIndices,
            edit_memory_positive=req.editMemoryPositive,
            edit_memory_negative=req.editMemoryNegative,
            max_retries=req.maxRetries,
            work_dir=work_dir,
            llm_config=_parse_llm_config(req.llmConfig),
            vlm_config=_parse_llm_config(req.vlmConfig),
            progress_cb=make_job_progress_callback(req.progressJobId),
        )

        # Store each generated version under a unique subfolder so history rollback preserves old media
        ver_prefix = f"u_{req.userId}/projects/{req.projectId}/scenes/{req.sceneId}/v_{uuid.uuid4().hex[:8]}"
        frame_urls = [s for idx, kf in enumerate(result.get("keyframes") or []) if (s := _save_if_file(storage, kf, f"{ver_prefix}/kf_{idx}.png"))]
        contact_sheet_url = _save_if_file(storage, result.get("contactSheetPath"), f"{ver_prefix}/contact_sheet.png")
        blind_contact_sheet_url = _save_if_file(storage, result.get("blindContactSheetPath"), f"{ver_prefix}/blind_contact_sheet.png")
        preview_clip_url = _save_if_file(storage, result.get("previewClipPath"), f"{ver_prefix}/preview_30fps.mp4")

        return {
            "ok": True,
            "code": result["code"],
            "status": result["status"],
            "attempts": result["attempts"],
            "qcReport": result["qcReport"],
            "sfxEvents": result["sfxEvents"],
            "previewFrames": frame_urls,
            "contactSheetUrl": contact_sheet_url,
            "blindContactSheetUrl": blind_contact_sheet_url,
            "previewClipUrl": preview_clip_url,
            "previewWarning": result.get("previewWarning", ""),
            "usageRecords": result.get("usageRecords", []),
        }
    finally:
        _cleanup_work_dir(work_dir)


@router.post("/scenes/vlm-refine")
def vlm_refine_scene(req: VlmRefineSceneRequest):
    storage = get_default_storage()
    work_dir = make_safe_work_dir("vlm", project_id=req.projectId, entity_id=req.sceneId, create=False)
    try:
        existing_sheet_path = None
        if req.existingBlindSheetUrl:
            raw_url = str(req.existingBlindSheetUrl).split("?", 1)[0]
            key = raw_url.removeprefix("/api/video/media/")
            found = storage.resolve_local_path(key)
            if found and found.exists():
                existing_sheet_path = found

        result = refine_scene_with_vlm_audit(
            scene=req.scene,
            existing_code=req.existingCode,
            scene_index=req.sceneIndex,
            total_scenes=req.totalScenes,
            aspect_ratio="16:9",
            content_track=req.contentTrack,
            visual_mode=req.visualMode,
            world_preset=req.worldPreset,
            concept_metaphors=req.conceptMetaphors,
            visual_bible=req.visualBible,
            prev_scene_summary=req.prevSceneSummary,
            style_slug=req.styleSlug,
            style_markdown=req.styleMarkdown,
            style_meta=req.styleMeta,
            audio_mode=req.audioMode,
            user_focus=req.userFocus,
            selected_cue_indices=req.selectedCueIndices,
            edit_memory_positive=req.editMemoryPositive,
            edit_memory_negative=req.editMemoryNegative,
            existing_blind_sheet_path=existing_sheet_path,
            work_dir=work_dir,
            llm_config=_parse_llm_config(req.llmConfig),
            vlm_config=_parse_llm_config(req.vlmConfig),
            progress_cb=make_job_progress_callback(req.progressJobId),
        )

        if not result.get("refined"):
            return {
                "ok": True,
                "refined": False,
                "vlmAudit": result.get("vlmAudit") or {},
                "usageRecords": result.get("usageRecords", []),
            }

        ver_tag = uuid.uuid4().hex[:8]
        ver_prefix = f"u_{req.userId}/projects/{req.projectId}/scenes/{req.sceneId}/v_{ver_tag}"
        frame_urls = [
            saved
            for idx, kf in enumerate(result.get("keyframes") or [])
            if (saved := _save_if_file(storage, kf, f"{ver_prefix}/kf_{idx}.png"))
        ]
        contact_sheet_url = _save_if_file(storage, result.get("contactSheetPath"), f"{ver_prefix}/contact_sheet.png")
        blind_contact_sheet_url = _save_if_file(
            storage, result.get("blindContactSheetPath"), f"{ver_prefix}/blind_contact_sheet.png"
        )
        preview_clip_url = _save_if_file(storage, result.get("previewClipPath"), f"{ver_prefix}/preview_30fps.mp4")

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
            "previewFrames": frame_urls,
            "contactSheetUrl": contact_sheet_url,
            "blindContactSheetUrl": blind_contact_sheet_url,
            "previewClipUrl": preview_clip_url,
            "previewWarning": result.get("previewWarning", ""),
            "usageRecords": result.get("usageRecords", []),
        }
    finally:
        _cleanup_work_dir(work_dir)


@router.post("/scenes/render")
def render_scene_clip(req: RenderSceneRequest):
    if req.fps not in (30, 60):
        raise WorkflowError("仅支持 30fps（预览）或 60fps（发布成片）。", status_code=400, code="UNSUPPORTED_FPS")

    storage = get_default_storage()
    work_dir = make_safe_work_dir("render", project_id=req.projectId, entity_id=req.sceneId)
    try:
        out_mp4 = work_dir / f"scene_{req.fps}fps.mp4"

        client = SkiaRenderClient()
        try:
            res = client.render_scene(
                code=req.code,
                duration=req.durationSec,
                output_path=out_mp4,
                fps=req.fps,
                beats=req.beats,
                width=1920,
                height=1080,
                style_meta=req.styleMeta,
                hide_subtitles=req.hideSubtitles,
                subtitles=req.subtitles or None,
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
        _cleanup_work_dir(work_dir)


@router.post("/projects/mux")
def mux_project(req: MuxProjectRequest):
    if not req.scenes:
        raise WorkflowError("缺少可拼接的分镜列表。", status_code=400, code="SCENES_EMPTY")
    storage = get_default_storage()
    work_dir = make_safe_work_dir("mux", project_id=req.projectId)
    try:
        resolved_scenes: list[dict[str, Any]] = []
        for s in req.scenes:
            clip_path = str(resolve_within_media_root(s.get("clipPath"), storage, "单幕片段路径")) if s.get("clipPath") else ""
            if not clip_path and s.get("renderedClipUrl"):
                raw_url = str(s["renderedClipUrl"]).split("?", 1)[0]
                found = storage.resolve_local_path(raw_url.removeprefix("/api/video/media/"))
                if found:
                    clip_path = str(found)
            if not clip_path or not Path(clip_path).exists():
                raise WorkflowError(f"缺少已渲染的单幕片段：{s.get('sceneId') or s.get('sceneOrder')}", status_code=400)
            audio_path = str(resolve_within_media_root(s.get("audioPath"), storage, "单幕音频路径")) if s.get("audioPath") else ""
            if not audio_path and s.get("audioUrl"):
                raw_a = str(s["audioUrl"]).split("?", 1)[0]
                found_a = storage.resolve_local_path(raw_a.removeprefix("/api/video/media/"))
                if found_a:
                    audio_path = str(found_a)
            resolved_scenes.append({**s, "clipPath": clip_path, "audioPath": audio_path or ""})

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
        video_url = storage.save_file(out_mp4, mp4_key)
        srt_url = storage.save_file(out_srt, srt_key)
        return {
            "ok": True,
            "outputVideoUrl": video_url,
            "outputSrtUrl": srt_url,
            "silentExport": is_silent_export,
            **mux_res,
        }
    finally:
        _cleanup_work_dir(work_dir)


@router.post("/projects/preview-mux")
def preview_mux_project(req: MuxProjectRequest):
    """Fast (~1s) lossless `-c:v copy` concat of per-scene 30fps preview clips + audio for full-film preview."""
    if not req.scenes:
        raise WorkflowError("缺少可拼接的分镜列表。", status_code=400, code="SCENES_EMPTY")
    storage = get_default_storage()
    work_dir = make_safe_work_dir("prevmux", project_id=req.projectId)
    try:
        resolved_scenes: list[dict[str, Any]] = []
        for s in req.scenes:
            clip_path = str(resolve_within_media_root(s.get("clipPath"), storage, "预览片段路径")) if s.get("clipPath") else ""
            if not clip_path:
                raw_url = str(s.get("previewClipUrl") or s.get("renderedClipUrl") or "").split("?", 1)[0]
                if raw_url:
                    found = storage.resolve_local_path(raw_url.removeprefix("/api/video/media/"))
                    if found:
                        clip_path = str(found)
            if not clip_path or not Path(clip_path).exists():
                raise WorkflowError(f"第 {s.get('sceneOrder') or '?'} 幕尚未生成预览片，无法拼接整片预览。", status_code=400, code="SCENE_PREVIEW_MISSING")
            audio_path = str(resolve_within_media_root(s.get("audioPath"), storage, "单幕音频路径")) if s.get("audioPath") else ""
            if not audio_path and s.get("audioUrl"):
                raw_a = str(s["audioUrl"]).split("?", 1)[0]
                found_a = storage.resolve_local_path(raw_a.removeprefix("/api/video/media/"))
                if found_a:
                    audio_path = str(found_a)
            resolved_scenes.append({**s, "clipPath": clip_path, "audioPath": audio_path or ""})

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
        _cleanup_work_dir(work_dir)
