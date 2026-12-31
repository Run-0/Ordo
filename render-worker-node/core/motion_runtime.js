/**
 * Ordo V5 Motion Runtime (MIT, zero external dependencies).
 *
 * Provides deterministic timing/easing helpers, semantic theme CSS tokens
 * (supporting 0-Token reskin across dark terminal & warm paper themes),
 * subtitle rendering, and SFX registration for HTML + CSS + SVG scenes.
 */
(function () {
  function clamp(v, lo, hi) { return v < lo ? lo : v > hi ? hi : v; }
  function clamp01(v) { return clamp(v, 0, 1); }
  function lerp(a, b, p) { return a + (b - a) * p; }
  function invLerp(a, b, v) { return b === a ? 0 : clamp01((v - a) / (b - a)); }

  function remap(v, inMin, inMax, outMin, outMax) {
    return lerp(outMin, outMax, invLerp(inMin, inMax, v));
  }

  function smoothstep(edge0, edge1, x) {
    const t = invLerp(edge0, edge1, x);
    return t * t * (3 - 2 * t);
  }

  function seg(t, start, end) {
    if (end <= start) return t >= end ? 1 : 0;
    return clamp01((t - start) / (end - start));
  }

  function easeInQuad(x) {
    const t = clamp01(x);
    return t * t;
  }

  function easeOutQuad(x) {
    const t = clamp01(x);
    return 1 - (1 - t) * (1 - t);
  }

  function easeInOutQuad(x) {
    const t = clamp01(x);
    return t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2;
  }

  function easeInCubic(x) {
    const t = clamp01(x);
    return t * t * t;
  }

  function easeOutCubic(x) {
    const t = clamp01(x);
    return 1 - Math.pow(1 - t, 3);
  }

  function easeInOutCubic(x) {
    const t = clamp01(x);
    return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
  }

  function easeOutQuart(x) {
    const t = clamp01(x);
    return 1 - Math.pow(1 - t, 4);
  }

  function easeOutExpo(x) {
    const t = clamp01(x);
    return t === 1 ? 1 : 1 - Math.pow(2, -10 * t);
  }

  function easeOutBack(x) {
    const t = clamp01(x);
    const c1 = 1.70158;
    const c3 = c1 + 1;
    return 1 + c3 * Math.pow(t - 1, 3) + c1 * Math.pow(t - 1, 2);
  }

  function spring(t, start, stiffness = 220, damping = 22) {
    const dt = t - start;
    if (dt <= 0) return 0;
    const w0 = Math.sqrt(Math.max(1, stiffness));
    const zeta = damping / (2 * w0);
    if (zeta < 1) {
      const wd = w0 * Math.sqrt(1 - zeta * zeta);
      const decay = Math.exp(-zeta * w0 * dt);
      return 1 - decay * (Math.cos(wd * dt) + ((zeta * w0) / wd) * Math.sin(wd * dt));
    }
    const decay = Math.exp(-w0 * dt);
    return 1 - decay * (1 + w0 * dt);
  }

  function countTo(from, to, progress, decimals = 0) {
    return lerp(from, to, clamp01(progress)).toFixed(decimals);
  }

  function formatInt(n) {
    return Math.round(Number(n) || 0).toLocaleString('en-US');
  }

  function mulberry32(seed) {
    let a = (Number(seed) || 1) >>> 0;
    return function () {
      a = (a + 0x6d2b79f5) >>> 0;
      let t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  function parseHexLum(hex) {
    const s = String(hex || '').trim().replace('#', '');
    if (s.length !== 6 && s.length !== 3) return 0.1;
    const full = s.length === 3 ? s[0] + s[0] + s[1] + s[1] + s[2] + s[2] : s;
    const r = parseInt(full.slice(0, 2), 16) / 255;
    const g = parseInt(full.slice(2, 4), 16) / 255;
    const b = parseInt(full.slice(4, 6), 16) / 255;
    if (!Number.isFinite(r) || !Number.isFinite(g) || !Number.isFinite(b)) return 0.1;
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  }

  function hexToRgba(hex, alpha) {
    const s = String(hex || '').trim().replace('#', '');
    const full = s.length === 3 ? s[0] + s[0] + s[1] + s[1] + s[2] + s[2] : s;
    if (full.length !== 6) return `rgba(56,189,248,${alpha})`;
    const r = parseInt(full.slice(0, 2), 16);
    const g = parseInt(full.slice(2, 4), 16);
    const b = parseInt(full.slice(4, 6), 16);
    return `rgba(${r},${g},${b},${alpha})`;
  }

  function applyThemeTokens(styleMeta) {
    const meta = styleMeta && typeof styleMeta === 'object' ? styleMeta : {};
    const bgStops = Array.isArray(meta.bgStops) && meta.bgStops.length >= 2
      ? meta.bgStops
      : ['#070D1B', '#0B1221', '#050914'];
    const isLight = String(meta.tone || '').trim().toLowerCase() === 'light' ? true : (String(meta.tone || '').trim().toLowerCase() === 'dark' ? false : (typeof meta.isLight === 'boolean' ? meta.isLight : parseHexLum(bgStops[0]) > 0.55));
    const accent = meta.accent || (isLight ? '#C2410C' : '#38BDF8');
    const ink = meta.textPrimary || (isLight ? '#1C1917' : '#F8FAFC');
    const muted = meta.textSecondary || (isLight ? '#57534E' : '#B6C4D6');
    const dim = isLight ? '#78716C' : '#94A3B8';
    const surface = meta.surface || (isLight ? 'rgba(255,252,245,0.92)' : 'rgba(13,21,38,0.88)');
    const border = meta.surfaceBorder || (isLight ? 'rgba(28,25,23,0.14)' : 'rgba(148,163,184,0.20)');
    const grid = meta.gridColor || (isLight ? 'rgba(28,25,23,0.06)' : 'rgba(148,163,184,0.08)');
    const radius = meta.cardRadius || '16px';
    const fontSans = '"Noto Sans SC","Microsoft YaHei","PingFang SC",sans-serif';
    const fontSerif = '"Noto Serif SC","Songti SC","SimSun",Georgia,serif';
    const fontDisplay = String(meta.fontTone || '').toLowerCase() === 'serif' ? fontSerif : fontSans;
    const ok = isLight ? '#047857' : '#10B981';
    const warn = isLight ? '#B45309' : '#F59E0B';
    const danger = isLight ? '#B91C1C' : '#EF4444';

    const root = document.documentElement.style;
    root.setProperty('--bg', bgStops[0]);
    root.setProperty('--bg-2', bgStops[1] || bgStops[0]);
    root.setProperty('--bg-3', bgStops[bgStops.length - 1] || bgStops[0]);
    root.setProperty('--surface', surface);
    root.setProperty('--border', border);
    root.setProperty('--grid', grid);
    root.setProperty('--radius', radius);
    root.setProperty('--ink', ink);
    root.setProperty('--muted', muted);
    root.setProperty('--dim', dim);
    root.setProperty('--accent', accent);
    root.setProperty('--accent-soft', hexToRgba(accent, isLight ? 0.12 : 0.16));
    root.setProperty('--ok', ok);
    root.setProperty('--warn', warn);
    root.setProperty('--danger', danger);
    root.setProperty('--sub-bg', isLight ? 'rgba(28,25,23,0.86)' : 'rgba(4,8,18,0.88)');
    root.setProperty('--sub-ink', '#F8FAFC');
    root.setProperty('--font-sans', fontSans);
    root.setProperty('--font-serif', fontSerif);
    root.setProperty('--font-display', fontDisplay);
    root.setProperty('--font-mono', '"JetBrains Mono","Cascadia Code","Consolas","Noto Sans SC",monospace');
    return { isLight, bgStops, accent, ink, muted, dim, surface, border, grid, radius, fontDisplay, ok, warn, danger };
  }

  function normalizeSubtitles(rawSubs, duration) {
    const dur = Math.max(0.25, Number(duration) || 12);
    const list = (Array.isArray(rawSubs) ? rawSubs : [])
      .filter((s) => s && String(s.text || '').trim().length > 0)
      .map((s) => ({
        text: String(s.text).trim(),
        startSec: Math.max(0, Number(s.startSec ?? 0) || 0),
        endSec: Math.max(0, Number(s.endSec ?? 0) || 0),
      }))
      .sort((a, b) => a.startSec - b.startSec);
    if (!list.length) return [];
    const out = [];
    for (let i = 0; i < list.length; i++) {
      const cur = list[i];
      const next = i < list.length - 1 ? list[i + 1] : null;
      const effStart = i === 0 ? 0 : cur.startSec;
      const rawEnd = next ? Number(next.startSec) : Math.max(cur.endSec, dur);
      const effEnd = next
        ? Math.max(effStart + 0.25, Number.isFinite(rawEnd) ? rawEnd : cur.endSec || dur)
        : Math.max(effStart + 0.25, dur, cur.endSec);
      out.push({
        text: cur.text,
        startSec: cur.startSec,
        endSec: cur.endSec,
        effStart,
        effEnd,
        isLast: !next,
      });
    }
    return out;
  }

  function ensureHostSubtitleElements() {
    const existingZones = document.querySelectorAll('#ordo-host-subtitle-zone');
    if (existingZones.length > 1) {
      for (let i = 1; i < existingZones.length; i++) {
        existingZones[i].remove();
      }
    }
    let zone = existingZones[0] || null;
    let pill = zone ? zone.querySelector('#ordo-host-subtitle-pill') : null;
    if (!zone && document.body) {
      zone = document.createElement('div');
      zone.id = 'ordo-host-subtitle-zone';
      zone.setAttribute('data-ordo-host-subtitle', 'true');
      zone.setAttribute('data-ordo-subtitle', 'true');
      pill = document.createElement('div');
      pill.id = 'ordo-host-subtitle-pill';
      zone.appendChild(pill);
      document.body.appendChild(zone);
    } else if (zone && !pill) {
      pill = document.createElement('div');
      pill.id = 'ordo-host-subtitle-pill';
      zone.appendChild(pill);
    }
    return { zone, pill };
  }

  function updateHostSubtitle(t, dur) {
    const { zone, pill } = ensureHostSubtitleElements();
    if (!zone || !pill) return;
    const hide = Boolean(window.__ORDO_HIDE_SUBTITLES__);
    const safeDur = Math.max(0.25, Number(dur) || Number(window.__ORDO_DURATION__) || 12);
    const cues = normalizeSubtitles(window.__ORDO_SUBTITLES__, safeDur);
    if (hide || !cues.length) {
      zone.style.display = 'none';
      pill.textContent = '';
      pill.style.opacity = '0';
      return;
    }
    const time = Math.max(0, Number(t) || 0);
    let active = cues.find((c) => time >= c.effStart && time < c.effEnd);
    if (!active) {
      active = time >= safeDur ? cues[cues.length - 1] : cues[0];
    }
    if (typeof window.__ORDO_RENDER_SUBTITLE__ === 'function') {
      window.__ORDO_RENDER_SUBTITLE__(zone, pill, active, time, safeDur);
      return;
    }
    zone.style.display = 'flex';
    pill.textContent = active.text;
    const fadeIn = easeOutCubic(seg(time, active.effStart, active.effStart + 0.16));
    const fadeOut = active.isLast ? 1 - easeInQuad(seg(time, Math.max(active.effStart + 0.3, safeDur - 0.18), safeDur)) : 1;
    pill.style.opacity = String(clamp01(0.25 + 0.75 * Math.min(fadeIn, Math.max(0.2, fadeOut))).toFixed(3));
  }

  function renderSubtitle(target, t) {
    const el = typeof target === 'string' ? document.querySelector(target) : target;
    if (document.getElementById('ordo-host-subtitle-pill')) {
      if (el && el.id !== 'ordo-host-subtitle-pill' && !el.closest('[data-ordo-host-subtitle="true"]')) {
        el.textContent = '';
        el.style.display = 'none';
        el.style.opacity = '0';
      }
      updateHostSubtitle(t, Number(window.__ORDO_DURATION__) || 12);
      return;
    }
    if (!el) return;
    const cues = normalizeSubtitles(window.__ORDO_SUBTITLES__, Number(window.__ORDO_DURATION__) || 12);
    if (!cues.length || Boolean(window.__ORDO_HIDE_SUBTITLES__)) {
      el.textContent = '';
      el.style.opacity = '0';
      return;
    }
    const time = Math.max(0, Number(t) || 0);
    const active = cues.find((c) => time >= c.effStart && time < c.effEnd) || cues[cues.length - 1];
    el.setAttribute('data-ordo-subtitle', 'true');
    el.textContent = active.text;
    const fadeIn = easeOutCubic(seg(time, active.effStart, active.effStart + 0.16));
    const fadeOut = active.isLast
      ? 1 - easeInQuad(seg(time, Math.max(active.effStart + 0.3, (Number(window.__ORDO_DURATION__) || 12) - 0.18), Number(window.__ORDO_DURATION__) || 12))
      : 1;
    el.style.opacity = String(clamp01(0.25 + 0.75 * Math.min(fadeIn, Math.max(0.2, fadeOut))).toFixed(3));
  }

  window.__setHostSubtitlesHidden = function (hidden) {
    window.__ORDO_HIDE_SUBTITLES__ = Boolean(hidden);
  };

  // Override Math.random deterministically for reproducible renders
  const seededRng = mulberry32(20260418);
  Math.random = function () {
    return seededRng();
  };

  const tokens = applyThemeTokens(window.__ORDO_STYLE__ || {});
  window.__ORDO_SFX_FN__ = null;

  let _backdropFn = null;
  const _cueRegistry = new Map();
  let _sequenceMounted = false;
  let _sequenceFirstRenderDone = false;
  let _sequenceInitScheduled = false;

  function _parseFiniteSec(val) {
    if (val === null || val === undefined) return null;
    if (typeof val === 'string' && val.trim() === '') return null;
    const n = Number(val);
    return Number.isFinite(n) ? n : null;
  }

  function _parseCueAttrIndex(node) {
    if (!node || typeof node.getAttribute !== 'function') return -1;
    const raw = String(node.getAttribute('data-ordo-cue') ?? '').trim();
    if (!/^\d+$/.test(raw)) return -1;
    return Number(raw);
  }

  function _resolveCueWindows(dur) {
    const safeDur = Math.max(0.5, Number(dur) || Number(window.__ORDO_DURATION__) || 12);
    const rawSubs = Array.isArray(window.__ORDO_SUBTITLES__) ? window.__ORDO_SUBTITLES__ : [];
    const domNodes = typeof document !== 'undefined' ? Array.from(document.querySelectorAll('[data-ordo-cue]')) : [];
    let maxIdx = rawSubs.length - 1;
    for (const key of _cueRegistry.keys()) {
      if (Number.isInteger(key) && key > maxIdx) maxIdx = key;
    }
    for (const node of domNodes) {
      const idx = _parseCueAttrIndex(node);
      if (idx > maxIdx) maxIdx = idx;
    }
    const count = Math.max(0, maxIdx + 1);
    if (count === 0) return [];

    const slice = safeDur / count;
    const raw = [];
    for (let i = 0; i < count; i++) {
      const sub = rawSubs[i] && typeof rawSubs[i] === 'object' ? rawSubs[i] : null;
      const entry = _cueRegistry.get(i) || null;
      const subStart = sub ? _parseFiniteSec(sub.startSec) : null;
      const subEnd = sub ? _parseFiniteSec(sub.endSec) : null;
      const optStart = entry ? _parseFiniteSec(entry.startSec) : null;
      const optEnd = entry ? _parseFiniteSec(entry.endSec) : null;
      const startSec = subStart !== null
        ? Math.max(0, subStart)
        : (optStart !== null ? Math.max(0, optStart) : i * slice);
      const endSec = subEnd !== null
        ? Math.max(startSec + 0.25, subEnd)
        : (optEnd !== null ? Math.max(startSec + 0.25, optEnd) : Math.max(startSec + 0.25, (i + 1) * slice));
      raw.push({ index: i, startSec, endSec });
    }

    const out = [];
    let prevEnd = 0;
    for (let i = 0; i < raw.length; i++) {
      const cur = raw[i];
      const next = raw[i + 1] || null;
      const winStart = i === 0 ? 0 : Math.max(prevEnd, cur.startSec);
      let winEnd;
      if (next) {
        const nextCandidate = Math.max(winStart + 0.15, next.startSec);
        winEnd = Math.min(Math.max(winStart + 0.15, safeDur), nextCandidate);
      } else {
        winEnd = Math.max(winStart + 0.15, safeDur, cur.endSec);
      }
      prevEnd = winEnd;
      out.push({
        index: cur.index,
        startSec: cur.startSec,
        endSec: cur.endSec,
        winStart,
        winEnd,
        cueDur: Math.max(0.15, winEnd - winStart),
        isFirst: i === 0,
        isLast: !next,
      });
    }
    return out;
  }

  function _setCueContainerState(el, isActive, envOpacity) {
    if (!el) return;
    const styles = el.querySelectorAll ? el.querySelectorAll('style') : [];
    for (let i = 0; i < styles.length; i++) {
      try {
        styles[i].disabled = !isActive;
      } catch {}
    }
    if (!isActive) {
      el.style.setProperty('display', 'none', 'important');
      el.style.setProperty('visibility', 'hidden', 'important');
      el.style.opacity = '0';
      el.setAttribute('aria-hidden', 'true');
    } else {
      el.style.removeProperty('display');
      el.style.visibility = 'visible';
      el.style.opacity = clamp01(envOpacity).toFixed(3);
      el.removeAttribute('aria-hidden');
    }
  }

  function _mountSequenceRenderer() {
    const dur = Number(window.__ORDO_DURATION__) || 12;
    const beats = Array.isArray(window.__ORDO_BEATS__) ? window.__ORDO_BEATS__ : [];
    if (!_sequenceMounted) {
      _sequenceMounted = true;
      window.__renderAt = function (t) {
        _sequenceFirstRenderDone = true;
        const safeT = clamp(Number(t) || 0, 0, Math.max(0, dur));
        const baseCtx = { beats, style: tokens, subtitles: window.__ORDO_SUBTITLES__ || [] };

        if (typeof _backdropFn === 'function') {
          const bgEl = document.getElementById('ordo-backdrop') || document.querySelector('[data-ordo-backdrop]') || document.body;
          _backdropFn(safeT, dur, bgEl, baseCtx);
        }

        const windows = _resolveCueWindows(dur);
        if (windows.length > 0) {
          let activeWin = windows.find((w) => safeT >= w.winStart && safeT < w.winEnd);
          if (!activeWin) {
            activeWin = safeT >= dur ? windows[windows.length - 1] : windows[0];
          }
          const domNodes = Array.from(document.querySelectorAll('[data-ordo-cue]'));
          const activeEls = [];
          for (let i = 0; i < domNodes.length; i++) {
            const node = domNodes[i];
            const idx = _parseCueAttrIndex(node);
            if (idx === activeWin.index) {
              activeEls.push(node);
            } else {
              _setCueContainerState(node, false, 0);
            }
          }
          const localT = clamp(safeT - activeWin.winStart, 0, activeWin.cueDur);
          const fadeSec = Math.min(0.12, activeWin.cueDur * 0.1);
          const fadeIn = activeWin.isFirst || fadeSec <= 0.01 ? 1 : lerp(0.18, 1, easeOutCubic(seg(localT, 0, fadeSec)));
          const fadeOut = activeWin.isLast || fadeSec <= 0.01 ? 1 : lerp(1, 0.18, easeInQuad(seg(localT, Math.max(fadeSec, activeWin.cueDur - fadeSec), activeWin.cueDur)));
          const envOpacity = clamp01(Math.min(fadeIn, fadeOut));
          for (let i = 0; i < activeEls.length; i++) {
            _setCueContainerState(activeEls[i], true, envOpacity);
          }
          const primaryEl = activeEls.find((el) => el.tagName === 'SECTION') || activeEls[0] || null;
          const entry = _cueRegistry.get(activeWin.index);
          if (entry && typeof entry.render === 'function') {
            entry.render(localT, activeWin.cueDur, primaryEl, {
              ...baseCtx,
              globalT: safeT,
              totalDuration: dur,
              cueIndex: activeWin.index,
              cueStart: activeWin.winStart,
              cueEnd: activeWin.winEnd,
            });
          }
        }
        updateHostSubtitle(safeT, dur);
      };
    }
    if (!_sequenceInitScheduled) {
      _sequenceInitScheduled = true;
      const runInitial = () => {
        if (!_sequenceFirstRenderDone && typeof window.__renderAt === 'function') {
          window.__renderAt(0);
        }
      };
      if (typeof document !== 'undefined' && document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', runInitial, { once: true });
      } else if (typeof queueMicrotask === 'function') {
        queueMicrotask(runInitial);
      } else {
        setTimeout(runInitial, 0);
      }
    }
  }

  function registerBackdrop(renderFn) {
    if (typeof renderFn === 'function') {
      _backdropFn = renderFn;
    }
    _mountSequenceRenderer();
  }

  function registerCue(index, renderFn, opts = {}) {
    const idx = Number(index);
    if (!Number.isInteger(idx) || idx < 0) return;
    _cueRegistry.set(idx, {
      render: typeof renderFn === 'function' ? renderFn : null,
      startSec: opts ? _parseFiniteSec(opts.startSec) : null,
      endSec: opts ? _parseFiniteSec(opts.endSec) : null,
    });
    _mountSequenceRenderer();
  }

  function registerSequence(config) {
    if (!config || typeof config !== 'object') return;
    if (typeof config.backdrop === 'function') {
      _backdropFn = config.backdrop;
    }
    if (Array.isArray(config.cues)) {
      config.cues.forEach((item, arrIdx) => {
        if (typeof item === 'function') {
          _cueRegistry.set(arrIdx, { render: item });
        } else if (item && typeof item === 'object') {
          const idx = Number.isInteger(Number(item.index)) ? Number(item.index) : arrIdx;
          _cueRegistry.set(idx, {
            render: typeof item.render === 'function' ? item.render : null,
            startSec: _parseFiniteSec(item.startSec),
            endSec: _parseFiniteSec(item.endSec),
          });
        }
      });
    }
    _mountSequenceRenderer();
  }

  function registerScene(renderFn) {
    if (_sequenceMounted || _cueRegistry.size > 0 || typeof _backdropFn === 'function') {
      return;
    }
    const dur = Number(window.__ORDO_DURATION__) || 12;
    const beats = Array.isArray(window.__ORDO_BEATS__) ? window.__ORDO_BEATS__ : [];
    window.__renderAt = function (t) {
      const safeT = clamp(Number(t) || 0, 0, Math.max(0, dur));
      renderFn(safeT, dur, { beats, style: tokens, subtitles: window.__ORDO_SUBTITLES__ || [] });
      updateHostSubtitle(safeT, dur);
    };
    window.__renderAt(0);
  }

  function registerSfx(sfxFn) {
    if (typeof sfxFn === 'function') {
      window.__ORDO_SFX_FN__ = sfxFn;
    }
  }

  function camera(target, opts = {}) {
    const el = typeof target === 'string' ? document.querySelector(target) : target;
    if (!el) return;
    const zoom = Number.isFinite(Number(opts.zoom)) ? Number(opts.zoom) : 1;
    const x = Number.isFinite(Number(opts.x)) ? Number(opts.x) : 0;
    const y = Number.isFinite(Number(opts.y)) ? Number(opts.y) : 0;
    const rotate = Number.isFinite(Number(opts.rotate)) ? Number(opts.rotate) : 0;
    const origin = opts.origin || '50% 50%';
    el.style.transformOrigin = origin;
    el.style.transform = `translate(${x.toFixed(2)}px, ${y.toFixed(2)}px) scale(${zoom.toFixed(4)}) rotate(${rotate.toFixed(3)}deg)`;
  }

  function drawStroke(target, progress) {
    const el = typeof target === 'string' ? document.querySelector(target) : target;
    if (!el || typeof el.getTotalLength !== 'function') return;
    const p = clamp01(progress);
    let len = Number(el.dataset?.ordoPathLen || 0);
    if (!len || !Number.isFinite(len)) {
      try {
        len = el.getTotalLength();
        if (el.dataset) el.dataset.ordoPathLen = String(len);
      } catch {
        len = 400;
      }
    }
    el.style.strokeDasharray = `${len.toFixed(2)}`;
    el.style.strokeDashoffset = `${(len * (1 - p)).toFixed(2)}`;
  }

  function highlightSweep(target, progress) {
    const el = typeof target === 'string' ? document.querySelector(target) : target;
    if (!el) return;
    const p = clamp01(progress);
    const rightPct = ((1 - p) * 100).toFixed(2);
    el.style.clipPath = `inset(0 ${rightPct}% 0 0)`;
  }

  function _jitter(rng, amp) {
    return (rng() - 0.5) * 2 * amp;
  }

  function sketchLine(x1, y1, x2, y2, opts = {}) {
    const roughness = Number.isFinite(Number(opts.roughness)) ? Number(opts.roughness) : 1.8;
    const seed = Number(opts.seed || Math.round(x1 * 13 + y1 * 7 + x2 * 3 + y2 * 5) || 17);
    const rng = mulberry32(seed);
    const dx = x2 - x1;
    const dy = y2 - y1;
    const dist = Math.hypot(dx, dy) || 1;
    const nx = -dy / dist;
    const ny = dx / dist;
    const bow = (opts.bowing ?? 1) * Math.min(8, dist * 0.015) * (rng() > 0.5 ? 1 : -1);
    const mx = (x1 + x2) * 0.5 + nx * bow + _jitter(rng, roughness);
    const my = (y1 + y2) * 0.5 + ny * bow + _jitter(rng, roughness);
    const sx = x1 + _jitter(rng, roughness * 0.6);
    const sy = y1 + _jitter(rng, roughness * 0.6);
    const ex = x2 + _jitter(rng, roughness * 0.6);
    const ey = y2 + _jitter(rng, roughness * 0.6);
    let d = `M ${sx.toFixed(1)} ${sy.toFixed(1)} Q ${mx.toFixed(1)} ${my.toFixed(1)} ${ex.toFixed(1)} ${ey.toFixed(1)}`;
    if (opts.doubleStroke) {
      const mx2 = (x1 + x2) * 0.5 - nx * bow * 0.5 + _jitter(rng, roughness);
      const my2 = (y1 + y2) * 0.5 - ny * bow * 0.5 + _jitter(rng, roughness);
      d += ` M ${(x1 + _jitter(rng, roughness)).toFixed(1)} ${(y1 + _jitter(rng, roughness)).toFixed(1)} Q ${mx2.toFixed(1)} ${my2.toFixed(1)} ${(x2 + _jitter(rng, roughness)).toFixed(1)} ${(y2 + _jitter(rng, roughness)).toFixed(1)}`;
    }
    return d;
  }

  function sketchRect(x, y, w, h, opts = {}) {
    const ov = Number.isFinite(Number(opts.overshoot)) ? Number(opts.overshoot) : 5;
    const seed = Number(opts.seed || 31);
    const r = opts.roughness ?? 1.6;
    return [
      sketchLine(x - ov, y, x + w + ov, y, { roughness: r, seed: seed + 1 }),
      sketchLine(x + w, y - ov, x + w, y + h + ov, { roughness: r, seed: seed + 2 }),
      sketchLine(x + w + ov, y + h, x - ov, y + h, { roughness: r, seed: seed + 3 }),
      sketchLine(x, y + h + ov, x, y - ov, { roughness: r, seed: seed + 4 }),
    ].join(' ');
  }

  function sketchCircle(cx, cy, radius, opts = {}) {
    const roughness = Number.isFinite(Number(opts.roughness)) ? Number(opts.roughness) : 2.2;
    const steps = Math.max(12, Number(opts.steps) || 20);
    const rng = mulberry32(Number(opts.seed || Math.round(cx + cy + radius) || 41));
    const pts = [];
    const totalAngle = Math.PI * 2 + 0.24;
    for (let i = 0; i <= steps; i++) {
      const ang = (i / steps) * totalAngle - Math.PI * 0.5;
      const rr = radius + _jitter(rng, roughness);
      pts.push([cx + Math.cos(ang) * rr, cy + Math.sin(ang) * rr]);
    }
    let d = `M ${pts[0][0].toFixed(1)} ${pts[0][1].toFixed(1)}`;
    for (let i = 1; i < pts.length; i++) {
      const prev = pts[i - 1];
      const cur = pts[i];
      const mx = ((prev[0] + cur[0]) * 0.5).toFixed(1);
      const my = ((prev[1] + cur[1]) * 0.5).toFixed(1);
      d += ` Q ${prev[0].toFixed(1)} ${prev[1].toFixed(1)} ${mx} ${my}`;
    }
    const last = pts[pts.length - 1];
    d += ` L ${last[0].toFixed(1)} ${last[1].toFixed(1)}`;
    return d;
  }

  function sketchArrow(x1, y1, x2, y2, opts = {}) {
    const headLen = Number(opts.headLength) || 18;
    const ang = Math.atan2(y2 - y1, x2 - x1);
    const spread = 0.48;
    const hx1 = x2 - Math.cos(ang - spread) * headLen;
    const hy1 = y2 - Math.sin(ang - spread) * headLen;
    const hx2 = x2 - Math.cos(ang + spread) * headLen;
    const hy2 = y2 - Math.sin(ang + spread) * headLen;
    const seed = Number(opts.seed || 53);
    const r = opts.roughness ?? 1.5;
    return {
      shaft: sketchLine(x1, y1, x2, y2, { roughness: r, seed }),
      head: `${sketchLine(hx1, hy1, x2, y2, { roughness: r * 0.7, seed: seed + 11 })} ${sketchLine(hx2, hy2, x2, y2, { roughness: r * 0.7, seed: seed + 17 })}`,
    };
  }

  window.OrdoMotion = {
    clamp,
    clamp01,
    lerp,
    invLerp,
    remap,
    smoothstep,
    seg,
    easeInQuad,
    easeOutQuad,
    easeInOutQuad,
    easeInCubic,
    easeOutCubic,
    easeInOutCubic,
    easeOutQuart,
    easeOutExpo,
    easeOutBack,
    spring,
    countTo,
    formatInt,
    mulberry32,
    applyThemeTokens,
    camera,
    drawStroke,
    highlightSweep,
    sketchLine,
    sketchRect,
    sketchCircle,
    sketchArrow,
    renderSubtitle,
    registerBackdrop,
    registerCue,
    registerSequence,
    registerScene,
    registerSfx,
    style: tokens,
  };
})();
