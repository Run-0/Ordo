/**
 * Offscreen media encoding and visual-sheet synthesis via CDP + FFmpeg:
 * MP4 frame pipe encoding, freeze-frame pixel diffs, 6-frame contact sheets, and VLM anchor overlays.
 */

import { spawn } from 'node:child_process';
import { once } from 'node:events';
import fs from 'node:fs';
import path from 'node:path';
import {
  evalChecked,
  killProcessTree,
  resolveFfmpegBin,
  withHeadlessPage,
} from './html_cdp_browser.mjs';
import { safeJsonForScript } from './html_scene_doc.mjs';

const DRAW_VISUAL_ANCHORS_JS = `function drawVisualAnchors(sctx, dx, dy, dw, dh, isPortrait) {
  sctx.save();
  const xLeft = dx + Math.round((isPortrait ? (72 / 1080) : (220 / 1920)) * dw);
  const xMid = dx + Math.round(0.5 * dw);
  const xRight = dx + Math.round((isPortrait ? (1008 / 1080) : (1700 / 1920)) * dw);
  const yMid = dy + Math.round((isPortrait ? (760 / 1920) : (420 / 1080)) * dh);
  const ySubWarn = dy + Math.round((isPortrait ? (1536 / 1920) : (840 / 1080)) * dh);
  sctx.strokeStyle = 'rgba(59, 130, 246, 0.34)';
  sctx.lineWidth = 1;
  sctx.setLineDash([4, 4]);
  sctx.beginPath();
  sctx.moveTo(xLeft, dy); sctx.lineTo(xLeft, ySubWarn);
  sctx.moveTo(xMid, dy); sctx.lineTo(xMid, ySubWarn);
  sctx.moveTo(xRight, dy); sctx.lineTo(xRight, ySubWarn);
  sctx.moveTo(dx, yMid); sctx.lineTo(dx + dw, yMid);
  sctx.stroke();
  sctx.fillStyle = 'rgba(220, 38, 38, 0.07)';
  sctx.fillRect(dx, ySubWarn, dw, dy + dh - ySubWarn);
  sctx.strokeStyle = 'rgba(220, 38, 38, 0.72)';
  sctx.lineWidth = 1.5;
  sctx.setLineDash([6, 4]);
  sctx.beginPath();
  sctx.moveTo(dx, ySubWarn); sctx.lineTo(dx + dw, ySubWarn);
  sctx.stroke();
  sctx.setLineDash([]);
  sctx.font = '700 11px sans-serif';
  sctx.fillStyle = 'rgba(37, 99, 235, 0.85)';
  sctx.fillText(isPortrait ? 'x=72' : 'x=220', xLeft + 3, dy + 13);
  sctx.fillText(isPortrait ? 'x=540' : 'x=960', xMid + 3, dy + 13);
  sctx.fillText(isPortrait ? 'y=760' : 'y=420', dx + 4, yMid - 3);
  sctx.fillStyle = 'rgba(220, 38, 38, 0.92)';
  sctx.fillText(isPortrait ? 'y=1536 字幕区红线' : 'y=840 字幕区红线', dx + dw - 108, ySubWarn - 4);
  sctx.restore();
}`;

