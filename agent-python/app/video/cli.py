"""
Phase 1 CLI verifier for Ordo V2 Native Skia Video Engine.

Usage:
  uv run python -m app.video.cli --mode beat_sync --knowledge NONE --topic "为什么原生 Skia 渲染提速 8 倍" --fps 60
  uv run python -m app.video.cli --mode narrated --knowledge KB --topic "弹性父子分块策略" --fps 60
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import time

from app.video.audio.mux import mux_final_video
from app.video.renderer_client import SkiaRenderClient
from app.video.storage import get_video_tmp_dir
from app.video.styles.builtins import get_builtin_style
from app.video.workflows.scene_code_graph import generate_scene_code_with_qc
from app.video.workflows.storyboard_graph import run_storyboard_pipeline


def main() -> None:
    parser = argparse.ArgumentParser(description="Ordo V2 Video Engine Phase 1 CLI")
    parser.add_argument("--topic", required=True)
    parser.add_argument("--knowledge", choices=["NONE", "KB"], required=True)
    parser.add_argument("--mode", choices=["cinema_sfx", "beat_sync", "narrated"], default="cinema_sfx")
    parser.add_argument("--aspect", choices=["16:9", "9:16"], default="16:9")
    parser.add_argument("--style", default="ordo-swiss-cinema")
    parser.add_argument("--fps", type=int, choices=[30, 60], default=60)
    parser.add_argument("--scenes", type=int, default=3)
    parser.add_argument("--reference", default="")
    parser.add_argument("--out-dir", default="")
    parser.add_argument("--remux-scene", type=int, default=0, help="Optional 1-based scene index to rewrite and fast-remux")
    args = parser.parse_args()

    out_dir = Path(args.out_dir) if args.out_dir else (get_video_tmp_dir() / f"cli_{args.mode}_{args.knowledge}")
    out_dir.mkdir(parents=True, exist_ok=True)
    style = get_builtin_style(args.style)

    kb_sources = None
    if args.knowledge == "KB":
        kb_sources = [
            {
                "id": "demo_kb_1",
                "title": "Ordo V2 架构白皮书",
                "kind": "knowledge",
                "content": f"{args.topic}：采用结构感知父子分块与原生 Skia 管道，单幕隔离渲染支持秒级无损重拼，错误率下降 60%。",
            }
        ]

    t0 = time.perf_counter()
    sb = run_storyboard_pipeline(
        topic=args.topic,
        knowledge_mode=args.knowledge,
        audio_mode=args.mode,
        aspect_ratio=args.aspect,
        reference_text=args.reference,
        kb_sources=kb_sources,
        bgm_id=style["meta"]["defaultBgmId"] if args.mode == "beat_sync" else "",
        scene_count=args.scenes,
        synthesize_tts=False,
    )

    client = SkiaRenderClient()
    w, h = (1080, 1920) if args.aspect == "9:16" else (1920, 1080)
    rendered_scenes = []
    for idx, scene in enumerate(sb["scenes"]):
        s_dir = out_dir / f"scene_{idx + 1}"
        gen = generate_scene_code_with_qc(
            scene=scene,
            scene_index=idx,
            aspect_ratio=args.aspect,
            world_preset=sb.get("worldPreset", "nocturne"),
            concept_metaphors=sb.get("conceptMetaphors", []),
            visual_bible=sb.get("visualBible", ""),
            style_slug=style["slug"],
            audio_mode=args.mode,
            burn_subtitles=True,
            work_dir=s_dir,
            render_client=client,
        )
        clip_path = s_dir / f"clip_{args.fps}fps.mp4"
        client.render_scene(
            code=gen["code"],
            duration=scene["durationSec"],
            output_path=clip_path,
            fps=args.fps,
            width=w,
            height=h,
            beats=scene["beats"],
            subtitles=scene.get("subtitles") or [],
            reserve_subtitle_band=(args.mode == "narrated"),
            burn_subtitles=(args.mode == "narrated"),
            audio_words=scene.get("audioWords") or [],
        )
        rendered_scenes.append(
            {
                **scene,
                "clipPath": str(clip_path),
                "sfxEvents": gen["sfxEvents"],
                "status": gen["status"],
            }
        )

    final_mp4 = out_dir / "output_1080p.mp4"
    final_srt = out_dir / "output_1080p.srt"
    mux_res = mux_final_video(
        scenes=rendered_scenes,
        output_mp4_path=final_mp4,
        output_srt_path=final_srt,
        audio_mode=args.mode,
        world_preset=sb.get("worldPreset", "nocturne"),
        bgm_id=sb["bgm"]["id"] if args.mode == "beat_sync" else "",
        bgm_bpm=sb["bgm"]["bpm"],
        bgm_beat_offset_ms=sb["bgm"]["beatOffsetMs"],
        work_dir=out_dir / "mux",
    )
    elapsed = round(time.perf_counter() - t0, 2)

    remux_elapsed = None
    if 1 <= args.remux_scene <= len(rendered_scenes):
        r0 = time.perf_counter()
        target_idx = args.remux_scene - 1
        target_scene = rendered_scenes[target_idx]
        gen2 = generate_scene_code_with_qc(
            scene=target_scene,
            scene_index=target_idx,
            style_slug=style["slug"],
            audio_mode=args.mode,
            instruction="换成左右天平对比卡片",
            work_dir=out_dir / f"scene_{args.remux_scene}_v2",
            render_client=client,
        )
        clip2 = out_dir / f"scene_{args.remux_scene}_v2" / f"clip_{args.fps}fps.mp4"
        client.render_scene(
            code=gen2["code"],
            duration=target_scene["durationSec"],
            output_path=clip2,
            fps=args.fps,
            beats=target_scene["beats"],
            reserve_subtitle_band=(args.mode == "narrated"),
            burn_subtitles=(args.mode == "narrated"),
            audio_words=target_scene.get("audioWords") or [],
        )
        rendered_scenes[target_idx]["clipPath"] = str(clip2)
        mux_final_video(
            scenes=rendered_scenes,
            output_mp4_path=out_dir / "output_1080p_v2.mp4",
            output_srt_path=out_dir / "output_1080p_v2.srt",
            audio_mode=args.mode,
            bgm_id=sb["bgm"]["id"],
            bgm_bpm=sb["bgm"]["bpm"],
            bgm_beat_offset_ms=sb["bgm"]["beatOffsetMs"],
            work_dir=out_dir / "mux_v2",
        )
        remux_elapsed = round(time.perf_counter() - r0, 2)

    print(
        json.dumps(
            {
                "ok": True,
                "elapsedSec": elapsed,
                "remuxElapsedSec": remux_elapsed,
                "mux": mux_res,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
