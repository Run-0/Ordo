import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import ffmpegStatic from 'ffmpeg-static';

import { createLib, buildBeats, spring, mulberry32 } from '../core/lib.js';
import { ensureCjkFontFallback } from '../core/ctx_proxy.js';
import { ensureFontsRegistered } from '../core/fonts.mjs';
import { compileSceneInSandbox, runSandboxJob, validateSceneCodeSafety } from '../core/sandbox_runner.mjs';
import { isHtmlSceneCode, validateHtmlSceneSafety } from '../core/html_runner.mjs';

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
      width: 1080,
      height: 1920,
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
      width: 1080,
      height: 1920,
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
    width: 1080,
    height: 1920,
    duration: 3.0,
    styleMeta: { bgStops: ['#FBF8F1', '#F4EDE0', '#EFE6D5'], textPrimary: '#1C1917', accent: '#DC2626' },
  });
  assert.equal(lightRes.ok, true);
  assert.equal(lightRes.qcReport.passed, true, JSON.stringify(lightRes.qcReport.issues));

  const darkRes = await runSandboxJob({
    mode: 'qc',
    code: diagramScene,
    width: 1080,
    height: 1920,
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
    width: 1080,
    height: 1920,
    duration: 2.5,
    styleMeta: { bgStops: ['#FBF8F1', '#F4EDE0', '#EFE6D5'], textPrimary: '#1C1917', accent: '#DC2626' },
  });
  assert.equal(fableRes.qcReport.passed, true, JSON.stringify(fableRes.qcReport.issues));
});

test('V3 16:9 pure-caption cinema mode: dual 3x2 contact sheets, drawPathProgress/drawRadialGlow, and hard QC gates', async () => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'ordo-v3-cinema-'));
  try {
    const cinemaSubtitles = [
      { startSec: 0.2, endSec: 2.0, text: '抛一枚硬币，谁也猜不到结果。', mode: 'center_blank', drawMode: 'blank' },
      { startSec: 2.4, endSec: 5.5, text: '每一次碰撞，都像一次纯粹的运气。', mode: 'bottom', drawMode: 'concrete_action' },
    ];
    const cinemaScene = `
      const SUBTITLES = ${JSON.stringify(cinemaSubtitles)};
      export default {
        render(ctx, t, duration, lib, beats = [], style = lib.style) {
          lib.drawGradientSky(ctx, ['#080E1A', '#111C30', '#060A13'], 180);
          const zoom = lerp(1.9, 1.0, easeOutCubic(seg(t, 2.2, 5.2)));
          if (t >= 2.0) {
            lib.withCamera(ctx, { zoom, pivotX: lib.W * 0.5, pivotY: lib.H * 0.42 }, () => {
              // Wide concrete Galton peg array inside 0%-78% stage
              lib.drawRadialGlow(ctx, lib.W * 0.5, lib.H * 0.42, 340, style.accent, 0.28);
              ctx.strokeStyle = '#94A3B8';
              ctx.lineWidth = 4;
              for (let row = 0; row < 5; row++) {
                const count = row + 4;
                for (let c = 0; c < count; c++) {
                  const px = lib.W * 0.5 + (c - (count - 1) / 2) * 140;
                  const py = 180 + row * 115;
                  ctx.fillStyle = '#CBD5E1';
                  ctx.beginPath();
                  ctx.arc(px, py, 10, 0, Math.PI * 2);
                  ctx.fill();
                }
              }
              const curvePts = [];
              for (let i = 0; i <= 32; i++) {
                const u = i / 32;
                const x = lerp(lib.W * 0.16, lib.W * 0.84, u);
                const z = (u - 0.5) * 4.2;
                const y = 720 - Math.exp(-0.5 * z * z) * 420;
                curvePts.push([x, y]);
              }
              lib.drawPathProgress(ctx, curvePts, seg(t, 2.5, 5.5), { stroke: style.accent, lineWidth: 6 });
            });
          }
          lib.drawCinemaSubtitle(ctx, SUBTITLES, t, style);
        },
        sfxEvents() {
          return [
            { at: 2.6, type: 'click', gain: 0.5 },
            { at: 4.0, type: 'reveal', gain: 0.45 },
          ];
        }
      };
    `;

    const previewMp4 = path.join(tmpDir, 'v3_16x9_preview.mp4');
    const res = await runSandboxJob({
      mode: 'qc_and_preview',
      code: cinemaScene,
      width: 1920,
      height: 1080,
      duration: 6.0,
      sampleTimes: [1.0, 2.8, 3.6, 4.3, 5.0, 5.6],
      subtitles: cinemaSubtitles,
      outputDir: tmpDir,
      previewOutputPath: previewMp4,
      styleMeta: { bgStops: ['#080E1A', '#111C30', '#060A13'], textPrimary: '#F8FAFC', accent: '#F59E0B' },
    });
    assert.equal(res.ok, true);
    assert.equal(res.qcReport.passed, true, JSON.stringify(res.qcReport.issues));
    assert.equal(res.keyframes.length, 6);
    assert.ok(fs.existsSync(res.contactSheetPath));
    assert.ok(fs.existsSync(res.blindContactSheetPath));
    assert.ok(fs.existsSync(previewMp4) && fs.statSync(previewMp4).size > 5000);
    assert.equal(res.previewClip.width, 960);
    assert.equal(res.previewClip.height, 540);

    // 1. Subtitle band pollution gate must block objects drawn in 82%-96% band
    const pollutedScene = `
      export default {
        render(ctx, t, duration, lib) {
          lib.drawGradientSky(ctx, ['#080E1A', '#111C30'], 180);
          ctx.fillStyle = '#F59E0B';
          ctx.fillRect(200 + t * 20, 880, 1400, 140);
        }
      };
    `;
    const pollRes = await runSandboxJob({
      mode: 'qc',
      code: pollutedScene,
      width: 1920,
      height: 1080,
      duration: 4.0,
    });
    assert.equal(pollRes.qcReport.passed, false);
    assert.ok(pollRes.qcReport.issues.some((i) => i.code === 'SUBTITLE_BAND_POLLUTION'));

    // 2. Hero scale too small gate must block tiny <25% width props
    const tinyScene = `
      export default {
        render(ctx, t, duration, lib) {
          lib.drawGradientSky(ctx, ['#080E1A', '#111C30'], 180);
          ctx.fillStyle = '#F59E0B';
          ctx.beginPath();
          ctx.arc(960 + t * 20, 420, 40, 0, Math.PI * 2);
          ctx.fill();
        }
      };
    `;
    const tinyRes = await runSandboxJob({
      mode: 'qc',
      code: tinyScene,
      width: 1920,
      height: 1080,
      duration: 4.0,
    });
    assert.equal(tinyRes.qcReport.passed, false);
    assert.ok(tinyRes.qcReport.issues.some((i) => i.code === 'HERO_SCALE_TOO_SMALL'));
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});

