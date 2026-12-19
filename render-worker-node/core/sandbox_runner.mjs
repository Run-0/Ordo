/**
 * Short-lived isolated child process for executing LLM-generated scene JS.
 *
 * Security layers:
 * 1. Static token scan rejects module imports, require, process, fs, net, eval, Function, constructor escapes.
 * 2. Executes inside a fresh `vm.createContext` with frozen minimal safe intrinsics and zero Node globals.
 * 3. Deterministic `Math.random` override inside the VM so no frame ever flickers.
 * 4. Process exits immediately after finishing a single scene, releasing all Skia memory.
 */

import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { createCanvas, Path2D } from '@napi-rs/canvas';
import ffmpegStatic from 'ffmpeg-static';

import {
  createLib,
  applySegmentFade,
  buildBeats,
  mulberry32,
  resolveStyleTokens,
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
} from './lib.js';
import { wrapContextForTextCapture, transformRect } from './ctx_proxy.js';
import { computeRgbaDiffRatio, evaluateReadcheck, buildContactSheetPng } from './readcheck.js';
import { ensureFontsRegistered } from './fonts.mjs';

const FORBIDDEN_PATTERNS = [
  { re: /\bimport\s*\(/, reason: '禁止动态 import()' },
  { re: /^\s*import\s+/m, reason: '禁止外部 ES import（请直接使用入参 lib）' },
  { re: /\brequire\s*\(/, reason: '禁止调用 require()' },
  { re: /\bprocess\b/, reason: '禁止访问 process 对象' },
  { re: /\bchild_process\b/, reason: '禁止访问 child_process' },
  { re: /\bglobalThis\b|\bglobal\b|\bwindow\b|\bdocument\b/, reason: '禁止访问全局宿主对象（window/document/globalThis）' },
  { re: /\bfetch\s*\(|\bXMLHttpRequest\b|\bWebSocket\b/, reason: '禁止网络请求' },
  { re: /\beval\s*\(|\bnew\s+Function\b/, reason: '禁止动态代码执行（eval / new Function）' },
  { re: /\b__proto__\b|\bconstructor\s*\.\s*constructor\b|\[\s*['"]constructor['"]\s*\]/, reason: '禁止原型链逃逸' },
  { re: /\bsetTimeout\b|\bsetInterval\b|\bsetImmediate\b/, reason: '禁止异步定时器（画面必须由纯函数 render(t) 决定）' },
];

export function stripJsComments(src) {
  const s = String(src || '');
  let out = '';
  let i = 0;
  while (i < s.length) {
    const ch = s[i];
    const next = s[i + 1];
    // Preserve single/double/template string literals (so URLs like https:// stay intact)
    if (ch === "'" || ch === '"' || ch === '`') {
      const quote = ch;
      out += ch;
      i++;
      while (i < s.length) {
        const c = s[i];
        out += c;
        if (c === '\\' && i + 1 < s.length) {
          out += s[i + 1];
          i += 2;
          continue;
        }
        i++;
        if (c === quote) break;
      }
      continue;
    }
    if (ch === '/' && next === '/') {
      i += 2;
      while (i < s.length && s[i] !== '\n') i++;
      continue;
    }
    if (ch === '/' && next === '*') {
      i += 2;
      while (i < s.length && !(s[i] === '*' && s[i + 1] === '/')) {
        if (s[i] === '\n') out += '\n';
        i++;
      }
      i += 2;
      continue;
    }
    out += ch;
    i++;
  }
  return out;
}

export function validateSceneCodeSafety(code) {
  const src = String(code || '');
  if (!src.trim()) {
    throw new Error('单幕代码不能为空。');
  }
  if (src.length > 48_000) {
    throw new Error('单幕代码超过 48KB 上限。');
  }
  const codeWithoutComments = stripJsComments(src);
  for (const rule of FORBIDDEN_PATTERNS) {
    if (rule.re.test(codeWithoutComments)) {
      throw new Error(`安全沙箱拦截：${rule.reason}`);
    }
  }
}

function normalizeSceneModuleSource(code) {
  let src = String(code || '').trim();
  // Strip optional markdown fences if caller forgot
  src = src.replace(/^```(?:js|javascript|mjs)?\s*/i, '').replace(/\s*```$/, '').trim();
  src = stripJsComments(src);
  // Rewrite `export default` into a return statement inside the isolated IIFE
  if (/\bexport\s+default\b/.test(src)) {
    src = src.replace(/\bexport\s+default\b/, 'const __ordo_scene__ =');
    return `${src}\n;return __ordo_scene__;`;
  }
  return `${src}\n;return (typeof scene !== 'undefined' ? scene : null);`;
}

export function compileSceneInSandbox(
  code,
  { width = 1920, height = 1080, reserveSubtitleBand = false, styleMeta = null } = {}
) {
  validateSceneCodeSafety(code);
  const body = normalizeSceneModuleSource(code);

  // Deterministic Math clone (prevents Math.random() flicker)
  const rng = mulberry32(20260418);
  const safeMath = Object.create(null);
  for (const key of Object.getOwnPropertyNames(Math)) {
    safeMath[key] = Math[key];
  }
  safeMath.random = () => rng();
  Object.freeze(safeMath);

  const sandbox = Object.create(null);
  sandbox.Math = safeMath;
  sandbox.Number = Number;
  sandbox.String = String;
  sandbox.Boolean = Boolean;
  sandbox.Array = Array;
  sandbox.Object = Object;
  sandbox.JSON = JSON;
  sandbox.Map = Map;
  sandbox.Set = Set;
  sandbox.Error = Error;
  sandbox.TypeError = TypeError;
  sandbox.RangeError = RangeError;
  sandbox.RegExp = RegExp;
  sandbox.Symbol = Symbol;
  sandbox.ArrayBuffer = ArrayBuffer;
  sandbox.DataView = DataView;
  sandbox.Float32Array = Float32Array;
  sandbox.Float64Array = Float64Array;
  sandbox.Uint8Array = Uint8Array;
  sandbox.Uint8ClampedArray = Uint8ClampedArray;
  sandbox.Int16Array = Int16Array;
  sandbox.Uint16Array = Uint16Array;
  sandbox.Int32Array = Int32Array;
  if (typeof Path2D === 'function') {
    sandbox.Path2D = Path2D;
  }
  sandbox.isNaN = Number.isNaN;
  sandbox.isFinite = Number.isFinite;
  sandbox.parseInt = Number.parseInt;
  sandbox.parseFloat = Number.parseFloat;
  sandbox.console = Object.freeze({ log() {}, warn() {}, error() {} });
  // Safe deterministic animation math & easing globals (prevents LLM `clamp01 is not a function` runtime errors)
  sandbox.clamp = clamp;
  sandbox.clamp01 = clamp01;
  sandbox.lerp = lerp;
  sandbox.invLerp = invLerp;
  sandbox.remap = remap;
  sandbox.smoothstep = smoothstep;
  sandbox.degToRad = degToRad;
  sandbox.radToDeg = radToDeg;
  sandbox.seg = seg;
  sandbox.easeInQuad = easeInQuad;
  sandbox.easeOutQuad = easeOutQuad;
  sandbox.easeInOutQuad = easeInOutQuad;
  sandbox.easeInCubic = easeInCubic;
  sandbox.easeOutCubic = easeOutCubic;
  sandbox.easeInOutCubic = easeInOutCubic;
  sandbox.easeOutQuart = easeOutQuart;
  sandbox.easeInOutQuart = easeInOutQuart;
  sandbox.easeOutExpo = easeOutExpo;
  sandbox.easeOutBack = easeOutBack;
  sandbox.spring = spring;
  sandbox.mulberry32 = mulberry32;
  sandbox.PI = Math.PI;
  sandbox.TAU = Math.PI * 2;
  // Expose read-only top-level `lib` so LLM precomputation (lib.mulberry32, lib.W/H) compiles cleanly
  sandbox.lib = createLib({ width, height, reserveSubtitleBand, styleMeta });

  const ctx = vm.createContext(sandbox, {
    codeGeneration: { strings: false, wasm: false },
  });

  const wrapped = `'use strict';\n(() => {\n${body}\n})();`;
  const script = new vm.Script(wrapped, { filename: 'scene_sandbox.js' });
  const exported = script.runInContext(ctx, { timeout: 1500 });

  if (!exported || typeof exported.render !== 'function') {
    throw new Error('单幕模块必须 export default { render(ctx, t, duration, lib, beats), sfxEvents(...) }。');
  }
  return {
    render: exported.render,
    sfxEvents: typeof exported.sfxEvents === 'function' ? exported.sfxEvents : () => [],
  };
}

function resolveFfmpegBin() {
  if (process.env.FFMPEG_BIN && fs.existsSync(process.env.FFMPEG_BIN)) {
    return process.env.FFMPEG_BIN;
  }
  if (ffmpegStatic && fs.existsSync(ffmpegStatic)) {
    return ffmpegStatic;
  }
  return 'ffmpeg';
}

function renderMp4ViaPipe({
  scene,
  width,
  height,
  renderScale = 1,
  fps,
  duration,
  beats,
  styleMeta,
  reserveSubtitleBand,
  burnSubtitles,
  audioWords,
  subtitles = [],
  segmentFadeSec = 0,
  outputPath,
  crf = 20,
  preset = 'veryfast',
  fontFamilies,
}) {
  return new Promise((resolve, reject) => {
    fs.mkdirSync(path.dirname(outputPath), { recursive: true });
    const outW = Math.max(2, Math.round((width * renderScale) / 2) * 2);
    const outH = Math.max(2, Math.round((height * renderScale) / 2) * 2);
    const ffmpegBin = resolveFfmpegBin();
    const args = [
      '-y',
      '-f', 'rawvideo',
      '-pix_fmt', 'rgba',
      '-s', `${outW}x${outH}`,
      '-r', String(fps),
      '-i', 'pipe:0',
      '-c:v', 'libx264',
      '-profile:v', 'high',
      '-level:v', '4.2',
      '-pix_fmt', 'yuv420p',
      '-preset', preset,
      '-crf', String(crf),
      '-movflags', '+faststart',
      '-r', String(fps),
      outputPath,
    ];

    const ff = spawn(ffmpegBin, args, { stdio: ['pipe', 'ignore', 'pipe'] });
    let stderr = '';
    let failed = false;
    ff.stderr.on('data', (chunk) => {
      if (stderr.length < 4000) stderr += chunk.toString('utf8');
    });
    ff.stdin.on('error', () => {
      if (!failed) failed = true;
    });

    ff.on('error', (err) => {
      failed = true;
      reject(new Error(`启动 FFmpeg 失败: ${err.message}`));
    });

    const totalFrames = Math.max(1, Math.round(duration * fps));
    const needsDownsample = outW !== width || outH !== height;
    const stageCanvas = createCanvas(width, height);
    const stageCtx = stageCanvas.getContext('2d');
    const outCanvas = needsDownsample ? createCanvas(outW, outH) : stageCanvas;
    const outCtx = needsDownsample ? outCanvas.getContext('2d') : stageCtx;
    if (needsDownsample) {
      outCtx.imageSmoothingEnabled = true;
      outCtx.imageSmoothingQuality = 'high';
    }
    const styleTokens = resolveStyleTokens(styleMeta);
    const lib = createLib({
      width,
      height,
      createCanvas,
      reserveSubtitleBand,
      fontFamilies,
      styleMeta,
      defaultSubtitles: subtitles,
    });

    ff.on('close', (code) => {
      if (failed) {
        if (code !== 0 && stderr) {
          reject(new Error(`FFmpeg 编码失败 (exit=${code}): ${stderr.slice(-500)}`));
        }
        return;
      }
      if (code !== 0) {
        reject(new Error(`FFmpeg 编码失败 (exit=${code}): ${stderr.slice(-500)}`));
      } else {
        resolve({ outputPath, totalFrames, fps, width: outW, height: outH });
      }
    });

    (async () => {
      try {
        const fadeColor = styleTokens.isLight ? '#1C1917' : '#000000';
        for (let f = 0; f < totalFrames; f++) {
          if (failed || ff.killed) break;
          const t = Math.min(duration, f / fps);
          stageCtx.save();
          stageCtx.setTransform(1, 0, 0, 1, 0, 0);
          stageCtx.globalAlpha = 1;
          stageCtx.clearRect(0, 0, width, height);
          scene.render(stageCtx, t, duration, lib, beats, styleTokens);
          stageCtx.restore();

          if (burnSubtitles && Array.isArray(audioWords) && audioWords.length > 0) {
            stageCtx.save();
            stageCtx.setTransform(1, 0, 0, 1, 0, 0);
            lib.drawSubtitleOverlay(stageCtx, t, audioWords);
            stageCtx.restore();
          }

          if (segmentFadeSec > 0) {
            stageCtx.save();
            stageCtx.setTransform(1, 0, 0, 1, 0, 0);
            applySegmentFade(stageCtx, width, height, t, duration, {
              fadeInSec: segmentFadeSec,
              fadeOutSec: segmentFadeSec,
              color: fadeColor,
            });
            stageCtx.restore();
          }

          if (needsDownsample) {
            outCtx.setTransform(1, 0, 0, 1, 0, 0);
            outCtx.clearRect(0, 0, outW, outH);
            outCtx.drawImage(stageCanvas, 0, 0, width, height, 0, 0, outW, outH);
          }

          // Zero-copy raw RGBA Buffer direct to FFmpeg stdin
          if (failed || ff.killed) break;
          const frameBuf = outCanvas.data();
          if (!ff.stdin.write(frameBuf)) {
            await new Promise((r) => ff.stdin.once('drain', r));
          }
        }
        if (!failed && !ff.killed) {
          ff.stdin.end();
        }
      } catch (err) {
        failed = true;
        try {
          ff.kill('SIGKILL');
        } catch {}
        reject(err);
      }
    })();
  });
}

export async function runSandboxJob(job) {
  const fontFamilies = ensureFontsRegistered();
  const mode = job.mode || 'qc';
  const width = Number(job.width) || 1920;
  const height = Number(job.height) || 1080;
  const isLandscape = width > height;
  const duration = Math.max(0.5, Math.min(60, Number(job.duration) || 4.0));
  const fps = Number(job.fps) || (mode === 'render' ? 60 : 30);
  const reserveSubtitleBand = Boolean(job.reserveSubtitleBand);
  const burnSubtitles = Boolean(job.burnSubtitles);
  const audioWords = Array.isArray(job.audioWords) ? job.audioWords : [];
  const subtitles = Array.isArray(job.subtitles) ? job.subtitles : [];
  const segmentFadeSec = job.segmentFadeSec !== undefined && job.segmentFadeSec !== null
    ? Math.max(0, Math.min(1.5, Number(job.segmentFadeSec)))
    : (isLandscape ? 0.35 : 0);
  const beats = Array.isArray(job.beats) && job.beats.length > 0
    ? job.beats
    : buildBeats(duration, Number(job.bpm) || 120, Number(job.beatOffsetMs) || 0);
  const styleMeta = job.styleMeta && typeof job.styleMeta === 'object' ? job.styleMeta : {};
  const styleTokens = resolveStyleTokens(styleMeta);

  const scene = compileSceneInSandbox(job.code, { width, height, reserveSubtitleBand, styleMeta });
  const rawSfx = scene.sfxEvents(duration, beats);
  const sfxEvents = Array.isArray(rawSfx)
    ? rawSfx
        .filter((e) => e && typeof e.at === 'number' && Number.isFinite(e.at))
        .slice(0, 48)
        .map((e) => ({
          at: Math.max(0, Math.min(duration, Number(e.at))),
          type: String(e.type || 'tick').slice(0, 24),
          gain: Math.max(0.05, Math.min(1.0, Number(e.gain ?? 0.5))),
        }))
    : [];

  if (mode === 'render') {
    if (!job.outputPath) throw new Error('render 模式必须提供 outputPath');
    const info = await renderMp4ViaPipe({
      scene,
      width,
      height,
      fps,
      duration,
      beats,
      styleMeta,
      reserveSubtitleBand,
      burnSubtitles,
      audioWords,
      subtitles,
      segmentFadeSec,
      outputPath: job.outputPath,
      crf: Number(job.crf) || (fps <= 30 ? 24 : 19),
      preset: job.preset || (fps <= 30 ? 'ultrafast' : 'veryfast'),
      fontFamilies,
    });
    return { ok: true, mode, sfxEvents, ...info };
  }

  // QC mode (and optional qc_and_preview)
  const useSixFrameCinema = isLandscape || (Array.isArray(job.sampleTimes) && job.sampleTimes.length >= 4);
  let samplePoints = [];
  if (useSixFrameCinema) {
    const customTimes = Array.isArray(job.sampleTimes) && job.sampleTimes.length > 0
      ? job.sampleTimes
          .map((v) => Number(v))
          .filter((v) => Number.isFinite(v))
          .map((v) => Math.max(0.05, Math.min(Math.max(0.08, duration - 0.05), v)))
          .slice(0, 6)
      : [0.12, 0.28, 0.45, 0.62, 0.78, 0.92].map((f) => Number((duration * f).toFixed(4)));
    samplePoints = customTimes.map((t, idx) => ({
      t: Number(t.toFixed(4)),
      frac: duration > 0 ? t / duration : 0.5,
      isKeyframe: true,
      label: `${String(idx + 1).padStart(2, '0')} · ${t.toFixed(1)}s`,
    }));
  } else {
    const sampleFractions = [0.12, 0.2, 0.35, 0.5, 0.65, 0.8, 0.88];
    const kfSet = new Set([0.2, 0.5, 0.8]);
    samplePoints = sampleFractions.map((frac) => ({
      t: Number((duration * frac).toFixed(4)),
      frac,
      isKeyframe: kfSet.has(frac),
      label: `${Math.round(frac * 100)}%`,
    }));
  }

  const isBlankAtTime = (t) => {
    if (!subtitles.length) return false;
    const active = subtitles.find((s) => s && t >= Number(s.startSec ?? 0) && t <= Number(s.endSec ?? 0));
    if (!active) return false;
    return active.mode === 'center_blank' || active.drawMode === 'blank';
  };

  const samples = [];
  const keyframeBuffers = [];
  const kfSampleIndices = [];
  const keyframeCanvases = [];
  const keyframeLabels = [];
  const blindCanvases = [];
  const blindFrames = [];

  const canvas = createCanvas(width, height);
  const realCtx = canvas.getContext('2d');

  let activeBoxes = [];
  const recordBox = (box, matrix = null) => {
    const finalBox = matrix ? { ...box, ...transformRect(box.x, box.y, box.w, box.h, matrix) } : box;
    activeBoxes.push(finalBox);
  };

  const lib = createLib({
    width,
    height,
    createCanvas,
    reserveSubtitleBand,
    fontFamilies,
    onTextBox: recordBox,
    styleMeta,
    defaultSubtitles: subtitles,
  });
  const proxiedCtx = wrapContextForTextCapture(realCtx, (box) => activeBoxes.push(box));

  for (const pt of samplePoints) {
    const t = pt.t;
    activeBoxes = [];
    lib.setHideSubtitles(false);
    realCtx.save();
    realCtx.setTransform(1, 0, 0, 1, 0, 0);
    realCtx.globalAlpha = 1;
    realCtx.clearRect(0, 0, width, height);
    scene.render(proxiedCtx, t, duration, lib, beats, styleTokens);
    realCtx.restore();

    if (burnSubtitles && audioWords.length > 0) {
      realCtx.save();
      realCtx.setTransform(1, 0, 0, 1, 0, 0);
      lib.drawSubtitleOverlay(realCtx, t, audioWords);
      realCtx.restore();
    }

    samples.push({ t, frac: pt.frac, boxes: activeBoxes });

    if (pt.isKeyframe) {
      keyframeBuffers.push(Buffer.from(canvas.data()));
      kfSampleIndices.push(samples.length - 1);
      const copyCanvas = createCanvas(width, height);
      copyCanvas.getContext('2d').drawImage(canvas, 0, 0);
      keyframeCanvases.push(copyCanvas);
      keyframeLabels.push(pt.label);

      // Render subtitle-free blind pass for VLM blind 3-question review & subtitle-band pollution check
      if (useSixFrameCinema) {
        lib.setHideSubtitles(true);
        realCtx.save();
        realCtx.setTransform(1, 0, 0, 1, 0, 0);
        realCtx.globalAlpha = 1;
        realCtx.clearRect(0, 0, width, height);
        scene.render(realCtx, t, duration, lib, beats, styleTokens);
        realCtx.restore();
        lib.setHideSubtitles(false);

        const blindBuf = Buffer.from(canvas.data());
        blindFrames.push({ t, buf: blindBuf, isBlank: isBlankAtTime(t) });
        const blindCopy = createCanvas(width, height);
        blindCopy.getContext('2d').drawImage(canvas, 0, 0);
        blindCanvases.push(blindCopy);
      }
    }
  }

  const midKfPos = Math.floor(keyframeBuffers.length / 2);
  const firstBuf = keyframeBuffers[0] || null;
  const midBuf = keyframeBuffers[midKfPos] || null;
  const midSampleIndex = kfSampleIndices[midKfPos] ?? -1;
  const lastBuf = keyframeBuffers[keyframeBuffers.length - 1] || null;
  const freezeDiffs = {
    diff02_05: Number(computeRgbaDiffRatio(firstBuf, midBuf).toFixed(5)),
    diff05_08: Number(computeRgbaDiffRatio(midBuf, lastBuf).toFixed(5)),
    diff02_08: Number(computeRgbaDiffRatio(firstBuf, lastBuf).toFixed(5)),
  };

  const qcReport = evaluateReadcheck({
    samples,
    safeRect: lib.safeRect({ reserveSubtitleBand }),
    duration,
    freezeDiffs,
    midFrameBuf: midBuf,
    midSampleIndex,
    blindFrames: useSixFrameCinema ? blindFrames : null,
    width,
    height,
  });

  const savedKeyframes = [];
  let contactSheetPath = '';
  let blindContactSheetPath = '';
  if (job.outputDir) {
    fs.mkdirSync(job.outputDir, { recursive: true });
    for (let i = 0; i < keyframeCanvases.length; i++) {
      const fname = useSixFrameCinema
        ? `kf_${String(i + 1).padStart(2, '0')}.png`
        : (['kf_20.png', 'kf_50.png', 'kf_80.png'][i] || `kf_${i + 1}.png`);
      const p = path.join(job.outputDir, fname);
      fs.writeFileSync(p, keyframeCanvases[i].toBuffer('image/png'));
      savedKeyframes.push(p);
    }
    contactSheetPath = path.join(job.outputDir, 'contact_sheet.png');
    fs.writeFileSync(contactSheetPath, buildContactSheetPng(createCanvas, keyframeCanvases, keyframeLabels));
    if (useSixFrameCinema && blindCanvases.length > 0) {
      blindContactSheetPath = path.join(job.outputDir, 'blind_contact_sheet.png');
      fs.writeFileSync(blindContactSheetPath, buildContactSheetPng(createCanvas, blindCanvases, keyframeLabels));
    }
  }

  let previewClip = null;
  if (mode === 'qc_and_preview' && job.previewOutputPath && (qcReport.passed || job.forcePreview)) {
    previewClip = await renderMp4ViaPipe({
      scene,
      width,
      height,
      renderScale: 0.5, // 960x540 (16:9) or 540x960 (9:16) low-bitrate preview -> 4x faster
      fps: Number(job.previewFps) || 30,
      duration,
      beats,
      styleMeta,
      reserveSubtitleBand,
      burnSubtitles,
      audioWords,
      subtitles,
      segmentFadeSec,
      outputPath: job.previewOutputPath,
      crf: 26,
      preset: 'ultrafast',
      fontFamilies,
    });
  }

  return {
    ok: true,
    mode,
    qcReport,
    sfxEvents,
    keyframes: savedKeyframes,
    contactSheetPath,
    blindContactSheetPath,
    previewClip,
  };
}

// CLI entrypoint when invoked as short-lived child process
const isMain = process.argv[1] && path.resolve(process.argv[1]) === path.resolve(fileURLToPath(import.meta.url));
if (isMain) {
  let raw = '';
  process.stdin.setEncoding('utf8');
  process.stdin.on('data', (chunk) => { raw += chunk; });
  process.stdin.on('end', async () => {
    try {
      const job = JSON.parse(raw || '{}');
      const result = await runSandboxJob(job);
      process.stdout.write(JSON.stringify(result));
      process.exit(0);
    } catch (err) {
      process.stdout.write(JSON.stringify({
        ok: false,
        error: err?.message || String(err),
        code: 'SANDBOX_EXECUTION_ERROR',
      }));
      process.exit(1);
    }
  });
}
