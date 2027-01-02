import { ACCENT_PRESETS, BG_PRESETS, resolveAccentPreset, resolveBgPreset } from '../../theme.js';
import { normalizeLocale } from '../../i18n/index.js';

export const PREFS_KEY = 'workbench.prefs.v1';
export const VALID_FONT_SIZES = new Set(['s', 'm', 'l']);

export function loadPrefs() {
  let raw = {};
  try {
    raw = JSON.parse(window.localStorage.getItem(PREFS_KEY) || '{}') || {};
  } catch (err) {
    console.debug('[workbench] fallback default prefs', err);
    raw = {};
  }
  return {
    themeMode: ['light', 'dark', 'system'].includes(raw.themeMode) ? raw.themeMode : 'light',
    accentColor: Object.hasOwn(ACCENT_PRESETS, raw.accentColor) ? raw.accentColor : 'coral',
    bgPreset: Object.hasOwn(BG_PRESETS, raw.bgPreset) ? raw.bgPreset : 'clean',
    liquidGlass: raw.liquidGlass === true,
    locale: normalizeLocale(raw.locale),
    fontSize: VALID_FONT_SIZES.has(raw.fontSize) ? raw.fontSize : 'm',
    sidebarDefault: ['expanded', 'collapsed', 'remember'].includes(raw.sidebarDefault) ? raw.sidebarDefault : 'expanded',
    lastSidebarCollapsed: raw.lastSidebarCollapsed === true,
    defaultAiVerify: raw.defaultAiVerify === true,
    askBeforeLeave: raw.askBeforeLeave !== false,
  };
}

export function applyFontSize(size) {
  const safe = VALID_FONT_SIZES.has(size) ? size : 'm';
  document.documentElement.dataset.font = safe;
  document.documentElement.style.zoom = '';
}

export function applyAppearanceToDocument({ dark, accent, bgPreset, liquidGlass, locale }) {
  const root = document.documentElement;
  const preset = resolveAccentPreset(accent);
  const bg = resolveBgPreset(bgPreset);
  root.dataset.theme = dark ? 'dark' : 'light';
  root.dataset.accent = preset.id;
  root.dataset.bg = bg.id;
  root.dataset.glass = liquidGlass ? 'liquid' : 'standard';
  root.dataset.browser = /firefox/i.test(navigator.userAgent || '') ? 'firefox' : 'chromium';
  root.lang = locale === 'en-US' ? 'en' : 'zh-CN';
  root.style.colorScheme = dark ? 'dark' : 'light';
  root.style.setProperty('--accent', preset.primary);
  root.style.setProperty('--accent-text', dark ? (preset.darkText || preset.suppl) : preset.primary);
  root.style.setProperty('--accent-hover', preset.hover);
  root.style.setProperty('--accent-pressed', preset.pressed);
  root.style.setProperty('--accent-suppl', preset.suppl);
  root.style.setProperty('--accent-soft', preset.soft);
  root.style.setProperty('--accent-ring', preset.ring);
  root.style.setProperty('--accent-border', preset.border);
}

const numberFormat = new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 1 });
const dateFormat = new Intl.DateTimeFormat('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false });

export function formatNumber(value) {
  return typeof value === 'number' && Number.isFinite(value) ? numberFormat.format(value) : '—';
}

export function formatRate(value) {
  return typeof value === 'number' && Number.isFinite(value) ? `${formatNumber(value * 100)}%` : '—';
}

export function formatMoney(value) {
  return typeof value === 'number' && Number.isFinite(value) ? `¥${value.toFixed(2)}` : '—';
}

export function formatDate(value) {
  if (!value) return '时间未记录';
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? '时间未记录' : dateFormat.format(parsed);
}

export function safeUrl(value) {
  if (!value) return null;
  try {
    const url = new URL(String(value));
    return url.protocol === 'https:' && !url.username && !url.password ? url.href : null;
  } catch {
    return null;
  }
}

export function sortNewest(items, key = 'createdAt') {
  return [...items].sort((a, b) => (Date.parse(b[key]) || 0) - (Date.parse(a[key]) || 0));
}

export function arrayBufferToBase64(buffer) {
  const bytes = new Uint8Array(buffer);
  const chunk = 0x8000;
  let binary = '';
  for (let i = 0; i < bytes.length; i += chunk) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunk));
  }
  return btoa(binary);
}

export function formatElapsed(seconds) {
  const sec = Math.max(0, Math.floor(Number(seconds) || 0));
  const mm = String(Math.floor(sec / 60)).padStart(2, '0');
  const ss = String(sec % 60).padStart(2, '0');
  return `${mm}:${ss}`;
}

export const AI_TASK_PRESETS = {
  diagnose: {
    page: 'diagnose',
    label: 'AI 诊断',
    steps: ['梳理发布时间线与各篇互动数据', '对照高赞与掉队笔记正文开头', '生成大白话改法建议与测试选题'],
  },
  planning: {
    page: 'planning',
    label: '生成选题建议',
    steps: ['扫描知识库资料与历史已发覆盖度', '匹配聚焦方向并过滤撞车题目', '生成可直接开写的新选题建议'],
  },
  idea: {
    page: 'idea',
    label: '评估新想法',
    steps: ['对照账号定位与现有知识库匹配度', '评估读者痛点与支撑依据是否足够', '给出可直接落地的标题与切入角度'],
  },
  studio: {
    page: 'studio',
    label: 'AI 创作处理',
    steps: ['按定位检索并读取关联资料切片', '围绕真实依据组织正文与引文标注', '校验格式并准备人工审校结果'],
  },
  video: {
    page: 'video',
    label: '视频制作任务',
    steps: ['调用模型或渲染引擎生成视频画面', '执行自动质检与音画合成', '同步最新预览与成片结果'],
  },
};

export function resolveAiTaskPage(pageHint, taskLabel) {
  const hint = typeof pageHint === 'string' ? pageHint.trim() : '';
  if (hint && Object.hasOwn(AI_TASK_PRESETS, hint)) {
    return hint;
  }
  const clean = typeof taskLabel === 'string' ? taskLabel.trim() : '';
  if (!clean) return '';
  if (clean === '视频分镜脚本') return 'studio';
  if (clean.startsWith('视频')) return 'video';
  if (clean.includes('选题')) return 'planning';
  if (clean.includes('想法')) return 'idea';
  if (clean.includes('起草') || clean.includes('微调') || clean.includes('核查')) return 'studio';
  if (clean.includes('诊断')) return 'diagnose';
  return '';
}