test('Batch 2 fixes: comment-safe sandbox, runtime subtitle override, no double fade, fillText contrast & bottom-edge pollution', async () => {
  // 1. Comments mentioning forbidden words must not trigger false-positive sandbox rejections
  assert.doesNotThrow(() => validateSceneCodeSafety(`
    // window glow and global grid with process particles
    /* import hint: require nothing */
    export default {
      render(ctx, t, duration, lib) {
        const msg = 'export default is fine inside string';
        lib.drawGradientSky(ctx, ['#080E1A', '#111C30']);
      }
    };
  `));

  // 2. Sandbox exposes safe typed arrays/Error/RegExp/Path2D and removes lib.applySegmentFade
  const checkLibScene = `
    export default {
      render(ctx, t, duration, lib) {
        if (typeof lib.applySegmentFade === 'function') throw new Error('applySegmentFade must not be exposed');
        const _arr = new Uint8ClampedArray(4);
        const _re = new RegExp('ok');
        const _e = new Error('test');
        lib.drawGradientSky(ctx, ['#080E1A', '#111C30'], 180);
        ctx.fillStyle = '#F59E0B';
        ctx.fillRect(300 + t * 40, 220, 1200, 420);
        const _subCheck = lib.drawCinemaSubtitle;
        _subCheck(ctx, [{ startSec: 0, endSec: 5, text: '原始写死字幕', mode: 'bottom' }], t, lib.style);
      }
    };
  `;
  const overrideRes = await runSandboxJob({
    mode: 'qc',
    code: checkLibScene,
    width: 1920,
    height: 1080,
    duration: 4.0,
    subtitles: [{ startSec: 0, endSec: 5, text: '用户修改后的运行时字幕文案', mode: 'bottom' }],
  });
  assert.equal(overrideRes.ok, true);
  assert.equal(overrideRes.qcReport.passed, true, JSON.stringify(overrideRes.qcReport.issues));
  assert.ok(overrideRes.qcReport.freezeDiffs.diff02_08 > 0.0025);

  // 3. ctx.fillText low-contrast check restored via ctx_proxy color capture
  const rawLowContrast = `
    export default {
      render(ctx, t, duration, lib) {
        lib.drawGradientSky(ctx, ['#FBF8F1', '#F4EDE0'], 180);
        ctx.fillStyle = '#FFFFFF';
        ctx.font = '700 48px sans-serif';
        ctx.fillText('白底白字原生绘制', 320 + t * 20, 420);
      }
    };
  `;
  const contrastRes = await runSandboxJob({
    mode: 'qc',
    code: rawLowContrast,
    width: 1920,
    height: 1080,
    duration: 3.0,
  });
  assert.ok(contrastRes.qcReport.issues.some((i) => i.code === 'LOW_TEXT_CONTRAST'));

  // 4. Solid block extending all the way to y=100% (1080) MUST still be caught by SUBTITLE_BAND_POLLUTION
  const fullBottomBlock = `
    export default {
      render(ctx, t, duration, lib) {
        lib.drawGradientSky(ctx, ['#080E1A', '#111C30'], 180);
        ctx.fillStyle = '#F59E0B';
        ctx.fillRect(200 + t * 20, 880, 1400, 200);
      }
    };
  `;
  const blockRes = await runSandboxJob({
    mode: 'qc',
    code: fullBottomBlock,
    width: 1920,
    height: 1080,
    duration: 4.0,
  });
  assert.ok(blockRes.qcReport.issues.some((i) => i.code === 'SUBTITLE_BAND_POLLUTION'));

  // 5. Smooth vertical gradient + vignette must NOT false-positive SUBTITLE_BAND_POLLUTION
  const smoothBg = `
    export default {
      render(ctx, t, duration, lib) {
        lib.drawGradientSky(ctx, ['#0B1221', '#162238', '#090E1A'], 180);
        ctx.fillStyle = '#F59E0B';
        ctx.fillRect(420 + t * 20, 220, 1080, 380);
        lib.drawVignette(ctx, 0.35);
      }
    };
  `;
  const smoothRes = await runSandboxJob({
    mode: 'qc',
    code: smoothBg,
    width: 1920,
    height: 1080,
    duration: 4.0,
  });
  assert.ok(!smoothRes.qcReport.issues.some((i) => i.code === 'SUBTITLE_BAND_POLLUTION'));

  // 6. Tiered QC: mild close-up edge brush (<=30% of subtitle band) warns instead of failing,
  // and soft theme-matched bottom subtitle scrim protects legibility + VLM anchor sheet is generated cleanly.
  const tmpTierDir = fs.mkdtempSync(path.join(os.tmpdir(), 'ordo-tier-qc-'));
  try {
    const edgeBrushScene = `
      export default {
        render(ctx, t, duration, lib, beats, style) {
          lib.drawGradientSky(ctx, ['#FBF8F1', '#F4EDE0', '#EFE6D5'], 180);
          ctx.fillStyle = '#B53A2A';
          // Main hero occupies 46% width in upper stage; bottom edge brushes 18% of subtitle band (y=885..955)
          ctx.fillRect(520 + t * 15, 220, 880, 735);
          lib.drawCinemaSubtitle(ctx, null, t, style);
        }
      };
    `;
    const brushRes = await runSandboxJob({
      mode: 'qc',
      code: edgeBrushScene,
      width: 1920,
      height: 1080,
      duration: 4.0,
      styleMeta: { palette: { bg: ['#FBF8F1', '#F4EDE0', '#EFE6D5'], ink: '#1C1917', accent: '#DC2626' } },
      subtitles: [{ startSec: 0, endSec: 5, text: '柔雾护底测试字幕', mode: 'bottom' }],
      outputDir: tmpTierDir,
    });
    assert.equal(brushRes.ok, true);
    assert.equal(brushRes.qcReport.passed, true, JSON.stringify(brushRes.qcReport.issues));
    assert.ok(!brushRes.qcReport.issues.some((i) => i.code === 'SUBTITLE_BAND_POLLUTION'));
    assert.ok(brushRes.qcReport.warnings.some((w) => w.code === 'SUBTITLE_BAND_EDGE_BRUSH'));
    assert.ok(brushRes.blindContactSheetPath && fs.existsSync(brushRes.blindContactSheetPath));
    assert.ok(brushRes.vlmAnchorSheetPath && fs.existsSync(brushRes.vlmAnchorSheetPath));
    assert.ok(brushRes.vlmAnchorSheetPath.endsWith('vlm_anchor_sheet.jpg'));
    // Clean blind sheet is PNG while VLM anchor sheet is JPEG (compact base64 < 400KB)
    const cleanBytes = fs.readFileSync(brushRes.blindContactSheetPath);
    const anchorBytes = fs.readFileSync(brushRes.vlmAnchorSheetPath);
    assert.notEqual(Buffer.compare(cleanBytes, anchorBytes), 0);
    assert.equal(anchorBytes[0], 0xff);
    assert.equal(anchorBytes[1], 0xd8);
    assert.ok(anchorBytes.toString('base64').length < 400_000, `JPEG base64 too large: ${anchorBytes.toString('base64').length}`);

    // Annotate-sheet mode supports .jpg output directly without modifying source PNG
    const annotatedOut = path.join(tmpTierDir, 'annotated_copy.jpg');
    const annRes = await runSandboxJob({
      mode: 'annotate_sheet',
      inputPath: brushRes.blindContactSheetPath,
      outputPath: annotatedOut,
    });
    assert.equal(annRes.ok, true);
    assert.ok(fs.existsSync(annotatedOut));
    const annBytes = fs.readFileSync(annotatedOut);
    assert.equal(annBytes[0], 0xff);
    assert.equal(annBytes[1], 0xd8);
    assert.ok(annBytes.toString('base64').length < 400_000);

    // 7. Prop-internal decorative short text (e.g. microwave LCD "0:00") zoomed offscreen or inside dark bezel
    // must NOT trigger false-positive SAFE_AREA_OVERFLOW or LOW_TEXT_CONTRAST
    const microwaveLcdScene = `
      export default {
        render(ctx, t, duration, lib, beats, style) {
          lib.drawGradientSky(ctx, ['#FBF8F1', '#F4EDE0', '#EFE6D5'], 180);
          const zoom = 1 + (t / duration) * 1.6;
          lib.withCamera(ctx, { zoom, pivotX: 960, pivotY: 420 }, () => {
            ctx.fillStyle = '#D9CBB8';
            ctx.fillRect(460, 220, 1000, 420);
            ctx.fillStyle = '#1E293B';
            ctx.fillRect(1340, 248, 86, 36);
            ctx.fillStyle = '#22C55E';
            ctx.font = '700 22px monospace';
            ctx.fillText('0:00', 1356, 274);
          });
          lib.drawCinemaSubtitle(ctx, null, t, style);
        }
      };
    `;
    const lcdRes = await runSandboxJob({
      mode: 'qc',
      code: microwaveLcdScene,
      width: 1920,
      height: 1080,
      duration: 4.0,
      styleMeta: { palette: { bg: ['#FBF8F1', '#F4EDE0', '#EFE6D5'], ink: '#1C1917', accent: '#DC2626' } },
      subtitles: [{ startSec: 0, endSec: 5, text: '微波炉数字计时器测试', mode: 'bottom' }],
    });
    assert.equal(lcdRes.ok, true);
    assert.ok(!lcdRes.qcReport.issues.some((i) => i.code === 'SAFE_AREA_OVERFLOW'), JSON.stringify(lcdRes.qcReport.issues));
    assert.ok(!lcdRes.qcReport.issues.some((i) => i.code === 'LOW_TEXT_CONTRAST'), JSON.stringify(lcdRes.qcReport.issues));
  } finally {
    fs.rmSync(tmpTierDir, { recursive: true, force: true });
  }
});

