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
from app.video.renderer_client import SkiaRenderClient
from app.video.storage import get_default_storage, get_video_tmp_dir
from app.video.styles.builtins import BUILTIN_STYLES, get_builtin_style
from app.video.styles.style_compiler import compile_style_spec
from app.video.workflows.prop_library_graph import generate_prop_library
from app.video.workflows.scene_code_graph import (
    generate_scene_code_with_qc,
    refine_scene_with_vlm_audit,
)
from app.video.workflows.scene_templates import (
    generate_deterministic_cinema_16x9_code,
    generate_deterministic_scene_code,
)
from app.video.workflows.storyboard_graph import (
    refresh_scene_timing,
    run_concepts_pipeline,
    run_storyboard_pipeline,
)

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
    avoidMetaphors: list[str] = Field(default_factory=list)
    lockedMetaphors: list[dict[str, Any]] = Field(default_factory=list)
    regenerateAttempt: int = 0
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
    sceneCount: int = 3
    synthesizeTts: bool = False
    styleName: str = ""
    styleMeta: dict[str, Any] | None = None
    llmConfig: dict[str, Any] | None = None


class GeneratePropLibraryRequest(BaseModel):
    userId: int
    projectId: str
    topic: str = ""
    worldPreset: str = "nocturne"
    visualBible: str = ""
    conceptMetaphors: list[dict[str, Any]] | None = None
    scenes: list[dict[str, Any]] | None = None
    styleSlug: str = "ordo-swiss-cinema"
    styleMarkdown: str | None = None
    styleMeta: dict[str, Any] | None = None
    instruction: str = ""
    existingCode: str = ""
    maxRetries: int = 2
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
    burnSubtitles: bool = True
    instruction: str = ""
    existingCode: str = ""
    propLibraryCode: str = ""
    propLibraryManifest: list[dict[str, Any]] = Field(default_factory=list)
    editMemoryPositive: list[str] = Field(default_factory=list)
    editMemoryNegative: list[str] = Field(default_factory=list)
    maxRetries: int | None = None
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
    burnSubtitles: bool = True
    existingCode: str
    existingBlindSheetUrl: str = ""
    userFocus: str = ""
    propLibraryCode: str = ""
    propLibraryManifest: list[dict[str, Any]] = Field(default_factory=list)
    editMemoryPositive: list[str] = Field(default_factory=list)
    editMemoryNegative: list[str] = Field(default_factory=list)
    llmConfig: dict[str, Any] | None = None
    vlmConfig: dict[str, Any] | None = None


class RenderSceneRequest(BaseModel):
    userId: int
    projectId: str
    sceneId: str
    code: str
    propLibraryCode: str = ""
    aspectRatio: str = "16:9"
    durationSec: float = 14.0
    fps: int = 60
    beats: list[float] = Field(default_factory=list)
    subtitles: list[dict[str, Any]] = Field(default_factory=list)
    styleMeta: dict[str, Any] | None = None
    audioMode: str = "cinema_sfx"
    burnSubtitles: bool = True
    hideSubtitles: bool = False
    audioWords: list[dict[str, Any]] = Field(default_factory=list)


class MuxProjectRequest(BaseModel):
    userId: int
    projectId: str
    audioMode: str = "cinema_sfx"
    worldPreset: str = "nocturne"
    bgmId: str = ""
    bgmPath: str | None = None
    bgmBpm: int | None = None
    bgmBeatOffsetMs: int = 0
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
    propLibraryCode: str = ""
    aspectRatio: str = "16:9"
    durationSec: float = 14.0
    beats: list[float] = Field(default_factory=list)
    sampleTimes: list[float] = Field(default_factory=list)
    subtitles: list[dict[str, Any]] = Field(default_factory=list)
    styleMeta: dict[str, Any] | None = None
    audioMode: str = "cinema_sfx"
    burnSubtitles: bool = True
    audioWords: list[dict[str, Any]] = Field(default_factory=list)
    previewFps: int = 30


@router.get("/styles/builtins")
def list_builtin_styles():
    return {"ok": True, "styles": list(BUILTIN_STYLES)}


@router.get("/bgm/catalog")
def list_bgm_catalog():
    return {"ok": True, "tracks": list(BUILTIN_BGM_CATALOG)}


