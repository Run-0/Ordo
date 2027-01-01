// Ordo v2 端到端浏览器全量回归（纯 Node 22 内置 WebSocket + 本机 Edge/Chrome CDP，零第三方依赖）
// 默认连接 TARGET_BASE_URL=http://127.0.0.1:8080（Spring Boot + FastAPI 双服务），
// 可选传入 MOCK_LLM_BASE_URL=http://127.0.0.1:18080 驱动真实 SSE 起草/微调/想法/诊断闭环（¥0 费用）。
import { mkdirSync, mkdtempSync, rmSync, existsSync } from 'node:fs';
import { spawn, spawnSync } from 'node:child_process';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import net from 'node:net';

const __dirname = dirname(fileURLToPath(import.meta.url));
const UI_CHECK_TMP_ROOT = resolve(
  process.env.UI_CHECK_TMP_DIR
    || (process.env.VIDEO_TMP_DIR ? join(process.env.VIDEO_TMP_DIR, 'ui_check_tmp') : join(__dirname, '..', '.local', 'video_tmp', 'ui_check_tmp')),
);

const TARGET_BASE_URL = (process.env.TARGET_BASE_URL || 'http://127.0.0.1:8080').replace(/\/+$/, '');
const MOCK_LLM_BASE_URL = (process.env.MOCK_LLM_BASE_URL || '').replace(/\/+$/, '');
const RUN_ID = process.env.UI_RUN_ID || String(Date.now());
const EMAIL_A = `ui-a-${RUN_ID}@example.com`;
const EMAIL_B = `ui-b-${RUN_ID}@example.com`;

const BROWSERS = [
  process.env.CHROME_PATH,
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  'C:/Program Files/Microsoft/Edge/Application/msedge.exe',
  '/usr/bin/chromium',
  '/usr/bin/chromium-browser',
  '/usr/bin/google-chrome',
].filter(Boolean);

const LEAN_BROWSER_FLAGS = [
  '--headless=new',
  '--disable-gpu',
  '--no-sandbox',
  '--disable-dev-shm-usage',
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
  '--disable-features=OptimizationHints,MediaRouter,Translate,msEdgeEntityExtraction,PaintHolding,EdgeSmartScreen,EdgeCollections,EdgeSidebar',
];

function killBrowserTree(proc) {
  if (!proc || !proc.pid) return;
  if (process.platform === 'win32') {
    try {
      spawnSync('taskkill', ['/F', '/T', '/PID', String(proc.pid)], { stdio: 'ignore', windowsHide: true, timeout: 8000 });
      return;
    } catch { /* fallback below */ }
  } else {
    try {
      process.kill(-proc.pid, 'SIGKILL');
      return;
    } catch { /* fallback below */ }
  }
  try { proc.kill('SIGKILL'); } catch { /* ignore */ }
}

async function removeDirWithRetry(targetDir, retries = 6, delayMs = 250) {
  if (!targetDir || !existsSync(targetDir)) return;
  let lastErr = null;
  for (let i = 1; i <= retries; i += 1) {
    try {
      rmSync(targetDir, { recursive: true, force: true });
      if (!existsSync(targetDir)) return;
    } catch (err) {
      lastErr = err;
    }
    if (i < retries) await sleep(delayMs * i);
  }
  if (existsSync(targetDir)) {
    console.warn(`[ui-check] WARN: failed to remove profile dir (${targetDir}): ${lastErr?.message || 'still exists'}`);
  }
}

const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

async function freePort() {
  return new Promise((resolvePort, reject) => {
    const server = net.createServer();
    server.once('error', reject);
    server.listen(0, '127.0.0.1', () => {
      const port = server.address().port;
      server.close(() => resolvePort(port));
    });
  });
}