test('compileSceneInSandbox injects top-level lib (W/H/mulberry32) and bare mulberry32', async () => {
  const topLevelLibScene = `
    const rng = lib.mulberry32(42);
    const bareRng = mulberry32(42);
    const cx = lib.W * 0.5;
    const cy = lib.H * 0.5;
    const first = rng();
    const firstBare = bareRng();
    const pts = Array.from({ length: 6 }, (_, i) => ({
      x: cx + (rng() - 0.5) * 400,
      y: cy - 120 + (i - 2.5) * 50,
    }));
    export default {
      render(ctx, t, duration, lib) {
        lib.drawGradientSky(ctx, ['#0B1221', '#162238'], 180);
        ctx.fillStyle = '#F59E0B';
        ctx.fillRect(cx - 240 + t * 40, cy - 180, 480, 220);
        for (const p of pts) {
          ctx.beginPath();
          ctx.arc(p.x + t * 15, p.y, 12, 0, Math.PI * 2);
          ctx.fill();
        }
      },
      sfxEvents() {
        return first === firstBare ? [{ at: 0.1, type: 'click', gain: 0.4 }] : [];
      }
    };
  `;

  const compiled = compileSceneInSandbox(topLevelLibScene, { width: 1080, height: 1920 });
  assert.equal(typeof compiled.render, 'function');
  assert.equal(compiled.sfxEvents().length, 1);

  const qcRes = await runSandboxJob({
    mode: 'qc',
    code: topLevelLibScene,
    width: 1920,
    height: 1080,
    duration: 3.0,
  });
  assert.equal(qcRes.ok, true);
  assert.equal(qcRes.sfxEvents.length, 1);
  assert.equal(qcRes.qcReport.passed, true, JSON.stringify(qcRes.qcReport.issues));
});

test('preview downsampling preserves bottom-right quadrant when scene calls ctx.setTransform(1,0,0,1,0,0)', async () => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'ordo-downsample-test-'));
  try {
    const previewMp4 = path.join(tmpDir, 'preview_half.mp4');
    const resetTransformScene = `
      export default {
        render(ctx, t, duration, lib) {
          // Intentionally reset transform and verify canvas reports logical 1920x1080
          ctx.setTransform(1, 0, 0, 1, 0, 0);
          const bg = ctx.canvas.width === 1920 && ctx.canvas.height === 1080 ? '#0B1221' : '#0000FF';
          ctx.fillStyle = bg;
          ctx.fillRect(0, 0, lib.W, lib.H);
          // Bright amber-orange marker in bottom-right quadrant (outside top-left 960x540)
          ctx.fillStyle = '#FF5500';
          ctx.fillRect(1500, 800, 300, 200);
          // Moving bar for deterministic motion
          ctx.fillStyle = '#38BDF8';
          ctx.fillRect(100 + t * 200, 120, 200, 60);
        }
      };
    `;
    const res = await runSandboxJob({
      mode: 'qc_and_preview',
      code: resetTransformScene,
      width: 1920,
      height: 1080,
      duration: 1.0,
      segmentFadeSec: 0,
      previewOutputPath: previewMp4,
      previewFps: 10,
      forcePreview: true,
    });
    assert.equal(res.previewClip.width, 960);
    assert.equal(res.previewClip.height, 540);
    assert.ok(fs.existsSync(previewMp4));

    const ffBin = (process.env.FFMPEG_BIN || ffmpegStatic || 'ffmpeg');
    const decoded = spawnSync(
      ffBin,
      ['-i', previewMp4, '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'rgba', '-'],
      { maxBuffer: 8 * 1024 * 1024 }
    );
    assert.equal(decoded.status, 0, String(decoded.stderr || ''));
    const raw = decoded.stdout;
    assert.equal(raw.length, 960 * 540 * 4);
    // Center of downsampled (1500..1800, 800..1000) -> (825, 450)
    const off = (450 * 960 + 825) * 4;
    const [r, g, b] = [raw[off], raw[off + 1], raw[off + 2]];
    assert.ok(r > 200 && g > 50 && g < 130 && b < 40, `expected bright orange at (825,450), got rgb(${r},${g},${b})`);
    // Background pixel at (100, 300) should be dark navy (not pure blue from wrong canvas.width)
    const bgOff = (300 * 960 + 100) * 4;
    assert.ok(raw[bgOff + 2] < 80, `expected dark navy bg confirming logical 1920x1080 canvas, got rgb(${raw[bgOff]},${raw[bgOff + 1]},${raw[bgOff + 2]})`);
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});

