/**
 * Headless Chromium / Edge CDP lifecycle, process tree cleanup, and POSIX-safe temp dir governance.
 */

import { spawn, spawnSync } from 'node:child_process';
import fs from 'node:fs';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';
import { pathToFileURL, fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const DEFAULT_RENDER_TMP_DIR = path.resolve(__dirname, '..', '..', '.local', 'video_tmp', 'browser_tmp');

export const LEAN_HEADLESS_BROWSER_FLAGS = Object.freeze([
  '--headless=new',
  '--disable-gpu',
  '--no-sandbox',
  '--disable-dev-shm-usage',
  '--force-device-scale-factor=1',
  '--hide-scrollbars',
  '--mute-audio',
  '--no-first-run',
  '--no-default-browser-check',
  '--disable-component-update',
  '--disable-background-networking',
  '--disable-sync',
  '--disable-extensions',
  '--disable-default-apps',
  '--disable-crash-reporter',
  '--disable-breakpad',
  '--metrics-recording-only',
  '--no-pings',
  '--disk-cache-size=1',
  '--media-cache-size=1',
  '--disable-client-side-phishing-detection',
  '--disable-domain-reliability',
  '--disable-background-timer-throttling',
  '--disable-features=OptimizationHints,MediaRouter,Translate,msEdgeEntityExtraction,PaintHolding,EdgeSmartScreen,EdgeCollections,EdgeSidebar',
]);

export function resolveRenderTmpDir() {
  const explicit = String(process.env.RENDER_TMP_DIR || '').trim();
  const fromVideoTmp = String(process.env.VIDEO_TMP_DIR || '').trim()
    ? path.join(path.resolve(process.env.VIDEO_TMP_DIR), 'browser_tmp')
    : '';
  const target = path.resolve(explicit || fromVideoTmp || DEFAULT_RENDER_TMP_DIR);
  fs.mkdirSync(target, { recursive: true });
  return target;
}

/**
 * On Linux/POSIX, Chromium creates `<TMPDIR>/org.chromium.Chromium.XXXXXX/SingletonSocket`
 * (47 extra bytes). Linux AF_UNIX sockaddr_un.sun_path max is 108 bytes (107 + NUL).
 * Keep TMPDIR inside tmpBase whenever safe (and always on Windows); if tmpBase overflows,
 * check fallbackTmpDir (os.tmpdir(), which may itself be overridden by an upstream long TMPDIR)
 * and hard-fallback to '/tmp' when needed, while --user-data-dir stays in tmpBase.
 */
export function isPosixSocketTmpSafe(dirPath) {
  const trimmed = String(dirPath || '').trim();
  if (!trimmed) return false;
  const probe = path.posix.join(trimmed, 'org.chromium.Chromium.XXXXXX', 'SingletonSocket');
  return Buffer.byteLength(probe, 'utf8') <= 104;
}

export function resolvePosixSafeTmpDir(tmpBase, platform = process.platform, fallbackTmpDir = os.tmpdir()) {
  if (platform === 'win32') return tmpBase;
  if (isPosixSocketTmpSafe(tmpBase)) return tmpBase;
  if (isPosixSocketTmpSafe(fallbackTmpDir)) return fallbackTmpDir;
  return '/tmp';
}

export function resolveBrowserBin() {
  const envBin = String(process.env.RENDER_BROWSER_BIN || '').trim();
  if (envBin && fs.existsSync(envBin)) return envBin;
  const candidates = process.platform === 'win32'
    ? [
        'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
        'C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe',
        'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
        'C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe',
      ]
    : [
        '/usr/bin/chromium',
        '/usr/bin/chromium-browser',
        '/usr/bin/google-chrome',
        '/usr/bin/google-chrome-stable',
      ];
  const found = candidates.find((p) => fs.existsSync(p));
  if (!found) {
    throw new Error('渲染服务未检测到可用的 headless Chromium / Chrome / Edge（可通过 RENDER_BROWSER_BIN 指定）。');
  }
  return found;
}

let _cachedFfmpegBin = null;

export async function resolveFfmpegBin() {
  if (_cachedFfmpegBin) return _cachedFfmpegBin;
  const envBin = String(process.env.FFMPEG_BIN || '').trim();
  if (envBin && fs.existsSync(envBin)) {
    _cachedFfmpegBin = envBin;
    return _cachedFfmpegBin;
  }
  try {
    const probe = spawnSync('ffmpeg', ['-version'], { stdio: 'ignore' });
    if (probe.status === 0) {
      _cachedFfmpegBin = 'ffmpeg';
      return _cachedFfmpegBin;
    }
  } catch {}
  try {
    const mod = await import('ffmpeg-static');
    const bin = mod?.default || '';
    if (bin && fs.existsSync(bin)) {
      _cachedFfmpegBin = bin;
      return _cachedFfmpegBin;
    }
  } catch {}
  _cachedFfmpegBin = 'ffmpeg';
  return _cachedFfmpegBin;
}

function findFreePort() {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.listen(0, '127.0.0.1', () => {
      const addr = srv.address();
      srv.close(() => resolve(addr.port));
    });
    srv.on('error', reject);
  });
}

