/**
 * Automated DOM bounding-box QC: safe-area overflow, subtitle band intrusion, text overlap,
 * freeze-frame detection, and visual richness / anti-hollow-card heuristics.
 */

export const DOM_INSPECT_SCRIPT = `(() => {
  function isVisible(el) {
    let cur = el;
    while (cur && cur.nodeType === 1) {
      const cs = window.getComputedStyle(cur);
      if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity || '1') <= 0.08) {
        return false;
      }
      cur = cur.parentElement;
    }
    return true;
  }
  function describeEl(el) {
    if (!el || el.nodeType !== 1) return '';
    const tag = (el.tagName || '').toLowerCase();
    const id = el.id ? '#' + el.id : '';
    const clsRaw = typeof el.className === 'string' ? el.className.trim() : '';
    const cls = clsRaw ? '.' + clsRaw.split(/\\s+/).slice(0, 1).join('.') : '';
    if (id && cls) return id + cls;
    if (id) return id;
    if (cls) return tag + cls;
    return tag;
  }
  function findPositionedBottomAncestor(el) {
    let cur = el;
    while (cur && cur.nodeType === 1 && cur !== document.body && cur !== document.documentElement) {
      const clsStr = typeof cur.className === 'string' ? cur.className : '';
      const isStageRoot = cur.id === 'stage'
        || cur.id === 'ordo-backdrop'
        || cur.hasAttribute('data-ordo-cue')
        || cur.hasAttribute('data-ordo-backdrop')
        || /\\b(?:stage|ordo-cue|ordo-backdrop)\\b/.test(clsStr);
      if (!isStageRoot) {
        const cs = window.getComputedStyle(cur);
        if (cs.position === 'absolute' || cs.position === 'fixed') {
          const bottomPx = parseFloat(cs.bottom);
          if (Number.isFinite(bottomPx) && bottomPx < 175) {
            return {
              selector: describeEl(cur),
              position: cs.position,
              bottom: cs.bottom,
            };
          }
        }
      }
      cur = cur.parentElement;
    }
    return null;
  }
  const boxes = [];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let node;
  while ((node = walker.nextNode())) {
    const txt = (node.nodeValue || '').replace(/\\s+/g, ' ').trim();
    if (!txt) continue;
    const parent = node.parentElement;
    if (!parent) continue;
    const tag = (parent.tagName || '').toUpperCase();
    if (tag === 'SCRIPT' || tag === 'STYLE' || tag === 'TITLE' || tag === 'DEFS') continue;
    if (!isVisible(parent)) continue;
    const range = document.createRange();
    range.selectNodeContents(node);
    const rects = range.getClientRects();
    let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    for (const r of rects) {
      if (r.width < 2 || r.height < 2) continue;
      if (r.left < minX) minX = r.left;
      if (r.top < minY) minY = r.top;
      if (r.right > maxX) maxX = r.right;
      if (r.bottom > maxY) maxY = r.bottom;
    }
    if (!Number.isFinite(minX) || (maxX - minX) < 2 || (maxY - minY) < 2) continue;
    const isHostSub = Boolean(parent.closest('[data-ordo-host-subtitle="true"]'));
    const isSub = Boolean(parent.closest('[data-ordo-subtitle="true"]'));
    const absBottom = (!isSub && !isHostSub) ? findPositionedBottomAncestor(parent) : null;
    const ownerEl = parent.closest('[id], [class]') || parent;
    boxes.push({
      text: txt.slice(0, 64),
      x: Math.round(minX),
      y: Math.round(minY),
      w: Math.round(maxX - minX),
      h: Math.round(maxY - minY),
      isSub,
      isHostSub,
      selector: absBottom?.selector || describeEl(ownerEl),
      absBottom,
    });
  }

  // Visual richness & anti-hollow-card inspection
  let svgGraphicCount = 0;
  let svgCoverageArea = 0;
  document.querySelectorAll('svg').forEach((svg) => {
    if (!isVisible(svg) || svg.closest('[data-ordo-subtitle="true"]')) return;
    const r = svg.getBoundingClientRect();
    if (r.width >= 120 && r.height >= 80) {
      const shapes = svg.querySelectorAll('path, circle, ellipse, rect, polygon, polyline, line');
      let visShapes = 0;
      shapes.forEach((sh) => {
        if (!isVisible(sh)) return;
        const sr = sh.getBoundingClientRect();
        if (sr.width >= 10 || sr.height >= 10) visShapes += 1;
      });
      svgGraphicCount += visShapes;
      if (visShapes >= 2) svgCoverageArea += r.width * r.height;
    }
  });
  let hasCanvas = false;
  document.querySelectorAll('canvas').forEach((cv) => {
    if (!isVisible(cv)) return;
    const r = cv.getBoundingClientRect();
    if (r.width >= 240 && r.height >= 140) hasCanvas = true;
  });
  let hollowCardCount = 0;
  const stageArea = Math.max(1, window.innerWidth * window.innerHeight);
  document.querySelectorAll('div, section, article').forEach((el) => {
    if (!isVisible(el) || el.closest('[data-ordo-subtitle="true"]')) return;
    const r = el.getBoundingClientRect();
    const area = r.width * r.height;
    if (area < 45000 || area > stageArea * 0.42 || r.height < 220) return;
    const cs = window.getComputedStyle(el);
    const hasBorder = (parseFloat(cs.borderTopWidth || '0') > 0 && cs.borderTopColor !== 'rgba(0, 0, 0, 0)')
      || (parseFloat(cs.borderLeftWidth || '0') > 0 && cs.borderLeftColor !== 'rgba(0, 0, 0, 0)');
    const hasBg = cs.backgroundColor && cs.backgroundColor !== 'rgba(0, 0, 0, 0)' && cs.backgroundColor !== 'transparent';
    if (!hasBorder && !hasBg) return;
    if (el.querySelector('svg, canvas, img')) return;
    let textArea = 0;
    for (const b of boxes) {
      if (b.isSub) continue;
      if (b.x >= r.left - 4 && b.x + b.w <= r.right + 4 && b.y >= r.top - 4 && b.y + b.h <= r.bottom + 4) {
        textArea += b.w * b.h;
      }
    }
    if (textArea > 0 && (textArea / area) < 0.16) {
      hollowCardCount += 1;
    }
  });
  return {
    boxes,
    visualStats: {
      svgGraphicCount,
      svgCoverageRatio: Number(Math.min(1, svgCoverageArea / stageArea).toFixed(3)),
      hasCanvas,
      hollowCardCount,
    },
  };
})()`;