test('preview-only mode renders 0.5x MP4 without QC loop, lib.createCanvas caches offscreen, and SLOW_FRAME_PERF catches slow render', async () => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'ordo-perf-preview-test-'));
  try {
    // 1. Top-level lib.createCanvas offscreen cache + preview-only mode
    const previewMp4 = path.join(tmpDir, 'preview_only.mp4');
    const cachedScene = `
      const bg = lib.createCanvas(lib.W, lib.H);
      const bctx = bg.getContext('2d');
      bctx.fillStyle = '#111827';
      bctx.fillRect(0, 0, lib.W, lib.H);
      bctx.fillStyle = '#F59E0B';
      bctx.fillRect(400, 200, 900, 400);
      export default {
        render(ctx, t, duration, lib) {
          ctx.drawImage(bg, 0, 0);
          ctx.fillStyle = '#38BDF8';
          ctx.fillRect(200 + t * 300, 300, 220, 120);
        },
        sfxEvents() { return [{ at: 0.2, type: 'click', gain: 0.5 }]; }
      };
    `;
    const qcRes = await runSandboxJob({
      mode: 'qc',
      code: cachedScene,
      width: 1920,
      height: 1080,
      duration: 2.0,
    });
    assert.equal(qcRes.ok, true);
    assert.equal(qcRes.qcReport.passed, true, JSON.stringify(qcRes.qcReport.issues));
    assert.ok(qcRes.qcReport.perfMetrics && typeof qcRes.qcReport.perfMetrics.avgFrameMs === 'number');

    const prevRes = await runSandboxJob({
      mode: 'preview',
      code: cachedScene,
      width: 1920,
      height: 1080,
      duration: 1.0,
      previewFps: 15,
      previewOutputPath: previewMp4,
    });
    assert.equal(prevRes.ok, true);
    assert.equal(prevRes.mode, 'preview');
    assert.equal(prevRes.previewClip.width, 960);
    assert.equal(prevRes.previewClip.height, 540);
    assert.equal(prevRes.previewClip.fps, 15);
    assert.ok(fs.existsSync(previewMp4));

    // 2. SLOW_FRAME_PERF catches pathologically slow per-frame loop
    const slowScene = `
      export default {
        render(ctx, t, duration, lib) {
          ctx.fillStyle = '#0F172A';
          ctx.fillRect(0, 0, lib.W, lib.H);
          // Burn >200ms per frame with heavy shadows + CPU math
          let acc = 0;
          for (let k = 0; k < 4500000; k++) {
            acc += Math.sin(k * 0.001 + t);
          }
          for (let i = 0; i < 600; i++) {
            ctx.beginPath();
            ctx.arc(300 + ((i * 37 + t * 80) % 1300), 120 + ((i * 53) % 620), 22, 0, Math.PI * 2);
            ctx.shadowBlur = 24;
            ctx.shadowColor = '#F59E0B';
            ctx.fillStyle = '#F59E0B';
            ctx.fill();
          }
          ctx.shadowBlur = 0;
          if (acc < -1e12) ctx.fillRect(0, 0, 1, 1);
        }
      };
    `;
    const slowRes = await runSandboxJob({
      mode: 'qc',
      code: slowScene,
      width: 1920,
      height: 1080,
      duration: 24.0,
    });
    assert.equal(slowRes.ok, true);
    assert.equal(slowRes.qcReport.passed, false);
    assert.ok(
      slowRes.qcReport.issues.some((i) => i.code === 'SLOW_FRAME_PERF'),
      `expected SLOW_FRAME_PERF issue, got ${JSON.stringify(slowRes.qcReport)}`
    );
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});

