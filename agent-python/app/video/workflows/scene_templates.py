from __future__ import annotations

from typing import Any

from app.video.workflows.scene_templates_cinema import CINEMA_EXTENDED_MODES, render_cinema_recipe_template
from app.video.workflows.scene_templates_common import (
    _extract_number_highlight,
    _html_escape,
    _normalize_template_cues,
    _safe_json_for_script,
    _smart_clip_text,
)
from app.video.workflows.scene_templates_editorial import EDITORIAL_EXTENDED_MODES, render_editorial_recipe_template
from app.video.workflows.scene_templates_extended import (
    EXTENDED_RECIPE_MODES,
    render_extended_recipe_template as _render_extended_recipe_template,
)
from app.video.workflows.scene_templates_motion import (
    render_kinetic_typo_template,
    render_simulation_stage_template,
    render_whiteboard_sketch_template,
)
from app.video.workflows.shot_recipes import CONCRETE_VISUAL_MODES

__all__ = [
    "_extract_number_highlight",
    "_html_escape",
    "_normalize_template_cues",
    "_render_extended_recipe_template",
    "_safe_json_for_script",
    "_smart_clip_text",
    "generate_deterministic_cinema_16x9_code",
]


def generate_deterministic_cinema_16x9_code(
    *,
    scene: dict[str, Any],
    style_meta: dict[str, Any],
    world_preset: str = "nocturne",
    audio_mode: str = "beat_sync",
    scene_index: int = 0,
    instruction: str = "",
    content_track: str = "auto",
    visual_mode: str = "auto",
) -> str:
    """
    Ordo V6.1 16:9 HTML + SVG deterministic scene generator using the Remotion <Sequence>-inspired
    persistent backdrop + isolated per-cue block protocol:
    - <!-- @ordo-backdrop-start --> ... <!-- @ordo-backdrop-end -->
    - <!-- @ordo-cue-start:i --> ... <!-- @ordo-cue-end:i -->
    Each cue block owns isolated DOM, <style> (auto-disabled when inactive), and localT starting at 0.
    """
    del style_meta, world_preset, audio_mode, instruction
    dur = float(scene.get("durationSec") or 12.0)
    cues = _normalize_template_cues(scene, dur)
    arg_vm = str(visual_mode or "").strip().lower()
    scene_vm = str(scene.get("visualMode") or "").strip().lower()
    scene_dm = str(scene.get("drawMode") or "").strip().lower()
    vmode = (
        arg_vm if arg_vm in CONCRETE_VISUAL_MODES
        else (scene_vm if scene_vm in CONCRETE_VISUAL_MODES else (scene_dm if scene_dm in CONCRETE_VISUAL_MODES else (arg_vm or "auto")))
    )
    title = _smart_clip_text(scene.get("keyword") or "核心机制", 36, fallback="核心机制")
    visual_intent = _smart_clip_text(scene.get("visualIntent") or "", 80)
    subs_json = _safe_json_for_script(
        [{"startSec": c["startSec"], "endSec": c["endSec"], "text": c["full_text"]} for c in cues]
    )

    if vmode in CINEMA_EXTENDED_MODES:
        return render_cinema_recipe_template(vmode=vmode, cues=cues, title=title, visual_intent=visual_intent, dur=dur, subs_json=subs_json)

    if vmode in EDITORIAL_EXTENDED_MODES:
        return render_editorial_recipe_template(vmode=vmode, cues=cues, title=title, visual_intent=visual_intent, dur=dur, subs_json=subs_json)

    if vmode in EXTENDED_RECIPE_MODES:
        return _render_extended_recipe_template(vmode=vmode, cues=cues, title=title, visual_intent=visual_intent, dur=dur, subs_json=subs_json)

    if vmode == "simulation_stage":
        return render_simulation_stage_template(cues=cues, title=title, subs_json=subs_json)

    if vmode == "whiteboard_sketch":
        return render_whiteboard_sketch_template(cues=cues, title=title, subs_json=subs_json)

    if vmode == "kinetic_typo":
        return render_kinetic_typo_template(cues=cues, title=title, subs_json=subs_json)

    track = str(content_track or "auto").strip().lower()
    track_label_map = {
        "auto": "VISUAL BRIEF · 动态拆解",
        "business_data": "DATA BRIEF · 数据拆解",
        "tech_architecture": "TECH EXPLAINER · 原理拆解",
        "thinking_cards": "KEY INSIGHT · 思维卡片",
    }
    track_label = track_label_map.get(track, "VISUAL BRIEF · 信息可视化")
    fact_tag = str(scene.get("factVerificationTag") or "").strip()
    badge_text = "知识库证据已关联" if fact_tag == "知识库证据已关联" else "结构化示意"
    raw_note_line = visual_intent or "按分句独立呈现关键节点与因果演进"

    cue_blocks = []
    for c in cues:
        i = c["index"]
        num_hi = _extract_number_highlight(c["text"]) or f"STEP {c['step']}"
        cue_sub = _html_escape(c["verb"] or c["subject"] or raw_note_line)
        bar_target = min(92, 28 + int(((i + 1) / max(1, len(cues))) * 62))
        b1 = max(24, int(bar_target * 0.48))
        b2 = max(36, int(bar_target * 0.72))
        b3 = bar_target
        cue_blocks.append(f"""<!-- @ordo-cue-start:{i} -->
<section data-ordo-cue="{i}" class="ordo-cue">
  <style>
    [data-ordo-cue="{i}"] .cue-stage {{
      position: absolute; inset: 0; padding: 170px 88px 236px 88px;
      display: grid; grid-template-columns: 1.05fr 0.95fr; gap: 48px; align-items: center;
    }}
    [data-ordo-cue="{i}"] .cue-left {{
      display: flex; flex-direction: column; gap: 22px;
    }}
    [data-ordo-cue="{i}"] .cue-step {{
      font-family: var(--font-mono); font-size: 22px; font-weight: 700;
      letter-spacing: 0.16em; color: var(--accent);
    }}
    [data-ordo-cue="{i}"] .cue-headline {{
      font-size: 58px; font-weight: 800; line-height: 1.2; color: var(--ink);
    }}
    [data-ordo-cue="{i}"] .cue-note {{
      font-size: 25px; line-height: 1.5; color: var(--muted);
    }}
    [data-ordo-cue="{i}"] .cue-metric-panel {{
      display: flex; flex-direction: column; gap: 18px; padding: 32px 36px;
      border-left: 5px solid var(--accent); background: var(--accent-soft); border-radius: 0 20px 20px 0;
    }}
    [data-ordo-cue="{i}"] .cue-big-num {{
      font-family: var(--font-mono); font-size: 76px; font-weight: 800; color: var(--accent); line-height: 1.05;
    }}
    [data-ordo-cue="{i}"] .cue-chart {{ width: 100%; height: 220px; display: block; }}
  </style>
  <div class="cue-stage">
    <div class="cue-left" data-role="left">
      <div class="cue-step">POINT {c['step']} / {len(cues):02d} · {c['startSec']:.1f}s – {c['endSec']:.1f}s</div>
      <div class="cue-headline">{_html_escape(c['text'])}</div>
      <div class="cue-note">{cue_sub}</div>
    </div>
    <div class="cue-metric-panel" data-role="right">
      <div class="cue-big-num">{_html_escape(num_hi)}</div>
      <svg class="cue-chart" viewBox="0 0 680 220">
        <line x1="20" y1="196" x2="660" y2="196" stroke="var(--border)" stroke-width="2" />
        <rect x="20" y="28" width="600" height="28" rx="14" fill="rgba(148,163,184,0.18)" />
        <rect data-role="bar1" x="20" y="28" width="0" height="28" rx="14" fill="var(--muted)" />
        <rect x="20" y="84" width="600" height="28" rx="14" fill="rgba(148,163,184,0.18)" />
        <rect data-role="bar2" x="20" y="84" width="0" height="28" rx="14" fill="var(--warn)" />
        <rect x="20" y="140" width="600" height="32" rx="16" fill="rgba(148,163,184,0.18)" />
        <rect data-role="fill" x="20" y="140" width="0" height="32" rx="16" fill="var(--accent)" />
        <circle data-role="peak" cx="20" cy="156" r="10" fill="var(--ok)" />
      </svg>
    </div>
  </div>
</section>
<script>
(() => {{
  OrdoMotion.registerCue({i}, (localT, cueDur, el) => {{
    if (!el) return;
    const enter = OrdoMotion.easeOutCubic(OrdoMotion.seg(localT, 0, Math.min(0.55, cueDur * 0.32)));
    const left = el.querySelector('[data-role="left"]');
    const right = el.querySelector('[data-role="right"]');
    const b1 = el.querySelector('[data-role="bar1"]');
    const b2 = el.querySelector('[data-role="bar2"]');
    const fill = el.querySelector('[data-role="fill"]');
    const peak = el.querySelector('[data-role="peak"]');
    if (left) {{
      left.style.opacity = enter.toFixed(3);
      left.style.transform = `translateY(${{((1 - enter) * 24).toFixed(1)}}px)`;
    }}
    if (right) {{
      const rP = OrdoMotion.easeOutCubic(OrdoMotion.seg(localT, 0.12, Math.min(0.75, cueDur * 0.45)));
      right.style.opacity = rP.toFixed(3);
      right.style.transform = `translateX(${{((1 - rP) * 28).toFixed(1)}}px)`;
    }}
    const wP = OrdoMotion.easeOutQuart(OrdoMotion.seg(localT, 0.1, Math.max(0.4, cueDur * 0.85)));
    if (b1) b1.setAttribute('width', (wP * {b1 * 6}).toFixed(1));
    if (b2) b2.setAttribute('width', (wP * {b2 * 6}).toFixed(1));
    if (fill) fill.setAttribute('width', (wP * {b3 * 6}).toFixed(1));
    if (peak) peak.setAttribute('cx', (20 + wP * {b3 * 6}).toFixed(1));
  }});
}})();
</script>
<!-- @ordo-cue-end:{i} -->""")
    cues_joined = "\n\n".join(cue_blocks)
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
</head>
<body>
<!-- @ordo-backdrop-start -->
<style data-ordo-scope="backdrop">
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    width: 1920px; height: 1080px; overflow: hidden;
    background:
      radial-gradient(960px 560px at 50% 34%, var(--accent-soft), transparent 72%),
      linear-gradient(180deg, var(--bg) 0%, var(--bg-2) 55%, var(--bg-3) 100%);
    color: var(--ink);
    font-family: var(--font-sans);
  }}
  #ordo-backdrop .bg-grid {{
    position: absolute; inset: 0; pointer-events: none;
    background-image:
      linear-gradient(rgba(148,163,184,0.06) 1px, transparent 1px),
      linear-gradient(90deg, rgba(148,163,184,0.06) 1px, transparent 1px);
    background-size: 64px 64px;
  }}
  #ordo-backdrop .stage-head {{
    position: absolute; top: 52px; left: 88px; right: 88px;
    display: flex; align-items: center; justify-content: space-between; gap: 24px;
  }}
  #ordo-backdrop .kicker {{ font-family: var(--font-mono); font-size: 16px; letter-spacing: 0.16em; color: var(--dim); }}
  #ordo-backdrop .title {{ font-size: 36px; font-weight: 800; color: var(--ink); margin-top: 6px; }}
  #ordo-backdrop .badge {{
    padding: 10px 22px; border-radius: 999px; font-size: 18px; font-weight: 700;
    color: var(--accent); background: var(--accent-soft); border: 1px solid var(--border);
    white-space: nowrap;
  }}
  #ordo-backdrop .progress-wrap {{
    position: absolute; left: 88px; right: 88px; bottom: 196px;
    display: flex; align-items: center; gap: 18px;
  }}
  #ordo-backdrop .progress-track {{
    flex: 1; height: 6px; border-radius: 999px; background: rgba(148,163,184,0.25); overflow: hidden;
  }}
  #progressFill {{ height: 100%; width: 0%; background: var(--accent); border-radius: 999px; }}
  #clockTxt {{ font-family: var(--font-mono); font-size: 18px; font-weight: 700; color: var(--accent); min-width: 118px; text-align: right; }}