async function waitForPageWs(port, timeoutMs = 25000, proc = null, getSpawnErr = null, getStderrTail = null) {
  const startedAt = Date.now();
  const deadline = startedAt + timeoutMs;
  let triedNewTarget = false;
  while (Date.now() < deadline) {
    const spawnErr = typeof getSpawnErr === 'function' ? getSpawnErr() : null;
    if (spawnErr) {
      throw new Error(`无头浏览器启动失败: ${spawnErr.message || spawnErr}`);
    }
    if (proc && (proc.exitCode !== null || proc.signalCode !== null)) {
      const fullStderr = typeof getStderrTail === 'function' ? getStderrTail().trim() : '';
      const fatalLine = fullStderr.split(/\r?\n/).find((line) => line.includes('FATAL:')) || '';
      const summary = fatalLine ? fatalLine.slice(0, 320) : fullStderr.slice(-240);
      throw new Error(`无头浏览器提前退出 (code=${proc.exitCode}, signal=${proc.signalCode})${summary ? `: ${summary}` : ''}`);
    }
    try {
      const res = await fetch(`http://127.0.0.1:${port}/json/list`, {
        signal: typeof AbortSignal.timeout === 'function' ? AbortSignal.timeout(2000) : undefined,
      });
      if (res.ok) {
        const list = await res.json();
        const page = list.find((t) => t.type === 'page' && t.webSocketDebuggerUrl);
        if (page) return page.webSocketDebuggerUrl;
        if (!triedNewTarget && Date.now() - startedAt > 1500) {
          triedNewTarget = true;
          try {
            const created = await fetch(`http://127.0.0.1:${port}/json/new?about:blank`, {
              method: 'PUT',
              signal: typeof AbortSignal.timeout === 'function' ? AbortSignal.timeout(2000) : undefined,
            });
            if (created.ok) {
              const target = await created.json();
              if (target?.webSocketDebuggerUrl) return target.webSocketDebuggerUrl;
            }
          } catch {}
        }
      }
    } catch {}
    await new Promise((r) => setTimeout(r, 100));
  }
  const tail = typeof getStderrTail === 'function' ? getStderrTail().trim().slice(-240) : '';
  throw new Error(`无头浏览器 CDP 端口连接超时 (port=${port})${tail ? `: ${tail}` : ''}`);
}

