// 跨行业通用 Canvas 2D 动态视觉积木 + 镜头转场引擎（纯浏览器零 Python / 零外部包）
// 支持 6 种动态舞台：荧光笔金句 / 逐步推导 / 正反对比 / 大数字冲击 / 动态柱状图 / 一笔画曲线

const FONT_STACK = '"PingFang SC", "Microsoft YaHei", "Hiragino Sans GB", "Segoe UI", -apple-system, BlinkMacSystemFont, sans-serif';

export const MOTION_TYPES = [
  { id: 'highlight', label: '荧光笔金句', labelEn: 'Highlighter', glyph: '✎' },
  { id: 'steps', label: '逐步推导', labelEn: 'Step Flow', glyph: '↓' },
  { id: 'compare', label: '正反对比', labelEn: 'Compare', glyph: '⇄' },
  { id: 'stat', label: '大数字冲击', labelEn: 'Big Stat', glyph: '99' },
  { id: 'bars', label: '动态柱状图', labelEn: 'Bar Chart', glyph: '▂▆' },
  { id: 'curve', label: '一笔画曲线', labelEn: 'Curve Plot', glyph: '∿' },
  { id: 'none', label: '无动画', labelEn: 'None', glyph: '∅' },
];

export const TRANSITION_TYPES = [
  { id: 'fade', label: '柔滑淡入', labelEn: 'Fade' },
  { id: 'slide_up', label: '向上推入', labelEn: 'Slide Up' },
  { id: 'zoom', label: '缩放推进', labelEn: 'Zoom' },
  { id: 'none', label: '无转场', labelEn: 'Cut' },
];

export const CURVE_PRESETS = [
  { id: 'sine', label: '正弦拱形', xLabel: '0 → π', points: [0, 31, 59, 81, 95, 100, 95, 81, 59, 31, 0] },
  { id: 'growth', label: '增长趋势', xLabel: '周期', points: [10, 16, 26, 40, 58, 76, 89, 97] },
  { id: 'forgetting', label: '遗忘曲线', xLabel: '时间', points: [100, 72, 54, 42, 35, 30, 27, 25] },
  { id: 'dip_rise', label: '先降后升', xLabel: '阶段', points: [65, 48, 32, 24, 38, 62, 82, 96] },
];

export function getMotionLabel(type, isEn = false) {
  const hit = MOTION_TYPES.find(m => m.id === type) || MOTION_TYPES.at(-1);
  return isEn ? hit.labelEn : hit.label;
}

export function createDefaultMotion(type, scene = {}) {
  const visual = String(scene?.visualText || '').trim();
  const nar = String(scene?.narration || '').trim();
  const badge = String(scene?.badge || '').trim();
  const baseText = (visual || nar || badge || '核心要点').slice(0, 28);

  if (type === 'highlight') {
    const parts = baseText.split(/[｜|：:，,、\s]+/).filter(Boolean);
    const keyword = Array.from(parts.at(-1) || baseText).slice(0, 8).join('');
    return { type: 'highlight', text: baseText, keyword };
  }
  if (type === 'steps') {
    const raw = (nar || visual || '').split(/[。！？；;，,→\n]+/).map(s => s.trim()).filter(Boolean);
    const items = raw.length >= 2
      ? raw.slice(0, 3).map(s => s.slice(0, 26))
      : ['第一步：看清核心条件', '第二步：套用关键方法', '第三步：得出清晰结论'];
    return { type: 'steps', items };
  }
  if (type === 'compare') {
    return {
      type: 'compare',
      leftLabel: '常见误区',
      leftText: '凭感觉硬做，容易踩坑漏细节',
      rightLabel: '正确做法',
      rightText: baseText.slice(0, 26) || '按结构拆解，一步到位',
    };
  }
  if (type === 'stat') {
    const numMatch = `${visual} ${nar}`.match(/(\d+(?:\.\d+)?\s*(?:%|倍|万|天|小时|分钟|元|步|个))/);
    const val = numMatch ? numMatch[1].replace(/\s+/g, '') : (visual && visual.length <= 10 ? visual : '3倍');
    return {
      type: 'stat',
      value: val,
      label: (badge || baseText).slice(0, 20),
      percent: 85,
    };
  }
  if (type === 'bars') {
    return {
      type: 'bars',
      items: [
        { label: '传统做法', value: 32, display: '32%' },
        { label: '优化后', value: 88, display: '88%' },
      ],
    };
  }
  if (type === 'curve') {
    const isSine = /sin/i.test(`${visual} ${nar}`);
    const preset = isSine ? CURVE_PRESETS[0] : CURVE_PRESETS[1];
    return {
      type: 'curve',
      title: (visual || badge || preset.label).slice(0, 20),
      xLabel: preset.xLabel,
      yLabel: '',
      points: [...preset.points],
      fill: true,
    };
  }
  return { type: 'none' };
}

