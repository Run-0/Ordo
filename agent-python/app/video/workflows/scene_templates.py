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
    content_track: str = "business_data",
) -> str:
    """
    Ordo V4 16:9 Motion Graphics deterministic template generator.
    Uses Bloomberg / Apple Keynote / ByteByteGo editorial components from core/lib.js,
    consumes semantic style tokens (0-Token reskin across dark & paper themes),
    keeps all visuals inside y: 48..824, and reserves y: 864..1026 for cinema subtitles.
    """
    subtitles = scene.get("subtitles") or []
    if not isinstance(subtitles, list) or not subtitles:
        nar = str(scene.get("narration") or scene.get("keyword") or "核心数据拆解").strip()
        dur = float(scene.get("durationSec") or 14.0)
        subtitles = [
            {"startSec": 0.2, "endSec": min(dur * 0.28, 3.0), "text": nar[:20], "mode": "center_blank", "drawMode": "blank"},
            {"startSec": min(dur * 0.32, 3.4), "endSec": max(dur * 0.80, dur - 2.2), "text": nar[:22], "mode": "bottom", "drawMode": "cost_breakdown"},
        ]
    subs_json = json.dumps(subtitles, ensure_ascii=False)
    is_fable = str(world_preset or "").lower() == "fable"
    default_bg = ["#FBF8F1", "#F4EDE0", "#EFE6D5"] if is_fable else ["#0B1221", "#162238", "#090E1A"]
    bg_stops = style_meta.get("bgStops") or default_bg
    accent = style_meta.get("accent") or ("#DC2626" if is_fable else "#F59E0B")
    ink_col = style_meta.get("textPrimary") or ("#1C1917" if is_fable else "#F8FAFC")
    muted_col = style_meta.get("textSecondary") or ("#57534E" if is_fable else "#94A3B8")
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
    intro_start = max(0.0, first_non_blank - 0.18)
    track = str(content_track or "business_data").strip().lower()
    if track not in ("business_data", "tech_architecture", "thinking_cards"):
        track = "business_data"
    title_txt = _js_str(scene.get("keyword") or "核心拆解")
    source_tag = _js_str("知识库资料" if str(scene.get("factVerificationTag") or "") == "知识库证据已关联" else "行业测算示意")

    if track == "tech_architecture":
        body_js = f"""      // Tech Architecture: Dynamic Flow + Latency Trend
      const flowP = clamp01((t - introStart) / 2.2);
      lib.drawArchFlow(ctx, 130, 142, 1660, 328, [
        {{ title: '客户端请求', sub: '10k QPS 突发', icon: 'users' }},
        {{ title: 'API 网关', sub: '限流与路由', icon: 'shield' }},
        {{ title: 'Redis 缓存', sub: '命中率 94%', icon: 'zap', highlight: true }},
        {{ title: 'PostgreSQL', sub: '主库稳态 12%', icon: 'database' }}
      ], [{{ from: 0, to: 1 }}, {{ from: 1, to: 2 }}, {{ from: 2, to: 3 }}], {{
        title: {title_txt},
        activeIndex: Math.floor(t * 0.9) % 4,
        progress: flowP,
        t,
        footnote: '脉冲数据点演示缓存拦截核心流量，防止压垮底层数据库',
        style
      }});
      const chartP = seg(t, introStart + 1.2, duration * 0.80);
      lib.drawEditorialChart(ctx, 130, 496, 1660, 312, [
        {{ name: '无缓存 P99 (ms)', values: [42, 118, 280, 620, 980], highlight: false }},
        {{ name: '有缓存 P99 (ms)', values: [18, 22, 27, 34, 41], highlight: true }}
      ], {{
        title: '高并发场景响应延迟对比',
        labels: ['1k', '3k', '5k', '8k', '10k'],
        unit: 'ms',
        annotation: {{ index: 3, text: '延迟降低 18 倍' }},
        progress: chartP,
        style
      }});"""
    elif track == "thinking_cards":
        body_js = f"""      // Thinking Cards: Editorial Numbered Playbook
      const listP = seg(t, introStart, duration * 0.72);
      lib.drawKeyPointList(ctx, 190, 142, 1540, 664, [
        {{ title: '先把问题用一句话说清楚', sub: '去掉修饰词，只保留「给谁看 + 解决什么矛盾」' }},
        {{ title: '用真实数字或对比建立反差', sub: '读者对抽象道理无感，但对 9.9 元 vs 0.4 元立刻停下来' }},
        {{ title: '只保留 1 个核心杠杆结论', sub: '删掉次要支线，让观众看完能复述给朋友听' }},
        {{ title: '结尾留出 2 秒视觉定格', sub: '让画面和数字自己说话，强化记忆与截屏收藏率' }}
      ], {{
        title: {title_txt},
        activeIndex: Math.min(3, Math.floor(Math.max(0, t - introStart) / Math.max(1.2, (duration - introStart) / 4))),
        progress: listP,
        footnote: '高信息密度排版模板 · 可直接替换为你的方法论步骤',
        style
      }});"""
    else:
        seg_idx = scene_index % 3
        if seg_idx == 0:
            body_js = f"""      // Business Data Seg 1: Big Metric Roll + Horizontal Cost Waterfall Bar (9.9 Coffee Benchmark)
      const heroP = seg(t, introStart, introStart + 2.2);
      const barP = seg(t, introStart + 1.0, Math.min(duration * 0.84, introStart + 6.8));

      lib.drawBigMetric(ctx, 130, 140, 520, 276, {{
        value: 9.9,
        prefix: '¥',
        decimals: 1,
        label: '单杯券后零售价',
        note: '用户一眼感知的锚点价格',
        icon: 'coffee',
        progress: heroP,
        style
      }});
      lib.drawBigMetric(ctx, 700, 140, 520, 276, {{
        value: 9.5,
        prefix: '¥',
        decimals: 1,
        label: '综合成本与费用',
        delta: '占售价 96%',
        deltaPositive: false,
        icon: 'coin',
        progress: seg(t, introStart + 0.35, introStart + 2.6),
        style
      }});
      lib.drawBigMetric(ctx, 1270, 140, 520, 276, {{
        value: 0.4,
        prefix: '¥',
        decimals: 1,
        label: '单杯留存净利',
        delta: '净利率约 4%',
        deltaPositive: true,
        highlight: true,
        icon: 'trend_up',
        progress: seg(t, introStart + 0.7, introStart + 3.0),
        style
      }});

      lib.drawCostBreakdownBar(ctx, 130, 444, 1660, 368, [
        {{ label: '咖啡豆', value: 1.8 }},
        {{ label: '奶与糖浆', value: 2.1 }},
        {{ label: '杯材包装', value: 0.9 }},
        {{ label: '房租人工', value: 3.5 }},
        {{ label: '营销拉新', value: 1.2 }},
        {{ label: '净利', value: 0.4, highlight: true }}
      ], {{
        title: '9.9 元单杯成本构成拆解（示意模型）',
        totalLabel: '合计 ¥9.9 / 杯',
        unit: '¥',
        progress: barP,
        highlightLast: true,
        footnote: '注：仅用于商业模型可视化演示，非特定品牌财报数据',
        style
      }});"""
        elif seg_idx == 1:
            body_js = f"""      // Business Data Seg 2: Side-by-Side Business Model KPI Compare Cards
      const cmpP = seg(t, introStart, Math.min(duration * 0.80, introStart + 4.8));
      lib.drawKpiCompareCards(ctx, 130, 142, 1660, 668, {{
        left: {{
          tag: 'TRADITIONAL MODEL',
          title: '传统堂食咖啡店',
          metric: '¥32',
          metricSub: '高客单价覆盖大面积空间租金',
          icon: 'store',
          points: [
            {{ label: '门店面积', value: '120 ㎡' }},
            {{ label: '日均出杯', value: '180 杯' }},
            {{ label: '单店员工', value: '6 人' }},
            {{ label: '单杯固定成本', value: '¥8.5' }}
          ]
        }},
        right: {{
          tag: 'HIGH-TURNOVER MODEL',
          title: '9.9 快取效率模型',
          metric: '¥9.9',
          metricSub: '砍掉座位溢价，靠周转摊薄租金',
          icon: 'zap',
          points: [
            {{ label: '门店面积', value: '28 ㎡' }},
            {{ label: '日均出杯', value: '560 杯' }},
            {{ label: '单店员工', value: '2.5 人' }},
            {{ label: '单杯固定成本', value: '¥2.9' }}
          ]
        }},
        vsLabel: 'VS',
        progress: cmpP,
        footnote: '行业测算示意 · 核心胜负手在于面积周转与人效比',
        style
      }});"""
        else:
            body_js = f"""      // Business Data Seg 3: Scale Economy & Breakeven Curve
      const chartP = seg(t, introStart, Math.min(duration * 0.78, introStart + 5.6));
      lib.drawEditorialChart(ctx, 130, 142, 1660, 668, [
        {{ name: '传统店固定成本/杯', values: [11.2, 8.8, 7.2, 6.2, 5.5, 5.0], highlight: false }},
        {{ name: '快取店固定成本/杯', values: [5.4, 3.8, 2.7, 2.1, 1.8, 1.6], highlight: true }}
      ], {{
        title: '日销杯数爬坡 vs 单杯固定成本变化',
        labels: ['150杯', '250杯', '350杯', '450杯', '550杯', '650杯'],
        unit: '元',
        areaFill: true,
        showEndpoints: true,
        annotation: {{ index: 2, text: '盈亏拐点 ~350杯' }},
        progress: chartP,
        footnote: '行业测算示意 · 房租人工刚性不变，销量越高单杯成本越薄',
        style
      }});"""

    return f"""const SUBTITLES = {subs_json};

export default {{
  render(ctx, t, duration, lib, beats = [], style = lib.style) {{
    const bg = (style && style.bgStops) ? style.bgStops : {json.dumps(list(bg_stops))};
    const accent = (style && style.accent) ? style.accent : {_js_str(accent)};
    const ink = (style && style.ink) ? style.ink : {_js_str(ink_col)};
    const muted = (style && style.muted) ? style.muted : {_js_str(muted_col)};

    lib.drawGradientSky(ctx, bg, 180);
    lib.drawEditorialGrid(ctx, {{ spacing: 72, opacity: style && style.isLight ? 0.065 : 0.055, style }});
    lib.drawRadialGlow(ctx, lib.W * 0.5, 340, 560, accent, style && style.isLight ? 0.09 : 0.14);

    const introStart = {intro_start:.2f};
    const stageAlpha = easeOutQuart(seg(t, introStart, introStart + 0.5));
    const camZoom = lerp(1.035, 1.0, easeInOutCubic(seg(t, introStart, Math.min(duration * 0.72, introStart + 7.5))));

    if (stageAlpha > 0.01) {{
      ctx.save();
      ctx.globalAlpha = stageAlpha;
      lib.withCamera(ctx, {{ zoom: camZoom, pivotX: lib.W * 0.5, pivotY: 420 }}, () => {{
        lib.drawSourceBadge(ctx, {source_tag}, {{ x: 1790, y: 90, align: 'right', style }});
{body_js}
      }});
      ctx.restore();
    }}

{subtitle_draw_line}
    lib.drawVignette(ctx, style && style.isLight ? 0.10 : 0.28);
  }},
  sfxEvents(duration) {{
    const start = {intro_start:.2f};
    return [
      {{ at: Math.min(duration - 0.5, start + 0.25), type: 'click', gain: 0.44 }},
      {{ at: Math.min(duration - 0.5, start + 1.15), type: 'whoosh', gain: 0.36 }},
      {{ at: Math.min(duration - 0.5, Math.max(start + 2.2, duration * 0.58)), type: 'reveal', gain: 0.46 }},
      {{ at: Math.max(0.5, duration - 1.5), type: 'bass_drop', gain: 0.40 }},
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
