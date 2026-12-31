/**
 * Ordo V5 HTML + CSS + SVG Headless Render Engine (MIT, zero new npm deps).
 *
 * Slim job orchestrator & backwards-compatible facade re-exporting helper primitives
 * from html_cdp_browser.mjs, html_scene_doc.mjs, html_dom_qc.mjs, and html_media_capture.mjs.
 */

import fs from 'node:fs';
import path from 'node:path';
import {
  LEAN_HEADLESS_BROWSER_FLAGS,
  evalChecked,
  killProcessTree,
  removeDirWithRetry,
  resolveBrowserBin,
  resolvePosixSafeTmpDir,
  resolveRenderTmpDir,
  withHeadlessPage,
} from './html_cdp_browser.mjs';
import {
  buildBeats,
  isHtmlSceneCode,
  safeJsonForScript,
  stripMarkdownCodeFence,
  validateHtmlCssSyntax,
  validateHtmlSceneSafety,
  wrapHtmlSceneDocument,
} from './html_scene_doc.mjs';
import {
  DOM_INSPECT_SCRIPT,
  evaluateDomQcSamples,
} from './html_dom_qc.mjs';
import {
  annotateContactSheet,
  buildContactSheetInBrowser,
  computeFreezeDiffsInBrowser,
  encodeFramesToMp4,
} from './html_media_capture.mjs';

export {
  LEAN_HEADLESS_BROWSER_FLAGS,
  resolveRenderTmpDir,
  resolvePosixSafeTmpDir,
  stripMarkdownCodeFence,
  isHtmlSceneCode,
  validateHtmlSceneSafety,
  resolveBrowserBin,
  killProcessTree,
  removeDirWithRetry,
  validateHtmlCssSyntax,
  annotateContactSheet,
};