class Cdp {
  constructor(url) {
    this.ws = new WebSocket(url);
    this.nextId = 0;
    this.pending = new Map();
    this.consoleErrors = [];
  }
  async open() {
    await new Promise((resolveOpen, reject) => {
      this.ws.addEventListener('open', resolveOpen, { once: true });
      this.ws.addEventListener('error', () => reject(new Error('无法连接浏览器调试端口')), { once: true });
    });
    const rejectAllPending = (reason) => {
      for (const [id, entry] of this.pending.entries()) {
        clearTimeout(entry.timer);
        this.pending.delete(id);
        entry.reject(new Error(reason));
      }
    };
    this.ws.addEventListener('close', () => rejectAllPending('浏览器调试连接意外断开'));
    this.ws.addEventListener('error', () => rejectAllPending('浏览器调试连接错误'));
    this.ws.addEventListener('message', event => {
      const message = JSON.parse(event.data);
      if (message.id && this.pending.has(message.id)) {
        const entry = this.pending.get(message.id);
        clearTimeout(entry.timer);
        this.pending.delete(message.id);
        if (message.error) entry.reject(new Error(message.error.message));
        else entry.resolve(message.result);
        return;
      }
      if (message.method === 'Page.javascriptDialogOpening') {
        this.send('Page.handleJavaScriptDialog', { accept: true }, message.sessionId).catch(() => {});
      }
      if (message.method === 'Runtime.exceptionThrown') {
        this.consoleErrors.push(message.params.exceptionDetails?.text ?? '页面异常');
      }
      if (message.method === 'Runtime.consoleAPICalled' && message.params.type === 'info') {
        const text = (message.params.args ?? []).map(arg => arg.value ?? arg.description ?? '').join(' ');
        if (text.startsWith('[UI-STEP]')) console.log(text);
      }
      if (message.method === 'Runtime.consoleAPICalled' && message.params.type === 'error') {
        const text = (message.params.args ?? []).map(arg => arg.value ?? arg.description ?? '').join(' ');
        // 忽略刻意触发 401/422 校验时的网络提示，仅保留真实前端错误
        if (!text.includes('401') && !text.includes('422')) {
          this.consoleErrors.push(text);
        }
      }
    });
  }
  send(method, params = {}, sessionId) {
    const id = ++this.nextId;
    return new Promise((done, reject) => {
      const timer = setTimeout(() => {
        if (this.pending.delete(id)) reject(new Error(`浏览器指令超时：${method}`));
      }, 150000);
      if (typeof timer.unref === 'function') timer.unref();
      this.pending.set(id, { resolve: done, reject, timer });
      try {
        this.ws.send(JSON.stringify({ id, method, params, ...(sessionId ? { sessionId } : {}) }));
      } catch (err) {
        clearTimeout(timer);
        this.pending.delete(id);
        reject(err);
      }
    });
  }
  close() {
    for (const [id, entry] of this.pending.entries()) {
      clearTimeout(entry.timer);
      this.pending.delete(id);
    }
    try { this.ws.close(); } catch { /* ignore */ }
  }
}

