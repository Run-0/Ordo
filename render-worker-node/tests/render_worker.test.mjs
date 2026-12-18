import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

import { createLib, buildBeats, spring, mulberry32 } from '../core/lib.js';
import { runSandboxJob, validateSceneCodeSafety } from '../core/sandbox_runner.mjs';

const GOOD_SCENE_CODE = `
export default {
  render(ctx, t, duration, lib, beats) {
    lib.drawGradientSky(ctx, ['#0F172A', '#1E293B', '#0B1120']);
    const safe = lib.safeRect();
    const intro = lib.easeOutQuart(lib.seg(t, 0, 0.25));
    const outro = 1 - lib.seg(t, duration - 0.2, duration);
    const alpha = Math.min(intro, outro);
    const pulse = lib.beatPulse(t, beats, 0.2);

    ctx.save();
    ctx.globalAlpha = alpha;
    // Animated accent bar
    const barW = Math.round(safe.w * (0.2 + 0.7 * lib.easeOutExpo(lib.seg(t, 0.1, duration * 0.75))));
    ctx.fillStyle = '#F59E0B';
    lib.drawRoundedRect(ctx, safe.x, safe.y + 40, barW, 14 + pulse * 8, 7);
    ctx.fill();

    // Main headline using lib.drawWrappedText (auto-captured by readcheck)
    lib.drawWrappedText(ctx, '为什么原生 Skia 渲染速度提升 8 倍？', safe.x, safe.y + 110, safe.w, {
      fontSize: 64,
      weight: 800,
      color: '#F8FAFC',
      id: 'headline',
    });

    // Moving metric card
    const cardY = safe.y + 420 - Math.round((1 - lib.spring(lib.seg(t, 0.15, 0.8))) * 60);
    ctx.fillStyle = 'rgba(30, 41, 59, 0.85)';
    lib.drawRoundedRect(ctx, safe.x, cardY, safe.w, 240, 24);
    ctx.fill();
    lib.drawWrappedText(ctx, '60 FPS 零浏览器开销', safe.x + 36, cardY + 54, safe.w - 72, {
      fontSize: 48,
      weight: 700,
      color: '#F59E0B',
      family: 'mono',
      id: 'metric',
    });
    ctx.restore();

    lib.drawVignette(ctx, 0.35);
    lib.drawFilmGrain(ctx, { opacity: 0.04, frameIndex: Math.floor(t * 30) });
  },
  sfxEvents(duration, beats) {
    return [
      { at: 0, type: 'whoosh', gain: 0.45 },
      { at: beats[1] ?? 0.5, type: 'tick', gain: 0.35 },
    ];
  }
};
`;

test('core/lib.js determinism, beat offset, and narrated safeRect band', () => {
  const r1 = mulberry32(42);
  const r2 = mulberry32(42);
  assert.equal(r1(), r2());
  assert.equal(r1(), r2());

  const beats = buildBeats(2.0, 120, 150);
  assert.equal(beats[0], 0.15);
  assert.equal(beats[1], 0.65);

  const libNormal = createLib({ width: 1080, height: 1920, reserveSubtitleBand: false });
  const libNarrated = createLib({ width: 1080, height: 1920, reserveSubtitleBand: true });
  assert.ok(libNarrated.safeRect().bottom < libNormal.safeRect().bottom, 'narrated mode must reserve bottom subtitle band');
  assert.ok(spring(0.5) > 0.5 && spring(1) === 1);
});

test('sandbox blocks dangerous APIs (process, fs, import, fetch, prototype escape)', () => {
  assert.throws(() => validateSceneCodeSafety('const x = process.env.SECRET;'), /安全沙箱拦截/);
  assert.throws(() => validateSceneCodeSafety('import fs from "node:fs"; export default { render() {} };'), /安全沙箱拦截/);
  assert.throws(() => validateSceneCodeSafety('export default { render() { fetch("http://evil"); } };'), /安全沙箱拦截/);
  assert.throws(() => validateSceneCodeSafety('export default { render() { ({}).constructor.constructor("return 1")(); } };'), /安全沙箱拦截/);
});

