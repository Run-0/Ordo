from __future__ import annotations

from app.video.styles.style_compiler import compile_style_spec
from app.video.workflows.scene_code_patch import _resolve_dimensions
from app.video.workflows.scene_code_prompts import build_locked_cue_system_prompt, build_scene_system_prompt
from app.video.workflows.storyboard_prompts import build_concepts_system_prompt, build_storyboard_system_prompt


def test_resolve_dimensions_supports_16x9_and_9x16():
    assert _resolve_dimensions("16:9") == (1920, 1080)
    assert _resolve_dimensions("9:16") == (1080, 1920)
    assert _resolve_dimensions("") == (1920, 1080)


def test_portrait_prompts_include_vertical_safe_area_and_vfx_primitives():
    c_sys, _ = build_concepts_system_prompt(
        vmode="auto",
        duration_guidance="约 60 秒",
        is_refining_current=False,
        is_regenerate=False,
        direction_hint="",
        regenerate_attempt=0,
        aspect_ratio="9:16",
    )
    assert "9:16" in c_sys
    assert "自由电影导演模式" in c_sys

    sb_sys = build_storyboard_system_prompt(
        vmode="auto",
        world_preset="nocturne",
        count_instruction="编写 3 段",
        target_duration_sec=60,
        aspect_ratio="9:16",
    )
    assert "1080×1920" in sb_sys
    assert "sharedMotifSpec" in sb_sys
    assert "compare_cards" not in sb_sys
    assert "禁止规划手绘人物" not in sb_sys

    scene_sys = build_scene_system_prompt("自由舞台", aspect_ratio="9:16", has_shared_visual=True)
    assert "1080×1920" in scene_sys
    assert "y <= 1536px" in scene_sys
    assert "OrdoMotion.drawSmokeRibbon" in scene_sys
    assert "OrdoMotion.mountAtmosphere" in scene_sys
    assert "OrdoSharedMotif" in scene_sys

    locked_sys = build_locked_cue_system_prompt([0], "自由舞台", aspect_ratio="9:16")
    assert "9:16 竖屏" in locked_sys
    assert "y <= 1536px" in locked_sys


def test_style_compiler_detects_subtitle_style_and_atmosphere():
    res = compile_style_spec("深夜暗调电影胶片风，配半调网点与暖琥珀微光，无框宋体字幕", name="深夜胶片")
    meta = res["meta"]
    assert meta["subtitleStyle"] == "cinematic_serif"
    assert meta["atmosphere"]["enabled"] is True
    assert meta["atmosphere"]["halftone"] is True

    res_pill = compile_style_spec("高对比胶囊黑条字幕科技风", name="科技胶囊")
    assert res_pill["meta"]["subtitleStyle"] == "pill"

    res_karaoke = compile_style_spec("赛博霓虹扫描线配卡拉OK逐字扫亮字幕", name="赛博卡拉OK")
    assert res_karaoke["meta"]["subtitleStyle"] == "karaoke_gold"
    assert res_karaoke["meta"]["atmosphere"]["scanlines"] is True


def test_curated_19_shot_recipes_and_deterministic_luxury_templates():
    from app.video.workflows.scene_templates import generate_deterministic_cinema_16x9_code
    from app.video.workflows.shot_recipes import CONCRETE_VISUAL_MODES

    assert len(CONCRETE_VISUAL_MODES) == 19
    for retired in ("mindmap_canvas", "comic_storyboard", "whiteboard_sketch", "split_comparison"):
        assert retired not in CONCRETE_VISUAL_MODES
    for mode in (
        "poetic_atmosphere",
        "optical_light_field",
        "cinematic_chapter",
        "editorial_spread",
        "archival_dossier",
        "spatial_map_trace",
        "strategy_matrix",
        "precision_blueprint",
        "radial_data_sculpt",
        "quote_spotlight",
        "anatomy_exploded",
    ):
        assert mode in CONCRETE_VISUAL_MODES
        code = generate_deterministic_cinema_16x9_code(
            scene={"keyword": "高定测试主题", "durationSec": 10.0, "subtitles": [{"startSec": 0.0, "endSec": 5.0, "text": "短暂相遇"}]},
            style_meta={},
            visual_mode=mode,
        )
        assert "OrdoMotion.registerBackdrop" in code
        assert "@ordo-cue-start:0" in code
        if mode == "optical_light_field":
            assert "drawLightBeam" in code and "drawBokehField" in code
        if mode == "spatial_map_trace":
            assert "drawContourLines" in code


def test_builtin_bgm_preview_and_short_tts_cache(monkeypatch):
    import asyncio
    import base64
    from app.video.audio.bgm_catalog import BUILTIN_BGM_CATALOG, build_builtin_bgm_preview
    from app.tts import router as tts_router

    assert len(BUILTIN_BGM_CATALOG) == 15
    import io
    import wave

    for track in BUILTIN_BGM_CATALOG:
        prev = build_builtin_bgm_preview(track["id"], duration_sec=4.0)
        assert prev is not None and prev["ok"] is True
        assert prev["mimeType"] == "audio/wav"
        raw = base64.b64decode(prev["audioBase64"])
        assert raw[:4] == b"RIFF" and len(raw) > 40000
        with wave.open(io.BytesIO(raw), "rb") as wf:
            assert wf.getnchannels() == 2
            assert wf.getsampwidth() == 2
    assert build_builtin_bgm_preview("nonexistent-bgm-id") is None

    tts_router._SHORT_SYNTH_CACHE.clear()
    calls = {"count": 0}

    async def fake_synth(*, text, voice, rate, timeout_sec):
        calls["count"] += 1
        return {
            "audioBase64": base64.b64encode(b"ID3testaudio").decode("ascii"),
            "mimeType": "audio/mpeg",
            "durationMs": 2200,
            "words": [],
            "voice": voice,
            "rate": 0,
        }

    monkeypatch.setattr(tts_router, "synthesize_speech", fake_synth)
    req = tts_router.SynthesizeRequest(
        text="生活就像海洋，只有意志坚强的人才能到达彼岸。",
        voice="zh-CN-XiaoxiaoNeural",
        rate=0,
    )
    first = asyncio.run(tts_router.post_synthesize(req))
    second = asyncio.run(tts_router.post_synthesize(req))
    assert first["audioBase64"] == second["audioBase64"]
    assert calls["count"] == 1

    # Curated 9-voice roster + retired legacy voices gracefully remap
    from app.tts.edge_tts_service import VOICE_PRESETS, VALID_VOICE_IDS, resolve_voice_preset
    assert len(VOICE_PRESETS) == 9
    assert "zh-CN-YunyangNeural" not in VALID_VOICE_IDS
    assert "zh-CN-XiaoyiNeural" not in VALID_VOICE_IDS
    assert "zh-CN-YunjianNeural:cinema" in VALID_VOICE_IDS
    assert "zh-TW-HsiaoChenNeural" in VALID_VOICE_IDS
    assert resolve_voice_preset("zh-CN-YunyangNeural")["id"] == "zh-CN-YunjianNeural"
    assert resolve_voice_preset("zh-CN-XiaoyiNeural")["id"] == "zh-CN-XiaoxiaoNeural:warm"