export async function encodeFramesToMp4(cdp, { width, height, renderScale, fps, duration, outputPath, crf, preset, jpegQuality }) {
  const safeScale = Math.max(0.25, Math.min(1.0, Number(renderScale) || 1.0));
  const outW = Math.max(2, Math.round((width * safeScale) / 2) * 2);
  const outH = Math.max(2, Math.round((height * safeScale) / 2) * 2);
  const totalFrames = Math.max(1, Math.round(duration * fps));

  fs.mkdirSync(path.dirname(outputPath), { recursive: true });
  await cdp.send('Emulation.setDeviceMetricsOverride', {
    width,
    height,
    deviceScaleFactor: safeScale,
    mobile: false,
  });

  const ff = await resolveFfmpegBin();
  const ffmpeg = spawn(
    ff,
    [
      '-y',
      '-f', 'image2pipe',
      '-vcodec', 'mjpeg',
      '-framerate', String(fps),
      '-i', 'pipe:0',
      '-vf', `scale=${outW}:${outH}:flags=lanczos`,
      '-c:v', 'libx264',
      '-pix_fmt', 'yuv420p',
      '-preset', preset,
      '-crf', String(crf),
      '-movflags', '+faststart',
      outputPath,
    ],
    { stdio: ['pipe', 'ignore', 'pipe'], windowsHide: true },
  );

  let ffErr = '';
  let ffSpawnErr = null;
  let ffPipeErr = null;
  let ffExited = false;
  const closePromise = new Promise((resolve) => {
    ffmpeg.once('close', (code, signal) => {
      ffExited = true;
      resolve({ code, signal });
    });
  });
  ffmpeg.on('error', (err) => {
    ffSpawnErr = err;
  });
  ffmpeg.stdin.on('error', (err) => {
    ffPipeErr = err;
  });
  ffmpeg.stderr.setEncoding('utf8');
  ffmpeg.stderr.on('data', (d) => {
    if (ffErr.length < 4000) ffErr += d;
  });

  let finishedCleanly = false;
  try {
    for (let i = 0; i < totalFrames; i++) {
      if (ffSpawnErr) {
        throw new Error(`FFmpeg 启动失败: ${ffSpawnErr.message}`);
      }
      if (ffExited || ffPipeErr) {
        throw new Error(`FFmpeg 编码提前中止: ${(ffPipeErr?.message || ffErr).slice(-400)}`);
      }
      const t = i / fps;
      await evalChecked(
        cdp,
        { expression: `if (typeof window.__renderAt === 'function') { window.__renderAt(${t.toFixed(4)}); } void document.body.offsetHeight;` },
        `encode_t=${t.toFixed(2)}`,
      );
      const shot = await cdp.send('Page.captureScreenshot', {
        format: 'jpeg',
        quality: jpegQuality,
        fromSurface: true,
        optimizeForSpeed: true,
      });
      const buf = Buffer.from(shot.data, 'base64');
      if (ffExited || ffPipeErr || ffmpeg.stdin.destroyed) {
        throw new Error(`FFmpeg 管道已关闭: ${(ffPipeErr?.message || ffErr).slice(-400)}`);
      }
      if (!ffmpeg.stdin.write(buf)) {
        await Promise.race([
          once(ffmpeg.stdin, 'drain'),
          closePromise.then(() => {
            throw new Error(`FFmpeg 写入期间退出: ${ffErr.slice(-400)}`);
          }),
        ]);
      }
    }

    ffmpeg.stdin.end();
    const { code: ffCode } = await closePromise;
    if (ffSpawnErr) {
      throw new Error(`FFmpeg 启动失败: ${ffSpawnErr.message}`);
    }
    if (ffCode !== 0) {
      throw new Error(`FFmpeg 编码失败 (exit=${ffCode}): ${ffErr.slice(-400)}`);
    }
    finishedCleanly = true;
    return { outputPath, totalFrames, fps, width: outW, height: outH };
  } finally {
    if (!finishedCleanly) {
      try { ffmpeg.stdin.destroy(); } catch {}
      if (!ffExited && ffmpeg.pid) {
        killProcessTree(ffmpeg.pid);
      }
    }
  }
}

