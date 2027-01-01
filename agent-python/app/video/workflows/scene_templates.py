from __future__ import annotations

import json
import re
from typing import Any

from app.video.workflows.scene_templates_cinema import CINEMA_EXTENDED_MODES, render_cinema_recipe_template
from app.video.workflows.shot_recipes import CONCRETE_VISUAL_MODES


def _safe_json_for_script(val: Any) -> str:
    """Escapes `<` and `-->` so JSON embedded in inline `<script>` can never break out or forge cue comments."""
    return (
        json.dumps(val, ensure_ascii=False)
        .replace("<", "\\u003c")
        .replace("-->", "--\\u003e")
    )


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


_TRAILING_SOFT_PUNCT = "，、；：,:;—-· "
_CLAUSE_SPLIT_RE = re.compile(r"(?<=[。！？；，、：!?;,:—…])\s*|(?<=\.)\s+")


def _smart_clip_text(text: Any, max_len: int, *, fallback: str = "") -> str:
    """
    Intelligently shortens Chinese/English captions for deterministic fallback visuals:
    1. Prefer complete clauses split on punctuation (preserving decimals like `0.5`).
    2. Never leave trailing mid-clause fragments like '大多数人思考问题，靠'.
    3. If the first clause alone exceeds `max_len`, trim cleanly at a word/token boundary with '…'.
    """
    limit = max(2, int(max_len))
    raw = re.sub(r"\s+", " ", str(text or "")).strip()
    if not raw and fallback:
        raw = re.sub(r"\s+", " ", str(fallback)).strip()
    if not raw:
        return ""
    if len(raw) <= limit:
        cleaned = raw.rstrip(_TRAILING_SOFT_PUNCT)
        return cleaned or raw

    clauses = [c.strip() for c in _CLAUSE_SPLIT_RE.split(raw) if c and c.strip()]
    if len(clauses) > 1:
        assembled = ""
        for idx, clause in enumerate(clauses):
            cand = (f"{assembled} {clause}".strip() if assembled and assembled[-1].isascii() and clause[0].isascii() else f"{assembled}{clause}")
            cand_clean = cand.rstrip(_TRAILING_SOFT_PUNCT)
            if len(cand_clean) <= limit:
                assembled = cand
            else:
                if idx == 0:
                    break
                break
        best = assembled.rstrip(_TRAILING_SOFT_PUNCT)
        min_accept = min(4, max(2, limit // 2))
        if best and len(best) >= min_accept:
            return best

    # Single clause (or first clause) still exceeds limit: trim cleanly with ellipsis
    budget = max(1, limit - 1)
    head = raw[:budget]
    # Avoid cutting inside an ASCII alphanumeric/decimal token (e.g. '0.5' or 'pipeline')
    if budget < len(raw) and raw[budget - 1].isalnum() and raw[budget - 1].isascii() and (raw[budget].isalnum() or raw[budget] == "."):
        m = re.search(r"[A-Za-z0-9._-]+$", head)
        if m and m.start() >= max(3, budget // 2):
            head = head[: m.start()]
    head = head.rstrip(_TRAILING_SOFT_PUNCT + "。！？!?….")
    if not head:
        head = raw[:budget].strip()
    return f"{head}…"


def _normalize_template_cues(scene: dict[str, Any], dur: float) -> list[dict[str, Any]]:
    raw = scene.get("subtitles") or []
    title = _smart_clip_text(scene.get("keyword") or "核心机制", 36, fallback="核心机制")
    if not isinstance(raw, list) or not raw:
        nar = str(scene.get("narration") or title or "核心拆解").strip()
        raw = [
            {"startSec": 0.0, "endSec": round(min(dur * 0.35, 3.2), 2), "text": _smart_clip_text(nar, 24, fallback=title)},
            {"startSec": round(min(dur * 0.35, 3.2), 2), "endSec": round(dur, 2), "text": _smart_clip_text(nar, 28, fallback=title)},
        ]
    cues: list[dict[str, Any]] = []
    n = max(1, len(raw))
    slice_sec = dur / n
    for idx, item in enumerate(raw):
        sub = item if isinstance(item, dict) else {}
        s0 = float(sub.get("startSec")) if sub.get("startSec") is not None else idx * slice_sec
        s1 = float(sub.get("endSec")) if sub.get("endSec") is not None else min(dur, (idx + 1) * slice_sec)
        txt = str(sub.get("text") or "").strip() or title
        cues.append({
            "index": idx,
            "step": f"{idx + 1:02d}",
            "full_text": txt,
            "text": _smart_clip_text(txt, 28, fallback=title),
            "short": _smart_clip_text(txt, 20, fallback=title),
            "label": _smart_clip_text(txt, 10, fallback=_smart_clip_text(title, 10, fallback="核心要点")),
            "startSec": round(max(0.0, s0), 2),
            "endSec": round(max(s0 + 0.3, s1), 2),
            "subject": _smart_clip_text(sub.get("subject") or "", 24),
            "verb": _smart_clip_text(sub.get("verb") or "", 36),
        })
    return cues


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

    if vmode in ("architecture_flow", "geometry_proof", "split_comparison", "timeline_journey", "code_terminal", "ui_mockup"):
        return _render_extended_recipe_template(vmode=vmode, cues=cues, title=title, visual_intent=visual_intent, dur=dur, subs_json=subs_json)

    if vmode == "simulation_stage":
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

    if vmode == "whiteboard_sketch":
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

    if vmode == "kinetic_typo":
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


def _render_extended_recipe_template(
    *,
    vmode: str,
    cues: list[dict[str, Any]],
    title: str,
    visual_intent: str,
    dur: float,
    subs_json: str,
) -> str:
    """Compact deterministic fallback for the 6 extended Shot Recipe Cards using the same isolated-cue protocol."""
    recipe_meta = {
        "architecture_flow": ("ARCHITECTURE FLOW", "系统拓扑与数据流"),
        "geometry_proof": ("GEOMETRY & COORDINATE", "几何与坐标推演"),
        "split_comparison": ("SPLIT COMPARISON · A/B", "左右对照实验"),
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
    elif vmode == "split_comparison":
        left_tag = _html_escape(_smart_clip_text(cues[0]["full_text"] if cues else "传统低效路径", 16, fallback="传统低效路径"))
        right_tag = _html_escape(_smart_clip_text(cues[-1]["full_text"] if len(cues) > 1 else "优化高杠杆方案", 16, fallback="优化高杠杆方案"))
        backdrop_stage = f"""
  <svg id="recipeSvg" viewBox="0 0 1920 920" style="position:absolute;inset:0;width:1920px;height:920px;">
    <rect x="96" y="210" width="820" height="510" rx="22" fill="var(--surface)" stroke="var(--border)" stroke-width="2" />
    <rect x="1004" y="210" width="820" height="510" rx="22" fill="var(--accent-soft)" stroke="var(--accent)" stroke-width="3" />
    <line x1="960" y1="190" x2="960" y2="740" stroke="var(--accent)" stroke-width="3" stroke-dasharray="10 8" />
    <circle cx="960" cy="465" r="36" fill="var(--bg)" stroke="var(--accent)" stroke-width="4" />
    <text x="960" y="476" text-anchor="middle" fill="var(--accent)" font-size="24" font-weight="900">VS</text>
    <text x="150" y="278" fill="var(--muted)" font-size="26" font-weight="800">传统基准路径</text>
    <text x="150" y="346" fill="var(--ink)" font-size="36" font-weight="800">{left_tag}</text>
    <text x="150" y="468" fill="var(--muted)" font-size="78" font-family="monospace" font-weight="800">1.0x</text>
    <text x="1058" y="278" fill="var(--accent)" font-size="26" font-weight="800">优化对比路径</text>
    <text x="1058" y="346" fill="var(--ink)" font-size="36" font-weight="800">{right_tag}</text>
    <text id="rightMult" x="1058" y="468" fill="var(--ok)" font-size="78" font-family="monospace" font-weight="800">3.2x</text>
    <rect x="150" y="610" width="660" height="24" rx="12" fill="rgba(148,163,184,0.22)" />
    <rect id="barLeft" x="150" y="610" width="220" height="24" rx="12" fill="var(--muted)" />
    <rect x="1058" y="610" width="660" height="24" rx="12" fill="rgba(148,163,184,0.22)" />
    <rect id="barRight" x="1058" y="610" width="120" height="24" rx="12" fill="var(--ok)" />
  </svg>"""
        backdrop_js = """
    const bL = document.getElementById('barLeft');
    const bR = document.getElementById('barRight');
    const rm = document.getElementById('rightMult');
    if (bL) bL.setAttribute('width', (180 + 140 * OrdoMotion.easeOutCubic(p)).toFixed(1));
    if (bR) bR.setAttribute('width', (160 + 460 * OrdoMotion.easeOutQuart(p)).toFixed(1));
    if (rm) rm.textContent = OrdoMotion.countTo(1.0, 3.2, OrdoMotion.easeOutCubic(p), 1) + 'x';"""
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
