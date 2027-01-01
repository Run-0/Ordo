from __future__ import annotations

import html
from typing import Any


CINEMA_EXTENDED_MODES: frozenset[str] = frozenset(
    {
        "poetic_atmosphere",
        "optical_light_field",
        "cinematic_chapter",
        "quote_spotlight",
        "anatomy_exploded",
    }
)


def render_cinema_recipe_template(
    *,
    vmode: str,
    cues: list[dict[str, Any]],
    title: str,
    visual_intent: str,
    dur: float,
    subs_json: str,
) -> str:
    """Deterministic offline HTML fallback for the 5 cinema narrative/atmosphere shot recipes."""
    safe_title = html.escape(title or "核心主题")
    safe_intent = html.escape(visual_intent or "")
    cue0 = html.escape(str(cues[0].get("text") or cues[0].get("full_text") or safe_title) if cues else safe_title)
    cue_count = max(1, len(cues))

    if vmode == "poetic_atmosphere":
        backdrop_stage = f"""
  <canvas id="poeticCanvas" width="1920" height="1080" style="position:absolute;inset:0;width:100%;height:100%;"></canvas>
  <div style="position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;padding:80px 140px 210px;text-align:center;pointer-events:none;">
    <div id="poeticTitle" style="font-family:var(--font-display);font-size:74px;font-weight:600;letter-spacing:0.12em;color:var(--ink);line-height:1.35;text-shadow:0 6px 28px rgba(0,0,0,0.45);">{safe_title}</div>
    <div style="width:72px;height:2px;background:var(--accent);opacity:0.75;margin:26px auto 0;"></div>
  </div>"""
        backdrop_js = """
    const cv = document.getElementById('poeticCanvas');
    if (cv) {
      const ctx = cv.getContext('2d');
      if (!window.__poeticField && OrdoMotion.createParticleField) {
        window.__poeticField = OrdoMotion.createParticleField(72, { seed: 2027, riseSpeed: 18, driftX: 14 });
      }
      ctx.clearRect(0, 0, cv.width, cv.height);
      if (OrdoMotion.drawRadialGlow) {
        OrdoMotion.drawRadialGlow(ctx, cv.width * 0.5, cv.height * 0.44, 420 + Math.sin(t * 0.7) * 28, OrdoMotion.style?.accent || '#E8B86D', 0.24);
      }
      if (OrdoMotion.drawSmokeRibbon) {
        OrdoMotion.drawSmokeRibbon(ctx, { t, originX: cv.width * 0.5, originY: cv.height * 0.86, height: 640, width: 42, sway: 76, layers: 4, opacity: 0.42, warmColor: OrdoMotion.style?.accent });
      }
      if (window.__poeticField && OrdoMotion.drawParticles) {
        OrdoMotion.drawParticles(ctx, window.__poeticField, t, { opacity: 0.72, sway: 22 });
      }
    }
    const pt = document.getElementById('poeticTitle');
    if (pt) {
      const fade = OrdoMotion.easeOutCubic(OrdoMotion.seg(t, 0.1, 1.1));
      pt.style.opacity = (0.2 + 0.8 * fade).toFixed(3);
      pt.style.transform = `translateY(${((1 - fade) * 18).toFixed(1)}px) scale(${(1 + p * 0.035).toFixed(4)})`;
    }"""
    elif vmode == "optical_light_field":
        backdrop_stage = f"""
  <canvas id="opticalCanvas" width="1920" height="1080" style="position:absolute;inset:0;width:100%;height:100%;"></canvas>
  <div style="position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;padding:88px 160px 210px;text-align:center;pointer-events:none;">
    <div style="font-family:var(--font-mono);font-size:18px;letter-spacing:0.26em;color:var(--accent);opacity:0.86;margin-bottom:22px;">OPTICAL DEPTH · FIELD</div>
    <div id="opticalTitle" style="font-family:var(--font-display);font-size:78px;font-weight:600;letter-spacing:0.10em;color:var(--ink);line-height:1.32;">{safe_title}</div>
    <div style="width:120px;height:1px;background:var(--accent);opacity:0.75;margin:28px auto 0;"></div>
  </div>"""
        backdrop_js = """
    const cv = document.getElementById('opticalCanvas');
    if (cv) {
      const ctx = cv.getContext('2d');
      ctx.clearRect(0, 0, cv.width, cv.height);
      if (OrdoMotion.drawLightBeam) {
        OrdoMotion.drawLightBeam(ctx, { t, count: 4, angle: -0.32, opacity: 0.24 });
      }
      if (OrdoMotion.drawBokehField) {
        OrdoMotion.drawBokehField(ctx, { t, count: 16, seed: 809, opacity: 0.30 });
      }
    }
    const ot = document.getElementById('opticalTitle');
    if (ot && OrdoMotion.focusBlur) {
      const sharp = OrdoMotion.easeOutCubic(OrdoMotion.seg(t, 0.05, 0.95));
      OrdoMotion.focusBlur(ot, (1 - sharp) * 9, 0.22 + 0.78 * sharp);
      ot.style.transform = `scale(${(0.97 + 0.045 * p).toFixed(4)})`;
    }"""
    elif vmode == "cinematic_chapter":
        backdrop_stage = f"""
  <div style="position:absolute;inset:0;display:flex;flex-direction:column;justify-content:space-between;padding:86px 112px 210px;">
    <div style="display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid var(--border);padding-bottom:16px;">
      <span style="font-family:var(--font-mono);font-size:18px;letter-spacing:0.22em;color:var(--accent);">CHAPTER · EDITION</span>
      <span style="font-family:var(--font-mono);font-size:18px;letter-spacing:0.18em;color:var(--muted);">00:00 — {dur:04.1f}S</span>
    </div>
    <div style="text-align:center;padding:24px 40px;">
      <div style="overflow:hidden;padding:6px 0;"><div id="chMain" style="font-family:var(--font-display);font-size:92px;font-weight:700;letter-spacing:0.12em;color:var(--ink);line-height:1.22;">{safe_title}</div></div>
      <div id="chRule" style="width:96px;height:1px;background:var(--accent);margin:26px auto 22px;transform-origin:center;"></div>
      <div style="overflow:hidden;"><div id="chSub" style="font-family:var(--font-sans);font-size:28px;letter-spacing:0.08em;color:var(--muted);">{cue0}</div></div>
    </div>
    <div style="height:1px;background:var(--border);opacity:0.65;"></div>
  </div>"""
        backdrop_js = """
    const main = document.getElementById('chMain');
    const sub = document.getElementById('chSub');
    const rule = document.getElementById('chRule');
    const r1 = OrdoMotion.easeOutExpo(OrdoMotion.seg(t, 0.05, 0.85));
    const r2 = OrdoMotion.easeOutCubic(OrdoMotion.seg(t, 0.30, 1.05));
    if (main) { main.style.transform = `translateY(${((1 - r1) * 96).toFixed(1)}px)`; main.style.opacity = r1.toFixed(3); }
    if (sub) { sub.style.transform = `translateY(${((1 - r2) * -48).toFixed(1)}px)`; sub.style.opacity = r2.toFixed(3); }
    if (rule) { rule.style.transform = `scaleX(${(0.15 + 0.85 * r1).toFixed(3)})`; }"""
    elif vmode == "quote_spotlight":
        backdrop_stage = f"""
  <div style="position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;padding:90px 180px 210px;text-align:center;">
    <div style="font-family:var(--font-display);font-size:150px;line-height:0.6;color:var(--accent);opacity:0.42;margin-bottom:24px;">“</div>
    <div id="quoteText" style="font-family:var(--font-display);font-size:66px;font-weight:700;line-height:1.42;letter-spacing:0.06em;color:var(--ink);max-width:1360px;">{cue0}</div>
    <div style="width:96px;height:3px;background:var(--accent);margin:36px auto 20px;"></div>
    <div style="font-family:var(--font-mono);font-size:24px;letter-spacing:0.14em;color:var(--muted);">{safe_title}</div>
  </div>"""
        backdrop_js = """
    const qt = document.getElementById('quoteText');
    if (qt) {
      const reveal = OrdoMotion.easeOutCubic(OrdoMotion.seg(t, 0.08, 1.0));
      qt.style.opacity = (0.25 + 0.75 * reveal).toFixed(3);
      qt.style.transform = `translateY(${((1 - reveal) * 16).toFixed(1)}px) scale(${(0.98 + 0.04 * p).toFixed(4)})`;
    }"""
    else:  # anatomy_exploded
        backdrop_stage = f"""
  <svg id="explodedSvg" viewBox="0 0 1920 920" style="position:absolute;inset:0;width:100%;height:100%;">
    <g id="expWorld">
      <g id="layer0"><polygon points="680,290 1020,190 1360,290 1020,390" fill="var(--surface)" stroke="var(--accent)" stroke-width="3.5" /><line x1="1260" y1="260" x2="1480" y2="260" stroke="var(--accent)" stroke-width="2" /><text x="1500" y="268" fill="var(--ink)" font-size="26" font-weight="700">表层体验</text></g>
      <g id="layer1"><polygon points="680,450 1020,350 1360,450 1020,550" fill="var(--surface)" stroke="var(--ink)" stroke-width="3" /><line x1="1260" y1="420" x2="1480" y2="420" stroke="var(--muted)" stroke-width="2" /><text x="1500" y="428" fill="var(--ink)" font-size="26" font-weight="700">核心机制</text></g>
      <g id="layer2"><polygon points="680,610 1020,510 1360,610 1020,710" fill="var(--surface)" stroke="var(--border)" stroke-width="3" /><line x1="1260" y1="580" x2="1480" y2="580" stroke="var(--muted)" stroke-width="2" /><text x="1500" y="588" fill="var(--muted)" font-size="26" font-weight="700">底层底座</text></g>
    </g>
  </svg>"""
        backdrop_js = """
    const spread = OrdoMotion.easeOutCubic(OrdoMotion.seg(p, 0.05, 0.45));
    const offsets = [-46 * spread, 0, 46 * spread];
    const activeIdx = Math.min(2, Math.floor(p * 3));
    for (let k = 0; k < 3; k++) {
      const ly = document.getElementById('layer' + k);
      if (!ly) continue;
      ly.style.transform = `translateY(${offsets[k].toFixed(1)}px)`;
      ly.style.opacity = k === activeIdx ? '1' : '0.58';
    }"""

    cue_sections = []
    for c in cues:
        i = c["index"]
        short = html.escape(str(c.get("text") or c.get("full_text") or ""))
        cue_sections.append(
            f"""<!-- @ordo-cue-start:{i} -->
<section data-ordo-cue="{i}" class="ordo-cue">
  <div id="cueHud{i}" style="position:absolute;top:52px;left:72px;right:72px;display:flex;align-items:center;justify-content:space-between;pointer-events:none;">
    <span style="font-family:var(--font-mono);font-size:20px;letter-spacing:0.12em;color:var(--accent);opacity:0.88;">{i + 1:02d} / {cue_count:02d}</span>
    <span style="font-family:var(--font-sans);font-size:22px;font-weight:600;color:var(--muted);max-width:920px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">{short if vmode != "quote_spotlight" else safe_intent[:36]}</span>
  </div>
</section>
<script>
(() => {{
  OrdoMotion.registerCue({i}, (localT, cueDur, el) => {{
    const hud = el && el.querySelector('#cueHud{i}');
    if (!hud) return;
    const enter = OrdoMotion.easeOutCubic(OrdoMotion.seg(localT, 0, 0.4));
    hud.style.opacity = enter.toFixed(3);
    hud.style.transform = `translateY(${{((1 - enter) * 10).toFixed(1)}}px)`;
  }});
}})();
</script>
<!-- @ordo-cue-end:{i} -->"""
        )

    cues_html = "\n".join(cue_sections)
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=1920, height=1080, initial-scale=1.0" />
</head>
<body>
<!-- @ordo-backdrop-start -->
<style data-ordo-scope="backdrop">
  body {{ background: linear-gradient(135deg, var(--bg) 0%, var(--bg-2) 55%, var(--bg-3) 100%); color: var(--ink); font-family: var(--font-sans); }}
</style>
<div id="ordo-backdrop" class="ordo-backdrop">{backdrop_stage}</div>
<script>
(() => {{
  if (!Array.isArray(window.__ORDO_SUBTITLES__) || !window.__ORDO_SUBTITLES__.length) {{
    window.__ORDO_SUBTITLES__ = {subs_json};
  }}
  OrdoMotion.registerSfx((duration) => [
    {{ at: 0.15, type: 'whoosh', gain: 0.34 }},
    {{ at: Math.min(duration - 0.5, duration * 0.5), type: 'click', gain: 0.38 }},
    {{ at: Math.min(duration - 0.4, duration * 0.8), type: 'reveal', gain: 0.38 }},
  ]);
  OrdoMotion.registerBackdrop((t, duration) => {{
    const p = OrdoMotion.clamp01(t / Math.max(0.1, duration));
    {backdrop_js}
  }});
}})();
</script>
<!-- @ordo-backdrop-end -->

{cues_html}
</body>
</html>"""
