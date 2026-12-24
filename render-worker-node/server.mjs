/**
 * Ordo V2 Native Skia Render Worker HTTP RPC Server (server.mjs)
 *
 * Deployed on Docker `internal: true` network (zero public internet egress, zero Redis/PG/OSS credentials).
 * Every scene execution runs inside a short-lived isolated child process with hard timeouts.
 */

import crypto from 'node:crypto';
import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { isHtmlSceneCode } from './core/html_runner.mjs';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const RUNNER_PATH = path.join(__dirname, 'core', 'sandbox_runner.mjs');

const PORT = Number(process.env.RENDER_WORKER_PORT || 8002);
const HOST = process.env.RENDER_WORKER_HOST || '0.0.0.0';
const INTERNAL_TOKEN = process.env.INTERNAL_TOKEN || 'ordo-dev-internal-token-change-me';
const VIDEO_TMP_DIR = path.resolve(process.env.VIDEO_TMP_DIR || path.join(__dirname, '..', '.local', 'video_tmp'));

function verifyToken(req) {
  const provided = String(req.headers['x-internal-token'] || '');
  if (!provided) return false;
  const a = Buffer.from(provided);
  const b = Buffer.from(INTERNAL_TOKEN);
  return a.length === b.length && crypto.timingSafeEqual(a, b);
}

function assertSafePath(targetPath) {
  if (!targetPath) return '';
  const resolved = path.resolve(targetPath);
  const base = path.resolve(VIDEO_TMP_DIR);
  const rel = path.relative(base, resolved);
  if (rel.startsWith('..') || path.isAbsolute(rel)) {
    throw new Error(`输出路径超出允许的共享临时目录边界: ${VIDEO_TMP_DIR}`);
  }
  return resolved;
}

function runIsolatedChild(jobPayload, timeoutMs) {
  return new Promise((resolve, reject) => {
    // Minimal sanitized env passed to child process (no secrets!)
    const childEnv = {
      PATH: process.env.PATH || '',
      SYSTEMROOT: process.env.SYSTEMROOT || '',
      TEMP: process.env.TEMP || '/tmp',
      TMP: process.env.TMP || '/tmp',
      FFMPEG_BIN: process.env.FFMPEG_BIN || '',
      RENDER_BROWSER_BIN: process.env.RENDER_BROWSER_BIN || '',
      LOCALAPPDATA: process.env.LOCALAPPDATA || '',
      USERPROFILE: process.env.USERPROFILE || '',
      PROGRAMFILES: process.env.PROGRAMFILES || '',
      'PROGRAMFILES(X86)': process.env['PROGRAMFILES(X86)'] || '',
      HOME: process.env.HOME || '',
      NODE_ENV: 'production',
    };

    const child = spawn(process.execPath, ['--max-old-space-size=512', RUNNER_PATH], {
      env: childEnv,
      stdio: ['pipe', 'pipe', 'pipe'],
    });

    let stdout = '';
    let stderr = '';
    let timedOut = false;

    const timer = setTimeout(() => {
      timedOut = true;
      try {
        child.kill('SIGKILL');
      } catch {}
    }, timeoutMs);

    child.stdout.setEncoding('utf8');
    child.stdout.on('data', (chunk) => {
      if (stdout.length < 256_000) stdout += chunk;
    });
    child.stderr.setEncoding('utf8');
    child.stderr.on('data', (chunk) => {
      if (stderr.length < 8_000) stderr += chunk;
    });

    child.on('error', (err) => {
      clearTimeout(timer);
      reject(new Error(`渲染子进程启动失败: ${err.message}`));
    });

    child.on('close', (code) => {
      clearTimeout(timer);
      if (timedOut) {
        reject(new Error(`单幕渲染超时（>${Math.round(timeoutMs / 1000)}s），已强制熔断终止。`));
        return;
      }
      try {
        const parsed = JSON.parse(stdout.trim() || '{}');
        if (code !== 0 || parsed.ok === false) {
          reject(new Error(parsed.error || stderr.trim() || `渲染子进程异常退出 (exit=${code})`));
          return;
        }
        resolve(parsed);
      } catch {
        reject(new Error(`渲染子进程输出解析失败 (exit=${code}): ${stderr.slice(-400)}`));
      }
    });

    child.stdin.end(JSON.stringify(jobPayload));
  });
}

function readJsonBody(req, maxBytes = 512_000) {
  return new Promise((resolve, reject) => {
    let size = 0;
    const chunks = [];
    req.on('data', (chunk) => {
      size += chunk.length;
      if (size > maxBytes) {
        reject(new Error('请求体超过上限'));
        req.destroy();
        return;
      }
      chunks.push(chunk);
    });
    req.on('end', () => {
      try {
        resolve(JSON.parse(Buffer.concat(chunks).toString('utf8') || '{}'));
      } catch {
        reject(new Error('请求体不是合法 JSON'));
      }
    });
    req.on('error', reject);
  });
}

