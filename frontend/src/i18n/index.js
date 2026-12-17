// 轻量零依赖双语界面支持（简体中文 / English）
import { PAGE_NAMES, STATUS_META } from '../theme.js';

export const VALID_LOCALES = new Set(['zh-CN', 'en-US']);

export const LOCALE_OPTIONS = [
  { value: 'zh-CN', label: '简体中文' },
  { value: 'en-US', label: 'English' },
];

export const PAGE_NAMES_EN = {
  planning: 'Topic Queue',
  idea: 'Evaluate Idea',
  studio: 'Writing Studio',
  video: 'Video Studio',
  sources: 'Knowledge Base',
  publish: 'Publishing',
  report: 'Analytics',
  diagnose: 'AI Diagnose',
};

export const STATUS_LABELS_EN = {
  idea: 'To Draft',
  draft: 'Draft',
  reviewed: 'Checked',
  approved: 'Ready to Publish',
  published: 'Published',
};

export function normalizeLocale(val) {
  return VALID_LOCALES.has(val) ? val : 'zh-CN';
}

export function getPageTitle(page, locale = 'zh-CN') {
  if (locale === 'en-US') return PAGE_NAMES_EN[page] || PAGE_NAMES[page] || 'Ordo';
  return PAGE_NAMES[page] || 'Ordo';
}

export function getStatusLabel(status, locale = 'zh-CN') {
  if (locale === 'en-US') return STATUS_LABELS_EN[status] || STATUS_META[status]?.label || status;
  return STATUS_META[status]?.label || status;
}