export function mergeSameLineBoxes(list) {
  if (!Array.isArray(list) || list.length <= 1) return Array.isArray(list) ? list : [];
  const sorted = [...list].sort((a, b) => (a.y - b.y) || (a.x - b.x));
  const groups = [];
  for (const box of sorted) {
    const bCy = box.y + box.h / 2;
    const match = groups.find((g) => {
      const gCy = g.y + g.h / 2;
      const sameRow = Math.abs(bCy - gCy) <= Math.max(14, Math.min(g.h, box.h) * 0.65);
      if (!sameRow) return false;
      const hGap = Math.max(0, box.x - (g.x + g.w), g.x - (box.x + box.w));
      const sameSelector = Boolean(g.selector && box.selector && g.selector === box.selector);
      return hGap <= 48 || sameSelector;
    });
    if (match) {
      const right = Math.max(match.x + match.w, box.x + box.w);
      const bottom = Math.max(match.y + match.h, box.y + box.h);
      match.x = Math.min(match.x, box.x);
      match.y = Math.min(match.y, box.y);
      match.w = right - match.x;
      match.h = bottom - match.y;
      match.text = `${match.text}${box.text}`.slice(0, 48);
      if (!match.absBottom && box.absBottom) match.absBottom = box.absBottom;
      if (!match.selector && box.selector) match.selector = box.selector;
    } else {
      groups.push({ ...box });
    }
  }
  return groups;
}