export async function computeFreezeDiffsInBrowser(cdp, frameBase64List) {
  if (!Array.isArray(frameBase64List) || frameBase64List.length < 2) {
    return { diff02_05: 1, diff05_08: 1, diff02_08: 1 };
  }
  const first = frameBase64List[0];
  const mid = frameBase64List[Math.floor(frameBase64List.length / 2)];
  const last = frameBase64List[frameBase64List.length - 1];
  const expr = `(async () => {
    const load = (b64) => new Promise((resolve, reject) => {
      const img = new Image();
      img.onload = () => resolve(img);
      img.onerror = () => reject(new Error('decode keyframe failed'));
      img.src = 'data:image/png;base64,' + b64;
    });
    const toData = (img) => {
      const w = 480, h = 270;
      const cv = document.createElement('canvas');
      cv.width = w; cv.height = h;
      const ctx = cv.getContext('2d', { willReadFrequently: true });
      ctx.drawImage(img, 0, 0, w, h);
      return ctx.getImageData(0, 0, w, h).data;
    };
    const diffRatio = (a, b) => {
      if (!a || !b || a.length !== b.length) return 1;
      let changed = 0;
      const total = a.length / 4;
      for (let i = 0; i < a.length; i += 4) {
        const d = Math.abs(a[i] - b[i]) + Math.abs(a[i + 1] - b[i + 1]) + Math.abs(a[i + 2] - b[i + 2]);
        if (d > 24) changed += 1;
      }
      return total ? changed / total : 1;
    };
    const [img0, img1, img2] = await Promise.all([
      load(${safeJsonForScript(first)}),
      load(${safeJsonForScript(mid)}),
      load(${safeJsonForScript(last)}),
    ]);
    const d0 = toData(img0), d1 = toData(img1), d2 = toData(img2);
    return {
      diff02_05: Number(diffRatio(d0, d1).toFixed(5)),
      diff05_08: Number(diffRatio(d1, d2).toFixed(5)),
      diff02_08: Number(diffRatio(d0, d2).toFixed(5)),
    };
  })()`;
  const ev = await evalChecked(cdp, { expression: expr, awaitPromise: true, returnByValue: true }, 'freeze_diff');
  return ev?.result?.value || { diff02_05: 1, diff05_08: 1, diff02_08: 1 };
}

export async function buildContactSheetInBrowser(cdp, frameBase64List, labels = [], options = {}) {
  const fmt = String(options?.format || 'png').trim().toLowerCase();
  const mime = (fmt === 'jpeg' || fmt === 'jpg') ? 'image/jpeg' : 'image/png';
  const quality = Math.max(0.4, Math.min(0.95, Number(options?.quality || 85) / 100));
  const drawAnchors = Boolean(options?.visualAnchors);
  const expr = `(async () => {
    const frames = ${safeJsonForScript(frameBase64List)};
    const labels = ${safeJsonForScript(labels)};
    const drawAnchors = ${Boolean(drawAnchors)};
    ${DRAW_VISUAL_ANCHORS_JS}
    const load = (b64) => new Promise((resolve, reject) => {
      const img = new Image();
      img.onload = () => resolve(img);
      img.onerror = () => reject(new Error('decode keyframe failed'));
      img.src = 'data:image/png;base64,' + b64;
    });
    const imgs = await Promise.all(frames.map(load));
    const count = Math.max(1, imgs.length);
    const isPortraitFrames = Boolean(imgs[0] && imgs[0].height > imgs[0].width);
    const isGrid = count >= 4;
    const cols = isGrid ? 3 : count;
    const rows = isGrid ? Math.ceil(count / cols) : 1;
    const sheetW = isGrid ? (isPortraitFrames ? 1200 : 1920) : 1080;
    const sheetH = isGrid ? (isPortraitFrames ? 1420 : 780) : 640;

    const cv = document.createElement('canvas');
    cv.width = sheetW; cv.height = sheetH;
    const sctx = cv.getContext('2d');
    sctx.fillStyle = '#0B1120';
    sctx.fillRect(0, 0, sheetW, sheetH);

    const gap = 16;
    const labelH = 30;
    const cellW = Math.floor((sheetW - gap * (cols + 1)) / cols);
    const cellH = Math.floor((sheetH - gap * (rows + 1)) / rows) - labelH;

    for (let i = 0; i < count; i++) {
      const src = imgs[i];
      if (!src) continue;
      const col = i % cols;
      const row = Math.floor(i / cols);
      const cellX = gap + col * (cellW + gap);
      const cellY = gap + row * (cellH + labelH + gap);
      const scale = Math.min(cellW / src.width, cellH / src.height);
      const dw = Math.round(src.width * scale);
      const dh = Math.round(src.height * scale);
      const dx = cellX + Math.floor((cellW - dw) / 2);
      const dy = cellY + labelH + Math.floor((cellH - dh) / 2);
      sctx.drawImage(src, dx, dy, dw, dh);
      if (drawAnchors) {
        drawVisualAnchors(sctx, dx, dy, dw, dh, src.height > src.width);
      }
      sctx.strokeStyle = 'rgba(255,255,255,0.22)';
      sctx.lineWidth = 2;
      sctx.strokeRect(dx, dy, dw, dh);
      sctx.fillStyle = '#E2E8F0';
      sctx.font = '700 18px sans-serif';
      sctx.fillText(labels[i] || ('Frame ' + String(i + 1).padStart(2, '0')), dx + 6, cellY + 22);
    }
    const dataUrl = cv.toDataURL(${safeJsonForScript(mime)}, ${quality});
    return dataUrl.split(',')[1] || '';
  })()`;
  const ev = await evalChecked(cdp, { expression: expr, awaitPromise: true, returnByValue: true }, 'contact_sheet');
  const b64 = String(ev?.result?.value || '');
  if (!b64) throw new Error('浏览器离屏合成六帧拼图失败');
  return Buffer.from(b64, 'base64');
}

