from __future__ import annotations

import json
import re
from typing import Any


def _js_str(val: Any) -> str:
    return json.dumps(str(val or ""), ensure_ascii=False)


def _extract_number_highlight(text: str) -> str:
    m = re.search(r"(\d+(?:\.\d+)?\s*(?:%|倍|x|X|万|亿|FPS|fps|ms|秒|天|步|个))", str(text or ""))
    return re.sub(r"\s+", "", m.group(1)) if m else ""


def generate_deterministic_cinema_16x9_code(
    *,
    scene: dict[str, Any],
    style_meta: dict[str, Any],
    world_preset: str = "nocturne",
    audio_mode: str = "cinema_sfx",
    scene_index: int = 0,
    instruction: str = "",
) -> str:
    """
    Ordo V3 16:9 Pure-Caption Cinema deterministic fallback / mock / style try-on generator.
    Draws wide concrete procedural visual mechanisms strictly inside 0%-78% stage
    with zero PPT cards, continuous camera zoom, and bottom 80%-95% cinema subtitles.
    """
    subtitles = scene.get("subtitles") or []
    if not isinstance(subtitles, list) or not subtitles:
        nar = str(scene.get("narration") or scene.get("keyword") or "核心机制可视化演绎").strip()
        dur = float(scene.get("durationSec") or 14.0)
        subtitles = [
            {"startSec": 0.3, "endSec": min(dur * 0.35, 3.6), "text": nar[:20], "mode": "center_blank", "drawMode": "blank"},
            {"startSec": min(dur * 0.38, 4.0), "endSec": max(dur * 0.78, dur - 2.6), "text": nar[:22], "mode": "bottom", "drawMode": "concrete_action"},
        ]
    subs_json = json.dumps(subtitles, ensure_ascii=False)
    is_fable = str(world_preset or "").lower() == "fable"
    default_bg = ["#FBF8F1", "#F4EDE0", "#ECE3D2"] if is_fable else ["#080E1A", "#111C30", "#060A13"]
    bg_stops = style_meta.get("bgStops") or default_bg
    accent = style_meta.get("accent") or ("#DC2626" if is_fable else "#F59E0B")
    stroke_col = style_meta.get("textPrimary") or ("#1C1917" if is_fable else "#E2E8F0")
    muted_col = style_meta.get("textSecondary") or ("#57534E" if is_fable else "#64748B")
    subtitle_draw_line = (
        "    lib.drawCinemaSubtitle(ctx, SUBTITLES, t, style);"
        if str(audio_mode or "cinema_sfx").strip().lower() != "narrated"
        else "    // narrated mode uses unified subtitle overlay; skip cinema subtitle to avoid double captions"
    )
    first_non_blank = 0.0
    for s in subtitles:
        if isinstance(s, dict) and s.get("mode") != "center_blank" and s.get("drawMode") != "blank":
            first_non_blank = float(s.get("startSec", 0.0))
            break

    return f"""const SUBTITLES = {subs_json};
const SEED = {202607 + scene_index * 131};
const RNG = (() => {{
  let a = SEED >>> 0;
  return () => {{
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  }};
}})();

// Precompute deterministic physics beads for Galton/wave mechanism
const BEADS = Array.from({{ length: 42 }}, (_, i) => {{
  const dirs = Array.from({{ length: 6 }}, () => (RNG() > 0.5 ? 1 : -1));
  return {{
    delay: {max(0.2, first_non_blank - 0.1):.2f} + i * 0.14,
    dirs,
    bin: dirs.reduce((s, d) => s + d, 0),
    r: 8 + (i % 3) * 1.5,
  }};
}});

export default {{
  render(ctx, t, duration, lib, beats = [], style = lib.style) {{
    const bg = (style && style.bgStops) ? style.bgStops : {json.dumps(list(bg_stops))};
    const accent = (style && style.accent) ? style.accent : {_js_str(accent)};
    const ink = (style && style.ink) ? style.ink : {_js_str(stroke_col)};
    const muted = (style && style.muted) ? style.muted : {_js_str(muted_col)};
    lib.drawGradientSky(ctx, bg, 180);

    const introStart = {max(0.0, first_non_blank - 0.2):.2f};
    const stageAlpha = easeOutQuart(seg(t, introStart, introStart + 0.65));
    const camZoom = lerp(1.55, 1.0, easeInOutCubic(seg(t, introStart, Math.min(duration * 0.68, introStart + 6.5))));
    const panY = lerp(-12, 0, easeInOutCubic(seg(t, introStart, Math.min(duration * 0.68, introStart + 6.5))));

    if (stageAlpha > 0.01) {{
      ctx.save();
      ctx.globalAlpha = stageAlpha;
      // Anchor zoom pivot near the Galton floor so close-ups never push the board into the 80%-95% subtitle band
      lib.withCamera(ctx, {{ zoom: camZoom, panY, pivotX: lib.W * 0.5, pivotY: 700 }}, () => {{
        lib.drawRadialGlow(ctx, lib.W * 0.5, 440, 340, accent, 0.22);

        // Glass funnel + structural frame strictly inside y: 90..780 (0%-72%)
        ctx.strokeStyle = muted;
        ctx.lineWidth = 3;
        ctx.beginPath();
        ctx.moveTo(lib.W * 0.44, 96);
        ctx.lineTo(lib.W * 0.485, 168);
        ctx.moveTo(lib.W * 0.56, 96);
        ctx.lineTo(lib.W * 0.515, 168);
        ctx.stroke();

        // 6-row metallic diamond pegboard spanning ~52% of 1920px width
        const startY = 205;
        const rowGap = 64;
        const colGap = 112;
        for (let r = 0; r < 6; r++) {{
          const cnt = r + 3;
          for (let c = 0; c < cnt; c++) {{
            const px = lib.W * 0.5 + (c - (cnt - 1) / 2) * colGap;
            const py = startY + r * rowGap;
            ctx.fillStyle = ink;
            ctx.beginPath();
            ctx.moveTo(px, py - 9);
            ctx.lineTo(px + 9, py);
            ctx.lineTo(px, py + 9);
            ctx.lineTo(px - 9, py);
            ctx.closePath();
            ctx.fill();
          }}
        }}

        // Floor shelf + graduated glass cylinders (bottom strictly at y = 760 < 78% of 1080)
        const floorY = 760;
        const binCounts = new Map();
        for (const b of BEADS) {{
          const age = t - b.delay;
          if (age < 0) continue;
          const fallDur = 1.9;
          const u = clamp01(age / fallDur);
          if (u < 1) {{
            const stepF = u * 6;
            const row = Math.floor(stepF);
            const frac = stepF - row;
            let xOff = 0;
            for (let k = 0; k < row; k++) xOff += b.dirs[k] * (colGap * 0.5);
            const nextShift = (b.dirs[row] || 0) * (colGap * 0.5) * easeOutQuad(frac);
            const bx = lib.W * 0.5 + xOff + nextShift;
            const by = 150 + u * (floorY - 175) - Math.sin(frac * Math.PI) * 18;
            lib.drawRadialGlow(ctx, bx, by, 26, accent, 0.35);
            ctx.fillStyle = accent;
            ctx.beginPath();
            ctx.arc(bx, by, b.r, 0, Math.PI * 2);
            ctx.fill();
          }} else {{
            const k = b.bin;
            const cur = binCounts.get(k) || 0;
            binCounts.set(k, cur + 1);
            const bx = lib.W * 0.5 + k * (colGap * 0.5);
            const by = floorY - 12 - cur * 18;
            ctx.fillStyle = accent;
            ctx.beginPath();
            ctx.arc(bx, Math.max(560, by), b.r * 0.9, 0, Math.PI * 2);
            ctx.fill();
          }}
        }}

        ctx.strokeStyle = muted;
        ctx.lineWidth = 3;
        ctx.beginPath();
        ctx.moveTo(lib.W * 0.16, floorY);
        ctx.lineTo(lib.W * 0.84, floorY);
        ctx.stroke();

        // Gaussian bell envelope reveal via drawPathProgress
        const curvePts = [];
        for (let i = 0; i <= 40; i++) {{
          const u = i / 40;
          const x = lerp(lib.W * 0.17, lib.W * 0.83, u);
          const z = (u - 0.5) * 4.4;
          const y = floorY - 14 - Math.exp(-0.5 * z * z) * 340;
          curvePts.push([x, y]);
        }}
        const curveP = easeInOutCubic(seg(t, Math.max(introStart + 1.4, duration * 0.48), duration * 0.88));
        lib.drawPathProgress(ctx, curvePts, curveP, {{ stroke: accent, lineWidth: 5 }});
      }});
      ctx.restore();
    }}

{subtitle_draw_line}
    lib.drawVignette(ctx, style && style.isLight ? 0.14 : 0.34);
  }},
  sfxEvents(duration) {{
    return [
      {{ at: Math.min(duration * 0.28, 3.5), type: 'click', gain: 0.45 }},
      {{ at: Math.min(duration * 0.42, 5.2), type: 'riser', gain: 0.38 }},
      {{ at: Math.min(duration * 0.65, Math.max(1.5, duration - 4.0)), type: 'reveal', gain: 0.48 }},
      {{ at: Math.max(0.5, duration - 1.8), type: 'bass_drop', gain: 0.42 }},
    ];
  }}
}};
"""


