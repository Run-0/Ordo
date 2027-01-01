import test from 'node:test';
import assert from 'node:assert/strict';

import { runSandboxJob } from '../core/sandbox_runner.mjs';
import { wrapHtmlSceneDocument } from '../core/html_scene_doc.mjs';
import { fileURLToPath } from 'node:url';
import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';

const __dirname = path.dirname(fileURLToPath(import.meta.url));

test('springEval and cameraPreset math are deterministic and bounded across all presets', () => {
  const runtimeSrc = fs.readFileSync(path.join(__dirname, '../core/motion_runtime.js'), 'utf8');
  const vfxSrc = fs.readFileSync(path.join(__dirname, '../core/motion_vfx_primitives.js'), 'utf8');
  const rigSrc = fs.readFileSync(path.join(__dirname, '../core/motion_camera_rig.js'), 'utf8');
  const sandbox = {
    window: { __ORDO_VIEWPORT__: { width: 1920, height: 1080, isPortrait: false } },
    document: { documentElement: { style: { setProperty() {} } }, readyState: 'complete', querySelectorAll: () => [], getElementById: () => null },
    Math, Number, Array, Object, Set, Map, String, Boolean,
  };
  vm.runInNewContext(`${runtimeSrc}\n${vfxSrc}\n${rigSrc}`, sandbox);
  const M = sandbox.window.OrdoMotion;
  assert.equal(M.springEval(0), 0);
  assert.ok(M.springEval(0.5) > 0.7 && M.springEval(2.0) > 0.99);
  for (const preset of M.CAMERA_PRESETS) {
    const p0 = M.evaluateCameraPose(preset, 0.1, 3.0, { globalT: 0.1, cueIndex: 1, beats: [0.0, 0.5, 1.0] });
    const p1 = M.evaluateCameraPose(preset, 2.5, 3.0, { globalT: 2.5, cueIndex: 1, beats: [0.0, 0.5, 1.0] });
    assert.ok(Number.isFinite(p0.zoom) && p0.zoom >= 0.95 && p0.zoom <= 1.12, `${preset} start zoom=${p0.zoom}`);
    assert.ok(Number.isFinite(p1.zoom) && p1.zoom >= 0.95 && p1.zoom <= 1.12, `${preset} end zoom=${p1.zoom}`);
  }
  const st = M.evaluateCameraPose('static', 1.2, 3.0);
  assert.deepEqual({ ...st }, { x: 0, y: 0, zoom: 1, rotate: 0, blur: 0 });
  const fpStart = M.evaluateCameraPose('focus_pull', 0.05, 3.0);
  const fpMid = M.evaluateCameraPose('focus_pull', 1.0, 3.0);
  assert.ok(fpStart.blur > 2.0 && fpMid.blur === 0, 'focus_pull blurs on enter and settles sharp');
  const trEnter = M.evaluateCueTransition('blur_dissolve', 0.05, 3.0, false, false);
  const trMid = M.evaluateCueTransition('blur_dissolve', 1.5, 3.0, false, false);
  assert.ok(trEnter.blur > 2.0 && trEnter.opacity < 0.7);
  assert.equal(trMid.opacity, 1);
  assert.equal(trMid.blur, 0);

  // Verify new 0-Token cinema primitives exist and execute deterministically against a canvas 2D mock
  let strokes = 0;
  let fills = 0;
  const fakeGrad = { addColorStop() {} };
  const fakeCtx = {
    canvas: { width: 1920, height: 1080 },
    save() {}, restore() {}, translate() {}, rotate() {},
    beginPath() {}, closePath() {}, moveTo() {}, lineTo() {}, arc() {},
    createRadialGradient() { return fakeGrad; },
    createLinearGradient() { return fakeGrad; },
    fill() { fills += 1; },
    stroke() { strokes += 1; },
  };
  M.drawBokehField(fakeCtx, { t: 1.2, count: 10 });
  M.drawLightBeam(fakeCtx, { t: 1.2, count: 3 });
  M.drawContourLines(fakeCtx, { t: 1.2, rings: 8 });
  assert.equal(fills, 13, 'bokeh (10) + light beams (3) drew expected fill calls');
  assert.equal(strokes, 8, 'contour lines (8 rings) drew expected stroke calls');
});

