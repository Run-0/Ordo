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


def test_expanded_15_shot_recipes_and_deterministic_cinema_templates():
    from app.video.workflows.scene_templates import generate_deterministic_cinema_16x9_code
    from app.video.workflows.shot_recipes import CONCRETE_VISUAL_MODES

    assert len(CONCRETE_VISUAL_MODES) == 15
    for mode in ("poetic_atmosphere", "comic_storyboard", "mindmap_canvas", "quote_spotlight", "anatomy_exploded"):
        assert mode in CONCRETE_VISUAL_MODES
        code = generate_deterministic_cinema_16x9_code(
            scene={"keyword": "测试意境", "durationSec": 10.0, "subtitles": [{"startSec": 0.0, "endSec": 5.0, "text": "短暂相遇"}]},
            style_meta={},
            visual_mode=mode,
        )
        assert "OrdoMotion.registerBackdrop" in code
        assert "@ordo-cue-start:0" in code
