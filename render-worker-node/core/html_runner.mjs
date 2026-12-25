/**
 * Ordo V5 HTML + CSS + SVG Headless Render Engine (MIT, zero new npm deps).
 *
 * Uses native Node 22 WebSocket CDP client + system Edge/Chrome/Chromium (--disable-gpu)
 * piped directly to FFmpeg H.264. Enforces strict offline network blocking via CDP Fetch
 * and performs automated DOM bounding-box QC (overlap, safe-area overflow, subtitle band).
 */

import { spawn, spawnSync } from 'node:child_process';
import { once } from 'node:events';
import fs from 'node:fs';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';
import { pathToFileURL, fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const DEFAULT_RENDER_TMP_DIR = path.resolve(__dirname, '..', '..', '.local', 'video_tmp', 'browser_tmp');
const MOTION_RUNTIME_SOURCE = fs.readFileSync(path.join(__dirname, 'motion_runtime.js'), 'utf8');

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
function isPosixSocketTmpSafe(dirPath) {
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

function buildBeats(duration, bpm = 120, offsetMs = 0) {
  const safeBpm = Math.max(40, Math.min(240, Number(bpm) || 120));
  const step = 60 / safeBpm;
  const offsetSec = (Number(offsetMs) || 0) / 1000;
  let first = offsetSec % step;
  if (first < 0) first += step;
  const beats = [];
  for (let t = first; t <= duration + 1e-6; t += step) {
    beats.push(Number(t.toFixed(4)));
  }
  return beats.length ? beats : [0];
}

function resolveStyleTokens(meta = {}) {
  const m = meta && typeof meta === 'object' ? meta : {};
  const bgStops = Array.isArray(m.bgStops) && m.bgStops.length >= 2
    ? m.bgStops
    : ['#FBF8F1', '#F5EFE3', '#EDE5D5'];
  const firstBg = String(bgStops[0] || '#0B0F17').toLowerCase();
  const isLight = m.isLight === true
    || firstBg.startsWith('#f')
    || firstBg.startsWith('#e')
    || String(m.textPrimary || '').toLowerCase().startsWith('#1');
  if (isLight) {
    return Object.freeze({
      isLight: true,
      bgStops,
      ink: m.textPrimary || '#1C1917',
      muted: m.textSecondary || '#57534E',
      accent: m.accent || '#DC2626',
    });
  }
  return Object.freeze({
    isLight: false,
    bgStops,
    ink: m.textPrimary || '#F1F5F9',
    muted: m.textSecondary || '#94A3B8',
    accent: m.accent || '#F59E0B',
  });
}

const HTML_FORBIDDEN_PATTERNS = [
  { re: /<script[^>]+src\s*=/i, reason: '禁止引入外部 <script src>' },
  { re: /<link[^>]+href\s*=\s*['"]?https?:/i, reason: '禁止加载外部 <link> 资源' },
  { re: /url\(\s*['"]?https?:/i, reason: '禁止在 CSS 中引用外部 http(s) 资源' },
  { re: /\bfetch\s*\(|\bXMLHttpRequest\b|\bWebSocket\b|\bEventSource\b/, reason: '禁止网络请求' },
  { re: /\bwindow\.open\b|\bsendBeacon\b/, reason: '禁止弹窗或外发信标' },
  { re: /\beval\s*\(|\bnew\s+Function\b/, reason: '禁止动态代码执行（eval / new Function）' },
  { re: /\bimport\s*\(/, reason: '禁止动态 import()' },
  { re: /<iframe\b|<object\b|<embed\b/i, reason: '禁止嵌入 iframe / object / embed' },
];

export function stripMarkdownCodeFence(code) {
  let src = String(code || '').trim();
  src = src.replace(/^```(?:html|htm|js|javascript|mjs)?\s*/i, '').replace(/\s*```$/, '').trim();
  return src;
}

export function isHtmlSceneCode(code) {
  const src = stripMarkdownCodeFence(code);
  if (!src) return false;
  if (/^(?:<!doctype\s+html|<html\b|<div\b|<section\b|<main\b|<svg\b|<style\b)/i.test(src)) {
    return true;
  }
  return /\bOrdoMotion\.(?:registerScene|registerCue|registerBackdrop|registerSequence)\b|\bwindow\.__renderAt\b/.test(src);
}

export function validateHtmlSceneSafety(code) {
  const src = stripMarkdownCodeFence(code);
  if (!src) {
    throw new Error('HTML 场景代码不能为空。');
  }
  if (src.length > 64_000) {
    throw new Error('HTML 场景代码超过 64KB 上限。');
  }
  for (const rule of HTML_FORBIDDEN_PATTERNS) {
    if (rule.re.test(src)) {
      throw new Error(`安全沙箱拦截：${rule.reason}`);
    }
  }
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

async function resolveFfmpegBin() {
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

async function waitForPageWs(port, timeoutMs = 15000, proc = null, getSpawnErr = null, getStderrTail = null) {
  const deadline = Date.now() + timeoutMs;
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
      }
    } catch {}
    await new Promise((r) => setTimeout(r, 100));
  }
  throw new Error(`无头浏览器 CDP 端口连接超时 (port=${port})`);
}

class CdpClient {
  constructor(wsUrl) {
    this.ws = new WebSocket(wsUrl);
    this.nextId = 1;
    this.pending = new Map();
    this.listeners = new Map();
    this.pageExceptions = [];
    this.closed = false;
  }
  _rejectAll(reason) {
    for (const [id, entry] of this.pending.entries()) {
      clearTimeout(entry.timer);
      this.pending.delete(id);
      entry.reject(new Error(reason));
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
      const timer = setTimeout(() => reject(new Error(`等待浏览器事件超时: ${method}`)), timeoutMs);
      if (typeof timer.unref === 'function') timer.unref();
      const handler = (params) => {
        clearTimeout(timer);
        const arr = this.listeners.get(method) || [];
        this.listeners.set(method, arr.filter((fn) => fn !== handler));
        resolve(params);
      };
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

function formatCdpException(details) {
  if (!details) return '';
  const desc = details.exception?.description || details.exception?.value || details.text || 'JS 运行期异常';
  const loc = Number.isInteger(details.lineNumber) ? ` (line ${details.lineNumber + 1})` : '';
  return `${String(desc).trim().slice(0, 320)}${loc}`;
}

async function evalChecked(cdp, params, label = 'Runtime.evaluate') {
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

function safeJsonForScript(val) {
  return JSON.stringify(val ?? null).replace(/</g, '\\u003c');
}

export function validateHtmlCssSyntax(rawCode) {
  const src = stripMarkdownCodeFence(rawCode);
  const errors = [];
  const styleRe = /<style\b[^>]*>([\s\S]*?)<\/style>/gi;
  let match;
  let blockIdx = 0;
  while ((match = styleRe.exec(src)) !== null) {
    blockIdx += 1;
    // Strip CSS comments and quoted strings before checking bracket balance
    const css = match[1]
      .replace(/\/\*[\s\S]*?\*\//g, '')
      .replace(/"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'/g, '""');
    let paren = 0;
    let brace = 0;
    let bad = '';
    for (let i = 0; i < css.length; i++) {
      const ch = css[i];
      if (ch === '(') paren += 1;
      else if (ch === ')') {
        paren -= 1;
        if (paren < 0) {
          bad = `第 ${blockIdx} 个 <style> 块存在多余的右圆括号 ")"`;
          break;
        }
      } else if (ch === '{') brace += 1;
      else if (ch === '}') {
        brace -= 1;
        if (brace < 0) {
          bad = `第 ${blockIdx} 个 <style> 块存在多余的右花括号 "}"`;
          break;
        }
      }
    }
    if (!bad && paren > 0) {
      bad = `第 ${blockIdx} 个 <style> 块存在 ${paren} 个未闭合的左圆括号 "("（如 var(...) 漏写右括号），会导致后续样式失效`;
    } else if (!bad && brace > 0) {
      bad = `第 ${blockIdx} 个 <style> 块存在 ${brace} 个未闭合的左花括号 "{"，会导致样式表解析截断`;
    }
    if (bad) errors.push(bad);
  }
  return errors;
}

function wrapHtmlSceneDocument(rawCode, { width, height, duration, beats, styleMeta, subtitles, hideSubtitles = false }) {
  const src = stripMarkdownCodeFence(rawCode);
  const styleTokens = resolveStyleTokens(styleMeta);
  const mergedStyle = {
    ...(styleMeta && typeof styleMeta === 'object' ? styleMeta : {}),
    bgStops: styleMeta?.bgStops || styleTokens.bgStops,
    accent: styleMeta?.accent || styleTokens.accent,
    textPrimary: styleMeta?.textPrimary || styleTokens.ink,
    textSecondary: styleMeta?.textSecondary || styleTokens.muted,
  };

  const guardCss = `<style id="ordo-cpu-guard">
html, body { width: ${width}px !important; height: ${height}px !important; overflow: hidden !important; margin: 0 !important; padding: 0 !important; }
.ordo-backdrop, .ordo-cue { position: absolute; inset: 0; width: 100%; height: 100%; box-sizing: border-box; }
.ordo-backdrop { z-index: 1; }
.ordo-cue { z-index: 2; }
*, *::before, *::after { backdrop-filter: none !important; -webkit-backdrop-filter: none !important; transition: none !important; animation: none !important; }
</style>`;

  const bootScript = `<script id="ordo-motion-boot">
window.__ORDO_STYLE__ = ${safeJsonForScript(mergedStyle)};
window.__ORDO_SUBTITLES__ = ${safeJsonForScript(Array.isArray(subtitles) ? subtitles : [])};
window.__ORDO_HIDE_SUBTITLES__ = ${Boolean(hideSubtitles)};
window.__ORDO_DURATION__ = ${Number(duration) || 12};
window.__ORDO_BEATS__ = ${safeJsonForScript(Array.isArray(beats) ? beats : [])};
${MOTION_RUNTIME_SOURCE}
</script>`;

  // Isolated trailing stylesheet so LLM CSS typos or dark/light mismatches never break host subtitles.
  // The DOM node #ordo-host-subtitle-zone is created solely by motion_runtime.js (single source of truth, zero duplicate pills).
  const hostZoneDisplay = hideSubtitles ? 'none' : 'flex';
  const hostSubtitleBlock = `<style id="ordo-host-subtitle-style">
[data-ordo-subtitle="true"]:not([data-ordo-host-subtitle="true"]), .subtitle-zone:not(#ordo-host-subtitle-zone), #subtitlePill { display: none !important; visibility: hidden !important; opacity: 0 !important; }
#ordo-host-subtitle-zone { position: fixed !important; left: 0 !important; right: 0 !important; bottom: 34px !important; height: 96px !important; display: ${hostZoneDisplay} !important; align-items: center !important; justify-content: center !important; z-index: 2147483647 !important; pointer-events: none !important; margin: 0 !important; padding: 0 72px !important; box-sizing: border-box !important; }
#ordo-host-subtitle-pill { max-width: 1640px !important; padding: 14px 38px !important; border-radius: 999px !important; background: rgba(10, 15, 28, 0.90) !important; color: #F8FAFC !important; border: 1px solid rgba(248, 250, 252, 0.22) !important; box-shadow: 0 10px 30px rgba(0, 0, 0, 0.28) !important; font-family: var(--font-sans, "Noto Sans SC", "Microsoft YaHei", "PingFang SC", sans-serif) !important; font-size: 34px !important; font-weight: 700 !important; line-height: 1.25 !important; letter-spacing: 0.03em !important; white-space: nowrap !important; overflow: hidden !important; text-overflow: ellipsis !important; text-align: center !important; }
</style>`;

  const isFullDoc = /<!doctype\s+html|<html\b/i.test(src);
  if (isFullDoc) {
    let html = src;
    if (/<head\b[^>]*>/i.test(html)) {
      html = html.replace(/<head\b[^>]*>/i, (m) => `${m}\n${guardCss}\n${bootScript}`);
    } else if (/<body\b[^>]*>/i.test(html)) {
      html = html.replace(/<body\b[^>]*>/i, (m) => `<head>${guardCss}${bootScript}</head>\n${m}`);
    } else {
      html = `${guardCss}\n${bootScript}\n${html}`;
    }
    if (/<\/body\s*>/i.test(html)) {
      html = html.replace(/<\/body\s*>/i, `${hostSubtitleBlock}\n</body>`);
    } else {
      html = `${html}\n${hostSubtitleBlock}`;
    }
    return html;
  }

  return `<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=${width}, height=${height}, initial-scale=1.0" />
${guardCss}
${bootScript}
</head>
<body>
${src}
${hostSubtitleBlock}
</body>
</html>`;
}

async function withHeadlessPage(htmlContent, { width, height }, fn) {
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

    const port = await findFreePort();
    proc = spawn(
      browserBin,
      [
        ...LEAN_HEADLESS_BROWSER_FLAGS,
        `--remote-debugging-port=${port}`,
        `--window-size=${width},${height}`,
        `--user-data-dir=${profileDir}`,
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
    proc.on('error', (err) => {
      browserSpawnErr = err;
    });
    if (proc.stderr) {
      proc.stderr.setEncoding('utf8');
      proc.stderr.on('data', (chunk) => {
        browserStderrTail = (browserStderrTail + chunk).slice(-8000);
      });
    }

    const wsUrl = await waitForPageWs(port, 15000, proc, () => browserSpawnErr, () => browserStderrTail);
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

const DOM_INSPECT_SCRIPT = `(() => {
  function isVisible(el) {
    let cur = el;
    while (cur && cur.nodeType === 1) {
      const cs = window.getComputedStyle(cur);
      if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity || '1') <= 0.08) {
        return false;
      }
      cur = cur.parentElement;
    }
    return true;
  }
  function describeEl(el) {
    if (!el || el.nodeType !== 1) return '';
    const tag = (el.tagName || '').toLowerCase();
    const id = el.id ? '#' + el.id : '';
    const clsRaw = typeof el.className === 'string' ? el.className.trim() : '';
    const cls = clsRaw ? '.' + clsRaw.split(/\\s+/).slice(0, 1).join('.') : '';
    if (id && cls) return id + cls;
    if (id) return id;
    if (cls) return tag + cls;
    return tag;
  }
  function findPositionedBottomAncestor(el) {
    let cur = el;
    while (cur && cur.nodeType === 1 && cur !== document.body && cur !== document.documentElement) {
      const clsStr = typeof cur.className === 'string' ? cur.className : '';
      const isStageRoot = cur.id === 'stage'
        || cur.id === 'ordo-backdrop'
        || cur.hasAttribute('data-ordo-cue')
        || cur.hasAttribute('data-ordo-backdrop')
        || /\\b(?:stage|ordo-cue|ordo-backdrop)\\b/.test(clsStr);
      if (!isStageRoot) {
        const cs = window.getComputedStyle(cur);
        if (cs.position === 'absolute' || cs.position === 'fixed') {
          const bottomPx = parseFloat(cs.bottom);
          if (Number.isFinite(bottomPx) && bottomPx < 175) {
            return {
              selector: describeEl(cur),
              position: cs.position,
              bottom: cs.bottom,
            };
          }
        }
      }
      cur = cur.parentElement;
    }
    return null;
  }
  const boxes = [];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let node;
  while ((node = walker.nextNode())) {
    const txt = (node.nodeValue || '').replace(/\\s+/g, ' ').trim();
    if (!txt) continue;
    const parent = node.parentElement;
    if (!parent) continue;
    const tag = (parent.tagName || '').toUpperCase();
    if (tag === 'SCRIPT' || tag === 'STYLE' || tag === 'TITLE' || tag === 'DEFS') continue;
    if (!isVisible(parent)) continue;
    const range = document.createRange();
    range.selectNodeContents(node);
    const rects = range.getClientRects();
    let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    for (const r of rects) {
      if (r.width < 2 || r.height < 2) continue;
      if (r.left < minX) minX = r.left;
      if (r.top < minY) minY = r.top;
      if (r.right > maxX) maxX = r.right;
      if (r.bottom > maxY) maxY = r.bottom;
    }
    if (!Number.isFinite(minX) || (maxX - minX) < 2 || (maxY - minY) < 2) continue;
    const isHostSub = Boolean(parent.closest('[data-ordo-host-subtitle="true"]'));
    const isSub = Boolean(parent.closest('[data-ordo-subtitle="true"]'));
    const absBottom = (!isSub && !isHostSub) ? findPositionedBottomAncestor(parent) : null;
    const ownerEl = parent.closest('[id], [class]') || parent;
    boxes.push({
      text: txt.slice(0, 64),
      x: Math.round(minX),
      y: Math.round(minY),
      w: Math.round(maxX - minX),
      h: Math.round(maxY - minY),
      isSub,
      isHostSub,
      selector: absBottom?.selector || describeEl(ownerEl),
      absBottom,
    });
  }

  // Visual richness & anti-hollow-card inspection
  let svgGraphicCount = 0;
  let svgCoverageArea = 0;
  document.querySelectorAll('svg').forEach((svg) => {
    if (!isVisible(svg) || svg.closest('[data-ordo-subtitle="true"]')) return;
    const r = svg.getBoundingClientRect();
    if (r.width >= 120 && r.height >= 80) {
      const shapes = svg.querySelectorAll('path, circle, ellipse, rect, polygon, polyline, line');
      let visShapes = 0;
      shapes.forEach((sh) => {
        if (!isVisible(sh)) return;
        const sr = sh.getBoundingClientRect();
        if (sr.width >= 10 || sr.height >= 10) visShapes += 1;
      });
      svgGraphicCount += visShapes;
      if (visShapes >= 2) svgCoverageArea += r.width * r.height;
    }
  });
  let hasCanvas = false;
  document.querySelectorAll('canvas').forEach((cv) => {
    if (!isVisible(cv)) return;
    const r = cv.getBoundingClientRect();
    if (r.width >= 240 && r.height >= 140) hasCanvas = true;
  });
  let hollowCardCount = 0;
  const stageArea = Math.max(1, window.innerWidth * window.innerHeight);
  document.querySelectorAll('div, section, article').forEach((el) => {
    if (!isVisible(el) || el.closest('[data-ordo-subtitle="true"]')) return;
    const r = el.getBoundingClientRect();
    const area = r.width * r.height;
    if (area < 45000 || area > stageArea * 0.42 || r.height < 220) return;
    const cs = window.getComputedStyle(el);
    const hasBorder = (parseFloat(cs.borderTopWidth || '0') > 0 && cs.borderTopColor !== 'rgba(0, 0, 0, 0)')
      || (parseFloat(cs.borderLeftWidth || '0') > 0 && cs.borderLeftColor !== 'rgba(0, 0, 0, 0)');
    const hasBg = cs.backgroundColor && cs.backgroundColor !== 'rgba(0, 0, 0, 0)' && cs.backgroundColor !== 'transparent';
    if (!hasBorder && !hasBg) return;
    if (el.querySelector('svg, canvas, img')) return;
    let textArea = 0;
    for (const b of boxes) {
      if (b.isSub) continue;
      if (b.x >= r.left - 4 && b.x + b.w <= r.right + 4 && b.y >= r.top - 4 && b.y + b.h <= r.bottom + 4) {
        textArea += b.w * b.h;
      }
    }
    if (textArea > 0 && (textArea / area) < 0.16) {
      hollowCardCount += 1;
    }
  });
  return {
    boxes,
    visualStats: {
      svgGraphicCount,
      svgCoverageRatio: Number(Math.min(1, svgCoverageArea / stageArea).toFixed(3)),
      hasCanvas,
      hollowCardCount,
    },
  };
})()`;

function mergeSameLineBoxes(list) {
  if (!Array.isArray(list) || list.length <= 1) return Array.isArray(list) ? list : [];
  const sorted = [...list].sort((a, b) => (a.y - b.y) || (a.x - b.x));
  const groups = [];
  for (const box of sorted) {
    const bCy = box.y + box.h / 2;
    const match = groups.find((g) => {
      const gCy = g.y + g.h / 2;
      const sameRow = Math.abs(bCy - gCy) <= Math.max(14, Math.min(g.h, box.h) * 0.65);
      if (!sameRow) return false;
      const hGap = Math.max(0, box.x - (g.x + g.w), g.x - (box.x + box.w));
      const sameSelector = Boolean(g.selector && box.selector && g.selector === box.selector);
      return hGap <= 48 || sameSelector;
    });
    if (match) {
      const right = Math.max(match.x + match.w, box.x + box.w);
      const bottom = Math.max(match.y + match.h, box.y + box.h);
      match.x = Math.min(match.x, box.x);
      match.y = Math.min(match.y, box.y);
      match.w = right - match.x;
      match.h = bottom - match.y;
      match.text = `${match.text}${box.text}`.slice(0, 48);
      if (!match.absBottom && box.absBottom) match.absBottom = box.absBottom;
      if (!match.selector && box.selector) match.selector = box.selector;
    } else {
      groups.push({ ...box });
    }
  }
  return groups;
}

function evaluateDomQcSamples(samples, { width, height, hasSubtitles, hideSubtitles = false, cssSyntaxErrors = [], isLandscape, visualMode = 'auto', freezeDiffs, avgFrameMs, maxFrameMs }) {
  const issues = [];
  const warnings = [];
  const seenKeys = new Set();
  let capturedTextCount = 0;
  let hostSubVisibleCount = 0;

  for (const err of cssSyntaxErrors) {
    issues.push({
      code: 'CSS_SYNTAX_ERROR',
      userMessage: '样式代码存在括号未闭合的小错误，建议点一键修复自动补全',
      message: err,
      fixHint: err,
    });
  }

  for (const sample of samples) {
    const tLabel = sample.t.toFixed(2);
    const tShort = sample.t.toFixed(1);
    const allBoxes = sample.boxes || [];
    if (allBoxes.length > capturedTextCount) capturedTextCount = allBoxes.length;
    if (allBoxes.some((b) => b.isHostSub && b.y >= Math.round(height * 0.78) && b.y + b.h <= height - 4 && b.w > 10)) {
      hostSubVisibleCount += 1;
    }
    const nonSub = allBoxes.filter((b) => !b.isSub);

    // 1. Safe-area overflow (group fragmented inline text on same line)
    const overflowBoxes = nonSub.filter((b) => b.x < 10 || b.y < 10 || b.x + b.w > width - 10 || b.y + b.h > height - 10);
    for (const b of mergeSameLineBoxes(overflowBoxes)) {
      const key = `SAFE:${b.selector || b.text}:${Math.round(b.y / 24)}`;
      if (!seenKeys.has(key)) {
        seenKeys.add(key);
        const selPart = b.selector ? `, 元素=${b.selector}` : '';
        const fixMsg = `t=${tLabel}s 文字「${b.text}」超出画面安全区 (box=${b.x},${b.y},${b.w}x${b.h}${selPart})`;
        issues.push({
          code: 'SAFE_AREA_OVERFLOW',
          userMessage: `第 ${tShort} 秒：文字「${b.text}」贴近或超出画面边缘，建议往里收一点`,
          message: fixMsg,
          fixHint: fixMsg,
          boxes: [{ text: b.text, x: b.x, y: b.y, w: b.w, h: b.h }],
        });
      }
    }

    // 2. Subtitle band intrusion on 16:9 cinema (merge fragmented inline spans & report CSS root cause)
    if (isLandscape && hasSubtitles && !hideSubtitles) {
      const subBandBoxes = nonSub.filter((b) => b.y + b.h > height * 0.84);
      for (const b of mergeSameLineBoxes(subBandBoxes)) {
        const key = `SUBBAND:${b.selector || b.text}:${Math.round(b.y / 24)}`;
        if (!seenKeys.has(key)) {
          seenKeys.add(key);
          const selPart = b.selector ? `, 元素=${b.selector}` : '';
          const absHint = b.absBottom
            ? `；检测到 ${b.absBottom.selector} 使用了 position:${b.absBottom.position} (bottom:${b.absBottom.bottom})，它会无视父容器 padding-bottom:148px，请改为 bottom >= 180px 或取消绝对定位放回 Grid/Flex 正常流（不要只缩小字号）`
            : '';
          const fixMsg = `t=${tLabel}s 文字「${b.text}」侵入底部字幕带 (bottom=${b.y + b.h} > ${Math.round(height * 0.84)}, box=${b.x},${b.y},${b.w}x${b.h}${selPart})${absHint}`;
          issues.push({
            code: 'SUBTITLE_BAND_POLLUTION',
            userMessage: `第 ${tShort} 秒：文字「${b.text}」位置偏低，可能会被底部字幕挡住`,
            message: fixMsg,
            fixHint: fixMsg,
            boxes: [{ text: b.text, x: b.x, y: b.y, w: b.w, h: b.h }],
          });
        }
      }
    }

    // 3. Pairwise text overlap detection (non-subtitle visible text)
    for (let i = 0; i < nonSub.length; i++) {
      const a = nonSub[i];
      for (let j = i + 1; j < nonSub.length; j++) {
        const b = nonSub[j];
        const ox = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x);
        const oy = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y);
        if (ox <= 6 || oy <= 6) continue;
        const inter = ox * oy;
        const minArea = Math.max(1, Math.min(a.w * a.h, b.w * b.h));
        if (inter / minArea > 0.14) {
          const key = `OV:${a.text}|${b.text}`;
          if (!seenKeys.has(key)) {
            seenKeys.add(key);
            const selA = a.selector ? `[${a.selector}]` : '';
            const selB = b.selector ? `[${b.selector}]` : '';
            const fixMsg = `t=${tLabel}s 文字「${a.text}」${selA}与「${b.text}」${selB}发生重叠 (box=${a.x},${a.y},${a.w}x${a.h} vs ${b.x},${b.y},${b.w}x${b.h})`;
            issues.push({
              code: 'TEXT_OVERLAP',
              userMessage: `第 ${tShort} 秒：「${a.text}」与「${b.text}」两段文字有重叠`,
              message: fixMsg,
              fixHint: fixMsg,
              boxes: [
                { text: a.text, x: a.x, y: a.y, w: a.w, h: a.h },
                { text: b.text, x: b.x, y: b.y, w: b.w, h: b.h },
              ],
            });
          }
        }
      }
    }
  }

  // 4. Freeze-frame check (only if all frames across entire duration look identical)
  if (
    freezeDiffs.diff02_05 < 0.002 &&
    freezeDiffs.diff05_08 < 0.002 &&
    freezeDiffs.diff02_08 < 0.002
  ) {
    issues.push({
      code: 'FREEZE_FRAME',
      userMessage: '画面长时间几乎静止，建议增加随时间推进的动态变化',
      message: '画面在多个采样时刻几乎完全静止，请加入随 t 推进的动画变化。',
      fixHint: '画面在多个采样时刻几乎完全静止，请加入随 t 推进的动画变化。',
    });
  }

  // 5. Host subtitle visibility gate on 16:9 when subtitles are expected
  if (isLandscape && hasSubtitles && !hideSubtitles && hostSubVisibleCount === 0) {
    issues.push({
      code: 'SUBTITLE_MISSING',
      userMessage: '底部字幕未能正常显示，建议点一键修复恢复安全区布局',
      message: '底部托管字幕未在画面安全带内渲染显示，请检查样式是否污染全局布局。',
      fixHint: '底部托管字幕未在画面安全带内渲染显示，请检查样式是否污染全局布局。',
    });
  }

  // 6. Anti-hollow-card & visual stage richness soft warning (never blocks render, lets user 1-click fix)
  if (isLandscape && samples.length > 0) {
    const midSamples = samples.slice(1, Math.max(2, samples.length));
    const maxSvgShapes = Math.max(0, ...samples.map((s) => Number(s.visualStats?.svgGraphicCount || 0)));
    const anyCanvas = samples.some((s) => Boolean(s.visualStats?.hasCanvas));
    const maxHollowCards = Math.max(0, ...midSamples.map((s) => Number(s.visualStats?.hollowCardCount || 0)));
    const normMode = String(visualMode || 'auto').trim().toLowerCase();

    if (maxHollowCards >= 3 && maxSvgShapes < 4 && !anyCanvas) {
      const fixMsg = `检测到 ${maxHollowCards} 个大面积空心文字卡片且缺少 SVG/Canvas 动态图形主体。请彻底删除并排空心卡片网格，改用全屏无框动态舞台（<svg> / <canvas> 动态演进、OrdoMotion.camera 运镜、或 OrdoMotion.sketchLine 手绘笔迹）。`;
      warnings.push({
        code: 'LAZY_CARD_LAYOUT',
        userMessage: '画面偏像多个空心文字卡片，缺少真正的动态图形演进；建议点「一键按清单修复」改为无框动态舞台',
        message: fixMsg,
        fixHint: fixMsg,
      });
    } else if (
      (
        normMode === 'simulation_stage'
        || normMode === 'whiteboard_sketch'
        || normMode === 'architecture_flow'
        || normMode === 'geometry_proof'
        || normMode === 'timeline_journey'
        || normMode === 'editorial_infographic'
      ) && maxSvgShapes < 3 && !anyCanvas
    ) {
      const modeHintMap = {
        whiteboard_sketch: '请使用内联 <svg> 配合 OrdoMotion.sketchLine / sketchCircle / sketchArrow / drawStroke 逐笔画出可视化草图与标注',
        architecture_flow: '请使用全屏 <svg> 绘制分层拓扑节点、曲线连线与随时间流动的数据包脉冲，避免退化为静态文字方框',
        geometry_proof: '请使用全屏 <svg> 绘制坐标系网格、函数曲线或可变换向量/面积块，并用 drawStroke/spring 呈现几何推演',
        timeline_journey: '请使用宽幅 <svg> 绘制横向时间轴轨道、里程碑节点与推进游标，避免退化为多列静态文字卡片',
        editorial_infographic: '请使用占舞台 65%+ 面积的 <svg>/<canvas> 图表（瀑布条、折线图或排行柱图）并用细引线标注数据节点',
        simulation_stage: '请使用全屏 <svg> 或 <canvas> 绘制随时间 t 真实运动的物理/现象仿真舞台并搭配 OrdoMotion.camera 运镜',
      };
      const modeHint = modeHintMap[normMode] || modeHintMap.simulation_stage;
      const fixMsg = `本段镜头配方设定为 ${normMode}，但未检测到足够的 SVG/Canvas 动态图形主体（svgGraphicCount=${maxSvgShapes}）。${modeHint}，不要退化为纯文字卡片。`;
      warnings.push({
        code: 'MISSING_VISUAL_STAGE',
        userMessage: '本段设定为动态图形舞台，但目前偏纯文字；建议点「一键按清单修复」补足动态图形演绎',
        message: fixMsg,
        fixHint: fixMsg,
      });
    }
  }

  return {
    passed: issues.length === 0,
    engine: 'html-svg-cdp',
    issues,
    warnings,
    freezeDiffs,
    capturedTextCount,
    perfMetrics: {
      avgFrameMs: Number(avgFrameMs.toFixed(1)),
      maxFrameMs: Number(maxFrameMs.toFixed(1)),
      sampleCount: samples.length,
    },
  };
}

async function encodeFramesToMp4(cdp, { width, height, renderScale, fps, duration, outputPath, crf, preset, jpegQuality }) {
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

async function computeFreezeDiffsInBrowser(cdp, frameBase64List) {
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

async function buildContactSheetInBrowser(cdp, frameBase64List, labels = [], options = {}) {
  const fmt = String(options?.format || 'png').trim().toLowerCase();
  const mime = (fmt === 'jpeg' || fmt === 'jpg') ? 'image/jpeg' : 'image/png';
  const quality = Math.max(0.4, Math.min(0.95, Number(options?.quality || 85) / 100));
  const drawAnchors = Boolean(options?.visualAnchors);
  const expr = `(async () => {
    const frames = ${safeJsonForScript(frameBase64List)};
    const labels = ${safeJsonForScript(labels)};
    const drawAnchors = ${Boolean(drawAnchors)};
    const load = (b64) => new Promise((resolve, reject) => {
      const img = new Image();
      img.onload = () => resolve(img);
      img.onerror = () => reject(new Error('decode keyframe failed'));
      img.src = 'data:image/png;base64,' + b64;
    });
    const imgs = await Promise.all(frames.map(load));
    const count = Math.max(1, imgs.length);
    const isGrid = count >= 4;
    const cols = isGrid ? 3 : count;
    const rows = isGrid ? Math.ceil(count / cols) : 1;
    const sheetW = isGrid ? 1920 : 1080;
    const sheetH = isGrid ? 780 : 640;

    const cv = document.createElement('canvas');
    cv.width = sheetW; cv.height = sheetH;
    const sctx = cv.getContext('2d');
    sctx.fillStyle = '#0B1120';
    sctx.fillRect(0, 0, sheetW, sheetH);

    const gap = 16;
    const labelH = 30;
    const cellW = Math.floor((sheetW - gap * (cols + 1)) / cols);
    const cellH = Math.floor((sheetH - gap * (rows + 1)) / rows) - labelH;

    function drawVisualAnchors(dx, dy, dw, dh) {
      sctx.save();
      const xLeft = dx + Math.round((220 / 1920) * dw);
      const xMid = dx + Math.round(0.5 * dw);
      const xRight = dx + Math.round((1700 / 1920) * dw);
      const yMid = dy + Math.round((420 / 1080) * dh);
      const ySubWarn = dy + Math.round((840 / 1080) * dh);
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
      sctx.fillText('x=220', xLeft + 3, dy + 13);
      sctx.fillText('x=960', xMid + 3, dy + 13);
      sctx.fillText('y=420', dx + 4, yMid - 3);
      sctx.fillStyle = 'rgba(220, 38, 38, 0.92)';
      sctx.fillText('y=840 字幕区红线', dx + dw - 102, ySubWarn - 4);
      sctx.restore();
    }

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
      if (drawAnchors && src.width > src.height) {
        drawVisualAnchors(dx, dy, dw, dh);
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
      const cellW = Math.floor((sheetW - gap * (cols + 1)) / cols);
      const cellH = Math.floor((sheetH - gap * (rows + 1)) / rows) - labelH;
      const scale = Math.min(cellW / 1920, cellH / 1080);
      const dw = Math.round(1920 * scale);
      const dh = Math.round(1080 * scale);
      for (let i = 0; i < 6; i++) {
        const col = i % cols;
        const row = Math.floor(i / cols);
        const cellX = gap + col * (cellW + gap);
        const cellY = gap + row * (cellH + labelH + gap);
        const dx = cellX + Math.floor((cellW - dw) / 2);
        const dy = cellY + labelH + Math.floor((cellH - dh) / 2);
        const xLeft = dx + Math.round((220 / 1920) * dw);
        const xMid = dx + Math.round(0.5 * dw);
        const xRight = dx + Math.round((1700 / 1920) * dw);
        const yMid = dy + Math.round((420 / 1080) * dh);
        const ySubWarn = dy + Math.round((840 / 1080) * dh);
        sctx.save();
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
        sctx.fillText('x=220', xLeft + 3, dy + 13);
        sctx.fillText('x=960', xMid + 3, dy + 13);
        sctx.fillText('y=420', dx + 4, yMid - 3);
        sctx.fillStyle = 'rgba(220, 38, 38, 0.92)';
        sctx.fillText('y=840 字幕区红线', dx + dw - 102, ySubWarn - 4);
        sctx.restore();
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

  validateHtmlSceneSafety(job.code);
  const cssSyntaxErrors = validateHtmlCssSyntax(job.code);
  const htmlDoc = wrapHtmlSceneDocument(job.code, { width, height, duration, beats, styleMeta, subtitles, hideSubtitles });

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

    // QC (and optional qc_and_preview)
    const useSixFrameCinema = isLandscape || (Array.isArray(job.sampleTimes) && job.sampleTimes.length >= 4);
    const defaultFractions = useSixFrameCinema ? [0.12, 0.28, 0.45, 0.62, 0.78, 0.92] : [0.2, 0.5, 0.8];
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
      hasSubtitles: subtitles.length > 0,
      hideSubtitles,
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