function clamp01(v) {
  return Math.max(0, Math.min(1, Number(v) || 0));
}

function easeOutCubic(x) {
  const t = clamp01(x);
  return 1 - Math.pow(1 - t, 3);
}

function easeOutBack(x) {
  const t = clamp01(x);
  const c1 = 1.70158;
  const c3 = c1 + 1;
  return 1 + c3 * Math.pow(t - 1, 3) + c1 * Math.pow(t - 1, 2);
}

function drawRoundedRect(ctx, x, y, w, h, r) {
  const radius = Math.max(0, Math.min(r, w / 2, h / 2));
  ctx.beginPath();
  ctx.moveTo(x + radius, y);
  ctx.arcTo(x + w, y, x + w, y + h, radius);
  ctx.arcTo(x + w, y + h, x, y + h, radius);
  ctx.arcTo(x, y + h, x, y, radius);
  ctx.arcTo(x, y, x + w, y, radius);
  ctx.closePath();
}

function wrapLines(ctx, text, maxWidth, maxLines = 3) {
  const chars = Array.from(String(text || '').trim());
  if (!chars.length) return [];
  const lines = [];
  let line = '';
  for (let i = 0; i < chars.length; i += 1) {
    const ch = chars[i];
    if (ch === '\n') {
      lines.push(line);
      line = '';
      if (lines.length >= maxLines) break;
      continue;
    }
    const next = line + ch;
    if (ctx.measureText(next).width > maxWidth && line) {
      lines.push(line);
      line = ch;
      if (lines.length >= maxLines) break;
    } else {
      line = next;
    }
  }
  if (line && lines.length < maxLines) lines.push(line);
  return lines;
}

// 场景入场转场变换（由调用方在 save/restore 内包裹前景内容）
export function applySceneTransition(ctx, { width, height, sceneElapsedSec, transitionType = 'fade', isStaticPreview = false }) {
  if (isStaticPreview || transitionType === 'none') return;
  const dur = 0.34;
  if (sceneElapsedSec >= dur) return;
  const t = easeOutCubic(sceneElapsedSec / dur);
  if (transitionType === 'fade') {
    ctx.globalAlpha *= t;
  } else if (transitionType === 'slide_up') {
    ctx.globalAlpha *= (0.15 + 0.85 * t);
    ctx.translate(0, (1 - t) * 44);
  } else if (transitionType === 'zoom') {
    ctx.globalAlpha *= (0.20 + 0.80 * t);
    const scale = 0.92 + 0.08 * t;
    ctx.translate(width / 2, height / 2);
    ctx.scale(scale, scale);
    ctx.translate(-width / 2, -height / 2);
  }
}

function resolvePalette(dark, hasMediaBg) {
  const onDark = dark || hasMediaBg;
  return {
    onDark,
    cardBg: hasMediaBg ? 'rgba(8, 12, 22, 0.66)' : (onDark ? 'rgba(255, 255, 255, 0.065)' : 'rgba(15, 23, 42, 0.045)'),
    cardBorder: hasMediaBg ? 'rgba(255, 255, 255, 0.22)' : (onDark ? 'rgba(255, 255, 255, 0.14)' : 'rgba(15, 23, 42, 0.11)'),
    textMain: onDark ? '#f8fafc' : '#0f172a',
    textSub: onDark ? 'rgba(226, 232, 240, 0.72)' : 'rgba(15, 23, 42, 0.62)',
    accent: onDark ? '#facc15' : '#ff2442',
    accentSoft: onDark ? 'rgba(250, 204, 21, 0.22)' : 'rgba(255, 36, 66, 0.14)',
    accentGlow: onDark ? 'rgba(250, 204, 21, 0.42)' : 'rgba(255, 36, 66, 0.28)',
    hlBrush: onDark ? 'rgba(250, 204, 21, 0.30)' : 'rgba(255, 214, 70, 0.62)',
    danger: '#ef4444',
    dangerSoft: onDark ? 'rgba(239, 68, 68, 0.18)' : 'rgba(239, 68, 68, 0.11)',
    success: onDark ? '#34d399' : '#059669',
    successSoft: onDark ? 'rgba(52, 211, 153, 0.18)' : 'rgba(5, 150, 105, 0.11)',
    gridLine: onDark ? 'rgba(255, 255, 255, 0.11)' : 'rgba(15, 23, 42, 0.10)',
    axisLine: onDark ? 'rgba(255, 255, 255, 0.34)' : 'rgba(15, 23, 42, 0.32)',
  };
}

