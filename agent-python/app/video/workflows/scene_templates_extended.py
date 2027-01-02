from __future__ import annotations

from typing import Any

from app.video.workflows.scene_templates_common import _html_escape, _smart_clip_text

EXTENDED_RECIPE_MODES: frozenset[str] = frozenset({
    "architecture_flow",
    "geometry_proof",
    "timeline_journey",
    "code_terminal",
    "ui_mockup",
})


def render_extended_recipe_template(
    *,
    vmode: str,
    cues: list[dict[str, Any]],
    title: str,
    visual_intent: str,
    dur: float,
    subs_json: str,
) -> str:
    """Compact deterministic fallback for the 5 extended Shot Recipe Cards using the same isolated-cue protocol."""
    recipe_meta = {
        "architecture_flow": ("ARCHITECTURE FLOW", "系统拓扑与数据流"),
        "geometry_proof": ("GEOMETRY & COORDINATE", "几何与坐标推演"),
        "timeline_journey": ("TIMELINE JOURNEY", "时间长河演进"),
        "code_terminal": ("CODE & TERMINAL", "代码与终端演示"),
        "ui_mockup": ("UI INTERACTION", "产品界面微演示"),
    }
    kicker, badge_txt = recipe_meta.get(vmode, ("SHOT RECIPE", vmode))

    if vmode == "architecture_flow":
        backdrop_stage = """
  <svg id="recipeSvg" viewBox="0 0 1920 920" style="position:absolute;inset:0;width:1920px;height:920px;">
    <g id="archWorld">
      <path id="edge1" d="M 390 470 C 520 470 540 350 670 350" fill="none" stroke="var(--border)" stroke-width="5" />
      <path id="edge2" d="M 390 470 C 520 470 540 590 670 590" fill="none" stroke="var(--border)" stroke-width="5" />
      <path id="edge3" d="M 970 350 C 1100 350 1120 470 1250 470" fill="none" stroke="var(--border)" stroke-width="5" />
      <path id="edge4" d="M 970 590 C 1100 590 1120 470 1250 470" fill="none" stroke="var(--border)" stroke-width="5" />
      <path id="edge5" d="M 1550 470 L 1710 470" fill="none" stroke="var(--accent)" stroke-width="5" stroke-dasharray="12 10" />
      <g id="node0"><rect x="130" y="405" width="260" height="130" rx="18" fill="var(--surface)" stroke="var(--accent)" stroke-width="3" /><text x="260" y="462" text-anchor="middle" fill="var(--ink)" font-size="26" font-weight="800">输入入口</text><text x="260" y="500" text-anchor="middle" fill="var(--muted)" font-size="18">INBOUND</text></g>
      <g id="node1"><rect x="670" y="285" width="300" height="130" rx="18" fill="var(--surface)" stroke="var(--border)" stroke-width="3" /><text x="820" y="342" text-anchor="middle" fill="var(--ink)" font-size="26" font-weight="800">规则与路由引擎</text><text x="820" y="380" text-anchor="middle" fill="var(--muted)" font-size="18">ORCHESTRATOR</text></g>
      <g id="node2"><rect x="670" y="525" width="300" height="130" rx="18" fill="var(--surface)" stroke="var(--border)" stroke-width="3" /><text x="820" y="582" text-anchor="middle" fill="var(--ink)" font-size="26" font-weight="800">并行执行节点</text><text x="820" y="620" text-anchor="middle" fill="var(--muted)" font-size="18">WORKER POOL</text></g>
      <g id="node3"><rect x="1250" y="405" width="300" height="130" rx="18" fill="var(--surface)" stroke="var(--ok)" stroke-width="3" /><text x="1400" y="462" text-anchor="middle" fill="var(--ink)" font-size="26" font-weight="800">状态汇聚输出</text><text x="1400" y="500" text-anchor="middle" fill="var(--ok)" font-size="18">VERIFIED OUTPUT</text></g>
      <circle id="pkt1" cx="390" cy="470" r="11" fill="var(--accent)" />
      <circle id="pkt2" cx="390" cy="470" r="11" fill="var(--warn)" />
      <circle id="pkt3" cx="970" cy="350" r="11" fill="var(--ok)" />
    </g>
  </svg>"""
        backdrop_js = """
    const world = document.getElementById('archWorld');
    if (world) OrdoMotion.camera(world, { zoom: 1 + 0.04 * Math.sin(p * Math.PI), x: (0.5 - p) * 24, y: 0 });
    const moveOn = (id, x1, y1, x2, y2, phase) => {
      const c = document.getElementById(id);
      if (!c) return;
      const u = (t * 0.48 + phase) % 1;
      c.setAttribute('cx', OrdoMotion.lerp(x1, x2, u).toFixed(1));
      c.setAttribute('cy', OrdoMotion.lerp(y1, y2, u).toFixed(1));
    };
    moveOn('pkt1', 390, 470, 670, 350, 0.0);
    moveOn('pkt2', 390, 470, 670, 590, 0.35);
    moveOn('pkt3', 970, 350, 1250, 470, 0.65);"""
    elif vmode == "geometry_proof":
        backdrop_stage = """
  <svg id="recipeSvg" viewBox="0 0 1920 920" style="position:absolute;inset:0;width:1920px;height:920px;">
    <g id="geoWorld">
      <line x1="220" y1="680" x2="1680" y2="680" stroke="var(--border)" stroke-width="3" />
      <line x1="340" y1="210" x2="340" y2="740" stroke="var(--border)" stroke-width="3" />
      <path id="areaFill" d="M 340 680 Q 760 650 1040 430 T 1600 250 L 1600 680 Z" fill="var(--accent-soft)" opacity="0.5" />
      <path id="curveMain" d="M 340 680 Q 760 650 1040 430 T 1600 250" fill="none" stroke="var(--accent)" stroke-width="6" stroke-linecap="round" />
      <line id="tangentLine" x1="760" y1="590" x2="1320" y2="310" stroke="var(--warn)" stroke-width="3" stroke-dasharray="10 8" />
      <circle id="pivotDot" cx="1040" cy="430" r="14" fill="var(--ok)" stroke="var(--ink)" stroke-width="3" />
    </g>
  </svg>"""
        backdrop_js = """
    const curve = document.getElementById('curveMain');
    if (curve) OrdoMotion.drawStroke(curve, OrdoMotion.easeOutCubic(Math.min(1, p * 1.45)));
    const dot = document.getElementById('pivotDot');
    if (dot && curve && typeof curve.getTotalLength === 'function') {
      const len = curve.getTotalLength();
      const pt = curve.getPointAtLength(len * OrdoMotion.easeInOutCubic(p));
      dot.setAttribute('cx', pt.x.toFixed(1));
      dot.setAttribute('cy', pt.y.toFixed(1));
    }"""
    elif vmode == "timeline_journey":
        backdrop_stage = """
  <svg id="recipeSvg" viewBox="0 0 1920 920" style="position:absolute;inset:0;width:1920px;height:920px;">
    <g id="tlWorld">
      <line x1="160" y1="490" x2="1760" y2="490" stroke="var(--border)" stroke-width="6" stroke-linecap="round" />
      <line id="tlActive" x1="160" y1="490" x2="1760" y2="490" stroke="var(--accent)" stroke-width="6" stroke-linecap="round" />
      <circle cx="280" cy="490" r="18" fill="var(--surface)" stroke="var(--accent)" stroke-width="5" />
      <circle cx="720" cy="490" r="18" fill="var(--surface)" stroke="var(--accent)" stroke-width="5" />
      <circle cx="1180" cy="490" r="18" fill="var(--surface)" stroke="var(--accent)" stroke-width="5" />
      <circle cx="1620" cy="490" r="18" fill="var(--surface)" stroke="var(--ok)" stroke-width="5" />
      <text x="280" y="555" text-anchor="middle" fill="var(--dim)" font-size="22" font-weight="700">阶段 01</text>
      <text x="720" y="555" text-anchor="middle" fill="var(--dim)" font-size="22" font-weight="700">阶段 02</text>
      <text x="1180" y="555" text-anchor="middle" fill="var(--dim)" font-size="22" font-weight="700">阶段 03</text>
      <text x="1620" y="555" text-anchor="middle" fill="var(--ok)" font-size="22" font-weight="700">跃迁节点</text>
      <circle id="tlCursor" cx="280" cy="490" r="10" fill="var(--warn)" />
    </g>
  </svg>"""
        backdrop_js = """
    const tl = document.getElementById('tlActive');
    if (tl) OrdoMotion.drawStroke(tl, p);
    const cur = document.getElementById('tlCursor');
    if (cur) cur.setAttribute('cx', OrdoMotion.lerp(160, 1760, p).toFixed(1));"""
    elif vmode == "code_terminal":
        c0 = _html_escape(_smart_clip_text(cues[0]["full_text"] if len(cues) > 0 else title, 22, fallback=title))
        c1 = _html_escape(_smart_clip_text(cues[1]["full_text"] if len(cues) > 1 else "validateInput(payload)", 22, fallback="validateInput(payload)"))
        c2 = _html_escape(_smart_clip_text(cues[2]["full_text"] if len(cues) > 2 else "runPipeline(config)", 22, fallback="runPipeline(config)"))
        c3 = _html_escape(_smart_clip_text(cues[3]["full_text"] if len(cues) > 3 else "verifyOutput() // OK", 22, fallback="verifyOutput() // OK"))
        backdrop_stage = f"""
  <svg id="recipeSvg" viewBox="0 0 1920 920" style="position:absolute;inset:0;width:1920px;height:920px;">
    <rect x="180" y="210" width="1560" height="510" rx="22" fill="var(--surface)" stroke="var(--border)" stroke-width="3" />
    <rect x="180" y="210" width="1560" height="56" rx="22" fill="var(--accent-soft)" />
    <circle cx="226" cy="238" r="9" fill="var(--danger)" />
    <circle cx="256" cy="238" r="9" fill="var(--warn)" />
    <circle cx="286" cy="238" r="9" fill="var(--ok)" />
    <text x="330" y="246" fill="var(--muted)" font-size="20" font-family="monospace">ordo-pipeline.spec.ts</text>
    <rect id="activeCodeRow" x="210" y="305" width="1500" height="56" rx="10" fill="var(--accent-soft)" />
    <text x="236" y="343" fill="var(--dim)" font-size="26" font-family="monospace">01</text>
    <text x="304" y="343" fill="var(--ink)" font-size="28" font-family="monospace">const step1 = "{c0}";</text>
    <text x="236" y="419" fill="var(--dim)" font-size="26" font-family="monospace">02</text>
    <text x="304" y="419" fill="var(--ink)" font-size="28" font-family="monospace">const step2 = "{c1}";</text>
    <text x="236" y="495" fill="var(--dim)" font-size="26" font-family="monospace">03</text>
    <text x="304" y="495" fill="var(--accent)" font-size="28" font-family="monospace">await execute("{c2}");</text>
    <text x="236" y="571" fill="var(--dim)" font-size="26" font-family="monospace">04</text>
    <text x="304" y="571" fill="var(--ok)" font-size="28" font-family="monospace">// RESULT: {c3}</text>
    <rect x="210" y="636" width="1500" height="52" rx="10" fill="rgba(16,185,129,0.12)" stroke="var(--ok)" stroke-width="1.5" />
    <text id="termStatus" x="236" y="670" fill="var(--ok)" font-size="22" font-family="monospace">PASS · 0 errors · deterministic build</text>
  </svg>"""
        backdrop_js = """
    const row = document.getElementById('activeCodeRow');
    if (row) {
      const step = Math.min(3, Math.floor(p * 4));
      row.setAttribute('y', String(305 + step * 76));
    }"""
    else:  # ui_mockup
        u0 = _html_escape(_smart_clip_text(cues[0]["full_text"] if len(cues) > 0 else title, 16, fallback=title))
        u1 = _html_escape(_smart_clip_text(cues[1]["full_text"] if len(cues) > 1 else "执行核心操作", 18, fallback="执行核心操作"))
        backdrop_stage = f"""
  <svg id="recipeSvg" viewBox="0 0 1920 920" style="position:absolute;inset:0;width:1920px;height:920px;">
    <rect x="200" y="200" width="1520" height="530" rx="24" fill="var(--surface)" stroke="var(--border)" stroke-width="3" />
    <line x1="200" y1="268" x2="1720" y2="268" stroke="var(--border)" stroke-width="2" />
    <circle cx="244" cy="234" r="8" fill="var(--danger)" />
    <circle cx="272" cy="234" r="8" fill="var(--warn)" />
    <circle cx="300" cy="234" r="8" fill="var(--ok)" />
    <text x="342" y="242" fill="var(--muted)" font-size="20" font-family="monospace">workspace / interactive-demo</text>
    <rect x="250" y="310" width="420" height="360" rx="16" fill="var(--bg-2)" stroke="var(--border)" stroke-width="2" />
    <text x="284" y="362" fill="var(--muted)" font-size="22" font-weight="700">操作导航</text>
    <rect x="284" y="392" width="352" height="58" rx="12" fill="var(--accent-soft)" stroke="var(--accent)" stroke-width="2" />
    <text x="308" y="429" fill="var(--ink)" font-size="22" font-weight="700">{u0}</text>
    <rect x="284" y="472" width="352" height="58" rx="12" fill="var(--surface)" stroke="var(--border)" stroke-width="1.5" />
    <text x="308" y="509" fill="var(--muted)" font-size="22">实时状态检查</text>
    <rect x="710" y="310" width="960" height="360" rx="16" fill="var(--bg-2)" stroke="var(--accent)" stroke-width="2" />
    <text x="752" y="366" fill="var(--ink)" font-size="30" font-weight="800">{u1}</text>
    <rect x="752" y="408" width="876" height="20" rx="10" fill="rgba(148,163,184,0.2)" />
    <rect id="uiProgress" x="752" y="408" width="180" height="20" rx="10" fill="var(--accent)" />
    <rect x="752" y="474" width="240" height="62" rx="14" fill="var(--accent)" />
    <text id="uiBtnTxt" x="872" y="514" text-anchor="middle" fill="var(--bg)" font-size="24" font-weight="800">立即应用</text>
    <text id="uiStateBadge" x="1032" y="514" fill="var(--ok)" font-size="24" font-weight="700">READY</text>
    <circle id="clickRipple" cx="1180" cy="490" r="14" fill="none" stroke="var(--accent)" stroke-width="4" opacity="0.6" />
    <polygon id="uiCursor" points="0,0 0,34 11,26 19,40 25,36 17,22 30,22" fill="var(--ink)" stroke="var(--bg)" stroke-width="2" transform="translate(880,460)" />
  </svg>"""
        backdrop_js = """
    const cur = document.getElementById('uiCursor');
    const rip = document.getElementById('clickRipple');
    const prog = document.getElementById('uiProgress');
    const badge = document.getElementById('uiStateBadge');
    const cx = OrdoMotion.lerp(420, 880, OrdoMotion.easeInOutCubic(p));
    const cy = OrdoMotion.lerp(420, 505, OrdoMotion.easeInOutCubic(p));
    if (cur) cur.setAttribute('transform', `translate(${cx.toFixed(1)},${cy.toFixed(1)})`);
    if (prog) prog.setAttribute('width', (140 + 736 * OrdoMotion.easeOutCubic(p)).toFixed(1));
    if (badge) badge.textContent = p > 0.65 ? 'APPLIED · OK' : 'SYNCING...';
    if (rip) {
      rip.setAttribute('cx', cx.toFixed(1));
      rip.setAttribute('cy', cy.toFixed(1));
      const rp = (t * 1.1) % 1;
      rip.setAttribute('r', (12 + rp * 38).toFixed(1));
      rip.setAttribute('opacity', (1 - rp).toFixed(2));
    }"""

    cue_blocks: list[str] = []
    for c in cues:
        i = c["index"]
        cue_blocks.append(f"""<!-- @ordo-cue-start:{i} -->
<section data-ordo-cue="{i}" class="ordo-cue">
  <style>
    [data-ordo-cue="{i}"] .recipe-overlay {{
      position: absolute; top: 122px; left: 88px; right: 88px;
      display: flex; align-items: center; justify-content: space-between; gap: 24px;
      pointer-events: none;
    }}
    [data-ordo-cue="{i}"] .recipe-tag {{
      padding: 8px 20px; border-radius: 999px;
      background: var(--accent-soft); border: 1px solid var(--border);
      font-family: var(--font-mono); font-size: 18px; font-weight: 700; color: var(--accent);
    }}
    [data-ordo-cue="{i}"] .recipe-line {{
      font-size: 28px; font-weight: 800; color: var(--ink);
      max-width: 1120px; text-align: right;
    }}
  </style>
  <div class="recipe-overlay" data-role="overlay">
    <span class="recipe-tag">STEP {i + 1:02d} / {len(cues):02d}</span>
    <span class="recipe-line">{_html_escape(_smart_clip_text(c["full_text"], 30, fallback=_smart_clip_text(visual_intent, 30, fallback=title)))}</span>
  </div>
</section>
<script>
(() => {{
  OrdoMotion.registerCue({i}, (localT, cueDur, el) => {{
    if (!el) return;
    const ov = el.querySelector('[data-role="overlay"]');
    if (ov) {{
      const p = OrdoMotion.easeOutCubic(OrdoMotion.seg(localT, 0, Math.min(0.55, cueDur * 0.4)));
      ov.style.opacity = p.toFixed(3);
      ov.style.transform = `translateY(${{((1 - p) * 18).toFixed(1)}}px)`;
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
    background: radial-gradient(960px 560px at 50% 34%, var(--accent-soft), transparent 72%), linear-gradient(180deg, var(--bg) 0%, var(--bg-2) 60%, var(--bg-3) 100%);
    color: var(--ink); font-family: var(--font-sans);
  }}
  #ordo-backdrop .stage-head {{
    position: absolute; top: 44px; left: 88px; right: 88px;
    display: flex; align-items: center; justify-content: space-between;
  }}
  #ordo-backdrop .kicker {{ font-family: var(--font-mono); font-size: 16px; letter-spacing: 0.16em; color: var(--dim); }}
  #ordo-backdrop .title {{ font-size: 34px; font-weight: 800; color: var(--ink); margin-top: 4px; }}
  #ordo-backdrop .badge {{
    padding: 8px 20px; border-radius: 999px; font-size: 18px; font-weight: 700;
    color: var(--accent); background: var(--accent-soft); border: 1px solid var(--border);
  }}
  #ordo-backdrop .progress-wrap {{
    position: absolute; left: 88px; right: 88px; bottom: 196px;
    display: flex; align-items: center; gap: 18px;
  }}
  #ordo-backdrop .progress-track {{ flex: 1; height: 6px; border-radius: 999px; background: rgba(148,163,184,0.25); overflow: hidden; }}
  #progressFill {{ height: 100%; width: 0%; background: var(--accent); border-radius: 999px; }}
  #clockTxt {{ font-family: var(--font-mono); font-size: 18px; font-weight: 700; color: var(--accent); min-width: 118px; text-align: right; }}
</style>
<div id="ordo-backdrop" class="ordo-backdrop">
  <header class="stage-head">
    <div>
      <div class="kicker">{_html_escape(kicker)}</div>
      <div class="title">{_html_escape(title)}</div>
    </div>
    <div class="badge">{_html_escape(badge_txt)}</div>
  </header>
  {backdrop_stage}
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
    {{ at: Math.min(duration - 0.5, duration * 0.5), type: 'click', gain: 0.42 }},
    {{ at: Math.min(duration - 0.4, duration * 0.8), type: 'reveal', gain: 0.42 }},
  ]);
  OrdoMotion.registerBackdrop((t, duration) => {{
    const p = OrdoMotion.clamp01(t / Math.max(0.1, duration));
    const fill = document.getElementById('progressFill');
    if (fill) fill.style.width = `${{(p * 100).toFixed(1)}}%`;
    const clk = document.getElementById('clockTxt');
    if (clk) clk.textContent = `${{t.toFixed(1)}}s / ${{duration.toFixed(1)}}s`;
    {backdrop_js}
  }});
}})();
</script>
<!-- @ordo-backdrop-end -->

{cues_joined}
</body>
</html>
"""