</style>
<div id="ordo-backdrop" class="ordo-backdrop">
  <div class="bg-grid"></div>
  <header class="stage-head">
    <div>
      <div class="kicker">{_html_escape(track_label)}</div>
      <div class="title">{_html_escape(title)}</div>
    </div>
    <div class="badge">{_html_escape(badge_text)}</div>
  </header>
  <div class="progress-wrap">
    <div class="progress-track"><div id="progressFill"></div></div>
    <span id="clockTxt">0.0s / {dur:.1f}s</span>
  </div>
</div>
<script>
(() => {{
  if (!Array.isArray(window.__ORDO_SUBTITLES__) || !window.__ORDO_SUBTITLES__.length) {{
    window.__ORDO_SUBTITLES__ = {subs_json};
  }}
  OrdoMotion.registerSfx((duration) => [
    {{ at: 0.15, type: 'whoosh', gain: 0.36 }},
    {{ at: Math.min(duration - 0.5, duration * 0.45), type: 'click', gain: 0.44 }},
    {{ at: Math.min(duration - 0.4, duration * 0.78), type: 'reveal', gain: 0.42 }},
  ]);
  OrdoMotion.registerBackdrop((t, duration) => {{
    const p = OrdoMotion.clamp01(t / Math.max(0.1, duration));
    const fill = document.getElementById('progressFill');
    if (fill) fill.style.width = `${{(p * 100).toFixed(1)}}%`;
    const clk = document.getElementById('clockTxt');
    if (clk) clk.textContent = `${{t.toFixed(1)}}s / ${{duration.toFixed(1)}}s`;
  }});
}})();
</script>
<!-- @ordo-backdrop-end -->

{cues_joined}
</body>
</html>
"""