// 1. 荧光笔金句
function drawHighlightMotion(ctx, motion, box, p, pal, isVertical) {
  const text = String(motion.text || '').trim();
  if (!text) return;
  const keyword = String(motion.keyword || '').trim();
  const enter = easeOutCubic(p / 0.24);
  const sweep = easeOutCubic((p - 0.18) / 0.46);

  ctx.save();
  ctx.globalAlpha *= enter;
  ctx.translate(0, (1 - enter) * 18);

  const fs = isVertical ? 40 : 42;
  ctx.font = `800 ${fs}px ${FONT_STACK}`;
  const maxTextW = box.w - 44;
  const lines = wrapLines(ctx, text, maxTextW, 3);
  const lineH = Math.round(fs * 1.48);
  const blockH = lines.length * lineH;
  const startY = box.y + (box.h - blockH) / 2;

  // 轻柔卡片底板（仅在有实景底图时补一层柔和磨砂保证对比度）
  const maxLineW = Math.max(...lines.map(l => ctx.measureText(l).width), 120);
  const padCardX = 34;
  const padCardY = 28;
  const cardW = Math.min(box.w, maxLineW + padCardX * 2);
  const cardH = blockH + padCardY * 2;
  const cardX = box.x + (box.w - cardW) / 2;
  const cardY = startY - padCardY;

  ctx.fillStyle = pal.cardBg;
  ctx.strokeStyle = pal.cardBorder;
  ctx.lineWidth = 1.4;
  drawRoundedRect(ctx, cardX, cardY, cardW, cardH, 22);
  ctx.fill();
  ctx.stroke();

  // 左侧极简强调竖条
  ctx.fillStyle = pal.accent;
  drawRoundedRect(ctx, cardX + 14, cardY + 22, 5, Math.max(24, (cardH - 44) * enter), 3);
  ctx.fill();

  // 跨行精确映射关键词字符范围，即使关键词在换行处折行也能丝滑涂亮两段
  const joinedLines = lines.join('');
  const kwStart = keyword ? joinedLines.indexOf(keyword) : -1;
  const kwEnd = kwStart >= 0 ? kwStart + keyword.length : -1;
  let lineCharOffset = 0;

  ctx.textBaseline = 'middle';
  lines.forEach((line, idx) => {
    const lw = ctx.measureText(line).width;
    const lx = box.x + (box.w - lw) / 2 + 4;
    const ly = startY + idx * lineH + lineH / 2;
    const lineEndOffset = lineCharOffset + line.length;

    if (kwStart >= 0 && sweep > 0) {
      const segStart = Math.max(kwStart, lineCharOffset);
      const segEnd = Math.min(kwEnd, lineEndOffset);
      if (segEnd > segStart) {
        const localStart = segStart - lineCharOffset;
        const localEnd = segEnd - lineCharOffset;
        const beforeW = ctx.measureText(line.slice(0, localStart)).width;
        const kwW = ctx.measureText(line.slice(localStart, localEnd)).width;
        const drawW = (kwW + 12) * sweep;
        ctx.fillStyle = pal.hlBrush;
        drawRoundedRect(ctx, lx + beforeW - 6, ly - fs * 0.54, drawW, fs * 1.08, 10);
        ctx.fill();

        ctx.fillStyle = pal.accent;
        drawRoundedRect(ctx, lx + beforeW - 2, ly + fs * 0.56, kwW * sweep, 4, 2);
        ctx.fill();
      }
    } else if (idx === lines.length - 1 && sweep > 0) {
      ctx.fillStyle = pal.hlBrush;
      drawRoundedRect(ctx, lx - 6, ly - fs * 0.54, (lw + 12) * sweep, fs * 1.08, 10);
      ctx.fill();
      ctx.fillStyle = pal.accent;
      drawRoundedRect(ctx, lx, ly + fs * 0.56, lw * sweep, 4, 2);
      ctx.fill();
    }

    ctx.fillStyle = pal.textMain;
    ctx.fillText(line, lx, ly);
    lineCharOffset = lineEndOffset;
  });

  ctx.restore();
}

