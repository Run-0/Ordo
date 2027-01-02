from __future__ import annotations

import logging
from pathlib import Path
import shutil
from typing import Any, Sequence
import uuid

from app.llm.client import WorkflowError
from app.video.path_guard import resolve_within_media_root

logger = logging.getLogger(__name__)
MEDIA_URL_PREFIX = "/api/video/media/"


def cleanup_work_dir(work_dir: Path) -> None:
    shutil.rmtree(work_dir, ignore_errors=True)
    parent = work_dir.parent
    try:
        if parent.name.startswith("p_") and parent.exists() and not any(parent.iterdir()):
            parent.rmdir()
    except OSError as exc:
        logger.debug("Ignoring non-empty or busy parent work dir %s: %s", parent, exc)


def save_if_file(storage: Any, raw_path: Any, key: str) -> str:
    clean = str(raw_path or "").strip()
    if not clean:
        return ""
    p = Path(clean)
    if p.is_file():
        return storage.save_file(p, key)
    return ""


def resolve_media_url_to_local_path(storage: Any, raw_url: Any) -> Path | None:
    clean = str(raw_url or "").split("?", 1)[0].strip()
    if not clean:
        return None
    found = storage.resolve_local_path(clean.removeprefix(MEDIA_URL_PREFIX))
    if found and found.exists():
        return found
    return None


def save_scene_media_bundle(
    storage: Any,
    *,
    user_id: int,
    project_id: str,
    scene_id: str,
    versioned: bool,
    keyframes: Sequence[Any] | None,
    contact_sheet_path: Any,
    blind_contact_sheet_path: Any,
    preview_clip_path: Any,
) -> dict[str, Any]:
    """Persist per-scene keyframes, contact sheets, and 30fps preview clip (optionally versioned)."""
    suffix = f"/v_{uuid.uuid4().hex[:8]}" if versioned else ""
    key_prefix = f"u_{user_id}/projects/{project_id}/scenes/{scene_id}{suffix}"
    frame_urls = [
        saved
        for idx, kf in enumerate(keyframes or [])
        if (saved := save_if_file(storage, kf, f"{key_prefix}/kf_{idx}.png"))
    ]
    return {
        "previewFrames": frame_urls,
        "contactSheetUrl": save_if_file(storage, contact_sheet_path, f"{key_prefix}/contact_sheet.png"),
        "blindContactSheetUrl": save_if_file(
            storage, blind_contact_sheet_path, f"{key_prefix}/blind_contact_sheet.png"
        ),
        "previewClipUrl": save_if_file(storage, preview_clip_path, f"{key_prefix}/preview_30fps.mp4"),
    }


def resolve_mux_scenes(
    scenes: Sequence[dict[str, Any]],
    storage: Any,
    *,
    prefer_preview_clip: bool,
) -> list[dict[str, Any]]:
    """Validate and resolve local clip & audio paths for project mux / preview-mux."""
    clip_label = "预览片段路径" if prefer_preview_clip else "单幕片段路径"
    resolved_scenes: list[dict[str, Any]] = []
    for scene in scenes:
        clip_path = (
            str(resolve_within_media_root(scene.get("clipPath"), storage, clip_label))
            if scene.get("clipPath")
            else ""
        )
        if not clip_path:
            fallback_url = (
                (scene.get("previewClipUrl") or scene.get("renderedClipUrl"))
                if prefer_preview_clip
                else scene.get("renderedClipUrl")
            )
            found = resolve_media_url_to_local_path(storage, fallback_url)
            if found:
                clip_path = str(found)
        if not clip_path or not Path(clip_path).exists():
            if prefer_preview_clip:
                raise WorkflowError(
                    f"第 {scene.get('sceneOrder') or '?'} 幕尚未生成预览片，无法拼接整片预览。",
                    status_code=400,
                    code="SCENE_PREVIEW_MISSING",
                )
            raise WorkflowError(
                f"缺少已渲染的单幕片段：{scene.get('sceneId') or scene.get('sceneOrder')}",
                status_code=400,
            )

        audio_path = (
            str(resolve_within_media_root(scene.get("audioPath"), storage, "单幕音频路径"))
            if scene.get("audioPath")
            else ""
        )
        if not audio_path and scene.get("audioUrl"):
            found_audio = resolve_media_url_to_local_path(storage, scene["audioUrl"])
            if found_audio:
                audio_path = str(found_audio)
        resolved_scenes.append({**scene, "clipPath": clip_path, "audioPath": audio_path or ""})
    return resolved_scenes
