/**
 * Ordo V6 Headless Browser Render Worker HTTP RPC Server (server.mjs)
 *
 * Single-track HTML + CSS + SVG + Canvas renderer with zero third-party prod npm deps.
 * Deployed on Docker `internal: true` network (zero public internet egress, zero Redis/PG/OSS credentials).
 * Every scene execution runs inside a short-lived isolated child process with hard timeouts.
 */

import crypto from 'node:crypto';
import fs from 'node:fs';
import http from 'node:http';
import os from 'node:os';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { isHtmlSceneCode, killProcessTree, removeDirWithRetry } from './core/html_runner.mjs';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const RUNNER_PATH = path.join(__dirname, 'core', 'sandbox_runner.mjs');

const PORT = Number(process.env.RENDER_WORKER_PORT || 8002);
const HOST = process.env.RENDER_WORKER_HOST || '0.0.0.0';

export function resolveInternalToken(env = process.env) {
  const configured = String(env?.INTERNAL_TOKEN || '').trim();
  if (configured) return configured;
  if (String(env?.NODE_ENV || '').trim().toLowerCase() === 'production') {
    throw new Error('生产环境必须显式配置 INTERNAL_TOKEN 环境变量，禁止回退到默认开发口令。');
  }
  return 'ordo-dev-internal-token-change-me';
}

const INTERNAL_TOKEN = resolveInternalToken(process.env);
const VIDEO_TMP_DIR = path.resolve(process.env.VIDEO_TMP_DIR || path.join(__dirname, '..', '.local', 'video_tmp'));
const BROWSER_TMP_DIR = path.resolve(process.env.RENDER_TMP_DIR || path.join(VIDEO_TMP_DIR, 'browser_tmp'));
const ORPHAN_SWEEP_INTERVAL_MS = Number(process.env.RENDER_SWEEP_INTERVAL_MS || 5 * 60 * 1000);
const ORPHAN_MAX_AGE_MS = Number(process.env.RENDER_ORPHAN_MAX_AGE_MS || 10 * 60 * 1000);
const MAX_CONCURRENT_JOBS = Math.max(1, Number(process.env.RENDER_MAX_CONCURRENCY || 2));

const activeJobTmpDirs = new Set();
const activeChildPids = new Set();
let activeRenderJobs = 0;
const renderWaitQueue = [];
let sweepInProgress = false;

function normalizePathKey(p) {
  const resolved = path.resolve(p);
  return process.platform === 'win32' ? resolved.toLowerCase() : resolved;
}

function acquireRenderSlot(signal) {
  if (signal?.aborted) {
    return Promise.reject(new Error('渲染请求已取消'));
  }
  if (activeRenderJobs < MAX_CONCURRENT_JOBS) {
    activeRenderJobs += 1;
    let released = false;
    return Promise.resolve(() => {
      if (released) return;
      released = true;
      activeRenderJobs = Math.max(0, activeRenderJobs - 1);
      while (renderWaitQueue.length > 0) {
        const next = renderWaitQueue.shift();
        if (next && !next.aborted) {
          next.grant();
          break;
        }
      }
    });
  }
  return new Promise((resolve, reject) => {
    const waiter = {
      aborted: false,
      grant: () => {
        if (signal && onAbort) signal.removeEventListener('abort', onAbort);
        activeRenderJobs += 1;
        let released = false;
        resolve(() => {
          if (released) return;
          released = true;
          activeRenderJobs = Math.max(0, activeRenderJobs - 1);
          while (renderWaitQueue.length > 0) {
            const next = renderWaitQueue.shift();
            if (next && !next.aborted) {
              next.grant();
              break;
            }
          }
        });
      },
    };
    const onAbort = () => {
      waiter.aborted = true;
      const idx = renderWaitQueue.indexOf(waiter);
      if (idx >= 0) renderWaitQueue.splice(idx, 1);
      reject(new Error('渲染排队期间客户端已取消'));
    };
    if (signal) signal.addEventListener('abort', onAbort, { once: true });
    renderWaitQueue.push(waiter);
  });
}

function verifyToken(req) {
  const provided = String(req.headers['x-internal-token'] || '');
  if (!provided) return false;
  const a = Buffer.from(provided);
  const b = Buffer.from(INTERNAL_TOKEN);
  return a.length === b.length && crypto.timingSafeEqual(a, b);
}

function canonicalizeExistingPrefix(p) {
  const abs = path.resolve(p);
  const parts = [];
  let cur = abs;
  while (true) {
    try {
      const real = fs.realpathSync.native ? fs.realpathSync.native(cur) : fs.realpathSync(cur);
      return parts.length ? path.join(real, ...parts.reverse()) : real;
    } catch {
      const parent = path.dirname(cur);
      if (parent === cur) return abs;
      parts.push(path.basename(cur));
      cur = parent;
    }
  }
}