// 2. 逐步推导 / 流程图
function drawStepsMotion(ctx, motion, box, p, pal, isVertical) {
  const items = (Array.isArray(motion.items) ? motion.items : []).filter(Boolean).slice(0, 4);
  if (!items.length) return;

  const count = items.length;
  const arrowH = isVertical ? 26 : 20;
  const cardH = Math.min(isVertical ? 84 : 64, Math.floor((box.h - arrowH * (count - 1) - 16) / count));
  const totalH = count * cardH + (count - 1) * arrowH;
  const startY = box.y + (box.h - totalH) / 2;
  const cardW = Math.min(box.w, isVertical ? 600 : 760);
  const cardX = box.x + (box.w - cardW) / 2;
  const stepGap = 0.68 / Math.max(1, count);

  let latestShown = 0;
  for (let i = 0; i < count; i += 1) {
    if (p >= i * stepGap) latestShown = i;
  }

  for (let i = 0; i < count; i += 1) {
    const enterT = clamp01((p - i * stepGap) / 0.20);
    if (enterT <= 0) continue;
    const ease = easeOutCubic(enterT);
    const cy = startY + i * (cardH + arrowH);
    const isLatest = i === latestShown;

    ctx.save();
    ctx.globalAlpha *= ease;
    ctx.translate(0, (1 - ease) * 18);

    ctx.fillStyle = isLatest ? pal.accentSoft : pal.cardBg;
    ctx.strokeStyle = isLatest ? pal.accent : pal.cardBorder;
    ctx.lineWidth = isLatest ? 2 : 1.3;
    drawRoundedRect(ctx, cardX, cy, cardW, cardH, 16);
    ctx.fill();
    ctx.stroke();

    // 序号圆点
    const r = isVertical ? 17 : 15;
    const cx = cardX + 28;
    const midY = cy + cardH / 2;
    ctx.beginPath();
    ctx.arc(cx, midY, r, 0, Math.PI * 2);
    ctx.fillStyle = isLatest ? pal.accent : pal.cardBorder;
    ctx.fill();
    ctx.font = `800 ${isVertical ? 18 : 16}px ${FONT_STACK}`;
    ctx.fillStyle = isLatest ? (pal.onDark ? '#0b1020' : '#ffffff') : pal.textMain;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(String(i + 1), cx, midY + 1);

    // 步骤文案
    ctx.textAlign = 'left';
    const fs = isVertical ? 25 : 22;
    ctx.font = `${isLatest ? 700 : 600} ${fs}px ${FONT_STACK}`;
    const lines = wrapLines(ctx, items[i], cardW - 76, 2);
    const lh = Math.round(fs * 1.28);
    const textStartY = midY - ((lines.length - 1) * lh) / 2;
    ctx.fillStyle = pal.textMain;
    lines.forEach((line, lIdx) => {
      ctx.fillText(line, cardX + 58, textStartY + lIdx * lh);
    });
    ctx.restore();

    // 动态绘制步骤间箭头
    if (i < count - 1) {
      const arrowT = easeOutCubic((p - (i + 0.55) * stepGap) / 0.14);
      if (arrowT > 0) {
        const ax = cardX + cardW / 2;
        const ay1 = cy + cardH + 3;
        const ay2 = ay1 + (arrowH - 8) * arrowT;
        ctx.save();
        ctx.strokeStyle = pal.accent;
        ctx.lineWidth = 2.4;
        ctx.lineCap = 'round';
        ctx.beginPath();
        ctx.moveTo(ax, ay1);
        ctx.lineTo(ax, ay2);
        ctx.stroke();
        if (arrowT > 0.72) {
          ctx.beginPath();
          ctx.moveTo(ax - 6, ay2 - 6);
          ctx.lineTo(ax, ay2);
          ctx.lineTo(ax + 6, ay2 - 6);
          ctx.stroke();
        }
        ctx.restore();
      }
    }
  }
}

