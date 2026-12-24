from __future__ import annotations

import json
import re
from typing import Any


def _extract_number_highlight(text: str) -> str:
    m = re.search(r"(\d+(?:\.\d+)?\s*(?:%|倍|x|X|万|亿|FPS|fps|ms|秒|天|步|个))", str(text or ""))
    return re.sub(r"\s+", "", m.group(1)) if m else ""


def _html_escape(val: Any) -> str:
    return (
        str(val or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&#39;")
    )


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
    Ordo V6 16:9 HTML + SVG + Canvas topic-adaptive deterministic scene generator.
    Supports distinct non-card visual mediums:
    - simulation_stage: full-bleed animated SVG kinematic stage + OrdoMotion.camera
    - whiteboard_sketch: organic hand-drawn sketch paths + OrdoMotion.drawStroke & highlightSweep
    - kinetic_typo: giant frameless kinetic typography with rhythmic cuts
    - editorial_infographic / legacy tracks: clean visual timeline & kinetic layout
    """
    del style_meta, world_preset, audio_mode, instruction
    subtitles = scene.get("subtitles") or []
    dur = float(scene.get("durationSec") or 12.0)
    if not isinstance(subtitles, list) or not subtitles:
        nar = str(scene.get("narration") or scene.get("keyword") or "核心拆解").strip()
        subtitles = [
            {"startSec": 0.0, "endSec": round(min(dur * 0.30, 3.0), 2), "text": nar[:24], "mode": "center_blank", "drawMode": "blank"},
            {"startSec": round(min(dur * 0.32, 3.2), 2), "endSec": round(max(dur * 0.85, dur - 1.2), 2), "text": nar[:26], "mode": "bottom", "drawMode": "concrete_action"},
        ]

    vmode = str(visual_mode or scene.get("visualMode") or scene.get("drawMode") or "auto").strip().lower()
    title = str(scene.get("keyword") or "核心机制").strip()[:36]
    visual_intent = str(scene.get("visualIntent") or "").strip()[:80]
    subs_json = json.dumps(subtitles, ensure_ascii=False)

    if vmode == "simulation_stage":
        # Non-card full-stage kinematic propagation simulation (e.g. wave / traffic / flow) with virtual camera
        return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    width: 1920px; height: 1080px; overflow: hidden;
    background: radial-gradient(circle at 50% 42%, var(--bg-2), var(--bg) 72%, var(--bg-3));
    color: var(--ink); font-family: var(--font-sans);
  }}
  .stage {{
    position: absolute; inset: 0; padding: 48px 72px 152px 72px;
    display: flex; flex-direction: column; justify-content: space-between;
  }}
  .hud {{ display: flex; justify-content: space-between; align-items: baseline; }}
  .hud-title {{ font-family: var(--font-display); font-size: 46px; font-weight: 800; letter-spacing: -0.02em; }}
  .hud-metric {{ font-family: var(--font-mono); font-size: 28px; color: var(--accent); font-weight: 700; }}
  #simSvg {{ width: 100%; height: 740px; overflow: visible; }}
</style>
</head>
<body>
  <div class="stage">
    <div class="hud">
      <div class="hud-title">{_html_escape(title)}</div>
      <div class="hud-metric" id="waveMetric">WAVE 0.0%</div>
    </div>
    <svg id="simSvg" viewBox="0 0 1776 740">
      <g id="cameraWorld">
        <line x1="60" y1="310" x2="1716" y2="310" stroke="var(--grid)" stroke-width="2" />
        <line x1="60" y1="450" x2="1716" y2="450" stroke="var(--grid)" stroke-width="2" />
        <line x1="60" y1="380" x2="1716" y2="380" stroke="var(--muted)" stroke-width="2" stroke-dasharray="22 18" opacity="0.45" />
        <circle id="shockRing" cx="1440" cy="380" r="24" fill="none" stroke="var(--danger)" stroke-width="4" opacity="0" />
        <path id="waveTrail" d="M 1440 240 L 1440 240" fill="none" stroke="var(--accent)" stroke-width="4" stroke-linecap="round" />
        <g id="unitsLayer"></g>
      </g>
    </svg>
  </div>
  <script>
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
    OrdoMotion.registerSfx((dur) => [
      {{ at: Math.min(2.2, dur * 0.2), type: 'click', gain: 0.45 }},
      {{ at: Math.min(5.2, dur * 0.5), type: 'whoosh', gain: 0.5 }},
      {{ at: Math.min(9.0, dur * 0.78), type: 'reveal', gain: 0.48 }},
    ]);
    OrdoMotion.registerScene((t, duration) => {{
      const p = OrdoMotion.clamp01(t / Math.max(1, duration));
      const zoom = OrdoMotion.lerp(1.12, 1.0, OrdoMotion.easeOutCubic(OrdoMotion.seg(t, 0.5, duration * 0.65)));
      const camX = OrdoMotion.lerp(-90, 0, OrdoMotion.easeOutCubic(OrdoMotion.seg(t, 0.5, duration * 0.65)));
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
        const y = 363;
        unitEls[i].g.setAttribute('transform', `translate(${{x.toFixed(1)}}, ${{y}})`);
        unitEls[i].light.setAttribute('opacity', brakeP.toFixed(3));
        unitEls[i].body.setAttribute('fill', brakeP > 0.35 ? 'var(--accent)' : 'var(--ink)');
        if (brakeP > 0.25) brakingCount += 1;
        pts.push(`${{(x + 34).toFixed(1)}},${{(255 - brakeP * 110).toFixed(1)}}`);
      }}
      const ringP = OrdoMotion.easeOutExpo(OrdoMotion.seg(t, triggerT, duration * 0.85));
      const shock = document.getElementById('shockRing');
      shock.setAttribute('cx', (1480 - ringP * 1180).toFixed(1));
      shock.setAttribute('r', (24 + ringP * 86).toFixed(1));
      shock.setAttribute('opacity', (Math.sin(ringP * Math.PI) * 0.85).toFixed(3));
      document.getElementById('waveTrail').setAttribute('d', 'M ' + pts.join(' L '));
      document.getElementById('waveMetric').textContent = `PROPAGATION ${{Math.round((brakingCount / UNITS_COUNT) * 100)}}%`;
    }});
  </script>
</body>
</html>"""

    if vmode == "whiteboard_sketch":
        labels = [str(s.get("text") or "").strip()[:18] for s in subtitles[:3]] or [title]
        l0 = _html_escape(labels[0] if len(labels) > 0 else title)
        l1 = _html_escape(labels[1] if len(labels) > 1 else "关键因果演进")
        l2 = _html_escape(labels[2] if len(labels) > 2 else "底层核心结论")
        return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    width: 1920px; height: 1080px; overflow: hidden;
    background: linear-gradient(135deg, var(--bg), var(--bg-2), var(--bg-3));
    background-image: radial-gradient(var(--grid) 1.5px, transparent 1.5px);
    background-size: 28px 28px;
    color: var(--ink); font-family: var(--font-display);
  }}
  .stage {{ position: absolute; inset: 0; padding: 52px 84px 152px 84px; }}
  #boardSvg {{ width: 100%; height: 100%; overflow: visible; }}
  .note-title {{ font-size: 52px; font-weight: 800; fill: var(--ink); }}
  .note-label {{ font-size: 32px; font-weight: 700; fill: var(--ink); }}
  .hl-bar {{ fill: var(--accent); opacity: 0.24; }}