test('Vector quality upgrade: lib.drawSvgLayers, lib.props injection, prop_sheet showcase, and HERO_OFF_CENTER/HERO_EDGE_CLIPPED gates', async () => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'ordo-props-'));
  try {
    const propLibraryCode = `
      export default {
        drawBowl(ctx, x, y, size, state = {}, style = lib.style) {
          lib.drawSvgLayers(ctx, [0, 0, 200, 140], [
            { d: 'M 20 50 Q 20 125 100 125 Q 180 125 180 50 Z', fill: '#F8F3E8', stroke: style.ink, lineWidth: 5 },
            { d: 'M 24 50 Q 100 32 176 50 Q 100 66 24 50 Z', fill: '#FFFDF8', stroke: style.ink, lineWidth: 4 },
            { d: 'M 60 48 L 140 48', stroke: style.accent, lineWidth: 6 },
          ], x, y, size, size * 0.7);
        },
        drawMagnet(ctx, x, y, size, state = {}, style = lib.style) {
          lib.drawSvgLayers(ctx, [0, 0, 120, 120], [
            { d: 'M 20 60 L 60 22 L 100 60 L 60 98 Z', fill: style.accent, stroke: style.ink, lineWidth: 4 },
            { circle: [60, 60, 14], fill: '#2563EB', stroke: style.ink, lineWidth: 3 },
          ], x, y, size, size);
        }
      };
    `;

    const propSheetPath = path.join(tmpDir, 'props_sheet.png');
    const sheetRes = await runSandboxJob({
      mode: 'prop_sheet',
      propLibraryCode,
      outputPath: propSheetPath,
      propLabels: { drawBowl: '白瓷米饭碗', drawMagnet: '双色小磁针' },
      styleMeta: { bgStops: ['#FBF8F1', '#F4EDE0', '#EFE6D5'], textPrimary: '#1C1917', accent: '#DC2626' },
    });
    assert.equal(sheetRes.ok, true);
    assert.equal(sheetRes.passed, true, JSON.stringify(sheetRes));
    assert.deepEqual(sheetRes.propNames, ['drawBowl', 'drawMagnet']);
    assert.ok(fs.existsSync(propSheetPath) && fs.statSync(propSheetPath).size > 2000);

    // Scene consuming injected lib.props renders cleanly & passes composition QC
    const propScene = `
      export default {
        render(ctx, t, duration, lib, beats, style) {
          lib.drawGradientSky(ctx, style.bgStops, 180);
          lib.props.drawBowl(ctx, 960, 440, 760, { progress: t / duration }, style);
          lib.props.drawMagnet(ctx, 960 + Math.sin(t * 3) * 140, 340, 160, { phase: t }, style);
        }
      };
    `;
    const sceneRes = await runSandboxJob({
      mode: 'qc',
      code: propScene,
      propLibraryCode,
      width: 1920,
      height: 1080,
      duration: 4.0,
      styleMeta: { bgStops: ['#FBF8F1', '#F4EDE0', '#EFE6D5'], textPrimary: '#1C1917', accent: '#DC2626' },
    });
    assert.equal(sceneRes.ok, true);
    assert.equal(sceneRes.qcReport.passed, true, JSON.stringify(sceneRes.qcReport.issues));

    // Crooked left-clipped + off-center microwave scenario must trigger HERO_EDGE_CLIPPED & HERO_OFF_CENTER
    const offCenterClipped = `
      export default {
        render(ctx, t, duration, lib, beats, style) {
          lib.drawGradientSky(ctx, ['#FBF8F1', '#F4EDE0'], 180);
          ctx.fillStyle = '#2B2623';
          ctx.fillRect(-120, 180 + Math.sin(t * 2) * 10, 820, 460);
        }
      };
    `;
    const badRes = await runSandboxJob({
      mode: 'qc',
      code: offCenterClipped,
      width: 1920,
      height: 1080,
      duration: 4.0,
    });
    assert.equal(badRes.qcReport.passed, false);
    assert.ok(badRes.qcReport.issues.some((i) => i.code === 'HERO_EDGE_CLIPPED'), JSON.stringify(badRes.qcReport.issues));
    // FIX-03: HERO_OFF_CENTER is now a non-blocking warning (aesthetic composition delegated to VLM)
    assert.ok(!badRes.qcReport.issues.some((i) => i.code === 'HERO_OFF_CENTER'), JSON.stringify(badRes.qcReport.issues));
    assert.ok(badRes.qcReport.warnings.some((w) => w.code === 'HERO_OFF_CENTER'), JSON.stringify(badRes.qcReport.warnings));

    // FIX-03: Asymmetric left-to-right composition with a broad radial glow must NOT hard-fail HERO_OFF_CENTER or HERO_EDGE_CLIPPED
    const asymmetricGlowScene = `
      export default {
        render(ctx, t, duration, lib, beats, style) {
          lib.drawGradientSky(ctx, ['#0F172A', '#1E293B'], 180);
          // Broad ambient radial glow sweeping across left-to-center
          const glow = ctx.createRadialGradient(480, 400, 40, 480, 400, 620);
          glow.addColorStop(0, 'rgba(251, 191, 36, 0.35)');
          glow.addColorStop(1, 'rgba(251, 191, 36, 0)');
          ctx.fillStyle = glow;
          ctx.fillRect(0, 0, 1920, 840);
          // Asymmetric left-side subject advancing gently rightward without clipping the canvas edge
          ctx.fillStyle = '#F59E0B';
          ctx.fillRect(260 + t * 25, 220, 520, 360);
        }
      };
    `;
    const asymRes = await runSandboxJob({
      mode: 'qc',
      code: asymmetricGlowScene,
      width: 1920,
      height: 1080,
      duration: 4.0,
    });
    assert.equal(asymRes.ok, true);
    assert.equal(asymRes.qcReport.passed, true, JSON.stringify(asymRes.qcReport.issues));
    assert.ok(!asymRes.qcReport.issues.some((i) => i.code === 'HERO_OFF_CENTER'));
    assert.ok(!asymRes.qcReport.issues.some((i) => i.code === 'HERO_EDGE_CLIPPED'));
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});

test('motion-graphics V4 primitives pass Skia readcheck on dark terminal and light paper themes', async () => {
  const seg1 = `
    const SUBS = [
      { startSec: 0.2, endSec: 2.8, text: '一杯卖 9.9 元的咖啡，到底能不能赚钱？', mode: 'center_blank', drawMode: 'blank' },
      { startSec: 3.2, endSec: 7.4, text: '先看单杯账本，光原料和杯材就接近五元。', mode: 'bottom', drawMode: 'metric_hero' },
      { startSec: 7.8, endSec: 12.0, text: '再摊上房租人工和营销，单杯净利薄如纸片。', mode: 'bottom', drawMode: 'cost_breakdown' }
    ];
    export default {
      render(ctx, t, duration, lib, beats = [], style = lib.style) {
        lib.drawGradientSky(ctx, style.bgStops, 180);
        lib.drawEditorialGrid(ctx, { spacing: 72, opacity: style.isLight ? 0.065 : 0.055, style });
        const a = lib.easeOutQuart(lib.seg(t, 3.0, 3.5));
        if (a > 0.01) {
          ctx.save(); ctx.globalAlpha = a;
          lib.drawSourceBadge(ctx, '行业测算示意', { x: 1790, y: 90, align: 'right', style });
          lib.drawBigMetric(ctx, 130, 140, 520, 276, { value: 9.9, prefix: '¥', decimals: 1, label: '单杯券后零售价', note: '锚点价格', icon: 'coffee', progress: lib.seg(t, 3.0, 5.2), style });
          lib.drawBigMetric(ctx, 700, 140, 520, 276, { value: 9.5, prefix: '¥', decimals: 1, label: '综合成本与费用', delta: '占售价 96%', deltaPositive: false, icon: 'coin', progress: lib.seg(t, 3.2, 5.6), style });
          lib.drawBigMetric(ctx, 1270, 140, 520, 276, { value: 0.4, prefix: '¥', decimals: 1, label: '单杯留存净利', delta: '净利率约 4%', deltaPositive: true, highlight: true, icon: 'trend_up', progress: lib.seg(t, 3.5, 6.0), style });
          lib.drawCostBreakdownBar(ctx, 130, 444, 1660, 368, [
            { label: '咖啡豆', value: 1.8 }, { label: '奶与糖浆', value: 2.1 }, { label: '杯材包装', value: 0.9 },
            { label: '房租人工', value: 3.5 }, { label: '营销拉新', value: 1.2 }, { label: '净利', value: 0.4, highlight: true }
          ], { title: '9.9 元单杯成本构成拆解（示意模型）', totalLabel: '合计 ¥9.9 / 杯', unit: '¥', progress: lib.seg(t, 3.8, 9.5), highlightLast: true, footnote: '注：仅用于商业模型演示，非特定品牌财报', style });
          ctx.restore();
        }
        lib.drawCinemaSubtitle(ctx, SUBS, t, style);
        lib.drawVignette(ctx, style.isLight ? 0.10 : 0.28);
      }
    };
  `;
  const darkRes = await runSandboxJob({
    mode: 'qc',
    code: seg1,
    width: 1920,
    height: 1080,
    duration: 14.0,
    sampleTimes: [1.2, 3.8, 5.8, 8.2, 10.6, 12.8],
    subtitles: [{ startSec: 0.2, endSec: 2.8, text: '一杯卖 9.9 元的咖啡，到底能不能赚钱？', mode: 'center_blank' }],
    styleMeta: { bgStops: ['#0B1221', '#162238', '#090E1A'], textPrimary: '#F8FAFC', textSecondary: '#94A3B8', accent: '#F59E0B' },
  });
  assert.equal(darkRes.ok, true);
  assert.equal(darkRes.qcReport.passed, true, JSON.stringify(darkRes.qcReport.issues));

  const lightRes = await runSandboxJob({
    mode: 'qc',
    code: seg1,
    width: 1920,
    height: 1080,
    duration: 14.0,
    sampleTimes: [1.2, 3.8, 5.8, 8.2, 10.6, 12.8],
    subtitles: [{ startSec: 0.2, endSec: 2.8, text: '一杯卖 9.9 元的咖啡，到底能不能赚钱？', mode: 'center_blank' }],
    styleMeta: { bgStops: ['#FBF8F1', '#F4EDE0', '#EFE6D5'], textPrimary: '#1C1917', textSecondary: '#57534E', accent: '#DC2626' },
  });
  assert.equal(lightRes.ok, true);
  assert.equal(lightRes.qcReport.passed, true, JSON.stringify(lightRes.qcReport.issues));
});