test('decoupled spring camera rig & cue transitions render cleanly without HTML camera code', async () => {
    const html = `<!doctype html><html lang="zh-CN"><head><meta charset="UTF-8" /></head><body>
<!-- @ordo-backdrop-start -->
<style data-ordo-scope="backdrop">
  body { background: #0B1020; color: #F5F1E8; font-family: var(--font-sans); }
</style>
<div id="ordo-backdrop" class="ordo-backdrop"></div>
<script>(() => { OrdoMotion.mountAtmosphere({ vignette: true, glow: true }); })();</script>
<!-- @ordo-backdrop-end -->

<!-- @ordo-cue-start:0 -->
<section data-ordo-cue="0" class="ordo-cue">
  <div style="padding:120px 96px;display:flex;align-items:center;justify-content:center;height:100%;">
    <svg viewBox="0 0 600 320" width="600" height="320">
      <circle id="orb0" cx="300" cy="160" r="88" fill="#F59E0B" opacity="0.88" />
      <text x="300" y="172" text-anchor="middle" font-size="38" fill="#0B1020" font-weight="700">缓推镜头</text>
    </svg>
  </div>
</section>
<script>(() => {
  OrdoMotion.registerCue(0, (localT, cueDur, el) => {
    const orb = el.querySelector('#orb0');
    if (orb) orb.setAttribute('r', String(78 + (localT / cueDur) * 24));
  });
})();</script>
<!-- @ordo-cue-end:0 -->

<!-- @ordo-cue-start:1 -->
<section data-ordo-cue="1" class="ordo-cue">
  <div style="padding:120px 96px;display:flex;align-items:center;justify-content:center;height:100%;">
    <svg viewBox="0 0 600 320" width="600" height="320">
      <rect id="bar1" x="120" y="110" width="220" height="100" rx="18" fill="#38BDF8" />
      <text x="300" y="172" text-anchor="middle" font-size="38" fill="#F8FAFC" font-weight="700">虚实拉焦</text>
    </svg>
  </div>
</section>
<script>(() => {
  OrdoMotion.registerCue(1, (localT, cueDur, el) => {
    const bar = el.querySelector('#bar1');
    if (bar) bar.setAttribute('width', String(180 + (localT / cueDur) * 200));
  });
})();</script>
<!-- @ordo-cue-end:1 -->

<!-- @ordo-cue-start:2 -->
<section data-ordo-cue="2" class="ordo-cue">
  <div style="padding:120px 96px;display:flex;align-items:center;justify-content:center;height:100%;">
    <svg viewBox="0 0 600 320" width="600" height="320">
      <rect id="bar2" x="140" y="120" width="320" height="80" rx="12" fill="#10B981" />
      <text x="300" y="172" text-anchor="middle" font-size="38" fill="#0B1020" font-weight="700">静止锁定</text>
    </svg>
  </div>
</section>
<script>(() => {
  OrdoMotion.registerCue(2, (localT, cueDur, el) => {
    const bar = el.querySelector('#bar2');
    if (bar) bar.setAttribute('width', String(240 + (localT / cueDur) * 140));
  });
})();</script>
<!-- @ordo-cue-end:2 -->
</body></html>`;

    const subtitles = [
      { startSec: 0.0, endSec: 2.0, text: '第一句：缓推进入', cameraPreset: 'slow_push', cueTransition: 'blur_dissolve' },
      { startSec: 2.0, endSec: 4.0, text: '第二句：虚实拉焦', cameraPreset: 'focus_pull', cueTransition: 'soft_slide' },
      { startSec: 4.0, endSec: 6.0, text: '第三句：静止锁定', cameraPreset: 'static', cueTransition: 'cut' },
    ];

    const wrapped = wrapHtmlSceneDocument(html, {
      width: 1920,
      height: 1080,
      duration: 6.0,
      beats: [0, 0.5, 1.0, 1.5, 2.0],
      styleMeta: { subtitleStyle: 'cinematic_serif' },
      subtitles,
    });
    assert.ok(wrapped.includes('__ORDO_APPLY_CUE_RIG__'), 'camera rig script injected');

    const qcRes = await runSandboxJob({
      mode: 'qc',
      code: html,
      width: 1920,
      height: 1080,
      duration: 6.0,
      subtitles,
      sampleTimes: [0.5, 1.4, 2.5, 3.4, 4.5, 5.4],
    });
    assert.equal(qcRes.qcReport.passed, true, JSON.stringify(qcRes.qcReport.issues));
});

test('all 9 subtitle skins and 6 atmosphere textures wrap and evaluate cleanly', () => {
  const skins = [
    'cinematic_serif', 'clean_sans', 'pill', 'cinema_bar',
    'karaoke_gold', 'viral_pop', 'marker_highlight', 'editorial_mono', 'none',
  ];
  for (const skin of skins) {
    const wrapped = wrapHtmlSceneDocument('<div class="ordo-backdrop"></div>', {
      width: 1080,
      height: 1920,
      duration: 4.0,
      beats: [0, 0.5, 1.0],
      styleMeta: {
        tone: 'dark',
        accent: '#22D3EE',
        subtitleStyle: skin,
        atmosphere: { enabled: true, vignette: true, glow: true, filmGrain: true, scanlines: true, halftone: true, paperFiber: true },
      },
      subtitles: [{ startSec: 0, endSec: 4, text: '测试九款电影字幕样式' }],
    });
    assert.ok(wrapped.includes(`window.__ORDO_SUBTITLE_STYLE__ = "${skin}"`), `skin ${skin} embedded`);
    if (skin === 'cinema_bar') {
      assert.ok(wrapped.includes('linear-gradient(to top'), 'cinema_bar backdrop gradient applied');
    }
    if (skin === 'viral_pop') {
      assert.ok(wrapped.includes('-webkit-text-stroke'), 'viral_pop outline stroke applied');
    }
  }
});