</style>
</head>
<body>
  <div class="stage">
    <svg id="boardSvg" viewBox="0 0 1752 876">
      <rect id="hl1" class="hl-bar" x="48" y="34" width="520" height="58" rx="8" />
      <text x="64" y="80" class="note-title">{_html_escape(title)}</text>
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
  <script>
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

    OrdoMotion.registerSfx((dur) => [
      {{ at: 0.4, type: 'whoosh', gain: 0.35 }},
      {{ at: dur * 0.42, type: 'click', gain: 0.4 }},
      {{ at: dur * 0.74, type: 'reveal', gain: 0.45 }},
    ]);
    OrdoMotion.registerScene((t, duration) => {{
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
  </script>
</body>
</html>"""

    if vmode == "kinetic_typo":
        phrases = [str(s.get("text") or "").strip()[:20] for s in subtitles[:4]] or [title]
        phrases_json = json.dumps(phrases, ensure_ascii=False)
        return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    width: 1920px; height: 1080px; overflow: hidden;
    background: linear-gradient(140deg, var(--bg), var(--bg-2), var(--bg-3));
    color: var(--ink); font-family: var(--font-display);
  }}
  .stage {{
    position: absolute; inset: 0; padding: 64px 110px 160px 110px;
    display: flex; flex-direction: column; justify-content: center; gap: 28px;
  }}
  .kicker {{ font-family: var(--font-mono); font-size: 26px; letter-spacing: 0.18em; color: var(--accent); font-weight: 700; }}
  .hero-word {{ font-size: 112px; font-weight: 900; line-height: 1.12; letter-spacing: -0.03em; max-width: 1640px; }}
  .accent-rule {{ height: 8px; width: 420px; background: var(--accent); border-radius: 4px; transform-origin: left center; }}
</style>
</head>
<body>
  <div class="stage" id="typoStage">
    <div class="kicker" id="kicker">{_html_escape(title)}</div>
    <div class="hero-word" id="heroWord">{_html_escape(phrases[0])}</div>
    <div class="accent-rule" id="ruleBar"></div>
  </div>
  <script>
    const PHRASES = {phrases_json};
    OrdoMotion.registerSfx((dur) => PHRASES.map((_, i) => ({{ at: (dur / PHRASES.length) * i + 0.15, type: i === PHRASES.length - 1 ? 'bass_drop' : 'click', gain: 0.45 }})));
    OrdoMotion.registerScene((t, duration) => {{
      const slice = duration / Math.max(1, PHRASES.length);
      const idx = Math.min(PHRASES.length - 1, Math.floor(t / slice));
      const localT = t - idx * slice;
      const enter = OrdoMotion.easeOutExpo(OrdoMotion.seg(localT, 0, Math.min(0.65, slice * 0.35)));
      const hw = document.getElementById('heroWord');
      hw.textContent = PHRASES[idx];
      hw.style.opacity = enter.toFixed(3);
      hw.style.transform = `translateY(${{((1 - enter) * 44).toFixed(1)}}px) scale(${{(0.92 + enter * 0.08).toFixed(4)}})`;
      document.getElementById('ruleBar').style.transform = `scaleX(${{OrdoMotion.clamp01(t / Math.max(0.5, duration)).toFixed(4)}})`;
    }});
  </script>
</body>
</html>"""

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

    cards_data: list[dict[str, Any]] = []
    for idx, sub in enumerate(subtitles[:4]):
        if not isinstance(sub, dict):
            continue
        txt = str(sub.get("text") or "").strip()
        if not txt:
            continue
        cards_data.append({
            "step": f"{idx + 1:02d}",
            "text": txt[:28],
            "startSec": round(float(sub.get("startSec", idx * 2.5)), 2),
            "endSec": round(float(sub.get("endSec", min(dur, (idx + 1) * 2.8))), 2),
        })
    if not cards_data:
        cards_data = [{"step": "01", "text": title, "startSec": 0.0, "endSec": round(dur, 2)}]

    cards_html = "\n".join(
        f"""        <div class="beat-card" data-idx="{i}">
          <div class="beat-head">
            <span class="beat-num">{c['step']}</span>
            <span class="beat-time">{c['startSec']:.1f}s – {c['endSec']:.1f}s</span>
          </div>
          <div class="beat-text">{_html_escape(c['text'])}</div>
          <div class="beat-rail"><div class="beat-fill" data-fill="{i}"></div></div>
        </div>"""
        for i, c in enumerate(cards_data)
    )
    cards_json = json.dumps(cards_data, ensure_ascii=False)
    subs_json = json.dumps(subtitles, ensure_ascii=False)
    hook_end = round(float(cards_data[0]["endSec"]) if len(cards_data) > 1 else min(2.4, dur * 0.25), 2)
    num_highlight = _extract_number_highlight(f"{title} {' '.join(c['text'] for c in cards_data)}")
    hero_badge = _html_escape(num_highlight or f"STEP 0{scene_index + 1}")
    note_line = _html_escape(visual_intent or "按时间轴逐步拆解关键节点与因果关系")

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <style>
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      background:
        radial-gradient(960px 560px at 50% 34%, var(--accent-soft), transparent 72%),
        linear-gradient(180deg, var(--bg) 0%, var(--bg-2) 55%, var(--bg-3) 100%);
      color: var(--ink);
      font-family: var(--font-sans);
    }}
    .bg-grid {{
      position: absolute; inset: 0; pointer-events: none;
      background-image:
        linear-gradient(rgba(148,163,184,0.06) 1px, transparent 1px),
        linear-gradient(90deg, rgba(148,163,184,0.06) 1px, transparent 1px);
      background-size: 64px 64px;
    }}
    .act-hook {{
      position: absolute; inset: 0;
      padding: 80px 120px 180px;
      display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 26px;
      z-index: 4;
    }}
    .eyebrow {{
      font-family: var(--font-mono); font-size: 18px; letter-spacing: 0.2em;
      color: var(--accent); padding: 10px 24px; border-radius: 999px;
      border: 1px solid var(--accent); background: var(--accent-soft);
    }}
    .hook-hero {{
      font-family: var(--font-mono); font-size: 112px; font-weight: 800; line-height: 1.05;
      color: var(--accent); letter-spacing: -0.03em;
    }}
    .hook-title {{
      font-size: 64px; font-weight: 800; text-align: center; line-height: 1.22;
      max-width: 1480px; color: var(--ink);
    }}
    .hook-sub {{ font-size: 24px; color: var(--muted); max-width: 1180px; text-align: center; }}
    .stage {{
      position: absolute; inset: 0;
      padding: 58px 88px 150px 88px;
      display: grid; grid-template-rows: auto 230px minmax(0, 1fr); gap: 26px;
      opacity: 0; z-index: 3;
    }}
    .stage-head {{
      display: flex; align-items: center; justify-content: space-between; gap: 24px;
    }}
    .kicker {{ font-family: var(--font-mono); font-size: 15px; letter-spacing: 0.16em; color: var(--dim); }}
    .title {{ font-size: 38px; font-weight: 800; color: var(--ink); margin-top: 6px; }}
    .badge {{
      padding: 10px 22px; border-radius: 999px; font-size: 18px; font-weight: 700;
      color: var(--accent); background: var(--accent-soft); border: 1px solid var(--border);
      white-space: nowrap;
    }}
    .card {{
      background: var(--surface); border: 1px solid var(--border); border-radius: 22px;
      box-shadow: 0 18px 42px rgba(0,0,0,0.22);
    }}
    .timeline-card {{
      padding: 20px 32px; display: flex; flex-direction: column; justify-content: space-between;
    }}
    .timeline-label-row {{ display: flex; justify-content: space-between; align-items: center; }}
    .timeline-label {{ font-size: 20px; font-weight: 700; color: var(--ink); }}
    .timeline-clock {{ font-family: var(--font-mono); font-size: 19px; font-weight: 700; color: var(--accent); }}
    .beats-grid {{
      display: grid; grid-template-columns: repeat({max(1, min(len(cards_data), 2))}, minmax(0, 1fr));
      gap: 22px; align-content: stretch; min-height: 0;
    }}
    .beat-card {{
      background: var(--surface); border: 1px solid var(--border); border-radius: 20px;
      padding: 24px 28px; display: flex; flex-direction: column; justify-content: space-between; gap: 12px;
      opacity: 0.35;
    }}
    .beat-head {{ display: flex; align-items: center; justify-content: space-between; gap: 12px; }}
    .beat-num {{
      font-family: var(--font-mono); font-size: 24px; font-weight: 800; color: var(--accent);
    }}
    .beat-time {{ font-family: var(--font-mono); font-size: 15px; color: var(--muted); }}
    .beat-text {{ font-size: 26px; font-weight: 700; color: var(--ink); line-height: 1.35; }}
    .beat-rail {{
      width: 100%; height: 8px; border-radius: 999px; background: rgba(148,163,184,0.22); overflow: hidden;
    }}
    .beat-fill {{ width: 0%; height: 100%; border-radius: 999px; background: var(--accent); }}
  </style>
</head>
<body>
  <div class="bg-grid"></div>
  <section id="actHook" class="act-hook">
    <div class="eyebrow">{_html_escape(track_label)}</div>
    <div class="hook-hero">{hero_badge}</div>
    <h1 class="hook-title">{_html_escape(title)}</h1>
    <div class="hook-sub">{note_line}</div>
  </section>

  <main id="stage" class="stage">
    <header class="stage-head">
      <div>
        <div class="kicker">{_html_escape(track_label)}</div>
        <div class="title">{_html_escape(title)}</div>
      </div>
      <div class="badge">{_html_escape(badge_text)}</div>
    </header>

    <section class="card timeline-card">
      <div class="timeline-label-row">
        <span class="timeline-label">关键节奏推演轨迹</span>
        <span id="clockTxt" class="timeline-clock">0.0s / {dur:.1f}s</span>
      </div>
      <svg viewBox="0 0 1680 120" width="100%" height="120">
        <line x1="60" y1="60" x2="1620" y2="60" stroke="rgba(148,163,184,0.28)" stroke-width="6" stroke-linecap="round" />
        <line id="progressLine" x1="60" y1="60" x2="60" y2="60" stroke="var(--accent)" stroke-width="8" stroke-linecap="round" />
        <circle id="pulseRing" cx="60" cy="60" r="22" fill="var(--accent-soft)" stroke="var(--accent)" stroke-width="2" />
        <circle id="pulseDot" cx="60" cy="60" r="10" fill="var(--accent)" />
        <text id="phaseTag" x="60" y="106" text-anchor="middle" fill="var(--muted)" font-family="JetBrains Mono, Consolas, Noto Sans SC, monospace" font-size="16" font-weight="600">INTRO</text>
      </svg>
    </section>

    <section class="beats-grid">
{cards_html}
    </section>
  </main>

  <script>
    const CARDS = {cards_json};
    const HOOK_END = {hook_end};
    if (!Array.isArray(window.__ORDO_SUBTITLES__) || !window.__ORDO_SUBTITLES__.length) {{
      window.__ORDO_SUBTITLES__ = {subs_json};
    }}
    OrdoMotion.registerSfx((duration) => [
      {{ at: 0.15, type: 'whoosh', gain: 0.36 }},
      {{ at: Math.min(duration - 0.5, HOOK_END), type: 'click', gain: 0.44 }},
      {{ at: Math.min(duration - 0.4, duration * 0.65), type: 'reveal', gain: 0.42 }},
    ]);
    OrdoMotion.registerScene((t, duration) => {{
      const hookOutStart = Math.max(0.15, HOOK_END - 0.35);
      const hookOutEnd = Math.max(hookOutStart + 0.12, HOOK_END - 0.04);
      const hookExit = OrdoMotion.easeInOutCubic(OrdoMotion.seg(t, hookOutStart, hookOutEnd));
      const hookEl = document.getElementById('actHook');
      hookEl.style.opacity = String(Math.max(0, 1 - hookExit).toFixed(3));
      hookEl.style.transform = `translateY(${{(-hookExit * 30).toFixed(1)}}px)`;

      const stageEnter = OrdoMotion.easeOutCubic(OrdoMotion.seg(t, HOOK_END, HOOK_END + 0.30));
      const stageEl = document.getElementById('stage');
      stageEl.style.opacity = String(stageEnter.toFixed(3));
      stageEl.style.transform = `translateY(${{((1 - stageEnter) * 22).toFixed(1)}}px)`;

      const p = OrdoMotion.clamp01(t / Math.max(0.1, duration));
      const px = OrdoMotion.lerp(60, 1620, p);
      document.getElementById('progressLine').setAttribute('x2', px.toFixed(1));
      document.getElementById('pulseDot').setAttribute('cx', px.toFixed(1));
      document.getElementById('pulseRing').setAttribute('cx', px.toFixed(1));
      document.getElementById('pulseRing').setAttribute('r', (18 + 6 * Math.abs(Math.sin(t * 4))).toFixed(1));
      const phaseTag = document.getElementById('phaseTag');
      phaseTag.setAttribute('x', Math.max(96, Math.min(1584, px)).toFixed(1));
      phaseTag.textContent = p < 0.35 ? 'ACT 1' : (p < 0.72 ? 'ACT 2' : 'TAKEAWAY');
      document.getElementById('clockTxt').textContent = `${{t.toFixed(1)}}s / ${{duration.toFixed(1)}}s`;

      CARDS.forEach((c, idx) => {{
        const el = document.querySelector(`.beat-card[data-idx="${{idx}}"]`);
        const fill = document.querySelector(`.beat-fill[data-fill="${{idx}}"]`);
        if (!el || !fill) return;
        const activeP = OrdoMotion.seg(t, c.startSec, Math.max(c.startSec + 0.3, c.endSec));
        const revealed = OrdoMotion.easeOutCubic(OrdoMotion.seg(t, Math.max(0, c.startSec - 0.25), c.startSec + 0.25));
        el.style.opacity = String((0.36 + 0.64 * revealed).toFixed(3));
        el.style.borderColor = (t >= c.startSec && t <= c.endSec) ? 'var(--accent)' : 'var(--border)';
        fill.style.width = `${{(activeP * 100).toFixed(1)}}%`;
      }});
      // Host engine renders seamless subtitles automatically in #ordo-host-subtitle-zone
    }});
  </script>
</body>
</html>
"""

