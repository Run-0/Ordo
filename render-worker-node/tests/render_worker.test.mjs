import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

import { runSandboxJob } from '../core/sandbox_runner.mjs';
import { isHtmlSceneCode, validateHtmlSceneSafety } from '../core/html_runner.mjs';

test('HTML+CSS+SVG engine detection, offline security validator, and legacy Canvas 2D rejection', async () => {
  assert.equal(isHtmlSceneCode('<!doctype html><html><body>hi</body></html>'), true);
  assert.equal(isHtmlSceneCode('```html\n<div class="stage"></div>\n```'), true);
  assert.equal(isHtmlSceneCode('export default { render(ctx) {} };'), false);

  assert.throws(() => validateHtmlSceneSafety('<script src="https://evil.example/a.js"></script>'), /安全沙箱拦截/);
  assert.throws(() => validateHtmlSceneSafety('<script>fetch("https://evil.example")</script>'), /安全沙箱拦截/);
  assert.throws(() => validateHtmlSceneSafety('<iframe src="about:blank"></iframe>'), /安全沙箱拦截/);

  await assert.rejects(
    () => runSandboxJob({ mode: 'qc', code: 'export default { render(ctx) {} };', duration: 2.0 }),
    /旧版 Canvas 2D 格式/,
  );
});

test('HTML+CSS+SVG headless qc_and_preview renders cleanly, builds VLM anchor sheet, and catches DOM issues', async () => {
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
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});
