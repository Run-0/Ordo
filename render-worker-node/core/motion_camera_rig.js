/**
 * Ordo v2 Decoupled Cinema Camera Rig & Cue Transition Engine (zero-dependency, deterministic).
 * Inspired by Motion Canvas <Camera> decoupling and Remotion / Remocn damped spring presets.
 * Reads per-cue `cameraPreset` and `cueTransition` directly from `window.__ORDO_SUBTITLES__`,
 * composing independently with `#ordo-user-layout-tweak` (`translate`/`scale`) and scene HTML.
 */
(() => {
  const M = window.OrdoMotion;
  if (!M) return;

  const VALID_CAMERA_PRESETS = new Set([
    'auto', 'slow_push', 'slow_pull', 'drift_left', 'drift_right',
    'focus_pull', 'beat_pulse', 'handheld_calm', 'static',
  ]);
  const VALID_CUE_TRANSITIONS = new Set(['blur_dissolve', 'soft_slide', 'zoom_through', 'cut']);
  const AUTO_CYCLE = ['slow_push', 'drift_right', 'slow_pull', 'drift_left', 'focus_pull'];

  function normalizeCameraPreset(raw) {
    const k = String(raw || '').trim().toLowerCase();
    return VALID_CAMERA_PRESETS.has(k) ? k : 'auto';
  }

  function normalizeCueTransition(raw) {
    const k = String(raw || '').trim().toLowerCase();
    return VALID_CUE_TRANSITIONS.has(k) ? k : 'blur_dissolve';
  }

  /**
   * Closed-form analytic damped spring (Remotion-style mass/stiffness/damping, deterministic at any t).
   * Returns 0 at t <= 0 and settles smoothly to 1.
   */
  function springEval(t, opts = {}) {
    const safeT = Math.max(0, Number(t) || 0);
    if (safeT <= 0) return 0;
    const mass = Math.max(0.1, Number(opts.mass) || 1);
    const stiffness = Math.max(1, Number(opts.stiffness) || 110);
    const damping = Math.max(0.5, Number(opts.damping) || 18);
    const w0 = Math.sqrt(stiffness / mass);
    const zeta = damping / (2 * Math.sqrt(stiffness * mass));
    if (zeta < 0.999) {
      const wd = w0 * Math.sqrt(1 - zeta * zeta);
      const decay = Math.exp(-zeta * w0 * safeT);
      return 1 - decay * (Math.cos(wd * safeT) + (zeta * w0 / wd) * Math.sin(wd * safeT));
    }
    if (zeta <= 1.001) {
      const decay = Math.exp(-w0 * safeT);
      return 1 - decay * (1 + w0 * safeT);
    }
    const s = Math.sqrt(zeta * zeta - 1);
    const r1 = -w0 * (zeta - s);
    const r2 = -w0 * (zeta + s);
    const c1 = r2 / (r2 - r1);
    const c2 = -r1 / (r2 - r1);
    return 1 - (c1 * Math.exp(r1 * safeT) + c2 * Math.exp(r2 * safeT));
  }

  function smoothNoise(x, y) {
    if (typeof M.noise2D === 'function') return M.noise2D(x, y);
    return Math.sin(x * 1.7 + y * 0.9) * 0.6 + Math.cos(x * 0.8 - y * 1.3) * 0.4;
  }

  function breathOffset(globalT, seed, ampScale = 1) {
    const s = Number(seed) || 1;
    const nx = smoothNoise(globalT * 0.28 + s * 3.1, 1.7);
    const ny = smoothNoise(globalT * 0.24 + s * 5.3, 4.9);
    const nr = smoothNoise(globalT * 0.19 + s * 7.7, 9.2);
    return {
      x: nx * 4.2 * ampScale,
      y: ny * 3.4 * ampScale,
      zoom: 1 + (nx * 0.005) * ampScale,
      rotate: nr * 0.14 * ampScale,
    };
  }

  function computeBeatPulse(globalT, beats) {
    if (!Array.isArray(beats) || !beats.length) return 0;
    let best = 0;
    for (let i = 0; i < beats.length; i++) {
      const dt = globalT - Number(beats[i]);
      if (dt >= 0 && dt < 0.45) {
        const env = Math.exp(-dt * 9.5) * Math.sin(Math.min(1, dt / 0.055) * Math.PI * 0.5);
        if (env > best) best = env;
      }
    }
    return best;
  }

  function evaluateCameraPose(presetName, localT, cueDur, opts = {}) {
    const preset = normalizeCameraPreset(presetName);
    const dur = Math.max(0.5, Number(cueDur) || 3.5);
    const p = M.clamp01(localT / dur);
    const smoothP = M.easeInOutCubic(p);
    const globalT = Number.isFinite(Number(opts.globalT)) ? Number(opts.globalT) : localT;
    const cueIndex = Number.isInteger(Number(opts.cueIndex)) ? Number(opts.cueIndex) : 0;
    const isPortrait = Boolean(window.__ORDO_VIEWPORT__?.isPortrait);
    const panUnit = isPortrait ? 14 : 22;

    if (preset === 'static') {
      return { x: 0, y: 0, zoom: 1, rotate: 0, blur: 0 };
    }

    const effective = preset === 'auto' ? AUTO_CYCLE[cueIndex % AUTO_CYCLE.length] : preset;
    const amp = preset === 'auto' ? 0.72 : 1.0;
    const b = breathOffset(globalT, cueIndex + 1, effective === 'handheld_calm' ? 1.55 : 0.45 * amp);

    if (effective === 'slow_push') {
      const sp = springEval(localT * 0.55, { stiffness: 18, damping: 9.5 });
      const prog = M.lerp(smoothP, M.clamp(sp, 0, 1.04), 0.35);
      return {
        x: b.x,
        y: M.lerp(6 * amp, -6 * amp, prog) + b.y,
        zoom: M.lerp(1.0, 1.0 + 0.052 * amp, prog),
        rotate: b.rotate * 0.6,
        blur: 0,
      };
    }
    if (effective === 'slow_pull') {
      const prog = M.easeOutCubic(p);
      return {
        x: b.x,
        y: M.lerp(-5 * amp, 4 * amp, prog) + b.y,
        zoom: M.lerp(1.0 + 0.056 * amp, 1.0, prog),
        rotate: b.rotate * 0.6,
        blur: 0,
      };
    }
    if (effective === 'drift_left') {
      return {
        x: M.lerp(panUnit * amp, -panUnit * amp, smoothP) + b.x * 0.4,
        y: b.y,
        zoom: 1.0 + 0.028 * amp,
        rotate: M.lerp(0.18 * amp, -0.18 * amp, smoothP),
        blur: 0,
      };
    }
    if (effective === 'drift_right') {
      return {
        x: M.lerp(-panUnit * amp, panUnit * amp, smoothP) + b.x * 0.4,
        y: b.y,
        zoom: 1.0 + 0.028 * amp,
        rotate: M.lerp(-0.18 * amp, 0.18 * amp, smoothP),
        blur: 0,
      };
    }
    if (effective === 'focus_pull') {
      const settle = M.clamp(springEval(localT, { stiffness: 82, damping: 16.5 }), 0, 1.03);
      const blurDecay = M.clamp01(1 - M.easeOutCubic(M.seg(localT, 0, 0.42)));
      return {
        x: b.x,
        y: M.lerp(8 * amp, 0, settle) + b.y,
        zoom: M.lerp(1.0 + 0.048 * amp, 1.0 + 0.012 * amp, settle),
        rotate: b.rotate * 0.5,
        blur: blurDecay * 4.2 * amp,
      };
    }
    if (effective === 'beat_pulse') {
      const pulse = computeBeatPulse(globalT, opts.beats);
      return {
        x: b.x * 0.7,
        y: b.y * 0.7 - pulse * 3.5,
        zoom: 1.0 + 0.018 * smoothP + pulse * 0.024,
        rotate: b.rotate * 0.7,
        blur: 0,
      };
    }
    // handheld_calm
    return {
      x: b.x * 1.4,
      y: b.y * 1.4,
      zoom: 1.018 * b.zoom,
      rotate: b.rotate * 1.25,
      blur: 0,
    };
  }

  function evaluateCueTransition(transitionName, localT, cueDur, isFirst, isLast) {
    const trans = normalizeCueTransition(transitionName);
    const dur = Math.max(0.4, Number(cueDur) || 3.0);
    if (trans === 'cut') {
      const fade = Math.min(0.08, dur * 0.06);
      const opIn = isFirst ? 1 : M.easeOutCubic(M.seg(localT, 0, fade));
      const opOut = isLast ? 1 : 1 - M.easeInQuad(M.seg(localT, dur - fade, dur));
      return { opacity: M.clamp01(Math.min(opIn, opOut)), dx: 0, dy: 0, scaleMul: 1, blur: 0 };
    }

    const inDur = Math.min(0.34, dur * 0.16);
    const outDur = Math.min(0.26, dur * 0.12);
    const pIn = isFirst ? 1 : M.clamp01(M.seg(localT, 0, inDur));
    const pOut = isLast ? 0 : M.clamp01(M.seg(localT, Math.max(inDur, dur - outDur), dur));
    const spIn = isFirst ? 1 : M.clamp(springEval(localT, { stiffness: 130, damping: 20 }), 0, 1);
    const eIn = M.easeOutCubic(pIn);
    const eOut = M.easeInQuad(pOut);
    const opacity = M.clamp01(Math.min(eIn, 1 - eOut));

    if (trans === 'soft_slide') {
      return {
        opacity,
        dx: 0,
        dy: M.lerp(24, 0, spIn) + M.lerp(0, -16, eOut),
        scaleMul: 1,
        blur: (1 - eIn) * 2.0 + eOut * 1.4,
      };
    }
    if (trans === 'zoom_through') {
      return {
        opacity,
        dx: 0,
        dy: 0,
        scaleMul: M.lerp(0.965, 1.0, spIn) * M.lerp(1.0, 1.032, eOut),
        blur: (1 - eIn) * 3.2 + eOut * 2.6,
      };
    }
    // blur_dissolve (default)
    return {
      opacity,
      dx: 0,
      dy: M.lerp(8, 0, eIn),
      scaleMul: M.lerp(1.02, 1.0, eIn),
      blur: (1 - eIn) * 4.4 + eOut * 3.0,
    };
  }

  function cameraPreset(target, preset, localT, cueDur, opts = {}) {
    const el = typeof target === 'string' ? document.querySelector(target) : target;
    if (!el) return null;
    const pose = evaluateCameraPose(preset, localT, cueDur, opts);
    el.style.transformOrigin = opts.origin || '50% 50%';
    el.style.transform = `translate3d(${pose.x.toFixed(2)}px, ${pose.y.toFixed(2)}px, 0) scale(${pose.zoom.toFixed(4)}) rotate(${pose.rotate.toFixed(3)}deg)`;
    if (pose.blur > 0.05) {
      el.style.filter = `blur(${pose.blur.toFixed(2)}px)`;
    } else if (el.dataset && el.dataset.ordoRigFilter === '1') {
      el.style.filter = '';
    }
    if (el.dataset) {
      el.dataset.ordoRigTransform = '1';
      el.dataset.ordoRigFilter = pose.blur > 0.05 ? '1' : '0';
    }
    return pose;
  }

  window.__ORDO_APPLY_CUE_RIG__ = function applyCueRig(activeEls, activeWin, localT, globalT, totalDur, baseCtx) {
    const subs = Array.isArray(window.__ORDO_SUBTITLES__) ? window.__ORDO_SUBTITLES__ : [];
    const subMeta = subs[activeWin.index] && typeof subs[activeWin.index] === 'object' ? subs[activeWin.index] : {};
    const rawPreset = String(subMeta.cameraPreset || '').trim().toLowerCase();
    const isExplicitPreset = rawPreset && rawPreset !== 'auto' && VALID_CAMERA_PRESETS.has(rawPreset);
    const preset = normalizeCameraPreset(rawPreset);
    const transName = normalizeCueTransition(subMeta.cueTransition);

    const pose = evaluateCameraPose(preset, localT, activeWin.cueDur, {
      globalT,
      totalDuration: totalDur,
      cueIndex: activeWin.index,
      beats: baseCtx?.beats || [],
    });
    const tr = evaluateCueTransition(transName, localT, activeWin.cueDur, activeWin.isFirst, activeWin.isLast);

    for (let i = 0; i < activeEls.length; i++) {
      const el = activeEls[i];
      if (!el || !el.style) continue;
      el.style.opacity = tr.opacity.toFixed(3);

      const hasManualTransform = Boolean(el.style.transform) && el.dataset?.ordoRigTransform !== '1';
      if (isExplicitPreset || !hasManualTransform) {
        if (preset === 'static' && transName === 'cut') {
          if (el.dataset?.ordoRigTransform === '1') el.style.transform = '';
          if (el.dataset) el.dataset.ordoRigTransform = '0';
        } else {
          const x = pose.x + tr.dx;
          const y = pose.y + tr.dy;
          const zoom = pose.zoom * tr.scaleMul;
          el.style.transformOrigin = '50% 50%';
          el.style.transform = `translate3d(${x.toFixed(2)}px, ${y.toFixed(2)}px, 0) scale(${zoom.toFixed(4)}) rotate(${pose.rotate.toFixed(3)}deg)`;
          if (el.dataset) el.dataset.ordoRigTransform = '1';
        }
      }

      const totalBlur = pose.blur + tr.blur;
      if (totalBlur > 0.08) {
        el.style.filter = `blur(${totalBlur.toFixed(2)}px)`;
        if (el.dataset) el.dataset.ordoRigFilter = '1';
      } else if (el.dataset?.ordoRigFilter === '1') {
        el.style.filter = '';
        el.dataset.ordoRigFilter = '0';
      }
    }
  };

  M.springEval = springEval;
  M.cameraPreset = cameraPreset;
  M.evaluateCameraPose = evaluateCameraPose;
  M.evaluateCueTransition = evaluateCueTransition;
  M.CAMERA_PRESETS = Array.from(VALID_CAMERA_PRESETS);
  M.CUE_TRANSITIONS = Array.from(VALID_CUE_TRANSITIONS);
})();