test('anti-cheat ctx.fillText proxy catches safe-area overflow without manual texts()', async () => {
  const cheatingScene = `
    export default {
      render(ctx, t, duration, lib) {
        lib.drawGradientSky(ctx, ['#0F172A', '#1E293B']);
        ctx.fillStyle = '#FFFFFF';
        ctx.font = '700 48px sans-serif';
        ctx.fillText('偷偷画在安全区最顶端的字', 10 + t * 50, 20);
      }
    };
  `;
  const res = await runSandboxJob({ mode: 'qc', code: cheatingScene, duration: 3.0 });
  assert.equal(res.qcReport.passed, false);
  assert.ok(res.qcReport.issues.some((i) => i.code === 'SAFE_AREA_OVERFLOW'));
});

test('freeze-frame detection catches static scenes', async () => {
  const staticScene = `
    export default {
      render(ctx, t, duration, lib) {
        lib.drawGradientSky(ctx, ['#0F172A', '#1E293B']);
        const safe = lib.safeRect();
        lib.drawWrappedText(ctx, '完全静止的画面', safe.x, safe.y + 100, safe.w, { fontSize: 54 });
      }
    };
  `;
  const res = await runSandboxJob({ mode: 'qc', code: staticScene, duration: 3.0 });
  assert.equal(res.qcReport.passed, false);
  assert.ok(res.qcReport.issues.some((i) => i.code === 'FREEZE_FRAME'));
});

test('full QC + contact sheet + real Skia->FFmpeg MP4 render (30fps preview & 60fps production)', async () => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'ordo-skia-test-'));
  try {
    const previewMp4 = path.join(tmpDir, 'preview_30.mp4');
    const prodMp4 = path.join(tmpDir, 'prod_60.mp4');

    const qcRes = await runSandboxJob({
      mode: 'qc_and_preview',
      code: GOOD_SCENE_CODE,
      duration: 2.0,
      bpm: 120,
      beatOffsetMs: 0,
      outputDir: tmpDir,
      previewOutputPath: previewMp4,
      previewFps: 30,
    });
    assert.equal(qcRes.ok, true);
    assert.equal(qcRes.qcReport.passed, true, JSON.stringify(qcRes.qcReport.issues));
    assert.equal(qcRes.keyframes.length, 3);
    assert.ok(fs.existsSync(qcRes.contactSheetPath));
    assert.ok(fs.existsSync(previewMp4) && fs.statSync(previewMp4).size > 5000);

    const prodRes = await runSandboxJob({
      mode: 'render',
      code: GOOD_SCENE_CODE,
      duration: 1.5,
      fps: 60,
      reserveSubtitleBand: true,
      burnSubtitles: true,
      audioWords: [
        { offsetMs: 0, durationMs: 600, text: '原生 Skia' },
        { offsetMs: 620, durationMs: 700, text: '直推 FFmpeg' },
      ],
      outputPath: prodMp4,
    });
    assert.equal(prodRes.ok, true);
    assert.equal(prodRes.totalFrames, 90);
    assert.ok(fs.existsSync(prodMp4) && fs.statSync(prodMp4).size > 5000);
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});

test('#Web知识大赏 stage chrome + diagram primitives pass QC cleanly across themes (0-token switch)', async () => {
  const diagramScene = `
    export default {
      render(ctx, t, duration, lib, beats = [], style = lib.style) {
        const hero = lib.drawStageChrome(ctx, {
          t, duration, sceneIndex: 1, totalScenes: 4,
          stepTag: 'COMPARE', title: '结构化视觉组件测试',
          caption: '用 15 行代码完成高质感动态图解', style
        });
        lib.drawComparePanel(ctx, hero, {
          leftTitle: '旧方案', leftBody: '堆砌纯文字',
          rightTitle: '新方案', rightBody: '动态图解 + 节拍',
          progress: lib.seg(t, 0.1, 0.7), style
        });
        lib.finishStage(ctx, t, style, 2026);
      },
      sfxEvents() { return [{ at: 0, type: 'whoosh', gain: 0.4 }]; }
    };
  `;
  const lightRes = await runSandboxJob({
    mode: 'qc',
    code: diagramScene,
    duration: 3.0,
    styleMeta: { bgStops: ['#FBF8F1', '#F4EDE0', '#EFE6D5'], textPrimary: '#1C1917', accent: '#DC2626' },
  });
  assert.equal(lightRes.ok, true);
  assert.equal(lightRes.qcReport.passed, true, JSON.stringify(lightRes.qcReport.issues));

  const darkRes = await runSandboxJob({
    mode: 'qc',
    code: diagramScene,
    duration: 3.0,
    styleMeta: { bgStops: ['#0B1221', '#162238', '#090E1A'], textPrimary: '#F8FAFC', accent: '#F59E0B' },
  });
  assert.equal(darkRes.ok, true);
  assert.equal(darkRes.qcReport.passed, true, JSON.stringify(darkRes.qcReport.issues));
});

