/**
 * Deterministic Level-1 Quality Control (core/readcheck.js)
 *
 * 1. Freeze-frame detection: direct RGBA buffer diff at 0.2 / 0.5 / 0.8 timestamps.
 * 2. Real Skia readcheck: safe-area bounds, pairwise text overlap, and dwell duration.
 * 3. Contact sheet synthesis: stitches 3 keyframes (0.2 / 0.5 / 0.8) into a single
 *    1080x640 PNG for lightweight Level-2 Flash VLM inspection.
 */

const OVERLAP_MIN_PX = 8;
const SAFE_MARGIN_TOLERANCE_PX = 10;

function isBoxOffscreen(box, width, height) {
  if (!box || !width || !height) return false;
  return (box.x + box.w <= 0) || (box.x >= width) || (box.y + box.h <= 0) || (box.y >= height);
}

function isPropDecorativeShortText(box) {
  const txt = String(box?.text || '').trim();
  if (!txt) return true;
  // Short numeric/symbol/LCD markings drawn inside physical props (e.g. "0:00", "100°C", "+", "-", "N", "S", "2.45GHz")
  const cjkCount = (txt.match(/[\u4e00-\u9fff]/g) || []).length;
  return cjkCount <= 1 && txt.length <= 8;
}

export function computeRgbaDiffRatio(bufA, bufB, stride = 16) {
  if (!bufA || !bufB || bufA.length !== bufB.length || bufA.length === 0) return 1.0;
  let changed = 0;
  let sampled = 0;
  const step = Math.max(4, stride * 4);
  for (let i = 0; i < bufA.length; i += step) {
    sampled++;
    const dr = Math.abs(bufA[i] - bufB[i]);
    const dg = Math.abs(bufA[i + 1] - bufB[i + 1]);
    const db = Math.abs(bufA[i + 2] - bufB[i + 2]);
    if (dr + dg + db > 18) changed++;
  }
  return sampled > 0 ? changed / sampled : 0;
}

function boxesOverlap(a, b) {
  const xOverlap = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x);
  const yOverlap = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y);
  return xOverlap > OVERLAP_MIN_PX && yOverlap > OVERLAP_MIN_PX;
}

function parseColorToRgb(raw) {
  const s = String(raw || '').trim();
  const hex = s.match(/^#([0-9a-f]{3}|[0-9a-f]{6})$/i);
  if (hex) {
    let h = hex[1];
    if (h.length === 3) h = h[0] + h[0] + h[1] + h[1] + h[2] + h[2];
    return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)];
  }
  const rgb = s.match(/^rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)/i);
  if (rgb) return [Number(rgb[1]), Number(rgb[2]), Number(rgb[3])];
  return null;
}