test('CJK font fallback, compact box-fit components (h=150 bar + h=96 metric), and overlap box coordinates', async () => {
  const fams = ensureFontsRegistered();
  assert.match(fams.mono, /Noto Sans SC/i, `mono font must fallback to Noto Sans SC: ${fams.mono}`);
  assert.match(ensureCjkFontFallback('600 26px ui-monospace, SFMono-Regular, Menlo, monospace'), /Noto Sans SC/i);

  // Exact regression from real user scene vsc_5be359698f71: compact bar (y=470,h=150) + compact metric (y=650,h=96)
  const compactRegression = `
    export default {
      render(ctx, t, duration, lib, beats = [], style = lib.style) {
        lib.drawGradientSky(ctx, style.bgStops, 180);
        lib.drawEditorialGrid(ctx, { spacing: 72, opacity: 0.055, style });
        lib.drawBigMetric(ctx, 560, 160, 800, 240, {
          value: 9.9, prefix: '¥', decimals: 1, label: '一杯咖啡的售价',
          note: '低价 ≠ 亏本卖', highlight: true, progress: lib.seg(t, 0, 2.5), style
        });
        lib.drawCostBreakdownBar(ctx, 300, 470, 1320, 150, [
          { label: '咖啡豆 ≈1.8元', value: 1.8 },
          { label: '牛奶 ≈1.2元', value: 1.2 },
          { label: '包材 ≈0.5元', value: 0.5 },
          { label: '毛利 ≈6.4元', value: 6.4, highlight: true }
        ], {
          title: '单杯成本瀑布拆解（行业测算示意）', totalLabel: '售价 ¥9.9', unit: '元',
          progress: lib.seg(t, 0.2, 3.0), highlightLast: true, footnote: '原料合计 ≈3.5元 · 仅占售价约35%', style
        });
        lib.drawBigMetric(ctx, 740, 650, 440, 96, {
          value: 65, suffix: '%', decimals: 0, label: '毛利率',
          delta: '+6.4元/杯', deltaPositive: true, highlight: true, progress: lib.seg(t, 0.5, 3.5), style
        });
        ctx.fillStyle = style.muted;
        ctx.font = '600 26px ui-monospace, SFMono-Regular, Menlo, monospace';
        ctx.textAlign = 'center';
        ctx.fillText('运营成本？房租 · 人工 · 折旧水电', 960, 430);
      }
    };
  `;
  const compactRes = await runSandboxJob({
    mode: 'qc',
    code: compactRegression,
    width: 1920,
    height: 1080,
    duration: 6.0,
    sampleTimes: [0.8, 1.8, 2.8, 3.8, 4.8, 5.5],
    styleMeta: { bgStops: ['#0B1221', '#162238', '#090E1A'], textPrimary: '#F8FAFC', textSecondary: '#94A3B8', accent: '#F59E0B' },
  });
  assert.equal(compactRes.ok, true);
  assert.equal(compactRes.qcReport.passed, true, JSON.stringify(compactRes.qcReport.issues));
  assert.ok(!compactRes.qcReport.issues.some((i) => i.code === 'TEXT_OVERLAP'));

  // Intentional overlap must include exact pixel boxes in message
  const overlapScene = `
    export default {
      render(ctx, t, duration, lib) {
        lib.drawGradientSky(ctx, ['#0B1221', '#162238'], 180);
        lib.drawWrappedText(ctx, '甲文字块', 500 + t * 5, 300, 300, { fontSize: 40, color: '#F8FAFC' });
        lib.drawWrappedText(ctx, '乙文字块', 520, 305, 300, { fontSize: 40, color: '#F59E0B' });
      }
    };
  `;
  const ovRes = await runSandboxJob({ mode: 'qc', code: overlapScene, width: 1920, height: 1080, duration: 4.0 });
  const ov = ovRes.qcReport.issues.find((i) => i.code === 'TEXT_OVERLAP');
  assert.ok(ov, 'Expected TEXT_OVERLAP issue');
  assert.match(ov.message, /box=\d+,\d+,\d+x\d+/);
  assert.equal(ov.boxes.length, 2);
});

test('HTML+CSS+SVG engine detection and offline security validator', () => {
  assert.equal(isHtmlSceneCode('<!doctype html><html><body>hi</body></html>'), true);
  assert.equal(isHtmlSceneCode('```html\n<div class="stage"></div>\n```'), true);
  assert.equal(isHtmlSceneCode('export default { render(ctx) {} };'), false);
  assert.throws(() => validateHtmlSceneSafety('<script src="https://evil.example/a.js"></script>'), /安全沙箱拦截/);
  assert.throws(() => validateHtmlSceneSafety('<script>fetch("https://evil.example")</script>'), /安全沙箱拦截/);
  assert.throws(() => validateHtmlSceneSafety('<iframe src="about:blank"></iframe>'), /安全沙箱拦截/);
});

