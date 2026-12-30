from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from app.video.progress_reporter import make_job_progress_callback
from app.video.workflows.scene_code_graph import generate_scene_code_with_qc


def test_make_job_progress_callback_monotonic_and_resilient():
    calls: list[tuple[int, str]] = []

    def fake_post(url: str, *, headers: dict, json: dict, timeout: float):
        calls.append((json["progress"], json["message"]))
        return None

    with patch("app.video.progress_reporter.httpx.post", side_effect=fake_post):
        cb = make_job_progress_callback("vjob_test1")
        assert cb is not None
        cb(18, "编写代码")
        cb(10, "不应倒退")
        cb(120, "上限钳制")
    assert calls == [(18, "编写代码"), (18, "不应倒退"), (99, "上限钳制")]
    assert make_job_progress_callback("") is None


def test_generate_scene_code_emits_stage_progress_callbacks(tmp_path: Path):
    events: list[tuple[int, str]] = []

    class FakeRenderClient:
        def run_qc(self, **kwargs):
            out_dir = Path(kwargs["output_dir"])
            out_dir.mkdir(parents=True, exist_ok=True)
            kf = out_dir / "kf_0.png"
            kf.write_bytes(b"png")
            cs = out_dir / "cs.png"
            cs.write_bytes(b"png")
            if kwargs.get("preview_output_path"):
                Path(kwargs["preview_output_path"]).write_bytes(b"mp4")
            return {
                "qcReport": {"passed": True, "issues": [], "warnings": []},
                "sfxEvents": [],
                "keyframes": [str(kf)],
                "contactSheetPath": str(cs),
                "blindContactSheetPath": str(cs),
            }

        def render_preview(self, **kwargs):
            Path(kwargs["preview_output_path"]).write_bytes(b"mp4")
            return {"sfxEvents": []}

    scene = {
        "id": "sc1",
        "sceneOrder": 1,
        "keyword": "进度测试",
        "visualIntent": "简洁文字与图形演示",
        "durationSec": 4.0,
        "beats": [0.5, 1.5, 2.5, 3.5],
        "subtitles": [{"startSec": 0.2, "endSec": 3.5, "text": "测试阶段进度推进"}],
        "sampleTimes": [0.8, 1.4, 2.0, 2.6, 3.2, 3.6],
    }
    res = generate_scene_code_with_qc(
        scene=scene,
        work_dir=tmp_path / "prog_test",
        render_client=FakeRenderClient(),
        progress_cb=lambda pct, msg: events.append((pct, msg)),
    )
    assert res["status"] == "CODE_READY"
    pcts = [p for p, _ in events]
    assert len(pcts) >= 3
    assert pcts == sorted(pcts)
    assert pcts[0] >= 15 and pcts[-1] >= 75
