"""Identifier whitelist and filesystem boundary guards for internal video routes."""

from __future__ import annotations

from pathlib import Path
import re
import uuid

from app.llm.client import WorkflowError
from app.video.storage import LocalVolumeStorage, get_video_tmp_dir

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def validate_safe_id(value: str | None, label: str = "ID") -> str:
    clean = str(value or "").strip()
    if not clean or not _SAFE_ID_RE.match(clean):
        raise WorkflowError(
            f"非法的{label}格式，仅允许字母、数字、下划线与连字符。",
            status_code=400,
            code="INVALID_IDENTIFIER",
        )
    return clean


def resolve_within_media_root(raw_path: str | None, storage: LocalVolumeStorage, label: str = "文件路径") -> Path:
    clean = str(raw_path or "").strip()
    if not clean:
        raise WorkflowError(f"缺少有效的{label}。", status_code=400, code="INVALID_PATH")
    root = storage.root_dir.resolve()
    try:
        resolved = Path(clean).resolve()
        resolved.relative_to(root)
    except (OSError, ValueError) as exc:
        raise WorkflowError(
            f"{label}超出允许的媒体存储目录边界。",
            status_code=400,
            code="PATH_OUT_OF_BOUNDS",
        ) from exc
    return resolved


def make_safe_work_dir(
    prefix: str,
    *,
    project_id: str | None = None,
    entity_id: str | None = None,
    create: bool = True,
) -> Path:
    tmp_root = get_video_tmp_dir().resolve()
    safe_prefix = validate_safe_id(prefix, "任务目录前缀")
    token = uuid.uuid4().hex[:8]
    if project_id is not None:
        safe_pid = validate_safe_id(project_id, "projectId")
        leaf = f"{safe_prefix}_{validate_safe_id(entity_id, 'sceneId')}_{token}" if entity_id is not None else f"{safe_prefix}_{token}"
        candidate = (tmp_root / f"p_{safe_pid}" / leaf).resolve()
    else:
        leaf = f"{safe_prefix}_{validate_safe_id(entity_id, 'styleId')}_{token}" if entity_id is not None else f"{safe_prefix}_{token}"
        candidate = (tmp_root / leaf).resolve()
    try:
        candidate.relative_to(tmp_root)
    except ValueError as exc:
        raise WorkflowError("临时工作目录越界。", status_code=400, code="PATH_OUT_OF_BOUNDS") from exc
    if create:
        candidate.mkdir(parents=True, exist_ok=True)
    return candidate