export function evaluateDomQcSamples(samples, { width, height, hasSubtitles, hideSubtitles = false, cssSyntaxErrors = [], isLandscape, visualMode = 'auto', freezeDiffs, avgFrameMs, maxFrameMs }) {
  const issues = [];
  const warnings = [];
  const seenKeys = new Set();
  let capturedTextCount = 0;
  let hostSubVisibleCount = 0;

  for (const err of cssSyntaxErrors) {
    issues.push({
      code: 'CSS_SYNTAX_ERROR',
      userMessage: '样式代码存在括号未闭合的小错误，建议点一键修复自动补全',
      message: err,
      fixHint: err,
    });
  }

  const subBandRatio = isLandscape ? 0.84 : 0.80;
  const hostSubMinY = Math.round(height * (isLandscape ? 0.78 : 0.74));
  const hostSubMaxBottom = height - 4;

  for (const sample of samples) {
    const tLabel = sample.t.toFixed(2);
    const tShort = sample.t.toFixed(1);
    const allBoxes = sample.boxes || [];
    if (allBoxes.length > capturedTextCount) capturedTextCount = allBoxes.length;
    if (allBoxes.some((b) => b.isHostSub && b.y >= hostSubMinY && b.y + b.h <= hostSubMaxBottom && b.w > 10)) {
      hostSubVisibleCount += 1;
    }
    const nonSub = allBoxes.filter((b) => !b.isSub);

    // 1. Safe-area overflow (group fragmented inline text on same line)
    const overflowBoxes = nonSub.filter((b) => b.x < 10 || b.y < 10 || b.x + b.w > width - 10 || b.y + b.h > height - 10);
    for (const b of mergeSameLineBoxes(overflowBoxes)) {
      const key = `SAFE:${b.selector || b.text}:${Math.round(b.y / 24)}`;
      if (!seenKeys.has(key)) {
        seenKeys.add(key);
        const selPart = b.selector ? `, 元素=${b.selector}` : '';
        const fixMsg = `t=${tLabel}s 文字「${b.text}」超出画面安全区 (box=${b.x},${b.y},${b.w}x${b.h}${selPart})`;
        issues.push({
          code: 'SAFE_AREA_OVERFLOW',
          userMessage: `第 ${tShort} 秒：文字「${b.text}」贴近或超出画面边缘，建议往里收一点`,
          message: fixMsg,
          fixHint: fixMsg,
          boxes: [{ text: b.text, x: b.x, y: b.y, w: b.w, h: b.h }],
        });
      }
    }

    // 2. Subtitle band intrusion on both 16:9 and 9:16 when subtitles are visible
    if (hasSubtitles && !hideSubtitles) {
      const subBandBoxes = nonSub.filter((b) => b.y + b.h > height * subBandRatio);
      for (const b of mergeSameLineBoxes(subBandBoxes)) {
        const key = `SUBBAND:${b.selector || b.text}:${Math.round(b.y / 24)}`;
        if (!seenKeys.has(key)) {
          seenKeys.add(key);
          const selPart = b.selector ? `, 元素=${b.selector}` : '';
          const minBottomPx = isLandscape ? 180 : 380;
          const absHint = b.absBottom
            ? `；检测到 ${b.absBottom.selector} 使用了 position:${b.absBottom.position} (bottom:${b.absBottom.bottom})，它会无视父容器底部留白，请改为 bottom >= ${minBottomPx}px 或取消绝对定位放回 Grid/Flex 正常流（不要只缩小字号）`
            : '';
          const fixMsg = `t=${tLabel}s 文字「${b.text}」侵入底部字幕带 (bottom=${b.y + b.h} > ${Math.round(height * subBandRatio)}, box=${b.x},${b.y},${b.w}x${b.h}${selPart})${absHint}`;
          issues.push({
            code: 'SUBTITLE_BAND_POLLUTION',
            userMessage: `第 ${tShort} 秒：文字「${b.text}」位置偏低，可能会被底部字幕挡住`,
            message: fixMsg,
            fixHint: fixMsg,
            boxes: [{ text: b.text, x: b.x, y: b.y, w: b.w, h: b.h }],
          });
        }
      }
    }

    // 3. Pairwise text overlap detection (non-subtitle visible text)
    for (let i = 0; i < nonSub.length; i++) {
      const a = nonSub[i];
      for (let j = i + 1; j < nonSub.length; j++) {
        const b = nonSub[j];
        const ox = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x);
        const oy = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y);
        if (ox <= 6 || oy <= 6) continue;
        const inter = ox * oy;
        const minArea = Math.max(1, Math.min(a.w * a.h, b.w * b.h));
        if (inter / minArea > 0.14) {
          const key = `OV:${a.text}|${b.text}`;
          if (!seenKeys.has(key)) {
            seenKeys.add(key);
            const selA = a.selector ? `[${a.selector}]` : '';
            const selB = b.selector ? `[${b.selector}]` : '';
            const fixMsg = `t=${tLabel}s 文字「${a.text}」${selA}与「${b.text}」${selB}发生重叠 (box=${a.x},${a.y},${a.w}x${a.h} vs ${b.x},${b.y},${b.w}x${b.h})`;
            issues.push({
              code: 'TEXT_OVERLAP',
              userMessage: `第 ${tShort} 秒：「${a.text}」与「${b.text}」两段文字有重叠`,
              message: fixMsg,
              fixHint: fixMsg,
              boxes: [
                { text: a.text, x: a.x, y: a.y, w: a.w, h: a.h },
                { text: b.text, x: b.x, y: b.y, w: b.w, h: b.h },
              ],
            });
          }
        }
      }
    }
  }

  // 4. Freeze-frame check (only if all frames across entire duration look identical)
  if (
    freezeDiffs.diff02_05 < 0.002 &&
    freezeDiffs.diff05_08 < 0.002 &&
    freezeDiffs.diff02_08 < 0.002
  ) {
    issues.push({
      code: 'FREEZE_FRAME',
      userMessage: '画面长时间几乎静止，建议增加随时间推进的动态变化',
      message: '画面在多个采样时刻几乎完全静止，请加入随 t 推进的动画变化。',
      fixHint: '画面在多个采样时刻几乎完全静止，请加入随 t 推进的动画变化。',
    });
  }

  // 5. Host subtitle visibility gate on both 16:9 and 9:16 when subtitles are expected
  if (hasSubtitles && !hideSubtitles && hostSubVisibleCount === 0) {
    issues.push({
      code: 'SUBTITLE_MISSING',
      userMessage: '底部字幕未能正常显示，建议点一键修复恢复安全区布局',
      message: '底部托管字幕未在画面安全带内渲染显示，请检查样式是否污染全局布局。',
      fixHint: '底部托管字幕未在画面安全带内渲染显示，请检查样式是否污染全局布局。',
    });
  }

  // 6. Anti-hollow-card & visual stage richness soft warning (never blocks render, lets user 1-click fix)
  if (samples.length > 0) {
    const midSamples = samples.slice(1, Math.max(2, samples.length));
    const maxSvgShapes = Math.max(0, ...samples.map((s) => Number(s.visualStats?.svgGraphicCount || 0)));
    const anyCanvas = samples.some((s) => Boolean(s.visualStats?.hasCanvas));
    const maxHollowCards = Math.max(0, ...midSamples.map((s) => Number(s.visualStats?.hollowCardCount || 0)));
    const normMode = String(visualMode || 'auto').trim().toLowerCase();

    if (maxHollowCards >= 3 && maxSvgShapes < 4 && !anyCanvas) {
      const fixMsg = `检测到 ${maxHollowCards} 个大面积空心文字卡片且缺少 SVG/Canvas 动态图形主体。请彻底删除并排空心卡片网格，改用全屏无框动态舞台（<svg> / <canvas> 动态演进、OrdoMotion.camera 运镜、或 OrdoMotion.sketchLine 手绘笔迹）。`;
      warnings.push({
        code: 'LAZY_CARD_LAYOUT',
        userMessage: '画面偏像多个空心文字卡片，缺少真正的动态图形演进；建议点「一键按清单修复」改为无框动态舞台',
        message: fixMsg,
        fixHint: fixMsg,
      });
    } else if (
      (
        normMode === 'simulation_stage'
        || normMode === 'architecture_flow'
        || normMode === 'geometry_proof'
        || normMode === 'timeline_journey'
        || normMode === 'editorial_infographic'
        || normMode === 'anatomy_exploded'
        || normMode === 'poetic_atmosphere'
        || normMode === 'spatial_map_trace'
        || normMode === 'optical_light_field'
        || normMode === 'strategy_matrix'
        || normMode === 'precision_blueprint'
        || normMode === 'radial_data_sculpt'
        || normMode === 'archival_dossier'
      ) && maxSvgShapes < 3 && !anyCanvas
    ) {
      const modeHintMap = {
        architecture_flow: '请使用全屏 <svg> 绘制分层拓扑节点、曲线连线与随时间流动的数据包脉冲，避免退化为静态文字方框',
        geometry_proof: '请使用全屏 <svg> 绘制坐标系网格、函数曲线或可变换向量/面积块，并用 drawStroke/spring 呈现几何推演',
        timeline_journey: '请使用宽幅 <svg> 绘制横向时间轴轨道、里程碑节点与推进游标，避免退化为多列静态文字卡片',
        editorial_infographic: '请使用占舞台 65%+ 面积的 <svg>/<canvas> 图表（瀑布条、折线图或排行柱图）并用细引线标注数据节点',
        anatomy_exploded: '请使用全屏 <svg> 绘制 3–5 层等距立体透视薄片与垂直穿透路径，呈现分层拉开动效',
        poetic_atmosphere: '请使用全屏 <canvas>/<svg> 结合 OrdoMotion.drawSmokeRibbon / drawBokehField / drawLightBeam 呈现光影意境',
        spatial_map_trace: '请使用全屏 <canvas>/<svg> 绘制地形等高线（OrdoMotion.drawContourLines）与动态虚线轨迹描边',
        optical_light_field: '请使用全屏 <canvas> 结合 OrdoMotion.drawLightBeam / drawBokehField 呈现丁达尔光束与光学散景景深',
        strategy_matrix: '请使用全屏 <svg> 绘制 2×2 精密策略坐标象限与沿贝塞尔轨迹跃迁的标的点及残影',
        precision_blueprint: '请使用全屏 <svg> 绘制精密剖面线框、尺寸双箭头标注与同心机械/建筑结构图',
        radial_data_sculpt: '请使用全屏 <svg>/<canvas> 绘制同心弧形数据环、声波干涉谱或热力矩阵雕塑',
        archival_dossier: '请使用微斜透视档案卷宗配 <svg> 荧光笔扫画（highlightSweep）与红圈/放大镜证据特写',
        simulation_stage: '请使用全屏 <svg> 或 <canvas> 绘制随时间 t 真实运动的物理/现象仿真舞台并搭配 OrdoMotion.camera 运镜',
      };
      const modeHint = modeHintMap[normMode] || modeHintMap.simulation_stage;
      const fixMsg = `本段镜头配方设定为 ${normMode}，但未检测到足够的 SVG/Canvas 动态图形主体（svgGraphicCount=${maxSvgShapes}）。${modeHint}，不要退化为纯文字卡片。`;
      warnings.push({
        code: 'MISSING_VISUAL_STAGE',
        userMessage: '本段设定为动态图形舞台，但目前偏纯文字；建议点「一键按清单修复」补足动态图形演绎',
        message: fixMsg,
        fixHint: fixMsg,
      });
    }
  }

  return {
    passed: issues.length === 0,
    engine: 'html-svg-cdp',
    issues,
    warnings,
    freezeDiffs,
    capturedTextCount,
    perfMetrics: {
      avgFrameMs: Number(avgFrameMs.toFixed(1)),
      maxFrameMs: Number(maxFrameMs.toFixed(1)),
      sampleCount: samples.length,
    },
  };
}
