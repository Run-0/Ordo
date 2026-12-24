/**
 * Ordo V2 Deterministic Canvas 2D Toolkit (core/lib.js)
 *
 * Strictly pure JS (zero direct `window`/`document` usage).
 * Encapsulates all #Web知识大赏 stage chrome, semantic style tokens, and
 * geometric/physics primitives so LLMs spend 100% of their token budget on
 * bespoke animated subject illustrations in the central hero zone.
 */

export function clamp(v, lo = 0, hi = 1) {
  const n = Number(v);
  if (!Number.isFinite(n)) return lo;
  return n < lo ? lo : n > hi ? hi : n;
}

export function clamp01(v) {
  return clamp(v, 0, 1);
}

export function lerp(a, b, t) {
  return a + (b - a) * t;
}

export function invLerp(a, b, v) {
  if (Math.abs(b - a) < 1e-9) return 0;
  return clamp01((v - a) / (b - a));
}

export function remap(v, inMin, inMax, outMin, outMax) {
  return lerp(outMin, outMax, invLerp(inMin, inMax, v));
}

export function smoothstep(edge0, edge1, x) {
  const u = invLerp(edge0, edge1, x);
  return u * u * (3 - 2 * u);
}

export function degToRad(deg) {
  return (Number(deg) || 0) * (Math.PI / 180);
}

export function radToDeg(rad) {
  return (Number(rad) || 0) * (180 / Math.PI);
}

export function seg(t, start, end) {
  if (end <= start) return t >= end ? 1 : 0;
  return clamp((t - start) / (end - start), 0, 1);
}

export function easeInQuad(t) {
  const x = clamp01(t);
  return x * x;
}

export function easeOutQuad(t) {
  const x = clamp01(t);
  return 1 - (1 - x) * (1 - x);
}

export function easeInOutQuad(t) {
  const x = clamp01(t);
  return x < 0.5 ? 2 * x * x : 1 - Math.pow(-2 * x + 2, 2) / 2;
}

export function easeInCubic(t) {
  const x = clamp01(t);
  return x * x * x;
}

export function easeOutCubic(t) {
  const x = clamp01(t);
  return 1 - Math.pow(1 - x, 3);
}

export function easeOutQuart(t) {
  const x = clamp01(t);
  return 1 - Math.pow(1 - x, 4);
}

export function easeInOutQuart(t) {
  const x = clamp01(t);
  return x < 0.5 ? 8 * x * x * x * x : 1 - Math.pow(-2 * x + 2, 4) / 2;
}

export function easeOutExpo(t) {
  const x = clamp01(t);
  return x >= 1 ? 1 : 1 - Math.pow(2, -10 * x);
}

export function easeOutBack(t) {
  const x = clamp01(t);
  const c1 = 1.70158;
  const c3 = c1 + 1;
  return 1 + c3 * Math.pow(x - 1, 3) + c1 * Math.pow(x - 1, 2);
}

export function easeInOutCubic(t) {
  const x = clamp01(t);
  return x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2;
}

/**
 * Critically/under-damped spring curve evaluated at local progress u in [0, 1] or seconds.
 */
export function spring(u, stiffnessOrOpts = 180, dampingArg = 17) {
  let stiffness = 180;
  let damping = 17;
  if (typeof stiffnessOrOpts === 'object' && stiffnessOrOpts !== null) {
    stiffness = Number(stiffnessOrOpts.stiffness ?? 180);
    damping = Number(stiffnessOrOpts.damping ?? 17);
  } else {
    stiffness = Number(stiffnessOrOpts ?? 180);
    damping = Number(dampingArg ?? 17);
  }
  const t = clamp(u, 0, 2.5);
  if (t <= 0) return 0;
  if (t >= 2.2) return 1;
  const omega = Math.sqrt(Math.max(1, stiffness));
  const zeta = clamp(damping / (2 * omega), 0.15, 2.0);
  const s = t <= 1 ? t * 1.4 : t;
  if (zeta < 1) {
    const wd = omega * Math.sqrt(1 - zeta * zeta);
    const val = 1 - Math.exp(-zeta * omega * s) * (Math.cos(wd * s) + (zeta * omega / wd) * Math.sin(wd * s));
    return Math.abs(1 - val) < 0.003 ? 1 : clamp(val, 0, 1.25);
  }
  const val = 1 - Math.exp(-omega * s) * (1 + omega * s);
  return Math.abs(1 - val) < 0.003 ? 1 : clamp(val, 0, 1);
}