export function assertSafePath(targetPath, baseDir = VIDEO_TMP_DIR) {
  if (!targetPath) return '';
  const resolved = path.resolve(String(targetPath));
  const base = path.resolve(String(baseDir));
  const resolvedCanon = canonicalizeExistingPrefix(resolved);
  const baseCanon = canonicalizeExistingPrefix(base);
  const isWin = process.platform === 'win32';
  const rel = path.relative(
    isWin ? baseCanon.toLowerCase() : baseCanon,
    isWin ? resolvedCanon.toLowerCase() : resolvedCanon,
  );
  if (rel === '..' || rel.startsWith(`..${path.sep}`) || path.isAbsolute(rel)) {
    console.warn(`[ordo-render-worker-node] WARN: rejected path outside tmp boundary: target=${resolved} (canon=${resolvedCanon}), base=${base} (canon=${baseCanon})`);
    throw new Error(`输出路径超出允许的共享临时目录边界: ${base}`);
  }
  return resolvedCanon;
}

export function isInfraRenderError(err) {
  if (err && typeof err === 'object' && err.isInfraError === true) return true;
  const lower = String(err?.message || err || '').toLowerCase();
  return [
    '单幕渲染超时',
    '渲染子进程启动失败',
    '渲染子进程异常退出',
    '渲染子进程输出解析失败',
    '渲染排队期间客户端已取消',
    '渲染请求已取消',
    '输出路径超出',
    'headless chromium',
    'cdp 端口连接超时',
    'cdp websocket',
    'cdp 指令超时',
    'cdp 连接已关闭',
    '等待浏览器事件超时',
    'websocket is not defined',
    '无头浏览器启动失败',
    '无头浏览器提前退出',
    'ffmpeg 编码失败',
    'ffmpeg 启动失败',
    'ffmpeg 编码提前中止',
    'ffmpeg 管道已关闭',
    'ffmpeg 写入期间退出',
    '合成六帧拼图失败',
    'timed out',
    'econnrefused',
    'socket hang up',
    'enomem',
    'enospc',
  ].some((tok) => lower.includes(tok));
}

export async function sweepStaleRenderTempDirs({
  browserTmpDir = BROWSER_TMP_DIR,
  osTmpDir = os.tmpdir(),
  posixTmpDir = '/tmp',
  platform = process.platform,
  maxAgeMs = ORPHAN_MAX_AGE_MS,
  activeDirs = activeJobTmpDirs,
} = {}) {
  const now = Date.now();
  const protectedSet = new Set(Array.from(activeDirs || []).map((p) => normalizePathKey(p)));
  const targets = [];
  if (browserTmpDir) {
    targets.push({ root: path.resolve(browserTmpDir), prefix: 'ordo-' });
  }
  if (osTmpDir && path.resolve(osTmpDir) !== path.resolve(browserTmpDir || '')) {
    targets.push({ root: path.resolve(osTmpDir), prefix: 'ordo-html-render-' });
  }
  if (platform !== 'win32' && posixTmpDir) {
    targets.push({ root: path.resolve(posixTmpDir), prefix: 'ordo-s-' });
  }

  let scanned = 0;
  let removed = 0;
  let failed = 0;

  for (const { root, prefix } of targets) {
    if (!fs.existsSync(root)) continue;
    let entries = [];
    try {
      entries = fs.readdirSync(root, { withFileTypes: true });
    } catch (err) {
      console.warn(`[ordo-render-worker-node] WARN: failed to list temp root (${root}): ${err?.message || err}`);
      continue;
    }
    for (const entry of entries) {
      if (!entry.isDirectory() || !entry.name.startsWith(prefix)) continue;
      const fullPath = path.resolve(root, entry.name);
      if (protectedSet.has(normalizePathKey(fullPath))) continue;
      scanned += 1;
      let mtimeMs = now;
      try {
        mtimeMs = fs.statSync(fullPath).mtimeMs;
      } catch {
        continue;
      }
      if (now - mtimeMs < maxAgeMs) continue;
      try {
        await fs.promises.rm(fullPath, { recursive: true, force: true, maxRetries: 4, retryDelay: 200 });
        if (!fs.existsSync(fullPath)) {
          removed += 1;
        } else {
          failed += 1;
          console.warn(`[ordo-render-worker-node] WARN: stale temp dir still exists after rm: ${fullPath}`);
        }
      } catch (err) {
        failed += 1;
        console.warn(`[ordo-render-worker-node] WARN: failed to sweep stale temp dir (${fullPath}): ${err?.message || err}`);
      }
    }
  }

  if (removed > 0 || failed > 0) {
    console.log(`[ordo-render-worker-node] orphan temp sweep finished: scanned=${scanned}, removed=${removed}, failed=${failed}`);
  }
  return { scanned, removed, failed };
}