export class CdpClient {
  constructor(wsUrl) {
    this.ws = new WebSocket(wsUrl);
    this.nextId = 1;
    this.pending = new Map();
    this.listeners = new Map();
    this.eventWaiters = new Set();
    this.pageExceptions = [];
    this.closed = false;
  }
  _rejectAll(reason) {
    for (const [id, entry] of this.pending.entries()) {
      clearTimeout(entry.timer);
      this.pending.delete(id);
      entry.reject(new Error(reason));
    }
    for (const waiter of [...this.eventWaiters]) {
      waiter.cancel(new Error(reason));
    }
  }
  async open() {
    await new Promise((resolve, reject) => {
      this.ws.addEventListener('open', resolve, { once: true });
      this.ws.addEventListener('error', (e) => reject(e.error || new Error('CDP WebSocket error')), { once: true });
    });
    this.ws.addEventListener('close', () => {
      this.closed = true;
      this._rejectAll('CDP WebSocket 连接意外断开（浏览器可能已崩溃）');
    });
    this.ws.addEventListener('error', () => {
      this.closed = true;
      this._rejectAll('CDP WebSocket 通信错误');
    });
    this.ws.addEventListener('message', (ev) => {
      let msg;
      try {
        msg = JSON.parse(String(ev.data));
      } catch {
        return;
      }
      if (msg.id && this.pending.has(msg.id)) {
        const entry = this.pending.get(msg.id);
        clearTimeout(entry.timer);
        this.pending.delete(msg.id);
        if (msg.error) entry.reject(new Error(`${msg.error.code}: ${msg.error.message}`));
        else entry.resolve(msg.result);
      } else if (msg.method && this.listeners.has(msg.method)) {
        for (const fn of [...this.listeners.get(msg.method)]) fn(msg.params);
      }
    });
  }
  send(method, params = {}, timeoutMs = 30000) {
    const id = this.nextId++;
    return new Promise((resolve, reject) => {
      if (this.closed) {
        reject(new Error(`CDP 连接已关闭，无法发送 ${method}`));
        return;
      }
      const timer = setTimeout(() => {
        if (this.pending.delete(id)) {
          reject(new Error(`CDP 指令超时 (${method}, >${Math.round(timeoutMs / 1000)}s)`));
        }
      }, timeoutMs);
      if (typeof timer.unref === 'function') timer.unref();
      this.pending.set(id, { resolve, reject, timer });
      try {
        this.ws.send(JSON.stringify({ id, method, params }));
      } catch (err) {
        clearTimeout(timer);
        this.pending.delete(id);
        reject(err instanceof Error ? err : new Error(String(err)));
      }
    });
  }
  on(method, fn) {
    const arr = this.listeners.get(method) || [];
    arr.push(fn);
    this.listeners.set(method, arr);
  }
  waitEvent(method, timeoutMs = 15000) {
    return new Promise((resolve, reject) => {
      if (this.closed) {
        reject(new Error(`CDP 连接已关闭，无法等待事件 ${method}`));
        return;
      }
      let settled = false;
      const cleanup = () => {
        clearTimeout(timer);
        this.eventWaiters.delete(waiter);
        const arr = this.listeners.get(method);
        if (arr) {
          const next = arr.filter((fn) => fn !== handler);
          if (next.length > 0) this.listeners.set(method, next);
          else this.listeners.delete(method);
        }
      };
      const handler = (params) => {
        if (settled) return;
        settled = true;
        cleanup();
        resolve(params);
      };
      const timer = setTimeout(() => {
        if (settled) return;
        settled = true;
        cleanup();
        reject(new Error(`等待浏览器事件超时: ${method}`));
      }, timeoutMs);
      if (typeof timer.unref === 'function') timer.unref();
      const waiter = {
        cancel: (err) => {
          if (settled) return;
          settled = true;
          cleanup();
          reject(err);
        },
      };
      this.eventWaiters.add(waiter);
      this.on(method, handler);
    });
  }
  close() {
    this.closed = true;
    this._rejectAll('CDP 连接已关闭');
    try {
      this.ws.close();
    } catch {}
  }
}

export function formatCdpException(details) {
  if (!details) return '';
  const desc = details.exception?.description || details.exception?.value || details.text || 'JS 运行期异常';
  const loc = Number.isInteger(details.lineNumber) ? ` (line ${details.lineNumber + 1})` : '';
  return `${String(desc).trim().slice(0, 320)}${loc}`;
}

export async function evalChecked(cdp, params, label = 'Runtime.evaluate') {
  const res = await cdp.send('Runtime.evaluate', params);
  if (res?.exceptionDetails) {
    throw new Error(`场景 JS 执行失败 [${label}]: ${formatCdpException(res.exceptionDetails)}`);
  }
  return res;
}

