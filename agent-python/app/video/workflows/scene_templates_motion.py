from __future__ import annotations

import json
from typing import Any

from app.video.workflows.scene_templates_common import (
    _extract_number_highlight,
    _html_escape,
    _smart_clip_text,
)


def render_simulation_stage_template(
    *,
    cues: list[dict[str, Any]],
    title: str,
    subs_json: str,
) -> str:
    cue_blocks = []
    for c in cues:
        i = c["index"]
        cue_blocks.append(f"""<!-- @ordo-cue-start:{i} -->
<section data-ordo-cue="{i}" class="ordo-cue">
  <style>
    [data-ordo-cue="{i}"] .cue-hud {{
      position: absolute; top: 118px; left: 72px; right: 72px;
      display: flex; align-items: center; justify-content: space-between;
      pointer-events: none;
    }}
    [data-ordo-cue="{i}"] .cue-pill {{
      display: inline-flex; align-items: center; gap: 14px;
      padding: 10px 22px; border-radius: 999px;
      background: var(--accent-soft); border: 1px solid var(--border);
      font-family: var(--font-mono); font-size: 20px; font-weight: 700; color: var(--accent);
    }}
    [data-ordo-cue="{i}"] .cue-focus {{
      font-size: 28px; font-weight: 700; color: var(--ink); max-width: 980px;
      text-align: right;
    }}
  </style>
  <div class="cue-hud">
    <div class="cue-pill">PHASE {c['step']}</div>
    <div class="cue-focus" data-role="focus">{_html_escape(c['short'])}</div>
  </div>
</section>
<script>
(() => {{
  OrdoMotion.registerCue({i}, (localT, cueDur, el) => {{
    if (!el) return;
    const enter = OrdoMotion.easeOutCubic(OrdoMotion.seg(localT, 0, Math.min(0.45, cueDur * 0.3)));
    const focus = el.querySelector('[data-role="focus"]');
    if (focus) {{
      focus.style.opacity = enter.toFixed(3);
      focus.style.transform = `translateY(${{((1 - enter) * 18).toFixed(1)}}px)`;
    }}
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
    background: radial-gradient(circle at 50% 42%, var(--bg-2), var(--bg) 72%, var(--bg-3));
    color: var(--ink); font-family: var(--font-sans);
  }}
  #ordo-backdrop .stage {{
    position: absolute; inset: 0; padding: 48px 72px 152px 72px;
    display: flex; flex-direction: column; justify-content: space-between;
  }}
  #ordo-backdrop .hud {{ display: flex; justify-content: space-between; align-items: baseline; }}
  #ordo-backdrop .hud-title {{ font-family: var(--font-display); font-size: 46px; font-weight: 800; letter-spacing: -0.02em; }}
  #ordo-backdrop .hud-metric {{ font-family: var(--font-mono); font-size: 28px; color: var(--accent); font-weight: 700; }}
  #simSvg {{ width: 100%; height: 700px; overflow: visible; }}
</style>
<div id="ordo-backdrop" class="ordo-backdrop">
  <div class="stage">
    <div class="hud">
      <div class="hud-title">{_html_escape(title)}</div>
      <div class="hud-metric" id="waveMetric">WAVE 0%</div>
    </div>
    <svg id="simSvg" viewBox="0 0 1776 700">
      <g id="cameraWorld">
        <line x1="60" y1="300" x2="1716" y2="300" stroke="var(--grid)" stroke-width="2" />
        <line x1="60" y1="440" x2="1716" y2="440" stroke="var(--grid)" stroke-width="2" />
        <line x1="60" y1="370" x2="1716" y2="370" stroke="var(--muted)" stroke-width="2" stroke-dasharray="22 18" opacity="0.45" />
        <circle id="shockRing" cx="1440" cy="370" r="24" fill="none" stroke="var(--danger)" stroke-width="4" opacity="0" />
        <path id="waveTrail" d="M 1440 230 L 1440 230" fill="none" stroke="var(--accent)" stroke-width="4" stroke-linecap="round" />
        <g id="unitsLayer"></g>
      </g>
    </svg>
  </div>
</div>
<script>
(() => {{
  if (!Array.isArray(window.__ORDO_SUBTITLES__) || !window.__ORDO_SUBTITLES__.length) {{
    window.__ORDO_SUBTITLES__ = {subs_json};
  }}
  const UNITS_COUNT = 12;
  const unitsLayer = document.getElementById('unitsLayer');
  const unitEls = [];
  for (let i = 0; i < UNITS_COUNT; i++) {{
    const g = document.createElementNS('http://www.w3.org/2000/svg', 'g');
    const body = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
    body.setAttribute('width', '68'); body.setAttribute('height', '34'); body.setAttribute('rx', '9');
    body.setAttribute('fill', 'var(--ink)'); body.setAttribute('opacity', '0.9');
    const light = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
    light.setAttribute('x', '0'); light.setAttribute('y', '5'); light.setAttribute('width', '9'); light.setAttribute('height', '24'); light.setAttribute('rx', '3');
    light.setAttribute('fill', 'var(--danger)'); light.setAttribute('opacity', '0');
    g.appendChild(body); g.appendChild(light);
    unitsLayer.appendChild(g);
    unitEls.push({{ g, body, light }});
  }}
  OrdoMotion.registerSfx((d) => [
    {{ at: Math.min(2.2, d * 0.2), type: 'click', gain: 0.45 }},
    {{ at: Math.min(5.2, d * 0.5), type: 'whoosh', gain: 0.5 }},
    {{ at: Math.min(9.0, d * 0.78), type: 'reveal', gain: 0.48 }},
  ]);
  OrdoMotion.registerBackdrop((t, duration) => {{
    const zoom = OrdoMotion.lerp(1.10, 1.0, OrdoMotion.easeOutCubic(OrdoMotion.seg(t, 0.5, duration * 0.65)));
    const camX = OrdoMotion.lerp(-80, 0, OrdoMotion.easeOutCubic(OrdoMotion.seg(t, 0.5, duration * 0.65)));
    OrdoMotion.camera('#cameraWorld', {{ zoom, x: camX, y: 0 }});
    const triggerT = duration * 0.18;
    let brakingCount = 0;
    const pts = [];
    for (let i = 0; i < UNITS_COUNT; i++) {{
      const delay = i * (duration * 0.055);
      const brakeP = OrdoMotion.easeInOutCubic(OrdoMotion.seg(t, triggerT + delay, triggerT + delay + duration * 0.24));
      const baseX = 1480 - i * 118 + t * 26;
      const compressedX = baseX - brakeP * (130 - i * 6);
      const x = OrdoMotion.clamp(compressedX, 90, 1620);
      unitEls[i].g.setAttribute('transform', `translate(${{x.toFixed(1)}}, 353)`);
      unitEls[i].light.setAttribute('opacity', brakeP.toFixed(3));
      unitEls[i].body.setAttribute('fill', brakeP > 0.35 ? 'var(--accent)' : 'var(--ink)');
      if (brakeP > 0.25) brakingCount += 1;
      pts.push(`${{(x + 34).toFixed(1)}},${{(245 - brakeP * 105).toFixed(1)}}`);
    }}
    const ringP = OrdoMotion.easeOutExpo(OrdoMotion.seg(t, triggerT, duration * 0.85));
    const shock = document.getElementById('shockRing');
    shock.setAttribute('cx', (1480 - ringP * 1180).toFixed(1));
    shock.setAttribute('r', (24 + ringP * 82).toFixed(1));
    shock.setAttribute('opacity', (Math.sin(ringP * Math.PI) * 0.85).toFixed(3));
    document.getElementById('waveTrail').setAttribute('d', 'M ' + pts.join(' L '));
    document.getElementById('waveMetric').textContent = `PROPAGATION ${{Math.round((brakingCount / UNITS_COUNT) * 100)}}%`;
  }});
}})();
</script>
<!-- @ordo-backdrop-end -->

{cues_joined}
</body>
</html>"""


def render_whiteboard_sketch_template(
    *,
    cues: list[dict[str, Any]],
    title: str,
    subs_json: str,
) -> str:
    title_label = _smart_clip_text(title, 10, fallback="核心要点")
    labels = [c["label"] for c in cues[:3]] or [title_label]
    l0 = _html_escape(labels[0] if len(labels) > 0 else title_label)
    l1 = _html_escape(labels[1] if len(labels) > 1 else "关键因果演进")
    l2 = _html_escape(labels[2] if len(labels) > 2 else "底层核心结论")
    wb_title = _html_escape(_smart_clip_text(title, 16, fallback="核心机制"))
    cue_blocks = []
    for c in cues:
        i = c["index"]
        cue_blocks.append(f"""<!-- @ordo-cue-start:{i} -->
<section data-ordo-cue="{i}" class="ordo-cue">
  <style>
    [data-ordo-cue="{i}"] .wb-callout {{
      position: absolute; top: 72px; right: 88px;
      padding: 12px 24px; border-radius: 12px;
      border: 2px dashed var(--accent); background: var(--accent-soft);
      font-family: var(--font-display); font-size: 26px; font-weight: 700; color: var(--ink);
      max-width: 720px;
    }}
  </style>
  <div class="wb-callout" data-role="callout">{c['step']} · {_html_escape(c['short'])}</div>
</section>
<script>
(() => {{
  OrdoMotion.registerCue({i}, (localT, cueDur, el) => {{
    if (!el) return;
    const p = OrdoMotion.easeOutCubic(OrdoMotion.seg(localT, 0, Math.min(0.45, cueDur * 0.3)));
    const box = el.querySelector('[data-role="callout"]');
    if (box) {{
      box.style.opacity = p.toFixed(3);
      box.style.transform = `translateX(${{((1 - p) * 26).toFixed(1)}}px)`;
    }}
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
      radial-gradient(var(--grid) 1.5px, transparent 1.5px) 0 0 / 28px 28px,
      linear-gradient(135deg, var(--bg), var(--bg-2), var(--bg-3));
    color: var(--ink); font-family: var(--font-display);
  }}
  #ordo-backdrop .stage {{ position: absolute; inset: 0; padding: 52px 84px 152px 84px; }}
  #boardSvg {{ width: 100%; height: 100%; overflow: visible; }}
  #ordo-backdrop .note-title {{ font-size: 46px; font-weight: 800; fill: var(--ink); }}
  #ordo-backdrop .note-label {{ font-size: 26px; font-weight: 700; fill: var(--ink); }}
  #ordo-backdrop .hl-bar {{ fill: var(--accent); opacity: 0.24; }}
</style>
<div id="ordo-backdrop" class="ordo-backdrop">
  <div class="stage">
    <svg id="boardSvg" viewBox="0 0 1752 876">
      <rect id="hl1" class="hl-bar" x="48" y="34" width="520" height="58" rx="8" />
      <text x="64" y="80" class="note-title">{wb_title}</text>
      <path id="underline" fill="none" stroke="var(--accent)" stroke-width="5" stroke-linecap="round" />
      <path id="c1" fill="none" stroke="var(--ink)" stroke-width="4" stroke-linecap="round" />
      <path id="a1" fill="none" stroke="var(--accent)" stroke-width="4" stroke-linecap="round" />
      <path id="a1h" fill="none" stroke="var(--accent)" stroke-width="4" stroke-linecap="round" />
      <path id="r2" fill="none" stroke="var(--ink)" stroke-width="4" stroke-linecap="round" />
      <path id="a2" fill="none" stroke="var(--accent)" stroke-width="4" stroke-linecap="round" />
      <path id="a2h" fill="none" stroke="var(--accent)" stroke-width="4" stroke-linecap="round" />
      <path id="c3" fill="none" stroke="var(--accent)" stroke-width="5" stroke-linecap="round" />
      <text id="t1" x="280" y="455" text-anchor="middle" class="note-label" opacity="0">{l0}</text>
      <text id="t2" x="876" y="455" text-anchor="middle" class="note-label" opacity="0">{l1}</text>
      <text id="t3" x="1472" y="455" text-anchor="middle" class="note-label" opacity="0">{l2}</text>
    </svg>
  </div>
</div>
<script>
(() => {{
  if (!Array.isArray(window.__ORDO_SUBTITLES__) || !window.__ORDO_SUBTITLES__.length) {{
    window.__ORDO_SUBTITLES__ = {subs_json};
  }}
  document.getElementById('underline').setAttribute('d', OrdoMotion.sketchLine(58, 108, 620, 108, {{ seed: 11, doubleStroke: true }}));
  document.getElementById('c1').setAttribute('d', OrdoMotion.sketchCircle(280, 445, 168, {{ seed: 21 }}));
  const arr1 = OrdoMotion.sketchArrow(472, 445, 650, 445, {{ seed: 31 }});
  document.getElementById('a1').setAttribute('d', arr1.shaft);
  document.getElementById('a1h').setAttribute('d', arr1.head);
  document.getElementById('r2').setAttribute('d', OrdoMotion.sketchRect(676, 320, 400, 250, {{ seed: 41 }}));
  const arr2 = OrdoMotion.sketchArrow(1098, 445, 1272, 445, {{ seed: 51 }});
  document.getElementById('a2').setAttribute('d', arr2.shaft);
  document.getElementById('a2h').setAttribute('d', arr2.head);
  document.getElementById('c3').setAttribute('d', OrdoMotion.sketchCircle(1472, 445, 174, {{ seed: 61 }}));

  OrdoMotion.registerSfx((d) => [
    {{ at: 0.4, type: 'whoosh', gain: 0.35 }},
    {{ at: d * 0.42, type: 'click', gain: 0.4 }},
    {{ at: d * 0.74, type: 'reveal', gain: 0.45 }},
  ]);
  OrdoMotion.registerBackdrop((t, duration) => {{
    OrdoMotion.highlightSweep('#hl1', OrdoMotion.easeOutCubic(OrdoMotion.seg(t, 0.1, 1.3)));
    OrdoMotion.drawStroke('#underline', OrdoMotion.easeOutQuart(OrdoMotion.seg(t, 0.2, 1.4)));
    OrdoMotion.drawStroke('#c1', OrdoMotion.easeOutCubic(OrdoMotion.seg(t, duration * 0.08, duration * 0.28)));
    document.getElementById('t1').setAttribute('opacity', OrdoMotion.easeOutCubic(OrdoMotion.seg(t, duration * 0.15, duration * 0.30)).toFixed(3));
    OrdoMotion.drawStroke('#a1', OrdoMotion.easeOutCubic(OrdoMotion.seg(t, duration * 0.30, duration * 0.42)));
    OrdoMotion.drawStroke('#a1h', OrdoMotion.easeOutCubic(OrdoMotion.seg(t, duration * 0.38, duration * 0.46)));
    OrdoMotion.drawStroke('#r2', OrdoMotion.easeOutCubic(OrdoMotion.seg(t, duration * 0.42, duration * 0.62)));
    document.getElementById('t2').setAttribute('opacity', OrdoMotion.easeOutCubic(OrdoMotion.seg(t, duration * 0.48, duration * 0.64)).toFixed(3));
    OrdoMotion.drawStroke('#a2', OrdoMotion.easeOutCubic(OrdoMotion.seg(t, duration * 0.64, duration * 0.74)));
    OrdoMotion.drawStroke('#a2h', OrdoMotion.easeOutCubic(OrdoMotion.seg(t, duration * 0.70, duration * 0.78)));
    OrdoMotion.drawStroke('#c3', OrdoMotion.easeOutCubic(OrdoMotion.seg(t, duration * 0.74, duration * 0.92)));
    document.getElementById('t3').setAttribute('opacity', OrdoMotion.easeOutCubic(OrdoMotion.seg(t, duration * 0.78, duration * 0.92)).toFixed(3));
  }});
}})();
</script>
<!-- @ordo-backdrop-end -->

{cues_joined}
</body>
</html>"""


def render_kinetic_typo_template(
    *,
    cues: list[dict[str, Any]],
    title: str,
    subs_json: str,
) -> str:
    cue_blocks = []
    for c in cues:
        i = c["index"]
        num_hi = _extract_number_highlight(c["text"])
        eyebrow = f"{title} · {c['step']}" if not num_hi else f"{title} · {num_hi}"
        cue_blocks.append(f"""<!-- @ordo-cue-start:{i} -->
<section data-ordo-cue="{i}" class="ordo-cue">
  <style>
    [data-ordo-cue="{i}"] .typo-stage {{
      position: absolute; inset: 0; padding: 72px 110px 176px 110px;
      display: flex; flex-direction: column; justify-content: center; gap: 28px;
    }}
    [data-ordo-cue="{i}"] .kicker {{
      font-family: var(--font-mono); font-size: 26px; letter-spacing: 0.16em;
      color: var(--accent); font-weight: 700;
    }}
    [data-ordo-cue="{i}"] .hero-word {{
      font-size: 112px; font-weight: 900; line-height: 1.12;
      letter-spacing: -0.03em; max-width: 1640px; color: var(--ink);
    }}
    [data-ordo-cue="{i}"] .cue-accent-line {{
      height: 8px; width: 420px; background: var(--accent); border-radius: 4px;
      transform-origin: left center;
    }}
  </style>
  <div class="typo-stage">
    <div class="kicker">{_html_escape(eyebrow)}</div>
    <div class="hero-word" id="heroWord{i}" data-role="heroWord">{_html_escape(c['short'])}</div>
    <div class="cue-accent-line" data-role="line"></div>
  </div>
</section>
<script>
(() => {{
  OrdoMotion.registerCue({i}, (localT, cueDur, el) => {{
    if (!el) return;
    const enter = OrdoMotion.easeOutExpo(OrdoMotion.seg(localT, 0, Math.min(0.65, cueDur * 0.35)));
    const hw = el.querySelector('[data-role="heroWord"]');
    const line = el.querySelector('[data-role="line"]');
    if (hw) {{
      hw.style.opacity = enter.toFixed(3);
      hw.style.transform = `translateY(${{((1 - enter) * 44).toFixed(1)}}px) scale(${{(0.92 + enter * 0.08).toFixed(4)}})`;
    }}
    if (line) {{
      line.style.transform = `scaleX(${{OrdoMotion.clamp01(localT / Math.max(0.4, cueDur)).toFixed(4)}})`;
    }}
  }});
}})();
</script>
<!-- @ordo-cue-end:{i} -->""")
    cues_joined = "\n\n".join(cue_blocks)
    sfx_points = json.dumps(
        [{"at": round(c["startSec"] + 0.12, 2), "type": "bass_drop" if idx == len(cues) - 1 else "click", "gain": 0.45} for idx, c in enumerate(cues)],
        ensure_ascii=False,
    )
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
    background: linear-gradient(140deg, var(--bg), var(--bg-2), var(--bg-3));
    color: var(--ink); font-family: var(--font-display);
  }}
  #ordo-backdrop .global-rail {{
    position: absolute; left: 110px; right: 110px; bottom: 192px; height: 4px;
    background: var(--grid); border-radius: 999px; overflow: hidden;
  }}
  #ruleBar {{
    width: 100%; height: 100%; background: var(--accent); transform-origin: left center;
  }}
</style>
<div id="ordo-backdrop" class="ordo-backdrop">
  <div class="global-rail"><div id="ruleBar"></div></div>
</div>
<script>
(() => {{
  if (!Array.isArray(window.__ORDO_SUBTITLES__) || !window.__ORDO_SUBTITLES__.length) {{
    window.__ORDO_SUBTITLES__ = {subs_json};
  }}
  OrdoMotion.registerSfx(() => {sfx_points});
  OrdoMotion.registerBackdrop((t, duration) => {{
    const bar = document.getElementById('ruleBar');
    if (bar) bar.style.transform = `scaleX(${{OrdoMotion.clamp01(t / Math.max(0.5, duration)).toFixed(4)}})`;
  }});
}})();
</script>
<!-- @ordo-backdrop-end -->

{cues_joined}
</body>
</html>"""