function sendJson(res, statusCode, payload) {
  const body = JSON.stringify(payload);
  res.writeHead(statusCode, {
    'Content-Type': 'application/json; charset=utf-8',
    'Content-Length': Buffer.byteLength(body),
  });
  res.end(body);
}

export function createRenderServer() {
  fs.mkdirSync(VIDEO_TMP_DIR, { recursive: true });

  return http.createServer(async (req, res) => {
    if (!verifyToken(req)) {
      sendJson(res, 401, { ok: false, error: 'Unauthorized internal request' });
      return;
    }

    const urlPath = (req.url || '').split('?')[0];

    if (req.method === 'GET' && urlPath === '/internal/health') {
      sendJson(res, 200, {
        ok: true,
        service: 'ordo-render-worker-node',
        status: 'up',
        engine: '@napi-rs/canvas',
        engines: ['@napi-rs/canvas', 'html-svg-cdp'],
        tmpDir: VIDEO_TMP_DIR,
      });
      return;
    }

    if (req.method === 'POST' && urlPath === '/internal/render/annotate-sheet') {
      try {
        const body = await readJsonBody(req);
        const timeoutMs = Number(process.env.RENDER_TIMEOUT_PROPS_MS || 25_000);
        const job = {
          mode: 'annotate_sheet',
          inputPath: body.inputPath ? assertSafePath(body.inputPath) : '',
          outputPath: body.outputPath ? assertSafePath(body.outputPath) : '',
        };
        const result = await runIsolatedChild(job, timeoutMs);
        sendJson(res, 200, result);
      } catch (err) {
        sendJson(res, 422, { ok: false, error: err?.message || String(err) });
      }
      return;
    }

    if (req.method === 'POST' && urlPath === '/internal/render/props') {
      try {
        const body = await readJsonBody(req);
        const timeoutMs = Number(process.env.RENDER_TIMEOUT_PROPS_MS || 35_000);
        const job = {
          ...body,
          mode: 'prop_sheet',
          outputPath: body.outputPath ? assertSafePath(body.outputPath) : undefined,
        };
        const result = await runIsolatedChild(job, timeoutMs);
        sendJson(res, 200, result);
      } catch (err) {
        sendJson(res, 422, { ok: false, error: err?.message || String(err) });
      }
      return;
    }

    if (req.method === 'POST' && (urlPath === '/internal/render/qc' || urlPath === '/internal/render/preview' || urlPath === '/internal/render/scene')) {
      try {
        const body = await readJsonBody(req);
        const isPreviewRoute = urlPath.endsWith('/preview') || body.mode === 'preview';
        const isQcRoute = urlPath.endsWith('/qc') && !isPreviewRoute;
        const fps = Number(body.previewFps || body.fps) || ((isQcRoute || isPreviewRoute) ? 30 : 60);
        const duration = Math.max(1, Number(body.duration) || 4);
        const resolvedMode = isPreviewRoute
          ? 'preview'
          : (isQcRoute ? (body.previewOutputPath ? 'qc_and_preview' : 'qc') : 'render');
        // Scale timeout cleanly for 16:9 continuous segments & headless HTML+SVG rendering
        const htmlEngine = isHtmlSceneCode(body.code);
        const baseTimeoutMs = resolvedMode === 'qc'
          ? Math.max(Number(process.env.RENDER_TIMEOUT_QC_MS || (htmlEngine ? 65_000 : 50_000)), Math.round(duration * (htmlEngine ? 4_500 : 3_500)))
          : (fps <= 30
            ? Math.max(Number(process.env.RENDER_TIMEOUT_30FPS_MS || (htmlEngine ? 150_000 : 120_000)), Math.round(duration * (htmlEngine ? 10_000 : 8_000)))
            : Math.max(Number(process.env.RENDER_TIMEOUT_60FPS_MS || (htmlEngine ? 220_000 : 150_000)), Math.round(duration * (htmlEngine ? 18_000 : 16_000))));

        const job = {
          ...body,
          mode: resolvedMode,
          fps,
          outputDir: body.outputDir ? assertSafePath(body.outputDir) : undefined,
          outputPath: body.outputPath ? assertSafePath(body.outputPath) : undefined,
          previewOutputPath: body.previewOutputPath ? assertSafePath(body.previewOutputPath) : undefined,
        };

        const result = await runIsolatedChild(job, baseTimeoutMs);
        sendJson(res, 200, result);
      } catch (err) {
        sendJson(res, 422, { ok: false, error: err?.message || String(err) });
      }
      return;
    }

    sendJson(res, 404, { ok: false, error: 'Not Found' });
  });
}

const isMain = process.argv[1] && path.resolve(process.argv[1]) === path.resolve(fileURLToPath(import.meta.url));
if (isMain) {
  const server = createRenderServer();
  server.listen(PORT, HOST, () => {
    console.log(`[ordo-render-worker-node] listening on http://${HOST}:${PORT} (tmp=${VIDEO_TMP_DIR})`);
  });
}
