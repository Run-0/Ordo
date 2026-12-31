import test from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

import { runSandboxJob } from '../core/sandbox_runner.mjs';
import {
  LEAN_HEADLESS_BROWSER_FLAGS,
  isHtmlSceneCode,
  resolveBrowserBin,
  resolvePosixSafeTmpDir,
  resolveRenderTmpDir,
  validateHtmlSceneSafety,
} from '../core/html_runner.mjs';
import { assertSafePath, runIsolatedChild, sweepStaleRenderTempDirs } from '../server.mjs';

test('HTML+CSS+SVG engine detection, offline security validator, and legacy Canvas 2D rejection', async () => {
  assert.equal(isHtmlSceneCode('<!doctype html><html><body>hi</body></html>'), true);
  assert.equal(isHtmlSceneCode('```html\n<div class="stage"></div>\n```'), true);
  assert.equal(isHtmlSceneCode('OrdoMotion.registerCue(0, () => {});'), true);
  assert.equal(isHtmlSceneCode('export default { render(ctx) {} };'), false);

  // POSIX AF_UNIX socket path length guard (Linux sun_path limit is 108 bytes)
  assert.equal(
    resolvePosixSafeTmpDir('/data/video_tmp/browser_tmp/ordo-j-123456/r-123456', 'linux'),
    '/data/video_tmp/browser_tmp/ordo-j-123456/r-123456',
  );
  assert.equal(
    resolvePosixSafeTmpDir(
      '/very/deep/host/workspace/path/ordo-v2/.local/video_tmp/browser_tmp/ordo-j-123456/r-123456',
      'linux',
      '/var/tmp',
    ),
    '/var/tmp',
  );
  // Even when upstream server.mjs / renderer_client.py overrides TMPDIR/TEMP/TMP to a long job_tmp_dir,
  // os.tmpdir() also exceeds 104B and must hard-fallback to '/tmp' instead of looping back.
  const longJobDir = '/very/deep/host/workspace/path/ordo-v2/.local/video_tmp/browser_tmp/ordo-j-123456';
  assert.equal(resolvePosixSafeTmpDir(`${longJobDir}/r-123456`, 'linux', longJobDir), '/tmp');
  const prevTmpEnv = { TEMP: process.env.TEMP, TMP: process.env.TMP, TMPDIR: process.env.TMPDIR };
  try {
    process.env.TEMP = longJobDir;
    process.env.TMP = longJobDir;
    process.env.TMPDIR = longJobDir;
    const resolved = resolvePosixSafeTmpDir(`${longJobDir}/r-123456`, 'linux');
    assert.equal(resolved, '/tmp');
    assert.ok(
      Buffer.byteLength(path.posix.join(resolved, 'ordo-s-XXXXXX', 'org.chromium.Chromium.XXXXXX', 'SingletonSocket'), 'utf8') <= 104,
    );
  } finally {
    for (const [k, v] of Object.entries(prevTmpEnv)) {
      if (v === undefined) delete process.env[k];
      else process.env[k] = v;
    }
  }
  assert.equal(
    resolvePosixSafeTmpDir('E:\\very\\deep\\windows\\path\\ordo-v2\\.local\\video_tmp\\browser_tmp\\ordo-j-123456\\r-123456', 'win32'),
    'E:\\very\\deep\\windows\\path\\ordo-v2\\.local\\video_tmp\\browser_tmp\\ordo-j-123456\\r-123456',
  );

  assert.throws(() => validateHtmlSceneSafety('<script src="https://evil.example/a.js"></script>'), /安全沙箱拦截/);
  assert.throws(() => validateHtmlSceneSafety('<script>fetch("https://evil.example")</script>'), /安全沙箱拦截/);
  assert.throws(() => validateHtmlSceneSafety('<iframe src="about:blank"></iframe>'), /安全沙箱拦截/);

  await assert.rejects(
    () => runSandboxJob({ mode: 'qc', code: 'export default { render(ctx) {} };', duration: 2.0 }),
    /旧版 Canvas 2D 格式/,
  );
});