// 3. 正反对比卡（误区动态红线划掉 → 正确做法高亮弹出）
function drawCompareMotion(ctx, motion, box, p, pal, isVertical) {
  const leftEnter = easeOutCubic((p - 0.03) / 0.22);
  const strikeT = easeOutCubic((p - 0.26) / 0.22);
  const rightEnter = easeOutBack(clamp01((p - 0.40) / 0.28));
  const rightAlpha = clamp01((p - 0.40) / 0.16);

  const gap = isVertical ? 24 : 28;
  const cards = isVertical
    ? [
        { x: box.x, y: box.y + (box.h - 290) / 2, w: box.w, h: 132 },
        { x: box.x, y: box.y + (box.h - 290) / 2 + 132 + gap, w: box.w, h: 138 },
      ]
    : [
        { x: box.x, y: box.y + (box.h - 210) / 2, w: (box.w - gap) / 2, h: 210 },
        { x: box.x + (box.w - gap) / 2 + gap, y: box.y + (box.h - 210) / 2, w: (box.w - gap) / 2, h: 210 },
      ];

  // 误区卡
  if (leftEnter > 0) {
    const c = cards[0];
    ctx.save();
    ctx.globalAlpha *= leftEnter * (1 - strikeT * 0.24);
    ctx.translate((1 - leftEnter) * -22, 0);

    ctx.fillStyle = pal.cardBg;
    ctx.strokeStyle = pal.danger;
    ctx.lineWidth = 1.6;
    drawRoundedRect(ctx, c.x, c.y, c.w, c.h, 18);
    ctx.fill();
    ctx.stroke();

    // 红色 ✕ 标签
    const badgeLabel = `✕  ${motion.leftLabel || '常见误区'}`;
    ctx.font = `700 ${isVertical ? 19 : 18}px ${FONT_STACK}`;
    const bw = ctx.measureText(badgeLabel).width + 24;
    ctx.fillStyle = pal.dangerSoft;
    drawRoundedRect(ctx, c.x + 20, c.y + 18, bw, 32, 999);
    ctx.fill();
    ctx.fillStyle = pal.danger;
    ctx.textBaseline = 'middle';
    ctx.fillText(badgeLabel, c.x + 32, c.y + 34);

    // 误区内容 + 动态红线划掉
    const fs = isVertical ? 26 : 24;
    ctx.font = `600 ${fs}px ${FONT_STACK}`;
    const lines = wrapLines(ctx, motion.leftText || '', c.w - 44, 2);
    const lh = Math.round(fs * 1.35);
    const ty0 = c.y + 70;
    ctx.fillStyle = pal.textSub;
    lines.forEach((line, idx) => {
      const ly = ty0 + idx * lh;
      ctx.fillText(line, c.x + 22, ly);
      if (strikeT > 0) {
        const lw = ctx.measureText(line).width;
        ctx.strokeStyle = pal.danger;
        ctx.lineWidth = 3.2;
        ctx.lineCap = 'round';
        ctx.beginPath();
        ctx.moveTo(c.x + 18, ly);
        ctx.lineTo(c.x + 18 + (lw + 8) * strikeT, ly);
        ctx.stroke();
      }
    });
    ctx.restore();
  }

  // 正确做法卡
  if (rightAlpha > 0) {
    const c = cards[1];
    ctx.save();
    ctx.globalAlpha *= rightAlpha;
    const cx = c.x + c.w / 2;
    const cy = c.y + c.h / 2;
    const sc = 0.90 + 0.10 * rightEnter;
    ctx.translate(cx, cy);
    ctx.scale(sc, sc);
    ctx.translate(-cx, -cy);

    ctx.shadowColor = pal.accentGlow;
    ctx.shadowBlur = 24;
    ctx.fillStyle = pal.successSoft;
    ctx.strokeStyle = pal.success;
    ctx.lineWidth = 2.2;
    drawRoundedRect(ctx, c.x, c.y, c.w, c.h, 18);
    ctx.fill();
    ctx.shadowColor = 'transparent';
    ctx.stroke();

    const badgeLabel = `✓  ${motion.rightLabel || '正确做法'}`;
    ctx.font = `700 ${isVertical ? 19 : 18}px ${FONT_STACK}`;
    const bw = ctx.measureText(badgeLabel).width + 24;
    ctx.fillStyle = pal.success;
    drawRoundedRect(ctx, c.x + 20, c.y + 18, bw, 32, 999);
    ctx.fill();
    ctx.fillStyle = '#ffffff';
    ctx.textBaseline = 'middle';
    ctx.fillText(badgeLabel, c.x + 32, c.y + 34);

    const fs = isVertical ? 28 : 25;
    ctx.font = `800 ${fs}px ${FONT_STACK}`;
    const lines = wrapLines(ctx, motion.rightText || '', c.w - 44, 2);
    const lh = Math.round(fs * 1.35);
    const ty0 = c.y + 74;
    ctx.fillStyle = pal.textMain;
    lines.forEach((line, idx) => {
      ctx.fillText(line, c.x + 22, ty0 + idx * lh);
    });
    ctx.restore();
  }
}

