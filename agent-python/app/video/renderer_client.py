from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
from typing import Any

import httpx

from app.config import settings


class RenderWorkerError(RuntimeError):
    def __init__(self, message: str, *, is_infra_error: bool = False):
        super().__init__(message)
        self.is_infra_error = is_infra_error


def _looks_like_infra_message(msg: str) -> bool:
    lower = msg.lower()
    return any(
        tok in lower
        for tok in (
            "单幕渲染超时",
            "渲染子进程启动失败",
            "渲染子进程输出解析失败",
            "输出路径超出",
            "timed out",
            "econnrefused",
            "socket hang up",
        )
    )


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
            raise RenderWorkerError(f"找不到本地 Skia 渲染脚本：{self.runner_path}", is_infra_error=True)
        child_env = {
            "PATH": os.environ.get("PATH", ""),
            "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
            "TEMP": os.environ.get("TEMP", "/tmp"),
            "TMP": os.environ.get("TMP", "/tmp"),
            "FFMPEG_BIN": os.environ.get("FFMPEG_BIN", ""),
            "RENDER_BROWSER_BIN": os.environ.get("RENDER_BROWSER_BIN", ""),
            "LOCALAPPDATA": os.environ.get("LOCALAPPDATA", ""),
            "USERPROFILE": os.environ.get("USERPROFILE", ""),
            "PROGRAMFILES": os.environ.get("PROGRAMFILES", ""),
            "PROGRAMFILES(X86)": os.environ.get("PROGRAMFILES(X86)", ""),
            "HOME": os.environ.get("HOME", ""),
            "NODE_ENV": "production",
        }
        try:
            proc = subprocess.run(
                ["node", "--max-old-space-size=512", str(self.runner_path)],
                input=json.dumps(payload, ensure_ascii=False),
                text=True,
                encoding="utf-8",
                capture_output=True,
                env=child_env,
                timeout=timeout_sec,
            )
        except subprocess.TimeoutExpired as exc:
            raise RenderWorkerError(
                f"渲染子进程超时（>{round(timeout_sec)}s），已终止。",
                is_infra_error=True,
            ) from exc
        except OSError as exc:
            raise RenderWorkerError(f"渲染子进程启动失败：{exc}", is_infra_error=True) from exc
        try:
            data = json.loads((proc.stdout or "").strip() or "{}")
        except json.JSONDecodeError as exc:
            raise RenderWorkerError(
                f"渲染子进程输出解析失败 (exit={proc.returncode}): {proc.stderr[-300:]}",
                is_infra_error=True,
            ) from exc
        if proc.returncode != 0 or data.get("ok") is False:
            msg = str(data.get("error") or proc.stderr or f"渲染失败 (exit={proc.returncode})")
            raise RenderWorkerError(msg, is_infra_error=_looks_like_infra_message(msg))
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
            try:
                data = resp.json()
            except ValueError as exc:
                raise RenderWorkerError(
                    f"render-worker 返回非 JSON（HTTP {resp.status_code}）",
                    is_infra_error=True,
                ) from exc
            if resp.status_code >= 400 or data.get("ok") is False:
                msg = str(data.get("error") or f"render-worker HTTP {resp.status_code}")
                is_infra = resp.status_code >= 500 or resp.status_code in (401, 403, 404) or _looks_like_infra_message(msg)
                raise RenderWorkerError(msg, is_infra_error=is_infra)
            return data
        except RenderWorkerError:
            raise
        except Exception as exc:
            raise RenderWorkerError(f"调用 render-worker-node 失败：{exc}", is_infra_error=True) from exc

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
        prop_library_code: str = "",
        visual_mode: str = "auto",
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
            "visualMode": visual_mode or "auto",
        }
        if prop_library_code:
            payload["propLibraryCode"] = prop_library_code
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
        timeout = (
            max(125.0, float(duration) * 8.5)
            if preview_output_path
            else max(55.0, float(duration) * 3.8)
        )
        return self._post_rpc("/internal/render/qc", payload, timeout_sec=timeout)

    def render_preview(
        self,
        *,
        code: str,
        duration: float,
        preview_output_path: Path,
        preview_fps: int = 30,
        render_scale: float | None = None,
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
        prop_library_code: str = "",
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "mode": "preview",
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
            "fps": preview_fps,
            "previewOutputPath": str(preview_output_path.resolve()),
        }
        if render_scale is not None:
            payload["renderScale"] = render_scale
        if prop_library_code:
            payload["propLibraryCode"] = prop_library_code
        if subtitles:
            payload["subtitles"] = subtitles
        if segment_fade_sec is not None:
            payload["segmentFadeSec"] = segment_fade_sec
        timeout = max(125.0, float(duration) * 8.5)
        return self._post_rpc("/internal/render/preview", payload, timeout_sec=timeout)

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
        hide_subtitles: bool = False,
        audio_words: list[dict[str, Any]] | None = None,
        subtitles: list[dict[str, Any]] | None = None,
        segment_fade_sec: float | None = None,
        prop_library_code: str = "",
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
        if hide_subtitles:
            payload["hideSubtitles"] = True
        if prop_library_code:
            payload["propLibraryCode"] = prop_library_code
        if subtitles:
            payload["subtitles"] = subtitles
        if segment_fade_sec is not None:
            payload["segmentFadeSec"] = segment_fade_sec
        timeout = max(95.0, float(duration) * 7.5) if fps <= 30 else max(130.0, float(duration) * 15.5)
        return self._post_rpc("/internal/render/scene", payload, timeout_sec=timeout)

    def render_prop_sheet(
        self,
        *,
        prop_library_code: str,
        output_path: Path,
        prop_names: list[str] | None = None,
        prop_labels: dict[str, str] | None = None,
        style_meta: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "mode": "prop_sheet",
            "propLibraryCode": prop_library_code,
            "outputPath": str(output_path.resolve()),
            "styleMeta": style_meta or {},
        }
        if prop_names:
            payload["propNames"] = prop_names
        if prop_labels:
            payload["propLabels"] = prop_labels
        return self._post_rpc("/internal/render/props", payload, timeout_sec=40.0)

    def annotate_vlm_sheet(
        self,
        *,
        input_path: Path,
        output_path: Path,
    ) -> Path:
        payload = {
            "inputPath": str(input_path.resolve()),
            "outputPath": str(output_path.resolve()),
        }
        res = self._post_rpc("/internal/render/annotate-sheet", payload, timeout_sec=25.0)
        return Path(str(res.get("vlmAnchorSheetPath") or output_path))