test('drawWrappedText object-overload, pixel contrast check, and director camera primitives work cleanly', async () => {
  // 1. White text on warm cream background must be caught by LOW_TEXT_CONTRAST
  const lowContrastScene = `
    export default {
      render(ctx, t, duration, lib, beats, style) {
        lib.drawBackdrop(ctx, t, style);
        const safe = lib.safeRect();
        lib.drawWrappedText(ctx, '隐身白字测试', safe.x + t * 10, safe.y + 300, { maxWidth: 400, fontSize: 48, color: '#F8FAFC' });
      }
    };
  `;
  const badRes = await runSandboxJob({
    mode: 'qc',
    code: lowContrastScene,
    duration: 2.0,
    styleMeta: { bgStops: ['#FBF8F1', '#F4EDE0', '#EFE6D5'], textPrimary: '#1C1917', accent: '#DC2626' },
  });
  assert.equal(badRes.qcReport.passed, false);
  assert.ok(badRes.qcReport.issues.some((i) => i.code === 'LOW_TEXT_CONTRAST'));

  // 2. Director kinetic headline + virtual camera + cinema caption passes cleanly
  const directorScene = `
    export default {
      render(ctx, t, duration, lib, beats, style) {
        lib.drawBackdrop(ctx, t, style);
        lib.withCamera(ctx, { zoom: 1 + t * 0.025, panY: -t * 4 }, () => {
          lib.drawKineticHeadline(ctx, { eyebrow: 'OPENING HOOK', headline: '电影级导演镜头系统', subline: '告别千篇一律 PPT 卡片', t, duration, style });
        });
        lib.drawCinemaCaption(ctx, '虚拟摄像机推镜 + 聚光灯层次', t, duration, style);
        lib.finishStage(ctx, t, style, 2026);
      }
    };
  `;
  const goodRes = await runSandboxJob({
    mode: 'qc',
    code: directorScene,
    duration: 2.5,
    styleMeta: { bgStops: ['#0B1221', '#162238', '#090E1A'], textPrimary: '#F8FAFC', accent: '#F59E0B' },
  });
  assert.equal(goodRes.qcReport.passed, true, JSON.stringify(goodRes.qcReport.issues));

  // 3. Bare global clamp01 / smoothstep / easeOutCubic + Fable 3-layer parallax stage + silhouette figure
  const fableScene = `
    export default {
      render(ctx, t, duration, lib, beats, style) {
        const p = easeOutCubic(clamp01(t / duration));
        const stage = lib.drawParallaxStage(ctx, t, duration, { mode: 'fable', style });
        lib.withCamera(ctx, { zoom: 1 + smoothstep(0, 1, p) * 0.04 }, () => {
          lib.drawSilhouetteFigure(ctx, stage.cx - 120 + p * 180, stage.groundY, 1.35, { pose: 'walk', color: style.ink, accent: style.accent, t });
          lib.drawPoly(ctx, [[stage.cx + 80, stage.groundY - 260], [stage.cx + 280, stage.groundY - 260], [stage.cx + 280, stage.groundY], [stage.cx + 80, stage.groundY]], { fill: style.surface, stroke: style.stroke, lineWidth: 4 });
        });
        lib.drawCinemaCaption(ctx, '远中近三层视差舞台，让概念像电影一样演出来', t, duration, style);
        lib.finishStage(ctx, t, style, 2026);
      }
    };
  `;
  const fableRes = await runSandboxJob({
    mode: 'qc',
    code: fableScene,
    duration: 2.5,
    styleMeta: { bgStops: ['#FBF8F1', '#F4EDE0', '#EFE6D5'], textPrimary: '#1C1917', accent: '#DC2626' },
  });
  assert.equal(fableRes.qcReport.passed, true, JSON.stringify(fableRes.qcReport.issues));
});