function isFileUrlWithinDir(rawUrl, allowedRootDir) {
  try {
    const targetPath = path.resolve(fileURLToPath(rawUrl));
    const rootPath = path.resolve(allowedRootDir);
    const rel = path.relative(rootPath, targetPath);
    return rel === '' || (!rel.startsWith('..') && !path.isAbsolute(rel));
  } catch {
    return false;
  }
}

export function killProcessTree(pid) {
  const numPid = Number(pid);
  if (!Number.isInteger(numPid) || numPid <= 0) return;
  if (process.platform === 'win32') {
    try {
      spawnSync('taskkill', ['/F', '/T', '/PID', String(numPid)], {
        stdio: 'ignore',
        windowsHide: true,
        timeout: 8000,
      });
      return;
    } catch {}
  }
  try {
    process.kill(-numPid, 'SIGKILL');
    return;
  } catch {}
  try {
    process.kill(numPid, 'SIGKILL');
  } catch {}
}

function killBrowserTree(proc) {
  if (!proc || !proc.pid) return;
  killProcessTree(proc.pid);
  try {
    if (proc.exitCode === null && !proc.killed) {
      proc.kill('SIGKILL');
    }
  } catch {}
}

function waitForProcessExit(proc, timeoutMs = 2500) {
  if (!proc || proc.exitCode !== null || proc.signalCode !== null) {
    return Promise.resolve();
  }
  return new Promise((resolve) => {
    let settled = false;
    const done = () => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      proc.removeListener('close', done);
      proc.removeListener('exit', done);
      resolve();
    };
    const timer = setTimeout(done, timeoutMs);
    proc.once('close', done);
    proc.once('exit', done);
  });
}

export async function removeDirWithRetry(targetDir, { label = 'render-tmp', retries = 6, delayMs = 250 } = {}) {
  if (!targetDir || !fs.existsSync(targetDir)) return true;
  let lastErr = null;
  for (let attempt = 1; attempt <= retries; attempt += 1) {
    try {
      fs.rmSync(targetDir, { recursive: true, force: true });
      if (!fs.existsSync(targetDir)) return true;
    } catch (err) {
      lastErr = err;
    }
    if (attempt < retries) {
      await new Promise((r) => setTimeout(r, delayMs * attempt));
    }
  }
  if (fs.existsSync(targetDir)) {
    console.warn(`[ordo-render-worker-node] WARN: failed to remove ${label} (${targetDir}): ${lastErr?.message || 'still exists'}`);
    return false;
  }
  return true;
}

