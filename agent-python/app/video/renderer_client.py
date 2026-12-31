from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from typing import Any

import httpx

from app.config import settings

logger = logging.getLogger(__name__)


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
            "渲染子进程异常退出",
            "渲染子进程输出解析失败",
            "渲染排队期间客户端已取消",
            "渲染请求已取消",
            "输出路径超出",
            "headless chromium",
            "cdp 端口连接超时",
            "cdp websocket",
            "cdp 指令超时",
            "cdp 连接已关闭",
            "等待浏览器事件超时",
            "websocket is not defined",
            "无头浏览器启动失败",
            "无头浏览器提前退出",
            "ffmpeg 编码失败",
            "ffmpeg 启动失败",
            "ffmpeg 编码提前中止",
            "ffmpeg 管道已关闭",
            "ffmpeg 写入期间退出",
            "合成六帧拼图失败",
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
        repo_root = Path(__file__).resolve().parents[3]
        video_tmp = Path(os.environ.get("VIDEO_TMP_DIR") or str(repo_root / ".local" / "video_tmp")).resolve()
        browser_tmp_root = Path(os.environ.get("RENDER_TMP_DIR") or str(video_tmp / "browser_tmp")).resolve()
        browser_tmp_root.mkdir(parents=True, exist_ok=True)
        job_tmp_dir = Path(tempfile.mkdtemp(prefix="ordo-py-", dir=str(browser_tmp_root)))
        child_env = {
            "PATH": os.environ.get("PATH", ""),
            "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
            "TEMP": str(job_tmp_dir),
            "TMP": str(job_tmp_dir),
            "TMPDIR": str(job_tmp_dir),
            "XDG_CONFIG_HOME": str(job_tmp_dir),
            "XDG_CACHE_HOME": str(job_tmp_dir),
            "VIDEO_TMP_DIR": str(video_tmp),
            "RENDER_TMP_DIR": str(job_tmp_dir),
            "FFMPEG_BIN": os.environ.get("FFMPEG_BIN", ""),
            "RENDER_BROWSER_BIN": os.environ.get("RENDER_BROWSER_BIN", ""),
            "LOCALAPPDATA": os.environ.get("LOCALAPPDATA", ""),
            "USERPROFILE": os.environ.get("USERPROFILE", ""),
            "PROGRAMFILES": os.environ.get("PROGRAMFILES", ""),
            "PROGRAMFILES(X86)": os.environ.get("PROGRAMFILES(X86)", ""),
            "HOME": os.environ.get("HOME", ""),
            "NODE_ENV": "production",
        }

        def _kill_proc_tree(target_proc: subprocess.Popen[str] | None) -> None:
            if target_proc is None or not target_proc.pid:
                return
            if sys.platform == "win32":
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(target_proc.pid)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                )
            else:
                try:
                    os.killpg(target_proc.pid, signal.SIGKILL)
                except OSError:
                    try:
                        target_proc.kill()
                    except OSError:
                        pass

        proc: subprocess.Popen[str] | None = None
        try:
            proc = subprocess.Popen(
                ["node", "--max-old-space-size=512", str(self.runner_path)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                env=child_env,
                start_new_session=(sys.platform != "win32"),
            )
            try:
                stdout, stderr = proc.communicate(
                    input=json.dumps(payload, ensure_ascii=False),
                    timeout=timeout_sec,
                )
            except subprocess.TimeoutExpired as exc:
                _kill_proc_tree(proc)
                try:
                    proc.communicate(timeout=3)
                except Exception:
                    pass
                raise RenderWorkerError(
                    f"渲染子进程超时（>{round(timeout_sec)}s），已终止。",
                    is_infra_error=True,
                ) from exc
            except BaseException:
                if proc.poll() is None:
                    _kill_proc_tree(proc)
                raise
        except OSError as exc:
            raise RenderWorkerError(f"渲染子进程启动失败：{exc}", is_infra_error=True) from exc
        finally:
            last_rm_err: OSError | None = None
            for attempt in range(5):
                if not job_tmp_dir.exists():
                    break
                try:
                    shutil.rmtree(job_tmp_dir)
                    last_rm_err = None
                    break
                except OSError as rm_exc:
                    last_rm_err = rm_exc
                    time.sleep(0.2 * (attempt + 1))
            if job_tmp_dir.exists():
                logger.warning("Failed to remove local render job temp dir %s: %s", job_tmp_dir, last_rm_err)
        try:
            data = json.loads((stdout or "").strip() or "{}")
        except json.JSONDecodeError as exc:
            raise RenderWorkerError(
                f"渲染子进程输出解析失败 (exit={proc.returncode}): {(stderr or '')[-300:]}",
                is_infra_error=True,
            ) from exc
        if proc.returncode != 0 or data.get("ok") is False:
            msg = str(data.get("error") or stderr or f"渲染失败 (exit={proc.returncode})")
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
                is_infra = (
                    bool(data.get("isInfraError"))
                    or resp.status_code >= 500
                    or resp.status_code in (401, 403, 404)
                    or _looks_like_infra_message(msg)
                )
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
        visual_mode: str = "auto",
        shared_visual_code: str = "",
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
            "previewFps": preview_fps,
            "forcePreview": force_preview,
            "visualMode": visual_mode or "auto",
        }
        if shared_visual_code and str(shared_visual_code).strip():
            payload["sharedVisualCode"] = str(shared_visual_code).strip()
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
        # Always give HTTP client >= 25s headroom above render-worker-node's internal child timeout
        timeout = (
            max(180.0, float(duration) * 11.0 + 30.0)
            if preview_output_path
            else max(90.0, float(duration) * 5.0 + 25.0)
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
        shared_visual_code: str = "",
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
            "previewFps": preview_fps,
            "fps": preview_fps,
            "previewOutputPath": str(preview_output_path.resolve()),
        }
        if shared_visual_code and str(shared_visual_code).strip():
            payload["sharedVisualCode"] = str(shared_visual_code).strip()
        if render_scale is not None:
            payload["renderScale"] = render_scale
        if subtitles:
            payload["subtitles"] = subtitles
        if segment_fade_sec is not None:
            payload["segmentFadeSec"] = segment_fade_sec
        timeout = max(180.0, float(duration) * 11.0 + 30.0)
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
        shared_visual_code: str = "",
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
            "outputPath": str(output_path.resolve()),
        }
        if shared_visual_code and str(shared_visual_code).strip():
            payload["sharedVisualCode"] = str(shared_visual_code).strip()
        if hide_subtitles:
            payload["hideSubtitles"] = True
        if subtitles:
            payload["subtitles"] = subtitles
        if segment_fade_sec is not None:
            payload["segmentFadeSec"] = segment_fade_sec
        timeout = (
            max(180.0, float(duration) * 11.0 + 30.0)
            if fps <= 30
            else max(255.0, float(duration) * 19.0 + 35.0)
        )
        return self._post_rpc("/internal/render/scene", payload, timeout_sec=timeout)

    def annotate_vlm_sheet(
        self,
        *,
        input_path: Path,
        output_path: Path,
    ) -> Path:
        payload = {
            "mode": "annotate_sheet",
            "inputPath": str(input_path.resolve()),
            "outputPath": str(output_path.resolve()),
        }
        res = self._post_rpc("/internal/render/annotate-sheet", payload, timeout_sec=35.0)
        return Path(str(res.get("vlmAnchorSheetPath") or res.get("outputPath") or output_path))