// 4. 大数字冲击（数值从 0 平滑滚动 + 进度条填满）
function drawStatMotion(ctx, motion, box, p, pal, isVertical) {
  const rawVal = String(motion.value || '').trim();
  if (!rawVal) return;
  const enter = easeOutCubic(p / 0.22);
  const countT = easeOutCubic((p - 0.06) / 0.56);
  const popScale = 0.86 + 0.14 * easeOutBack(clamp01(p / 0.34));

  // 解析可滚动数字（如 85%、3.5倍、2）
  const m = rawVal.match(/^([^0-9.-]*)(-?\d+(?:\.\d+)?)(.*)$/);
  let displayVal = rawVal;
  if (m) {
    const [, prefix, numStr, suffix] = m;
    const target = Number(numStr);
    const decimals = numStr.includes('.') ? numStr.split('.')[1].length : 0;
    const cur = target * countT;
    displayVal = `${prefix}${decimals > 0 ? cur.toFixed(decimals) : Math.round(cur)}${suffix}`;
  }

  const cardW = Math.min(box.w, isVertical ? 560 : 640);
  const cardH = isVertical ? 268 : 226;
  const cardX = box.x + (box.w - cardW) / 2;
  const cardY = box.y + (box.h - cardH) / 2;

  ctx.save();
  ctx.globalAlpha *= enter;
  ctx.fillStyle = pal.cardBg;
  ctx.strokeStyle = pal.cardBorder;
  ctx.lineWidth = 1.4;
  drawRoundedRect(ctx, cardX, cardY, cardW, cardH, 24);
  ctx.fill();
  ctx.stroke();

  // 巨型数字
  const numFs = Array.from(rawVal).length > 6 ? (isVertical ? 64 : 58) : (isVertical ? 88 : 80);
  ctx.save();
  const cx = cardX + cardW / 2;
  const numY = cardY + cardH * 0.40;
  ctx.translate(cx, numY);
  ctx.scale(popScale, popScale);
  ctx.font = `900 ${numFs}px ${FONT_STACK}`;
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.shadowColor = pal.accentGlow;
  ctx.shadowBlur = 28;
  ctx.fillStyle = pal.accent;
  ctx.fillText(displayVal, 0, 0);
  ctx.restore();

  // 说明标签
  const label = String(motion.label || '').trim();
  if (label) {
    ctx.font = `700 ${isVertical ? 24 : 22}px ${FONT_STACK}`;
    ctx.fillStyle = pal.textMain;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(label, cx, cardY + cardH * 0.69);
  }

  // 动态进度条
  const barW = cardW - 84;
  const barX = cardX + 42;
  const barY = cardY + cardH - 36;
  const pct = Math.max(10, Math.min(100, Number(motion.percent) || 82)) / 100;
  ctx.fillStyle = pal.gridLine;
  drawRoundedRect(ctx, barX, barY, barW, 10, 999);
  ctx.fill();
  const fillW = Math.max(10, barW * pct * countT);
  ctx.fillStyle = pal.accent;
  drawRoundedRect(ctx, barX, barY, fillW, 10, 999);
  ctx.fill();

  ctx.restore();
}

// 5. 动态柱状图
function drawBarsMotion(ctx, motion, box, p, pal, isVertical) {
  const items = (Array.isArray(motion.items) ? motion.items : []).slice(0, 4);
  if (items.length < 2) return;
  const maxVal = Math.max(...items.map(i => Number(i.value) || 0), 1);

  const cardW = Math.min(box.w, isVertical ? 580 : 720);
  const cardH = isVertical ? 320 : 256;
  const cardX = box.x + (box.w - cardW) / 2;
  const cardY = box.y + (box.h - cardH) / 2;

  ctx.save();
  ctx.fillStyle = pal.cardBg;
  ctx.strokeStyle = pal.cardBorder;
  ctx.lineWidth = 1.4;
  drawRoundedRect(ctx, cardX, cardY, cardW, cardH, 22);
  ctx.fill();
  ctx.stroke();

  const plotX = cardX + 42;
  const plotW = cardW - 84;
  const plotTop = cardY + 56;
  const plotBottom = cardY + cardH - 54;
  const plotH = plotBottom - plotTop;

  // 参考横线
  ctx.strokeStyle = pal.gridLine;
  ctx.lineWidth = 1;
  for (let g = 0; g <= 3; g += 1) {
    const gy = plotTop + (plotH * g) / 3;
    ctx.beginPath();
    ctx.moveTo(plotX, gy);
    ctx.lineTo(plotX + plotW, gy);
    ctx.stroke();
  }

  const slotW = plotW / items.length;
  const barW = Math.min(76, Math.round(slotW * 0.48));
  items.forEach((item, idx) => {
    const val = Math.max(0, Number(item.value) || 0);
    const isMax = val >= maxVal * 0.99;
    const grow = easeOutBack(clamp01((p - idx * 0.10 - 0.06) / 0.44));
    const h = Math.max(6, (val / maxVal) * plotH * grow);
    const bx = plotX + idx * slotW + (slotW - barW) / 2;
    const by = plotBottom - h;

    ctx.save();
    if (isMax) {
      ctx.shadowColor = pal.accentGlow;
      ctx.shadowBlur = 18;
    }
    ctx.fillStyle = isMax ? pal.accent : (pal.onDark ? 'rgba(148, 163, 184, 0.55)' : 'rgba(100, 116, 139, 0.45)');
    drawRoundedRect(ctx, bx, by, barW, h, 10);
    ctx.fill();
    ctx.restore();

    // 顶数值
    const dispAlpha = clamp01((p - idx * 0.10 - 0.22) / 0.20);
    ctx.save();
    ctx.globalAlpha *= dispAlpha;
    ctx.font = `800 ${isVertical ? 22 : 20}px ${FONT_STACK}`;
    ctx.fillStyle = isMax ? pal.accent : pal.textMain;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'bottom';
    ctx.fillText(String(item.display || val), bx + barW / 2, by - 8);
    ctx.restore();

    // 底标签
    ctx.font = `600 ${isVertical ? 19 : 17}px ${FONT_STACK}`;
    ctx.fillStyle = pal.textSub;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'top';
    ctx.fillText(String(item.label || ''), bx + barW / 2, plotBottom + 12);
  });

  ctx.restore();
}

