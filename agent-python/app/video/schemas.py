from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.llm.client import LlmConfig


def parse_llm_config(raw: dict[str, Any] | None) -> LlmConfig | None:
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
    aspectRatio: str = "16:9"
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
    projectId: str = ""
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
    sharedVisualCode: str = ""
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
    sharedVisualCode: str = ""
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
    sharedVisualCode: str = ""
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
    sharedVisualCode: str = ""
    aspectRatio: str = "16:9"
    durationSec: float = 14.0
    beats: list[float] = Field(default_factory=list)
    sampleTimes: list[float] = Field(default_factory=list)
    subtitles: list[dict[str, Any]] = Field(default_factory=list)
    styleMeta: dict[str, Any] | None = None
    audioMode: str = "cinema_sfx"
    previewFps: int = 30
    versioned: bool = False