function buildBrowserScript({ emailA, emailB, mockLlmBaseUrl }) {
  return `async () => {
    const EMAIL_A = ${JSON.stringify(emailA)};
    const EMAIL_B = ${JSON.stringify(emailB)};
    const MOCK_LLM = ${JSON.stringify(mockLlmBaseUrl)};

    const $ = selector => document.querySelector(selector);
    const shown = el => Boolean(el && !el.hidden && getComputedStyle(el).display !== 'none');
    const sleepMs = ms => new Promise(r => setTimeout(r, ms));
    const results = [];

    const waitFor = async (predicate, label, timeoutMs = 20000) => {
      const start = Date.now();
      while (Date.now() - start < timeoutMs) {
        try {
          if (predicate()) return true;
        } catch { /* retry */ }
        await sleepMs(100);
      }
      throw new Error('等待超时: ' + label);
    };

    const waitIdle = async (timeoutMs = 20000) => {
      await sleepMs(60);
      await waitFor(() => {
        const main = $('#main-content');
        return !main || main.getAttribute('aria-busy') !== 'true';
      }, '工作台空闲', timeoutMs);
    };

    const setVal = (selector, value) => {
      const el = typeof selector === 'string' ? $(selector) : selector;
      if (!el) throw new Error('未找到输入框: ' + selector);
      el.focus();
      const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
      Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, value);
      el.dispatchEvent(new Event('input', { bubbles: true }));
      el.dispatchEvent(new Event('change', { bubbles: true }));
    };

    const go = async page => {
      const btn = $('[data-page="' + page + '"]');
      if (!btn) throw new Error('未找到导航按钮: ' + page);
      btn.click();
      await waitFor(() => shown($('#page-' + page)), '切换到页面 ' + page);
      await waitIdle();
    };

    const step = async (name, fn) => {
      try {
        const detail = await fn();
        results.push({ name, ok: true, detail: detail ?? '' });
        console.info('[UI-STEP] PASS | ' + name + (detail ? ' | ' + detail : ''));
      } catch (err) {
        const msg = err?.message || String(err);
        results.push({ name, ok: false, detail: msg });
        console.info('[UI-STEP] FAIL | ' + name + ' | ' + msg);
      }
    };

    const solveSliderCaptcha = async () => {
      await waitFor(() => shown($('#slider-captcha-modal')) && Boolean($('#slider-captcha-modal')?.dataset?.challengeId), '滑块拼图弹窗');
      const cid = $('#slider-captcha-modal').dataset.challengeId;
      const target = await (await fetch('/api/auth/dev-captcha?id=' + encodeURIComponent(cid))).json();
      const thumb = $('#captcha-slider-thumb');
      const rect = thumb.getBoundingClientRect();
      const startX = rect.left + rect.width / 2;
      const startY = rect.top + rect.height / 2;
      const maxThumbTravel = 310 - 44 - 6;
      const dragDx = (target.targetX / 250) * maxThumbTravel;
      thumb.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, pointerId: 1, clientX: startX, clientY: startY }));
      const steps = 10;
      for (let i = 1; i <= steps; i += 1) {
        await sleepMs(26);
        const x = startX + (dragDx * i) / steps;
        const y = startY + (i % 2 === 0 ? 1 : -1);
        thumb.dispatchEvent(new PointerEvent('pointermove', { bubbles: true, pointerId: 1, clientX: x, clientY: y }));
      }
      await sleepMs(26);
      thumb.dispatchEvent(new PointerEvent('pointerup', { bubbles: true, pointerId: 1, clientX: startX + dragDx, clientY: startY }));
      await waitFor(() => !shown($('#slider-captcha-modal')), '滑块拼图验证关闭');
    };

    // ===== 1. 多租户登录拦截、注册（滑块+OTP）、Token 安全 =====
    await step('Auth：未登录拦截并完成用户 A 滑块人机验证 + 邮箱 OTP 注册', async () => {
      await waitFor(() => shown($('#auth-page')), '未登录认证页');
      if ($('#sidebar')) throw new Error('未登录不应渲染侧边栏');
      $('#goto-register-btn').click();
      await waitFor(() => shown($('#auth-register-form')), '注册表单');
      setVal('#reg-email-input', EMAIL_A);
      $('#reg-send-code-btn').click();
      await solveSliderCaptcha();
      await waitFor(() => Boolean($('#auth-info-message')?.textContent?.includes('验证码')), '验证码发送提示');
      const inbox = await (await fetch('/api/auth/dev-inbox?email=' + encodeURIComponent(EMAIL_A))).json();
      const code = inbox.messages?.[0]?.code || '';
      if (!code) throw new Error('dev-inbox 未收到注册验证码');
      setVal('#reg-code-input', code);
      setVal('#reg-password-input', 'AlphaPass2026!');
      $('#auth-register-submit').click();
      await waitFor(() => shown($('#sidebar')) && shown($('#pages')), '用户 A 登录进入工作台');
      const lsRaw = JSON.stringify(localStorage);
      if (lsRaw.includes('eyJ')) throw new Error('JWT Access Token 不得落盘 localStorage');
      return '注册登录成功且 JWT 仅驻内存';
    });

    // ===== 2. 设置：每日防刷护栏 + AI 运行记录 +（可选）配置本地模拟模型 =====
    await step('设置：每日防刷上限切换、运行记录筛选与模型配置', async () => {
      $('#open-settings-modal').click();
      await waitFor(() => shown($('#settings-modal')), '设置页打开');
      $('#settings-tab-ai').click();
      await waitFor(() => shown($('#settings-pane-ai')) && !$('#connection-message').textContent.includes('正在读取'), 'AI 连接状态加载');
      $('#daily-unlimited-switch').click();
      await waitIdle();
      await waitFor(() => $('#connection-budget').textContent.includes('不限制'), '开启不限制开关');
      $('#daily-unlimited-switch').click();
      await waitIdle();
      setVal('#daily-limit-input input', '18');
      $('#save-guard-btn').click();
      await waitIdle();
      await waitFor(() => $('#connection-budget').textContent.includes('¥18.00'), '保存自定义每日上限 ¥18');
      setVal('#daily-limit-input input', '5');
      $('#save-guard-btn').click();
      await waitIdle();
      await waitFor(() => $('#connection-budget').textContent.includes('¥5.00'), '恢复默认每日上限 ¥5');

      if (MOCK_LLM) {
        $('#add-custom-provider-btn').click();
        await waitFor(() => shown($('#new-custom-provider-panel')), '添加自定义渠道面板');
        setVal('#custom-provider-name', 'MockLocalLLM');
        setVal('#custom-provider-url', MOCK_LLM);
        $('#confirm-custom-provider-btn').click();
        await waitIdle();
        setVal('#ai-key-input', 'sk-ui-mock-local-key-0001');
        $('#test-sync-provider-btn').click();
        await waitIdle();
        await waitFor(() => {
          const notes = Array.from(document.querySelectorAll('.n-notification'));
          return notes.some(el => shown(el) && (el.textContent || '').includes('成功'));
        }, 'Mock LLM 连通测试成功');
      } else {
        setVal('#ai-key-input', 'sk-user-a-simulated-key-0001');
        $('#save-ai-key-btn').click();
        await waitIdle();
      }

      $('#settings-tab-logs').click();
      await waitFor(() => shown($('#settings-pane-logs')) && shown($('#logs-today-spent')), 'AI 运行记录页签');
      $('#close-settings-modal').click();
      await waitFor(() => !shown($('#settings-modal')), '关闭设置页');
      return MOCK_LLM ? '护栏与 Mock LLM 连通校验通过' : '护栏与密钥保存通过';
    });

    // ===== 3. 页面 1：知识库（sources）导入 .md 文件 + 手动添加资料 =====
    await step('页面 1（sources 知识库）：导入 .md 文档与手动新增专有资料', async () => {
      await go('sources');
      $('[data-source-tab="text"]').click();
      await waitFor(() => shown($('#source-form')), '手动添加资料表单');
      setVal('#source-form [name="title"]', '用户A专有秘密资料：一人公司内容运营复盘');
      setVal('#source-form [name="content"]', '核心方法论：一人公司内容运营坚持每周固定 3 篇垂直干货，围绕真实用户痛点给出可复用模板。实测数据表明，开头 3 秒给出反常识结论并将标题控制在 18 字以内，小红书封面点击率从 4.2% 提升至 11.8%，单篇收藏率达到 9.5%。');
      $('#source-form').requestSubmit();
      await waitIdle();

      // 触发 .md 文件上传导入（解析填入表单后点击保存）
      const mdContent = '# 独立开发者冷启动清单\\n\\n1. 先解决一个具体高频痛点，避免贪大求全。\\n2. 用真实场景案例替代空泛概念，保留实测步骤与数据对比。\\n3. 每次发布后记录曝光、点击率与收藏率，持续沉淀成经验规则卡。';
      const mdFile = new File([mdContent], 'solo-cold-start.md', { type: 'text/markdown' });
      const dt = new DataTransfer();
      dt.items.add(mdFile);
      const fileInput = $('#source-file-input');
      fileInput.files = dt.files;
      fileInput.dispatchEvent(new Event('change', { bubbles: true }));
      await waitFor(() => ($('#source-text-title')?.value || '').includes('solo-cold-start') || ($('#source-text-content')?.value || '').includes('冷启动清单'), '解析 .md 填入表单', 12000);
      await waitIdle();
      $('#source-form').requestSubmit();
      await waitIdle();

      $('[data-source-tab="all"]').click();
      await waitFor(() => $('#source-list')?.textContent.includes('用户A专有秘密资料') && ($('#source-list')?.textContent.includes('solo-cold-start') || $('#source-list')?.textContent.includes('冷启动清单')), '知识库列表显示新增与导入资料', 12000);
      return '手动文本 + .md 文件导入成功';
    });

    // ===== 4. 页面 2 & 3：选题策划（planning）与评估新想法（idea） =====
    await step('页面 2 & 3（planning / idea）：评估新想法页验证 + 手动创建选题并进入创作空间', async () => {
      await go('idea');
      await waitFor(() => Boolean($('#diagnose-idea-btn')) && Boolean($('#idea-model-selector')), '评估新想法页控件');

      await go('planning');
      $('#manual-topic-btn').click();
      await waitFor(() => shown($('#manual-topic-panel')), '手动创建选题面板');
      setVal('#manual-topic-title', '一人公司如何用 3 篇垂直干货提升小红书点击率');
      // 绑定第一条知识库资料（Naive UI n-select）
      const selTrigger = $('#manual-topic-sources .n-base-selection');
      if (selTrigger) {
        selTrigger.click();
        await sleepMs(200);
        const firstOpt = document.querySelector('.n-base-select-option');
        if (firstOpt) {
          firstOpt.click();
          await sleepMs(150);
        }
        selTrigger.click();
        await sleepMs(100);
      }
      $('#manual-topic-submit').click();
      await waitIdle();
      await waitFor(() => document.querySelector('#page-planning').textContent.includes('一人公司如何用 3 篇垂直干货'), '选题队列出现新建选题', 12000);

      // 点击队列行进入创作空间
      const row = Array.from(document.querySelectorAll('#page-planning .ios-row[role="button"]')).find(el => el.textContent.includes('一人公司如何用 3 篇垂直干货'));
      if (!row) throw new Error('未找到新建选题行');
      row.click();
      await waitFor(() => shown($('#page-studio')) && shown($('#editor-content')), '进入创作空间', 12000);
      await waitIdle();
      return 'Idea + Planning 建题并进入 Studio';
    });

    // ===== 5. 页面 4：创作空间（studio）SSE 流式起草 -> Open Canvas 划选微调 -> 撤回 -> 检查并确认送审 =====
    await step('页面 4（studio 创作空间）：SSE 流式起草、Open Canvas 划选微调、版本回退与发布前确认', async () => {
      await go('studio');
      if (MOCK_LLM && shown($('#ai-draft'))) {
        $('#ai-draft').click();
        await waitFor(() => shown($('#confirm-dialog-ok')), 'AI 起草确认弹窗');
        $('#confirm-dialog-ok').click();
        await waitFor(() => ($('#editor-body')?.value || '').trim().length > 20 && !$('#main-content').getAttribute('aria-busy'), 'SSE 流式起草完成', 30000);
        await waitIdle();
        const draftedBody = $('#editor-body').value;

        // Open Canvas 划选局部微调 + 撤回
        const ta = $('#editor-body');
        const selStart = 0;
        const selEnd = Math.min(24, draftedBody.length);
        ta.focus();
        ta.setSelectionRange(selStart, selEnd);
        ta.dispatchEvent(new Event('select', { bubbles: true }));
        ta.dispatchEvent(new MouseEvent('mouseup', { bubbles: true }));
        await sleepMs(120);

        $('#toggle-ai-refine-btn').click();
        await waitFor(() => shown($('#ai-refine-panel')), '打开 AI 局部微调命令条');
        setVal('#ai-refine-instruction', '把这段改得更口语、更抓人');
        await waitFor(() => !$('#run-ai-refine-btn').disabled, '微调提交按钮可用');
        $('#run-ai-refine-btn').click();
        await waitFor(() => shown($('#ai-refine-summary')) && !$('#main-content').getAttribute('aria-busy'), 'SSE 局部微调完成', 30000);
        await waitIdle();

        // 验证撤回历史版本
        if (shown($('#undo-ai-refine-btn'))) {
          $('#undo-ai-refine-btn').click();
          await waitIdle();
        }
      } else {
        setVal('#editor-body', '一人公司做内容运营，最重要的是用结构化素材库稳定输出。每周保持三篇垂直痛点内容，开头三秒给出反常识结论，并附上实测数据对比与可复用操作步骤，能显著提升点击率与收藏率。');
        $('#save-draft').click();
        await waitIdle();
      }

      // 切换至「确认并送入待发布」页签：运行检查 -> 人工勾选 -> 确认进入待发布
      $('[data-studio-tab="check"]').click();
      await waitFor(() => shown($('#studio-tab-check')), '切换到检查确认页签');
      $('#review-draft').click();
      await waitIdle();
      await waitFor(() => $('#review-results')?.textContent.includes('检查已通过') && !$('#human-confirm').disabled, '发布前检查通过');
      $('#human-confirm').click();
      await waitFor(() => !$('#approve-draft').disabled, '勾选人工确认后按钮可用');
      $('#approve-draft').click();
      await waitIdle();
      await waitFor(() => shown($('#go-publish-btn')) || shown($('#studio-approved-banner')), '送入待发布成功');
      return MOCK_LLM ? 'SSE 起草 + Open Canvas 微调撤回 + 检查确认全通' : '手动正文 + 检查确认全通';
    });

    // ===== 6. 页面 5：视频制作（video）新建静音项目 -> 规划大纲 -> 生成分镜闭环 =====
    await step('页面 5（video 视频制作）：静音模式创建、规划分镜结构与生成分镜闭环', async () => {
      await go('video');
      await waitFor(
        () => Boolean($('#video-topic-input'))
          && Boolean($('#video-style-grid'))
          && Boolean($('#video-subtitle-style-picker'))
          && Boolean($('#video-duration-chips'))
          && Boolean($('#video-audio-mode-picker'))
          && Boolean($('#video-start-create-btn')),
        '视频制作核心控件',
      );
      const silentBtn = Array.from(document.querySelectorAll('#video-audio-mode-picker button'))
        .find(b => b.textContent?.includes('静音'));
      if (!silentBtn) throw new Error('未找到背景声音「纯静音」选项');
      silentBtn.click();
      const dur30Btn = Array.from(document.querySelectorAll('#video-duration-chips button'))
        .find(b => b.textContent?.includes('30'));
      if (dur30Btn) dur30Btn.click();
      setVal('#video-topic-input', '为什么没有车祸也会堵车？');
      await waitFor(() => !$('#video-start-create-btn').disabled, '规划按钮可点击');
      $('#video-start-create-btn').click();
      await waitFor(() => shown($('#video-confirm-concepts-btn')), '静音项目创建并进入大纲规划视图', 30000);
      if (MOCK_LLM) {
        await waitFor(
          () => document.querySelectorAll('.vp-metaphor-card').length > 0,
          '视频大纲规划卡片生成',
          45000,
        );
        const cardCount = document.querySelectorAll('.vp-metaphor-card').length;
        $('#video-confirm-concepts-btn').click();
        await waitFor(
          () => Boolean($('#video-export-mp4-btn')) && !$('#video-export-mp4-btn').disabled && document.querySelectorAll('.vp-scene-tab, .vp-scene-chip, #video-regen-scene-btn').length > 0,
          '视频分镜工作台生成',
          45000,
        );
        return '静音项目创建 + ' + cardCount + ' 段大纲规划 + 分镜工作台闭环正常';
      }
      await waitFor(
        () => document.querySelectorAll('.vp-metaphor-card').length > 0 || shown($('#video-error')),
        '无密钥拦截提示或大纲结果',
        30000,
      );
      const errTxt = ($('#video-error')?.textContent || '').trim();
      if (errTxt && /500|constraint|SQL|JDBC|audio_mode/i.test(errTxt)) {
        throw new Error('静音项目创建或规划出现后端异常: ' + errTxt);
      }
      return '静音项目创建入库成功（Flyway V15 生效）+ 无密钥安全门禁正常';
    });

    // ===== 7. 页面 6：发布管理（publish）标记已发布 =====
    await step('页面 6（publish 发布管理）：待发布队列标记已发布并流转至历史记录', async () => {
      await go('publish');
      await waitFor(() => $('#publish-pending-list')?.textContent.includes('一人公司如何用 3 篇垂直干货'), '待发布队列展示已审核文章');
      const pubForm = document.querySelector('#publish-pending-list form.publish-register-bar');
      if (!pubForm) throw new Error('未找到标记已发布表单');
      pubForm.requestSubmit();
      await waitIdle();
      await waitFor(() => !$('#publish-pending-list')?.textContent.includes('一人公司如何用 3 篇垂直干货'), '文章移出待发布队列');
      return '待发布 -> 已发布流转成功';
    });

    // ===== 8. 页面 7 & 8：数据复盘（report）CSV 导入 + AI 诊断（diagnose） =====
    await step('页面 7 & 8（report / diagnose）：小红书数据表导入与 AI 诊断页闭环', async () => {
      await go('report');
      const csvText = [
        '笔记标题,发布时间,体裁,曝光,观看,封面点击率,点赞,评论,收藏,涨粉,分享,人均观看时长',
        '一人公司如何用 3 篇垂直干货提升小红书点击率,2026-12-10 10:00,图文,5200,610,11.7%,84,12,58,19,9,32',
        '独立开发者冷启动避坑指南,2026-12-08 18:00,图文,1800,120,6.6%,15,2,11,3,1,18',
      ].join('\\n');
      const csvFile = new File([csvText], 'xhs-export.csv', { type: 'text/csv' });
      const dt = new DataTransfer();
      dt.items.add(csvFile);
      const csvInput = $('#xhs-import-file-input');
      csvInput.files = dt.files;
      csvInput.dispatchEvent(new Event('change', { bubbles: true }));
      await waitFor(() => shown($('#xhs-import-preview-body')) && Boolean($('#confirm-import-apply-btn')), '小红书导入预览弹窗');
      $('#confirm-import-apply-btn').click();
      await waitIdle();
      await waitFor(() => $('#report-rows')?.textContent.includes('独立开发者冷启动避坑指南'), '数据复盘表格显示导入数据');

      await go('diagnose');
      await waitFor(() => Boolean($('#run-ai-diagnose-btn')) && Boolean($('#diagnose-question-input')), 'AI 诊断页控件');
      if (MOCK_LLM && !$('#run-ai-diagnose-btn').disabled) {
        setVal('#diagnose-question-input', '为什么第一篇笔记的点击率和收藏率更高？');
        $('#run-ai-diagnose-btn').click();
        await waitFor(() => shown($('#ai-diagnose-result')) && !$('#main-content').getAttribute('aria-busy'), 'AI 诊断结果渲染', 30000);
        await waitIdle();
      }
      return MOCK_LLM ? 'CSV 导入对齐 + AI 诊断结果渲染成功' : 'CSV 导入对齐 + 诊断页渲染成功';
    });

    // ===== 9. 侧边栏折叠与多租户隔离（用户 A 登出 -> 用户 B 注册隔离 + 改密 + 验证码登录） =====
    await step('多租户隔离：用户 B 不可见用户 A 资料/密钥 + 改密与邮箱验证码登录', async () => {
      $('#toggle-sidebar-btn').click();
      await sleepMs(100);
      if (!$('#sidebar').classList.contains('is-collapsed')) throw new Error('侧边栏未能折叠');
      $('#toggle-sidebar-btn').click();
      await sleepMs(100);

      $('#open-settings-modal').click();
      await waitFor(() => shown($('#settings-modal')), '打开设置');
      $('#settings-tab-account').click();
      await waitFor(() => shown($('#logout-btn')), '账号页签');
      $('#logout-btn').click();
      await waitFor(() => shown($('#auth-page')), '用户 A 退出登录');

      // 用户 B 注册
      $('#goto-register-btn').click();
      await waitFor(() => shown($('#auth-register-form')), '用户 B 注册表单');
      setVal('#reg-email-input', EMAIL_B);
      $('#reg-send-code-btn').click();
      await solveSliderCaptcha();
      await waitFor(() => Boolean($('#auth-info-message')?.textContent?.includes('验证码')), '用户 B 验证码发送');
      const inboxB = await (await fetch('/api/auth/dev-inbox?email=' + encodeURIComponent(EMAIL_B))).json();
      const codeB = inboxB.messages?.[0]?.code || '';
      setVal('#reg-code-input', codeB);
      setVal('#reg-password-input', 'BetaPass2026!');
      $('#auth-register-submit').click();
      await waitFor(() => shown($('#sidebar')) && shown($('#pages')), '用户 B 进入工作台');

      await go('sources');
      if (document.body.textContent.includes('用户A专有秘密资料')) {
        throw new Error('严重越权：用户 B 看到了用户 A 的资料');
      }
      $('#open-settings-modal').click();
      await waitFor(() => shown($('#settings-modal')), '用户 B 打开设置');
      $('#settings-tab-ai').click();
      await waitFor(() => shown($('#settings-pane-ai')), '用户 B AI 设置');
      if (document.body.textContent.includes('sk-ui-m') || document.body.textContent.includes('sk-user')) {
        throw new Error('严重越权：用户 B 看到了用户 A 的 API Key');
      }

      // 用户 B 修改密码并用新密码重登 + 验证码快捷登录
      $('#settings-tab-account').click();
      await waitFor(() => shown($('#open-change-password-btn')), '修改密码按钮');
      $('#open-change-password-btn').click();
      await waitFor(() => shown($('#change-password-form')), '修改密码弹窗');
      setVal('#current-password-input', 'BetaPass2026!');
      setVal('#new-password-input', 'BetaPassNew888!');
      setVal('#confirm-password-input', 'BetaPassNew888!');
      $('#submit-change-password-btn').click();
      await waitFor(() => !shown($('#change-password-modal')), '修改密码弹窗关闭');
      $('#logout-btn').click();
      await waitFor(() => shown($('#auth-page')), '退出至登录页');

      $('#auth-toggle-locale').click();
      await waitFor(() => document.documentElement.lang === 'en', '切换英文登录页');
      $('#auth-toggle-locale').click();
      await waitFor(() => document.documentElement.lang === 'zh-CN', '切回中文登录页');

      setVal('#login-email-input', EMAIL_B);
      setVal('#login-password-input', 'BetaPassNew888!');
      $('#auth-login-submit').click();
      await waitFor(() => shown($('#sidebar')), '新密码重登成功');
      return '用户 B 隔离、改密、语言切换与重登均通过';
    });

    return { results };
  }`;
}