@router.post("/bgm/analyze")
def analyze_bgm(req: AnalyzeBgmRequest):
    p = Path(req.filePath)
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


@router.post("/styles/preview")
def preview_style(req: StylePreviewRequest):
    """Renders 1 static keyframe PNG + 1 5-second 30fps try-on MP4 via native Skia Worker."""
    storage = get_default_storage()
    work_dir = get_video_tmp_dir() / f"style_preview_{req.styleId}_{uuid.uuid4().hex[:8]}"
    work_dir.mkdir(parents=True, exist_ok=True)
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
        kfs = res.get("keyframes") or []
        frame_url = ""
        if kfs:
            mid = Path(kfs[min(1, len(kfs) - 1)])
            frame_url = storage.save_file(mid, f"u_{req.userId}/styles/{req.styleId}/preview_frame.png")
        clip_url = storage.save_file(preview_mp4, f"u_{req.userId}/styles/{req.styleId}/preview_5s.mp4")

        return {
            "ok": True,
            "previewFrameUrl": frame_url,
            "previewClipUrl": clip_url,
            "qcReport": res.get("qcReport") or {},
        }
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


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
        avoid_metaphors=req.avoidMetaphors,
        locked_metaphors=req.lockedMetaphors,
        regenerate_attempt=req.regenerateAttempt,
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
        synthesize_tts=req.synthesizeTts,
        style_name=req.styleName,
        style_meta=req.styleMeta,
        llm_config=_parse_llm_config(req.llmConfig),
    )
    # Persist synthesized narrated TTS MP3 tracks to media storage so mux_project always finds them
    storage = get_default_storage()
    uid = req.userId or 0
    for sc in result.get("scenes") or []:
        a_path = Path(str(sc.get("audioPath") or ""))
        if sc.get("audioPath") and a_path.exists() and a_path.is_file():
            sc["audioUrl"] = storage.save_file(a_path, f"u_{uid}/tts/{a_path.name}")
    return {"ok": True, **result}


@router.post("/scenes/refresh-timing")
def refresh_timing(req: RefreshSceneTimingRequest):
    out = refresh_scene_timing(
        audio_mode=req.audioMode,
        narration=req.narration,
        beat_count=req.beatCount,
        bgm_bpm=req.bgmBpm,
        bgm_beat_offset_ms=req.bgmBeatOffsetMs,
        voice_id=req.voiceId,
        synthesize_tts=req.synthesizeTts,
        subtitles=req.subtitles,
        duration_sec=req.durationSec,
    )
    audio_url = ""
    a_path = Path(str(out.get("audioPath") or ""))
    if out.get("audioPath") and a_path.exists() and a_path.is_file():
        storage = get_default_storage()
        audio_url = storage.save_file(a_path, f"u_{req.userId}/tts/{a_path.name}")
    return {"ok": True, **out, "audioUrl": audio_url}


