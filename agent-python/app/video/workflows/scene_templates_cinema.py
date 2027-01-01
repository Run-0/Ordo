from __future__ import annotations

import html
from typing import Any


CINEMA_EXTENDED_MODES: frozenset[str] = frozenset(
    {
        "poetic_atmosphere",
        "comic_storyboard",
        "mindmap_canvas",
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
    elif vmode == "comic_storyboard":
        backdrop_stage = f"""
  <svg id="comicSvg" viewBox="0 0 1920 920" style="position:absolute;inset:0;width:100%;height:100%;">
    <g id="comicWorld">
      <g id="panel0"><rect x="110" y="130" width="520" height="620" rx="14" fill="var(--surface)" stroke="var(--accent)" stroke-width="3.5" /><circle cx="370" cy="360" r="110" fill="none" stroke="var(--ink)" stroke-width="3" opacity="0.65" /><path d="M210 560 Q370 460 530 560" fill="none" stroke="var(--accent)" stroke-width="4" /><text x="148" y="190" fill="var(--accent)" font-size="24" font-family="var(--font-mono)" font-weight="700">01 · 起势</text></g>
      <g id="panel1"><rect x="680" y="130" width="560" height="620" rx="14" fill="var(--surface)" stroke="var(--border)" stroke-width="3.5" /><polygon points="960,260 1090,480 830,480" fill="none" stroke="var(--ink)" stroke-width="3.5" opacity="0.8" /><line x1="760" y1="570" x2="1160" y2="570" stroke="var(--accent)" stroke-width="4" /><text x="718" y="190" fill="var(--muted)" font-size="24" font-family="var(--font-mono)" font-weight="700">02 · 冲突</text></g>
      <g id="panel2"><rect x="1290" y="130" width="520" height="620" rx="14" fill="var(--surface)" stroke="var(--border)" stroke-width="3.5" /><rect x="1440" y="290" width="220" height="220" rx="22" fill="none" stroke="var(--accent)" stroke-width="4" /><circle cx="1550" cy="400" r="44" fill="var(--accent)" opacity="0.85" /><text x="1328" y="190" fill="var(--muted)" font-size="24" font-family="var(--font-mono)" font-weight="700">03 · 转折</text></g>
    </g>
  </svg>"""
        backdrop_js = """
    const activePanel = Math.min(2, Math.floor(p * 3));
    for (let k = 0; k < 3; k++) {
      const el = document.getElementById('panel' + k);
      if (!el) continue;
      el.style.opacity = k === activePanel ? '1' : '0.42';
      el.style.transformOrigin = 'center center';
      el.style.transform = k === activePanel ? 'translateY(-10px) scale(1.02)' : 'scale(0.985)';
    }"""
    elif vmode == "mindmap_canvas":
        backdrop_stage = f"""
  <svg id="mindSvg" viewBox="0 0 1920 920" style="position:absolute;inset:0;width:100%;height:100%;">
    <g id="mindWorld">
      <path id="b0" d="M 960 460 C 760 460 660 280 440 260" fill="none" stroke="var(--accent)" stroke-width="5" />
      <path id="b1" d="M 960 460 C 1160 460 1260 280 1480 260" fill="none" stroke="var(--ink)" stroke-width="4" opacity="0.7" />
      <path id="b2" d="M 960 460 C 760 460 660 640 440 660" fill="none" stroke="var(--ink)" stroke-width="4" opacity="0.7" />
      <path id="b3" d="M 960 460 C 1160 460 1260 640 1480 660" fill="none" stroke="var(--accent)" stroke-width="5" />
      <circle cx="960" cy="460" r="108" fill="var(--surface)" stroke="var(--accent)" stroke-width="4" />
      <text x="960" y="470" text-anchor="middle" fill="var(--ink)" font-size="30" font-weight="800">{safe_title[:10]}</text>
      <g id="mn0"><circle cx="420" cy="260" r="56" fill="var(--surface)" stroke="var(--accent)" stroke-width="3" /><text x="420" y="268" text-anchor="middle" fill="var(--ink)" font-size="22" font-weight="700">维度一</text></g>
      <g id="mn1"><circle cx="1500" cy="260" r="56" fill="var(--surface)" stroke="var(--border)" stroke-width="3" /><text x="1500" y="268" text-anchor="middle" fill="var(--ink)" font-size="22" font-weight="700">维度二</text></g>
      <g id="mn2"><circle cx="420" cy="660" r="56" fill="var(--surface)" stroke="var(--border)" stroke-width="3" /><text x="420" y="668" text-anchor="middle" fill="var(--ink)" font-size="22" font-weight="700">维度三</text></g>
      <g id="mn3"><circle cx="1500" cy="660" r="56" fill="var(--surface)" stroke="var(--accent)" stroke-width="3" /><text x="1500" y="668" text-anchor="middle" fill="var(--ink)" font-size="22" font-weight="700">维度四</text></g>
    </g>
  </svg>"""
        backdrop_js = """
    for (let k = 0; k < 4; k++) {
      const br = document.getElementById('b' + k);
      if (br && OrdoMotion.drawStroke) OrdoMotion.drawStroke(br, OrdoMotion.seg(p, k * 0.14, k * 0.14 + 0.34));
    }
    const mw = document.getElementById('mindWorld');
    if (mw) OrdoMotion.camera(mw, { zoom: 1.0 + 0.06 * Math.sin(p * Math.PI), x: Math.sin(p * Math.PI * 2) * 32, y: 0 });"""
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
