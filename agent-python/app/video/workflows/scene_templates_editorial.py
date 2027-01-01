from __future__ import annotations

import html
from typing import Any


EDITORIAL_EXTENDED_MODES: frozenset[str] = frozenset(
    {
        "editorial_spread",
        "archival_dossier",
        "spatial_map_trace",
        "strategy_matrix",
        "precision_blueprint",
        "radial_data_sculpt",
    }
)


def render_editorial_recipe_template(
    *,
    vmode: str,
    cues: list[dict[str, Any]],
    title: str,
    visual_intent: str,
    dur: float,
    subs_json: str,
) -> str:
    """Deterministic isolated-cue HTML templates for the 6 high-craft editorial/analytical shot recipes."""
    safe_title = html.escape(title or "核心主题")
    safe_intent = html.escape(visual_intent or "")
    cue0 = html.escape(str(cues[0].get("text") or cues[0].get("full_text") or safe_title) if cues else safe_title)
    cue1 = html.escape(str(cues[1].get("text") or cues[1].get("full_text") or safe_intent) if len(cues) > 1 else safe_intent)
    cue_count = max(1, len(cues))

    if vmode == "editorial_spread":
        backdrop_stage = f"""
  <div id="spreadGrid" style="position:absolute;inset:84px 104px 206px;display:grid;grid-template-columns:340px 1fr;border-top:1px solid var(--ink);border-bottom:1px solid var(--border);">
    <div style="border-right:1px solid var(--border);padding:34px 36px 24px 0;display:flex;flex-direction:column;justify-content:space-between;">
      <div>
        <div style="font-family:var(--font-mono);font-size:17px;letter-spacing:0.22em;color:var(--accent);">ISSUE · 01</div>
        <div id="spreadNum" style="font-family:var(--font-display);font-size:138px;line-height:0.95;font-weight:700;color:var(--ink);margin-top:18px;">01</div>
      </div>
      <div style="border-top:1px solid var(--border);padding-top:16px;font-family:var(--font-mono);font-size:16px;color:var(--muted);letter-spacing:0.12em;">EDITORIAL BRIEF</div>
    </div>
    <div style="padding:36px 12px 24px 56px;display:flex;flex-direction:column;justify-content:space-between;">
      <div>
        <div id="spreadTitle" style="font-family:var(--font-display);font-size:70px;font-weight:700;line-height:1.22;color:var(--ink);max-width:1160px;">{safe_title}</div>
        <div id="spreadAccent" style="width:140px;height:3px;background:var(--accent);margin:28px 0;transform-origin:left;"></div>
        <div style="font-family:var(--font-sans);font-size:30px;line-height:1.55;color:var(--muted);max-width:1040px;">{cue0}</div>
      </div>
      <div style="display:flex;gap:48px;border-top:1px solid var(--border);padding-top:18px;font-family:var(--font-mono);font-size:18px;color:var(--muted);">
        <span>FOCUS · <strong style="color:var(--ink);">HIGH CONTRAST</strong></span>
        <span>GRID · <strong style="color:var(--accent);">1PX HAIRLINE</strong></span>
      </div>
    </div>
  </div>"""
        backdrop_js = """
    const tEl = document.getElementById('spreadTitle');
    const bar = document.getElementById('spreadAccent');
    const num = document.getElementById('spreadNum');
    const r = OrdoMotion.easeOutCubic(OrdoMotion.seg(t, 0.05, 0.85));
    if (tEl) { tEl.style.opacity = r.toFixed(3); tEl.style.transform = `translateY(${((1 - r) * 22).toFixed(1)}px)`; }
    if (bar) { bar.style.transform = `scaleX(${(0.1 + 0.9 * r).toFixed(3)})`; }
    if (num) { num.style.opacity = (0.35 + 0.65 * r).toFixed(3); }"""
    elif vmode == "archival_dossier":
        backdrop_stage = f"""
  <div id="dossierWrap" style="position:absolute;inset:0;display:flex;align-items:center;justify-content:center;padding:74px 120px 196px;">
    <svg id="dossierSvg" viewBox="0 0 1560 760" style="width:100%;height:100%;overflow:visible;">
      <g id="docSheet" transform="rotate(-1.6 780 380)">
        <rect x="170" y="54" width="1220" height="640" fill="var(--surface)" stroke="var(--border)" stroke-width="1.5" />
        <line x1="230" y1="142" x2="1330" y2="142" stroke="var(--ink)" stroke-width="1.5" />
        <text x="230" y="114" fill="var(--accent)" font-family="var(--font-mono)" font-size="22" letter-spacing="4">ARCHIVE FILE // EXHIBIT A</text>
        <text x="1330" y="114" text-anchor="end" fill="var(--muted)" font-family="var(--font-mono)" font-size="20">VERIFIED RECORD</text>
        <text x="230" y="236" fill="var(--ink)" font-family="var(--font-display)" font-size="52" font-weight="700">{safe_title[:24]}</text>
        <rect id="dossierMark" x="224" y="302" width="1060" height="58" fill="var(--accent)" opacity="0.26" />
        <text x="236" y="344" fill="var(--ink)" font-family="var(--font-sans)" font-size="34" font-weight="700">{cue0[:30]}</text>
        <text x="236" y="438" fill="var(--muted)" font-family="var(--font-sans)" font-size="28">{cue1[:36] or safe_intent[:36]}</text>
        <ellipse id="dossierRing" cx="560" cy="332" rx="340" ry="52" fill="none" stroke="var(--accent)" stroke-width="3" />
      </g>
    </svg>
  </div>"""
        backdrop_js = """
    const sheet = document.getElementById('docSheet');
    const mark = document.getElementById('dossierMark');
    const ring = document.getElementById('dossierRing');
    if (sheet) OrdoMotion.camera(sheet, { zoom: 1.0 + p * 0.065, x: -p * 18, y: -p * 8, rotate: -1.6 + p * 0.8 });
    if (mark && OrdoMotion.highlightSweep) OrdoMotion.highlightSweep(mark, OrdoMotion.seg(p, 0.08, 0.48));
    if (ring && OrdoMotion.drawStroke) OrdoMotion.drawStroke(ring, OrdoMotion.seg(p, 0.28, 0.72));"""
    elif vmode == "spatial_map_trace":
        backdrop_stage = f"""
  <canvas id="contourCanvas" width="1920" height="1080" style="position:absolute;inset:0;width:100%;height:100%;"></canvas>
  <svg id="mapSvg" viewBox="0 0 1920 920" style="position:absolute;inset:0;width:100%;height:100%;">
    <g id="mapWorld">
      <path id="routePath" d="M 320 620 C 610 560 760 280 1040 350 C 1260 405 1380 260 1580 240" fill="none" stroke="var(--accent)" stroke-width="4" stroke-dasharray="12 10" />
      <circle cx="320" cy="620" r="10" fill="var(--ink)" /><text x="342" y="628" fill="var(--ink)" font-family="var(--font-mono)" font-size="22">ORIGIN · 01</text>
      <circle cx="1040" cy="350" r="12" fill="var(--accent)" /><text x="1064" y="342" fill="var(--ink)" font-family="var(--font-mono)" font-size="24" font-weight="700">{safe_title[:14]}</text>
      <circle id="destDot" cx="1580" cy="240" r="14" fill="var(--accent)" /><circle id="destPulse" cx="1580" cy="240" r="34" fill="none" stroke="var(--accent)" stroke-width="2" opacity="0.6" />
      <text x="1550" y="200" text-anchor="end" fill="var(--muted)" font-family="var(--font-mono)" font-size="20">TARGET · 03</text>
    </g>
  </svg>"""
        backdrop_js = """
    const cv = document.getElementById('contourCanvas');
    if (cv) {
      const ctx = cv.getContext('2d');
      ctx.clearRect(0, 0, cv.width, cv.height);
      if (OrdoMotion.drawContourLines) {
        OrdoMotion.drawContourLines(ctx, { t, rings: 12, cx: cv.width * 0.54, cy: cv.height * 0.45, opacity: 0.24 });
      }
    }
    const path = document.getElementById('routePath');
    if (path && OrdoMotion.drawStroke) OrdoMotion.drawStroke(path, OrdoMotion.seg(p, 0.05, 0.85));
    const pulse = document.getElementById('destPulse');
    if (pulse) {
      pulse.setAttribute('r', (22 + 26 * ((t * 0.8) % 1)).toFixed(1));
      pulse.setAttribute('opacity', (0.75 * (1 - ((t * 0.8) % 1))).toFixed(3));
    }"""
    elif vmode == "strategy_matrix":
        backdrop_stage = f"""
  <svg id="matrixSvg" viewBox="0 0 1920 920" style="position:absolute;inset:0;width:100%;height:100%;">
    <g id="matrixWorld">
      <line x1="260" y1="460" x2="1660" y2="460" stroke="var(--border)" stroke-width="1.5" />
      <line x1="960" y1="120" x2="960" y2="790" stroke="var(--border)" stroke-width="1.5" />
      <text x="1660" y="440" text-anchor="end" fill="var(--muted)" font-family="var(--font-mono)" font-size="20">EFFICIENCY →</text>
      <text x="980" y="142" fill="var(--muted)" font-family="var(--font-mono)" font-size="20">↑ LEVERAGE</text>
      <rect x="960" y="120" width="700" height="340" fill="var(--accent)" opacity="0.06" />
      <path id="leapCurve" d="M 540 650 Q 900 520 1360 250" fill="none" stroke="var(--accent)" stroke-width="3.5" />
      <circle cx="540" cy="650" r="14" fill="var(--muted)" /><text x="540" y="698" text-anchor="middle" fill="var(--muted)" font-size="24">旧范式基准</text>
      <circle id="leapHead" cx="540" cy="650" r="18" fill="var(--accent)" />
      <text x="1360" y="210" text-anchor="middle" fill="var(--ink)" font-size="30" font-weight="700">{safe_title[:14]}</text>
    </g>
  </svg>"""
        backdrop_js = """
    const curve = document.getElementById('leapCurve');
    const head = document.getElementById('leapHead');
    const u = OrdoMotion.easeOutCubic(OrdoMotion.seg(p, 0.10, 0.82));
    if (curve && OrdoMotion.drawStroke) OrdoMotion.drawStroke(curve, u);
    if (head) {
      const inv = 1 - u;
      const x = inv * inv * 540 + 2 * inv * u * 900 + u * u * 1360;
      const y = inv * inv * 650 + 2 * inv * u * 520 + u * u * 250;
      head.setAttribute('cx', x.toFixed(1));
      head.setAttribute('cy', y.toFixed(1));
    }"""
    elif vmode == "precision_blueprint":
        backdrop_stage = f"""
  <svg id="bpSvg" viewBox="0 0 1920 920" style="position:absolute;inset:0;width:100%;height:100%;">
    <g id="bpWorld">
      <line x1="220" y1="450" x2="1700" y2="450" stroke="var(--grid)" stroke-width="1" />
      <line x1="960" y1="100" x2="960" y2="800" stroke="var(--grid)" stroke-width="1" />
      <circle id="bpOuter" cx="960" cy="450" r="270" fill="none" stroke="var(--ink)" stroke-width="1.6" stroke-dasharray="10 6" />
      <circle id="bpMid" cx="960" cy="450" r="196" fill="none" stroke="var(--accent)" stroke-width="2.5" />
      <circle cx="960" cy="450" r="92" fill="none" stroke="var(--border)" stroke-width="1.5" />
      <line x1="690" y1="760" x2="1230" y2="760" stroke="var(--accent)" stroke-width="1.4" />
      <text x="960" y="746" text-anchor="middle" fill="var(--accent)" font-family="var(--font-mono)" font-size="20">Ø 540.0 MM · TOLERANCE ±0.02</text>
      <text x="960" y="460" text-anchor="middle" fill="var(--ink)" font-family="var(--font-display)" font-size="34" font-weight="700">{safe_title[:12]}</text>
    </g>
  </svg>"""
        backdrop_js = """
    const outer = document.getElementById('bpOuter');
    const mid = document.getElementById('bpMid');
    if (outer) outer.setAttribute('transform', `rotate(${(t * 7).toFixed(2)} 960 450)`);
    if (mid && OrdoMotion.drawStroke) OrdoMotion.drawStroke(mid, OrdoMotion.seg(p, 0.04, 0.65));"""
    else:  # radial_data_sculpt
        backdrop_stage = f"""
  <canvas id="sculptCanvas" width="1920" height="1080" style="position:absolute;inset:0;width:100%;height:100%;"></canvas>
  <div style="position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;padding-bottom:150px;pointer-events:none;">
    <div id="sculptVal" style="font-family:var(--font-mono);font-size:108px;font-weight:700;color:var(--ink);letter-spacing:0.04em;">00%</div>
    <div style="font-family:var(--font-sans);font-size:26px;color:var(--muted);margin-top:8px;">{safe_title}</div>
  </div>"""
        backdrop_js = """
    const cv = document.getElementById('sculptCanvas');
    if (cv) {
      const ctx = cv.getContext('2d');
      ctx.clearRect(0, 0, cv.width, cv.height);
      const cx = cv.width * 0.5;
      const cy = cv.height * 0.43;
      const accent = OrdoMotion.style?.accent || '#C9A96E';
      for (let k = 0; k < 5; k++) {
        const rad = 165 + k * 44;
        const sweep = Math.PI * (0.45 + 1.35 * OrdoMotion.easeOutCubic(OrdoMotion.seg(p, k * 0.07, 0.72 + k * 0.05)));
        ctx.save();
        ctx.beginPath();
        ctx.strokeStyle = k === 2 ? accent : 'rgba(148,163,184,0.28)';
        ctx.lineWidth = k === 2 ? 4 : 1.5;
        ctx.arc(cx, cy, rad, -Math.PI * 0.5 + t * 0.12 * (k % 2 ? 1 : -1), -Math.PI * 0.5 + sweep + t * 0.12 * (k % 2 ? 1 : -1));
        ctx.stroke();
        ctx.restore();
      }
    }
    const sv = document.getElementById('sculptVal');
    if (sv && OrdoMotion.countTo) sv.textContent = `${Math.round(OrdoMotion.countTo(0, 94, OrdoMotion.seg(p, 0.05, 0.78)))}%`;"""

    cue_sections = []
    for c in cues:
        i = c["index"]
        short = html.escape(str(c.get("text") or c.get("full_text") or ""))
        cue_sections.append(
            f"""<!-- @ordo-cue-start:{i} -->
<section data-ordo-cue="{i}" class="ordo-cue">
  <div id="edHud{i}" style="position:absolute;top:44px;left:72px;right:72px;display:flex;align-items:center;justify-content:space-between;pointer-events:none;">
    <span style="font-family:var(--font-mono);font-size:18px;letter-spacing:0.16em;color:var(--accent);">{i + 1:02d} / {cue_count:02d}</span>
    <span style="font-family:var(--font-sans);font-size:20px;font-weight:500;color:var(--muted);max-width:900px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">{short}</span>
  </div>
</section>
<script>
(() => {{
  OrdoMotion.registerCue({i}, (localT, cueDur, el) => {{
    const hud = el && el.querySelector('#edHud{i}');
    if (!hud) return;
    const enter = OrdoMotion.easeOutCubic(OrdoMotion.seg(localT, 0, 0.38));
    hud.style.opacity = enter.toFixed(3);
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
    {{ at: 0.14, type: 'whoosh', gain: 0.32 }},
    {{ at: Math.min(duration - 0.45, duration * 0.52), type: 'click', gain: 0.36 }},
    {{ at: Math.min(duration - 0.35, duration * 0.84), type: 'reveal', gain: 0.36 }},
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