@router.post("/scenes/preview-only")
def preview_scene_only(req: PreviewSceneOnlyRequest):
    """0-Token instant re-preview of existing scene JS under a new styleMeta."""
    storage = get_default_storage()
    work_dir = get_video_tmp_dir() / f"p_{req.projectId}" / f"prev_{req.sceneId}_{uuid.uuid4().hex[:6]}"
    work_dir.mkdir(parents=True, exist_ok=True)
    try:
        preview_mp4 = work_dir / "preview_30fps.mp4"
        reserve_band = (req.audioMode == "narrated")
        burn_subtitles = bool(req.burnSubtitles) and reserve_band
        width, height = (1080, 1920) if req.aspectRatio == "9:16" else (1920, 1080)

        safe_preview_fps = max(10, min(30, int(req.previewFps or 30)))
        client = SkiaRenderClient()
        res = client.run_qc(
            code=req.code,
            duration=req.durationSec,
            beats=req.beats,
            width=width,
            height=height,
            style_meta=req.styleMeta or {},
            reserve_subtitle_band=reserve_band,
            burn_subtitles=burn_subtitles,
            audio_words=req.audioWords,
            sample_times=req.sampleTimes or None,
            subtitles=req.subtitles or None,
            output_dir=work_dir / "kf",
            preview_output_path=preview_mp4,
            preview_fps=safe_preview_fps,
            force_preview=True,
            prop_library_code=req.propLibraryCode or "",
        )
        frame_urls: list[str] = []
        for idx, kf in enumerate(res.get("keyframes") or []):
            p = Path(kf)
            if p.exists():
                frame_urls.append(
                    storage.save_file(p, f"u_{req.userId}/projects/{req.projectId}/scenes/{req.sceneId}/kf_{idx}.png")
                )
        contact_sheet_url = ""
        cs_path = Path(res.get("contactSheetPath") or "")
        if res.get("contactSheetPath") and cs_path.exists():
            contact_sheet_url = storage.save_file(
                cs_path, f"u_{req.userId}/projects/{req.projectId}/scenes/{req.sceneId}/contact_sheet.png"
            )
        blind_contact_sheet_url = ""
        bcs_path = Path(res.get("blindContactSheetPath") or "")
        if res.get("blindContactSheetPath") and bcs_path.exists():
            blind_contact_sheet_url = storage.save_file(
                bcs_path, f"u_{req.userId}/projects/{req.projectId}/scenes/{req.sceneId}/blind_contact_sheet.png"
            )
        preview_clip_url = ""
        if preview_mp4.exists():
            preview_clip_url = storage.save_file(
                preview_mp4, f"u_{req.userId}/projects/{req.projectId}/scenes/{req.sceneId}/preview_30fps.mp4"
            )
        return {
            "ok": True,
            "previewFrames": frame_urls,
            "contactSheetUrl": contact_sheet_url,
            "blindContactSheetUrl": blind_contact_sheet_url,
            "previewClipUrl": preview_clip_url,
            "qcReport": {"level1": res.get("qcReport") or {}},
        }
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


@router.post("/projects/generate-props")
def generate_project_props(req: GeneratePropLibraryRequest):
    storage = get_default_storage()
    work_dir = get_video_tmp_dir() / f"p_{req.projectId}" / f"props_{uuid.uuid4().hex[:6]}"
    try:
        res = generate_prop_library(
            topic=req.topic,
            visual_bible=req.visualBible,
            concept_metaphors=req.conceptMetaphors,
            scenes=req.scenes,
            world_preset=req.worldPreset,
            style_slug=req.styleSlug,
            style_markdown=req.styleMarkdown,
            style_meta=req.styleMeta,
            instruction=req.instruction,
            existing_code=req.existingCode,
            max_retries=req.maxRetries,
            work_dir=work_dir,
            llm_config=_parse_llm_config(req.llmConfig),
        )
        sheet_url = ""
        sheet_p = Path(str(res.get("sheetPath") or ""))
        if res.get("sheetPath") and sheet_p.exists():
            tag = uuid.uuid4().hex[:8]
            sheet_url = storage.save_file(sheet_p, f"u_{req.userId}/projects/{req.projectId}/props/sheet_{tag}.png")
        return {
            "ok": True,
            "code": res["code"],
            "manifest": res.get("manifest") or [],
            "sheetUrl": sheet_url,
            "attempts": res.get("attempts", 1),
            "usageRecords": res.get("usageRecords") or [],
        }
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


@router.post("/scenes/generate-code")
def generate_scene_code(req: GenerateSceneCodeRequest):
    storage = get_default_storage()
    work_dir = get_video_tmp_dir() / f"p_{req.projectId}" / f"s_{req.sceneId}_{uuid.uuid4().hex[:6]}"
    try:
        result = generate_scene_code_with_qc(
            scene=req.scene,
            scene_index=req.sceneIndex,
            total_scenes=req.totalScenes,
            aspect_ratio=req.aspectRatio,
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
            burn_subtitles=req.burnSubtitles,
            instruction=req.instruction,
            existing_code=req.existingCode,
            prop_library_code=req.propLibraryCode,
            prop_library_manifest=req.propLibraryManifest,
            edit_memory_positive=req.editMemoryPositive,
            edit_memory_negative=req.editMemoryNegative,
            max_retries=req.maxRetries,
            work_dir=work_dir,
            llm_config=_parse_llm_config(req.llmConfig),
            vlm_config=_parse_llm_config(req.vlmConfig),
        )

        # Store each generated version under a unique subfolder so history rollback preserves old media
        ver_tag = uuid.uuid4().hex[:8]
        ver_prefix = f"u_{req.userId}/projects/{req.projectId}/scenes/{req.sceneId}/v_{ver_tag}"

        frame_urls: list[str] = []
        for idx, kf in enumerate(result.get("keyframes") or []):
            p = Path(kf)
            if p.exists():
                frame_urls.append(
                    storage.save_file(p, f"{ver_prefix}/kf_{idx}.png")
                )

        contact_sheet_url = ""
        cs_path = Path(result.get("contactSheetPath") or "")
        if result.get("contactSheetPath") and cs_path.exists():
            contact_sheet_url = storage.save_file(
                cs_path, f"{ver_prefix}/contact_sheet.png"
            )

        blind_contact_sheet_url = ""
        bcs_path = Path(result.get("blindContactSheetPath") or "")
        if result.get("blindContactSheetPath") and bcs_path.exists():
            blind_contact_sheet_url = storage.save_file(
                bcs_path, f"{ver_prefix}/blind_contact_sheet.png"
            )

        preview_clip_url = ""
        p_clip = Path(result.get("previewClipPath") or "")
        if p_clip.exists():
            preview_clip_url = storage.save_file(
                p_clip, f"{ver_prefix}/preview_30fps.mp4"
            )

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
        shutil.rmtree(work_dir, ignore_errors=True)


