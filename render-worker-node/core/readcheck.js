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

function measureStageHeroWidthRatio(blindBuf, width, height) {
  if (!blindBuf || !width || !height) return 1;
  // Background reference from top-left and top-right corners
  const refA = (Math.floor(height * 0.03) * width + Math.floor(width * 0.03)) * 4;
  const refB = (Math.floor(height * 0.03) * width + Math.floor(width * 0.97)) * 4;
  const rA = blindBuf[refA] || 0, gA = blindBuf[refA + 1] || 0, bA = blindBuf[refA + 2] || 0;
  const rB = blindBuf[refB] || 0, gB = blindBuf[refB + 1] || 0, bB = blindBuf[refB + 2] || 0;

  const x0 = Math.floor(width * 0.08);
  const x1 = Math.floor(width * 0.92);
  const y0 = Math.floor(height * 0.08);
  const y1 = Math.floor(height * 0.78);

  let minX = width;
  let maxX = 0;
  let active = 0;
  for (let y = y0; y < y1; y += 8) {
    for (let x = x0; x < x1; x += 8) {
      const idx = (y * width + x) * 4;
      const dA = Math.abs(blindBuf[idx] - rA) + Math.abs(blindBuf[idx + 1] - gA) + Math.abs(blindBuf[idx + 2] - bA);
      const dB = Math.abs(blindBuf[idx] - rB) + Math.abs(blindBuf[idx + 1] - gB) + Math.abs(blindBuf[idx + 2] - bB);
      if (Math.min(dA, dB) > 32) {
        active++;
        if (x < minX) minX = x;
        if (x > maxX) maxX = x;
      }
    }
  }
  if (active < 12 || maxX <= minX) return 0;
  return (maxX - minX) / width;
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
    for (const box of visibleBoxes) {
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
              message: `t=${sample.t.toFixed(2)}s 时文字「${a.text.slice(0, 14)}」与「${b.text.slice(0, 14)}」发生重叠。`,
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
    const checkedContrast = new Set();
    for (const box of midBoxes) {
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
  if (width > height && Array.isArray(blindFrames) && blindFrames.length > 0) {
    let pollutedFrame = null;
    let nonBlankChecked = 0;
    let bestHeroWidth = 0;
    for (const bf of blindFrames) {
      if (!bf || !bf.buf) continue;
      const poll = measureSubtitleBandPollution(bf.buf, width, height);
      if (poll > maxSubtitleBandPollution) {
        maxSubtitleBandPollution = poll;
        pollutedFrame = bf;
      }
      if (!bf.isBlank) {
        nonBlankChecked++;
        const ratio = measureStageHeroWidthRatio(bf.buf, width, height);
        if (ratio > bestHeroWidth) bestHeroWidth = ratio;
      }
    }
    if (maxSubtitleBandPollution > 0.06 && pollutedFrame) {
      issues.push({
        code: 'SUBTITLE_BAND_POLLUTION',
        at: Number((pollutedFrame.t ?? 0).toFixed(2)),
        pollutionRatio: Number(maxSubtitleBandPollution.toFixed(4)),
        message: `t=${(pollutedFrame.t ?? 0).toFixed(2)}s 时主体图形侵入底部 82%–96% 字幕带（占比 ${(maxSubtitleBandPollution * 100).toFixed(1)}% > 6%），请将所有主体图形严格上移到纵向 0%–78%（y: 40..840）舞台区。`,
      });
    }
    if (nonBlankChecked > 0) {
      maxStageHeroWidthRatio = Number(bestHeroWidth.toFixed(4));
      if (bestHeroWidth < 0.25) {
        issues.push({
          code: 'HERO_SCALE_TOO_SMALL',
          heroWidthRatio: maxStageHeroWidthRatio,
          message: `16:9 舞台区主体视觉宽度仅占画幅 ${(bestHeroWidth * 100).toFixed(1)}%（< 25%），缩到手机横屏将难以看清，请放大核心物理道具至占画幅宽度 40%–65%。`,
        });
      }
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
    capturedTextCount: textPresence.size,
  };
}

/**
 * Stitch sampled canvases into a contact sheet PNG for VLM / user review:
 * - <= 3 frames (legacy V2): 1080x640 single-row 3-up strip
 * - >= 4 frames (V3 16:9 cinema): 1920x780 crisp 3x2 grid
 */
export function buildContactSheetPng(createCanvas, keyframeCanvases, labels = ['20%', '50%', '80%']) {
  const count = Math.max(1, keyframeCanvases.length);
  const isGrid = count >= 4;
  const cols = isGrid ? 3 : count;
  const rows = isGrid ? Math.ceil(count / cols) : 1;
  const sheetW = isGrid ? 1920 : 1080;
  const sheetH = isGrid ? 780 : 640;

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
    sctx.strokeStyle = 'rgba(255,255,255,0.22)';
    sctx.lineWidth = 2;
    sctx.strokeRect(dx, dy, dw, dh);

    sctx.fillStyle = '#E2E8F0';
    sctx.font = '700 18px sans-serif';
    sctx.fillText(labels[i] || `Frame ${String(i + 1).padStart(2, '0')}`, dx + 6, cellY + 22);
  }

  return sheet.toBuffer('image/png');
}
