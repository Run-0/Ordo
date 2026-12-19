from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
from typing import Any

import httpx

from app.config import settings


class RenderWorkerError(RuntimeError):
    pass


class SkiaRenderClient:
    """
    Calls `render-worker-node` over Docker internal HTTP RPC (production/Docker Compose),
    or invokes the isolated short-lived Node child process directly when `RENDER_WORKER_URL`
    is unset (local dev / Phase 1 CLI / unit tests).
    """

    def __init__(self, base_url: str | None = None, internal_token: str | None = None):
        self.base_url = (base_url if base_url is not None else os.environ.get("RENDER_WORKER_URL", "")).strip().rstrip("/")
        self.internal_token = internal_token or settings.internal_token
        self.runner_path = Path(__file__).resolve().parents[3] / "render-worker-node" / "core" / "sandbox_runner.mjs"

    def _run_local_child(self, payload: dict[str, Any], timeout_sec: float) -> dict[str, Any]:
        if not self.runner_path.exists():
            raise RenderWorkerError(f"找不到本地 Skia 渲染脚本：{self.runner_path}")
        child_env = {
            "PATH": os.environ.get("PATH", ""),
            "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
            "TEMP": os.environ.get("TEMP", "/tmp"),
            "TMP": os.environ.get("TMP", "/tmp"),
            "FFMPEG_BIN": os.environ.get("FFMPEG_BIN", ""),
            "NODE_ENV": "production",
        }
        proc = subprocess.run(
            ["node", "--max-old-space-size=512", str(self.runner_path)],
            input=json.dumps(payload, ensure_ascii=False),
            text=True,
            encoding="utf-8",
            capture_output=True,
            env=child_env,
            timeout=timeout_sec,
        )
        try:
            data = json.loads((proc.stdout or "").strip() or "{}")
        except json.JSONDecodeError as exc:
            raise RenderWorkerError(f"渲染子进程输出解析失败 (exit={proc.returncode}): {proc.stderr[-300:]}") from exc
        if proc.returncode != 0 or data.get("ok") is False:
            raise RenderWorkerError(str(data.get("error") or proc.stderr or f"渲染失败 (exit={proc.returncode})"))
        return data

    def _post_rpc(self, path: str, payload: dict[str, Any], timeout_sec: float) -> dict[str, Any]:
        if not self.base_url:
            return self._run_local_child(payload, timeout_sec=timeout_sec)
        try:
            with httpx.Client(timeout=timeout_sec) as client:
                resp = client.post(
                    f"{self.base_url}{path}",
                    json=payload,
                    headers={"X-Internal-Token": self.internal_token},
                )
            data = resp.json()
            if resp.status_code >= 400 or data.get("ok") is False:
                raise RenderWorkerError(str(data.get("error") or f"render-worker HTTP {resp.status_code}"))
            return data
        except RenderWorkerError:
            raise
        except Exception as exc:
            raise RenderWorkerError(f"调用 render-worker-node 失败：{exc}") from exc

    def run_qc(
        self,
        *,
        code: str,
        duration: float,
        bpm: int = 120,
        beat_offset_ms: int = 0,
        beats: list[float] | None = None,
        width: int = 1920,
        height: int = 1080,
        style_meta: dict[str, Any] | None = None,
        reserve_subtitle_band: bool = False,
        burn_subtitles: bool = False,
        audio_words: list[dict[str, Any]] | None = None,
        sample_times: list[float] | None = None,
        subtitles: list[dict[str, Any]] | None = None,
        segment_fade_sec: float | None = None,
        output_dir: Path | None = None,
        preview_output_path: Path | None = None,
        preview_fps: int = 30,
        force_preview: bool = False,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "mode": "qc_and_preview" if preview_output_path else "qc",
            "code": code,
            "duration": duration,
            "bpm": bpm,
            "beatOffsetMs": beat_offset_ms,
            "beats": beats or [],
            "width": width,
            "height": height,
            "styleMeta": style_meta or {},
            "reserveSubtitleBand": reserve_subtitle_band,
            "burnSubtitles": burn_subtitles,
            "audioWords": audio_words or [],
            "previewFps": preview_fps,
            "forcePreview": force_preview,
        }
        if sample_times:
            payload["sampleTimes"] = sample_times
        if subtitles:
            payload["subtitles"] = subtitles
        if segment_fade_sec is not None:
            payload["segmentFadeSec"] = segment_fade_sec
        if output_dir:
            payload["outputDir"] = str(output_dir.resolve())
        if preview_output_path:
            payload["previewOutputPath"] = str(preview_output_path.resolve())
        timeout = max(60.0, float(duration) * 6.0)
        return self._post_rpc("/internal/render/qc", payload, timeout_sec=timeout)

    def render_scene(
        self,
        *,
        code: str,
        duration: float,
        output_path: Path,
        fps: int = 60,
        bpm: int = 120,
        beat_offset_ms: int = 0,
        beats: list[float] | None = None,
        width: int = 1920,
        height: int = 1080,
        style_meta: dict[str, Any] | None = None,
        reserve_subtitle_band: bool = False,
        burn_subtitles: bool = False,
        audio_words: list[dict[str, Any]] | None = None,
        subtitles: list[dict[str, Any]] | None = None,
        segment_fade_sec: float | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "mode": "render",
            "code": code,
            "duration": duration,
            "fps": fps,
            "bpm": bpm,
            "beatOffsetMs": beat_offset_ms,
            "beats": beats or [],
            "width": width,
            "height": height,
            "styleMeta": style_meta or {},
            "reserveSubtitleBand": reserve_subtitle_band,
            "burnSubtitles": burn_subtitles,
            "audioWords": audio_words or [],
            "outputPath": str(output_path.resolve()),
        }
        if subtitles:
            payload["subtitles"] = subtitles
        if segment_fade_sec is not None:
            payload["segmentFadeSec"] = segment_fade_sec
        timeout = max(60.0 if fps <= 30 else 120.0, float(duration) * (fps / 4.0))
        return self._post_rpc("/internal/render/scene", payload, timeout_sec=timeout)