test('HTML+CSS+SVG headless qc_and_preview renders cleanly and catches DOM overlap', async () => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'ordo-html-test-'));
  try {
    const goodHtml = `<!doctype html>
<html lang="zh-CN">
<head>
<style>
  body { background: var(--bg); color: var(--ink); font-family: var(--font-sans); }
  .stage { position: absolute; inset: 0; padding: 64px 88px 156px; display: flex; flex-direction: column; justify-content: center; gap: 28px; }
  .metric { font-family: var(--font-mono); font-size: 96px; font-weight: 800; color: var(--accent); }
  .title { font-size: 52px; font-weight: 800; }
  .bar { height: 24px; border-radius: 12px; background: var(--accent); width: 200px; }
  .sub-zone { position: absolute; left: 0; right: 0; bottom: 44px; display: flex; justify-content: center; }
  #sub { padding: 12px 28px; border-radius: 14px; background: var(--sub-bg); color: var(--sub-ink); font-size: 30px; }
</style>
</head>
<body>
  <div class="stage">
    <div id="metric" class="metric">0%</div>
    <div class="title">HTML + SVG 排版动效测试</div>
    <div id="bar" class="bar"></div>
  </div>
  <div class="sub-zone" data-ordo-subtitle="true"><div id="sub"></div></div>
  <script>
    OrdoMotion.registerSfx(() => [{ at: 0.4, type: 'click', gain: 0.4 }]);
    OrdoMotion.registerScene((t, dur) => {
      const p = OrdoMotion.easeOutCubic(OrdoMotion.seg(t, 0, dur));
      document.getElementById('metric').textContent = Math.round(p * 100) + '%';
      document.getElementById('bar').style.width = (180 + p * 900) + 'px';
      OrdoMotion.renderSubtitle('#sub', t);
    });
  </script>
</body>
</html>`;
    const previewMp4 = path.join(tmpDir, 'html_preview.mp4');
    const res = await runSandboxJob({
      mode: 'qc_and_preview',
      code: goodHtml,
      width: 1920,
      height: 1080,
      duration: 1.5,
      previewFps: 12,
      subtitles: [{ startSec: 0, endSec: 1.5, text: '测试无重叠字幕渲染' }],
      outputDir: tmpDir,
      previewOutputPath: previewMp4,
      styleMeta: { bgStops: ['#070D1B', '#0B1221'], accent: '#38BDF8', textPrimary: '#F8FAFC', textSecondary: '#B6C4D6' },
    });
    assert.equal(res.ok, true);
    assert.equal(res.engine, 'html-svg-cdp');
    assert.equal(res.qcReport.passed, true, JSON.stringify(res.qcReport.issues));
    assert.ok(fs.existsSync(res.contactSheetPath));
    assert.ok(fs.existsSync(previewMp4) && fs.statSync(previewMp4).size > 2000);
    assert.equal(res.previewClip.width, 1280);
    assert.equal(res.previewClip.height, 720);
    assert.equal(res.sfxEvents.length, 1);

    // Negative overlap check
    const overlapHtml = `<!doctype html><html><body>
      <div id="a" style="position:absolute;left:220px;top:220px;font-size:48px;color:#fff;">重叠标题甲</div>
      <div id="b" style="position:absolute;left:235px;top:225px;font-size:48px;color:#f59e0b;">重叠标题乙</div>
      <script>OrdoMotion.registerScene((t) => { document.getElementById('b').style.left = (235 + t * 4) + 'px'; });</script>
    </body></html>`;
    const ov = await runSandboxJob({
      mode: 'qc',
      code: overlapHtml,
      width: 1920,
      height: 1080,
      duration: 1.5,
    });
    assert.equal(ov.qcReport.passed, false);
    const issue = ov.qcReport.issues.find((i) => i.code === 'TEXT_OVERLAP');
    assert.ok(issue, JSON.stringify(ov.qcReport.issues));
    assert.equal(issue.boxes.length, 2);

    // Host subtitle layer: auto-renders seamlessly across gaps & tails without LLM subtitle markup,
    // suppresses legacy black-on-black #subtitlePill, catches CSS paren errors, and respects hideSubtitles.
    const noSubHtml = `<!doctype html><html><head><style>
      body { background: var(--bg); color: var(--ink); font-family: var(--font-sans); }
      .stage { position: absolute; inset: 0; padding: 64px 88px 156px; display: flex; flex-direction: column; justify-content: center; gap: 24px; }
      #subtitlePill { background: #111; color: #111; font-size: 40px; }
    </style></head><body>
      <div class="stage">
        <div id="m" style="font-size:64px;font-weight:800;">0%</div>
        <div id="bar" style="height:36px;border-radius:12px;background:var(--accent);width:200px;"></div>
      </div>
      <div class="subtitle-zone" data-ordo-subtitle="true"><div id="subtitlePill">旧版黑字黑底</div></div>
      <script>OrdoMotion.registerScene((t, dur) => {
        const p = Math.max(0, Math.min(1, t / dur));
        document.getElementById('m').textContent = Math.round(p * 100) + '%';
        document.getElementById('bar').style.width = (200 + p * 1200) + 'px';
      });</script>
    </body></html>`;
    const seamlessSubs = [
      { startSec: 0.0, endSec: 3.6, text: '第一句开头字幕' },
      { startSec: 3.6, endSec: 7.2, text: '第二句跨空档保留字幕' },
      { startSec: 9.4, endSec: 17.6, text: '末句延续到段尾字幕' },
    ];
    const hostRes = await runSandboxJob({
      mode: 'qc',
      code: noSubHtml,
      width: 1920,
      height: 1080,
      duration: 20.0,
      sampleTimes: [2.0, 5.9, 8.3, 12.0, 16.1, 18.8],
      subtitles: seamlessSubs,
      outputDir: tmpDir,
      styleMeta: { bgStops: ['#FBF8F1', '#F4EDE0'], accent: '#DC2626', textPrimary: '#1C1917', textSecondary: '#57534E' },
    });
    assert.equal(hostRes.qcReport.passed, true, JSON.stringify(hostRes.qcReport.issues));
    assert.ok(!hostRes.qcReport.issues.some((i) => i.code === 'SUBTITLE_MISSING'));

    // CSS syntax gate must catch unclosed var(...) like v1
    const brokenCssHtml = `<!doctype html><html><head><style>
      .metric{font-family:var(--font-mono,"JetBrains Mono",monospace;}
      .stage{position:absolute;inset:0;padding:64px 88px 156px;}
    </style></head><body>
      <div class="stage"><div id="m" style="font-size:64px;color:#fff;">0%</div></div>
      <script>OrdoMotion.registerScene((t, dur) => { document.getElementById('m').textContent = Math.round((t / dur) * 100) + '%'; });</script>
    </body></html>`;
    const cssRes = await runSandboxJob({
      mode: 'qc',
      code: brokenCssHtml,
      width: 1920,
      height: 1080,
      duration: 2.0,
      subtitles: [{ startSec: 0.0, endSec: 2.0, text: '仍应由宿主渲染' }],
    });
    assert.equal(cssRes.qcReport.passed, false);
    assert.ok(cssRes.qcReport.issues.some((i) => i.code === 'CSS_SYNTAX_ERROR'), JSON.stringify(cssRes.qcReport.issues));
    assert.ok(!cssRes.qcReport.issues.some((i) => i.code === 'SUBTITLE_MISSING'), JSON.stringify(cssRes.qcReport.issues));

    // hideSubtitles: true must pass QC cleanly without SUBTITLE_MISSING
    const hiddenRes = await runSandboxJob({
      mode: 'qc',
      code: noSubHtml,
      width: 1920,
      height: 1080,
      duration: 2.0,
      subtitles: [{ startSec: 0.0, endSec: 2.0, text: '应当被隐藏' }],
      hideSubtitles: true,
    });
    assert.equal(hiddenRes.qcReport.passed, true, JSON.stringify(hiddenRes.qcReport.issues));

    // Fragmented inline spans inside position:absolute bottom:24px container must merge into 1 plain-Chinese item
    // while giving LLM the exact selector & CSS root-cause fixHint
    const absVerdictHtml = `<!doctype html><html><head><style>
      .stage { position: absolute; inset: 0; padding: 56px 88px 148px; }
      .verdictBox { position: absolute; left: 0; right: 0; bottom: 24px; text-align: center; }
      .verdict { font-size: 36px; color: #fff; }
      .hl { color: #f59e0b; }
    </style></head><body>
      <div class="stage">
        <div id="bar" style="height:36px;background:#38bdf8;width:200px;"></div>
        <div id="verdictBox" class="verdictBox"><div class="verdict">三角定位，<span class="hl">缺数据可救</span>，<span class="hl">缺定位没救</span></div></div>
      </div>
      <script>OrdoMotion.registerScene((t, dur) => {
        document.getElementById('bar').style.width = (200 + (t / dur) * 900) + 'px';
      });</script>
    </body></html>`;
    const absRes = await runSandboxJob({
      mode: 'qc',
      code: absVerdictHtml,
      width: 1920,
      height: 1080,
      duration: 2.0,
      subtitles: [{ startSec: 0.0, endSec: 2.0, text: '底部字幕' }],
    });
    assert.equal(absRes.qcReport.passed, false);
    const subIssues = absRes.qcReport.issues.filter((i) => i.code === 'SUBTITLE_BAND_POLLUTION');
    assert.equal(subIssues.length, 1, JSON.stringify(subIssues));
    assert.ok(subIssues[0].userMessage.includes('位置偏低'), subIssues[0].userMessage);
    assert.ok(!subIssues[0].userMessage.includes('bottom='), subIssues[0].userMessage);
    assert.ok(!subIssues[0].userMessage.includes('box='), subIssues[0].userMessage);
    assert.ok(subIssues[0].fixHint.includes('#verdictBox') && subIssues[0].fixHint.includes('position:absolute'), subIssues[0].fixHint);
    assert.ok(subIssues[0].fixHint.includes('180px'), subIssues[0].fixHint);

    // Anti-hollow-card soft QC: 4 big empty bordered cards must trigger LAZY_CARD_LAYOUT warning without failing hard passed
    const hollowCardsHtml = `<!doctype html><html><head><style>
      .stage { position: absolute; inset: 0; padding: 56px 72px 156px; display: grid; grid-template-columns: repeat(4, 1fr); gap: 24px; }
      .card { border: 1px solid rgba(148,163,184,0.28); background: rgba(20,28,44,0.85); border-radius: 14px; padding: 24px; color: #f8fafc; }
      .bar { height: 22px; background: #10b981; margin-top: 12px; width: 40px; }
    </style></head><body>
      <div class="stage">
        <div class="card"><h3>01 前车轻刹</h3><p>扰动进入车流</p><div id="b1" class="bar"></div></div>
        <div class="card"><h3>02 延迟反应</h3><p>形成时间差</p><div id="b2" class="bar"></div></div>
        <div class="card"><h3>03 刹车波传播</h3><p>能量向后扩散</p><div id="b3" class="bar"></div></div>
        <div class="card"><h3>04 拥堵形成</h3><p>看不见的拥堵带</p><div id="b4" class="bar"></div></div>
      </div>
      <script>OrdoMotion.registerScene((t, dur) => {
        const w = (40 + (t / dur) * 280) + 'px';
        ['b1','b2','b3','b4'].forEach((id) => { document.getElementById(id).style.width = w; });
      });</script>
    </body></html>`;
    const hollowRes = await runSandboxJob({
      mode: 'qc',
      code: hollowCardsHtml,
      width: 1920,
      height: 1080,
      duration: 2.0,
      visualMode: 'simulation_stage',
      subtitles: [{ startSec: 0.0, endSec: 2.0, text: '后车反应慢半拍，刹车延迟 0.5 到 1 秒' }],
    });
    assert.equal(hollowRes.qcReport.passed, true, JSON.stringify(hollowRes.qcReport.issues));
    assert.ok(
      hollowRes.qcReport.warnings.some((w) => w.code === 'LAZY_CARD_LAYOUT'),
      JSON.stringify(hollowRes.qcReport.warnings),
    );

    // Non-card whiteboard_sketch using OrdoMotion.sketchLine / sketchCircle / sketchArrow / drawStroke / camera / highlightSweep
    const sketchHtml = `<!doctype html><html><head><style>
      body { background: var(--bg); color: var(--ink); }
      .stage { position: absolute; inset: 0; padding: 52px 84px 156px; }
    </style></head><body>
      <div class="stage">
        <svg id="board" viewBox="0 0 1752 872" style="width:100%;height:100%;">
          <g id="cam">
            <rect id="hl" x="40" y="30" width="420" height="48" fill="var(--accent)" opacity="0.25" />
            <text x="52" y="68" font-size="44" fill="var(--ink)">幽灵堵车传播机制</text>
            <path id="c1" fill="none" stroke="var(--ink)" stroke-width="4" />
            <path id="a1" fill="none" stroke="var(--accent)" stroke-width="4" />
            <path id="r1" fill="none" stroke="var(--ink)" stroke-width="4" />
          </g>
        </svg>
      </div>
      <script>
        document.getElementById('c1').setAttribute('d', OrdoMotion.sketchCircle(340, 420, 140, { seed: 7 }));
        document.getElementById('a1').setAttribute('d', OrdoMotion.sketchArrow(500, 420, 960, 420, { seed: 9 }).shaft);
        document.getElementById('r1').setAttribute('d', OrdoMotion.sketchRect(1000, 300, 360, 240, { seed: 13 }));
        OrdoMotion.registerScene((t, dur) => {
          const p = OrdoMotion.clamp01(t / dur);
          OrdoMotion.camera('#cam', { zoom: 1 + p * 0.05, x: -p * 18, y: 0 });
          OrdoMotion.highlightSweep('#hl', p);
          OrdoMotion.drawStroke('#c1', OrdoMotion.seg(p, 0, 0.4));
          OrdoMotion.drawStroke('#a1', OrdoMotion.seg(p, 0.3, 0.7));
          OrdoMotion.drawStroke('#r1', OrdoMotion.seg(p, 0.5, 1.0));
        });
      </script>
    </body></html>`;
    const sketchRes = await runSandboxJob({
      mode: 'qc',
      code: sketchHtml,
      width: 1920,
      height: 1080,
      duration: 2.0,
      visualMode: 'whiteboard_sketch',
      subtitles: [{ startSec: 0.0, endSec: 2.0, text: '手绘笔迹一步步展开传播机制' }],
    });
    assert.equal(sketchRes.qcReport.passed, true, JSON.stringify(sketchRes.qcReport.issues));
    assert.equal(sketchRes.qcReport.warnings.length, 0, JSON.stringify(sketchRes.qcReport.warnings));
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});