export async function withHeadlessPage(htmlContent, { width, height }, fn) {
  const browserBin = resolveBrowserBin();
  const tmpRoot = resolveRenderTmpDir();
  const dirPrefix = path.basename(tmpRoot).startsWith('ordo-') ? 'r-' : 'ordo-r-';
  const tmpBase = fs.mkdtempSync(path.join(tmpRoot, dirPrefix));
  let isolatedSocketTmp = '';
  let proc = null;
  let cdp = null;
  try {
    const profileDir = path.join(tmpBase, 'p');
    const htmlPath = path.join(tmpBase, 'scene.html');
    fs.mkdirSync(profileDir, { recursive: true });
    fs.writeFileSync(htmlPath, htmlContent, 'utf8');

    const safeTmpRoot = resolvePosixSafeTmpDir(tmpBase);
    let browserTmpEnv = safeTmpRoot;
    if (safeTmpRoot !== tmpBase && process.platform !== 'win32') {
      const candidateProbe = path.posix.join(safeTmpRoot, 'ordo-s-XXXXXX');
      if (isPosixSocketTmpSafe(candidateProbe)) {
        fs.mkdirSync(safeTmpRoot, { recursive: true });
        isolatedSocketTmp = fs.mkdtempSync(path.join(safeTmpRoot, 'ordo-s-'));
        browserTmpEnv = isolatedSocketTmp;
      }
    }

    const cdpReadyTimeoutMs = Math.max(
      5000,
      Math.min(45000, Number(process.env.RENDER_CDP_READY_TIMEOUT_MS) || 25000),
    );
    const launchAndWaitCdp = async (attempt) => {
      const attemptProfile = attempt === 1 ? profileDir : path.join(tmpBase, `p${attempt}`);
      fs.mkdirSync(attemptProfile, { recursive: true });
      const port = await findFreePort();
      const child = spawn(
        browserBin,
        [
          ...LEAN_HEADLESS_BROWSER_FLAGS,
          '--remote-debugging-address=127.0.0.1',
          `--remote-debugging-port=${port}`,
          `--window-size=${width},${height}`,
          `--user-data-dir=${attemptProfile}`,
          'about:blank',
        ],
        {
          stdio: ['ignore', 'ignore', 'pipe'],
          windowsHide: true,
          detached: process.platform !== 'win32',
          env: {
            ...process.env,
            TEMP: browserTmpEnv,
            TMP: browserTmpEnv,
            TMPDIR: browserTmpEnv,
            XDG_CONFIG_HOME: tmpBase,
            XDG_CACHE_HOME: tmpBase,
          },
        },
      );
      let browserSpawnErr = null;
      let browserStderrTail = '';
      child.on('error', (err) => {
        browserSpawnErr = err;
      });
      if (child.stderr) {
        child.stderr.setEncoding('utf8');
        child.stderr.on('data', (chunk) => {
          browserStderrTail = (browserStderrTail + chunk).slice(-8000);
        });
      }
      proc = child;
      return waitForPageWs(port, cdpReadyTimeoutMs, child, () => browserSpawnErr, () => browserStderrTail);
    };

    let wsUrl;
    try {
      wsUrl = await launchAndWaitCdp(1);
    } catch (firstErr) {
      if (!String(firstErr?.message || '').includes('CDP 端口连接超时')) {
        throw firstErr;
      }
      if (proc) {
        killBrowserTree(proc);
        await waitForProcessExit(proc, 2000);
        proc = null;
      }
      wsUrl = await launchAndWaitCdp(2);
    }
    cdp = new CdpClient(wsUrl);
    await cdp.open();

    // Block all outbound HTTP/HTTPS requests and any out-of-bounds file:// reads
    await cdp.send('Fetch.enable', {
      patterns: [{ urlPattern: 'http://*' }, { urlPattern: 'https://*' }, { urlPattern: 'file://*' }],
    });
    cdp.on('Fetch.requestPaused', (params) => {
      const reqUrl = String(params?.request?.url || '');
      if (reqUrl.toLowerCase().startsWith('file://') && isFileUrlWithinDir(reqUrl, tmpBase)) {
        cdp.send('Fetch.continueRequest', { requestId: params.requestId }).catch(() => {});
        return;
      }
      cdp.send('Fetch.failRequest', {
        requestId: params.requestId,
        errorReason: 'BlockedByClient',
      }).catch(() => {});
    });

    cdp.on('Runtime.exceptionThrown', (params) => {
      const msg = formatCdpException(params?.exceptionDetails);
      if (msg && cdp.pageExceptions.length < 16) {
        cdp.pageExceptions.push(msg);
      }
    });

    await cdp.send('Page.enable');
    await cdp.send('Runtime.enable');
    await cdp.send('Emulation.setDeviceMetricsOverride', {
      width,
      height,
      deviceScaleFactor: 1,
      mobile: false,
    });

    const loadDone = cdp.waitEvent('Page.loadEventFired', 15000);
    await cdp.send('Page.navigate', { url: pathToFileURL(htmlPath).href });
    await loadDone;

    await cdp.send('Runtime.evaluate', {
      expression: 'document.fonts ? document.fonts.ready.then(() => true) : true',
      awaitPromise: true,
    });

    return await fn(cdp);
  } finally {
    if (cdp) cdp.close();
    if (proc) {
      killBrowserTree(proc);
      await waitForProcessExit(proc, 2500);
      await new Promise((r) => setTimeout(r, process.platform === 'win32' ? 250 : 80));
    }
    await removeDirWithRetry(tmpBase, { label: 'html-render-tmp', retries: 6, delayMs: 220 });
    if (isolatedSocketTmp) {
      await removeDirWithRetry(isolatedSocketTmp, { label: 'html-render-socket-tmp', retries: 6, delayMs: 220 });
    }
  }
}