export async function annotateContactSheet(inputPath, outputPath) {
  if (!inputPath || !fs.existsSync(inputPath)) {
    throw new Error('拼图源文件不存在');
  }
  const dest = outputPath || inputPath.replace(/\.png$/i, '_anchors.jpg');
  const ext = path.extname(inputPath).toLowerCase();
  const inMime = (ext === '.jpg' || ext === '.jpeg') ? 'image/jpeg' : 'image/png';
  const rawB64 = fs.readFileSync(inputPath).toString('base64');
  const outBuf = await withHeadlessPage('<!doctype html><html><body style="margin:0;background:#0B1120;"></body></html>', { width: 1920, height: 780 }, async (cdp) => {
    const expr = `(async () => {
      ${DRAW_VISUAL_ANCHORS_JS}
      const img = await new Promise((resolve, reject) => {
        const el = new Image();
        el.onload = () => resolve(el);
        el.onerror = () => reject(new Error('load contact sheet failed'));
        el.src = 'data:${inMime};base64,' + ${safeJsonForScript(rawB64)};
      });
      const sheetW = img.width || 1920;
      const sheetH = img.height || 780;
      const cv = document.createElement('canvas');
      cv.width = sheetW; cv.height = sheetH;
      const sctx = cv.getContext('2d');
      sctx.drawImage(img, 0, 0, sheetW, sheetH);
      const cols = 3, rows = 2, gap = 16, labelH = 30;
      const isPortraitSheet = sheetH > sheetW;
      const frameW = isPortraitSheet ? 1080 : 1920;
      const frameH = isPortraitSheet ? 1920 : 1080;
      const cellW = Math.floor((sheetW - gap * (cols + 1)) / cols);
      const cellH = Math.floor((sheetH - gap * (rows + 1)) / rows) - labelH;
      const scale = Math.min(cellW / frameW, cellH / frameH);
      const dw = Math.round(frameW * scale);
      const dh = Math.round(frameH * scale);
      for (let i = 0; i < 6; i++) {
        const col = i % cols;
        const row = Math.floor(i / cols);
        const cellX = gap + col * (cellW + gap);
        const cellY = gap + row * (cellH + labelH + gap);
        const dx = cellX + Math.floor((cellW - dw) / 2);
        const dy = cellY + labelH + Math.floor((cellH - dh) / 2);
        drawVisualAnchors(sctx, dx, dy, dw, dh, isPortraitSheet);
      }
      return cv.toDataURL('image/jpeg', 0.85).split(',')[1] || '';
    })()`;
    const ev = await evalChecked(cdp, { expression: expr, awaitPromise: true, returnByValue: true }, 'annotate_sheet');
    const b64 = String(ev?.result?.value || '');
    if (!b64) throw new Error('离屏绘制视觉坐标参考线失败');
    return Buffer.from(b64, 'base64');
  });
  fs.mkdirSync(path.dirname(dest), { recursive: true });
  fs.writeFileSync(dest, outBuf);
  return { ok: true, mode: 'annotate_sheet', outputPath: dest, vlmAnchorSheetPath: dest };
}
