from __future__ import annotations

import os
from pathlib import Path
import shutil
from typing import Protocol


class MediaStorage(Protocol):
    def save_file(self, local_src: Path, key: str) -> str:
        ...

    def resolve_local_path(self, key: str) -> Path | None:
        ...


class LocalVolumeStorage:
    """
    Default local/Docker shared volume asset store.
    Java serves `/api/video/media/{key}` with strict `user_id` ownership check & HTTP Range.
    """

    def __init__(self, root_dir: Path):
        self.root_dir = root_dir.resolve()
        self.root_dir.mkdir(parents=True, exist_ok=True)

    def _safe_dest(self, key: str) -> Path:
        clean = key.lstrip("/").replace("\\", "/")
        if ".." in clean.split("/"):
            raise ValueError("Invalid storage key")
        dest = (self.root_dir / clean).resolve()
        dest.relative_to(self.root_dir)
        return dest

    def save_file(self, local_src: Path, key: str) -> str:
        dest = self._safe_dest(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if local_src.resolve() != dest:
            shutil.copy2(local_src, dest)
        return f"/api/video/media/{key.lstrip('/')}"

    def resolve_local_path(self, key: str) -> Path | None:
        p = self._safe_dest(key)
        return p if p.exists() else None


def get_default_storage() -> LocalVolumeStorage:
    default_root = Path(__file__).resolve().parents[3] / ".local" / "video_media"
    media_dir = Path(os.environ.get("VIDEO_MEDIA_DIR") or str(default_root))
    return LocalVolumeStorage(media_dir)


def get_video_tmp_dir() -> Path:
    default_tmp = Path(__file__).resolve().parents[3] / ".local" / "video_tmp"
    tmp_dir = Path(os.environ.get("VIDEO_TMP_DIR") or str(default_tmp)).resolve()
    tmp_dir.mkdir(parents=True, exist_ok=True)
    return tmp_dir
