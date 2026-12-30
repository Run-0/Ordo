from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx

from app.config import settings

ProgressCallback = Callable[[int, str], None]


def report_video_job_progress(
    job_id: str | None,
    progress: int,
    message: str,
    result: dict[str, Any] | None = None,
) -> None:
    """Best-effort internal progress push to backend-java. Never blocks or fails the workflow."""
    clean_id = str(job_id or "").strip()
    if not clean_id:
        return
    base = str(settings.backend_base_url or "").strip().rstrip("/")
    if not base:
        return
    clamped = max(1, min(99, int(progress)))
    try:
        httpx.post(
            f"{base}/internal/video/jobs/{clean_id}/callback",
            headers={"X-Internal-Token": settings.internal_token},
            json={
                "status": "RUNNING",
                "progress": clamped,
                "message": str(message or "").strip(),
                "result": result or {},
            },
            timeout=2.0,
        )
    except Exception:
        return


def make_job_progress_callback(job_id: str | None) -> ProgressCallback | None:
    clean_id = str(job_id or "").strip()
    if not clean_id:
        return None
    last_pct = 0

    def _emit(pct: int, msg: str) -> None:
        nonlocal last_pct
        next_pct = max(last_pct, max(1, min(99, int(pct))))
        last_pct = next_pct
        report_video_job_progress(clean_id, next_pct, msg)

    return _emit
