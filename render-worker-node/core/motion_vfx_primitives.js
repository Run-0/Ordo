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

  function _hexToRgba(hex, alpha) {
    const s = String(hex || '').trim().replace('#', '');
    if (s.length !== 6 && s.length !== 3) return `rgba(245, 158, 11, ${alpha})`;
    const full = s.length === 3 ? s[0] + s[0] + s[1] + s[1] + s[2] + s[2] : s;
    const r = parseInt(full.slice(0, 2), 16);
    const g = parseInt(full.slice(2, 4), 16);
    const b = parseInt(full.slice(4, 6), 16);
    if (!Number.isFinite(r) || !Number.isFinite(g) || !Number.isFinite(b)) return `rgba(245, 158, 11, ${alpha})`;
    return `rgba(${r}, ${g}, ${b}, ${alpha})`;
  }

  function _buildGrainDataUri(isLight) {
    const c1 = isLight ? '%231c1917' : '%23ffffff';
    const c2 = isLight ? '%2357534e' : '%23cbd5e1';
    return `url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='24' height='24' viewBox='0 0 24 24'%3E%3Crect x='2' y='3' width='1' height='1' fill='${c1}' fill-opacity='0.55'/%3E%3Crect x='11' y='7' width='1' height='1' fill='${c2}' fill-opacity='0.45'/%3E%3Crect x='19' y='2' width='1' height='1' fill='${c1}' fill-opacity='0.40'/%3E%3Crect x='6' y='15' width='1' height='1' fill='${c2}' fill-opacity='0.50'/%3E%3Crect x='15' y='18' width='1' height='1' fill='${c1}' fill-opacity='0.48'/%3E%3Crect x='21' y='13' width='1' height='1' fill='${c2}' fill-opacity='0.42'/%3E%3Crect x='3' y='21' width='1' height='1' fill='${c1}' fill-opacity='0.38'/%3E%3Crect x='13' y='11' width='1' height='1' fill='${c2}' fill-opacity='0.36'/%3E%3C/svg%3E")`;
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
    const halftone = Boolean(opts.halftone);
    const vignette = opts.vignette !== false;
    const glow = opts.glow !== false;
    const filmGrain = Boolean(opts.filmGrain);
    const scanlines = Boolean(opts.scanlines);
    const paperFiber = Boolean(opts.paperFiber);
    const dotColor = isLight ? 'rgba(28,25,23,0.06)' : 'rgba(248,250,252,0.065)';
    const dotStep = Math.max(12, Number(opts.dotStep) || 26);
    const vigOpacity = M.clamp01(opts.vignetteOpacity ?? (isLight ? 0.14 : 0.56));
    const glowOpacity = M.clamp01(opts.glowOpacity ?? (isLight ? 0.10 : 0.22));
    const grainOpacity = M.clamp01(opts.grainOpacity ?? (isLight ? 0.12 : 0.14));
    const parts = [];
    if (paperFiber) {
      const fCol = isLight ? 'rgba(92,74,56,0.038)' : 'rgba(244,235,221,0.035)';
      parts.push(`<div style="position:absolute;inset:0;background-image:repeating-linear-gradient(12deg, transparent 0px, transparent 11px, ${fCol} 11px, ${fCol} 12px), repeating-linear-gradient(-78deg, transparent 0px, transparent 17px, ${fCol} 17px, ${fCol} 18px);"></div>`);
    }
    if (halftone) {
      parts.push(`<div style="position:absolute;inset:0;background-image:radial-gradient(${dotColor} 1.25px, transparent 1.25px);background-size:${dotStep}px ${dotStep}px;"></div>`);
    }
    if (glow) {
      const gx = opts.glowX || '50%';
      const gy = opts.glowY || '44%';
      parts.push(`<div style="position:absolute;inset:0;opacity:${glowOpacity};background:radial-gradient(circle at ${gx} ${gy}, ${accent} 0%, transparent 62%);"></div>`);
    }
    if (scanlines) {
      const sCol = isLight ? 'rgba(15,23,42,0.055)' : 'rgba(0,0,0,0.22)';
      parts.push(`<div style="position:absolute;inset:0;background-image:repeating-linear-gradient(0deg, transparent 0px, transparent 3px, ${sCol} 3px, ${sCol} 4px);"></div>`);
    }
    if (filmGrain) {
      parts.push(`<div style="position:absolute;inset:0;opacity:${grainOpacity};background-image:${_buildGrainDataUri(isLight)};background-size:24px 24px;"></div>`);
    }
    if (vignette) {
      const vigCol = isLight ? `rgba(42,32,20,${vigOpacity})` : `rgba(4,6,14,${vigOpacity})`;
      parts.push(`<div style="position:absolute;inset:0;background:radial-gradient(ellipse at 50% 50%, transparent 48%, ${vigCol} 100%);"></div>`);
    }
    layer.innerHTML = parts.join('');
    return layer;
  }

  function _ensureCharSpans(pill, text, mode) {
    if (pill.dataset.ordoRenderedText === text && pill.dataset.ordoRenderedMode === mode) {
      return pill.children;
    }
    pill.textContent = '';
    pill.style.backgroundImage = '';
    pill.style.backgroundSize = '';
    pill.style.transform = '';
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
    return pill.children;
  }

  window.__ORDO_RENDER_SUBTITLE__ = function (zone, pill, active, time, safeDur) {
    const mode = String(window.__ORDO_SUBTITLE_STYLE__ || 'cinematic_serif').trim().toLowerCase();
    zone.style.display = 'flex';
    const cueDur = Math.max(0.25, active.effEnd - active.effStart);
    const localT = Math.max(0, time - active.effStart);
    const tailFade = active.isLast
      ? 1 - M.easeInQuad(M.seg(time, Math.max(active.effStart + 0.3, safeDur - 0.22), safeDur))
      : 1 - 0.55 * M.easeInQuad(M.seg(time, Math.max(active.effStart + 0.3, active.effEnd - 0.14), active.effEnd));
    const text = String(active.text || '');
    const accent = M.style?.accent || '#F59E0B';
    const isLight = Boolean(M.style?.isLight);

    if (mode === 'cinematic_serif') {
      const spans = _ensureCharSpans(pill, text, mode);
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
        st.color = '';
      }
      pill.style.opacity = '1';
      return;
    }

    if (mode === 'karaoke_gold') {
      const spans = _ensureCharSpans(pill, text, mode);
      const total = Math.max(1, spans.length);
      const sweepDur = Math.max(0.24, cueDur * 0.88);
      const progress = M.clamp01(localT / sweepDur) * total;
      const dimCol = isLight ? 'rgba(28, 25, 23, 0.38)' : 'rgba(248, 250, 252, 0.46)';
      const fadeIn = M.easeOutCubic(M.seg(localT, 0, 0.14));
      for (let i = 0; i < spans.length; i++) {
        const st = spans[i].style;
        const dist = progress - i;
        if (dist >= 0) {
          const pop = dist < 1.2 ? 1 + 0.08 * Math.sin(Math.min(1, dist / 1.2) * Math.PI) : 1;
          st.color = accent;
          st.opacity = '1';
          st.filter = 'none';
          st.transform = pop > 1.005 ? `scale(${pop.toFixed(3)}) translateY(-2px)` : 'none';
        } else {
          st.color = dimCol;
          st.opacity = '0.92';
          st.filter = 'none';
          st.transform = 'none';
        }
      }
      pill.style.opacity = M.clamp01(fadeIn * Math.max(0.25, tailFade)).toFixed(3);
      return;
    }

    if (mode === 'viral_pop') {
      const spans = _ensureCharSpans(pill, text, mode);
      const total = Math.max(1, spans.length);
      const popIn = typeof M.spring === 'function'
        ? M.spring(localT, 0, { stiffness: 320, damping: 18 })
        : M.easeOutBack(M.seg(localT, 0, 0.22));
      const scale = M.lerp(0.84, 1.0, popIn);
      const dy = (1 - M.clamp01(popIn)) * 12;
      const activeIdx = Math.min(total - 1, Math.floor(M.clamp01(localT / Math.max(0.24, cueDur * 0.90)) * total));
      const activeWindow = Math.max(1, Math.min(3, Math.ceil(total * 0.18)));
      for (let i = 0; i < spans.length; i++) {
        const st = spans[i].style;
        const inBurst = i >= activeIdx && i < activeIdx + activeWindow;
        st.color = inBurst ? accent : '#FFFFFF';
        st.opacity = '1';
        st.filter = 'none';
        st.transform = inBurst ? 'scale(1.09) translateY(-2px)' : 'none';
      }
      pill.style.transform = `translateY(${dy.toFixed(1)}px) scale(${scale.toFixed(3)})`;
      pill.style.opacity = M.clamp01(M.seg(localT, 0, 0.08) * Math.max(0.28, tailFade)).toFixed(3);
      return;
    }

    if (mode === 'marker_highlight') {
      if (pill.dataset.ordoRenderedMode !== mode || pill.dataset.ordoRenderedText !== text) {
        pill.textContent = text;
        pill.dataset.ordoRenderedMode = mode;
        pill.dataset.ordoRenderedText = text;
      }
      const sweepPct = (M.easeOutCubic(M.seg(localT, 0.04, Math.min(0.68, cueDur * 0.48))) * 100).toFixed(1);
      const bandColor = _hexToRgba(accent, isLight ? 0.34 : 0.42);
      pill.style.backgroundImage = `linear-gradient(transparent 50%, ${bandColor} 50%, ${bandColor} 92%, transparent 92%)`;
      pill.style.backgroundSize = `${sweepPct}% 100%`;
      pill.style.transform = 'none';
      const fadeIn = M.easeOutCubic(M.seg(localT, 0, 0.16));
      pill.style.opacity = M.clamp01((0.28 + 0.72 * fadeIn) * Math.max(0.24, tailFade)).toFixed(3);
      return;
    }

    if (mode === 'editorial_mono') {
      const chars = Array.from(text);
      const typeDur = Math.min(0.75, Math.max(0.18, cueDur * 0.42));
      const p = M.clamp01(localT / typeDur);
      const visible = Math.max(1, Math.min(chars.length, Math.ceil(p * chars.length)));
      const cursor = visible < chars.length ? '▌' : '';
      pill.textContent = chars.slice(0, visible).join('') + cursor;
      pill.dataset.ordoRenderedMode = mode;
      pill.dataset.ordoRenderedText = text;
      pill.style.backgroundImage = '';
      pill.style.backgroundSize = '';
      pill.style.transform = 'none';
      pill.style.opacity = M.clamp01(Math.max(0.24, tailFade)).toFixed(3);
      return;
    }

    // clean_sans, pill, cinema_bar
    if (pill.dataset.ordoRenderedMode !== mode || pill.dataset.ordoRenderedText !== text) {
      pill.textContent = text;
      pill.dataset.ordoRenderedMode = mode;
      pill.dataset.ordoRenderedText = text;
    }
    pill.style.backgroundImage = '';
    pill.style.backgroundSize = '';
    pill.style.transform = 'none';
    const fadeIn = M.easeOutCubic(M.seg(time, active.effStart, active.effStart + 0.18));
    pill.style.opacity = M.clamp01(0.25 + 0.75 * Math.min(fadeIn, Math.max(0.22, tailFade))).toFixed(3);
  };

  function drawBokehField(ctx, opts = {}) {
    if (!ctx) return;
    const t = Number(opts.t) || 0;
    const vp = getViewport();
    const w = Number(opts.width) || (ctx.canvas && ctx.canvas.width) || vp.width;
    const h = Number(opts.height) || (ctx.canvas && ctx.canvas.height) || vp.height;
    const count = Math.max(4, Math.min(36, Math.round(Number(opts.count) || 14)));
    const seed = Number(opts.seed) || 701;
    const color = opts.color || M.style?.accent || '#E2A45B';
    const secondary = opts.secondaryColor || (M.style?.isLight ? '#8C7A6B' : '#CBD5E1');
    const opacity = M.clamp01(opts.opacity ?? (M.style?.isLight ? 0.18 : 0.28));
    const minR = Math.max(12, Number(opts.minRadius) || 34);
    const maxR = Math.max(minR + 10, Number(opts.maxRadius) || 148);
    ctx.save();
    ctx.globalCompositeOperation = M.style?.isLight ? 'multiply' : 'screen';
    for (let i = 0; i < count; i++) {
      const bx = _hash2(i, 1, seed) * w;
      const by = _hash2(i, 2, seed) * h;
      const r = minR + _hash2(i, 3, seed) * (maxR - minR);
      const speedX = (_hash2(i, 4, seed) - 0.5) * 14;
      const speedY = -6 - _hash2(i, 5, seed) * 14;
      const phase = _hash2(i, 6, seed) * Math.PI * 2;
      const x = ((bx + speedX * t + Math.sin(t * 0.45 + phase) * 22) % (w + r * 2) + (w + r * 2)) % (w + r * 2) - r;
      const y = ((by + speedY * t) % (h + r * 2) + (h + r * 2)) % (h + r * 2) - r;
      const pulse = 0.72 + 0.28 * Math.sin(t * 0.9 + phase);
      const col = i % 3 === 0 ? color : secondary;
      const grad = ctx.createRadialGradient(x, y, r * 0.12, x, y, r);
      grad.addColorStop(0, _hexToRgba(col, opacity * 0.45 * pulse));
      grad.addColorStop(0.74, _hexToRgba(col, opacity * 0.85 * pulse));
      grad.addColorStop(0.92, _hexToRgba(col, opacity * 0.32 * pulse));
      grad.addColorStop(1, 'rgba(0,0,0,0)');
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.arc(x, y, r, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.restore();
  }

  function drawLightBeam(ctx, opts = {}) {
    if (!ctx) return;
    const t = Number(opts.t) || 0;
    const vp = getViewport();
    const w = Number(opts.width) || (ctx.canvas && ctx.canvas.width) || vp.width;
    const h = Number(opts.height) || (ctx.canvas && ctx.canvas.height) || vp.height;
    const shafts = Math.max(1, Math.min(6, Math.round(Number(opts.count) || 3)));
    const angle = Number(opts.angle ?? -0.34);
    const color = opts.color || M.style?.accent || '#E2A45B';
    const opacity = M.clamp01(opts.opacity ?? (M.style?.isLight ? 0.12 : 0.22));
    const originX = Number(opts.originX ?? w * 0.24);
    const originY = Number(opts.originY ?? -h * 0.1);
    const length = Math.max(200, Number(opts.length) || Math.hypot(w, h) * 1.15);
    ctx.save();
    ctx.globalCompositeOperation = M.style?.isLight ? 'source-over' : 'screen';
    for (let i = 0; i < shafts; i++) {
      const spread = (i - (shafts - 1) / 2) * 0.11;
      const sway = Math.sin(t * 0.55 + i * 1.4) * 0.028;
      const a = angle + spread + sway;
      const topW = 46 + i * 18;
      const botW = 240 + i * 68;
      const pulse = 0.76 + 0.24 * Math.sin(t * 0.72 + i * 1.9);
      ctx.save();
      ctx.translate(originX + i * 120, originY);
      ctx.rotate(a);
      const grad = ctx.createLinearGradient(0, 0, 0, length);
      grad.addColorStop(0, _hexToRgba(color, opacity * pulse));
      grad.addColorStop(0.55, _hexToRgba(color, opacity * 0.42 * pulse));
      grad.addColorStop(1, 'rgba(0,0,0,0)');
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.moveTo(-topW * 0.5, 0);
      ctx.lineTo(topW * 0.5, 0);
      ctx.lineTo(botW * 0.5, length);
      ctx.lineTo(-botW * 0.5, length);
      ctx.closePath();
      ctx.fill();
      ctx.restore();
    }
    ctx.restore();
  }

  function drawContourLines(ctx, opts = {}) {
    if (!ctx) return;
    const t = Number(opts.t) || 0;
    const vp = getViewport();
    const w = Number(opts.width) || (ctx.canvas && ctx.canvas.width) || vp.width;
    const h = Number(opts.height) || (ctx.canvas && ctx.canvas.height) || vp.height;
    const rings = Math.max(4, Math.min(20, Math.round(Number(opts.rings) || 11)));
    const cx = Number(opts.cx ?? w * 0.52);
    const cy = Number(opts.cy ?? h * 0.46);
    const seed = Number(opts.seed) || 919;
    const color = opts.color || (M.style?.isLight ? '#2C2A27' : '#CBD5E1');
    const accent = opts.accentColor || M.style?.accent || '#C9A96E';
    const opacity = M.clamp01(opts.opacity ?? (M.style?.isLight ? 0.16 : 0.22));
    const drift = Number(opts.drift ?? 0.14);
    ctx.save();
    for (let rIdx = 0; rIdx < rings; rIdx++) {
      const baseR = 72 + rIdx * (Math.min(w, h) * 0.058);
      const isMajor = rIdx % 3 === 0;
      ctx.strokeStyle = isMajor ? _hexToRgba(accent, opacity * 1.45) : _hexToRgba(color, opacity);
      ctx.lineWidth = isMajor ? 1.5 : 0.9;
      ctx.beginPath();
      const segs = 72;
      for (let s = 0; s <= segs; s++) {
        const theta = (s / segs) * Math.PI * 2;
        const n = fbm2D(Math.cos(theta) * 1.6 + rIdx * 0.22, Math.sin(theta) * 1.6 + t * drift, 3, seed);
        const rad = baseR * (1 + n * 0.24);
        const px = cx + Math.cos(theta) * rad * 1.32;
        const py = cy + Math.sin(theta) * rad * 0.84;
        if (s === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      }
      ctx.closePath();
      ctx.stroke();
    }
    ctx.restore();
  }

  Object.assign(M, {
    noise2D,
    fbm2D,
    getViewport,
    createParticleField,
    drawParticles,
    drawRadialGlow,
    drawSmokeRibbon,
    drawBokehField,
    drawLightBeam,
    drawContourLines,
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