test('HTML+CSS+SVG headless qc_and_preview renders cleanly, builds VLM anchor sheet, and catches DOM issues', async () => {
  const tmpDir = fs.mkdtempSync(path.join(resolveRenderTmpDir(), 'ordo-html-test-'));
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
    <div class="title">HTML + SVG 单轨渲染测试</div>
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
    assert.equal(res.keyframes.length, 6);
    assert.ok(fs.existsSync(res.contactSheetPath));
    assert.ok(fs.existsSync(res.vlmAnchorSheetPath));
    assert.ok(fs.existsSync(previewMp4) && fs.statSync(previewMp4).size > 2000);
    assert.equal(res.previewClip.width, 1280);
    assert.equal(res.previewClip.height, 720);
    assert.equal(res.sfxEvents.length, 1);

    // Standalone annotate_sheet mode (zero @napi-rs/canvas)
    const annotatedOut = path.join(tmpDir, 'annotated_copy.jpg');
    const annRes = await runSandboxJob({
      mode: 'annotate_sheet',
      inputPath: res.contactSheetPath,
      outputPath: annotatedOut,
    });
    assert.equal(annRes.ok, true);
    assert.ok(fs.existsSync(annotatedOut) && fs.statSync(annotatedOut).size > 4000);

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

    // Freeze-frame check catches static HTML
    const staticHtml = `<!doctype html><html><body style="background:#0B1221;color:#fff;">
      <div style="padding:120px;font-size:56px;">完全静止的 HTML 画面</div>
      <script>OrdoMotion.registerScene(() => {});</script>
    </body></html>`;
    const freezeRes = await runSandboxJob({
      mode: 'qc',
      code: staticHtml,
      width: 1920,
      height: 1080,
      duration: 2.0,
    });
    assert.equal(freezeRes.qcReport.passed, false);
    assert.ok(freezeRes.qcReport.issues.some((i) => i.code === 'FREEZE_FRAME'));

    // Host subtitle layer + CSS syntax error gate + hideSubtitles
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
    const hostRes = await runSandboxJob({
      mode: 'qc',
      code: noSubHtml,
      width: 1920,
      height: 1080,
      duration: 20.0,
      sampleTimes: [2.0, 5.9, 8.3, 12.0, 16.1, 18.8],
      subtitles: [
        { startSec: 0.0, endSec: 3.6, text: '第一句开头字幕' },
        { startSec: 3.6, endSec: 7.2, text: '第二句跨空档保留字幕' },
        { startSec: 9.4, endSec: 17.6, text: '末句延续到段尾字幕' },
      ],
      outputDir: tmpDir,
      styleMeta: { bgStops: ['#FBF8F1', '#F4EDE0'], accent: '#DC2626', textPrimary: '#1C1917', textSecondary: '#57534E' },
    });
    assert.equal(hostRes.qcReport.passed, true, JSON.stringify(hostRes.qcReport.issues));
    assert.ok(!hostRes.qcReport.issues.some((i) => i.code === 'SUBTITLE_MISSING'));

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
    assert.ok(cssRes.qcReport.issues.some((i) => i.code === 'CSS_SYNTAX_ERROR'));
    assert.ok(!cssRes.qcReport.issues.some((i) => i.code === 'SUBTITLE_MISSING'));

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
    assert.ok(!subIssues[0].userMessage.includes('box='), subIssues[0].userMessage);
    assert.ok(subIssues[0].fixHint.includes('#verdictBox') && subIssues[0].fixHint.includes('position:absolute'), subIssues[0].fixHint);
    assert.ok(subIssues[0].fixHint.includes('180px'), subIssues[0].fixHint);

    // Anti-hollow-card soft QC warning + non-card whiteboard_sketch primitives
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
    assert.ok(hollowRes.qcReport.warnings.some((w) => w.code === 'LAZY_CARD_LAYOUT'));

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

    // Remotion-inspired isolated cue sequence: cue 0 & cue 1 place huge text at the exact same coordinates,
    // and cue 0 intentionally defines an unscoped global class; engine must auto-hide cue 0 & disable its <style>
    // during cue 1 so zero ghosting or TEXT_OVERLAP occurs.
    const isolatedCuesHtml = `<!doctype html><html lang="zh-CN"><head><meta charset="UTF-8" /></head><body>
<!-- @ordo-backdrop-start -->
<style data-ordo-scope="backdrop">
  body { background: var(--bg); color: var(--ink); font-family: var(--font-sans); }
  #bgBar { position: absolute; left: 88px; right: 88px; bottom: 162px; height: 8px; background: var(--accent); transform-origin: left center; }
</style>
<div id="ordo-backdrop" class="ordo-backdrop"><div id="bgBar"></div></div>
<script>(() => {
  OrdoMotion.registerBackdrop((t, dur) => {
    document.getElementById('bgBar').style.transform = 'scaleX(' + OrdoMotion.clamp01(t / Math.max(0.5, dur)).toFixed(3) + ')';
  });
})();</script>
<!-- @ordo-backdrop-end -->

<!-- @ordo-cue-start:0 -->
<section data-ordo-cue="0" class="ordo-cue">
  <style>
    .shared-leak-class { position: absolute; left: 220px; top: 240px; font-size: 96px; font-weight: 900; color: var(--ink); }
  </style>
  <div class="shared-leak-class" data-role="title">没车祸</div>
</section>
<script>(() => {
  const sharedName = 'cue0';
  OrdoMotion.registerCue(0, (localT, cueDur, el) => {
    const p = OrdoMotion.easeOutCubic(OrdoMotion.seg(localT, 0, Math.min(0.6, cueDur)));
    el.querySelector('[data-role="title"]').style.transform = 'translateY(' + ((1 - p) * 32).toFixed(1) + 'px)';
    void sharedName;
  });
})();</script>
<!-- @ordo-cue-end:0 -->

<!-- @ordo-cue-start:1 -->
<section data-ordo-cue="1" class="ordo-cue">
  <style>
    [data-ordo-cue="1"] .shared-leak-class { position: absolute; left: 680px; top: 320px; font-size: 96px; font-weight: 900; color: var(--accent); }
  </style>
  <div class="shared-leak-class" data-role="timer">00:00</div>
</section>
<script>(() => {
  const sharedName = 'cue1';
  OrdoMotion.registerCue(1, (localT, cueDur, el) => {
    const mins = Math.round(OrdoMotion.lerp(0, 30, OrdoMotion.clamp01(localT / Math.max(0.2, cueDur))));
    el.querySelector('[data-role="timer"]').textContent = String(mins).padStart(2, '0') + ':00';
    void sharedName;
  });
})();</script>
<!-- @ordo-cue-end:1 -->
</body></html>`;
    const cueIsoRes = await runSandboxJob({
      mode: 'qc',
      code: isolatedCuesHtml,
      width: 1920,
      height: 1080,
      duration: 6.0,
      visualMode: 'architecture_flow',
      sampleTimes: [0.6, 1.5, 2.4, 3.6, 4.5, 5.4],
      subtitles: [
        { startSec: 0.0, endSec: 3.0, text: '前面明明没出车祸，怎么就堵上了？' },
        { startSec: 3.0, endSec: 6.0, text: '而且一堵就是半小时，毫无征兆。' },
      ],
      styleMeta: { bgStops: ['#070D1B', '#0B1221'], accent: '#10B981', textPrimary: '#F8FAFC', textSecondary: '#94A3B8' },
    });
    assert.equal(cueIsoRes.qcReport.passed, true, JSON.stringify(cueIsoRes.qcReport.issues));
    assert.ok(!cueIsoRes.qcReport.issues.some((i) => i.code === 'TEXT_OVERLAP'), JSON.stringify(cueIsoRes.qcReport.issues));
    assert.ok(
      cueIsoRes.qcReport.warnings.some((w) => w.code === 'MISSING_VISUAL_STAGE'),
      JSON.stringify(cueIsoRes.qcReport.warnings),
    );
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});