@router.post("/scenes/vlm-refine")
def vlm_refine_scene(req: VlmRefineSceneRequest):
    storage = get_default_storage()
    work_dir = get_video_tmp_dir() / f"p_{req.projectId}" / f"vlm_{req.sceneId}_{uuid.uuid4().hex[:6]}"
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
            aspect_ratio=req.aspectRatio,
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
            burn_subtitles=req.burnSubtitles,
            user_focus=req.userFocus,
            prop_library_code=req.propLibraryCode,
            prop_library_manifest=req.propLibraryManifest,
            edit_memory_positive=req.editMemoryPositive,
            edit_memory_negative=req.editMemoryNegative,
            existing_blind_sheet_path=existing_sheet_path,
            work_dir=work_dir,
            llm_config=_parse_llm_config(req.llmConfig),
            vlm_config=_parse_llm_config(req.vlmConfig),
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
            storage.save_file(Path(kf), f"{ver_prefix}/kf_{idx}.png")
            for idx, kf in enumerate(result.get("keyframes") or [])
            if Path(kf).exists()
        ]
        contact_sheet_url = ""
        cs_path = Path(result.get("contactSheetPath") or "")
        if result.get("contactSheetPath") and cs_path.exists():
            contact_sheet_url = storage.save_file(cs_path, f"{ver_prefix}/contact_sheet.png")
        blind_contact_sheet_url = ""
        bcs_path = Path(result.get("blindContactSheetPath") or "")
        if result.get("blindContactSheetPath") and bcs_path.exists():
            blind_contact_sheet_url = storage.save_file(bcs_path, f"{ver_prefix}/blind_contact_sheet.png")
        preview_clip_url = ""
        p_clip = Path(result.get("previewClipPath") or "")
        if result.get("previewClipPath") and p_clip.exists():
            preview_clip_url = storage.save_file(p_clip, f"{ver_prefix}/preview_30fps.mp4")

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
        shutil.rmtree(work_dir, ignore_errors=True)


@router.post("/scenes/render")
def render_scene_clip(req: RenderSceneRequest):
    if req.fps not in (30, 60):
        raise WorkflowError("仅支持 30fps（预览）或 60fps（发布成片）。", status_code=400, code="UNSUPPORTED_FPS")

    storage = get_default_storage()
    work_dir = get_video_tmp_dir() / f"p_{req.projectId}" / f"render_{req.sceneId}_{uuid.uuid4().hex[:6]}"
    work_dir.mkdir(parents=True, exist_ok=True)
    try:
        out_mp4 = work_dir / f"scene_{req.fps}fps.mp4"
        width, height = (1080, 1920) if req.aspectRatio == "9:16" else (1920, 1080)

        client = SkiaRenderClient()
        res = client.render_scene(
            code=req.code,
            duration=req.durationSec,
            output_path=out_mp4,
            fps=req.fps,
            beats=req.beats,
            width=width,
            height=height,
            style_meta=req.styleMeta,
            reserve_subtitle_band=(req.audioMode == "narrated"),
            burn_subtitles=req.burnSubtitles and (req.audioMode == "narrated"),
            hide_subtitles=req.hideSubtitles,
            audio_words=req.audioWords,
            subtitles=req.subtitles or None,
            prop_library_code=req.propLibraryCode or "",
        )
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
        shutil.rmtree(work_dir, ignore_errors=True)