export function mulberry32(seed = 1337) {
  let a = (seed >>> 0) || 1;
  return function next() {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function vnoise(x, y = 0, seed = 42) {
  const xi = Math.floor(x);
  const yi = Math.floor(y);
  const xf = x - xi;
  const yf = y - yi;
  const hash = (ix, iy) => {
    let h = Math.imul(ix, 374761393) + Math.imul(iy, 668265263) + Math.imul(seed, 1442695041);
    h = (h ^ (h >>> 13)) | 0;
    h = Math.imul(h, 1274126177);
    return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
  };
  const u = xf * xf * (3 - 2 * xf);
  const v = yf * yf * (3 - 2 * yf);
  const a = hash(xi, yi);
  const b = hash(xi + 1, yi);
  const c = hash(xi, yi + 1);
  const d = hash(xi + 1, yi + 1);
  return lerp(lerp(a, b, u), lerp(c, d, u), v);
}

export function buildBeats(duration, bpm = 120, offsetMs = 0) {
  const safeBpm = clamp(bpm || 120, 40, 240);
  const step = 60 / safeBpm;
  const offsetSec = (Number(offsetMs) || 0) / 1000;
  let first = offsetSec % step;
  if (first < 0) first += step;
  const beats = [];
  for (let t = first; t <= duration + 1e-6; t += step) {
    beats.push(Number(t.toFixed(4)));
  }
  return beats.length ? beats : [0];
}

export function beatIndex(t, beats = []) {
  if (!Array.isArray(beats) || beats.length === 0) return 0;
  let idx = 0;
  for (let i = 0; i < beats.length; i++) {
    if (beats[i] <= t + 1e-4) idx = i;
    else break;
  }
  return idx;
}

export function beatPulse(t, beats = [], decaySec = 0.2) {
  if (!Array.isArray(beats) || beats.length === 0) return 0;
  let nearest = Infinity;
  for (let i = 0; i < beats.length; i++) {
    const dt = t - beats[i];
    if (dt >= 0 && dt < nearest) nearest = dt;
  }
  if (!Number.isFinite(nearest) || nearest > decaySec * 3) return 0;
  return Math.exp(-nearest / Math.max(0.04, decaySec));
}

/**
 * Evaluate a quadratic Bezier curve at u in [0, 1], returning position AND tangent angle (radians).
 */
export function evalQuadBezier(p0, p1, p2, u) {
  const t = clamp(u, 0, 1);
  const m = 1 - t;
  const x = m * m * p0.x + 2 * m * t * p1.x + t * t * p2.x;
  const y = m * m * p0.y + 2 * m * t * p1.y + t * t * p2.y;
  const dx = 2 * m * (p1.x - p0.x) + 2 * t * (p2.x - p1.x);
  const dy = 2 * m * (p1.y - p0.y) + 2 * t * (p2.y - p1.y);
  return { x, y, angle: Math.atan2(dy, dx) };
}

/**
 * Resolve semantic style tokens from `styleMeta` (enables 0-Token instant theme switching).
 */
export function resolveStyleTokens(meta = {}) {
  const m = meta && typeof meta === 'object' ? meta : {};
  const bgStops = Array.isArray(m.bgStops) && m.bgStops.length >= 2
    ? m.bgStops
    : ['#FBF8F1', '#F5EFE3', '#EDE5D5'];
  const firstBg = String(bgStops[0] || '#0B0F17').toLowerCase();
  const isLight = m.isLight === true
    || firstBg.startsWith('#f')
    || firstBg.startsWith('#e')
    || String(m.textPrimary || '').toLowerCase().startsWith('#1');

  if (isLight) {
    return Object.freeze({
      id: m.id || 'paper',
      isLight: true,
      bgStops,
      grid: m.gridColor || 'rgba(28, 25, 23, 0.06)',
      ink: m.textPrimary || '#1C1917',
      muted: m.textSecondary || '#57534E',
      accent: m.accent || '#DC2626',
      highlight: m.highlight || 'rgba(250, 204, 21, 0.42)',
      surface: m.paperFill || '#FFFDF9',
      surfaceAlt: m.paperFolded || '#F3ECE0',
      surfaceShade: m.paperShade || '#EAE2D2',
      stroke: m.paperStroke || '#1C1917',
      crease: m.crease || '#2563EB',
      cardBg: m.surface || 'rgba(239, 233, 220, 0.94)',
      cardBorder: m.surfaceBorder || 'rgba(28, 25, 23, 0.22)',
      vignette: Number(m.vignetteStrength ?? 0.14),
      grainAlpha: Number(m.grainOpacity ?? 0.042),
      titleFamily: 'serif',
    });
  }

  return Object.freeze({
    id: m.id || 'swiss',
    isLight: false,
    bgStops,
    grid: m.gridColor || 'rgba(248, 250, 252, 0.065)',
    ink: m.textPrimary || '#F1F5F9',
    muted: m.textSecondary || '#94A3B8',
    accent: m.accent || '#F59E0B',
    highlight: m.highlight || 'rgba(245, 158, 11, 0.24)',
    surface: m.paperFill || '#1E293B',
    surfaceAlt: m.paperFolded || '#334155',
    surfaceShade: m.paperShade || '#0F172A',
    stroke: m.paperStroke || '#F1F5F9',
    crease: m.crease || (m.accent || '#F59E0B'),
    cardBg: m.surface || 'rgba(17, 24, 39, 0.90)',
    cardBorder: m.surfaceBorder || 'rgba(248, 250, 252, 0.16)',
    vignette: Number(m.vignetteStrength ?? 0.40),
    grainAlpha: Number(m.grainOpacity ?? 0.038),
    titleFamily: 'sans',
  });
}

function wrapLines(ctx, text, maxWidth) {
  const raw = String(text ?? '');
  if (!raw) return [];
  const paragraphs = raw.split(/\r?\n/);
  const lines = [];
  for (const para of paragraphs) {
    if (!para) {
      lines.push('');
      continue;
    }
    let current = '';
    for (const ch of para) {
      const candidate = current + ch;
      if (current && ctx.measureText(candidate).width > maxWidth) {
        lines.push(current);
        current = ch === ' ' ? '' : ch;
      } else {
        current = candidate;
      }
    }
    if (current) lines.push(current);
  }
  return lines;
}

export function applySegmentFade(ctx, W, H, t = 0, duration = 4, { fadeInSec = 0.35, fadeOutSec = 0.35, color = '#000000' } = {}) {
  const fin = Math.max(0, Number(fadeInSec) || 0);
  const fout = Math.max(0, Number(fadeOutSec) || 0);
  let fadeAlpha = 0;
  if (fin > 0 && t < fin) {
    fadeAlpha = Math.max(fadeAlpha, 1 - easeOutQuad(clamp01(t / fin)));
  }
  if (fout > 0 && t > duration - fout) {
    fadeAlpha = Math.max(fadeAlpha, easeInQuad(clamp01((t - (duration - fout)) / fout)));
  }
  if (fadeAlpha <= 0.002) return;
  ctx.save();
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.globalAlpha = clamp01(fadeAlpha);
  ctx.fillStyle = color;
  ctx.fillRect(0, 0, W, H);
  ctx.restore();
}

export function createLib({
  width = 1080,
  height = 1920,
  createCanvas = null,
  Path2D = null,
  props = null,
  reserveSubtitleBand = false,
  fontFamilies = null,
  onTextBox = null,
  styleMeta = null,
  defaultSubtitles = null,
} = {}) {
  const W = width;
  const H = height;
  const defaultStyle = resolveStyleTokens(styleMeta);
  const frozenProps = props && typeof props === 'object' ? Object.freeze({ ...props }) : Object.freeze({});
  const fonts = {
    sans: fontFamilies?.sans || '"Noto Sans SC", "Microsoft YaHei", sans-serif',
    serif: fontFamilies?.serif || '"Noto Serif SC", "Noto Sans SC", serif',
    mono: fontFamilies?.mono || '"JetBrains Mono", "Consolas", monospace',
  };

  let grainTile = null;
  let grainPattern = null;
  let hideSubtitles = false;
  let offscreenCount = 0;
  const MAX_OFFSCREEN_CANVASES = 12;
  const skyCache = new Map();
  const vignetteCache = new Map();
  const svgPathCache = new Map();
  const MAX_SVG_PATH_CACHE = 256;

  function getCachedPath2D(d) {
    const key = String(d || '').trim();
    if (!key || typeof Path2D !== 'function') return null;
    let p = svgPathCache.get(key);
    if (!p) {
      if (svgPathCache.size >= MAX_SVG_PATH_CACHE) {
        const firstKey = svgPathCache.keys().next().value;
        svgPathCache.delete(firstKey);
      }
      p = new Path2D(key);
      svgPathCache.set(key, p);
    }
    return p;
  }

  /**
   * Draw a single SVG path string `d` via native Skia Path2D (cached for high FPS).
   */
  function drawSvgPath(ctx, d, opts = {}) {
    const p = getCachedPath2D(d);
    if (!p) return;
    ctx.save();
    if (opts.x || opts.y) {
      ctx.translate(Number(opts.x) || 0, Number(opts.y) || 0);
    }
    if (opts.rotation) {
      ctx.rotate(Number(opts.rotation) || 0);
    }
    const sx = opts.scaleX !== undefined ? Number(opts.scaleX) : (opts.scale !== undefined ? Number(opts.scale) : 1);
    const sy = opts.scaleY !== undefined ? Number(opts.scaleY) : (opts.scale !== undefined ? Number(opts.scale) : 1);
    if (sx !== 1 || sy !== 1) {
      ctx.scale(sx, sy);
    }
    if (opts.alpha !== undefined) {
      ctx.globalAlpha *= clamp01(opts.alpha);
    }
    if (opts.shadowColor && Number(opts.shadowBlur) > 0) {
      ctx.shadowColor = opts.shadowColor;
      ctx.shadowBlur = Number(opts.shadowBlur);
      ctx.shadowOffsetX = Number(opts.shadowOffsetX || 0);
      ctx.shadowOffsetY = Number(opts.shadowOffsetY || 0);
    }
    if (opts.fill && opts.fill !== 'none') {
      ctx.fillStyle = opts.fill;
      if (opts.fillRule === 'evenodd') ctx.fill(p, 'evenodd');
      else ctx.fill(p);
    }
    if (opts.stroke && opts.stroke !== 'none' && (opts.lineWidth ?? 1) > 0) {
      ctx.strokeStyle = opts.stroke;
      ctx.lineWidth = Number(opts.lineWidth ?? 2);
      ctx.lineCap = opts.lineCap || 'round';
      ctx.lineJoin = opts.lineJoin || 'round';
      ctx.stroke(p);
    }
    ctx.restore();
  }

  /**
   * Draw a multi-layer SVG vector illustration scaled cleanly from `viewBox` into `(x, y, w, h)`.
   * Default anchor is `'center'` so props stay centered at `(x, y)` without off-center drift.
   */
  function drawSvgLayers(ctx, viewBox, layers, x, y, w, h = w, opts = {}) {
    if (!Array.isArray(layers) || layers.length === 0) return;
    let vbX = 0, vbY = 0, vbW = 200, vbH = 200;
    if (Array.isArray(viewBox)) {
      if (viewBox.length >= 4) {
        [vbX, vbY, vbW, vbH] = viewBox.map((n) => Number(n) || 0);
      } else if (viewBox.length >= 2) {
        vbW = Number(viewBox[0]) || 200;
        vbH = Number(viewBox[1]) || 200;
      }
    } else if (viewBox && typeof viewBox === 'object') {
      vbX = Number(viewBox.x) || 0;
      vbY = Number(viewBox.y) || 0;
      vbW = Number(viewBox.w ?? viewBox.width) || 200;
      vbH = Number(viewBox.h ?? viewBox.height) || 200;
    }
    vbW = Math.max(1, vbW);
    vbH = Math.max(1, vbH);
    const targetW = Math.max(1, Number(w) || 100);
    const targetH = Math.max(1, Number(h) || targetW);
    const uniformScale = Math.min(targetW / vbW, targetH / vbH);
    const anchor = opts.anchor || 'center';

    ctx.save();
    const cx = anchor === 'top-left' ? (Number(x) || 0) + targetW * 0.5 : (Number(x) || 0);
    const cy = anchor === 'top-left' ? (Number(y) || 0) + targetH * 0.5 : (Number(y) || 0);
    ctx.translate(cx, cy);
    if (opts.rotation) ctx.rotate(Number(opts.rotation) || 0);
    const flipX = opts.flipX ? -1 : 1;
    const flipY = opts.flipY ? -1 : 1;
    ctx.scale(uniformScale * flipX, uniformScale * flipY);
    ctx.translate(-(vbX + vbW * 0.5), -(vbY + vbH * 0.5));
    if (opts.alpha !== undefined) ctx.globalAlpha *= clamp01(opts.alpha);

    for (const layer of layers) {
      if (!layer || typeof layer !== 'object') continue;
      const layerAlpha = layer.alpha !== undefined ? clamp01(layer.alpha) : 1;
      if (layerAlpha <= 0.002) continue;
      ctx.save();
      if (layerAlpha < 1) ctx.globalAlpha *= layerAlpha;
      if (layer.d) {
        const p = getCachedPath2D(layer.d);
        if (p) {
          if (layer.fill && layer.fill !== 'none') {
            ctx.fillStyle = layer.fill;
            if (layer.fillRule === 'evenodd') ctx.fill(p, 'evenodd');
            else ctx.fill(p);
          }
          if (layer.stroke && layer.stroke !== 'none' && (layer.lineWidth ?? 1) > 0) {
            ctx.strokeStyle = layer.stroke;
            ctx.lineWidth = Number(layer.lineWidth ?? 2);
            ctx.lineCap = layer.lineCap || 'round';
            ctx.lineJoin = layer.lineJoin || 'round';
            ctx.stroke(p);
          }
        }
      } else if (Array.isArray(layer.circle) && layer.circle.length >= 3) {
        ctx.beginPath();
        ctx.arc(Number(layer.circle[0]) || 0, Number(layer.circle[1]) || 0, Math.max(0.5, Number(layer.circle[2]) || 1), 0, Math.PI * 2);
        if (layer.fill && layer.fill !== 'none') {
          ctx.fillStyle = layer.fill;
          ctx.fill();
        }
        if (layer.stroke && layer.stroke !== 'none') {
          ctx.strokeStyle = layer.stroke;
          ctx.lineWidth = Number(layer.lineWidth ?? 2);
          ctx.stroke();
        }
      } else if (Array.isArray(layer.rect) && layer.rect.length >= 4) {
        const [rx, ry, rw, rh, rad = 0] = layer.rect.map((n) => Number(n) || 0);
        drawRoundedRect(ctx, rx, ry, rw, rh, rad);
        if (layer.fill && layer.fill !== 'none') {
          ctx.fillStyle = layer.fill;
          ctx.fill();
        }
        if (layer.stroke && layer.stroke !== 'none') {
          ctx.strokeStyle = layer.stroke;
          ctx.lineWidth = Number(layer.lineWidth ?? 2);
          ctx.stroke();
        }
      }
      ctx.restore();
    }
    ctx.restore();
  }

  function safeCreateCanvas(cw = W, ch = H) {
    if (!createCanvas) {
      throw new Error('当前环境不支持离屏画布 createCanvas。');
    }
    if (offscreenCount >= MAX_OFFSCREEN_CANVASES) {
      throw new Error(`离屏画布数量超出上限（最多 ${MAX_OFFSCREEN_CANVASES} 张），请复用已创建的离屏画布。`);
    }
    const safeW = Math.max(1, Math.min(2048, Math.round(Number(cw) || W)));
    const safeH = Math.max(1, Math.min(2048, Math.round(Number(ch) || H)));
    offscreenCount += 1;
    return createCanvas(safeW, safeH);
  }

  function setHideSubtitles(flag) {
    hideSubtitles = Boolean(flag);
  }

  function isHideSubtitles() {
    return hideSubtitles;
  }

  function safeRect(opts = {}) {
    const reserve = opts.reserveSubtitleBand ?? reserveSubtitleBand;
    const isPortrait = H >= W;
    if (isPortrait) {
      const left = Math.round(W * 0.075);   // ~81px
      const right = Math.round(W * 0.135);  // ~146px
      const top = Math.round(H * 0.095);    // ~182px
      const bottom = reserve
        ? Math.round(H * 0.275)             // ~528px (narrated subtitle band + Douyin UI)
        : Math.round(H * 0.185);            // ~355px
      return { x: left, y: top, w: W - left - right, h: H - top - bottom, right: W - right, bottom: H - bottom };
    }
    const padX = Math.round(W * 0.06);
    const padTop = Math.round(H * 0.08);
    const padBottom = reserve ? Math.round(H * 0.18) : Math.round(H * 0.09);
    return { x: padX, y: padTop, w: W - padX * 2, h: H - padTop - padBottom, right: W - padX, bottom: H - padBottom };
  }

  function subtitleBandRect() {
    const isPortrait = H >= W;
    if (isPortrait) {
      const left = Math.round(W * 0.075);
      const right = Math.round(W * 0.135);
      return { x: left, y: Math.round(H * 0.735), w: W - left - right, h: Math.round(H * 0.085) };
    }
    const padX = Math.round(W * 0.1);
    return { x: padX, y: Math.round(H * 0.83), w: W - padX * 2, h: Math.round(H * 0.11) };
  }

  function font(sizePx, weight = 700, family = 'sans') {
    const fam = fonts[family] || family || fonts.sans;
    return `${weight} ${Math.round(sizePx)}px ${fam}`;
  }

  function drawWrappedText(ctx, text, x, y, maxWidth, opts = {}) {
    let resolvedMaxW = maxWidth;
    let resolvedOpts = opts;
    if (maxWidth && typeof maxWidth === 'object') {
      resolvedOpts = maxWidth;
      resolvedMaxW = Number(resolvedOpts.maxWidth ?? resolvedOpts.maxW) || safeRect().w;
    }
    resolvedOpts = resolvedOpts && typeof resolvedOpts === 'object' ? resolvedOpts : {};
    let inferredSize = Number(resolvedOpts.fontSize);
    let inferredWeight = Number(resolvedOpts.weight);
    if ((!inferredSize || Number.isNaN(inferredSize)) && typeof resolvedOpts.font === 'string') {
      const mSize = resolvedOpts.font.match(/(\d+(?:\.\d+)?)px/i);
      if (mSize) inferredSize = Number(mSize[1]);
      const mWeight = resolvedOpts.font.match(/\b([1-9]00)\b/);
      if (mWeight) inferredWeight = Number(mWeight[1]);
    }
    const {
      fontSize = inferredSize || 44,
      weight = inferredWeight || 700,
      family = 'sans',
      color = defaultStyle.ink || '#F8FAFC',
      lineHeight = 1.28,
      align = 'left',
      maxLines = 8,
      alpha = 1,
      id = '',
      isSubtitleOverlay = false,
      shadowColor = '',
      shadowBlur = 0,
    } = resolvedOpts;

    const clean = String(text ?? '').trim();
    if (!clean || alpha <= 0.01) {
      return { x, y, w: 0, h: 0, lines: [] };
    }

    ctx.save();
    ctx.globalAlpha *= clamp(alpha, 0, 1);
    ctx.font = font(fontSize, weight, family);
    ctx.fillStyle = color;
    ctx.textAlign = align;
    ctx.textBaseline = 'top';
    if (shadowColor && shadowBlur > 0) {
      ctx.shadowColor = shadowColor;
      ctx.shadowBlur = shadowBlur;
    }

    let lines = wrapLines(ctx, clean, Math.max(40, Number(resolvedMaxW) || safeRect().w));
    if (lines.length > maxLines) {
      lines = lines.slice(0, maxLines);
      const last = lines[maxLines - 1];
      lines[maxLines - 1] = last.length > 1 ? `${last.slice(0, -1)}…` : `${last}…`;
    }

    const stepY = Math.round(fontSize * lineHeight);
    let maxLineW = 0;
    for (let i = 0; i < lines.length; i++) {
      const line = lines[i];
      const w = ctx.measureText(line).width;
      if (w > maxLineW) maxLineW = w;
      if (typeof ctx.__rawFillText === 'function') {
        ctx.__rawFillText(line, x, y + i * stepY);
      } else {
        ctx.fillText(line, x, y + i * stepY);
      }
    }

    const totalH = Math.max(fontSize, (lines.length - 1) * stepY + fontSize * 1.08);
    let boxX = x;
    if (align === 'center') boxX = x - maxLineW / 2;
    else if (align === 'right' || align === 'end') boxX = x - maxLineW;

    const rect = {
      id: id || `txt_${Math.round(boxX)}_${Math.round(y)}`,
      text: clean,
      x: Math.round(boxX),
      y: Math.round(y),
      w: Math.round(maxLineW),
      h: Math.round(totalH),
      color: String(color || ''),
      alpha: ctx.globalAlpha,
      isSubtitleOverlay,
      source: 'lib.drawWrappedText',
    };

    if (typeof onTextBox === 'function') {
      onTextBox(rect, ctx.getTransform ? ctx.getTransform() : null);
    }

    ctx.restore();
    return { ...rect, lines };
  }

  function drawRoundedRect(ctx, x, y, w, h, r = 16) {
    const rad = Math.min(r, w / 2, h / 2);
    ctx.beginPath();
    ctx.moveTo(x + rad, y);
    ctx.arcTo(x + w, y, x + w, y + h, rad);
    ctx.arcTo(x + w, y + h, x, y + h, rad);
    ctx.arcTo(x, y + h, x, y, rad);
    ctx.arcTo(x, y, x + w, y, rad);
    ctx.closePath();
  }

  function drawGradientSky(ctx, stops = ['#0F172A', '#1E293B', '#0B1120'], angleDeg = 165) {
    const list = Array.isArray(stops) && stops.length >= 2 ? stops : ['#0F172A', '#1E293B'];
    const key = `${list.join('|')}@${angleDeg}`;
    if (createCanvas) {
      let cached = skyCache.get(key);
      if (!cached) {
        cached = createCanvas(W, H);
        const sctx = cached.getContext('2d');
        const rad = (angleDeg * Math.PI) / 180;
        const cx = W / 2;
        const cy = H / 2;
        const r = Math.hypot(W, H) / 2;
        const grad = sctx.createLinearGradient(
          cx - Math.cos(rad) * r,
          cy - Math.sin(rad) * r,
          cx + Math.cos(rad) * r,
          cy + Math.sin(rad) * r
        );
        list.forEach((color, idx) => grad.addColorStop(idx / (list.length - 1), color));
        sctx.fillStyle = grad;
        sctx.fillRect(0, 0, W, H);
        if (skyCache.size > 6) skyCache.clear();
        skyCache.set(key, cached);
      }
      ctx.drawImage(cached, 0, 0);
      return;
    }
    const rad = (angleDeg * Math.PI) / 180;
    const cx = W / 2;
    const cy = H / 2;
    const r = Math.hypot(W, H) / 2;
    const grad = ctx.createLinearGradient(
      cx - Math.cos(rad) * r,
      cy - Math.sin(rad) * r,
      cx + Math.cos(rad) * r,
      cy + Math.sin(rad) * r
    );
    list.forEach((color, idx) => grad.addColorStop(idx / (list.length - 1), color));
    ctx.save();
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, W, H);
    ctx.restore();
  }

  function drawVignette(ctx, strength = 0.36, color = '0,0,0') {
    const sVal = clamp(strength, 0, 0.85);
    if (sVal <= 0.001) return;
    const key = `${sVal.toFixed(3)}@${color}`;
    if (createCanvas) {
      let cached = vignetteCache.get(key);
      if (!cached) {
        cached = createCanvas(W, H);
        const vctx = cached.getContext('2d');
        const grad = vctx.createRadialGradient(W / 2, H / 2, Math.min(W, H) * 0.30, W / 2, H / 2, Math.hypot(W, H) * 0.56);
        grad.addColorStop(0, `rgba(${color}, 0)`);
        grad.addColorStop(1, `rgba(${color}, ${sVal})`);
        vctx.fillStyle = grad;
        vctx.fillRect(0, 0, W, H);
        if (vignetteCache.size > 6) vignetteCache.clear();
        vignetteCache.set(key, cached);
      }
      ctx.drawImage(cached, 0, 0);
      return;
    }
    const grad = ctx.createRadialGradient(W / 2, H / 2, Math.min(W, H) * 0.30, W / 2, H / 2, Math.hypot(W, H) * 0.56);
    grad.addColorStop(0, `rgba(${color}, 0)`);
    grad.addColorStop(1, `rgba(${color}, ${sVal})`);
    ctx.save();
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, W, H);
    ctx.restore();
  }

  function drawFilmGrain(ctx, { opacity = 0.04, seed = 2026, frameIndex = 0 } = {}) {
    if (!createCanvas || opacity <= 0) return;
    if (!grainTile) {
      const size = 180;
      grainTile = createCanvas(size, size);
      const gctx = grainTile.getContext('2d');
      const img = gctx.createImageData(size, size);
      const rng = mulberry32(seed);
      for (let i = 0; i < img.data.length; i += 4) {
        const val = Math.floor(rng() * 255);
        img.data[i] = val;
        img.data[i + 1] = val;
        img.data[i + 2] = val;
        img.data[i + 3] = 255;
      }
      gctx.putImageData(img, 0, 0);
      grainPattern = null;
    }
    const rng = mulberry32(seed + frameIndex * 97);
    const ox = -Math.floor(rng() * 64);
    const oy = -Math.floor(rng() * 64);
    ctx.save();
    ctx.globalAlpha = clamp(opacity, 0, 0.25);
    if (!grainPattern) {
      grainPattern = ctx.createPattern(grainTile, 'repeat');
    }
    if (grainPattern) {
      ctx.translate(ox, oy);
      ctx.fillStyle = grainPattern;
      ctx.fillRect(-ox, -oy, W + 128, H + 128);
    }
    ctx.restore();
  }

  // =========================================================================
  // #Web知识大赏 High-Level Stage Chrome & Procedural Diagram Primitives
  // =========================================================================

  function drawBackdrop(ctx, t = 0, style = defaultStyle) {
    const st = style || defaultStyle;
    drawGradientSky(ctx, st.bgStops, 180);
    const offset = (t * 16) % 88;
    ctx.save();
    ctx.strokeStyle = st.grid;
    ctx.lineWidth = 1;
    ctx.beginPath();
    for (let x = 84; x <= W - 84; x += 88) {
      ctx.moveTo(x, 120);
      ctx.lineTo(x, H - 120);
    }
    for (let y = 120 + offset; y <= H - 120; y += 88) {
      ctx.moveTo(84, y);
      ctx.lineTo(W - 84, y);
    }
    ctx.stroke();
    ctx.restore();
  }

  function drawChapterBar(ctx, sceneIndex = 0, totalScenes = 4, progress = 0, style = defaultStyle) {
    const st = style || defaultStyle;
    const safe = safeRect();
    const count = Math.max(1, Math.min(10, Number(totalScenes) || 4));
    const barY = Math.max(96, safe.y - 52);
    const gap = 14;
    const segW = (safe.w - gap * (count - 1)) / count;
    const trackColor = st.isLight ? 'rgba(28,25,23,0.12)' : 'rgba(248,250,252,0.14)';
    ctx.save();
    for (let i = 0; i < count; i++) {
      const bx = safe.x + i * (segW + gap);
      ctx.fillStyle = trackColor;
      ctx.fillRect(bx, barY, segW, 6);
      const fillRatio = i < sceneIndex ? 1 : i === sceneIndex ? clamp(progress, 0, 1) : 0;
      if (fillRatio > 0) {
        ctx.fillStyle = st.accent;
        ctx.fillRect(bx, barY, segW * fillRatio, 6);
      }
    }
    ctx.restore();
  }

  function drawStepHeader(ctx, { stepNum = 1, tag = 'CONCEPT', title = '', t = 0, style = defaultStyle } = {}) {
    const st = style || defaultStyle;
    const safe = safeRect();
    const p = easeOutQuart(seg(t, 0.0, 0.42));
    ctx.save();
    ctx.globalAlpha *= p;
    ctx.translate(0, Math.round((1 - p) * 20));
    ctx.fillStyle = st.accent;
    ctx.fillRect(safe.x, safe.y + 6, 8, 30);
    drawWrappedText(ctx, `STEP 0${stepNum} / ${String(tag || 'SCENE').toUpperCase()}`, safe.x + 22, safe.y + 6, safe.w - 22, {
      fontSize: 28,
      weight: 700,
      family: 'mono',
      color: st.muted,
      maxLines: 1,
      id: 'step_tag',
    });
    ctx.restore();

    const tp = easeOutQuart(seg(t, 0.08, 0.55));
    if (st.isLight && title) {
      const hlW = Math.min(safe.w * 0.72, 460) * easeOutExpo(seg(t, 0.25, 0.75));
      ctx.save();
      ctx.fillStyle = st.highlight;
      ctx.fillRect(safe.x, safe.y + 104, hlW, 28);
      ctx.restore();
    }
    if (title) {
      drawWrappedText(ctx, title, safe.x, safe.y + 56 + Math.round((1 - tp) * 22), safe.w, {
        fontSize: 64,
        weight: 800,
        family: st.titleFamily || 'sans',
        color: st.ink,
        lineHeight: 1.22,
        maxLines: 2,
        alpha: tp,
        id: 'step_title',
      });
    }
  }

  function drawCaption(ctx, text, t = 0, duration = 4, style = defaultStyle) {
    if (!text || reserveSubtitleBand) return;
    const st = style || defaultStyle;
    const safe = safeRect();
    const cin = easeOutQuart(seg(t, 0.14, 0.42));
    const cout = 1 - easeInOutCubic(seg(t, Math.max(0.4, duration - 0.22), duration));
    drawWrappedText(ctx, text, safe.x, safe.bottom - 104 + Math.round((1 - cin) * 14), safe.w, {
      fontSize: 40,
      weight: 600,
      family: 'sans',
      color: st.ink,
      lineHeight: 1.32,
      maxLines: 2,
      alpha: cin * cout,
      id: 'scene_caption',
    });
  }

  /**
   * One-call #Web知识大赏 stage chrome setup.
   * Returns `hero`: the dedicated middle canvas box `{ x, y, w, h, cx, cy }` for bespoke animated visuals!
   */
  function drawStageChrome(ctx, {
    t = 0,
    duration = 4,
    sceneIndex = 0,
    totalScenes = 4,
    stepTag = 'CONCEPT',
    title = '',
    caption = '',
    style = defaultStyle,
  } = {}) {
    const st = style || defaultStyle;
    const safe = safeRect();
    drawBackdrop(ctx, t, st);
    drawChapterBar(ctx, sceneIndex, totalScenes, duration > 0 ? t / duration : 0, st);
    drawStepHeader(ctx, { stepNum: sceneIndex + 1, tag: stepTag, title, t, style: st });
    if (caption) drawCaption(ctx, caption, t, duration, st);

    const heroTop = safe.y + 240;
    const heroBottom = reserveSubtitleBand ? safe.bottom - 36 : safe.bottom - 136;
    const heroH = Math.max(360, heroBottom - heroTop);
    return {
      x: safe.x,
      y: heroTop,
      w: safe.w,
      h: heroH,
      cx: Math.round(safe.x + safe.w / 2),
      cy: Math.round(heroTop + heroH / 2),
      right: safe.right,
      bottom: heroBottom,
    };
  }

  function finishStage(ctx, t = 0, style = defaultStyle, seed = 2026) {
    const st = style || defaultStyle;
    drawVignette(ctx, st.vignette);
    drawFilmGrain(ctx, { opacity: st.grainAlpha, seed, frameIndex: Math.floor(t * 30) });
  }

  function drawPoly(ctx, pts, { fill = '', stroke = '', lineWidth = 3.5, dashed = null, close = true } = {}) {
    if (!Array.isArray(pts) || pts.length < 2) return;
    ctx.save();
    ctx.beginPath();
    pts.forEach((pt, i) => {
      const px = Array.isArray(pt) ? pt[0] : pt.x;
      const py = Array.isArray(pt) ? pt[1] : pt.y;
      if (i === 0) ctx.moveTo(px, py);
      else ctx.lineTo(px, py);
    });
    if (close) ctx.closePath();
    if (dashed) ctx.setLineDash(dashed);
    if (fill) {
      ctx.fillStyle = fill;
      ctx.fill();
    }
    if (stroke) {
      ctx.strokeStyle = stroke;
      ctx.lineWidth = lineWidth;
      ctx.lineJoin = 'round';
      ctx.lineCap = 'round';
      ctx.stroke();
    }
    ctx.restore();
  }

  function drawDashedLine(ctx, x1, y1, x2, y2, { color = '#2563EB', width = 3.5, dash = [12, 10], dashOffset = 0 } = {}) {
    ctx.save();
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.setLineDash(dash);
    ctx.lineDashOffset = dashOffset;
    ctx.lineCap = 'round';
    ctx.beginPath();
    ctx.moveTo(x1, y1);
    ctx.lineTo(x2, y2);
    ctx.stroke();
    ctx.restore();
  }

  function drawArrow(ctx, x1, y1, x2, y2, { color = '#F59E0B', width = 4, headSize = 18, dashed = null, dashOffset = 0 } = {}) {
    const angle = Math.atan2(y2 - y1, x2 - x1);
    ctx.save();
    ctx.strokeStyle = color;
    ctx.fillStyle = color;
    ctx.lineWidth = width;
    ctx.lineCap = 'round';
    if (dashed) {
      ctx.setLineDash(dashed);
      ctx.lineDashOffset = dashOffset;
    }
    ctx.beginPath();
    ctx.moveTo(x1, y1);
    ctx.lineTo(x2, y2);
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.beginPath();
    ctx.moveTo(x2, y2);
    ctx.lineTo(x2 - headSize * Math.cos(angle - Math.PI / 6), y2 - headSize * Math.sin(angle - Math.PI / 6));
    ctx.lineTo(x2 - headSize * Math.cos(angle + Math.PI / 6), y2 - headSize * Math.sin(angle + Math.PI / 6));
    ctx.closePath();
    ctx.fill();
    ctx.restore();
  }

  function drawBezierTrace(ctx, p0, p1, p2, progress = 1, { color = '#F59E0B', width = 5, dashed = [14, 12], dashOffset = 0 } = {}) {
    const p = clamp(progress, 0, 1);
    if (p <= 0.005) return;
    ctx.save();
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.lineCap = 'round';
    if (dashed) {
      ctx.setLineDash(dashed);
      ctx.lineDashOffset = dashOffset;
    }
    ctx.beginPath();
    const steps = 48;
    const maxI = Math.max(1, Math.floor(steps * p));
    for (let i = 0; i <= maxI; i++) {
      const pt = evalQuadBezier(p0, p1, p2, (i / steps) * p);
      if (i === 0) ctx.moveTo(pt.x, pt.y);
      else ctx.lineTo(pt.x, pt.y);
    }
    ctx.stroke();
    ctx.restore();
  }

  function drawAngleArc(ctx, cx, cy, radius, startRad, endRad, { color = '#DC2626', width = 4, label = '', labelY = null } = {}) {
    if (radius <= 1) return;
    ctx.save();
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.beginPath();
    ctx.arc(cx, cy, radius, startRad, endRad);
    ctx.stroke();
    ctx.restore();
    if (label) {
      drawWrappedText(ctx, label, cx, labelY ?? (cy - radius - 42), 360, {
        fontSize: 30,
        weight: 700,
        family: 'mono',
        color,
        align: 'center',
        maxLines: 1,
        id: 'angle_label',
      });
    }
  }

  function drawCalloutCard(ctx, { title = '', subtitle = '', y = 1040, progress = 1, style = defaultStyle } = {}) {
    const st = style || defaultStyle;
    const safe = safeRect();
    const sp = clamp(progress, 0, 1.15);
    if (sp <= 0.01) return null;
    const cardY = Math.round(y + (1 - sp) * 44);
    const cardH = subtitle ? 188 : 122;
    ctx.save();
    ctx.globalAlpha *= clamp(sp * 1.4, 0, 1);
    ctx.fillStyle = st.cardBg;
    ctx.strokeStyle = st.cardBorder;
    ctx.lineWidth = 2;
    drawRoundedRect(ctx, safe.x, cardY, safe.w, cardH, 16);
    ctx.fill();
    ctx.stroke();

    ctx.fillStyle = st.accent;
    ctx.fillRect(safe.x, cardY + 22, 7, cardH - 44);

    const box = drawWrappedText(ctx, title, safe.x + 30, cardY + 26, safe.w - 56, {
      fontSize: 36,
      weight: 700,
      family: 'sans',
      color: st.ink,
      maxLines: 2,
      id: 'callout_title',
    });
    if (subtitle) {
      drawWrappedText(ctx, subtitle, safe.x + 30, cardY + 118, safe.w - 56, {
        fontSize: 25,
        weight: 600,
        family: 'mono',
        color: st.muted,
        maxLines: 1,
        id: 'callout_sub',
      });
    }
    ctx.restore();
    return box;
  }

  function drawComparePanel(ctx, hero, {
    leftTitle = '误区',
    leftBody = '',
    rightTitle = '升级方案',
    rightBody = '',
    progress = 1,
    style = defaultStyle,
  } = {}) {
    const st = style || defaultStyle;
    const p = clamp(progress, 0, 1.1);
    if (p <= 0.01) return;
    const gap = 28;
    const colW = Math.round((hero.w - gap) / 2);
    const cardH = Math.min(340, Math.round(hero.h * 0.44));
    const y = Math.round(hero.cy - cardH / 2);
    const shift = Math.round((1 - clamp(p, 0, 1)) * 42);
    const cols = [
      { x: hero.x - shift, title: leftTitle, body: leftBody, accent: st.muted, id: 'cmp_l' },
      { x: hero.x + colW + gap + shift, title: rightTitle, body: rightBody, accent: st.accent, id: 'cmp_r' },
    ];
    cols.forEach((c) => {
      ctx.save();
      ctx.globalAlpha *= clamp(p * 1.3, 0, 1);
      ctx.fillStyle = st.cardBg;
      ctx.strokeStyle = c.accent === st.accent ? st.accent : st.cardBorder;
      ctx.lineWidth = c.accent === st.accent ? 3 : 2;
      drawRoundedRect(ctx, c.x, y, colW, cardH, 20);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = c.accent;
      ctx.fillRect(c.x + 24, y + 24, 52, 8);
      drawWrappedText(ctx, c.title, c.x + 24, y + 48, colW - 48, {
        fontSize: 36,
        weight: 800,
        color: st.ink,
        maxLines: 2,
        id: `${c.id}_t`,
      });
      if (c.body) {
        drawWrappedText(ctx, c.body, c.x + 24, y + 148, colW - 48, {
          fontSize: 28,
          weight: 500,
          color: st.muted,
          lineHeight: 1.35,
          maxLines: 4,
          id: `${c.id}_b`,
        });
      }
      ctx.restore();
    });
  }

  function drawMetricBars(ctx, hero, items = [], { progress = 1, style = defaultStyle } = {}) {
    const st = style || defaultStyle;
    const list = Array.isArray(items) ? items.slice(0, 5) : [];
    if (!list.length) return;
    const p = clamp(progress, 0, 1);
    const rowH = Math.min(126, Math.floor((hero.h - 80) / list.length));
    const startY = Math.round(hero.cy - (rowH * list.length) / 2);
    const maxVal = Math.max(1, ...list.map((it) => Number(it.value) || 0));

    list.forEach((it, idx) => {
      const rp = easeOutExpo(clamp((p - idx * 0.12) / 0.65, 0, 1));
      const y = startY + idx * rowH;
      const ratio = clamp((Number(it.value) || 0) / maxVal, 0.05, 1) * rp;
      drawWrappedText(ctx, String(it.label || `指标 ${idx + 1}`), hero.x, y, hero.w * 0.68, {
        fontSize: 30,
        weight: 700,
        color: st.ink,
        maxLines: 1,
        id: `bar_lbl_${idx}`,
      });
      drawWrappedText(ctx, String(it.display || Math.round((Number(it.value) || 0) * rp)), hero.right, y, 220, {
        fontSize: 30,
        weight: 700,
        family: 'mono',
        color: it.highlight ? st.accent : st.muted,
        align: 'right',
        maxLines: 1,
        id: `bar_val_${idx}`,
      });
      const trackY = y + 48;
      const barH = 26;
      ctx.save();
      ctx.fillStyle = st.isLight ? 'rgba(28,25,23,0.08)' : 'rgba(255,255,255,0.09)';
      drawRoundedRect(ctx, hero.x, trackY, hero.w, barH, 13);
      ctx.fill();
      ctx.fillStyle = it.highlight ? st.accent : st.crease;
      drawRoundedRect(ctx, hero.x, trackY, Math.max(24, Math.round(hero.w * ratio)), barH, 13);
      ctx.fill();
      ctx.restore();
    });
  }

  function drawTrendLine(ctx, hero, points = [], { progress = 1, labels = [], style = defaultStyle } = {}) {
    const st = style || defaultStyle;
    const vals = Array.isArray(points) && points.length >= 2 ? points.map(Number) : [20, 42, 65, 92];
    const p = clamp(progress, 0, 1);
    const padX = 36;
    const plotX = hero.x + padX;
    const plotW = hero.w - padX * 2;
    const plotH = Math.min(360, Math.round(hero.h * 0.48));
    const plotY = Math.round(hero.cy - plotH / 2);
    const minV = Math.min(...vals);
    const maxV = Math.max(minV + 1, ...vals);

    const coords = vals.map((v, i) => ({
      x: plotX + (plotW * i) / (vals.length - 1),
      y: plotY + plotH - ((v - minV) / (maxV - minV)) * (plotH - 40) - 20,
    }));

    ctx.save();
    ctx.strokeStyle = st.cardBorder;
    ctx.lineWidth = 2;
    for (let g = 0; g <= 3; g++) {
      const gy = plotY + (plotH * g) / 3;
      ctx.beginPath();
      ctx.moveTo(plotX, gy);
      ctx.lineTo(plotX + plotW, gy);
      ctx.stroke();
    }

    const totalSegs = coords.length - 1;
    const activeFloat = p * totalSegs;
    ctx.strokeStyle = st.accent;
    ctx.lineWidth = 6;
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';
    ctx.beginPath();
    ctx.moveTo(coords[0].x, coords[0].y);
    for (let i = 0; i < totalSegs; i++) {
      const segP = clamp(activeFloat - i, 0, 1);
      if (segP <= 0) break;
      const nx = lerp(coords[i].x, coords[i + 1].x, segP);
      const ny = lerp(coords[i].y, coords[i + 1].y, segP);
      ctx.lineTo(nx, ny);
    }
    ctx.stroke();

    coords.forEach((pt, i) => {
      if (activeFloat + 0.05 < i) return;
      ctx.fillStyle = st.surface;
      ctx.strokeStyle = st.accent;
      ctx.lineWidth = 4;
      ctx.beginPath();
      ctx.arc(pt.x, pt.y, 11, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
      if (labels[i]) {
        drawWrappedText(ctx, String(labels[i]), pt.x, plotY + plotH + 18, 160, {
          fontSize: 24,
          weight: 700,
          family: 'mono',
          color: st.muted,
          align: 'center',
          maxLines: 1,
          id: `tr_lbl_${i}`,
        });
      }
    });
    ctx.restore();
  }

  function drawFlowChain(ctx, hero, steps = [], { progress = 1, t = 0, style = defaultStyle } = {}) {
    const st = style || defaultStyle;
    const list = Array.isArray(steps) ? steps.slice(0, 4) : [];
    if (!list.length) return;
    const p = clamp(progress, 0, 1);
    const gap = 52;
    const cardH = Math.min(132, Math.floor((hero.h - gap * (list.length - 1) - 40) / list.length));
    const totalH = list.length * cardH + (list.length - 1) * gap;
    const startY = Math.round(hero.cy - totalH / 2);

    list.forEach((item, idx) => {
      const sp = spring(clamp((p - idx * 0.16) / 0.55, 0, 1));
      if (sp <= 0.02) return;
      const y = startY + idx * (cardH + gap) + Math.round((1 - sp) * 24);
      const isLast = idx === list.length - 1;
      ctx.save();
      ctx.globalAlpha *= clamp(sp * 1.3, 0, 1);
      ctx.fillStyle = st.cardBg;
      ctx.strokeStyle = isLast ? st.accent : st.cardBorder;
      ctx.lineWidth = isLast ? 3 : 2;
      drawRoundedRect(ctx, hero.x, y, hero.w, cardH, 18);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = isLast ? st.accent : st.crease;
      ctx.fillRect(hero.x, y + 20, 8, cardH - 40);
      drawWrappedText(ctx, `${idx + 1}. ${String(item.title || item)}`, hero.x + 30, y + 22, hero.w - 60, {
        fontSize: 34,
        weight: 700,
        color: st.ink,
        maxLines: 1,
        id: `flow_t_${idx}`,
      });
      if (item.sub) {
        drawWrappedText(ctx, String(item.sub), hero.x + 30, y + 74, hero.w - 60, {
          fontSize: 24,
          weight: 500,
          color: st.muted,
          maxLines: 1,
          id: `flow_s_${idx}`,
        });
      }
      ctx.restore();

      if (idx < list.length - 1 && sp > 0.4) {
        drawArrow(ctx, hero.cx, y + cardH + 6, hero.cx, y + cardH + gap - 6, {
          color: st.accent,
          width: 4,
          headSize: 14,
          dashed: [8, 6],
          dashOffset: -t * 36,
        });
      }
    });
  }

  // =========================================================================
  // Cinematic Director Primitives (lemo-opuscar / vibe-knowledge-film inspired)
  // =========================================================================

  function withCamera(ctx, { zoom = 1, panX = 0, panY = 0, tilt = 0, pivotX = W / 2, pivotY = H / 2 } = {}, fn) {
    if (typeof fn !== 'function') return;
    const safeZoom = clamp(zoom, 0.25, 4.0);
    ctx.save();
    ctx.translate(pivotX + panX, pivotY + panY);
    if (tilt) ctx.rotate(tilt);
    if (safeZoom !== 1) ctx.scale(safeZoom, safeZoom);
    ctx.translate(-pivotX, -pivotY);
    try {
      fn();
    } finally {
      ctx.restore();
    }
  }

  function parseRgbTriplet(rgbOrHex, fallback = '245,158,11') {
    const raw = String(rgbOrHex || '').trim();
    if (!raw) return fallback;
    const hex = raw.match(/^#?([0-9a-f]{3}|[0-9a-f]{6})$/i);
    if (hex) {
      let h = hex[1];
      if (h.length === 3) h = h[0] + h[0] + h[1] + h[1] + h[2] + h[2];
      return `${parseInt(h.slice(0, 2), 16)},${parseInt(h.slice(2, 4), 16)},${parseInt(h.slice(4, 6), 16)}`;
    }
    const rgb = raw.match(/^rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)/i);
    if (rgb) return `${rgb[1]},${rgb[2]},${rgb[3]}`;
    if (/^\d+\s*,\s*\d+\s*,\s*\d+$/.test(raw)) return raw;
    return fallback;
  }

  function drawRadialGlow(ctx, x, y, radius = 180, rgbOrHex = '', alpha = 0.35) {
    const r = Math.max(8, Number(radius) || 180);
    const op = clamp(alpha, 0, 0.95);
    if (op <= 0.002) return;
    const rgb = parseRgbTriplet(rgbOrHex || defaultStyle.accent || '#F59E0B');
    const grad = ctx.createRadialGradient(x, y, 0, x, y, r);
    grad.addColorStop(0, `rgba(${rgb}, ${op.toFixed(3)})`);
    grad.addColorStop(0.35, `rgba(${rgb}, ${(op * 0.45).toFixed(3)})`);
    grad.addColorStop(0.7, `rgba(${rgb}, ${(op * 0.14).toFixed(3)})`);
    grad.addColorStop(1, `rgba(${rgb}, 0)`);
    ctx.save();
    ctx.fillStyle = grad;
    ctx.beginPath();
    ctx.arc(x, y, r, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }

  function drawPathProgress(ctx, points, progress = 1, {
    stroke = '',
    lineWidth = 4,
    glowColor = '',
    dash = null,
    tipSpark = true,
  } = {}) {
    if (!Array.isArray(points) || points.length < 2) return null;
    const p = clamp01(progress);
    if (p <= 0.001) return null;
    const norm = points.map((pt) => (Array.isArray(pt) ? { x: Number(pt[0]), y: Number(pt[1]) } : { x: Number(pt.x), y: Number(pt.y) }));
    const segLens = [];
    let totalLen = 0;
    for (let i = 1; i < norm.length; i++) {
      const len = Math.hypot(norm[i].x - norm[i - 1].x, norm[i].y - norm[i - 1].y);
      segLens.push(len);
      totalLen += len;
    }
    if (totalLen <= 0.001) return null;

    const targetLen = totalLen * p;
    const strokeCol = stroke || defaultStyle.accent || '#F59E0B';
    const glowCol = glowColor || strokeCol;

    let acc = 0;
    let tip = norm[0];
    ctx.save();
    ctx.beginPath();
    ctx.moveTo(norm[0].x, norm[0].y);
    for (let i = 0; i < segLens.length; i++) {
      const len = segLens[i];
      if (acc + len <= targetLen) {
        ctx.lineTo(norm[i + 1].x, norm[i + 1].y);
        tip = norm[i + 1];
        acc += len;
      } else {
        const u = len > 0 ? clamp01((targetLen - acc) / len) : 0;
        tip = {
          x: lerp(norm[i].x, norm[i + 1].x, u),
          y: lerp(norm[i].y, norm[i + 1].y, u),
        };
        ctx.lineTo(tip.x, tip.y);
        break;
      }
    }

    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    if (dash) ctx.setLineDash(dash);

    if (glowColor || !defaultStyle.isLight) {
      ctx.save();
      ctx.strokeStyle = `rgba(${parseRgbTriplet(glowCol)}, 0.24)`;
      ctx.lineWidth = lineWidth * 3.2;
      ctx.stroke();
      ctx.restore();
    }

    ctx.strokeStyle = strokeCol;
    ctx.lineWidth = lineWidth;
    ctx.stroke();
    ctx.restore();

    if (tipSpark && p > 0.01 && p < 0.995) {
      drawRadialGlow(ctx, tip.x, tip.y, Math.max(18, lineWidth * 5.5), glowCol, 0.55);
      ctx.save();
      ctx.fillStyle = '#FFFFFF';
      ctx.beginPath();
      ctx.arc(tip.x, tip.y, Math.max(2.5, lineWidth * 0.7), 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    }
    return tip;
  }

  function drawSpotlight(ctx, x, y, radius = 440, { color = '', opacity = 0.22 } = {}) {
    const r = Math.max(40, Number(radius) || 440);
    const hex = String(color || defaultStyle.accent || '#F59E0B').replace('#', '');
    let rgb = '245,158,11';
    if (/^[0-9a-fA-F]{6}$/.test(hex)) {
      rgb = `${parseInt(hex.slice(0, 2), 16)},${parseInt(hex.slice(2, 4), 16)},${parseInt(hex.slice(4, 6), 16)}`;
    }
    const op = clamp(opacity, 0, 0.65);
    const grad = ctx.createRadialGradient(x, y, 0, x, y, r);
    grad.addColorStop(0, `rgba(${rgb}, ${op})`);
    grad.addColorStop(0.55, `rgba(${rgb}, ${(op * 0.32).toFixed(3)})`);
    grad.addColorStop(1, `rgba(${rgb}, 0)`);
    ctx.save();
    ctx.fillStyle = grad;
    ctx.beginPath();
    ctx.arc(x, y, r, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }

  function drawKineticHeadline(ctx, {
    eyebrow = '',
    headline = '',
    subline = '',
    t = 0,
    duration = 4,
    style = defaultStyle,
  } = {}) {
    const st = style || defaultStyle;
    const safe = safeRect();
    const intro = easeOutQuart(seg(t, 0.0, 0.55));
    const outro = 1 - easeInOutCubic(seg(t, Math.max(0.5, duration - 0.24), duration));
    const alpha = intro * outro;
    const cy = Math.round(safe.y + safe.h * 0.44);
    const pad = 42;
    const ix = safe.x + pad;
    const iw = Math.max(240, safe.w - pad * 2);

    drawSpotlight(ctx, safe.x + safe.w * 0.5, cy, 480, { color: st.accent, opacity: st.isLight ? 0.14 : 0.24 });

    ctx.save();
    ctx.globalAlpha *= alpha;
    // Accent horizontal kinetic rule
    const barW = Math.round(110 * easeOutExpo(seg(t, 0.05, 0.5)));
    ctx.fillStyle = st.accent;
    ctx.fillRect(ix, cy - 150, barW, 8);

    if (eyebrow) {
      drawWrappedText(ctx, String(eyebrow).toUpperCase(), ix, cy - 122 + Math.round((1 - intro) * 16), iw, {
        fontSize: 28,
        weight: 700,
        family: 'mono',
        color: st.accent,
        maxLines: 1,
        id: 'kin_eye',
      });
    }
    if (headline) {
      const hSize = String(headline).length <= 10 ? 80 : 66;
      drawWrappedText(ctx, headline, ix, cy - 66 + Math.round((1 - intro) * 34), iw, {
        fontSize: hSize,
        weight: 800,
        family: st.titleFamily || 'sans',
        color: st.ink,
        lineHeight: 1.18,
        maxLines: 3,
        id: 'kin_head',
      });
    }
    if (subline) {
      const sp = easeOutQuart(seg(t, 0.28, 0.78));
      drawWrappedText(ctx, subline, ix, cy + 178 + Math.round((1 - sp) * 20), iw, {
        fontSize: 36,
        weight: 600,
        family: 'sans',
        color: st.muted,
        lineHeight: 1.35,
        maxLines: 2,
        alpha: sp,
        id: 'kin_sub',
      });
    }
    ctx.restore();
  }

  function drawParallaxStage(ctx, t = 0, duration = 4, {
    mode = 'auto',
    pan = 0,
    horizonY = 0.72,
    style = defaultStyle,
  } = {}) {
    const st = style || defaultStyle;
    const safe = safeRect();
    const isFable = mode === 'fable' || (mode === 'auto' && st.isLight);
    const drift = pan !== 0 ? pan : (t / Math.max(1, duration)) * 56;
    const groundY = Math.round(H * clamp(horizonY, 0.58, 0.80));

    drawGradientSky(ctx, st.bgStops, 180);

    ctx.save();
    if (isFable) {
      // Layer 1 (Far, 0.15x): soft distant layered paper hills
      const fx = -drift * 0.15;
      ctx.fillStyle = 'rgba(180, 165, 145, 0.22)';
      ctx.beginPath();
      ctx.moveTo(-80, groundY);
      ctx.quadraticCurveTo(W * 0.26 + fx, groundY - 220, W * 0.58 + fx, groundY - 60);
      ctx.quadraticCurveTo(W * 0.85 + fx, groundY - 190, W + 80, groundY - 30);
      ctx.lineTo(W + 80, H);
      ctx.lineTo(-80, H);
      ctx.closePath();
      ctx.fill();

      // Layer 2 (Mid, 0.45x): geometric stage arches & soft spotlight
      const mx = -drift * 0.45;
      drawSpotlight(ctx, W * 0.5, groundY - 320, 520, { color: st.accent, opacity: 0.11 });
      ctx.fillStyle = 'rgba(140, 125, 108, 0.13)';
      for (let i = -1; i <= 2; i++) {
        const ax = i * 420 + 180 + mx;
        drawRoundedRect(ctx, ax, groundY - 340, 170, 340, 85);
        ctx.fill();
      }

      // Layer 3 (Near, 1.0x): warm grounded stage floor + horizon line
      ctx.fillStyle = 'rgba(214, 202, 185, 0.45)';
      ctx.fillRect(0, groundY, W, H - groundY);
      ctx.strokeStyle = 'rgba(28, 25, 23, 0.18)';
      ctx.lineWidth = 2.5;
      ctx.beginPath();
      ctx.moveTo(0, groundY);
      ctx.lineTo(W, groundY);
      ctx.stroke();
    } else {
      // Nocturne (夜曲): Far subtle dot-grid + Mid concentric focus rings + Spotlight + Horizon
      const fx = -(drift * 0.18) % 96;
      ctx.strokeStyle = st.grid;
      ctx.lineWidth = 1;
      ctx.beginPath();
      for (let x = 60 + fx; x <= W; x += 96) {
        ctx.moveTo(x, 120);
        ctx.lineTo(x, groundY);
      }
      for (let y = 160; y <= groundY; y += 96) {
        ctx.moveTo(60, y);
        ctx.lineTo(W - 60, y);
      }
      ctx.stroke();

      drawSpotlight(ctx, W * 0.5, groundY - 340, 540, { color: st.accent, opacity: 0.22 });

      const mx = -drift * 0.42;
      ctx.strokeStyle = 'rgba(248, 250, 252, 0.08)';
      ctx.lineWidth = 1.5;
      for (let r = 210; r <= 470; r += 130) {
        ctx.beginPath();
        ctx.arc(W * 0.5 + mx * 0.3, groundY - 340, r, 0, Math.PI * 2);
        ctx.stroke();
      }

      ctx.fillStyle = 'rgba(2, 6, 23, 0.38)';
      ctx.fillRect(0, groundY, W, H - groundY);
      ctx.strokeStyle = 'rgba(148, 163, 184, 0.22)';
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(safe.x, groundY);
      ctx.lineTo(safe.right, groundY);
      ctx.stroke();
    }
    ctx.restore();

    const stageTop = safe.y + 40;
    const stageBottom = reserveSubtitleBand ? safe.bottom - 20 : safe.bottom - 110;
    return {
      x: safe.x,
      y: stageTop,
      w: safe.w,
      h: Math.max(480, stageBottom - stageTop),
      cx: Math.round(safe.x + safe.w / 2),
      cy: Math.round((stageTop + stageBottom) / 2),
      groundY,
      right: safe.right,
      bottom: stageBottom,
    };
  }

  function drawSilhouetteFigure(ctx, x, y, scale = 1, {
    pose = 'stand',
    color = '',
    accent = '',
    t = 0,
  } = {}) {
    const bodyColor = color || defaultStyle.ink;
    const accentColor = accent || defaultStyle.accent;
    const breathe = Math.sin(t * 2.8) * 2.5;
    const armSwing = pose === 'walk' ? Math.sin(t * 6) * 24 : (pose === 'reach' ? -46 : 0);

    ctx.save();
    ctx.translate(x, y);
    ctx.scale(scale, scale);

    // Ground contact shadow
    ctx.fillStyle = 'rgba(0, 0, 0, 0.16)';
    ctx.beginPath();
    ctx.ellipse(0, 6, 56, 12, 0, 0, Math.PI * 2);
    ctx.fill();

    // Legs (flat colorblock)
    ctx.fillStyle = bodyColor;
    const stride = pose === 'walk' ? Math.sin(t * 6) * 18 : 0;
    drawRoundedRect(ctx, -28 + stride * 0.5, -110, 22, 110, 10);
    ctx.fill();
    drawRoundedRect(ctx, 6 - stride * 0.5, -110, 22, 110, 10);
    ctx.fill();

    // Torso block (colorblock coat)
    ctx.fillStyle = bodyColor;
    drawRoundedRect(ctx, -42, -238 + breathe, 84, 138, 28);
    ctx.fill();

    // Accent scarf / lapel highlight
    ctx.fillStyle = accentColor;
    drawRoundedRect(ctx, -12, -230 + breathe, 24, 56, 8);
    ctx.fill();

    // Arms
    ctx.save();
    ctx.translate(38, -214 + breathe);
    ctx.rotate(degToRad(armSwing - 12));
    ctx.fillStyle = bodyColor;
    drawRoundedRect(ctx, -10, 0, 20, 96, 10);
    ctx.fill();
    ctx.restore();

    ctx.save();
    ctx.translate(-38, -214 + breathe);
    ctx.rotate(degToRad(pose === 'think' ? -32 : -armSwing + 12));
    ctx.fillStyle = bodyColor;
    drawRoundedRect(ctx, -10, 0, 20, 96, 10);
    ctx.fill();
    ctx.restore();

    // Clean silhouette head (no facial details per aesthetic rules)
    ctx.fillStyle = bodyColor;
    ctx.beginPath();
    ctx.arc(0, -278 + breathe, 32, 0, Math.PI * 2);
    ctx.fill();

    ctx.restore();
  }

  function drawCinemaCaption(ctx, text, t = 0, duration = 4, style = defaultStyle) {
    if (!text || reserveSubtitleBand || hideSubtitles) return;
    const st = style || defaultStyle;
    const safe = safeRect();
    const cin = easeOutQuart(seg(t, 0.10, 0.36));
    const cout = 1 - easeInOutCubic(seg(t, Math.max(0.4, duration - 0.22), duration));
    const alpha = cin * cout;
    if (alpha <= 0.02) return;

    // Minimalist vibe-knowledge-film single-line cinema subtitle (no clunky grey card!)
    const capY = safe.bottom - 88 + Math.round((1 - cin) * 14);
    ctx.save();
    ctx.globalAlpha *= alpha;
    // Ultra-subtle soft bottom gradient scrim behind text for guaranteed legibility
    const scrim = ctx.createLinearGradient(0, capY - 22, 0, capY + 86);
    if (st.isLight) {
      scrim.addColorStop(0, 'rgba(244, 237, 224, 0)');
      scrim.addColorStop(0.5, 'rgba(244, 237, 224, 0.72)');
      scrim.addColorStop(1, 'rgba(244, 237, 224, 0)');
    } else {
      scrim.addColorStop(0, 'rgba(9, 14, 26, 0)');
      scrim.addColorStop(0.5, 'rgba(9, 14, 26, 0.72)');
      scrim.addColorStop(1, 'rgba(9, 14, 26, 0)');
    }
    ctx.fillStyle = scrim;
    ctx.fillRect(safe.x - 16, capY - 22, safe.w + 32, 108);

    drawWrappedText(ctx, text, safe.x + safe.w / 2, capY, safe.w - 32, {
      fontSize: 38,
      weight: 700,
      family: 'sans',
      color: st.ink,
      align: 'center',
      lineHeight: 1.28,
      maxLines: 2,
      shadowColor: st.isLight ? 'rgba(255,255,255,0.65)' : 'rgba(0,0,0,0.65)',
      shadowBlur: 8,
      id: 'cinema_caption',
    });
    ctx.restore();
  }

  /**
   * Ordo V3 16:9 Pure-Caption Cinema Subtitle Engine.
   * Automatically handles fade-in (0.28s) / fade-out (0.25s), silent reveal gaps,
   * center_blank philosophical statements, and strict 80%-95% bottom band lock.
   */
  function drawCinemaSubtitle(ctx, subtitles, t = 0, style = defaultStyle) {
    if (hideSubtitles || reserveSubtitleBand) return;
    const effectiveSubs = (Array.isArray(defaultSubtitles) && defaultSubtitles.length > 0)
      ? defaultSubtitles
      : subtitles;
    if (typeof effectiveSubs === 'string') {
      drawCinemaCaption(ctx, effectiveSubs, t, 4, style);
      return;
    }
    if (!Array.isArray(effectiveSubs) || effectiveSubs.length === 0) return;

    const active = effectiveSubs.find((sub) => {
      if (!sub || !sub.text) return false;
      const start = Number(sub.startSec ?? sub.start ?? 0);
      const end = Number(sub.endSec ?? sub.end ?? 0);
      return t >= start && t <= end;
    });
    if (!active) return;

    const st = style || defaultStyle;
    const start = Number(active.startSec ?? active.start ?? 0);
    const end = Number(active.endSec ?? active.end ?? start + 3);
    const span = Math.max(0.4, end - start);
    const fadeIn = Math.min(0.28, span * 0.25);
    const fadeOut = Math.min(0.25, span * 0.25);
    const cin = easeOutQuart(seg(t, start, start + fadeIn));
    const cout = 1 - easeInOutCubic(seg(t, Math.max(start + fadeIn, end - fadeOut), end));
    const alpha = clamp01(cin * cout);
    if (alpha <= 0.015) return;

    const isLandscape = W > H;
    const isCenterBlank = active.mode === 'center_blank' || active.drawMode === 'blank';

    ctx.save();
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    if (isCenterBlank) {
      const fontSize = isLandscape ? 58 : 54;
      const yPos = Math.round(H * 0.455 + (1 - cin) * 14);
      drawWrappedText(ctx, String(active.text), W / 2, yPos, Math.round(W * 0.78), {
        fontSize,
        weight: 700,
        family: 'serif',
        color: st.ink,
        align: 'center',
        lineHeight: 1.32,
        maxLines: 2,
        alpha,
        shadowColor: st.isLight ? 'rgba(255,255,255,0.45)' : 'rgba(0,0,0,0.55)',
        shadowBlur: 12,
        isSubtitleOverlay: true,
        id: 'cinema_sub_center',
      });
    } else {
      const text = String(active.text);
      const maxW = Math.round(W * (isLandscape ? 0.88 : 0.84));
      let fontSize = isLandscape ? 45 : 38;
      let maxLines = 2;
      let baseRatio = 0.865;
      if (isLandscape) {
        // Fit single line cleanly inside 80%-95% band; shrink down to 38px before allowing 2 lines shifted upward
        let fitsSingle = false;
        for (const candidate of [45, 42, 38]) {
          ctx.font = font(candidate, 600, 'sans');
          if (ctx.measureText(text).width <= maxW) {
            fontSize = candidate;
            maxLines = 1;
            fitsSingle = true;
            break;
          }
        }
        if (!fitsSingle) {
          fontSize = 38;
          maxLines = 2;
          baseRatio = 0.84;
        }
      }
      // Strictly locked inside 80%-95% bottom safe band for 16:9 with soft theme-matched backdrop scrim
      if (isLandscape) {
        const bgStops = Array.isArray(st.bgStops) && st.bgStops.length > 0 ? st.bgStops : null;
        const bottomStop = bgStops ? bgStops[bgStops.length - 1] : (st.isLight ? '#F4EDE0' : '#0B0F1A');
        const scrimRgb = parseRgbTriplet(bottomStop, st.isLight ? '244,237,224' : '11,15,26');
        const scrimTop = Math.round(H * 0.76);
        const scrimGrad = ctx.createLinearGradient(0, scrimTop, 0, H);
        scrimGrad.addColorStop(0, `rgba(${scrimRgb},0)`);
        scrimGrad.addColorStop(0.28, `rgba(${scrimRgb},${(0.76 * alpha).toFixed(3)})`);
        scrimGrad.addColorStop(0.58, `rgba(${scrimRgb},${(0.93 * alpha).toFixed(3)})`);
        scrimGrad.addColorStop(1, `rgba(${scrimRgb},${(0.97 * alpha).toFixed(3)})`);
        ctx.fillStyle = scrimGrad;
        ctx.fillRect(0, scrimTop, W, H - scrimTop);
      }
      const yPos = isLandscape
        ? Math.round(H * baseRatio + (1 - cin) * 8)
        : Math.round(safeRect().bottom - 88 + (1 - cin) * 10);
      drawWrappedText(ctx, text, W / 2, yPos, maxW, {
        fontSize,
        weight: 600,
        family: 'sans',
        color: st.ink,
        align: 'center',
        lineHeight: 1.24,
        maxLines,
        alpha,
        shadowColor: st.isLight ? 'rgba(255,255,255,0.75)' : 'rgba(0,0,0,0.78)',
        shadowBlur: 10,
        isSubtitleOverlay: true,
        id: 'cinema_sub_bottom',
      });
    }
    ctx.restore();
  }

  function drawSubtitleOverlay(ctx, t, audioWords = [], opts = {}) {
    if (hideSubtitles) return;
    if (!Array.isArray(audioWords) || audioWords.length === 0) return;
    const tMs = t * 1000;
    const groups = [];
    let cur = { text: '', startMs: 0, endMs: 0 };
    for (const w of audioWords) {
      const txt = String(w.text || '').trim();
      if (!txt) continue;
      const startMs = Number(w.offsetMs ?? w.startMs ?? 0);
      const endMs = startMs + Number(w.durationMs ?? 250);
      if (!cur.text) {
        cur = { text: txt, startMs, endMs };
      } else if (cur.text.length + txt.length <= 15 && startMs - cur.endMs < 450) {
        cur.text += txt;
        cur.endMs = Math.max(cur.endMs, endMs);
      } else {
        groups.push(cur);
        cur = { text: txt, startMs, endMs };
      }
    }
    if (cur.text) groups.push(cur);

    const active = groups.find((g) => tMs >= g.startMs - 40 && tMs <= g.endMs + 180);
    if (!active) return;

    const band = subtitleBandRect();
    const bgColor = opts.bgColor || 'rgba(15, 23, 42, 0.72)';
    const textColor = opts.textColor || '#F8FAFC';
    const fontSize = opts.fontSize || 42;

    ctx.save();
    ctx.font = font(fontSize, 700, 'sans');
    const textW = Math.min(band.w - 40, ctx.measureText(active.text).width);
    const pillW = Math.min(band.w, textW + 48);
    const pillH = Math.round(fontSize * 1.65);
    const pillX = band.x + (band.w - pillW) / 2;
    const pillY = band.y + (band.h - pillH) / 2;

    ctx.fillStyle = bgColor;
    drawRoundedRect(ctx, pillX, pillY, pillW, pillH, 16);
    ctx.fill();

    drawWrappedText(ctx, active.text, pillX + pillW / 2, pillY + Math.round((pillH - fontSize) / 2) - 2, pillW - 32, {
      fontSize,
      weight: 700,
      family: 'sans',
      color: textColor,
      align: 'center',
      maxLines: 2,
      isSubtitleOverlay: true,
      id: '__subtitle_overlay__',
    });
    ctx.restore();
  }

  // =========================================================================
  // Motion Graphics / Editorial Data Primitives (16:9 Bloomberg / Apple / ByteByteGo)
  // =========================================================================

  function drawEditorialGrid(ctx, { spacing = 64, dot = false, opacity = 0.06, style = defaultStyle } = {}) {
    const st = style || defaultStyle;
    const step = clamp(Number(spacing) || 64, 24, 180);
    const alpha = clamp(Number(opacity) ?? 0.06, 0.01, 0.25);
    const baseRgb = parseRgbTriplet(st.ink, st.isLight ? '28,25,23' : '226,232,240');
    const stageBottom = Math.round(H * 0.80);
    ctx.save();
    if (dot) {
      ctx.fillStyle = `rgba(${baseRgb},${alpha.toFixed(3)})`;
      for (let y = step / 2; y < stageBottom; y += step) {
        for (let x = step / 2; x < W; x += step) {
          ctx.beginPath();
          ctx.arc(x, y, 1.8, 0, Math.PI * 2);
          ctx.fill();
        }
      }
    } else {
      ctx.strokeStyle = `rgba(${baseRgb},${alpha.toFixed(3)})`;
      ctx.lineWidth = 1;
      ctx.beginPath();
      for (let x = 0; x <= W; x += step) {
        ctx.moveTo(x + 0.5, 0);
        ctx.lineTo(x + 0.5, stageBottom);
      }
      for (let y = 0; y <= stageBottom; y += step) {
        ctx.moveTo(0, y + 0.5);
        ctx.lineTo(W, y + 0.5);
      }
      ctx.stroke();
    }
    ctx.restore();
  }

  function drawGlassCard(ctx, x, y, w, h, {
    radius = 22,
    accentTop = false,
    accentLeft = false,
    highlight = false,
    alpha = 1,
    style = defaultStyle,
  } = {}) {
    const st = style || defaultStyle;
    const a = clamp01(alpha);
    if (a <= 0.01 || w <= 0 || h <= 0) return;
    const accentRgb = parseRgbTriplet(st.accent, st.isLight ? '220,38,38' : '245,158,11');
    const inkRgb = parseRgbTriplet(st.ink, st.isLight ? '28,25,23' : '248,250,252');
    ctx.save();
    ctx.globalAlpha *= a;

    // Soft elevated ground shadow
    ctx.save();
    ctx.shadowColor = st.isLight ? 'rgba(28,25,23,0.08)' : 'rgba(0,0,0,0.42)';
    ctx.shadowBlur = highlight ? 36 : 24;
    ctx.shadowOffsetY = highlight ? 14 : 10;
    const grad = ctx.createLinearGradient(x, y, x, y + h);
    if (st.isLight) {
      grad.addColorStop(0, highlight ? 'rgba(255,254,250,0.98)' : 'rgba(255,253,248,0.94)');
      grad.addColorStop(1, highlight ? 'rgba(248,243,233,0.96)' : 'rgba(244,237,224,0.92)');
    } else {
      grad.addColorStop(0, highlight ? `rgba(${accentRgb},0.12)` : 'rgba(30,41,59,0.78)');
      grad.addColorStop(0.32, highlight ? 'rgba(23,32,48,0.90)' : 'rgba(18,26,41,0.82)');
      grad.addColorStop(1, 'rgba(11,17,29,0.88)');
    }
    ctx.fillStyle = grad;
    drawRoundedRect(ctx, x, y, w, h, radius);
    ctx.fill();
    ctx.restore();

    // Fine border & inner top sheen
    ctx.strokeStyle = highlight ? `rgba(${accentRgb},${st.isLight ? '0.68' : '0.62'})` : `rgba(${inkRgb},${st.isLight ? '0.12' : '0.13'})`;
    ctx.lineWidth = highlight ? 2.2 : 1.25;
    drawRoundedRect(ctx, x, y, w, h, radius);
    ctx.stroke();

    if (!st.isLight) {
      ctx.strokeStyle = `rgba(255,255,255,${highlight ? '0.16' : '0.07'})`;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(x + radius, y + 1.5);
      ctx.lineTo(x + w - radius, y + 1.5);
      ctx.stroke();
    }

    if (accentTop) {
      ctx.fillStyle = st.accent;
      drawRoundedRect(ctx, x + 28, y + 18, Math.min(72, Math.max(28, w * 0.14)), 5, 3);
      ctx.fill();
    }
    if (accentLeft) {
      ctx.fillStyle = st.accent;
      drawRoundedRect(ctx, x + 0.5, y + 26, 6, Math.max(20, h - 52), 3);
      ctx.fill();
    }
    ctx.restore();
  }

  function drawMinimalIcon(ctx, name, cx, cy, size = 32, { color, strokeWidth = 2.4, style = defaultStyle } = {}) {
    const st = style || defaultStyle;
    const stroke = color || st.accent;
    const s = clamp(Number(size) || 32, 16, 120) / 24;
    ctx.save();
    ctx.translate(cx, cy);
    ctx.scale(s, s);
    ctx.strokeStyle = stroke;
    ctx.fillStyle = stroke;
    ctx.lineWidth = clamp(strokeWidth / s, 1.4, 3.2);
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';

    const k = String(name || '').trim().toLowerCase();
    if (k === 'coffee') {
      ctx.beginPath();
      ctx.moveTo(-7, -3); ctx.lineTo(5, -3); ctx.lineTo(4, 7); ctx.quadraticCurveTo(-1, 10, -6, 7); ctx.closePath();
      ctx.stroke();
      ctx.beginPath(); ctx.arc(5.5, 1.5, 3, -Math.PI / 2, Math.PI / 2); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(-4, -9); ctx.lineTo(-4, -6); ctx.moveTo(0, -10); ctx.lineTo(0, -6); ctx.moveTo(4, -9); ctx.lineTo(4, -6); ctx.stroke();
    } else if (k === 'coin') {
      ctx.beginPath(); ctx.arc(0, 0, 9, 0, Math.PI * 2); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(-3, -4); ctx.lineTo(0, -1); ctx.lineTo(3, -4); ctx.moveTo(-4, 0); ctx.lineTo(4, 0); ctx.moveTo(-4, 3); ctx.lineTo(4, 3); ctx.moveTo(0, -1); ctx.lineTo(0, 6); ctx.stroke();
    } else if (k === 'trend_up') {
      ctx.beginPath(); ctx.moveTo(-9, 6); ctx.lineTo(-2, -1); ctx.lineTo(2, 3); ctx.lineTo(9, -5); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(4, -5); ctx.lineTo(9, -5); ctx.lineTo(9, 0); ctx.stroke();
    } else if (k === 'trend_down') {
      ctx.beginPath(); ctx.moveTo(-9, -5); ctx.lineTo(-2, 2); ctx.lineTo(2, -2); ctx.lineTo(9, 6); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(4, 6); ctx.lineTo(9, 6); ctx.lineTo(9, 1); ctx.stroke();
    } else if (k === 'store') {
      ctx.beginPath(); ctx.moveTo(-9, -2); ctx.lineTo(-7, -8); ctx.lineTo(7, -8); ctx.lineTo(9, -2); ctx.closePath(); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(-7, -2); ctx.lineTo(-7, 8); ctx.lineTo(7, 8); ctx.lineTo(7, -2); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(-2, 8); ctx.lineTo(-2, 3); ctx.lineTo(2, 3); ctx.lineTo(2, 8); ctx.stroke();
    } else if (k === 'users') {
      ctx.beginPath(); ctx.arc(-3, -4, 3.5, 0, Math.PI * 2); ctx.stroke();
      ctx.beginPath(); ctx.arc(-3, 9, 6.5, Math.PI * 1.15, Math.PI * 1.85); ctx.stroke();
      ctx.beginPath(); ctx.arc(5, -3, 2.5, 0, Math.PI * 2); ctx.stroke();
      ctx.beginPath(); ctx.arc(5, 8, 5, Math.PI * 1.25, Math.PI * 1.85); ctx.stroke();
    } else if (k === 'clock') {
      ctx.beginPath(); ctx.arc(0, 0, 9, 0, Math.PI * 2); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(0, -5); ctx.lineTo(0, 0); ctx.lineTo(4, 3); ctx.stroke();
    } else if (k === 'shield') {
      ctx.beginPath(); ctx.moveTo(0, -9); ctx.lineTo(8, -5); ctx.lineTo(7, 3); ctx.quadraticCurveTo(0, 10, 0, 10); ctx.quadraticCurveTo(-7, 3, -7, 3); ctx.lineTo(-8, -5); ctx.closePath(); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(-3, 0); ctx.lineTo(-0.5, 2.5); ctx.lineTo(4, -2.5); ctx.stroke();
    } else if (k === 'cpu') {
      ctx.beginPath(); drawRoundedRect(ctx, -6, -6, 12, 12, 2); ctx.stroke();
      ctx.beginPath(); drawRoundedRect(ctx, -2.5, -2.5, 5, 5, 1); ctx.stroke();
      ctx.beginPath();
      for (const o of [-3.5, 0, 3.5]) {
        ctx.moveTo(o, -9.5); ctx.lineTo(o, -6); ctx.moveTo(o, 6); ctx.lineTo(o, 9.5);
        ctx.moveTo(-9.5, o); ctx.lineTo(-6, o); ctx.moveTo(6, o); ctx.lineTo(9.5, o);
      }
      ctx.stroke();
    } else if (k === 'database') {
      ctx.beginPath(); ctx.ellipse(0, -6, 8, 3, 0, 0, Math.PI * 2); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(-8, -6); ctx.lineTo(-8, 6); ctx.ellipse(0, 6, 8, 3, 0, Math.PI, 0, true); ctx.lineTo(8, -6); ctx.stroke();
      ctx.beginPath(); ctx.ellipse(0, 0, 8, 3, 0, 0, Math.PI); ctx.stroke();
    } else if (k === 'zap') {
      ctx.beginPath(); ctx.moveTo(1, -9); ctx.lineTo(-6, 1); ctx.lineTo(0, 1); ctx.lineTo(-1, 9); ctx.lineTo(6, -1); ctx.lineTo(0, -1); ctx.closePath(); ctx.stroke();
    } else {
      ctx.beginPath(); ctx.arc(0, 0, 8.5, 0, Math.PI * 2); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(-4, 0.5); ctx.lineTo(-1, 3.5); ctx.lineTo(4.5, -3); ctx.stroke();
    }
    ctx.restore();
  }

  function drawSourceBadge(ctx, text = '行业测算示意', {
    x = 1790,
    y = 90,
    align = 'right',
    style = defaultStyle,
  } = {}) {
    const st = style || defaultStyle;
    const clean = String(text || '').trim();
    if (!clean) return;
    const safe = safeRect();
    const inkRgb = parseRgbTriplet(st.ink, st.isLight ? '28,25,23' : '248,250,252');
    const clampedY = clamp(y, safe.y + 4, 790);
    ctx.save();
    ctx.font = font(20, 600, 'sans');
    const tw = Math.ceil(ctx.measureText(clean).width);
    const padX = 16;
    const pillW = tw + padX * 2 + 12;
    const pillH = 34;
    let pillX = x;
    if (align === 'right') pillX = x - pillW;
    else if (align === 'center') pillX = x - pillW / 2;
    pillX = clamp(pillX, safe.x + 8, safe.right - pillW - 8);

    ctx.fillStyle = st.isLight ? 'rgba(28,25,23,0.06)' : `rgba(${inkRgb},0.08)`;
    ctx.strokeStyle = st.isLight ? 'rgba(28,25,23,0.16)' : `rgba(${inkRgb},0.20)`;
    ctx.lineWidth = 1;
    drawRoundedRect(ctx, pillX, clampedY, pillW, pillH, 17);
    ctx.fill();
    ctx.stroke();

    ctx.fillStyle = st.accent;
    ctx.beginPath();
    ctx.arc(pillX + 14, clampedY + pillH / 2, 3.5, 0, Math.PI * 2);
    ctx.fill();

    drawWrappedText(ctx, clean, pillX + 26, clampedY + 6, tw + 12, {
      fontSize: 20,
      weight: 600,
      family: 'sans',
      color: st.muted,
      maxLines: 1,
      id: `src_badge_${Math.round(clampedY)}`,
    });
    ctx.restore();
  }

  function drawBigMetric(ctx, x, y, w, h, {
    value = 0,
    prefix = '',
    suffix = '',
    decimals = 1,
    label = '',
    delta = '',
    deltaPositive = true,
    note = '',
    icon = '',
    highlight = false,
    progress = 1,
    style = defaultStyle,
  } = {}) {
    const st = style || defaultStyle;
    const p = clamp01(progress);
    if (p <= 0.01) return;
    const ep = easeOutExpo(p);
    const numVal = Number(value);
    const shownVal = Number.isFinite(numVal)
      ? `${prefix}${(numVal * ep).toFixed(Math.max(0, Math.min(3, decimals)))}${suffix}`
      : `${prefix}${String(value)}${suffix}`;

    const lift = Math.min(Math.round((1 - easeOutCubic(p)) * 18), Math.max(0, Math.round(h * 0.08)));
    const cardY = y + lift;
    const cardH = Math.max(48, h - lift);
    const isUltraCompact = h < 130;
    const isMedium = h >= 130 && h < 215;

    drawGlassCard(ctx, x, cardY, w, cardH, { highlight, accentTop: h >= 145, alpha: clamp01(p * 1.6), style: st });

    const padX = Math.max(20, Math.round(w * 0.065));
    const innerW = Math.max(60, w - padX * 2);
    ctx.save();
    ctx.globalAlpha *= clamp01(p * 1.5);

    if (isUltraCompact) {
      // Horizontal split inside compact cards (e.g. h=96): label/delta on left, big value on right, zero overlap
      const valSize = clamp(Math.round(Math.min(cardH * 0.44, innerW * 0.16)), 26, 46);
      const valBoxW = Math.min(innerW * 0.52, Math.max(110, shownVal.length * valSize * 0.66 + 14));
      const leftW = Math.max(80, innerW - valBoxW - 14);
      const hasSub = Boolean((delta || note) && cardH >= 74);
      const lblSize = clamp(Math.round(cardH * 0.21), 16, 22);
      const subSize = clamp(Math.round(cardH * 0.175), 14, 18);
      const lblY = hasSub
        ? cardY + Math.max(10, Math.round((cardH - lblSize - subSize - 10) / 2))
        : cardY + Math.round((cardH - lblSize) / 2);

      if (label) {
        drawWrappedText(ctx, label, x + padX, lblY, leftW, {
          fontSize: lblSize,
          weight: 700,
          family: 'sans',
          color: st.ink,
          maxLines: 1,
          id: `bm_lbl_${Math.round(x)}_${Math.round(y)}`,
        });
      }
      if (hasSub) {
        const subText = delta || note;
        const subCol = delta
          ? (deltaPositive ? (st.isLight ? '#047857' : '#34D399') : (st.isLight ? '#B91C1C' : '#F87171'))
          : st.muted;
        drawWrappedText(ctx, subText, x + padX, lblY + lblSize + 8, leftW, {
          fontSize: subSize,
          weight: delta ? 700 : 500,
          family: 'sans',
          color: subCol,
          maxLines: 1,
          id: `bm_sub_${Math.round(x)}_${Math.round(y)}`,
        });
      }
      drawWrappedText(ctx, shownVal, x + w - padX, cardY + Math.round((cardH - valSize) / 2), valBoxW, {
        fontSize: valSize,
        weight: 800,
        family: 'mono',
        color: highlight ? st.accent : st.ink,
        align: 'right',
        maxLines: 1,
        id: `bm_val_${Math.round(x)}_${Math.round(y)}`,
      });
      ctx.restore();
      return;
    }

    if (icon) {
      drawMinimalIcon(ctx, icon, x + w - padX - 20, cardY + (isMedium ? 36 : 54), isMedium ? 28 : 34, {
        color: highlight ? st.accent : st.muted,
        style: st,
      });
    }
    const lblSize = isMedium ? 21 : 26;
    const lblY = cardY + (isMedium ? 20 : 38);
    if (label) {
      drawWrappedText(ctx, label, x + padX, lblY, icon ? innerW - 52 : innerW, {
        fontSize: lblSize,
        weight: 600,
        family: 'sans',
        color: st.muted,
        maxLines: 1,
        id: `bm_lbl_${Math.round(x)}_${Math.round(y)}`,
      });
    }

    const numSize = isMedium
      ? clamp(Math.round(Math.min(cardH * 0.31, innerW / Math.max(3.6, shownVal.length * 0.62))), 34, 62)
      : clamp(Math.round(Math.min(cardH * 0.34, innerW / Math.max(3.6, shownVal.length * 0.62))), 50, 122);
    const numY = Math.max(lblY + lblSize + 10, cardY + Math.round(cardH * (isMedium ? 0.33 : 0.34)));
    drawWrappedText(ctx, shownVal, x + padX, numY, innerW, {
      fontSize: numSize,
      weight: 800,
      family: 'mono',
      color: highlight ? st.accent : st.ink,
      maxLines: 1,
      id: `bm_val_${Math.round(x)}_${Math.round(y)}`,
    });

    const minBottomY = numY + numSize + 12;
    const maxBottomY = cardY + cardH - 42;
    if (minBottomY <= maxBottomY) {
      const bottomY = Math.min(maxBottomY, numY + numSize + (isMedium ? 12 : 20));
      if (delta) {
        const badgeCol = deltaPositive ? (st.isLight ? '#047857' : '#34D399') : (st.isLight ? '#B91C1C' : '#F87171');
        const badgeBg = deltaPositive
          ? (st.isLight ? 'rgba(4,120,87,0.10)' : 'rgba(52,211,153,0.14)')
          : (st.isLight ? 'rgba(185,28,28,0.10)' : 'rgba(248,113,113,0.15)');
        const dSize = isMedium ? 18 : 21;
        ctx.font = font(dSize, 700, 'sans');
        const dw = Math.min(innerW, Math.ceil(ctx.measureText(delta).width) + 26);
        const bh = isMedium ? 30 : 36;
        ctx.fillStyle = badgeBg;
        drawRoundedRect(ctx, x + padX, bottomY, dw, bh, 10);
        ctx.fill();
        drawWrappedText(ctx, delta, x + padX + 13, bottomY + Math.round((bh - dSize) / 2), innerW - 20, {
          fontSize: dSize,
          weight: 700,
          family: 'sans',
          color: badgeCol,
          maxLines: 1,
          id: `bm_dlt_${Math.round(x)}_${Math.round(y)}`,
        });
      } else if (note) {
        drawWrappedText(ctx, note, x + padX, bottomY + 2, innerW, {
          fontSize: isMedium ? 19 : 22,
          weight: 500,
          family: 'sans',
          color: st.muted,
          maxLines: 1,
          id: `bm_note_${Math.round(x)}_${Math.round(y)}`,
        });
      }
    }
    ctx.restore();
  }

  function drawCostBreakdownBar(ctx, x, y, w, h, items = [], {
    title = '',
    totalLabel = '',
    unit = '元',
    progress = 1,
    highlightLast = true,
    footnote = '',
    style = defaultStyle,
  } = {}) {
    const st = style || defaultStyle;
    const list = Array.isArray(items) ? items.slice(0, 6).filter((it) => it && Number(it.value) > 0) : [];
    if (!list.length) return;
    const p = clamp01(progress);
    if (p <= 0.01) return;

    drawGlassCard(ctx, x, y, w, h, { alpha: clamp01(p * 1.5), style: st });

    const padX = Math.max(24, Math.min(44, Math.round(w * 0.03)));
    const innerW = Math.max(120, w - padX * 2);
    const accentRgb = parseRgbTriplet(st.accent, st.isLight ? '220,38,38' : '245,158,11');
    const mutedRgb = parseRgbTriplet(st.muted, st.isLight ? '87,83,78' : '148,163,184');
    const palette = st.isLight
      ? ['#57534E', '#78716C', '#44403C', '#A8A29E', '#292524', st.accent]
      : ['#334155', '#475569', '#64748B', '#3B82F6', '#0EA5E9', st.accent];

    // Strict box-budget layout: never overflows [y, y + h] even when caller passes compact h=150
    const padTop = h >= 280 ? 26 : (h >= 200 ? 16 : 10);
    const padBot = h >= 280 ? 16 : 8;
    const hasHeader = Boolean(title || totalLabel);
    const titleSize = h >= 280 ? 30 : (h >= 200 ? 22 : 18);
    const totalSize = h >= 280 ? 26 : (h >= 200 ? 20 : 17);
    const headerH = hasHeader ? titleSize + (h >= 240 ? 20 : 10) : 0;

    if (title) {
      drawWrappedText(ctx, title, x + padX, y + padTop, innerW * 0.64, {
        fontSize: titleSize,
        weight: 700,
        family: 'sans',
        color: st.ink,
        maxLines: 1,
        id: `cb_title_${Math.round(y)}`,
      });
    }
    if (totalLabel) {
      drawWrappedText(ctx, totalLabel, x + w - padX, y + padTop + Math.max(0, Math.round((titleSize - totalSize) / 2)), innerW * 0.34, {
        fontSize: totalSize,
        weight: 700,
        family: 'mono',
        color: st.accent,
        align: 'right',
        maxLines: 1,
        id: `cb_total_${Math.round(y)}`,
      });
    }

    const showFootnote = Boolean(footnote && h >= 255);
    const footH = showFootnote ? 40 : 0;
    const midTop = y + padTop + headerH;
    const midBottom = y + h - padBot - footH;
    const midH = Math.max(40, midBottom - midTop);

    // 3 density tiers strictly constrained inside [midTop, midBottom]
    let barH;
    let legendGap;
    let legendTier; // 'spacious' (3 lines) | 'medium' (2 lines) | 'compact' (1 line)
    if (midH >= 195) {
      legendTier = 'spacious';
      barH = clamp(Math.round(midH * 0.36), 48, 92);
      legendGap = 24;
    } else if (midH >= 115) {
      legendTier = 'medium';
      barH = clamp(Math.round(midH * 0.40), 30, 52);
      legendGap = 12;
    } else {
      legendTier = 'compact';
      barH = clamp(Math.round(midH * 0.46), 22, 42);
      legendGap = 8;
    }
    const barY = midTop + 2;
    const total = list.reduce((sum, it) => sum + Number(it.value || 0), 0) || 1;
    const segGap = 6;
    const availW = innerW - segGap * (list.length - 1);

    // Track background
    ctx.save();
    ctx.fillStyle = st.isLight ? 'rgba(28,25,23,0.06)' : 'rgba(255,255,255,0.06)';
    drawRoundedRect(ctx, x + padX, barY, innerW, barH, Math.min(16, Math.round(barH / 3)));
    ctx.fill();

    let curX = x + padX;
    const segmentsMeta = [];
    list.forEach((it, idx) => {
      const share = Number(it.value) / total;
      const fullSegW = Math.max(18, Math.round(availW * share));
      const delay = idx * 0.08;
      const segP = easeOutExpo(clamp01((p - delay) / 0.52));
      const isHighlight = Boolean(it.highlight) || (highlightLast && idx === list.length - 1);
      const col = it.color || (isHighlight ? st.accent : palette[idx % (palette.length - 1)]);

      if (segP > 0.02) {
        ctx.fillStyle = col;
        drawRoundedRect(ctx, curX, barY, Math.max(10, fullSegW * segP), barH, Math.min(12, Math.round(barH / 3)));
        ctx.fill();
        if (isHighlight && segP > 0.5) {
          ctx.strokeStyle = `rgba(${accentRgb},0.85)`;
          ctx.lineWidth = 2.5;
          drawRoundedRect(ctx, curX, barY, Math.max(10, fullSegW * segP), barH, Math.min(12, Math.round(barH / 3)));
          ctx.stroke();
        }
      }
      segmentsMeta.push({ it, idx, segX: curX, segW: fullSegW, share, col, isHighlight, segP });
      curX += fullSegW + segGap;
    });
    ctx.restore();

    // Clean legend grid strictly clamped inside [barY + barH + legendGap, midBottom]
    const legendTop = barY + barH + legendGap;
    const colW = Math.floor(innerW / list.length);
    const hasLegendRoom = legendTop + 18 <= midBottom;
    if (hasLegendRoom) {
      segmentsMeta.forEach(({ it, idx, share, col, isHighlight, segP }) => {
        if (segP <= 0.05) return;
        const lx = x + padX + idx * colW;
        const lw = Math.max(40, colW - 14);
        const valNum = Number(it.value);
        const rawLabel = String(it.label || `项${idx + 1}`).trim();
        const valStr = it.display || (unit === '元' || unit === '¥' ? `¥${valNum.toFixed(1)}` : `${valNum.toFixed(1)}${unit}`);
        const pctStr = `${Math.round(share * 100)}%`;

        ctx.save();
        ctx.globalAlpha *= clamp01(segP * 1.3);
        ctx.fillStyle = col;
        const dotSize = legendTier === 'compact' ? 10 : 14;
        drawRoundedRect(ctx, lx, legendTop + (legendTier === 'compact' ? 5 : 6), dotSize, dotSize, 3);
        ctx.fill();
        const tx = lx + dotSize + 8;
        const tw = Math.max(24, lw - dotSize - 8);

        if (legendTier === 'spacious') {
          drawWrappedText(ctx, rawLabel, tx, legendTop, tw, {
            fontSize: 22,
            weight: isHighlight ? 700 : 600,
            family: 'sans',
            color: isHighlight ? st.accent : st.ink,
            maxLines: 1,
            id: `cb_lbl_${idx}`,
          });
          if (legendTop + 62 <= midBottom) {
            drawWrappedText(ctx, valStr, tx, legendTop + 34, tw, {
              fontSize: 28,
              weight: 800,
              family: 'mono',
              color: isHighlight ? st.accent : st.ink,
              maxLines: 1,
              id: `cb_val_${idx}`,
            });
          }
          if (legendTop + 94 <= midBottom) {
            drawWrappedText(ctx, pctStr, tx, legendTop + 72, tw, {
              fontSize: 19,
              weight: 600,
              family: 'mono',
              color: st.muted,
              maxLines: 1,
              id: `cb_pct_${idx}`,
            });
          }
        } else if (legendTier === 'medium') {
          drawWrappedText(ctx, rawLabel, tx, legendTop, tw, {
            fontSize: 18,
            weight: isHighlight ? 700 : 600,
            family: 'sans',
            color: isHighlight ? st.accent : st.ink,
            maxLines: 1,
            id: `cb_lbl_${idx}`,
          });
          if (legendTop + 44 <= midBottom) {
            const labelHasNum = /\d/.test(rawLabel);
            drawWrappedText(ctx, labelHasNum ? pctStr : `${valStr} · ${pctStr}`, tx, legendTop + 25, tw, {
              fontSize: 18,
              weight: 700,
              family: 'mono',
              color: isHighlight ? st.accent : st.muted,
              maxLines: 1,
              id: `cb_val_${idx}`,
            });
          }
        } else {
          // Ultra compact single line: avoid duplicating numeric value when label already contains it
          const compactTxt = /\d/.test(rawLabel) ? rawLabel : `${rawLabel} ${valStr}`;
          drawWrappedText(ctx, compactTxt, tx, legendTop + 1, tw, {
            fontSize: 16,
            weight: isHighlight ? 700 : 600,
            family: 'sans',
            color: isHighlight ? st.accent : st.ink,
            maxLines: 1,
            id: `cb_lbl_${idx}`,
          });
        }
        ctx.restore();
      });
    }

    if (showFootnote) {
      ctx.fillStyle = `rgba(${mutedRgb},0.22)`;
      ctx.fillRect(x + padX, y + h - 46, innerW, 1);
      drawWrappedText(ctx, footnote, x + padX, y + h - 35, innerW, {
        fontSize: 19,
        weight: 500,
        family: 'sans',
        color: st.muted,
        maxLines: 1,
        id: `cb_foot_${Math.round(y)}`,
      });
    }
  }

  function drawKpiCompareCards(ctx, x, y, w, h, {
    left = {},
    right = {},
    vsLabel = 'VS',
    progress = 1,
    footnote = '',
    style = defaultStyle,
  } = {}) {
    const st = style || defaultStyle;
    const p = clamp01(progress);
    if (p <= 0.01) return;

    const gap = 64;
    const cardW = Math.floor((w - gap) / 2);
    const showFootnote = Boolean(footnote && h >= 280);
    const cardH = showFootnote ? h - 48 : h;
    const leftP = easeOutQuart(clamp01(p / 0.62));
    const rightP = easeOutQuart(clamp01((p - 0.16) / 0.68));
    const cols = [
      { x: x - Math.round((1 - leftP) * 28), data: left, highlight: false, a: leftP, tag: 'l' },
      { x: x + cardW + gap + Math.round((1 - rightP) * 28), data: right, highlight: true, a: rightP, tag: 'r' },
    ];
    const compactCard = cardH < 380;

    cols.forEach(({ x: cx, data, highlight, a, tag }) => {
      if (a <= 0.02) return;
      drawGlassCard(ctx, cx, y, cardW, cardH, { highlight, accentTop: highlight && cardH >= 200, alpha: a, style: st });
      const padX = compactCard ? 28 : 38;
      const innerW = cardW - padX * 2;
      ctx.save();
      ctx.globalAlpha *= a;

      if (data.icon && cardH >= 180) {
        drawMinimalIcon(ctx, data.icon, cx + cardW - padX - 22, y + (compactCard ? 42 : 58), compactCard ? 30 : 38, { color: highlight ? st.accent : st.muted, style: st });
      }
      if (data.tag) {
        drawWrappedText(ctx, String(data.tag), cx + padX, y + (compactCard ? 22 : 40), innerW - 56, {
          fontSize: compactCard ? 18 : 21,
          weight: 700,
          family: 'mono',
          color: highlight ? st.accent : st.muted,
          maxLines: 1,
          id: `kc_${tag}_tag`,
        });
      }
      if (data.title) {
        drawWrappedText(ctx, String(data.title), cx + padX, y + (compactCard ? 48 : 76), innerW - 56, {
          fontSize: compactCard ? 28 : 38,
          weight: 800,
          family: 'sans',
          color: st.ink,
          maxLines: 1,
          id: `kc_${tag}_title`,
        });
      }
      const metSize = compactCard ? clamp(Math.round(cardH * 0.16), 36, 56) : 72;
      const metY = y + (compactCard ? 94 : 148);
      if (data.metric !== undefined && data.metric !== '') {
        drawWrappedText(ctx, String(data.metric), cx + padX, metY, innerW, {
          fontSize: metSize,
          weight: 800,
          family: 'mono',
          color: highlight ? st.accent : st.ink,
          maxLines: 1,
          id: `kc_${tag}_met`,
        });
      }
      const subY = metY + metSize + 10;
      if (data.metricSub && subY + 26 <= y + cardH - 12) {
        drawWrappedText(ctx, String(data.metricSub), cx + padX, subY, innerW, {
          fontSize: compactCard ? 18 : 22,
          weight: 600,
          family: 'sans',
          color: st.muted,
          maxLines: 1,
          id: `kc_${tag}_sub`,
        });
      }

      const points = Array.isArray(data.points) ? data.points.slice(0, 4) : [];
      const divY = Math.max(subY + 34, y + (compactCard ? Math.round(cardH * 0.56) : 286));
      if (points.length && divY + 42 <= y + cardH - 12) {
        const inkRgb = parseRgbTriplet(st.ink, st.isLight ? '28,25,23' : '248,250,252');
        ctx.fillStyle = `rgba(${inkRgb},0.10)`;
        ctx.fillRect(cx + padX, divY, innerW, 1);

        const availPtsH = (y + cardH - 16) - (divY + 18);
        const rowGap = clamp(Math.floor(availPtsH / Math.max(1, points.length)), 34, 68);
        points.forEach((pt, idx) => {
          const py = divY + (compactCard ? 14 : 26) + idx * rowGap;
          if (py + 26 > y + cardH - 10) return;
          if (typeof pt === 'object' && pt !== null) {
            drawWrappedText(ctx, String(pt.label || ''), cx + padX, py, innerW * 0.56, {
              fontSize: 25,
              weight: 500,
              family: 'sans',
              color: st.muted,
              maxLines: 1,
              id: `kc_${tag}_pl_${idx}`,
            });
            drawWrappedText(ctx, String(pt.value || ''), cx + cardW - padX, py, innerW * 0.42, {
              fontSize: 26,
              weight: 700,
              family: 'mono',
              color: highlight ? st.accent : st.ink,
              align: 'right',
              maxLines: 1,
              id: `kc_${tag}_pv_${idx}`,
            });
          } else {
            ctx.fillStyle = highlight ? st.accent : st.muted;
            ctx.beginPath();
            ctx.arc(cx + padX + 8, py + 14, 4.5, 0, Math.PI * 2);
            ctx.fill();
            drawWrappedText(ctx, String(pt), cx + padX + 24, py, innerW - 24, {
              fontSize: 24,
              weight: 500,
              family: 'sans',
              color: st.ink,
              maxLines: 1,
              id: `kc_${tag}_pt_${idx}`,
            });
          }
        });
      }
      ctx.restore();
    });

    // Center VS badge
    const vsP = spring(clamp01((p - 0.14) / 0.45));
    if (vsP > 0.05 && vsLabel) {
      const vcx = x + w / 2;
      const vcy = y + cardH / 2;
      ctx.save();
      ctx.translate(vcx, vcy);
      ctx.scale(vsP, vsP);
      ctx.fillStyle = st.accent;
      ctx.beginPath();
      ctx.arc(0, 0, 34, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = st.isLight ? '#FBF8F1' : '#0B1221';
      ctx.lineWidth = 5;
      ctx.stroke();
      drawWrappedText(ctx, String(vsLabel), 0, -13, 60, {
        fontSize: 24,
        weight: 800,
        family: 'mono',
        color: st.isLight ? '#FFFFFF' : '#0B1221',
        align: 'center',
        maxLines: 1,
        id: 'kc_vs',
      });
      ctx.restore();
    }

    if (showFootnote) {
      drawWrappedText(ctx, footnote, x + w / 2, y + h - 32, w, {
        fontSize: 20,
        weight: 500,
        family: 'sans',
        color: st.muted,
        align: 'center',
        maxLines: 1,
        id: `kc_foot_${Math.round(y)}`,
      });
    }
  }

  function drawDataBars(ctx, x, y, w, h, items = [], {
    title = '',
    orientation = 'horizontal',
    unit = '',
    progress = 1,
    footnote = '',
    style = defaultStyle,
  } = {}) {
    const st = style || defaultStyle;
    const list = Array.isArray(items) ? items.slice(0, 6) : [];
    if (!list.length) return;
    const p = clamp01(progress);
    if (p <= 0.01) return;

    drawGlassCard(ctx, x, y, w, h, { alpha: clamp01(p * 1.5), style: st });
    const padX = 44;
    const innerW = w - padX * 2;
    const accentRgb = parseRgbTriplet(st.accent, st.isLight ? '220,38,38' : '245,158,11');
    const inkRgb = parseRgbTriplet(st.ink, st.isLight ? '28,25,23' : '248,250,252');
    const maxVal = Math.max(0.001, ...list.map((it) => Number(it.value) || 0));

    let contentTop = y + 32;
    if (title) {
      drawWrappedText(ctx, title, x + padX, contentTop, innerW, {
        fontSize: 32,
        weight: 700,
        family: 'sans',
        color: st.ink,
        maxLines: 1,
        id: `db_title_${Math.round(y)}`,
      });
      contentTop += 62;
    }
    const contentBottom = footnote ? y + h - 56 : y + h - 34;
    const contentH = Math.max(120, contentBottom - contentTop);

    if (orientation === 'vertical') {
      const colGap = 28;
      const barW = Math.min(120, Math.floor((innerW - colGap * (list.length - 1)) / list.length));
      const totalUsedW = barW * list.length + colGap * (list.length - 1);
      const startX = x + padX + Math.round((innerW - totalUsedW) / 2);
      const baselineY = contentBottom - 44;
      const maxBarH = contentH - 102;

      ctx.save();
      ctx.strokeStyle = `rgba(${inkRgb},0.16)`;
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.moveTo(x + padX, baselineY);
      ctx.lineTo(x + w - padX, baselineY);
      ctx.stroke();
      ctx.restore();

      list.forEach((it, idx) => {
        const bp = easeOutExpo(clamp01((p - idx * 0.09) / 0.56));
        const val = Number(it.value) || 0;
        const bh = Math.max(8, Math.round(maxBarH * (val / maxVal) * bp));
        const bx = startX + idx * (barW + colGap);
        const by = baselineY - bh;

        ctx.save();
        if (it.highlight) {
          const grad = ctx.createLinearGradient(0, by, 0, baselineY);
          grad.addColorStop(0, st.accent);
          grad.addColorStop(1, `rgba(${accentRgb},0.42)`);
          ctx.fillStyle = grad;
        } else {
          ctx.fillStyle = st.isLight ? 'rgba(87,83,78,0.55)' : 'rgba(148,163,184,0.42)';
        }
        drawRoundedRect(ctx, bx, by, barW, bh, 12);
        ctx.fill();
        ctx.restore();

        const shown = it.display || `${(val * bp).toFixed(val % 1 ? 1 : 0)}${unit}`;
        drawWrappedText(ctx, shown, bx + barW / 2, by - 36, barW + 24, {
          fontSize: 24,
          weight: 800,
          family: 'mono',
          color: it.highlight ? st.accent : st.ink,
          align: 'center',
          maxLines: 1,
          id: `dbv_v_${idx}`,
        });
        drawWrappedText(ctx, String(it.label || ''), bx + barW / 2, baselineY + 12, barW + 22, {
          fontSize: 22,
          weight: 600,
          family: 'sans',
          color: it.highlight ? st.ink : st.muted,
          align: 'center',
          maxLines: 1,
          id: `dbv_l_${idx}`,
        });
      });
    } else {
      const rowH = Math.floor(contentH / list.length);
      const barH = clamp(Math.round(rowH * 0.36), 20, 32);
      list.forEach((it, idx) => {
        const bp = easeOutExpo(clamp01((p - idx * 0.09) / 0.56));
        const val = Number(it.value) || 0;
        const ry = contentTop + idx * rowH;
        const ratio = clamp((val / maxVal) * bp, 0.02, 1);

        drawWrappedText(ctx, String(it.label || `指标${idx + 1}`), x + padX, ry, innerW * 0.62, {
          fontSize: 25,
          weight: it.highlight ? 700 : 600,
          family: 'sans',
          color: it.highlight ? st.accent : st.ink,
          maxLines: 1,
          id: `dbh_l_${idx}`,
        });
        const shown = it.display || `${(val * bp).toFixed(val % 1 ? 1 : 0)}${unit}`;
        drawWrappedText(ctx, shown, x + w - padX, ry, innerW * 0.34, {
          fontSize: 26,
          weight: 800,
          family: 'mono',
          color: it.highlight ? st.accent : st.muted,
          align: 'right',
          maxLines: 1,
          id: `dbh_v_${idx}`,
        });

        const ty = ry + 36;
        ctx.save();
        ctx.fillStyle = st.isLight ? 'rgba(28,25,23,0.08)' : 'rgba(255,255,255,0.08)';
        drawRoundedRect(ctx, x + padX, ty, innerW, barH, barH / 2);
        ctx.fill();
        ctx.fillStyle = it.highlight ? st.accent : (st.isLight ? '#78716C' : '#64748B');
        drawRoundedRect(ctx, x + padX, ty, Math.max(barH, Math.round(innerW * ratio)), barH, barH / 2);
        ctx.fill();
        ctx.restore();
      });
    }

    if (footnote && h >= 240) {
      drawWrappedText(ctx, footnote, x + padX, y + h - 38, innerW, {
        fontSize: 20,
        weight: 500,
        family: 'sans',
        color: st.muted,
        maxLines: 1,
        id: `db_foot_${Math.round(y)}`,
      });
    }
  }

  function drawEditorialChart(ctx, x, y, w, h, seriesOrPoints = [], {
    title = '',
    labels = [],
    unit = '',
    areaFill = true,
    showEndpoints = true,
    annotation = null,
    progress = 1,
    footnote = '',
    style = defaultStyle,
  } = {}) {
    const st = style || defaultStyle;
    const p = clamp01(progress);
    if (p <= 0.01) return;

    const seriesList = Array.isArray(seriesOrPoints) && seriesOrPoints.length > 0 && typeof seriesOrPoints[0] === 'object' && Array.isArray(seriesOrPoints[0].values)
      ? seriesOrPoints.slice(0, 2)
      : [{ name: '', values: Array.isArray(seriesOrPoints) && seriesOrPoints.length >= 2 ? seriesOrPoints.map(Number) : [10, 8, 6.2, 4.9, 4.1], highlight: true }];

    const allVals = seriesList.flatMap((s) => s.values.map(Number).filter(Number.isFinite));
    if (!allVals.length) return;
    const minV = Math.min(...allVals);
    const maxV = Math.max(minV + 0.5, ...allVals);
    const padRange = (maxV - minV) * 0.16;
    const yLo = minV - padRange * 0.4;
    const yHi = maxV + padRange;

    drawGlassCard(ctx, x, y, w, h, { alpha: clamp01(p * 1.5), style: st });

    const padX = 56;
    const innerW = w - padX * 2;
    const inkRgb = parseRgbTriplet(st.ink, st.isLight ? '28,25,23' : '248,250,252');
    const accentRgb = parseRgbTriplet(st.accent, st.isLight ? '220,38,38' : '245,158,11');

    let plotTop = y + 36;
    if (title) {
      drawWrappedText(ctx, title, x + padX, plotTop, innerW * 0.65, {
        fontSize: 32,
        weight: 700,
        family: 'sans',
        color: st.ink,
        maxLines: 1,
        id: `ec_title_${Math.round(y)}`,
      });
      if (seriesList.length > 1) {
        let legX = x + w - padX;
        for (let i = seriesList.length - 1; i >= 0; i--) {
          const s = seriesList[i];
          const col = s.highlight ? st.accent : (st.isLight ? '#57534E' : '#94A3B8');
          const lbl = String(s.name || `曲线${i + 1}`);
          ctx.font = font(21, 600, 'sans');
          const lw = Math.ceil(ctx.measureText(lbl).width);
          legX -= lw;
          drawWrappedText(ctx, lbl, legX, plotTop + 6, lw + 16, {
            fontSize: 21,
            weight: 600,
            family: 'sans',
            color: col,
            maxLines: 1,
            id: `ec_leg_${i}`,
          });
          ctx.fillStyle = col;
          drawRoundedRect(ctx, legX - 24, plotTop + 14, 16, 6, 3);
          ctx.fill();
          legX -= 46;
        }
      }
      plotTop += 70;
    }

    const plotBottom = footnote ? y + h - 98 : y + h - 68;
    const plotLeft = x + padX + 58;
    const plotW = w - padX * 2 - 110;
    const plotH = Math.max(150, plotBottom - plotTop);

    // Subtle horizontal grid & Y ticks
    ctx.save();
    for (let g = 0; g <= 3; g++) {
      const ratio = g / 3;
      const gy = Math.round(plotTop + plotH * ratio);
      ctx.strokeStyle = `rgba(${inkRgb},${g === 3 ? '0.20' : '0.09'})`;
      ctx.lineWidth = g === 3 ? 1.5 : 1;
      ctx.beginPath();
      ctx.moveTo(plotLeft, gy + 0.5);
      ctx.lineTo(plotLeft + plotW, gy + 0.5);
      ctx.stroke();

      const tickVal = yHi - (yHi - yLo) * ratio;
      const tickStr = `${tickVal.toFixed(Math.abs(tickVal) < 10 ? 1 : 0)}`;
      drawWrappedText(ctx, tickStr, plotLeft - 14, gy - 12, 54, {
        fontSize: 19,
        weight: 600,
        family: 'mono',
        color: st.muted,
        align: 'right',
        maxLines: 1,
        id: `ec_yt_${g}`,
      });
    }
    ctx.restore();

    const maxLen = Math.max(...seriesList.map((s) => s.values.length));
    const mapX = (i) => plotLeft + (maxLen <= 1 ? plotW / 2 : (plotW * i) / (maxLen - 1));
    const mapY = (v) => plotTop + plotH - ((v - yLo) / (yHi - yLo)) * plotH;

    // X-axis labels
    if (Array.isArray(labels) && labels.length) {
      labels.slice(0, maxLen).forEach((lbl, i) => {
        drawWrappedText(ctx, String(lbl), mapX(i), plotBottom + 14, 150, {
          fontSize: 21,
          weight: 600,
          family: 'mono',
          color: st.muted,
          align: 'center',
          maxLines: 1,
          id: `ec_xl_${i}`,
        });
      });
    }

    seriesList.forEach((s, sIdx) => {
      const vals = s.values.map(Number);
      const pts = vals.map((v, i) => ({ x: mapX(i), y: mapY(v), v }));
      if (pts.length < 2) return;
      const isHi = s.highlight !== false && (sIdx === seriesList.length - 1 || s.highlight === true);
      const strokeCol = isHi ? st.accent : (st.isLight ? '#78716C' : '#94A3B8');
      const totalSegs = pts.length - 1;
      const drawFloat = easeOutCubic(p) * totalSegs;

      const drawn = [pts[0]];
      for (let i = 0; i < totalSegs; i++) {
        const sp = clamp01(drawFloat - i);
        if (sp <= 0) break;
        drawn.push({
          x: lerp(pts[i].x, pts[i + 1].x, sp),
          y: lerp(pts[i].y, pts[i + 1].y, sp),
          v: lerp(pts[i].v, pts[i + 1].v, sp),
        });
      }

      if (areaFill && isHi && drawn.length >= 2) {
        const aGrad = ctx.createLinearGradient(0, plotTop, 0, plotBottom);
        aGrad.addColorStop(0, `rgba(${accentRgb},${st.isLight ? '0.20' : '0.28'})`);
        aGrad.addColorStop(1, `rgba(${accentRgb},0.0)`);
        ctx.save();
        ctx.fillStyle = aGrad;
        ctx.beginPath();
        ctx.moveTo(drawn[0].x, plotBottom);
        drawn.forEach((pt) => ctx.lineTo(pt.x, pt.y));
        ctx.lineTo(drawn[drawn.length - 1].x, plotBottom);
        ctx.closePath();
        ctx.fill();
        ctx.restore();
      }

      ctx.save();
      ctx.strokeStyle = strokeCol;
      ctx.lineWidth = isHi ? 5 : 3.2;
      ctx.lineJoin = 'round';
      ctx.lineCap = 'round';
      ctx.beginPath();
      ctx.moveTo(drawn[0].x, drawn[0].y);
      for (let i = 1; i < drawn.length; i++) ctx.lineTo(drawn[i].x, drawn[i].y);
      ctx.stroke();

      const last = drawn[drawn.length - 1];
      ctx.fillStyle = st.isLight ? '#FBF8F1' : '#0B1221';
      ctx.strokeStyle = strokeCol;
      ctx.lineWidth = 4;
      ctx.beginPath();
      ctx.arc(last.x, last.y, 9, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
      ctx.restore();

      if (showEndpoints && p > 0.3) {
        const endLabel = `${last.v.toFixed(Math.abs(last.v) < 10 ? 1 : 0)}${unit}`;
        drawWrappedText(ctx, endLabel, last.x + 18, last.y - 14, 120, {
          fontSize: 23,
          weight: 800,
          family: 'mono',
          color: strokeCol,
          maxLines: 1,
          id: `ec_ev_${sIdx}`,
        });
      }

      // Optional inflection annotation on the primary highlighted series
      if (isHi && annotation && Number.isInteger(annotation.index) && annotation.index >= 0 && annotation.index < pts.length) {
        const target = pts[annotation.index];
        const ap = clamp01((drawFloat - annotation.index + 0.3) / 0.6);
        if (ap > 0.05 && annotation.text) {
          ctx.save();
          ctx.globalAlpha *= ap;
          ctx.strokeStyle = st.accent;
          ctx.lineWidth = 2;
          ctx.setLineDash([5, 5]);
          ctx.beginPath();
          ctx.moveTo(target.x, target.y - 12);
          ctx.lineTo(target.x, target.y - 46);
          ctx.stroke();
          ctx.setLineDash([]);
          const boxW = Math.min(260, Math.max(120, String(annotation.text).length * 22 + 28));
          const bx = clamp(target.x - boxW / 2, plotLeft, plotLeft + plotW - boxW);
          const by = Math.max(plotTop + 4, target.y - 84);
          ctx.fillStyle = st.isLight ? 'rgba(255,253,248,0.96)' : 'rgba(15,23,42,0.92)';
          ctx.strokeStyle = st.accent;
          ctx.lineWidth = 1.6;
          drawRoundedRect(ctx, bx, by, boxW, 38, 10);
          ctx.fill();
          ctx.stroke();
          drawWrappedText(ctx, String(annotation.text), bx + boxW / 2, by + 7, boxW - 18, {
            fontSize: 20,
            weight: 700,
            family: 'sans',
            color: st.accent,
            align: 'center',
            maxLines: 1,
            id: `ec_ann_${sIdx}`,
          });
          ctx.restore();
        }
      }
    });

    if (footnote && h >= 240) {
      drawWrappedText(ctx, footnote, x + padX, y + h - 38, innerW, {
        fontSize: 20,
        weight: 500,
        family: 'sans',
        color: st.muted,
        maxLines: 1,
        id: `ec_foot_${Math.round(y)}`,
      });
    }
  }

  function drawArchFlow(ctx, x, y, w, h, nodes = [], edges = [], {
    title = '',
    activeIndex = -1,
    progress = 1,
    t = 0,
    footnote = '',
    style = defaultStyle,
  } = {}) {
    const st = style || defaultStyle;
    const list = Array.isArray(nodes) ? nodes.slice(0, 5) : [];
    if (!list.length) return;
    const p = clamp01(progress);
    if (p <= 0.01) return;

    drawGlassCard(ctx, x, y, w, h, { alpha: clamp01(p * 1.4), style: st });
    const padX = 48;
    const innerW = w - padX * 2;
    let topY = y + 32;
    if (title) {
      drawWrappedText(ctx, title, x + padX, topY, innerW, {
        fontSize: 32,
        weight: 700,
        family: 'sans',
        color: st.ink,
        maxLines: 1,
        id: `af_title_${Math.round(y)}`,
      });
      topY += 68;
    }

    const gap = Math.max(46, Math.round(innerW * 0.045));
    const nodeW = Math.floor((innerW - gap * (list.length - 1)) / list.length);
    const nodeH = clamp(Math.round((h - 190) * 0.72), 160, 230);
    const nodeY = topY + Math.round(((footnote ? y + h - 56 : y + h - 36) - topY - nodeH) / 2);
    const centers = [];

    list.forEach((n, i) => {
      const np = spring(clamp01((p - i * 0.12) / 0.5));
      const nx = x + padX + i * (nodeW + gap);
      const isActive = activeIndex === i || Boolean(n.highlight);
      centers.push({ x: nx, y: nodeY, w: nodeW, h: nodeH, cx: nx + nodeW / 2, cy: nodeY + nodeH / 2 });
      if (np <= 0.04) return;
      ctx.save();
      ctx.globalAlpha *= clamp01(np * 1.3);
      drawGlassCard(ctx, nx, nodeY + Math.round((1 - np) * 18), nodeW, nodeH, {
        radius: 18,
        highlight: isActive,
        accentTop: isActive,
        style: st,
      });
      drawMinimalIcon(ctx, n.icon || 'cpu', nx + nodeW / 2, nodeY + 58 + Math.round((1 - np) * 18), 34, {
        color: isActive ? st.accent : st.ink,
        style: st,
      });
      drawWrappedText(ctx, String(n.title || `节点${i + 1}`), nx + nodeW / 2, nodeY + 96 + Math.round((1 - np) * 18), nodeW - 24, {
        fontSize: 25,
        weight: 700,
        family: 'sans',
        color: isActive ? st.accent : st.ink,
        align: 'center',
        maxLines: 1,
        id: `af_nt_${i}`,
      });
      if (n.sub) {
        drawWrappedText(ctx, String(n.sub), nx + nodeW / 2, nodeY + 136 + Math.round((1 - np) * 18), nodeW - 24, {
          fontSize: 19,
          weight: 500,
          family: 'mono',
          color: st.muted,
          align: 'center',
          maxLines: 2,
          id: `af_ns_${i}`,
        });
      }
      ctx.restore();
    });

    const linkPairs = Array.isArray(edges) && edges.length
      ? edges
      : list.slice(0, -1).map((_, i) => ({ from: i, to: i + 1 }));
    linkPairs.forEach((e, idx) => {
      const a = centers[e.from];
      const b = centers[e.to];
      if (!a || !b || p < 0.28 + idx * 0.08) return;
      const x1 = a.x + a.w + 4;
      const y1 = a.cy;
      const x2 = b.x - 4;
      const y2 = b.cy;
      drawArrow(ctx, x1, y1, x2, y2, { color: st.accent, width: 3.5, headSize: 12, dashed: [8, 6], dashOffset: -t * 36 });
      const pulse = (t * 0.9 + idx * 0.37) % 1;
      ctx.save();
      ctx.fillStyle = st.accent;
      ctx.beginPath();
      ctx.arc(lerp(x1, x2, pulse), lerp(y1, y2, pulse), 5.5, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    });

    if (footnote && h >= 240) {
      drawWrappedText(ctx, footnote, x + padX, y + h - 38, innerW, {
        fontSize: 20,
        weight: 500,
        family: 'sans',
        color: st.muted,
        maxLines: 1,
        id: `af_foot_${Math.round(y)}`,
      });
    }
  }

  function drawKeyPointList(ctx, x, y, w, h, items = [], {
    title = '',
    activeIndex = -1,
    progress = 1,
    footnote = '',
    style = defaultStyle,
  } = {}) {
    const st = style || defaultStyle;
    const list = Array.isArray(items) ? items.slice(0, 5) : [];
    if (!list.length) return;
    const p = clamp01(progress);
    if (p <= 0.01) return;

    drawGlassCard(ctx, x, y, w, h, { alpha: clamp01(p * 1.4), style: st });
    const padX = 48;
    const innerW = w - padX * 2;
    let topY = y + 34;
    if (title) {
      drawWrappedText(ctx, title, x + padX, topY, innerW, {
        fontSize: 34,
        weight: 800,
        family: 'sans',
        color: st.ink,
        maxLines: 1,
        id: `kp_title_${Math.round(y)}`,
      });
      topY += 68;
    }

    const availH = (footnote ? y + h - 56 : y + h - 30) - topY;
    const rowH = Math.floor(availH / list.length);
    const inkRgb = parseRgbTriplet(st.ink, st.isLight ? '28,25,23' : '248,250,252');

    list.forEach((it, idx) => {
      const rp = easeOutQuart(clamp01((p - idx * 0.14) / 0.55));
      if (rp <= 0.02) return;
      const ry = topY + idx * rowH + Math.round((1 - rp) * 16);
      const isActive = activeIndex === idx;
      ctx.save();
      ctx.globalAlpha *= rp;
      if (idx > 0) {
        ctx.fillStyle = `rgba(${inkRgb},0.08)`;
        ctx.fillRect(x + padX, ry - 10, innerW, 1);
      }
      ctx.fillStyle = isActive ? st.accent : (st.isLight ? 'rgba(28,25,23,0.10)' : 'rgba(255,255,255,0.10)');
      drawRoundedRect(ctx, x + padX, ry + 6, 46, 46, 12);
      ctx.fill();
      drawWrappedText(ctx, String(idx + 1).padStart(2, '0'), x + padX + 23, ry + 16, 40, {
        fontSize: 22,
        weight: 800,
        family: 'mono',
        color: isActive ? (st.isLight ? '#FFFFFF' : '#0B1221') : st.accent,
        align: 'center',
        maxLines: 1,
        id: `kp_num_${idx}`,
      });
      const itemTitle = typeof it === 'string' ? it : String(it.title || '');
      const itemSub = typeof it === 'object' && it !== null ? String(it.sub || '') : '';
      drawWrappedText(ctx, itemTitle, x + padX + 68, ry + 4, innerW - 72, {
        fontSize: 29,
        weight: 700,
        family: 'sans',
        color: isActive ? st.accent : st.ink,
        maxLines: 1,
        id: `kp_t_${idx}`,
      });
      if (itemSub) {
        drawWrappedText(ctx, itemSub, x + padX + 68, ry + 42, innerW - 72, {
          fontSize: 22,
          weight: 500,
          family: 'sans',
          color: st.muted,
          maxLines: 1,
          id: `kp_s_${idx}`,
        });
      }
      ctx.restore();
    });

    if (footnote && h >= 240) {
      drawWrappedText(ctx, footnote, x + padX, y + h - 38, innerW, {
        fontSize: 20,
        weight: 500,
        family: 'sans',
        color: st.muted,
        maxLines: 1,
        id: `kp_foot_${Math.round(y)}`,
      });
    }
  }

  return Object.freeze({
    W,
    H,
    fonts,
    style: defaultStyle,
    props: frozenProps,
    drawSvgPath,
    drawSvgLayers,
    clamp,
    clamp01,
    lerp,
    invLerp,
    remap,
    smoothstep,
    degToRad,
    radToDeg,
    seg,
    easeInQuad,
    easeOutQuad,
    easeInOutQuad,
    easeInCubic,
    easeOutCubic,
    easeInOutCubic,
    easeOutQuart,
    easeInOutQuart,
    easeOutExpo,
    easeOutBack,
    spring,
    mulberry32,
    vnoise,
    buildBeats,
    beatIndex,
    beatPulse,
    evalQuadBezier,
    resolveStyleTokens,
    safeRect,
    subtitleBandRect,
    font,
    drawWrappedText,
    drawRoundedRect,
    drawGradientSky,
    drawVignette,
    drawFilmGrain,
    drawBackdrop,
    drawChapterBar,
    drawStepHeader,
    drawCaption,
    drawStageChrome,
    finishStage,
    drawPoly,
    drawDashedLine,
    drawArrow,
    drawBezierTrace,
    drawAngleArc,
    drawCalloutCard,
    drawComparePanel,
    drawMetricBars,
    drawTrendLine,
    drawFlowChain,
    withCamera,
    drawSpotlight,
    drawRadialGlow,
    drawPathProgress,
    drawParallaxStage,
    drawSilhouetteFigure,
    drawKineticHeadline,
    drawCinemaCaption,
    drawCinemaSubtitle,
    drawSubtitleOverlay,
    drawEditorialGrid,
    drawGlassCard,
    drawMinimalIcon,
    drawSourceBadge,
    drawBigMetric,
    drawCostBreakdownBar,
    drawKpiCompareCards,
    drawDataBars,
    drawEditorialChart,
    drawArchFlow,
    drawKeyPointList,
    setHideSubtitles,
    isHideSubtitles,
    ...(createCanvas ? { createCanvas: safeCreateCanvas } : {}),
  });
}