export async function runHtmlSceneJob(job) {
  const mode = job.mode || 'qc';
  const width = Math.max(320, Number(job.width) || 1920);
  const height = Math.max(240, Number(job.height) || 1080);
  const isLandscape = width > height;
  const duration = Math.max(0.8, Math.min(180, Number(job.duration) || 12));
  const fps = Math.max(10, Math.min(60, Number(job.fps) || 30));
  const bpm = Math.max(40, Math.min(240, Number(job.bpm) || 120));
  const beatOffsetMs = Number(job.beatOffsetMs) || 0;
  const beats = Array.isArray(job.beats) && job.beats.length > 0 ? job.beats : buildBeats(duration, bpm, beatOffsetMs);
  const subtitles = Array.isArray(job.subtitles) ? job.subtitles : [];
  const hideSubtitles = Boolean(job.hideSubtitles);
  const styleMeta = job.styleMeta && typeof job.styleMeta === 'object' ? job.styleMeta : {};
  const sharedVisualCode = typeof job.sharedVisualCode === 'string' ? job.sharedVisualCode.trim() : '';

  validateHtmlSceneSafety(job.code);
  if (sharedVisualCode) {
    validateHtmlSceneSafety(sharedVisualCode);
  }
  const cssSyntaxErrors = validateHtmlCssSyntax(job.code);
  const htmlDoc = wrapHtmlSceneDocument(job.code, { width, height, duration, beats, styleMeta, subtitles, hideSubtitles, sharedVisualCode });

  return withHeadlessPage(htmlDoc, { width, height }, async (cdp) => {
    if (cdp.pageExceptions.length > 0) {
      throw new Error(`场景脚本初始化报错: ${cdp.pageExceptions[0]}`);
    }
    // Confirm scene registered __renderAt
    const check = await evalChecked(cdp, {
      expression: 'typeof window.__renderAt === "function"',
      returnByValue: true,
    }, 'check_renderAt');
    if (!check?.result?.value) {
      throw new Error('HTML 场景未调用 OrdoMotion.registerCue(...) / OrdoMotion.registerScene(...) 注册逐帧渲染函数 window.__renderAt(t)。');
    }

    // Collect sanitized sfxEvents
    const sfxEval = await cdp.send('Runtime.evaluate', {
      expression: `(() => {
        try {
          if (typeof window.__ORDO_SFX_FN__ === 'function') {
            return window.__ORDO_SFX_FN__(${duration}, ${safeJsonForScript(beats)}) || [];
          }
        } catch {}
        return [];
      })()`,
      returnByValue: true,
    });
    const rawSfx = sfxEval?.result?.value;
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

    if (mode === 'preview') {
      const outPath = job.previewOutputPath || job.outputPath;
      if (!outPath) throw new Error('preview 模式必须提供 previewOutputPath 或 outputPath');
      const previewClip = await encodeFramesToMp4(cdp, {
        width,
        height,
        renderScale: Number(job.renderScale) > 0 ? Number(job.renderScale) : (2 / 3),
        fps: Number(job.previewFps || job.fps) || 30,
        duration,
        outputPath: outPath,
        crf: Number(job.crf) || 21,
        preset: job.preset || 'veryfast',
        jpegQuality: 92,
      });
      return { ok: true, mode, engine: 'html-svg-cdp', sfxEvents, previewClip };
    }

    if (mode === 'render') {
      if (!job.outputPath) throw new Error('render 模式必须提供 outputPath');
      const info = await encodeFramesToMp4(cdp, {
        width,
        height,
        renderScale: 1.0,
        fps,
        duration,
        outputPath: job.outputPath,
        crf: Number(job.crf) || (fps <= 30 ? 20 : 18),
        preset: job.preset || (fps <= 30 ? 'fast' : 'veryfast'),
        jpegQuality: 95,
      });
      return { ok: true, mode, engine: 'html-svg-cdp', sfxEvents, ...info };
    }

    // QC (and optional qc_and_preview) — 6-frame cinema grid for both 16:9 and 9:16
    const useSixFrameCinema = true;
    const defaultFractions = [0.12, 0.28, 0.45, 0.62, 0.78, 0.92];
    const defaultTimes = defaultFractions.map((f) => Number((duration * f).toFixed(4)));
    let customTimes = defaultTimes;
    if (Array.isArray(job.sampleTimes) && job.sampleTimes.length > 0) {
      const clamped = job.sampleTimes
        .map((v) => Number(v))
        .filter((v) => Number.isFinite(v))
        .map((v) => Math.max(0.05, Math.min(Math.max(0.08, duration - 0.05), v)))
        .slice(0, 6);
      if (clamped.length >= 2 && (Math.max(...clamped) - Math.min(...clamped)) >= 0.1) {
        customTimes = clamped;
      }
    }

    const samples = [];
    const keyframeBase64List = [];
    const keyframePngBuffers = [];
    const keyframeLabels = [];
    const frameTimesMs = [];

    for (let idx = 0; idx < customTimes.length; idx++) {
      const t = Number(customTimes[idx].toFixed(4));
      const t0 = performance.now();
      const prevErrCount = cdp.pageExceptions.length;
      await evalChecked(cdp, {
        expression: `window.__renderAt(${t.toFixed(4)}); void document.body.offsetHeight;`,
      }, `qc_t=${t.toFixed(2)}`);
      if (cdp.pageExceptions.length > prevErrCount) {
        throw new Error(`场景脚本在 t=${t.toFixed(2)}s 抛出运行期异常: ${cdp.pageExceptions[prevErrCount]}`);
      }
      const boxEval = await evalChecked(cdp, {
        expression: DOM_INSPECT_SCRIPT,
        returnByValue: true,
      }, `dom_inspect_t=${t.toFixed(2)}`);
      const shot = await cdp.send('Page.captureScreenshot', { format: 'png', fromSurface: true });
      frameTimesMs.push(performance.now() - t0);

      keyframeBase64List.push(shot.data);
      keyframePngBuffers.push(Buffer.from(shot.data, 'base64'));
      keyframeLabels.push(`${String(idx + 1).padStart(2, '0')} · ${t.toFixed(1)}s`);
      const insp = boxEval?.result?.value;
      const sampleBoxes = Array.isArray(insp) ? insp : (Array.isArray(insp?.boxes) ? insp.boxes : []);
      const visualStats = (insp && !Array.isArray(insp) && insp.visualStats) ? insp.visualStats : {};
      samples.push({ t, boxes: sampleBoxes, visualStats });
    }

    const freezeDiffs = await computeFreezeDiffsInBrowser(cdp, keyframeBase64List);
    const avgFrameMs = frameTimesMs.length ? frameTimesMs.reduce((a, b) => a + b, 0) / frameTimesMs.length : 0;
    const maxFrameMs = frameTimesMs.length ? Math.max(...frameTimesMs) : 0;

    const qcReport = evaluateDomQcSamples(samples, {
      width,
      height,
      hasSubtitles: subtitles.some((s) => s && String(s.text || '').trim().length > 0),
      hideSubtitles: hideSubtitles || String(styleMeta?.subtitleStyle || '').trim().toLowerCase() === 'none',
      cssSyntaxErrors,
      isLandscape,
      visualMode: String(job.visualMode || 'auto'),
      freezeDiffs,
      avgFrameMs,
      maxFrameMs,
    });

    const savedKeyframes = [];
    let contactSheetPath = '';
    let blindContactSheetPath = '';
    let vlmAnchorSheetPath = '';
    if (job.outputDir) {
      fs.mkdirSync(job.outputDir, { recursive: true });
      for (let i = 0; i < keyframePngBuffers.length; i++) {
        const fname = `kf_${String(i + 1).padStart(2, '0')}.png`;
        const p = path.join(job.outputDir, fname);
        fs.writeFileSync(p, keyframePngBuffers[i]);
        savedKeyframes.push(p);
      }
      const contactSheetBuf = await buildContactSheetInBrowser(cdp, keyframeBase64List, keyframeLabels);
      contactSheetPath = path.join(job.outputDir, 'contact_sheet.png');
      fs.writeFileSync(contactSheetPath, contactSheetBuf);
      if (useSixFrameCinema) {
        blindContactSheetPath = path.join(job.outputDir, 'blind_contact_sheet.png');
        fs.writeFileSync(blindContactSheetPath, contactSheetBuf);
        vlmAnchorSheetPath = path.join(job.outputDir, 'vlm_anchor_sheet.jpg');
        const vlmBuf = await buildContactSheetInBrowser(cdp, keyframeBase64List, keyframeLabels, {
          visualAnchors: true,
          format: 'jpeg',
          quality: 85,
        });
        fs.writeFileSync(vlmAnchorSheetPath, vlmBuf);
      }
    }

    let previewClip = null;
    if (mode === 'qc_and_preview' && job.previewOutputPath && (qcReport.passed || job.forcePreview)) {
      previewClip = await encodeFramesToMp4(cdp, {
        width,
        height,
        renderScale: Number(job.renderScale) > 0 ? Number(job.renderScale) : (2 / 3),
        fps: Number(job.previewFps) || 30,
        duration,
        outputPath: job.previewOutputPath,
        crf: Number(job.crf) || 21,
        preset: 'veryfast',
        jpegQuality: 92,
      });
    }

    return {
      ok: true,
      mode,
      engine: 'html-svg-cdp',
      qcReport,
      sfxEvents,
      keyframes: savedKeyframes,
      contactSheetPath,
      blindContactSheetPath,
      vlmAnchorSheetPath,
      previewClip,
    };
  });
}