@router.post("/projects/mux")
def mux_project(req: MuxProjectRequest):
    storage = get_default_storage()
    work_dir = get_video_tmp_dir() / f"p_{req.projectId}" / f"mux_{uuid.uuid4().hex[:6]}"
    work_dir.mkdir(parents=True, exist_ok=True)
    try:
        resolved_scenes: list[dict[str, Any]] = []
        for s in req.scenes:
            clip_path = s.get("clipPath")
            if not clip_path and s.get("renderedClipUrl"):
                raw_url = str(s["renderedClipUrl"]).split("?", 1)[0]
                key = raw_url.removeprefix("/api/video/media/")
                found = storage.resolve_local_path(key)
                if found:
                    clip_path = str(found)
            if not clip_path or not Path(clip_path).exists():
                raise WorkflowError(f"缺少已渲染的单幕片段：{s.get('sceneId') or s.get('sceneOrder')}", status_code=400)
            audio_path = s.get("audioPath")
            if not audio_path and s.get("audioUrl"):
                raw_a = str(s["audioUrl"]).split("?", 1)[0]
                a_key = raw_a.removeprefix("/api/video/media/")
                found_a = storage.resolve_local_path(a_key)
                if found_a:
                    audio_path = str(found_a)
            resolved_scenes.append({**s, "clipPath": clip_path, "audioPath": audio_path or ""})

        out_mp4 = work_dir / "final_1080p.mp4"
        out_srt = work_dir / "final_1080p.srt"
        bgm_file = Path(req.bgmPath) if req.bgmPath else None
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
        video_url = storage.save_file(out_mp4, f"u_{req.userId}/projects/{req.projectId}/output.mp4")
        srt_url = storage.save_file(out_srt, f"u_{req.userId}/projects/{req.projectId}/output.srt")
        return {
            "ok": True,
            "outputVideoUrl": video_url,
            "outputSrtUrl": srt_url,
            **mux_res,
        }
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


@router.post("/projects/preview-mux")
def preview_mux_project(req: MuxProjectRequest):
    """Fast (~1s) lossless `-c:v copy` concat of per-scene 30fps preview clips + audio for full-film preview."""
    storage = get_default_storage()
    work_dir = get_video_tmp_dir() / f"p_{req.projectId}" / f"prevmux_{uuid.uuid4().hex[:6]}"
    work_dir.mkdir(parents=True, exist_ok=True)
    try:
        resolved_scenes: list[dict[str, Any]] = []
        for s in req.scenes:
            clip_path = s.get("clipPath")
            if not clip_path:
                raw_url = str(s.get("previewClipUrl") or s.get("renderedClipUrl") or "").split("?", 1)[0]
                if raw_url:
                    key = raw_url.removeprefix("/api/video/media/")
                    found = storage.resolve_local_path(key)
                    if found:
                        clip_path = str(found)
            if not clip_path or not Path(clip_path).exists():
                raise WorkflowError(f"第 {s.get('sceneOrder') or '?'} 幕尚未生成预览片，无法拼接整片预览。", status_code=400, code="SCENE_PREVIEW_MISSING")
            audio_path = s.get("audioPath")
            if not audio_path and s.get("audioUrl"):
                raw_a = str(s["audioUrl"]).split("?", 1)[0]
                found_a = storage.resolve_local_path(raw_a.removeprefix("/api/video/media/"))
                if found_a:
                    audio_path = str(found_a)
            resolved_scenes.append({**s, "clipPath": clip_path, "audioPath": audio_path or ""})

        out_mp4 = work_dir / "preview_full_30fps.mp4"
        out_srt = work_dir / "preview_full_30fps.srt"
        bgm_file = Path(req.bgmPath) if req.bgmPath else None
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
        preview_url = storage.save_file(out_mp4, f"u_{req.userId}/projects/{req.projectId}/preview_full_30fps.mp4")
        return {
            "ok": True,
            "previewVideoUrl": preview_url,
            **mux_res,
        }
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