export function runIsolatedChild(jobPayload, timeoutMs, { browserTmpDir = BROWSER_TMP_DIR, signal = null } = {}) {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(new Error('渲染请求已取消'));
      return;
    }
    let resolvedJobTmpDir = '';
    let child = null;
    try {
      fs.mkdirSync(browserTmpDir, { recursive: true });
      const jobTmpDir = fs.mkdtempSync(path.join(browserTmpDir, 'ordo-j-'));
      resolvedJobTmpDir = path.resolve(jobTmpDir);
      activeJobTmpDirs.add(resolvedJobTmpDir);

      // Minimal sanitized env passed to child process (no secrets!)
      const childEnv = {
        PATH: process.env.PATH || '',
        SYSTEMROOT: process.env.SYSTEMROOT || '',
        TEMP: resolvedJobTmpDir,
        TMP: resolvedJobTmpDir,
        TMPDIR: resolvedJobTmpDir,
        XDG_CONFIG_HOME: resolvedJobTmpDir,
        XDG_CACHE_HOME: resolvedJobTmpDir,
        VIDEO_TMP_DIR,
        RENDER_TMP_DIR: resolvedJobTmpDir,
        FFMPEG_BIN: process.env.FFMPEG_BIN || '',
        RENDER_BROWSER_BIN: process.env.RENDER_BROWSER_BIN || '',
        LOCALAPPDATA: process.env.LOCALAPPDATA || '',
        USERPROFILE: process.env.USERPROFILE || '',
        PROGRAMFILES: process.env.PROGRAMFILES || '',
        'PROGRAMFILES(X86)': process.env['PROGRAMFILES(X86)'] || '',
        HOME: process.env.HOME || '',
        NODE_ENV: 'production',
      };

      const serializedPayload = JSON.stringify(jobPayload);
      child = spawn(process.execPath, ['--max-old-space-size=512', RUNNER_PATH], {
        env: childEnv,
        stdio: ['pipe', 'pipe', 'pipe'],
        windowsHide: true,
        detached: process.platform !== 'win32',
      });
      if (child.pid) activeChildPids.add(child.pid);

      let stdout = '';
      let stderr = '';
      let timedOut = false;
      let aborted = false;
      let treeKilled = false;
      let settled = false;

      const terminateChildTree = () => {
        if (treeKilled || !child?.pid) return;
        treeKilled = true;
        killProcessTree(child.pid);
        try {
          if (child.exitCode === null && !child.killed) {
            child.kill('SIGKILL');
          }
        } catch {}
      };

      const cleanupJobTmp = async (wasAbrupt) => {
        if (child?.pid) activeChildPids.delete(child.pid);
        try {
          if (wasAbrupt && !treeKilled) {
            terminateChildTree();
          }
          if (wasAbrupt) {
            await new Promise((r) => setTimeout(r, process.platform === 'win32' ? 350 : 120));
          }
          await removeDirWithRetry(resolvedJobTmpDir, {
            label: 'isolated-job-tmp',
            retries: wasAbrupt ? 8 : 5,
            delayMs: 220,
          });
        } finally {
          activeJobTmpDirs.delete(resolvedJobTmpDir);
        }
      };

      const onAbort = () => {
        aborted = true;
        terminateChildTree();
      };
      if (signal) signal.addEventListener('abort', onAbort, { once: true });

      const timer = setTimeout(() => {
        timedOut = true;
        terminateChildTree();
      }, timeoutMs);

      child.stdin.on('error', () => {});
      child.stdout.setEncoding('utf8');
      child.stdout.on('data', (chunk) => {
        if (stdout.length < 256_000) stdout += chunk;
      });
      child.stderr.setEncoding('utf8');
      child.stderr.on('data', (chunk) => {
        if (stderr.length < 8_000) stderr += chunk;
      });

      child.on('error', async (err) => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        if (signal) signal.removeEventListener('abort', onAbort);
        await cleanupJobTmp(true);
        reject(new Error(`渲染子进程启动失败: ${err.message}`));
      });

      child.on('close', async (code) => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        if (signal) signal.removeEventListener('abort', onAbort);
        await cleanupJobTmp(timedOut || aborted);
        if (aborted) {
          reject(new Error('渲染请求已取消，已中止渲染子进程。'));
          return;
        }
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

      child.stdin.end(serializedPayload);
    } catch (err) {
      if (child?.pid) {
        activeChildPids.delete(child.pid);
        killProcessTree(child.pid);
      }
      if (resolvedJobTmpDir) {
        activeJobTmpDirs.delete(resolvedJobTmpDir);
        removeDirWithRetry(resolvedJobTmpDir, { label: 'isolated-job-tmp-init', retries: 3, delayMs: 120 }).catch(() => {});
      }
      reject(err instanceof Error ? err : new Error(String(err)));
    }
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

