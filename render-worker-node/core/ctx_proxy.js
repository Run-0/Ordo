/**
 * Anti-cheat Canvas 2D Context Proxy (core/ctx_proxy.js)
 *
 * Wraps the real Skia CanvasRenderingContext2D to intercept raw `fillText` and
 * `strokeText` calls and transform their measured pixel bounding boxes via
 * `ctx.getTransform()`. Works seamlessly alongside `lib.drawWrappedText()`.
 */

export function transformRect(x, y, w, h, matrix) {
  if (!matrix || typeof matrix.a !== 'number') {
    return { x: Math.round(x), y: Math.round(y), w: Math.round(w), h: Math.round(h) };
  }
  const corners = [
    [x, y],
    [x + w, y],
    [x, y + h],
    [x + w, y + h],
  ];
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  for (const [cx, cy] of corners) {
    const tx = matrix.a * cx + matrix.c * cy + matrix.e;
    const ty = matrix.b * cx + matrix.d * cy + matrix.f;
    if (tx < minX) minX = tx;
    if (ty < minY) minY = ty;
    if (tx > maxX) maxX = tx;
    if (ty > maxY) maxY = ty;
  }
  return {
    x: Math.round(minX),
    y: Math.round(minY),
    w: Math.round(Math.max(0, maxX - minX)),
    h: Math.round(Math.max(0, maxY - minY)),
  };
}

function parseFontSize(fontStr) {
  const m = String(fontStr || '').match(/(\d+(?:\.\d+)?)px/i);
  return m ? Number(m[1]) : 32;
}

const CJK_FALLBACK_RE = /(?:Noto Sans SC|Noto Serif SC|Microsoft YaHei|SimHei)/i;
export function ensureCjkFontFallback(fontValue) {
  if (typeof fontValue !== 'string') return fontValue;
  const trimmed = fontValue.trim().replace(/;+$/, '');
  if (!trimmed || CJK_FALLBACK_RE.test(trimmed)) return fontValue;
  // Insert "Noto Sans SC" before trailing generic family when present so CJK glyphs never render as tofu boxes
  if (/\b(?:monospace|sans-serif|serif)\s*$/i.test(trimmed)) {
    return trimmed.replace(/(\b(?:monospace|sans-serif|serif)\s*)$/i, '"Noto Sans SC", $1');
  }
  return `${trimmed}, "Noto Sans SC"`;
}

export function wrapContextForTextCapture(realCtx, onRecordBox) {
  const recordRawDraw = (method, text, x, y, maxWidth) => {
    const clean = String(text ?? '').trim();
    if (clean && realCtx.globalAlpha > 0.02) {
      const metrics = realCtx.measureText(clean);
      const fontSize = parseFontSize(realCtx.font);
      const rawW = maxWidth !== undefined ? Math.min(metrics.width, Number(maxWidth) || metrics.width) : metrics.width;
      const ascent = Number.isFinite(metrics.actualBoundingBoxAscent) && metrics.actualBoundingBoxAscent > 0
        ? metrics.actualBoundingBoxAscent
        : fontSize * 0.8;
      const descent = Number.isFinite(metrics.actualBoundingBoxDescent) && metrics.actualBoundingBoxDescent >= 0
        ? metrics.actualBoundingBoxDescent
        : fontSize * 0.2;
      const rawH = Math.max(fontSize * 0.85, ascent + descent);

      let localX = Number(x) || 0;
      const align = realCtx.textAlign || 'start';
      if (align === 'center') localX -= rawW / 2;
      else if (align === 'right' || align === 'end') localX -= rawW;

      let localY = Number(y) || 0;
      const baseline = realCtx.textBaseline || 'alphabetic';
      if (baseline === 'alphabetic' || baseline === 'ideographic') localY -= ascent;
      else if (baseline === 'middle') localY -= rawH / 2;
      else if (baseline === 'bottom') localY -= rawH;

      const matrix = typeof realCtx.getTransform === 'function' ? realCtx.getTransform() : null;
      const world = transformRect(localX, localY, rawW, rawH, matrix);
      onRecordBox({
        id: `raw_${world.x}_${world.y}`,
        text: clean,
        ...world,
        alpha: realCtx.globalAlpha,
        color: String(method === 'strokeText' ? (realCtx.strokeStyle || '') : (realCtx.fillStyle || '')),
        isSubtitleOverlay: false,
        source: `ctx.${method}`,
      });
    }
    if (maxWidth !== undefined) {
      return realCtx[method](text, x, y, maxWidth);
    }
    return realCtx[method](text, x, y);
  };

  return new Proxy(realCtx, {
    get(target, prop) {
      if (prop === '__rawFillText') {
        return (text, x, y, maxWidth) =>
          maxWidth !== undefined ? target.fillText(text, x, y, maxWidth) : target.fillText(text, x, y);
      }
      if (prop === 'fillText') {
        return (text, x, y, maxWidth) => recordRawDraw('fillText', text, x, y, maxWidth);
      }
      if (prop === 'strokeText') {
        return (text, x, y, maxWidth) => recordRawDraw('strokeText', text, x, y, maxWidth);
      }
      const val = target[prop];
      return typeof val === 'function' ? val.bind(target) : val;
    },
    set(target, prop, value) {
      if (prop === 'font' && typeof value === 'string') {
        target[prop] = ensureCjkFontFallback(value);
        return true;
      }
      target[prop] = value;
      return true;
    },
  });
}