function relativeLuminance([r, g, b]) {
  const toLin = (c) => {
    const v = c / 255;
    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * toLin(r) + 0.7152 * toLin(g) + 0.0722 * toLin(b);
}

function contrastRatio(rgbA, rgbB) {
  const l1 = relativeLuminance(rgbA);
  const l2 = relativeLuminance(rgbB);
  return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
}

function sampleRingBackgroundRgb(buf, width, height, box) {
  if (!buf || !width || !height) return null;
  const pts = [
    [box.x - 4, box.y - 4],
    [box.x + box.w + 4, box.y - 4],
    [box.x - 4, box.y + box.h + 4],
    [box.x + box.w + 4, box.y + box.h + 4],
    [box.x + Math.floor(box.w / 2), box.y - 6],
    [box.x + Math.floor(box.w / 2), box.y + box.h + 6],
  ];
  let r = 0, g = 0, b = 0, n = 0;
  for (const [pxRaw, pyRaw] of pts) {
    const px = Math.max(0, Math.min(width - 1, Math.round(pxRaw)));
    const py = Math.max(0, Math.min(height - 1, Math.round(pyRaw)));
    const idx = (py * width + px) * 4;
    if (idx + 2 < buf.length) {
      r += buf[idx];
      g += buf[idx + 1];
      b += buf[idx + 2];
      n++;
    }
  }
  return n > 0 ? [Math.round(r / n), Math.round(g / n), Math.round(b / n)] : null;
}

function measureHeroVisualCoverage(buf, width, height) {
  if (!buf || !width || !height) return 1;
  // Estimate background reference color from upper-left & lower-left corners
  const refIdx = (Math.floor(height * 0.04) * width + Math.floor(width * 0.04)) * 4;
  const br = buf[refIdx] || 0;
  const bg = buf[refIdx + 1] || 0;
  const bb = buf[refIdx + 2] || 0;

  const x0 = Math.floor(width * 0.1);
  const x1 = Math.floor(width * 0.9);
  const y0 = Math.floor(height * 0.24);
  const y1 = Math.floor(height * 0.76);
  let active = 0;
  let total = 0;
  for (let y = y0; y < y1; y += 8) {
    for (let x = x0; x < x1; x += 8) {
      total++;
      const idx = (y * width + x) * 4;
      const delta = Math.abs(buf[idx] - br) + Math.abs(buf[idx + 1] - bg) + Math.abs(buf[idx + 2] - bb);
      if (delta > 28) active++;
    }
  }
  return total > 0 ? active / total : 1;
}

function measureSubtitleBandPollution(blindBuf, width, height) {
  if (!blindBuf || !width || !height || width <= height) return 0;
  // Combine top corners + bottom y=98.5% reference with local vertical gradient edge detection
  // so smooth vignette/sky gradients don't false-positive while solid blocks reaching y=100% are caught.
  const x0 = Math.floor(width * 0.08);
  const x1 = Math.floor(width * 0.92);
  const y0 = Math.floor(height * 0.82);
  const y1 = Math.floor(height * 0.96);
  const baseY = Math.min(height - 2, Math.floor(height * 0.985));
  const refA = (Math.floor(height * 0.03) * width + Math.floor(width * 0.03)) * 4;
  const refB = (Math.floor(height * 0.03) * width + Math.floor(width * 0.97)) * 4;
  const rA = blindBuf[refA] || 0, gA = blindBuf[refA + 1] || 0, bA = blindBuf[refA + 2] || 0;
  const rB = blindBuf[refB] || 0, gB = blindBuf[refB + 1] || 0, bB = blindBuf[refB + 2] || 0;
  const edgeStartY = Math.max(6, y0 - 24);

  let polluted = 0;
  let total = 0;
  for (let x = x0; x < x1; x += 8) {
    let hasColEdge = false;
    for (let ey = edgeStartY; ey < y1; ey += 6) {
      const eIdx = (ey * width + x) * 4;
      const pIdx = ((ey - 6) * width + x) * 4;
      const stepDelta =
        Math.abs(blindBuf[eIdx] - blindBuf[pIdx]) +
        Math.abs(blindBuf[eIdx + 1] - blindBuf[pIdx + 1]) +
        Math.abs(blindBuf[eIdx + 2] - blindBuf[pIdx + 2]);
      if (stepDelta > 28) {
        hasColEdge = true;
        break;
      }
    }
    const bIdx = (baseY * width + x) * 4;
    for (let y = y0; y < y1; y += 6) {
      total++;
      const idx = (y * width + x) * 4;
      const prevIdx = ((y - 6) * width + x) * 4;
      const diffBase =
        Math.abs(blindBuf[idx] - blindBuf[bIdx]) +
        Math.abs(blindBuf[idx + 1] - blindBuf[bIdx + 1]) +
        Math.abs(blindBuf[idx + 2] - blindBuf[bIdx + 2]);
      const diffAdj =
        Math.abs(blindBuf[idx] - blindBuf[prevIdx]) +
        Math.abs(blindBuf[idx + 1] - blindBuf[prevIdx + 1]) +
        Math.abs(blindBuf[idx + 2] - blindBuf[prevIdx + 2]);
      const dTopA = Math.abs(blindBuf[idx] - rA) + Math.abs(blindBuf[idx + 1] - gA) + Math.abs(blindBuf[idx + 2] - bA);
      const dTopB = Math.abs(blindBuf[idx] - rB) + Math.abs(blindBuf[idx + 1] - gB) + Math.abs(blindBuf[idx + 2] - bB);
      const diffTop = Math.min(dTopA, dTopB);
      if ((diffBase > 38 && (diffBase > 60 || diffAdj > 14 || hasColEdge)) || (hasColEdge && diffTop > 58)) {
        polluted++;
      }
    }
  }
  return total > 0 ? polluted / total : 0;
}

function measureStageComposition(blindBuf, width, height) {
  if (!blindBuf || !width || !height) {
    return {
      widthRatio: 1,
      centroidX: 0.5,
      minXRatio: 0.2,
      maxXRatio: 0.8,
      leftEdgeRatio: 0,
      rightEdgeRatio: 0,
      activeCount: 0,
    };
  }
  // Background reference from top-left and top-right corners
  const refA = (Math.floor(height * 0.03) * width + Math.floor(width * 0.03)) * 4;
  const refB = (Math.floor(height * 0.03) * width + Math.floor(width * 0.97)) * 4;
  const rA = blindBuf[refA] || 0, gA = blindBuf[refA + 1] || 0, bA = blindBuf[refA + 2] || 0;
  const rB = blindBuf[refB] || 0, gB = blindBuf[refB + 1] || 0, bB = blindBuf[refB + 2] || 0;

  const y0 = Math.floor(height * 0.06);
  const y1 = Math.floor(height * 0.78);
  const leftEdgeX = Math.max(2, Math.floor(width * 0.012));
  const rightEdgeX = Math.min(width - 3, Math.floor(width * 0.988));

  let minX = width;
  let maxX = 0;
  let sumX = 0;
  let active = 0;
  let edgeRows = 0;
  let leftEdgeHits = 0;
  let rightEdgeHits = 0;

  for (let y = y0; y < y1; y += 8) {
    edgeRows++;
    const lIdx = (y * width + leftEdgeX) * 4;
    const ldA = Math.abs(blindBuf[lIdx] - rA) + Math.abs(blindBuf[lIdx + 1] - gA) + Math.abs(blindBuf[lIdx + 2] - bA);
    const ldB = Math.abs(blindBuf[lIdx] - rB) + Math.abs(blindBuf[lIdx + 1] - gB) + Math.abs(blindBuf[lIdx + 2] - bB);
    if (Math.min(ldA, ldB) > 36) leftEdgeHits++;

    const rIdx = (y * width + rightEdgeX) * 4;
    const rdA = Math.abs(blindBuf[rIdx] - rA) + Math.abs(blindBuf[rIdx + 1] - gA) + Math.abs(blindBuf[rIdx + 2] - bA);
    const rdB = Math.abs(blindBuf[rIdx] - rB) + Math.abs(blindBuf[rIdx + 1] - gB) + Math.abs(blindBuf[rIdx + 2] - bB);
    if (Math.min(rdA, rdB) > 36) rightEdgeHits++;

    for (let x = 4; x < width - 4; x += 4) {
      const idx = (y * width + x) * 4;
      const dA = Math.abs(blindBuf[idx] - rA) + Math.abs(blindBuf[idx + 1] - gA) + Math.abs(blindBuf[idx + 2] - bA);
      const dB = Math.abs(blindBuf[idx] - rB) + Math.abs(blindBuf[idx + 1] - gB) + Math.abs(blindBuf[idx + 2] - bB);
      if (Math.min(dA, dB) > 32) {
        active++;
        sumX += x;
        if (x < minX) minX = x;
        if (x > maxX) maxX = x;
      }
    }
  }
  if (active < 12 || maxX <= minX) {
    return {
      widthRatio: 0,
      centroidX: 0.5,
      minXRatio: 0.5,
      maxXRatio: 0.5,
      leftEdgeRatio: 0,
      rightEdgeRatio: 0,
      activeCount: active,
    };
  }
  return {
    widthRatio: Math.min(1, (maxX - minX + 4) / width),
    centroidX: (sumX / active) / width,
    minXRatio: minX / width,
    maxXRatio: maxX / width,
    leftEdgeRatio: edgeRows > 0 ? leftEdgeHits / edgeRows : 0,
    rightEdgeRatio: edgeRows > 0 ? rightEdgeHits / edgeRows : 0,
    activeCount: active,
  };
}

export function evaluateReadcheck({
  samples,
  safeRect,
  duration,
  freezeDiffs,
  midFrameBuf = null,
  midSampleIndex = -1,
  blindFrames = null,
  width = 1080,
  height = 1920,
  perfMetrics = null,
}) {
  const issues = [];
  const warnings = [];

  // 1. Freeze-frame check across keyframes
  if (freezeDiffs) {
    const { diff02_05, diff05_08, diff02_08 } = freezeDiffs;
    const maxDiff = Math.max(diff02_05 ?? 0, diff05_08 ?? 0, diff02_08 ?? 0);
    if (maxDiff < 0.0025) {
      const hasSixFrame = Array.isArray(blindFrames) && blindFrames.length > 0;
      const timeLabel = hasSixFrame ? '6 帧采样时刻' : '0.2/0.5/0.8 时刻';
      issues.push({
        code: 'FREEZE_FRAME',
        message: `画面在 ${timeLabel} 几乎完全静止（最大像素变化率 ${(maxDiff * 100).toFixed(3)}% < 0.25%），必须补充连续动画或节拍响应。`,
      });
    }
  }

  // Track visible duration per distinct text string
  const textPresence = new Map();
  let overlapReported = false;
  let outOfBoundsReported = new Set();

  for (const sample of samples) {
    const visibleBoxes = (sample.boxes || []).filter(
      (b) => !b.isSubtitleOverlay && (b.alpha ?? 1) >= 0.25 && b.w > 2 && b.h > 2
    );

    // Safe area checks
    const isLandscapeCinema = width > height;
    for (const box of visibleBoxes) {
      // Ignore decorative short prop markings (e.g. microwave LCD "0:00", magnet "N"/"S", dipole "+/-")
      // especially when camera zoom/pan moves the parent prop partially or fully offscreen.
      if (isPropDecorativeShortText(box) && (isLandscapeCinema || isBoxOffscreen(box, width, height))) {
        continue;
      }
      const key = `${box.text.slice(0, 16)}`;
      if (!outOfBoundsReported.has(key)) {
        const overflowLeft = box.x < safeRect.x - SAFE_MARGIN_TOLERANCE_PX;
        const overflowRight = box.x + box.w > safeRect.right + SAFE_MARGIN_TOLERANCE_PX;
        const overflowTop = box.y < safeRect.y - SAFE_MARGIN_TOLERANCE_PX;
        const overflowBottom = box.y + box.h > safeRect.bottom + SAFE_MARGIN_TOLERANCE_PX;
        if (overflowLeft || overflowRight || overflowTop || overflowBottom) {
          outOfBoundsReported.add(key);
          issues.push({
            code: 'SAFE_AREA_OVERFLOW',
            text: box.text.slice(0, 24),
            box: { x: box.x, y: box.y, w: box.w, h: box.h },
            safeRect,
            message: `文字「${box.text.slice(0, 18)}」超出安全区（box=${box.x},${box.y},${box.w}x${box.h}，safe=${safeRect.x}..${safeRect.right}, ${safeRect.y}..${safeRect.bottom}）。`,
          });
        }
      }

      const norm = box.text.replace(/\s+/g, '');
      const entry = textPresence.get(norm) || { text: box.text, times: [] };
      entry.times.push(sample.t);
      textPresence.set(norm, entry);
    }

    // Pairwise overlap check within same frame
    if (!overlapReported) {
      for (let i = 0; i < visibleBoxes.length; i++) {
        for (let j = i + 1; j < visibleBoxes.length; j++) {
          const a = visibleBoxes[i];
          const b = visibleBoxes[j];
          if (a.text === b.text) continue;
          if (boxesOverlap(a, b)) {
            overlapReported = true;
            issues.push({
              code: 'TEXT_OVERLAP',
              at: Number(sample.t.toFixed(2)),
              texts: [a.text.slice(0, 16), b.text.slice(0, 16)],
              boxes: [
                { text: a.text.slice(0, 16), x: a.x, y: a.y, w: a.w, h: a.h },
                { text: b.text.slice(0, 16), x: b.x, y: b.y, w: b.w, h: b.h },
              ],
              message: `t=${sample.t.toFixed(2)}s 时文字「${a.text.slice(0, 14)}」(box=${a.x},${a.y},${a.w}x${a.h}) 与「${b.text.slice(0, 14)}」(box=${b.x},${b.y},${b.w}x${b.h}) 发生重叠，请拉大组件纵向间距或调整高度 h 避免重合。`,
            });
            break;
          }
        }
        if (overlapReported) break;
      }
    }
  }

  // Minimum Chinese reading dwell duration check (chars / 4.5 + 1.2s, capped at 0.85 * duration)
  const sampleStep = samples.length >= 2 ? (samples[samples.length - 1].t - samples[0].t) / (samples.length - 1) : duration;
  for (const entry of textPresence.values()) {
    const cjkCount = (entry.text.match(/[\u4e00-\u9fff]/g) || []).length;
    if (cjkCount < 5) continue;
    const minT = Math.min(...entry.times);
    const maxT = Math.max(...entry.times);
    const observedDwell = Math.min(duration, (maxT - minT) + sampleStep);
    const requiredDwell = Math.min(duration * 0.8, cjkCount / 4.5 + 1.2);
    if (observedDwell + 0.35 < requiredDwell) {
      warnings.push({
        code: 'SHORT_READ_DURATION',
        text: entry.text.slice(0, 20),
        observedSec: Number(observedDwell.toFixed(2)),
        requiredSec: Number(requiredDwell.toFixed(2)),
        message: `文字「${entry.text.slice(0, 16)}」停留约 ${observedDwell.toFixed(1)}s，短于建议阅读时长 ${requiredDwell.toFixed(1)}s。`,
      });
    }
  }

  // 4. Pixel-level text-vs-background contrast & hero visual coverage at mid-frame (0.5)
  let heroCoverage = null;
  if (midFrameBuf && midFrameBuf.length > 0) {
    const midSample = (midSampleIndex >= 0 && midSampleIndex < samples.length)
      ? samples[midSampleIndex]
      : (samples.find((s) => Math.abs((s.frac ?? 0) - 0.5) < 0.06) || samples[Math.floor(samples.length / 2)]);
    const midBoxes = (midSample?.boxes || []).filter(
      (b) => !b.isSubtitleOverlay && (b.alpha ?? 1) >= 0.4 && b.w > 8 && b.h > 8 && b.color
    );
    const isLandscapeCinema = width > height;
    const checkedContrast = new Set();
    for (const box of midBoxes) {
      // Skip offscreen boxes (zoomed outside viewport) and tiny prop-internal decorative markings ("0:00", "+/-")
      // whose ring samples outside their bezel/frame would produce bogus contrast ratios.
      if (isBoxOffscreen(box, width, height)) continue;
      const cx = box.x + box.w / 2;
      const cy = box.y + box.h / 2;
      if (cx < 0 || cx >= width || cy < 0 || cy >= height) continue;
      if (isLandscapeCinema && isPropDecorativeShortText(box)) continue;
      const key = box.text.slice(0, 14);
      if (checkedContrast.has(key)) continue;
      const fg = parseColorToRgb(box.color);
      const bg = sampleRingBackgroundRgb(midFrameBuf, width, height, box);
      if (!fg || !bg) continue;
      checkedContrast.add(key);
      const ratio = contrastRatio(fg, bg);
      if (ratio < 2.2) {
        issues.push({
          code: 'LOW_TEXT_CONTRAST',
          text: box.text.slice(0, 20),
          contrastRatio: Number(ratio.toFixed(2)),
          message: `文字「${box.text.slice(0, 14)}」与背景对比度过低（${ratio.toFixed(2)}:1 < 2.2:1，疑似浅字画在浅底或深字画在深底），请改用 style.ink 或 style.accent。`,
        });
      } else if (ratio < 3.4) {
        warnings.push({
          code: 'MODERATE_TEXT_CONTRAST',
          text: box.text.slice(0, 20),
          contrastRatio: Number(ratio.toFixed(2)),
          message: `文字「${box.text.slice(0, 14)}」对比度偏弱（${ratio.toFixed(2)}:1），建议提高对比度。`,
        });
      }
    }

    heroCoverage = Number(measureHeroVisualCoverage(midFrameBuf, width, height).toFixed(4));
    if (heroCoverage < 0.035) {
      warnings.push({
        code: 'LOW_VISUAL_DENSITY',
        coverage: heroCoverage,
        message: `画面中段主视觉像素占比过低（${(heroCoverage * 100).toFixed(1)}% < 3.5%），建议放大主体图形至占屏幕宽度 55% 以上，避免大片空底。`,
      });
    }
  }

  // 5. Ordo V3 16:9 cinema hard checks on subtitle-free peak frames
  let maxSubtitleBandPollution = 0;
  let maxStageHeroWidthRatio = null;
  let compositionSummary = null;
  if (width > height && Array.isArray(blindFrames) && blindFrames.length > 0) {
    let pollutedFrame = null;
    let nonBlankChecked = 0;
    let bestHeroWidth = 0;
    let offCenterFrames = [];
    let clippedFrame = null;
    let clippedSide = '';
    for (const bf of blindFrames) {
      if (!bf || !bf.buf) continue;
      const poll = measureSubtitleBandPollution(bf.buf, width, height);
      if (poll > maxSubtitleBandPollution) {
        maxSubtitleBandPollution = poll;
        pollutedFrame = bf;
      }
      if (!bf.isBlank) {
        nonBlankChecked++;
        const comp = measureStageComposition(bf.buf, width, height);
        if (comp.widthRatio > bestHeroWidth) bestHeroWidth = comp.widthRatio;
        if (
          comp.activeCount >= 40
          && ((comp.centroidX < 0.30 && comp.maxXRatio < 0.65) || (comp.centroidX > 0.70 && comp.minXRatio > 0.35))
        ) {
          offCenterFrames.push({ t: bf.t ?? 0, centroidX: comp.centroidX, side: comp.centroidX < 0.5 ? '左侧' : '右侧' });
        }
        // Unintended horizontal clipping: heavy solid subject hits one border while the opposite side has >32% empty margin
        if (!clippedFrame && comp.activeCount >= 40) {
          if (comp.leftEdgeRatio > 0.35 && (1 - comp.maxXRatio) > 0.32) {
            clippedFrame = { t: bf.t ?? 0, edgeRatio: comp.leftEdgeRatio, oppMargin: 1 - comp.maxXRatio };
            clippedSide = '左';
          } else if (comp.rightEdgeRatio > 0.35 && comp.minXRatio > 0.32) {
            clippedFrame = { t: bf.t ?? 0, edgeRatio: comp.rightEdgeRatio, oppMargin: comp.minXRatio };
            clippedSide = '右';
          }
        }
      }
    }
    if (maxSubtitleBandPollution > 0.40 && pollutedFrame) {
      issues.push({
        code: 'SUBTITLE_BAND_POLLUTION',
        at: Number((pollutedFrame.t ?? 0).toFixed(2)),
        pollutionRatio: Number(maxSubtitleBandPollution.toFixed(4)),
        message: `t=${(pollutedFrame.t ?? 0).toFixed(2)}s 时主体图形严重沉底并侵入底部 82%–96% 字幕带（占比 ${(maxSubtitleBandPollution * 100).toFixed(1)}% > 40%），请将核心主体上移到纵向 0%–78%（y: 40..840）舞台区，并检查镜头 zoom 与局部 scale 是否叠加过大。`,
      });
    } else if (maxSubtitleBandPollution > 0.12 && pollutedFrame) {
      warnings.push({
        code: 'SUBTITLE_BAND_EDGE_BRUSH',
        at: Number((pollutedFrame.t ?? 0).toFixed(2)),
        pollutionRatio: Number(maxSubtitleBandPollution.toFixed(4)),
        message: `t=${(pollutedFrame.t ?? 0).toFixed(2)}s 时主体边缘轻度扫入底部字幕区（占比 ${(maxSubtitleBandPollution * 100).toFixed(1)}%），渲染器已自动叠加柔雾护底保障字幕清晰。`,
      });
    }
    if (nonBlankChecked > 0) {
      maxStageHeroWidthRatio = Number(bestHeroWidth.toFixed(4));
      compositionSummary = {
        nonBlankChecked,
        offCenterCount: offCenterFrames.length,
        clippedSide: clippedSide || null,
      };
      if (bestHeroWidth < 0.25) {
        issues.push({
          code: 'HERO_SCALE_TOO_SMALL',
          heroWidthRatio: maxStageHeroWidthRatio,
          message: `16:9 舞台区主体视觉宽度仅占画幅 ${(bestHeroWidth * 100).toFixed(1)}%（< 25%），缩到手机横屏将难以看清，请放大核心物理道具至占画幅宽度 40%–65%。`,
        });
      }
      if (clippedFrame) {
        issues.push({
          code: 'HERO_EDGE_CLIPPED',
          at: Number(clippedFrame.t.toFixed(2)),
          side: clippedSide,
          message: `t=${clippedFrame.t.toFixed(2)}s 时主体图形紧贴并被裁切出画布${clippedSide}边缘（而对侧留白 ${(clippedFrame.oppMargin * 100).toFixed(0)}%），请将核心道具坐标居中到 x ≈ 960（安全横坐标 220..1700）以内。`,
        });
      }
      if (offCenterFrames.length >= Math.max(2, Math.ceil(nonBlankChecked * 0.6))) {
        const first = offCenterFrames[0];
        warnings.push({
          code: 'HERO_OFF_CENTER',
          at: Number(first.t.toFixed(2)),
          centroidX: Number(first.centroidX.toFixed(3)),
          message: `多数关键帧主体偏心靠向画布${first.side}（视觉重心 x=${(first.centroidX * 100).toFixed(0)}%），若非刻意左进右出非对称构图，建议居中围绕 x=960, y=420 布局。`,
        });
      }
    }
  }

  // 6. Per-frame Skia render performance gate (prevents 30fps preview / 60fps export timeouts)
  let normalizedPerf = null;
  if (perfMetrics && typeof perfMetrics.avgFrameMs === 'number' && Number.isFinite(perfMetrics.avgFrameMs)) {
    const avgMs = Number(perfMetrics.avgFrameMs.toFixed(1));
    const maxMs = Number((perfMetrics.maxFrameMs ?? avgMs).toFixed(1));
    const estPreview30Sec = Number(((avgMs * 0.35 * Math.max(1, Number(duration) || 4) * 30) / 1000).toFixed(1));
    const estExport60Sec = Number(((avgMs * Math.max(1, Number(duration) || 4) * 60) / 1000).toFixed(1));
    normalizedPerf = {
      avgFrameMs: avgMs,
      maxFrameMs: maxMs,
      sampleCount: Number(perfMetrics.sampleCount || 0),
      estPreview30Sec,
      estExport60Sec,
    };
    const isHardSlow = avgMs > 160 || maxMs > 300 || estPreview30Sec > 105;
    if (isHardSlow) {
      issues.push({
        code: 'SLOW_FRAME_PERF',
        avgFrameMs: avgMs,
        maxFrameMs: maxMs,
        estPreview30Sec,
        message: `单帧绘制耗时过重（平均 ${avgMs}ms，峰值 ${maxMs}ms，预估 30fps 预览耗时 ${estPreview30Sec}s），整段编码极易超时。请立即优化性能：1) 将大量静态重复元素（如米粒/点阵/纹理/静态背景）在模块顶层用 lib.createCanvas(lib.W, lib.H) 离屏预渲染一次，在 render(t) 里用 ctx.drawImage 复用；2) 避免每帧循环里设置 shadowBlur 或重复创建上百个渐变；3) 控制每帧独立绘制路径在 150 个以内。`,
      });
    } else if (avgMs > 90) {
      warnings.push({
        code: 'HEAVY_FRAME_PERF',
        avgFrameMs: avgMs,
        maxFrameMs: maxMs,
        estPreview30Sec,
        message: `单帧绘制偏重（平均 ${avgMs}ms，峰值 ${maxMs}ms），建议把静态重复图形用 lib.createCanvas 离屏缓存以加快预览与 60fps 导出速度。`,
      });
    }
  }

  return {
    passed: issues.length === 0,
    issues,
    warnings,
    freezeDiffs: freezeDiffs || {},
    heroCoverage,
    maxSubtitleBandPollution: Number(maxSubtitleBandPollution.toFixed(4)),
    maxStageHeroWidthRatio,
    compositionSummary,
    capturedTextCount: textPresence.size,
    perfMetrics: normalizedPerf,
  };
}

/**
 * Stitch sampled canvases into a contact sheet PNG for VLM / user review:
 * - <= 3 frames (legacy V2): 1080x640 single-row 3-up strip
 * - >= 4 frames (V3 16:9 cinema): 1920x780 crisp 3x2 grid
 */
export function drawVisualAnchorsOnTile(sctx, dx, dy, dw, dh) {
  // Code2Video-inspired Visual Anchor Prompting overlay (VLM audit sheet only; never shown to end users)
  sctx.save();
  // Safe stage lateral guides (x = 220, 960, 1700 on 1920 canvas) & vertical center (y = 420 on 1080 canvas)
  const xLeft = dx + Math.round((220 / 1920) * dw);
  const xMid = dx + Math.round(0.5 * dw);
  const xRight = dx + Math.round((1700 / 1920) * dw);
  const yMid = dy + Math.round((420 / 1080) * dh);
  const ySubWarn = dy + Math.round((840 / 1080) * dh);

  sctx.strokeStyle = 'rgba(59, 130, 246, 0.34)';
  sctx.lineWidth = 1;
  sctx.setLineDash([4, 4]);
  sctx.beginPath();
  sctx.moveTo(xLeft, dy);
  sctx.lineTo(xLeft, ySubWarn);
  sctx.moveTo(xMid, dy);
  sctx.lineTo(xMid, ySubWarn);
  sctx.moveTo(xRight, dy);
  sctx.lineTo(xRight, ySubWarn);
  sctx.moveTo(dx, yMid);
  sctx.lineTo(dx + dw, yMid);
  sctx.stroke();

  // Bottom subtitle danger zone (y > 840, 78%-100%)
  sctx.fillStyle = 'rgba(220, 38, 38, 0.07)';
  sctx.fillRect(dx, ySubWarn, dw, dy + dh - ySubWarn);

  sctx.strokeStyle = 'rgba(220, 38, 38, 0.72)';
  sctx.lineWidth = 1.5;
  sctx.setLineDash([6, 4]);
  sctx.beginPath();
  sctx.moveTo(dx, ySubWarn);
  sctx.lineTo(dx + dw, ySubWarn);
  sctx.stroke();
  sctx.setLineDash([]);

  // Crisp coordinate badges so VLM can issue exact coordinate/zoom corrections
  sctx.font = '700 11px sans-serif';
  sctx.fillStyle = 'rgba(37, 99, 235, 0.85)';
  sctx.fillText('x=220', xLeft + 3, dy + 13);
  sctx.fillText('x=960', xMid + 3, dy + 13);
  sctx.fillText('y=420', dx + 4, yMid - 3);
  sctx.fillStyle = 'rgba(220, 38, 38, 0.92)';
  sctx.fillText('y=840 字幕区红线', dx + dw - 102, ySubWarn - 4);
  sctx.restore();
}

export function buildContactSheetPng(createCanvas, keyframeCanvases, labels = ['20%', '50%', '80%'], options = {}) {
  const count = Math.max(1, keyframeCanvases.length);
  const isGrid = count >= 4;
  const cols = isGrid ? 3 : count;
  const rows = isGrid ? Math.ceil(count / cols) : 1;
  const sheetW = isGrid ? 1920 : 1080;
  const sheetH = isGrid ? 780 : 640;
  const drawAnchors = Boolean(options && options.visualAnchors);

  const sheet = createCanvas(sheetW, sheetH);
  const sctx = sheet.getContext('2d');
  sctx.fillStyle = '#0B1120';
  sctx.fillRect(0, 0, sheetW, sheetH);

  const gap = 16;
  const labelH = 30;
  const cellW = Math.floor((sheetW - gap * (cols + 1)) / cols);
  const cellH = Math.floor((sheetH - gap * (rows + 1)) / rows) - labelH;

  for (let i = 0; i < count; i++) {
    const src = keyframeCanvases[i];
    if (!src) continue;
    const col = i % cols;
    const row = Math.floor(i / cols);
    const cellX = gap + col * (cellW + gap);
    const cellY = gap + row * (cellH + labelH + gap);

    const scale = Math.min(cellW / src.width, cellH / src.height);
    const dw = Math.round(src.width * scale);
    const dh = Math.round(src.height * scale);
    const dx = cellX + Math.floor((cellW - dw) / 2);
    const dy = cellY + labelH + Math.floor((cellH - dh) / 2);

    sctx.drawImage(src, dx, dy, dw, dh);
    if (drawAnchors && src.width > src.height) {
      drawVisualAnchorsOnTile(sctx, dx, dy, dw, dh);
    }
    sctx.strokeStyle = 'rgba(255,255,255,0.22)';
    sctx.lineWidth = 2;
    sctx.strokeRect(dx, dy, dw, dh);

    sctx.fillStyle = '#E2E8F0';
    sctx.font = '700 18px sans-serif';
    sctx.fillText(labels[i] || `Frame ${String(i + 1).padStart(2, '0')}`, dx + 6, cellY + 22);
  }

  const fmt = String((options && options.format) || 'png').trim().toLowerCase();
  if (fmt === 'jpeg' || fmt === 'jpg') {
    const quality = Math.max(40, Math.min(95, Math.round(Number(options && options.quality) || 85)));
    return sheet.toBuffer('image/jpeg', quality);
  }
  return sheet.toBuffer('image/png');
}