export function createRenderServer({ enableAutoSweep = true } = {}) {
  fs.mkdirSync(VIDEO_TMP_DIR, { recursive: true });
  fs.mkdirSync(BROWSER_TMP_DIR, { recursive: true });

  const runSafeSweep = () => {
    if (sweepInProgress) return;
    sweepInProgress = true;
    sweepStaleRenderTempDirs()
      .catch((err) => {
        console.warn(`[ordo-render-worker-node] WARN: orphan temp sweep error: ${err?.message || err}`);
      })
      .finally(() => {
        sweepInProgress = false;
      });
  };

  let sweepTimer = null;
  if (enableAutoSweep) {
    setImmediate(runSafeSweep);
    sweepTimer = setInterval(runSafeSweep, ORPHAN_SWEEP_INTERVAL_MS);
    if (typeof sweepTimer.unref === 'function') sweepTimer.unref();
  }

  const server = http.createServer(async (req, res) => {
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
        engine: 'html-svg-cdp',
        engines: ['html-svg-cdp'],
        tmpDir: VIDEO_TMP_DIR,
        browserTmpDir: BROWSER_TMP_DIR,
      });
      return;
    }

    if (req.method === 'POST' && urlPath === '/internal/render/annotate-sheet') {
      const ac = new AbortController();
      res.on('close', () => {
        if (!res.writableEnded) ac.abort();
      });
      let release = null;
      try {
        const body = await readJsonBody(req);
        const timeoutMs = Number(process.env.RENDER_TIMEOUT_PROPS_MS || 25_000);
        const job = {
          mode: 'annotate_sheet',
          inputPath: body.inputPath ? assertSafePath(body.inputPath) : '',
          outputPath: body.outputPath ? assertSafePath(body.outputPath) : '',
        };
        release = await acquireRenderSlot(ac.signal);
        const result = await runIsolatedChild(job, timeoutMs, { signal: ac.signal });
        if (!res.writableEnded) sendJson(res, 200, result);
      } catch (err) {
        const infra = isInfraRenderError(err);
        if (!res.writableEnded) sendJson(res, infra ? 503 : 422, { ok: false, error: err?.message || String(err), isInfraError: infra });
      } finally {
        if (release) release();
      }
      return;
    }

    if (req.method === 'POST' && (urlPath === '/internal/render/qc' || urlPath === '/internal/render/preview' || urlPath === '/internal/render/scene')) {
      const ac = new AbortController();
      res.on('close', () => {
        if (!res.writableEnded) ac.abort();
      });
      let release = null;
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

        release = await acquireRenderSlot(ac.signal);
        const result = await runIsolatedChild(job, baseTimeoutMs, { signal: ac.signal });
        if (!res.writableEnded) sendJson(res, 200, result);
      } catch (err) {
        const infra = isInfraRenderError(err);
        if (!res.writableEnded) sendJson(res, infra ? 503 : 422, { ok: false, error: err?.message || String(err), isInfraError: infra });
      } finally {
        if (release) release();
      }
      return;
    }

    sendJson(res, 404, { ok: false, error: 'Not Found' });
  });

  server.on('close', () => {
    if (sweepTimer) {
      clearInterval(sweepTimer);
      sweepTimer = null;
    }
  });
  return server;
}

const isMain = process.argv[1] && path.resolve(process.argv[1]) === path.resolve(fileURLToPath(import.meta.url));
if (isMain) {
  const server = createRenderServer();
  let shuttingDown = false;
  const shutdown = (sig) => {
    if (shuttingDown) return;
    shuttingDown = true;
    for (const pid of [...activeChildPids]) {
      killProcessTree(pid);
    }
    activeChildPids.clear();
    server.close(() => process.exit(0));
    const forceTimer = setTimeout(() => process.exit(0), 2500);
    if (typeof forceTimer.unref === 'function') forceTimer.unref();
    console.log(`[ordo-render-worker-node] received ${sig}, shutting down cleanly`);
  };
  process.once('SIGTERM', () => shutdown('SIGTERM'));
  process.once('SIGINT', () => shutdown('SIGINT'));
  server.listen(PORT, HOST, () => {
    console.log(`[ordo-render-worker-node] listening on http://${HOST}:${PORT} (tmp=${VIDEO_TMP_DIR}, browserTmp=${BROWSER_TMP_DIR}, maxConcurrency=${MAX_CONCURRENT_JOBS})`);
  });
}