// Catmull-Rom 平滑曲线重采样（让任意 5~12 个控制点都能画出电影级丝滑曲线）
function sampleSmoothCurve(points, samplesCount = 72) {
  const n = points.length;
  if (n < 2) return [];
  const res = [];
  for (let i = 0; i <= samplesCount; i += 1) {
    const u = (i / samplesCount) * (n - 1);
    const seg = Math.min(n - 2, Math.floor(u));
    const t = u - seg;
    const p0 = points[Math.max(0, seg - 1)];
    const p1 = points[seg];
    const p2 = points[Math.min(n - 1, seg + 1)];
    const p3 = points[Math.min(n - 1, seg + 2)];
    const t2 = t * t;
    const t3 = t2 * t;
    const y = 0.5 * (
      (2 * p1)
      + (-p0 + p2) * t
      + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2
      + (-p0 + 3 * p1 - 3 * p2 + p3) * t3
    );
    res.push({ nx: i / samplesCount, ny: Math.max(0, Math.min(100, y)) / 100 });
  }
  return res;
}

// 6. 一笔画曲线 + 面积渐隐涂色
function drawCurveMotion(ctx, motion, box, p, pal, isVertical) {
  const rawPts = Array.isArray(motion.points) && motion.points.length >= 4
    ? motion.points
    : [12, 24, 42, 66, 84, 94];

  const cardW = Math.min(box.w, isVertical ? 600 : 760);
  const cardH = isVertical ? 320 : 254;
  const cardX = box.x + (box.w - cardW) / 2;
  const cardY = box.y + (box.h - cardH) / 2;

  const axisT = easeOutCubic(p / 0.22);
  const drawT = easeOutCubic((p - 0.14) / 0.68);

  ctx.save();
  ctx.fillStyle = pal.cardBg;
  ctx.strokeStyle = pal.cardBorder;
  ctx.lineWidth = 1.4;
  drawRoundedRect(ctx, cardX, cardY, cardW, cardH, 22);
  ctx.fill();
  ctx.stroke();

  // 标题
  if (motion.title) {
    ctx.font = `700 ${isVertical ? 21 : 19}px ${FONT_STACK}`;
    ctx.fillStyle = pal.textMain;
    ctx.textAlign = 'left';
    ctx.textBaseline = 'top';
    ctx.fillText(String(motion.title), cardX + 26, cardY + 18);
  }

  const plotX = cardX + 40;
  const plotW = cardW - 80;
  const plotTop = cardY + (motion.title ? 60 : 38);
  const plotBottom = cardY + cardH - 44;
  const plotH = plotBottom - plotTop;

  // 极简虚线参考网
  ctx.save();
  ctx.strokeStyle = pal.gridLine;
  ctx.lineWidth = 1;
  ctx.setLineDash([5, 5]);
  for (let g = 0; g < 3; g += 1) {
    const gy = plotTop + (plotH * g) / 3;
    ctx.beginPath();
    ctx.moveTo(plotX, gy);
    ctx.lineTo(plotX + plotW, gy);
    ctx.stroke();
  }
  ctx.restore();

  // X / Y 轴动态伸展
  ctx.strokeStyle = pal.axisLine;
  ctx.lineWidth = 2;
  ctx.lineCap = 'round';
  ctx.beginPath();
  ctx.moveTo(plotX, plotBottom);
  ctx.lineTo(plotX + plotW * axisT, plotBottom);
  ctx.moveTo(plotX, plotBottom);
  ctx.lineTo(plotX, plotBottom - plotH * axisT);
  ctx.stroke();

  if (motion.xLabel) {
    ctx.font = `600 ${isVertical ? 16 : 15}px ${FONT_STACK}`;
    ctx.fillStyle = pal.textSub;
    ctx.textAlign = 'right';
    ctx.textBaseline = 'top';
    ctx.fillText(String(motion.xLabel), plotX + plotW, plotBottom + 10);
  }

  // 一笔画平滑曲线
  const sampled = sampleSmoothCurve(rawPts, 72);
  const visibleCount = Math.max(2, Math.floor(sampled.length * drawT));
  if (drawT > 0.01 && sampled.length >= 2) {
    const pts = sampled.slice(0, visibleCount).map(pt => ({
      x: plotX + pt.nx * plotW,
      y: plotBottom - pt.ny * (plotH - 12) - 4,
    }));

    // 下方面积渐隐涂色
    if (motion.fill !== false) {
      const areaGrad = ctx.createLinearGradient(0, plotTop, 0, plotBottom);
      areaGrad.addColorStop(0, pal.accentSoft);
      areaGrad.addColorStop(1, 'transparent');
      ctx.beginPath();
      ctx.moveTo(pts[0].x, plotBottom);
      pts.forEach(pt => ctx.lineTo(pt.x, pt.y));
      ctx.lineTo(pts.at(-1).x, plotBottom);
      ctx.closePath();
      ctx.fillStyle = areaGrad;
      ctx.fill();
    }

    // 发光曲线主笔触
    ctx.save();
    ctx.strokeStyle = pal.accent;
    ctx.lineWidth = 4.2;
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    ctx.shadowColor = pal.accentGlow;
    ctx.shadowBlur = 16;
    ctx.beginPath();
    ctx.moveTo(pts[0].x, pts[0].y);
    for (let i = 1; i < pts.length; i += 1) ctx.lineTo(pts[i].x, pts[i].y);
    ctx.stroke();

    // 笔尖发光定位圆点
    const tip = pts.at(-1);
    ctx.beginPath();
    ctx.arc(tip.x, tip.y, 11, 0, Math.PI * 2);
    ctx.fillStyle = pal.accentSoft;
    ctx.fill();
    ctx.beginPath();
    ctx.arc(tip.x, tip.y, 5.5, 0, Math.PI * 2);
    ctx.fillStyle = pal.accent;
    ctx.fill();
    ctx.restore();
  }

  ctx.restore();
}