function measureDirBytesSafe(rootDir) {
  let total = 0;
  const walk = (dir) => {
    let entries = [];
    try { entries = fs.readdirSync(dir, { withFileTypes: true }); } catch { return; }
    for (const e of entries) {
      const full = path.join(dir, e.name);
      if (e.isDirectory()) walk(full);
      else {
        try { total += fs.statSync(full).size; } catch {}
      }
    }
  };
  if (fs.existsSync(rootDir)) walk(rootDir);
  return total;
}

function listOrphanBrowserPidsForDir(markerDir) {
  if (process.platform !== 'win32') return [];
  const escaped = markerDir.replace(/'/g, "''");
  try {
    const out = execFileSync(
      'powershell.exe',
      [
        '-NoProfile',
        '-Command',
        `Get-CimInstance Win32_Process | Where-Object { ($_.Name -eq 'chrome.exe' -or $_.Name -eq 'msedge.exe') -and $_.CommandLine -and $_.CommandLine.Contains('${escaped}') } | Select-Object -ExpandProperty ProcessId`,
      ],
      { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'], windowsHide: true },
    );
    return out.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
  } catch {
    return [];
  }
}

test('Browser profile bloat guard, non-C-drive tmpdir, timeout process-tree kill, and orphan sweep', async () => {
  // 1. Lean flags + Chrome-first priority on Windows + non-os.tmpdir() default
  for (const requiredFlag of [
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
  ]) {
    assert.ok(LEAN_HEADLESS_BROWSER_FLAGS.includes(requiredFlag), `Missing flag: ${requiredFlag}`);
  }
  const featuresFlag = LEAN_HEADLESS_BROWSER_FLAGS.find((f) => f.startsWith('--disable-features=')) || '';
  assert.ok(featuresFlag.includes('msEdgeEntityExtraction'), featuresFlag);
  assert.ok(featuresFlag.includes('OptimizationHints'), featuresFlag);

  if (process.platform === 'win32' && !process.env.RENDER_BROWSER_BIN) {
    const chromeStd = 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
    if (fs.existsSync(chromeStd)) {
      assert.equal(resolveBrowserBin().toLowerCase(), chromeStd.toLowerCase());
    }
  }
  const defaultTmpRoot = resolveRenderTmpDir();
  assert.notEqual(path.resolve(defaultTmpRoot).toLowerCase(), path.resolve(os.tmpdir()).toLowerCase());

  const testTmpBase = fs.mkdtempSync(path.join(defaultTmpRoot, 'ordo-cleanup-suite-'));
  const osTmpBefore = new Set(
    fs.readdirSync(os.tmpdir()).filter((n) => n.startsWith('ordo-html-render-')),
  );
  try {
    // 2. Normal isolated render: peak temp dir < 10 MB, 0 leftover dirs, 0 C-drive writes, 0 orphan browsers
    const quickHtml = `<!doctype html><html><body style="background:#0B1221;color:#fff;">
      <div id="m" style="padding:100px;font-size:64px;">0%</div>
      <script>OrdoMotion.registerScene((t, dur) => {
        document.getElementById('m').textContent = Math.round((t / Math.max(0.1, dur)) * 100) + '%';
      });</script>
    </body></html>`;
    let peakBytes = 0;
    const poller = setInterval(() => {
      const sz = measureDirBytesSafe(testTmpBase);
      if (sz > peakBytes) peakBytes = sz;
    }, 60);
    let normalRes;
    try {
      normalRes = await runIsolatedChild(
        { mode: 'qc', code: quickHtml, width: 1920, height: 1080, duration: 2.0 },
        30_000,
        { browserTmpDir: testTmpBase },
      );
    } finally {
      clearInterval(poller);
    }
    assert.equal(normalRes.ok, true);
    assert.ok(peakBytes < 10 * 1024 * 1024, `Peak temp dir exceeded 10MB: ${(peakBytes / 1048576).toFixed(2)} MB`);
    assert.deepEqual(fs.readdirSync(testTmpBase), [], 'Normal render leaked temp entries');
    assert.deepEqual(listOrphanBrowserPidsForDir(testTmpBase), [], 'Normal render leaked browser process');
    const osTmpAfter = fs.readdirSync(os.tmpdir()).filter((n) => n.startsWith('ordo-html-render-') && !osTmpBefore.has(n));
    assert.deepEqual(osTmpAfter, [], `Render unexpectedly wrote into os.tmpdir(): ${osTmpAfter.join(', ')}`);

    // 3. Forced timeout melt-down: kills child + browser tree on win32 and wipes temp dir cleanly
    const hangHtml = `<!doctype html><html><body style="background:#0B1221;color:#fff;">
      <div id="m" style="padding:100px;font-size:64px;">HANG</div>
      <script>OrdoMotion.registerScene(() => { const end = Date.now() + 20000; while (Date.now() < end) {} });</script>
    </body></html>`;
    await assert.rejects(
      () => runIsolatedChild(
        { mode: 'qc', code: hangHtml, width: 1920, height: 1080, duration: 2.0 },
        2_500,
        { browserTmpDir: testTmpBase },
      ),
      /单幕渲染超时/,
    );
    assert.deepEqual(fs.readdirSync(testTmpBase), [], 'Timed-out render leaked temp entries');
    assert.deepEqual(listOrphanBrowserPidsForDir(testTmpBase), [], 'Timed-out render leaked orphan browser process');

    // 4. Orphan sweeper removes stale dirs (> maxAgeMs) while preserving fresh & active dirs
    const sweepRoot = path.join(testTmpBase, 'sweep-root');
    const mockOsRoot = path.join(testTmpBase, 'mock-os-tmp');
    fs.mkdirSync(sweepRoot, { recursive: true });
    fs.mkdirSync(mockOsRoot, { recursive: true });
    const staleDir = path.join(sweepRoot, 'ordo-html-render-stale');
    const freshDir = path.join(sweepRoot, 'ordo-html-render-fresh');
    const activeDir = path.join(sweepRoot, 'ordo-html-render-active');
    const oldOsDir = path.join(mockOsRoot, 'ordo-html-render-legacy');
    for (const d of [staleDir, freshDir, activeDir, oldOsDir]) {
      fs.mkdirSync(d, { recursive: true });
      fs.writeFileSync(path.join(d, 'dummy.txt'), 'x');
    }
    const twentyMinAgo = new Date(Date.now() - 20 * 60 * 1000);
    fs.utimesSync(staleDir, twentyMinAgo, twentyMinAgo);
    fs.utimesSync(activeDir, twentyMinAgo, twentyMinAgo);
    fs.utimesSync(oldOsDir, twentyMinAgo, twentyMinAgo);

    const sweepRes = await sweepStaleRenderTempDirs({
      browserTmpDir: sweepRoot,
      osTmpDir: mockOsRoot,
      maxAgeMs: 10 * 60 * 1000,
      activeDirs: new Set([activeDir]),
    });
    assert.equal(sweepRes.removed, 2, JSON.stringify(sweepRes));
    assert.equal(sweepRes.failed, 0, JSON.stringify(sweepRes));
    assert.equal(fs.existsSync(staleDir), false);
    assert.equal(fs.existsSync(oldOsDir), false);
    assert.equal(fs.existsSync(freshDir), true);
    assert.equal(fs.existsSync(activeDir), true);
  } finally {
    fs.rmSync(testTmpBase, { recursive: true, force: true });
  }
});

test('JS runtime exceptions fail QC loudly, .ordo-cue is exempted from absBottom, and null startSec cues render', async () => {
  // 1. Runtime exception inside window.__renderAt must NOT silently pass QC
  const throwingHtml = `<!doctype html><html><body style="background:#0B1221;color:#fff;">
    <div id="ok" style="padding:100px;font-size:56px;">OK</div>
    <script>
      OrdoMotion.registerScene((t) => {
        if (t > 1.0) {
          const missing = null;
          missing.boom();
        }
        document.getElementById('ok').textContent = t.toFixed(1);
      });
    </script>
  </body></html>`;
  await assert.rejects(
    () => runSandboxJob({ mode: 'qc', code: throwingHtml, width: 1920, height: 1080, duration: 4.0 }),
    /场景 JS 执行失败|boom/,
  );

  // 2. Subtitle band intrusion inside .ordo-cue must NOT blame section.ordo-cue
  const cueBottomHtml = `<!doctype html><html><body style="background:#0B1221;color:#fff;">
    <!-- @ordo-backdrop-start -->
    <div id="ordo-backdrop" class="ordo-backdrop"></div>
    <script>(() => { OrdoMotion.registerBackdrop(() => {}); })();</script>
    <!-- @ordo-backdrop-end -->
    <!-- @ordo-cue-start:0 -->
    <section data-ordo-cue="0" class="ordo-cue">
      <div id="lowNote" style="position:relative;margin-top:960px;margin-left:120px;font-size:42px;">沉底误入字幕带</div>
    </section>
    <script>(() => {
      OrdoMotion.registerCue(0, (localT, cueDur, el) => {
        el.querySelector('#lowNote').style.transform = 'translateX(' + (localT * 12).toFixed(1) + 'px)';
      });
    })();</script>
    <!-- @ordo-cue-end:0 -->
  </body></html>`;
  const cueBottomRes = await runSandboxJob({
    mode: 'qc',
    code: cueBottomHtml,
    width: 1920,
    height: 1080,
    duration: 4.0,
    subtitles: [{ startSec: null, endSec: null, text: '底部字幕占位' }],
  });
  const subIssues = (cueBottomRes.qcReport.issues || []).filter((i) => i.code === 'SUBTITLE_BAND_POLLUTION');
  assert.ok(subIssues.length > 0, JSON.stringify(cueBottomRes.qcReport.issues));
  assert.ok(!subIssues[0].fixHint.includes('section.ordo-cue'), subIssues[0].fixHint);

  // 3. Direct layout tweak (<style id="ordo-user-layout-tweak">) shifts cue up cleanly without touching host subtitle
  const nudgedHtml = cueBottomHtml.replace(
    '</body>',
    `<style id="ordo-user-layout-tweak">
/*ORDO_LAYOUT:{"global":{"scale":1,"offsetX":0,"offsetY":-140},"cues":{}}*/
[data-ordo-cue] { translate: 0px -140px !important; scale: 1.00 !important; transform-origin: 50% 50% !important; }
</style></body>`,
  );
  const nudgedRes = await runSandboxJob({
    mode: 'qc',
    code: nudgedHtml,
    width: 1920,
    height: 1080,
    duration: 4.0,
    subtitles: [{ startSec: null, endSec: null, text: '底部字幕占位' }],
  });
  const nudgedSubIssues = (nudgedRes.qcReport.issues || []).filter((i) => i.code === 'SUBTITLE_BAND_POLLUTION');
  assert.equal(nudgedSubIssues.length, 0, JSON.stringify(nudgedRes.qcReport.issues));
});

test('Production mode requires explicit INTERNAL_TOKEN (BUG-11)', async () => {
  const { resolveInternalToken } = await import('../server.mjs');
  assert.equal(resolveInternalToken({ NODE_ENV: 'production', INTERNAL_TOKEN: 'prod-secret-token' }), 'prod-secret-token');
  assert.throws(
    () => resolveInternalToken({ NODE_ENV: 'production', INTERNAL_TOKEN: '' }),
    /INTERNAL_TOKEN/,
  );
  assert.equal(resolveInternalToken({ NODE_ENV: 'development' }), 'ordo-dev-internal-token-change-me');
});

test('Batch 2 P2/P3 guards: infra error classification, POSIX ordo-s sweep, CdpClient.waitEvent cleanup, unified theme tone, and blank subtitle QC', async () => {
  const { isInfraRenderError, sweepStaleRenderTempDirs } = await import('../server.mjs');
  const { CdpClient } = await import('../core/html_cdp_browser.mjs');
  const { resolveStyleTokens } = await import('../core/html_scene_doc.mjs');

  // BUG-12: infra errors vs scene code errors
  assert.equal(isInfraRenderError(new Error('渲染子进程异常退出 (exit=137)')), true);
  assert.equal(isInfraRenderError(new Error('渲染排队期间客户端已取消')), true);
  assert.equal(isInfraRenderError(new Error('WebSocket is not defined')), true);
  assert.equal(isInfraRenderError(new Error('安全沙箱拦截：禁止网络请求')), false);

  // BUG-13: POSIX sweep cleans stale ordo-s-* directories
  const fakeRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'ordo-p2-sweep-'));
  try {
    const stalePosixDir = path.join(fakeRoot, 'ordo-s-stale01');
    fs.mkdirSync(stalePosixDir, { recursive: true });
    const oldTime = new Date(Date.now() - 20 * 60 * 1000);
    fs.utimesSync(stalePosixDir, oldTime, oldTime);
    const res = await sweepStaleRenderTempDirs({
      browserTmpDir: '',
      osTmpDir: '',
      posixTmpDir: fakeRoot,
      platform: 'linux',
      maxAgeMs: 5 * 60 * 1000,
    });
    assert.equal(res.removed, 1);
    assert.equal(fs.existsSync(stalePosixDir), false);
  } finally {
    fs.rmSync(fakeRoot, { recursive: true, force: true });
  }

  // BUG-14: CdpClient.waitEvent removes listener on timeout & rejects immediately on _rejectAll
  const fakeCdp = Object.create(CdpClient.prototype);
  fakeCdp.pending = new Map();
  fakeCdp.listeners = new Map();
  fakeCdp.eventWaiters = new Set();
  fakeCdp.closed = false;
  const keepAlive = setTimeout(() => {}, 500);
  try {
    await assert.rejects(() => fakeCdp.waitEvent('Page.loadEventFired', 25), /等待浏览器事件超时/);
  } finally {
    clearTimeout(keepAlive);
  }
  assert.equal(fakeCdp.listeners.get('Page.loadEventFired'), undefined);
  assert.equal(fakeCdp.eventWaiters.size, 0);

  const pendingWait = fakeCdp.waitEvent('Page.frameStoppedLoading', 15000);
  assert.equal(fakeCdp.eventWaiters.size, 1);
  fakeCdp._rejectAll('CDP WebSocket 连接意外断开');
  await assert.rejects(() => pendingWait, /意外断开/);
  assert.equal(fakeCdp.eventWaiters.size, 0);
  assert.equal(fakeCdp.listeners.get('Page.frameStoppedLoading'), undefined);

  // BUG-17: unified tone -> isLight -> luminance > 0.55
  assert.equal(resolveStyleTokens({ bgStops: ['#DCE8F2', '#CBD8E6'] }).isLight, true);
  assert.equal(resolveStyleTokens({ tone: 'dark', bgStops: ['#FBF8F1', '#EDE5D5'] }).isLight, false);
  assert.equal(resolveStyleTokens({ isLight: true, bgStops: ['#0B1221', '#070D1B'] }).isLight, true);

  // BUG-26: whitespace-only subtitles do not trigger SUBTITLE_MISSING
  const cleanHtml = `<!doctype html><html><body style="background:#0B1221;color:#F8FAFC;">
    <div id="hero" style="padding:120px;font-size:64px;font-weight:700;">主舞台内容</div>
    <script>
      OrdoMotion.registerScene((t) => {
        document.getElementById('hero').style.transform = 'translateX(' + (t * 25).toFixed(1) + 'px)';
      });
    </script>
  </body></html>`;
  const blankSubRes = await runSandboxJob({
    mode: 'qc',
    code: cleanHtml,
    width: 1920,
    height: 1080,
    duration: 4.0,
    subtitles: [{ startSec: 0, endSec: 4, text: '   ' }],
  });
  const missingSubIssues = (blankSubRes.qcReport.issues || []).filter((i) => i.code === 'SUBTITLE_MISSING');
  assert.equal(missingSubIssues.length, 0, JSON.stringify(blankSubRes.qcReport.issues));
});

