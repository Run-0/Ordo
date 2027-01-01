/**
 * HTML scene safety checks, CSS bracket validation, beat/style tokens, and document wrapper.
 */

import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const MOTION_RUNTIME_SOURCE = fs.readFileSync(path.join(__dirname, 'motion_runtime.js'), 'utf8');
const MOTION_VFX_SOURCE = fs.readFileSync(path.join(__dirname, 'motion_vfx_primitives.js'), 'utf8');
const MOTION_CAMERA_RIG_SOURCE = fs.readFileSync(path.join(__dirname, 'motion_camera_rig.js'), 'utf8');

const VALID_SUBTITLE_STYLES = new Set([
  'cinematic_serif',
  'clean_sans',
  'pill',
  'cinema_bar',
  'karaoke_gold',
  'viral_pop',
  'marker_highlight',
  'editorial_mono',
  'none',
]);

export function normalizeSubtitleStyle(raw) {
  const clean = String(raw || '').trim().toLowerCase();
  return VALID_SUBTITLE_STYLES.has(clean) ? clean : 'cinematic_serif';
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

export function buildBeats(duration, bpm = 120, offsetMs = 0) {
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

function parseHexLuminance(hex) {
  const s = String(hex || '').trim().replace('#', '');
  if (s.length !== 6 && s.length !== 3) return 0.1;
  const full = s.length === 3 ? s[0] + s[0] + s[1] + s[1] + s[2] + s[2] : s;
  const r = parseInt(full.slice(0, 2), 16) / 255;
  const g = parseInt(full.slice(2, 4), 16) / 255;
  const b = parseInt(full.slice(4, 6), 16) / 255;
  if (!Number.isFinite(r) || !Number.isFinite(g) || !Number.isFinite(b)) return 0.1;
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function resolveStyleTokens(meta = {}) {
  const m = meta && typeof meta === 'object' ? meta : {};
  const bgStops = Array.isArray(m.bgStops) && m.bgStops.length >= 2
    ? m.bgStops
    : ['#FBF8F1', '#F5EFE3', '#EDE5D5'];
  const tone = String(m.tone || '').trim().toLowerCase();
  const isLight = tone === 'light'
    ? true
    : (tone === 'dark'
      ? false
      : (typeof m.isLight === 'boolean' ? m.isLight : parseHexLuminance(bgStops[0]) > 0.55));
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

export function safeJsonForScript(val) {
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

export function wrapHtmlSceneDocument(rawCode, { width, height, duration, beats, styleMeta, subtitles, hideSubtitles = false, sharedVisualCode = '' }) {
  const src = stripMarkdownCodeFence(rawCode);
  const sharedSrc = stripMarkdownCodeFence(sharedVisualCode || '');
  const styleTokens = resolveStyleTokens(styleMeta);
  const subtitleStyle = normalizeSubtitleStyle(styleMeta?.subtitleStyle);
  const effectiveHideSubtitles = Boolean(hideSubtitles) || subtitleStyle === 'none';
  const isPortrait = Number(height) > Number(width);
  const mergedStyle = {
    ...(styleMeta && typeof styleMeta === 'object' ? styleMeta : {}),
    bgStops: styleMeta?.bgStops || styleTokens.bgStops,
    accent: styleMeta?.accent || styleTokens.accent,
    textPrimary: styleMeta?.textPrimary || styleTokens.ink,
    textSecondary: styleMeta?.textSecondary || styleTokens.muted,
    subtitleStyle,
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
window.__ORDO_VIEWPORT__ = ${safeJsonForScript({ width, height, isPortrait, isLandscape: !isPortrait })};
window.__ORDO_SUBTITLE_STYLE__ = ${safeJsonForScript(subtitleStyle)};
window.__ORDO_SUBTITLES__ = ${safeJsonForScript(Array.isArray(subtitles) ? subtitles : [])};
window.__ORDO_HIDE_SUBTITLES__ = ${effectiveHideSubtitles};
window.__ORDO_DURATION__ = ${Number(duration) || 12};
window.__ORDO_BEATS__ = ${safeJsonForScript(Array.isArray(beats) ? beats : [])};
${MOTION_RUNTIME_SOURCE}
${MOTION_VFX_SOURCE}
${MOTION_CAMERA_RIG_SOURCE}
</script>`;

  const sharedBlock = sharedSrc ? `\n<!-- @ordo-shared-visual-start -->\n${sharedSrc}\n<!-- @ordo-shared-visual-end -->\n` : '';

  // Isolated trailing stylesheet so LLM CSS typos or dark/light mismatches never break host subtitles.
  // Supports 9 skins: cinematic_serif (default), clean_sans, pill, cinema_bar, karaoke_gold,
  // viral_pop, marker_highlight, editorial_mono, and none.
  const hostZoneDisplay = effectiveHideSubtitles ? 'none' : 'flex';
  const zoneBottom = subtitleStyle === 'cinema_bar' ? (isPortrait ? '160px' : '0px') : (isPortrait ? '184px' : '36px');
  const zoneHeight = subtitleStyle === 'cinema_bar' ? (isPortrait ? '168px' : '132px') : (isPortrait ? '144px' : '96px');
  const zonePad = subtitleStyle === 'cinema_bar'
    ? (isPortrait ? '24px 64px 20px' : '26px 84px 20px')
    : (isPortrait ? '0 64px' : '0 72px');
  const zoneBgCss = subtitleStyle === 'cinema_bar'
    ? (styleTokens.isLight
      ? 'background: linear-gradient(to top, rgba(10, 12, 18, 0.94) 0%, rgba(10, 12, 18, 0.84) 68%, rgba(10, 12, 18, 0.30) 90%, rgba(10, 12, 18, 0) 100%) !important;'
      : 'background: linear-gradient(to top, rgba(4, 6, 14, 0.90) 0%, rgba(4, 6, 14, 0.68) 65%, rgba(4, 6, 14, 0) 100%) !important;')
    : '';
  const maxSubW = isPortrait ? '952px' : '1640px';
  const wrapCss = isPortrait
    ? 'white-space: normal !important; word-break: keep-all !important; line-height: 1.38 !important;'
    : 'white-space: nowrap !important; overflow: hidden !important; text-overflow: ellipsis !important; line-height: 1.25 !important;';

  let pillSkinCss;
  if (subtitleStyle === 'pill') {
    const fz = isPortrait ? '38px' : '34px';
    pillSkinCss = `max-width: ${maxSubW} !important; padding: 14px 36px !important; border-radius: 999px !important; background: rgba(10, 15, 28, 0.90) !important; color: #F8FAFC !important; border: 1px solid rgba(248, 250, 252, 0.22) !important; box-shadow: 0 10px 30px rgba(0, 0, 0, 0.28) !important; font-family: var(--font-sans, "Noto Sans SC", "Microsoft YaHei", "PingFang SC", sans-serif) !important; font-size: ${fz} !important; font-weight: 700 !important; letter-spacing: 0.03em !important; ${wrapCss} text-align: center !important;`;
  } else if (subtitleStyle === 'clean_sans') {
    const fz = isPortrait ? '44px' : '38px';
    const textColor = styleTokens.isLight ? '#18181B' : '#F8FAFC';
    const textShadow = styleTokens.isLight
      ? '0 2px 14px rgba(255, 252, 245, 0.92), 0 1px 2px rgba(255, 255, 255, 0.85)'
      : '0 3px 18px rgba(0, 0, 0, 0.88), 0 1px 3px rgba(0, 0, 0, 0.92)';
    pillSkinCss = `max-width: ${maxSubW} !important; padding: 8px 18px !important; border-radius: 0 !important; background: transparent !important; border: none !important; box-shadow: none !important; color: ${textColor} !important; text-shadow: ${textShadow} !important; font-family: var(--font-sans, "Noto Sans SC", "Microsoft YaHei", "PingFang SC", sans-serif) !important; font-size: ${fz} !important; font-weight: 700 !important; letter-spacing: 0.05em !important; ${wrapCss} text-align: center !important;`;
  } else if (subtitleStyle === 'cinema_bar') {
    const fz = isPortrait ? '44px' : '38px';
    pillSkinCss = `max-width: ${maxSubW} !important; padding: 6px 24px !important; border-radius: 0 !important; background: transparent !important; border: none !important; box-shadow: none !important; color: #FFFFFF !important; text-shadow: 0 2px 12px rgba(0, 0, 0, 0.96), 0 1px 2px rgba(0, 0, 0, 0.98) !important; font-family: var(--font-serif, "Noto Serif SC", "Songti SC", "SimSun", Georgia, serif) !important; font-size: ${fz} !important; font-weight: 700 !important; letter-spacing: 0.10em !important; ${wrapCss} text-align: center !important;`;
  } else if (subtitleStyle === 'karaoke_gold') {
    const fz = isPortrait ? '46px' : '40px';
    const textColor = styleTokens.isLight ? '#1C1917' : '#F8FAFC';
    const textShadow = styleTokens.isLight
      ? '0 2px 14px rgba(255, 255, 255, 0.94), 0 1px 2px rgba(255, 255, 255, 0.88)'
      : '0 3px 18px rgba(0, 0, 0, 0.92), 0 1px 3px rgba(0, 0, 0, 0.96)';
    pillSkinCss = `max-width: ${maxSubW} !important; padding: 8px 20px !important; border-radius: 0 !important; background: transparent !important; border: none !important; box-shadow: none !important; color: ${textColor} !important; text-shadow: ${textShadow} !important; font-family: var(--font-sans, "Noto Sans SC", "Microsoft YaHei", "PingFang SC", sans-serif) !important; font-size: ${fz} !important; font-weight: 800 !important; letter-spacing: 0.04em !important; ${wrapCss} text-align: center !important;`;
  } else if (subtitleStyle === 'viral_pop') {
    const fz = isPortrait ? '52px' : '44px';
    pillSkinCss = `max-width: ${maxSubW} !important; padding: 8px 22px !important; border-radius: 0 !important; background: transparent !important; border: none !important; box-shadow: none !important; color: #FFFFFF !important; -webkit-text-stroke: 2.5px #09090B !important; paint-order: stroke fill !important; text-shadow: 0 4px 0 rgba(9, 9, 11, 0.82), 0 10px 24px rgba(0, 0, 0, 0.56) !important; font-family: var(--font-sans, "Noto Sans SC", "Microsoft YaHei", "PingFang SC", sans-serif) !important; font-size: ${fz} !important; font-weight: 900 !important; letter-spacing: 0.03em !important; ${wrapCss} text-align: center !important;`;
  } else if (subtitleStyle === 'marker_highlight') {
    const fz = isPortrait ? '43px' : '37px';
    const textColor = styleTokens.isLight ? '#18181B' : '#FFFDF7';
    const textShadow = styleTokens.isLight
      ? '0 1px 0 rgba(255, 255, 255, 0.72)'
      : '0 2px 12px rgba(0, 0, 0, 0.72)';
    pillSkinCss = `max-width: ${maxSubW} !important; padding: 6px 20px 10px !important; border-radius: 6px !important; background-color: transparent !important; background-repeat: no-repeat !important; background-position: left bottom !important; border: none !important; box-shadow: none !important; color: ${textColor} !important; text-shadow: ${textShadow} !important; font-family: var(--font-sans, "Noto Sans SC", "Microsoft YaHei", "PingFang SC", sans-serif) !important; font-size: ${fz} !important; font-weight: 700 !important; letter-spacing: 0.04em !important; ${wrapCss} text-align: center !important;`;
  } else if (subtitleStyle === 'editorial_mono') {
    const fz = isPortrait ? '35px' : '31px';
    const bg = styleTokens.isLight ? 'rgba(255, 253, 248, 0.88)' : 'rgba(10, 14, 24, 0.84)';
    const textColor = styleTokens.isLight ? '#1C1917' : '#F1F5F9';
    const borderCol = styleTokens.isLight ? 'rgba(28, 25, 23, 0.16)' : 'rgba(248, 250, 252, 0.18)';
    pillSkinCss = `max-width: ${maxSubW} !important; padding: 10px 24px !important; border-radius: 4px !important; background: ${bg} !important; color: ${textColor} !important; border: 1px solid ${borderCol} !important; border-left: 4px solid ${styleTokens.accent} !important; box-shadow: 0 8px 24px rgba(0, 0, 0, 0.22) !important; font-family: var(--font-mono, "JetBrains Mono", "Consolas", "Noto Sans SC", monospace) !important; font-size: ${fz} !important; font-weight: 600 !important; letter-spacing: 0.05em !important; ${wrapCss} text-align: left !important;`;
  } else {
    // cinematic_serif (default): frameless editorial Songti with soft depth shadow & char blur-fade
    const fz = isPortrait ? '46px' : '40px';
    const textColor = styleTokens.isLight ? '#1C1917' : '#F5F1E8';
    const textShadow = styleTokens.isLight
      ? '0 2px 16px rgba(251, 248, 241, 0.94), 0 1px 2px rgba(255, 255, 255, 0.85)'
      : '0 3px 22px rgba(4, 6, 16, 0.92), 0 0 12px rgba(245, 241, 232, 0.16), 0 1px 3px rgba(0, 0, 0, 0.95)';
    pillSkinCss = `max-width: ${maxSubW} !important; padding: 8px 20px !important; border-radius: 0 !important; background: transparent !important; border: none !important; box-shadow: none !important; color: ${textColor} !important; text-shadow: ${textShadow} !important; font-family: var(--font-serif, "Noto Serif SC", "Songti SC", "SimSun", Georgia, serif) !important; font-size: ${fz} !important; font-weight: 600 !important; letter-spacing: 0.08em !important; ${wrapCss} text-align: center !important;`;
  }

  const hostSubtitleBlock = `<style id="ordo-host-subtitle-style">
[data-ordo-subtitle="true"]:not([data-ordo-host-subtitle="true"]), .subtitle-zone:not(#ordo-host-subtitle-zone), #subtitlePill { display: none !important; visibility: hidden !important; opacity: 0 !important; }
#ordo-host-subtitle-zone { position: fixed !important; left: 0 !important; right: 0 !important; bottom: ${zoneBottom} !important; height: ${zoneHeight} !important; display: ${hostZoneDisplay} !important; align-items: center !important; justify-content: center !important; z-index: 2147483647 !important; pointer-events: none !important; margin: 0 !important; padding: ${zonePad} !important; box-sizing: border-box !important; ${zoneBgCss} }
#ordo-host-subtitle-pill { ${pillSkinCss} }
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
    if (sharedBlock && /<body\b[^>]*>/i.test(html)) {
      html = html.replace(/<body\b[^>]*>/i, (m) => `${m}${sharedBlock}`);
    } else if (sharedBlock) {
      html = `${sharedBlock}${html}`;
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
<body>${sharedBlock}
${src}
${hostSubtitleBlock}
</body>
</html>`;
}