def generate_deterministic_scene_code(
    *,
    scene: dict[str, Any],
    style_meta: dict[str, Any],
    audio_mode: str = "beat_sync",
    scene_index: int = 0,
    instruction: str = "",
) -> str:
    """
    Deterministic high-craft Canvas 2D scene generator conforming strictly to the
    Ordo V2 contract: `export default { render(ctx, t, duration, lib, beats), sfxEvents(duration, beats) }`.
    Used for zero-cost Mock LLM mode, style 5s try-on previews, and fallback safety.
    """
    bg_stops = style_meta.get("bgStops") or ["#0B1221", "#162238", "#090E1A"]
    surface = style_meta.get("surface") or "rgba(30, 41, 59, 0.84)"
    border = style_meta.get("surfaceBorder") or "rgba(148, 163, 184, 0.24)"
    text_primary = style_meta.get("textPrimary") or "#F8FAFC"
    text_secondary = style_meta.get("textSecondary") or "#CBD5E1"
    accent = style_meta.get("accent") or "#F59E0B"
    grid_color = style_meta.get("gridColor") or "rgba(148, 163, 184, 0.08)"
    vignette = float(style_meta.get("vignetteStrength", 0.34))
    grain = float(style_meta.get("grainOpacity", 0.04))

    badge = str(scene.get("badge") or f"SCENE {scene_index + 1:02d}").strip()[:14]
    headline = str(scene.get("keyword") or scene.get("headline") or scene.get("narration") or "核心要点").strip()[:30]
    narration = str(scene.get("narration") or headline).strip()
    visual_intent = f"{scene.get('visualIntent') or ''} {instruction}".strip()
    citation = str(scene.get("citation") or "").strip()[:28]

    # Choose visual archetype based on visual_intent / scene_index / numeric content
    num_badge = _extract_number_highlight(f"{headline} {narration}")
    if any(k in visual_intent for k in ("天平", "对比", "误区", "左右")):
        archetype = "compare"
    elif any(k in visual_intent for k in ("曲线", "趋势", "增长", "图表")):
        archetype = "curve"
    elif num_badge and scene_index > 0:
        archetype = "metric"
    elif scene_index == 0:
        archetype = "hook"
    else:
        archetype = ("steps", "metric", "compare", "curve")[scene_index % 4]

    # For narrated mode, keep on-screen text punchy (keywords/headlines); full speech sits in unified subtitle band
    sub_copy = (
        (narration[:36] + ("…" if len(narration) > 36 else ""))
        if audio_mode == "beat_sync"
        else str(scene.get("subline") or visual_intent[:28] or "结构化拆解 · 核心机制")[:28]
    )

    body_draw = ""
    if archetype == "compare":
        body_draw = f"""
    const cardTop = safe.y + 390;
    const cardH = 320;
    const gap = 24;
    const halfW = Math.floor((safe.w - gap) / 2);
    const leftIn = lib.spring(lib.seg(t, 0.16, 0.65));
    const rightIn = lib.spring(lib.seg(t, 0.28, 0.78));

    // Left panel (old way)
    ctx.save();
    ctx.translate(0, Math.round((1 - leftIn) * 44));
    ctx.fillStyle = {_js_str(surface)};
    ctx.strokeStyle = {_js_str(border)};
    ctx.lineWidth = 2;
    lib.drawRoundedRect(ctx, safe.x, cardTop, halfW, cardH, 22);
    ctx.fill();
    ctx.stroke();
    lib.drawWrappedText(ctx, '常见做法', safe.x + 26, cardTop + 28, halfW - 52, {{
      fontSize: 32, weight: 700, color: {_js_str(text_secondary)}, id: 'cmp_l_tag',
    }});
    lib.drawWrappedText(ctx, '凭直觉堆模板，修改牵一发动全身', safe.x + 26, cardTop + 96, halfW - 52, {{
      fontSize: 36, weight: 700, color: {_js_str(text_primary)}, maxLines: 4, id: 'cmp_l_txt',
    }});
    ctx.restore();

    // Right panel (upgraded way)
    ctx.save();
    ctx.translate(0, Math.round((1 - rightIn) * 44));
    ctx.fillStyle = {_js_str(surface)};
    ctx.strokeStyle = {_js_str(accent)};
    ctx.lineWidth = 3;
    lib.drawRoundedRect(ctx, safe.x + halfW + gap, cardTop, halfW, cardH, 22);
    ctx.fill();
    ctx.stroke();
    lib.drawWrappedText(ctx, '核心升级', safe.x + halfW + gap + 26, cardTop + 28, halfW - 52, {{
      fontSize: 32, weight: 800, color: {_js_str(accent)}, id: 'cmp_r_tag',
    }});
    lib.drawWrappedText(ctx, {_js_str(sub_copy)}, safe.x + halfW + gap + 26, cardTop + 96, halfW - 52, {{
      fontSize: 36, weight: 700, color: {_js_str(text_primary)}, maxLines: 4, id: 'cmp_r_txt',
    }});
    ctx.restore();
"""
    elif archetype == "curve":
        body_draw = f"""
    const chartX = safe.x;
    const chartY = safe.y + 400;
    const chartW = safe.w;
    const chartH = 340;
    ctx.fillStyle = {_js_str(surface)};
    ctx.strokeStyle = {_js_str(border)};
    ctx.lineWidth = 2;
    lib.drawRoundedRect(ctx, chartX, chartY, chartW, chartH, 24);
    ctx.fill();
    ctx.stroke();

    const pts = [0.16, 0.24, 0.35, 0.52, 0.71, 0.86, 0.96];
    const reveal = lib.easeOutExpo(lib.seg(t, 0.15, Math.min(duration * 0.72, 2.2)));
    const pad = 44;
    const plotW = chartW - pad * 2;
    const plotH = chartH - pad * 2;
    ctx.save();
    ctx.beginPath();
    const maxSeg = (pts.length - 1) * reveal;
    for (let i = 0; i < pts.length; i++) {{
      if (i > maxSeg + 1) break;
      const clampedI = Math.min(i, maxSeg);
      const idx0 = Math.floor(clampedI);
      const idx1 = Math.min(pts.length - 1, idx0 + 1);
      const frac = clampedI - idx0;
      const val = lib.lerp(pts[idx0], pts[idx1], frac);
      const px = chartX + pad + (clampedI / (pts.length - 1)) * plotW;
      const py = chartY + chartH - pad - val * plotH;
      if (i === 0) ctx.moveTo(px, py);
      else ctx.lineTo(px, py);
    }}
    ctx.strokeStyle = {_js_str(accent)};
    ctx.lineWidth = 6 + pulse * 3;
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    ctx.stroke();
    ctx.restore();

    lib.drawWrappedText(ctx, {_js_str(sub_copy)}, chartX, chartY + chartH + 34, safe.w, {{
      fontSize: 38, weight: 600, color: {_js_str(text_secondary)}, maxLines: 2, id: 'curve_sub',
    }});
"""
    elif archetype == "metric":
        big_val = num_badge or f"0{scene_index + 1}"
        body_draw = f"""
    const cardY = safe.y + 390;
    const cardH = 310;
    const pop = lib.spring(lib.seg(t, 0.14, 0.68));
    ctx.save();
    ctx.translate(0, Math.round((1 - pop) * 50));
    ctx.fillStyle = {_js_str(surface)};
    ctx.strokeStyle = {_js_str(accent)};
    ctx.lineWidth = 3;
    lib.drawRoundedRect(ctx, safe.x, cardY, safe.w, cardH, 26);
    ctx.fill();
    ctx.stroke();

    // Progress bar inside metric card
    const barP = lib.easeOutExpo(lib.seg(t, 0.2, Math.min(duration * 0.7, 1.8)));
    ctx.fillStyle = 'rgba(255,255,255,0.10)';
    lib.drawRoundedRect(ctx, safe.x + 36, cardY + cardH - 54, safe.w - 72, 16, 8);
    ctx.fill();
    ctx.fillStyle = {_js_str(accent)};
    lib.drawRoundedRect(ctx, safe.x + 36, cardY + cardH - 54, Math.max(24, Math.round((safe.w - 72) * barP)), 16, 8);
    ctx.fill();

    lib.drawWrappedText(ctx, {_js_str(big_val)}, safe.x + 36, cardY + 34, safe.w - 72, {{
      fontSize: 92, weight: 800, family: 'mono', color: {_js_str(accent)}, maxLines: 1, id: 'metric_val',
    }});
    lib.drawWrappedText(ctx, {_js_str(sub_copy)}, safe.x + 36, cardY + 152, safe.w - 72, {{
      fontSize: 38, weight: 600, color: {_js_str(text_primary)}, maxLines: 2, id: 'metric_sub',
    }});
    ctx.restore();
"""
    else:
        body_draw = f"""
    const cardY = safe.y + 400;
    const slide = lib.spring(lib.seg(t, 0.16, 0.72));
    ctx.save();
    ctx.translate(0, Math.round((1 - slide) * 46));
    ctx.fillStyle = {_js_str(surface)};
    ctx.strokeStyle = {_js_str(border)};
    ctx.lineWidth = 2;
    lib.drawRoundedRect(ctx, safe.x, cardY, safe.w, 290, 24);
    ctx.fill();
    ctx.stroke();

    // Accent pulse dot
    ctx.fillStyle = {_js_str(accent)};
    ctx.beginPath();
    ctx.arc(safe.x + 48, cardY + 62, 10 + pulse * 5, 0, Math.PI * 2);
    ctx.fill();

    lib.drawWrappedText(ctx, {_js_str(sub_copy)}, safe.x + 84, cardY + 38, safe.w - 116, {{
      fontSize: 40, weight: 700, color: {_js_str(text_primary)}, maxLines: 4, id: 'focus_copy',
    }});
    ctx.restore();
"""

    citation_draw = ""
    if citation:
        citation_draw = f"""
    lib.drawWrappedText(ctx, {_js_str('来源：' + citation)}, safe.x, safe.bottom - 44, safe.w, {{
      fontSize: 24, weight: 600, family: 'mono', color: {_js_str(text_secondary)}, maxLines: 1, alpha: 0.78, id: 'cite',
    }});
"""

    return f"""export default {{
  render(ctx, t, duration, lib, beats = []) {{
    // Layer 1: Multi-stop gradient sky + subtle Swiss grid
    lib.drawGradientSky(ctx, {json.dumps(list(bg_stops))}, 162);
    const safe = lib.safeRect();
    const pulse = lib.beatPulse(t, beats, 0.22);

    // Subtle moving grid lines for spatial depth
    ctx.save();
    ctx.strokeStyle = {_js_str(grid_color)};
    ctx.lineWidth = 1;
    const gridShift = Math.round((t * 18) % 90);
    for (let gx = safe.x; gx <= safe.right; gx += 120) {{
      ctx.beginPath();
      ctx.moveTo(gx, 0);
      ctx.lineTo(gx, lib.H);
      ctx.stroke();
    }}
    for (let gy = gridShift; gy < lib.H; gy += 120) {{
      ctx.beginPath();
      ctx.moveTo(0, gy);
      ctx.lineTo(lib.W, gy);
      ctx.stroke();
    }}
    ctx.restore();

    // In-scene intro/outro transition (0.18s) for clean beat-synced hard cuts
    const intro = lib.easeOutQuart(lib.seg(t, 0, 0.18));
    const outro = 1 - lib.easeOutQuart(lib.seg(t, Math.max(0.2, duration - 0.18), duration));
    const masterAlpha = Math.min(intro, outro);

    ctx.save();
    ctx.globalAlpha = masterAlpha;
    ctx.translate(0, Math.round((1 - intro) * 28));

    // Top badge pill
    ctx.fillStyle = {_js_str(accent)};
    const barW = Math.round(72 + pulse * 26);
    lib.drawRoundedRect(ctx, safe.x, safe.y + 8, barW, 10, 5);
    ctx.fill();

    lib.drawWrappedText(ctx, {_js_str(badge)}, safe.x, safe.y + 34, safe.w, {{
      fontSize: 28, weight: 700, family: 'mono', color: {_js_str(accent)}, maxLines: 1, id: 'badge',
    }});

    // Main kinetic headline
    lib.drawWrappedText(ctx, {_js_str(headline)}, safe.x, safe.y + 92, safe.w, {{
      fontSize: 60, weight: 800, color: {_js_str(text_primary)}, lineHeight: 1.24, maxLines: 3, id: 'headline',
    }});
{body_draw}
{citation_draw}
    ctx.restore();

    // Top cinema layer: vignette + deterministic film grain
    lib.drawVignette(ctx, {vignette});
    lib.drawFilmGrain(ctx, {{ opacity: {grain}, seed: 2026 + {scene_index}, frameIndex: Math.floor(t * 30) }});
  }},

  sfxEvents(duration, beats = []) {{
    return [
      {{ at: 0.0, type: 'whoosh', gain: 0.45 }},
      {{ at: beats[1] ?? Math.min(0.5, duration * 0.25), type: 'tick', gain: 0.35 }},
      {{ at: Math.max(0.2, duration - 0.35), type: 'thump', gain: 0.4 }},
    ];
  }}
}};
"""