export function drawMotionGraphic(ctx, {
  motion,
  box,
  sceneElapsedSec = 0,
  sceneDurationSec = 3,
  dark = true,
  hasMediaBg = false,
  isVertical = true,
  isStaticPreview = false,
}) {
  if (!motion || typeof motion !== 'object' || !motion.type || motion.type === 'none') return false;
  // 静止停在首帧 00:00 预览编辑时，直接展示 86% 成形状态让用户一眼看到图形；真实播放或导出 MP4 时从 0% 完整演进
  const p = isStaticPreview
    ? 0.88
    : clamp01(sceneElapsedSec / Math.max(0.5, sceneDurationSec));
  const pal = resolvePalette(dark, hasMediaBg);

  if (motion.type === 'highlight') {
    drawHighlightMotion(ctx, motion, box, p, pal, isVertical);
    return true;
  }
  if (motion.type === 'steps') {
    drawStepsMotion(ctx, motion, box, p, pal, isVertical);
    return true;
  }
  if (motion.type === 'compare') {
    drawCompareMotion(ctx, motion, box, p, pal, isVertical);
    return true;
  }
  if (motion.type === 'stat') {
    drawStatMotion(ctx, motion, box, p, pal, isVertical);
    return true;
  }
  if (motion.type === 'bars') {
    drawBarsMotion(ctx, motion, box, p, pal, isVertical);
    return true;
  }
  if (motion.type === 'curve') {
    drawCurveMotion(ctx, motion, box, p, pal, isVertical);
    return true;
  }
  return false;
}
