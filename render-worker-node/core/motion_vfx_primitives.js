/**
 * Ordo Cinema VFX & Typography Primitives (MIT, zero external dependencies).
 *
 * Extends window.OrdoMotion with deterministic 2D fractal noise, glowing particles,
 * organic smoke ribbons, warm/cool radial bloom, depth-of-field blur, atmosphere textures
 * (halftone dot grid, vignette, radial glow), viewport helpers, and cinematic blur-fade subtitles.
 */
(function () {
  const M = window.OrdoMotion;
  if (!M) return;

  function _hash2(ix, iy, seed) {
    let h = Math.imul(ix | 0, 374761393) + Math.imul(iy | 0, 668265263) + Math.imul((seed | 0) || 1337, 1442695041);
    h = (h ^ (h >>> 13)) | 0;
    h = Math.imul(h, 1274126177);
    return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
  }

  function _fade(t) {
    return t * t * t * (t * (t * 6 - 15) + 10);
  }

  function noise2D(x, y, seed = 1337) {
    const ix = Math.floor(x);
    const iy = Math.floor(y);
    const fx = x - ix;
    const fy = y - iy;
    const u = _fade(fx);
    const v = _fade(fy);
    const a = _hash2(ix, iy, seed);
    const b = _hash2(ix + 1, iy, seed);
    const c = _hash2(ix, iy + 1, seed);
    const d = _hash2(ix + 1, iy + 1, seed);
    const x1 = a + (b - a) * u;
    const x2 = c + (d - c) * u;
    return (x1 + (x2 - x1) * v) * 2 - 1;
  }

  function fbm2D(x, y, octaves = 4, seed = 1337) {
    const count = Math.max(1, Math.min(6, Math.round(Number(octaves) || 4)));
    let sum = 0;
    let amp = 0.5;
    let freq = 1;
    let norm = 0;
    for (let i = 0; i < count; i++) {
      sum += amp * noise2D(x * freq, y * freq, seed + i * 97);
      norm += amp;
      amp *= 0.5;
      freq *= 2.02;
    }
    return norm > 0 ? sum / norm : 0;
  }

  function getViewport() {
    const raw = window.__ORDO_VIEWPORT__ || {};
    const width = Math.max(320, Number(raw.width) || window.innerWidth || 1920);
    const height = Math.max(240, Number(raw.height) || window.innerHeight || 1080);
    const isPortrait = height > width;
    return {
      width,
      height,
      isPortrait,
      isLandscape: !isPortrait,
      aspect: isPortrait ? '9:16' : '16:9',
      safeX: isPortrait ? 72 : 120,
      safeTop: isPortrait ? 140 : 72,
      safeBottom: isPortrait ? 380 : 180,
      subtitleBandY: Math.round(height * (isPortrait ? 0.80 : 0.84)),
    };
  }

  function createParticleField(count = 64, opts = {}) {
    const vp = getViewport();
    const n = Math.max(4, Math.min(360, Math.round(Number(count) || 64)));
    const rng = M.mulberry32(Number(opts.seed) || 20260501);
    const xMin = Number.isFinite(Number(opts.xMin)) ? Number(opts.xMin) : 0;
    const xMax = Number.isFinite(Number(opts.xMax)) ? Number(opts.xMax) : vp.width;
    const yMin = Number.isFinite(Number(opts.yMin)) ? Number(opts.yMin) : 0;
    const yMax = Number.isFinite(Number(opts.yMax)) ? Number(opts.yMax) : vp.height;
    const minSize = Number(opts.minSize) || 1.4;
    const maxSize = Number(opts.maxSize) || 4.2;
    const particles = [];
    for (let i = 0; i < n; i++) {
      particles.push({
        x: M.lerp(xMin, xMax, rng()),
        y: M.lerp(yMin, yMax, rng()),
        vx: (rng() - 0.5) * (Number(opts.driftX) || 18),
        vy: -(Math.abs(Number(opts.riseSpeed) || 22) * (0.4 + rng() * 0.9)),
        size: M.lerp(minSize, maxSize, rng()),
        phase: rng() * Math.PI * 2,
        twinkle: 1.2 + rng() * 2.6,
        alpha: 0.25 + rng() * 0.75,
        seed: Math.round(rng() * 10000),
      });
    }
    return { particles, bounds: { xMin, xMax, yMin, yMax } };
  }

  function drawParticles(ctx, field, t, opts = {}) {
    if (!ctx || !field || !Array.isArray(field.particles)) return;
    const color = opts.color || M.style?.accent || '#F59E0B';
    const glow = opts.glow !== false;
    const opacity = M.clamp01(opts.opacity ?? 0.85);
    const sway = Number(opts.sway ?? 18);
    const { xMin, xMax, yMin, yMax } = field.bounds;
    const spanX = Math.max(1, xMax - xMin);
    const spanY = Math.max(1, yMax - yMin);

    ctx.save();
    if (glow) ctx.globalCompositeOperation = 'lighter';
    for (let i = 0; i < field.particles.length; i++) {
      const p = field.particles[i];
      const nx = xMin + ((((p.x - xMin) + p.vx * t + Math.sin(t * 0.9 + p.phase) * sway) % spanX) + spanX) % spanX;
      const ny = yMin + ((((p.y - yMin) + p.vy * t) % spanY) + spanY) % spanY;
      const pulse = 0.45 + 0.55 * (0.5 + 0.5 * Math.sin(t * p.twinkle + p.phase));
      const a = M.clamp01(p.alpha * pulse * opacity);
      if (a <= 0.02) continue;

      if (glow) {
        const g = ctx.createRadialGradient(nx, ny, 0, nx, ny, p.size * 3.4);
        g.addColorStop(0, color);
        g.addColorStop(1, 'rgba(0,0,0,0)');
        ctx.globalAlpha = a * 0.55;
        ctx.fillStyle = g;
        ctx.beginPath();
        ctx.arc(nx, ny, p.size * 3.4, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.globalAlpha = a;
      ctx.fillStyle = opts.coreColor || '#FFFDF7';
      ctx.beginPath();
      ctx.arc(nx, ny, p.size * 0.72, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.restore();
  }

  function drawRadialGlow(ctx, x, y, radius, color, intensity = 0.45) {
    if (!ctx || radius <= 0) return;
    ctx.save();
    ctx.globalCompositeOperation = 'lighter';
    ctx.globalAlpha = M.clamp01(intensity);
    const g = ctx.createRadialGradient(x, y, 0, x, y, radius);
    g.addColorStop(0, color || '#F59E0B');
    g.addColorStop(0.45, color || '#F59E0B');
    g.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.arc(x, y, radius, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }

  function drawSmokeRibbon(ctx, opts = {}) {
    if (!ctx) return;
    const t = Number(opts.t) || 0;
    const ox = Number(opts.originX) || 0;
    const oy = Number(opts.originY) || 0;
    const height = Math.max(40, Number(opts.height) || 360);
    const baseWidth = Math.max(4, Number(opts.width) || 34);
    const sway = Number(opts.sway ?? 56);
    const driftX = Number(opts.driftX ?? 0);
    const layers = Math.max(1, Math.min(6, Math.round(Number(opts.layers) || 3)));
    const steps = Math.max(14, Math.min(48, Math.round(Number(opts.steps) || 26)));
    const color = opts.color || 'rgba(226, 232, 240, 0.24)';
    const warmColor = opts.warmColor || '';
    const opacity = M.clamp01(opts.opacity ?? 0.72);
    const dissipate = M.clamp01(opts.dissipate ?? 0);
    const seed = Number(opts.seed) || 409;

    ctx.save();
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    for (let l = 0; l < layers; l++) {
      const layerOffset = (l - (layers - 1) / 2) * (baseWidth * 0.26);
      const pts = [];
      for (let i = 0; i <= steps; i++) {
        const u = i / steps;
        const rise = u * height;
        const n = fbm2D(u * 2.4 + l * 0.7, t * 0.65 - u * 1.6, 3, seed + l * 31);
        const curveX = ox + layerOffset * (0.4 + u * 1.8) + driftX * Math.pow(u, 1.35) + n * sway * Math.pow(u, 0.85);
        const curveY = oy - rise;
        pts.push([curveX, curveY, u]);
      }
      for (let i = 1; i < pts.length; i++) {
        const [x0, y0, u0] = pts[i - 1];
        const [x1, y1, u1] = pts[i];
        const uMid = (u0 + u1) * 0.5;
        const fadeEnds = Math.sin(Math.min(1, uMid * 1.05) * Math.PI) * (1 - uMid * 0.45);
        const breakMask = dissipate > 0 ? M.clamp01(1 - dissipate * (0.5 + uMid * 1.15)) : 1;
        const segAlpha = M.clamp01(opacity * fadeEnds * breakMask * (0.75 - l * 0.14));
        if (segAlpha <= 0.01) continue;
        ctx.globalAlpha = segAlpha;
        ctx.strokeStyle = (warmColor && uMid > 0.55) ? warmColor : color;
        ctx.lineWidth = baseWidth * (0.28 + uMid * 1.45) * (1 + l * 0.18);
        ctx.beginPath();
        ctx.moveTo(x0, y0);
        ctx.lineTo(x1, y1);
        ctx.stroke();
      }
    }
    ctx.restore();
  }

  function focusBlur(target, blurPx = 0, opacity = 1) {
    const el = typeof target === 'string' ? document.querySelector(target) : target;
    if (!el) return;
    const b = Math.max(0, Number(blurPx) || 0);
    el.style.filter = b > 0.05 ? `blur(${b.toFixed(2)}px)` : 'none';
    if (opacity !== undefined && opacity !== null) {
      el.style.opacity = M.clamp01(Number(opacity)).toFixed(3);
    }
  }

  function mountAtmosphere(opts = {}) {
    if (typeof document === 'undefined' || !document.body) return null;
    let layer = document.getElementById('ordo-atmosphere-layer');
    if (!layer) {
      layer = document.createElement('div');
      layer.id = 'ordo-atmosphere-layer';
      layer.setAttribute('aria-hidden', 'true');
      layer.style.cssText = 'position:fixed;inset:0;z-index:0;pointer-events:none;overflow:hidden;';
      document.body.insertBefore(layer, document.body.firstChild);
    }
    const isLight = Boolean(M.style?.isLight);
    const accent = opts.glowColor || M.style?.accent || '#F59E0B';
    const halftone = opts.halftone !== false;
    const vignette = opts.vignette !== false;
    const glow = opts.glow !== false;
    const dotColor = isLight ? 'rgba(28,25,23,0.055)' : 'rgba(248,250,252,0.065)';
    const dotStep = Math.max(12, Number(opts.dotStep) || 26);
    const vigOpacity = M.clamp01(opts.vignetteOpacity ?? (isLight ? 0.14 : 0.56));
    const glowOpacity = M.clamp01(opts.glowOpacity ?? (isLight ? 0.10 : 0.22));
    const parts = [];
    if (halftone) {
      parts.push(`<div style="position:absolute;inset:0;background-image:radial-gradient(${dotColor} 1.25px, transparent 1.25px);background-size:${dotStep}px ${dotStep}px;"></div>`);
    }
    if (glow) {
      const gx = opts.glowX || '50%';
      const gy = opts.glowY || '44%';
      parts.push(`<div style="position:absolute;inset:0;opacity:${glowOpacity};background:radial-gradient(circle at ${gx} ${gy}, ${accent} 0%, transparent 62%);"></div>`);
    }
    if (vignette) {
      parts.push(`<div style="position:absolute;inset:0;background:radial-gradient(ellipse at 50% 50%, transparent 48%, rgba(4,6,14,${vigOpacity}) 100%);"></div>`);
    }
    layer.innerHTML = parts.join('');
    return layer;
  }

  window.__ORDO_RENDER_SUBTITLE__ = function (zone, pill, active, time, safeDur) {
    const mode = String(window.__ORDO_SUBTITLE_STYLE__ || 'cinematic_serif').trim().toLowerCase();
    zone.style.display = 'flex';
    const cueDur = Math.max(0.25, active.effEnd - active.effStart);
    const localT = Math.max(0, time - active.effStart);
    const tailFade = active.isLast
      ? 1 - M.easeInQuad(M.seg(time, Math.max(active.effStart + 0.3, safeDur - 0.22), safeDur))
      : 1 - 0.55 * M.easeInQuad(M.seg(time, Math.max(active.effStart + 0.3, active.effEnd - 0.14), active.effEnd));

    if (mode === 'cinematic_serif') {
      const text = String(active.text || '');
      if (pill.dataset.ordoRenderedText !== text || pill.dataset.ordoRenderedMode !== mode) {
        pill.textContent = '';
        const chars = Array.from(text);
        const frag = document.createDocumentFragment();
        for (let i = 0; i < chars.length; i++) {
          const sp = document.createElement('span');
          sp.className = 'ordo-sub-ch';
          sp.textContent = chars[i];
          sp.style.display = 'inline-block';
          sp.style.whiteSpace = 'pre';
          frag.appendChild(sp);
        }
        pill.appendChild(frag);
        pill.dataset.ordoRenderedText = text;
        pill.dataset.ordoRenderedMode = mode;
      }
      const spans = pill.children;
      const total = Math.max(1, spans.length);
      const revealSpan = Math.min(0.52, cueDur * 0.32);
      const perCharDur = 0.20;
      for (let i = 0; i < spans.length; i++) {
        const chStart = total > 1 ? (i / (total - 1)) * revealSpan : 0;
        const p = M.easeOutCubic(M.seg(localT, chStart, chStart + perCharDur));
        const alpha = M.clamp01((0.18 + 0.82 * p) * Math.max(0.22, tailFade));
        const blur = (1 - p) * 5.5;
        const dy = (1 - p) * 5.5;
        const st = spans[i].style;
        st.opacity = alpha.toFixed(3);
        st.filter = blur > 0.12 ? `blur(${blur.toFixed(2)}px)` : 'none';
        st.transform = dy > 0.12 ? `translateY(${dy.toFixed(2)}px)` : 'none';
      }
      pill.style.opacity = '1';
      return;
    }

    if (pill.dataset.ordoRenderedMode === 'cinematic_serif') {
      pill.dataset.ordoRenderedMode = mode;
      pill.dataset.ordoRenderedText = '';
    }
    pill.textContent = active.text;
    const fadeIn = M.easeOutCubic(M.seg(time, active.effStart, active.effStart + 0.18));
    pill.style.opacity = M.clamp01(0.25 + 0.75 * Math.min(fadeIn, Math.max(0.22, tailFade))).toFixed(3);
  };

  Object.assign(M, {
    noise2D,
    fbm2D,
    getViewport,
    createParticleField,
    drawParticles,
    drawRadialGlow,
    drawSmokeRibbon,
    focusBlur,
    mountAtmosphere,
  });

  // Auto-mount atmosphere layer only when style explicitly opts in via styleMeta.atmosphere
  const autoAtmo = window.__ORDO_STYLE__ && window.__ORDO_STYLE__.atmosphere;
  if (autoAtmo && typeof autoAtmo === 'object' && autoAtmo.enabled !== false) {
    const runAtmo = () => mountAtmosphere(autoAtmo);
    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', runAtmo, { once: true });
    } else {
      runAtmo();
    }
  }
})();