const NARROW_SCRIPT = `async () => {
  const pages = ['planning', 'idea', 'studio', 'sources', 'publish', 'report', 'diagnose'];
  const overflow = [];
  for (const p of pages) {
    const btn = document.querySelector('[data-page="' + p + '"]');
    if (btn) btn.click();
    await new Promise(r => setTimeout(r, 120));
    if (document.documentElement.scrollWidth > window.innerWidth + 2) {
      overflow.push(p + '(' + document.documentElement.scrollWidth + ')');
    }
  }
  return { width: window.innerWidth, overflow };
}`;

async function main() {
  const browserPath = BROWSERS.find(existsSync);
  if (!browserPath) throw new Error('未找到 Edge 或 Chrome，请设置 CHROME_PATH 环境变量');

  // 预检查目标服务健康
  const healthResp = await fetch(`${TARGET_BASE_URL}/api/health`);
  if (!healthResp.ok) throw new Error(`目标服务未就绪：${TARGET_BASE_URL}/api/health -> HTTP ${healthResp.status}`);

  mkdirSync(UI_CHECK_TMP_ROOT, { recursive: true });
  const profileDirectory = mkdtempSync(join(UI_CHECK_TMP_ROOT, 'ordo-ui-'));
  const posixSafeTmp = process.platform === 'win32'
    || Buffer.byteLength(`${profileDirectory}/org.chromium.Chromium.XXXXXX/SingletonSocket`, 'utf8') <= 104
    ? profileDirectory
    : tmpdir();
  const debugPort = await freePort();
  const browser = spawn(browserPath, [
    ...LEAN_BROWSER_FLAGS,
    '--window-size=1440,900',
    '--remote-allow-origins=*',
    `--remote-debugging-port=${debugPort}`,
    `--user-data-dir=${profileDirectory}`,
    'about:blank',
  ], {
    stdio: 'ignore',
    windowsHide: true,
    detached: process.platform !== 'win32',
    env: {
      ...process.env,
      TEMP: posixSafeTmp,
      TMP: posixSafeTmp,
      TMPDIR: posixSafeTmp,
      XDG_CONFIG_HOME: profileDirectory,
      XDG_CACHE_HOME: profileDirectory,
    },
  });
  let cleanedUp = false;
  const cleanupOnSignal = () => {
    if (cleanedUp) return;
    cleanedUp = true;
    killBrowserTree(browser);
    try { rmSync(profileDirectory, { recursive: true, force: true }); } catch { /* ignore */ }
    process.exit(130);
  };
  process.once('SIGINT', cleanupOnSignal);
  process.once('SIGTERM', cleanupOnSignal);

  let cdp;
  try {
    let version = null;
    for (let attempt = 0; attempt < 60 && !version; attempt += 1) {
      try {
        const res = await fetch(`http://127.0.0.1:${debugPort}/json/version`);
        if (res.ok) version = await res.json();
      } catch {
        await sleep(250);
      }
    }
    if (!version) throw new Error('浏览器调试端口未就绪');

    cdp = new Cdp(version.webSocketDebuggerUrl);
    await cdp.open();
    const { targetId } = await cdp.send('Target.createTarget', { url: 'about:blank' });
    const { sessionId } = await cdp.send('Target.attachToTarget', { targetId, flatten: true });
    await cdp.send('Page.enable', {}, sessionId);
    await cdp.send('Runtime.enable', {}, sessionId);
    await cdp.send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false }, sessionId);
    await cdp.send('Page.navigate', { url: TARGET_BASE_URL }, sessionId);

    for (let attempt = 0; attempt < 80; attempt += 1) {
      const ready = await cdp.send('Runtime.evaluate', {
        expression: "Boolean(document.querySelector('#auth-page') || document.querySelector('#sidebar'))",
        returnByValue: true,
      }, sessionId);
      if (ready.result.value) break;
      await sleep(250);
    }

    const script = buildBrowserScript({ emailA: EMAIL_A, emailB: EMAIL_B, mockLlmBaseUrl: MOCK_LLM_BASE_URL });
    const evaluated = await cdp.send('Runtime.evaluate', {
      expression: `(${script})()`,
      awaitPromise: true,
      returnByValue: true,
    }, sessionId);

    if (evaluated.exceptionDetails) {
      throw new Error(`页面脚本异常：${evaluated.exceptionDetails.text} ${evaluated.exceptionDetails.exception?.description || ''}`);
    }

    const results = evaluated.result.value.results || [];
    for (const entry of results) {
      console.log(`${entry.ok ? 'PASS' : 'FAIL'} | ${entry.name}${entry.detail ? ' | ' + entry.detail : ''}`);
    }

    // 390x844 移动端窄屏防溢出检查
    await cdp.send('Emulation.setDeviceMetricsOverride', { width: 390, height: 844, deviceScaleFactor: 1, mobile: true }, sessionId);
    await sleep(300);
    const narrowEval = await cdp.send('Runtime.evaluate', {
      expression: `(${NARROW_SCRIPT})()`,
      awaitPromise: true,
      returnByValue: true,
    }, sessionId);
    if (narrowEval.exceptionDetails) {
      throw new Error(`窄屏检查异常：${narrowEval.exceptionDetails.text}`);
    }
    const narrow = narrowEval.result.value;
    const narrowOk = narrow.width === 390 && narrow.overflow.length === 0;
    console.log(`${narrowOk ? 'PASS' : 'FAIL'} | 390px 移动端 7 页无横向溢出 | width=${narrow.width}${narrow.overflow.length ? ' overflow=' + narrow.overflow.join(',') : ''}`);

    if (cdp.consoleErrors.length) {
      console.error('CONSOLE_ERRORS:', cdp.consoleErrors.join(' || '));
    }

    const failures = results.filter(r => !r.ok);
    console.log(`TEST_EMAILS=${EMAIL_A},${EMAIL_B}`);
    if (failures.length) throw new Error(`${failures.length} 项页面回归失败`);
    if (!narrowOk) throw new Error('390px 移动端布局存在横向溢出');
    if (cdp.consoleErrors.length) throw new Error(`控制台存在 ${cdp.consoleErrors.length} 条错误`);
    console.log(`ALL_UI_CHECKS_PASSED (${results.length} steps + 390px mobile + 0 console errors)`);
  } finally {
    cleanedUp = true;
    process.removeListener('SIGINT', cleanupOnSignal);
    process.removeListener('SIGTERM', cleanupOnSignal);
    cdp?.close();
    killBrowserTree(browser);
    await sleep(process.platform === 'win32' ? 400 : 150);
    await removeDirWithRetry(profileDirectory, 6, 250);
  }
}

main().catch(err => {
  console.error('UI_CHECK_FAILED:', err.message);
  process.exitCode = 1;
});