test('assertSafePath allows nested non-existent tmp paths, normalizes case on win32, and blocks traversal', () => {
  const base = fs.mkdtempSync(path.join(os.tmpdir(), 'ordo-safe-path-'));
  try {
    const nested = path.join(base, 'p_vproj_1', 's_vsc_1_abcd1234', 'attempt_1');
    const okPath = assertSafePath(nested, base);
    assert.ok(okPath.endsWith(path.join('p_vproj_1', 's_vsc_1_abcd1234', 'attempt_1')));

    if (process.platform === 'win32' && /^[A-Za-z]:/.test(base)) {
      const toggledBase = (base[0] === base[0].toLowerCase() ? base[0].toUpperCase() : base[0].toLowerCase()) + base.slice(1);
      const okCase = assertSafePath(nested, toggledBase);
      assert.ok(okCase.toLowerCase().startsWith(fs.realpathSync(base).toLowerCase()));
    }

    const outside = path.resolve(base, '..', 'escape_target');
    assert.throws(() => assertSafePath(outside, base), /共享临时目录边界/);
  } finally {
    fs.rmSync(base, { recursive: true, force: true });
  }
});

test('9:16 portrait render, cinematic blur-fade serif subtitles, sharedVisualCode, and VFX primitives pass QC', async () => {
  const tmpDir = fs.mkdtempSync(path.join(resolveRenderTmpDir(), 'ordo-portrait-test-'));
  try {
    const sharedMotif = `<script>
      window.OrdoSharedMotif = {
        drawEmber(ctx, x, y, r, t) {
          OrdoMotion.drawRadialGlow(ctx, x, y, r * (1 + 0.15 * Math.sin(t * 4)), '#F59E0B', 0.55);
        }
      };
    </script>`;
    const portraitHtml = `<!doctype html>
<html lang="zh-CN">
<head><style>
  body { background: #120E2E; color: var(--ink); font-family: var(--font-serif); }
  #cv { position: absolute; inset: 0; width: 1080px; height: 1920px; }
  .cap { position: absolute; top: 220px; left: 88px; right: 88px; text-align: center; font-size: 64px; font-weight: 700; }
</style></head>
<body>
  <canvas id="cv" width="1080" height="1920"></canvas>
  <div id="cap" class="cap">白烟里的蜡蒸气</div>
  <script>
    const cv = document.getElementById('cv');
    const ctx = cv.getContext('2d');
    const field = OrdoMotion.createParticleField(42, { xMin: 120, xMax: 960, yMin: 360, yMax: 1360, seed: 7 });
    OrdoMotion.mountAtmosphere({ halftone: true, vignette: true, glow: true, glowColor: '#F59E0B' });
    OrdoMotion.registerScene((t, dur) => {
      const vp = OrdoMotion.getViewport();
      ctx.clearRect(0, 0, vp.width, vp.height);
      OrdoMotion.drawSmokeRibbon(ctx, { t, originX: 540, originY: 1180, height: 460, width: 42, warmColor: 'rgba(251,146,60,0.34)' });
      OrdoMotion.drawParticles(ctx, field, t, { color: '#FBBF24' });
      window.OrdoSharedMotif.drawEmber(ctx, 540, 1180, 96, t);
      OrdoMotion.focusBlur('#cap', (1 - OrdoMotion.seg(t, 0, 0.5)) * 4, 1);
    });
  </script>
</body>
</html>`;
    const previewMp4 = path.join(tmpDir, 'portrait_preview.mp4');
    const res = await runSandboxJob({
      mode: 'qc_and_preview',
      code: portraitHtml,
      sharedVisualCode: sharedMotif,
      width: 1080,
      height: 1920,
      duration: 2.0,
      previewFps: 10,
      subtitles: [{ startSec: 0, endSec: 2.0, text: '当火苗触碰到这缕白烟，蜡烛重新燃烧' }],
      outputDir: tmpDir,
      previewOutputPath: previewMp4,
      styleMeta: {
        bgStops: ['#120E2E', '#21143E', '#0B081C'],
        accent: '#F59E0B',
        textPrimary: '#F5F1E8',
        subtitleStyle: 'cinematic_serif',
      },
    });
    assert.equal(res.ok, true);
    assert.equal(res.qcReport.passed, true, JSON.stringify(res.qcReport.issues));
    assert.equal(res.keyframes.length, 6);
    assert.ok(fs.existsSync(res.contactSheetPath));
    assert.ok(fs.existsSync(res.vlmAnchorSheetPath));
    assert.equal(res.previewClip.width, 720);
    assert.equal(res.previewClip.height, 1280);
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});
