// 剪映风全屏动态字幕渲染 + 跨行业通用动效积木 + 单幕独立保调倍速（WSOLA）+ 真声/AI 配音混合 + WebAV (@webav/av-cliper) MP4 合成引擎
// 同时支持导出毫秒级对齐的 .srt 字幕与合并口播 .wav 音频
import {
  MOTION_TYPES,
  TRANSITION_TYPES,
  CURVE_PRESETS,
  getMotionLabel,
  createDefaultMotion,
  applySceneTransition,
  drawMotionGraphic,
} from './videoMotionGraphics.js';

export { MOTION_TYPES, TRANSITION_TYPES, CURVE_PRESETS, getMotionLabel, createDefaultMotion };

// 精简为纯黑 / 纯白两套高质感预设（上传自定义图片或 MP4 时自动覆盖为实景底图）
export const VIDEO_THEMES = [
  {
    id: 'dark',
    label: '深黑',
    labelEn: 'Dark',
    dark: true,
    bgTop: '#080a10',
    bgBottom: '#131722',
    orbA: 'rgba(255, 255, 255, 0.055)',
    orbB: 'rgba(250, 204, 21, 0.07)',
    orbC: 'rgba(148, 163, 184, 0.05)',
    badgeBg: 'rgba(255, 255, 255, 0.10)',
    badgeBorder: 'rgba(255, 255, 255, 0.22)',
    badgeText: '#f8fafc',
    anchorBg: 'rgba(255, 255, 255, 0.08)',
    anchorBorder: 'rgba(255, 255, 255, 0.16)',
    anchorText: '#f8fafc',
    wordIdle: 'rgba(255, 255, 255, 0.48)',
    wordSpoken: '#ffffff',
    wordActive: '#facc15',
    wordStroke: 'rgba(0, 0, 0, 0.78)',
    wordGlow: 'rgba(250, 204, 21, 0.50)',
    trackBg: 'rgba(255, 255, 255, 0.18)',
    trackFill: '#ffffff',
    waveColor: 'rgba(255, 255, 255, 0.44)',
  },
  {
    id: 'light',
    label: '纯白',
    labelEn: 'Light',
    dark: false,
    bgTop: '#fbfbfa',
    bgBottom: '#f1f1ed',
    orbA: 'rgba(15, 23, 42, 0.03)',
    orbB: 'rgba(255, 36, 66, 0.045)',
    orbC: 'rgba(59, 130, 246, 0.035)',
    badgeBg: 'rgba(15, 23, 42, 0.06)',
    badgeBorder: 'rgba(15, 23, 42, 0.14)',
    badgeText: '#111827',
    anchorBg: 'rgba(15, 23, 42, 0.05)',
    anchorBorder: 'rgba(15, 23, 42, 0.11)',
    anchorText: '#111827',
    wordIdle: 'rgba(15, 23, 42, 0.52)',
    wordSpoken: '#111827',
    wordActive: '#ff2442',
    wordStroke: 'transparent',
    wordGlow: 'rgba(255, 36, 66, 0.22)',
    trackBg: 'rgba(15, 23, 42, 0.12)',
    trackFill: '#111827',
    waveColor: 'rgba(15, 23, 42, 0.34)',
  },
];

export const SUBTITLE_STYLES = [
  { id: 'plain', label: '普通白字', labelEn: 'Plain Standard', defaultY: 0.80 },
  { id: 'plain_bar', label: '黑底字幕条', labelEn: 'Dark Bar', defaultY: 0.80 },
  { id: 'kinetic_pop', label: '弹跳大字', labelEn: 'Pop Highlight', defaultY: 0.56 },
  { id: 'word_box', label: '单词高亮块', labelEn: 'Word Box', defaultY: 0.56 },
  { id: 'pill_karaoke', label: '胶囊卡拉OK', labelEn: 'Pill Karaoke', defaultY: 0.80 },
  { id: 'typewriter', label: '打字机', labelEn: 'Typewriter', defaultY: 0.56 },
  { id: 'neon_glow', label: '霓虹发光', labelEn: 'Neon Glow', defaultY: 0.56 },
  { id: 'none', label: '不显示字幕', labelEn: 'Off', defaultY: 0.80 },
];

const LEGACY_SIZE_SCALE = { s: 0.80, m: 1.0, l: 1.24 };

export function clampSceneSpeed(value) {
  const num = Number(value);
  if (!Number.isFinite(num)) return 1.0;
  return Math.max(0.5, Math.min(2.0, Math.round(num * 20) / 20));
}

export function clampSubtitleScale(value) {
  if (typeof value === 'string' && LEGACY_SIZE_SCALE[value]) return LEGACY_SIZE_SCALE[value];
  const num = Number(value);
  if (!Number.isFinite(num)) return 1.0;
  return Math.max(0.5, Math.min(1.8, Math.round(num * 100) / 100));
}

export function resolveVideoTheme(id) {
  if (id === 'light' || id === 'apple_minimal') return VIDEO_THEMES[1];
  return VIDEO_THEMES[0];
}

export function getVideoDimensions(aspectRatio = '9:16') {
  return aspectRatio === '16:9'
    ? { width: 1280, height: 720 }
    : { width: 720, height: 1280 };
}

export function estimateSilentDurationSec(narration) {
  const chars = Array.from(String(narration || '').trim()).length;
  return Math.max(2.4, Math.min(14, Number((chars / 5.4 + 0.7).toFixed(2))));
}

export function getSceneDurationSec(scene) {
  const speed = clampSceneSpeed(scene?.speed);
  if (scene?.audioDurationMs && scene.audioDurationMs > 200) {
    const rawSec = scene.audioDurationMs / 1000;
    return Math.max(0.8, Number((rawSec / speed + 0.22).toFixed(2)));
  }
  const baseSilent = estimateSilentDurationSec(scene?.narration || scene?.visualText || scene?.headline || '');
  return Math.max(1.2, Number((baseSilent / speed).toFixed(2)));
}

export function buildTimeline(scenes) {
  let cursor = 0;
  const entries = (scenes || []).map((scene, index) => {
    const speed = clampSceneSpeed(scene?.speed);
    const durationSec = getSceneDurationSec(scene);
    const startSec = cursor;
    cursor = Number((cursor + durationSec).toFixed(3));
    return { index, scene, speed, startSec, endSec: cursor, durationSec };
  });
  return { entries, totalSec: Math.max(0.5, cursor) };
}

// 剪映风短节奏切句：按单幕 speed 自动缩放词级时间戳，确保任何倍速下音画零漂移
export function buildKineticCues(narration, words, durationSec, maxCharsPerCue = 11, speed = 1.0) {
  const text = String(narration || '').trim();
  if (!text) return [];
  const safeSpeed = clampSceneSpeed(speed);
  const rawClauses = text
    .split(/[，。！？；：、,.!?;]+/)
    .map(s => s.trim())
    .filter(Boolean);

  const chunks = [];
  for (const clause of rawClauses) {
    const chars = Array.from(clause);
    if (chars.length <= maxCharsPerCue) {
      chunks.push(clause);
    } else {
      const partsCount = Math.ceil(chars.length / maxCharsPerCue);
      const step = Math.ceil(chars.length / partsCount);
      for (let i = 0; i < chars.length; i += step) {
        chunks.push(chars.slice(i, i + step).join('').trim());
      }
    }
  }
  const cleanChunks = chunks.filter(Boolean);
  if (!cleanChunks.length) return [];

  const totalMs = Math.max(500, Math.round(durationSec * 1000));
  const hasRealWords = Array.isArray(words) && words.length > 0;
  if (!hasRealWords) {
    const totalChars = cleanChunks.reduce((s, c) => s + Array.from(c).length, 0) || 1;
    let t = 0;
    return cleanChunks.map(chunk => {
      const len = Array.from(chunk).length;
      const dur = Math.max(260, Math.round((len / totalChars) * totalMs));
      const end = Math.min(totalMs, t + dur);
      const tokens = buildTokensForChunk(chunk, t, end);
      const cue = { startMs: t, endMs: end, text: chunk, tokens };
      t = end;
      return cue;
    });
  }

  const scaledWords = words.map(w => ({
    text: String(w.text || ''),
    offsetMs: Math.round((Number(w.offsetMs) || 0) / safeSpeed),
    durationMs: Math.max(40, Math.round((Number(w.durationMs) || 80) / safeSpeed)),
  }));

  const cues = [];
  let wordIdx = 0;
  let lastEndMs = 0;
  for (let i = 0; i < cleanChunks.length; i += 1) {
    const chunk = cleanChunks[i];
    const targetLen = Math.max(1, Array.from(chunk.replace(/\s+/g, '')).length);
    const matched = [];
    let accLen = 0;
    while (wordIdx < scaledWords.length && (accLen < targetLen || i === cleanChunks.length - 1)) {
      const w = scaledWords[wordIdx];
      matched.push(w);
      accLen += Array.from(w.text.replace(/\s+/g, '')).length;
      wordIdx += 1;
      if (i < cleanChunks.length - 1 && accLen >= targetLen) break;
    }
    const startMs = matched.length ? matched[0].offsetMs : lastEndMs;
    const endMs = matched.length
      ? matched.at(-1).offsetMs + matched.at(-1).durationMs
      : Math.min(totalMs, startMs + 650);
    lastEndMs = Math.max(lastEndMs, endMs);

    const tokens = matched.length
      ? matched.map(w => ({
          text: w.text,
          startMs: w.offsetMs,
          endMs: w.offsetMs + Math.max(60, w.durationMs),
        }))
      : buildTokensForChunk(chunk, startMs, Math.max(startMs + 220, endMs));

    cues.push({
      startMs,
      endMs: Math.max(startMs + 220, endMs),
      text: chunk,
      tokens,
    });
  }
  return cues;
}

function buildTokensForChunk(chunk, startMs, endMs) {
  const parts = String(chunk || '').match(/[A-Za-z0-9]+|[\u4e00-\u9fff]{1,2}|[^\s]/g) || [chunk];
  const dur = Math.max(180, endMs - startMs);
  const totalLen = parts.reduce((s, p) => s + p.length, 0) || 1;
  let cur = startMs;
  return parts.map(part => {
    const pDur = Math.max(60, Math.round((part.length / totalLen) * dur));
    const token = { text: part, startMs: cur, endMs: Math.min(endMs, cur + pDur) };
    cur = token.endMs;
    return token;
  });
}

function formatSrtTimestamp(ms) {
  const safe = Math.max(0, Math.round(ms));
  const h = String(Math.floor(safe / 3600000)).padStart(2, '0');
  const m = String(Math.floor((safe % 3600000) / 60000)).padStart(2, '0');
  const s = String(Math.floor((safe % 60000) / 1000)).padStart(2, '0');
  const rem = String(safe % 1000).padStart(3, '0');
  return `${h}:${m}:${s},${rem}`;
}

// 导出标准毫秒级对齐 SRT 字幕（自动按各幕倍速换算时间戳）
export function buildSrtContent(scenes) {
  const timeline = buildTimeline(scenes);
  const blocks = [];
  let seq = 1;
  for (const entry of timeline.entries) {
    const baseMs = Math.round(entry.startSec * 1000);
    const cues = buildKineticCues(entry.scene.narration, entry.scene.audioWords, entry.durationSec, 14, entry.speed);
    for (const cue of cues) {
      const start = baseMs + cue.startMs;
      const end = baseMs + Math.max(cue.startMs + 240, cue.endMs);
      blocks.push(`${seq}\n${formatSrtTimestamp(start)} --> ${formatSrtTimestamp(end)}\n${cue.text}`);
      seq += 1;
    }
  }
  return `${blocks.join('\n\n')}\n`;
}

// 轻量 WSOLA（波形相似叠加）保调变速：在 0.5x~2.0x 任意倍速下保持人声自然音高，不产生尖锐变声
export function timeStretchMonoPcm(samples, sampleRate = 24000, speed = 1.0) {
  if (!samples || samples.length === 0) return new Float32Array(0);
  const safeSpeed = clampSceneSpeed(speed);
  if (Math.abs(safeSpeed - 1.0) <= 0.01) return samples;

  const win = Math.max(256, Math.round(sampleRate * 0.04) & ~1); // 40ms 偶数窗
  const synHop = win >> 1; // 50% 重叠（汉宁窗叠加恒等于 1）
  const anaHop = synHop * safeSpeed;
  const search = Math.min(synHop >> 1, Math.round(sampleRate * 0.008)); // ±8ms 相位对齐搜索
  const outLen = Math.max(win, Math.round(samples.length / safeSpeed));

  const hann = new Float32Array(win);
  for (let i = 0; i < win; i += 1) {
    hann[i] = 0.5 * (1 - Math.cos((2 * Math.PI * i) / win));
  }

  const out = new Float32Array(outLen);
  const norm = new Float32Array(outLen);
  let outPos = 0;
  let anaFloat = 0;
  let prevBestStart = 0;

  while (outPos < outLen) {
    let bestStart = Math.round(anaFloat);
    if (outPos > 0 && search > 2) {
      const refStart = prevBestStart + synHop;
      if (refStart + synHop < samples.length) {
        let bestCorr = -Infinity;
        let chosen = bestStart;
        const minCand = Math.max(0, bestStart - search);
        const maxCand = Math.min(Math.max(0, samples.length - win), bestStart + search);
        for (let cand = minCand; cand <= maxCand; cand += 2) {
          let corr = 0;
          for (let j = 0; j < synHop; j += 4) {
            corr += samples[refStart + j] * samples[cand + j];
          }
          if (corr > bestCorr) {
            bestCorr = corr;
            chosen = cand;
          }
        }
        bestStart = chosen;
      }
    }

    bestStart = Math.max(0, Math.min(Math.max(0, samples.length - 1), bestStart));
    prevBestStart = bestStart;

    const copyLen = Math.min(win, outLen - outPos, samples.length - bestStart);
    for (let i = 0; i < copyLen; i += 1) {
      const w = hann[i];
      out[outPos + i] += samples[bestStart + i] * w;
      norm[outPos + i] += w;
    }

    outPos += synHop;
    anaFloat += anaHop;
    if (anaFloat >= samples.length - 2) break;
  }

  for (let i = 0; i < outLen; i += 1) {
    const val = norm[i] > 1e-4 ? out[i] / norm[i] : out[i];
    out[i] = val > 1 ? 1 : (val < -1 ? -1 : val);
  }
  return out;
}

function mixDownToMono(audioBuffer, targetSampleRate) {
  const srcRate = audioBuffer.sampleRate;
  const chCount = audioBuffer.numberOfChannels || 1;
  const srcLen = audioBuffer.length;
  const mono = new Float32Array(srcLen);
  for (let c = 0; c < chCount; c += 1) {
    const data = audioBuffer.getChannelData(c);
    for (let i = 0; i < srcLen; i += 1) mono[i] += data[i] / chCount;
  }
  if (srcRate === targetSampleRate) return mono;
  const dstLen = Math.max(1, Math.round((srcLen * targetSampleRate) / srcRate));
  const resampled = new Float32Array(dstLen);
  const ratio = srcRate / targetSampleRate;
  for (let i = 0; i < dstLen; i += 1) {
    const pos = i * ratio;
    const idx = Math.floor(pos);
    const frac = pos - idx;
    const s0 = mono[idx] || 0;
    const s1 = mono[Math.min(srcLen - 1, idx + 1)] || 0;
    resampled[i] = s0 + (s1 - s0) * frac;
  }
  return resampled;
}

export function encodeMonoWav16(samples, sampleRate) {
  const dataBytes = samples.length * 2;
  const buf = new ArrayBuffer(44 + dataBytes);
  const view = new DataView(buf);
  const writeStr = (off, str) => { for (let i = 0; i < str.length; i += 1) view.setUint8(off + i, str.charCodeAt(i)); };
  writeStr(0, 'RIFF');
  view.setUint32(4, 36 + dataBytes, true);
  writeStr(8, 'WAVE');
  writeStr(12, 'fmt ');
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  writeStr(36, 'data');
  view.setUint32(40, dataBytes, true);
  let offset = 44;
  for (let i = 0; i < samples.length; i += 1) {
    const clamped = Math.max(-1, Math.min(1, samples[i]));
    view.setInt16(offset, clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff, true);
    offset += 2;
  }
  return buf;
}

// 统一离线混音：支持每幕 AI 配音 + 每幕上传/录制真声 + 整段作者真声 + 单幕独立保调倍速
export async function renderCombinedVoiceWavBuffer(scenes, { sceneAudioBlobs = new Map(), masterVoiceBlob = null, sampleRate = 24000 } = {}) {
  const timeline = buildTimeline(scenes);
  const hasPerScene = timeline.entries.some(e => Boolean(sceneAudioBlobs.get(e.scene.id) || e.scene.audioBase64));
  if (!hasPerScene && !masterVoiceBlob) return null;

  const totalSamples = Math.max(sampleRate, Math.ceil(timeline.totalSec * sampleRate));
  const mix = new Float32Array(totalSamples);
  const decodeCtx = new (window.AudioContext || window.webkitAudioContext)();

  try {
    // 1. 如有整段作者真声，按 1.0x 铺在整条时间轴上（若某幕单独录了真声，则该幕时间段静音让位）
    if (masterVoiceBlob) {
      const ab = await masterVoiceBlob.arrayBuffer();
      const decoded = await decodeCtx.decodeAudioData(ab.slice(0));
      const mono = mixDownToMono(decoded, sampleRate);
      const copyLen = Math.min(totalSamples, mono.length);
      for (let i = 0; i < copyLen; i += 1) mix[i] += mono[i];
    }

    // 2. 逐幕混入自定义真声或 AI 配音（按该幕 speed 保调变速，精确落点 0ms 误差）
    for (const entry of timeline.entries) {
      const customBlob = sceneAudioBlobs.get(entry.scene.id);
      const hasTts = Boolean(entry.scene.audioBase64);
      if (!customBlob && !hasTts) continue;

      let rawAb;
      if (customBlob) {
        rawAb = await customBlob.arrayBuffer();
      } else {
        rawAb = base64ToUint8Array(entry.scene.audioBase64).buffer;
      }
      const decoded = await decodeCtx.decodeAudioData(rawAb.slice(0));
      const mono = mixDownToMono(decoded, sampleRate);
      const stretched = timeStretchMonoPcm(mono, sampleRate, entry.speed);

      const startIdx = Math.max(0, Math.round(entry.startSec * sampleRate));
      const maxWindow = Math.max(0, Math.round(entry.durationSec * sampleRate));
      const writeLen = Math.min(stretched.length, maxWindow, totalSamples - startIdx);

      // 若本幕有单幕配音且同时挂了整段真声，先清空本幕区间的整段真声避免重音
      if (masterVoiceBlob && customBlob) {
        const endClear = Math.min(totalSamples, startIdx + maxWindow);
        for (let i = startIdx; i < endClear; i += 1) mix[i] = 0;
      }
      for (let i = 0; i < writeLen; i += 1) {
        const v = mix[startIdx + i] + stretched[i];
        mix[startIdx + i] = v > 1 ? 1 : (v < -1 ? -1 : v);
      }
    }

    return encodeMonoWav16(mix, sampleRate);
  } finally {
    try { await decodeCtx.close(); } catch { /* 已关闭 */ }
  }
}

export async function exportCombinedAudioWav(scenes, opts = {}) {
  const wavBuffer = await renderCombinedVoiceWavBuffer(scenes, opts);
  if (!wavBuffer) {
    throw new Error('当前还没有已合成或导入的配音，请先配音或导入音频后再导出。');
  }
  return new Blob([wavBuffer], { type: 'audio/wav' });
}

// 物理阻尼过冲弹簧
function overshootSpring(t) {
  const x = Math.max(0, Math.min(1, t));
  if (x >= 1) return 1;
  const c4 = (2 * Math.PI) / 3;
  return x === 0 ? 0 : Math.pow(2, -9 * x) * Math.sin((x * 10 - 0.75) * c4) + 1;
}

function easeOutCubic(x) {
  const t = Math.max(0, Math.min(1, x));
  return 1 - Math.pow(1 - t, 3);
}

function drawRoundedRect(ctx, x, y, w, h, r) {
  const radius = Math.min(r, w / 2, h / 2);
  ctx.beginPath();
  ctx.moveTo(x + radius, y);
  ctx.arcTo(x + w, y, x + w, y + h, radius);
  ctx.arcTo(x + w, y + h, x, y + h, radius);
  ctx.arcTo(x, y + h, x, y, radius);
  ctx.arcTo(x, y, x + w, y, radius);
  ctx.closePath();
}

function drawImageCover(ctx, img, x, y, w, h, zoom = 1) {
  const iw = img.width || img.videoWidth || 1;
  const ih = img.height || img.videoHeight || 1;
  const scale = Math.max(w / iw, h / ih) * zoom;
  const dw = iw * scale;
  const dh = ih * scale;
  ctx.drawImage(img, x + (w - dw) / 2, y + (h - dh) / 2, dw, dh);
}

const FONT_STACK = '"PingFang SC", "Microsoft YaHei", "Hiragino Sans GB", "Segoe UI", -apple-system, BlinkMacSystemFont, sans-serif';

function wrapTokensToLines(ctx, tokens, maxWidth, fontSize, fontWeight = 900) {
  ctx.font = `${fontWeight} ${fontSize}px ${FONT_STACK}`;
  const lines = [];
  let curLine = [];
  let curW = 0;
  for (const tok of tokens) {
    const needSpace = curLine.length > 0 && /[A-Za-z0-9]$/.test(curLine.at(-1).text) && /^[A-Za-z0-9]/.test(tok.text);
    const label = needSpace ? ` ${tok.text}` : tok.text;
    const w = ctx.measureText(label).width;
    if (curLine.length > 0 && curW + w > maxWidth) {
      lines.push({ items: curLine, width: curW });
      const cleanW = ctx.measureText(tok.text).width;
      curLine = [{ ...tok, renderText: tok.text, width: cleanW }];
      curW = cleanW;
    } else {
      curLine.push({ ...tok, renderText: label, width: w });
      curW += w;
    }
  }
  if (curLine.length) lines.push({ items: curLine, width: curW });
  return lines;
}

function wrapSimpleLines(ctx, text, maxWidth, maxLines = 2) {
  const chars = Array.from(String(text || '').trim());
  if (!chars.length) return [];
  const lines = [];
  let line = '';
  for (let i = 0; i < chars.length; i += 1) {
    const ch = chars[i];
    if (ch === '\n') {
      lines.push(line);
      line = '';
      if (lines.length >= maxLines) break;
      continue;
    }
    const next = line + ch;
    if (ctx.measureText(next).width > maxWidth && line) {
      lines.push(line);
      line = ch;
      if (lines.length >= maxLines) break;
    } else {
      line = next;
    }
  }
  if (line && lines.length < maxLines) lines.push(line);
  return lines;
}

export function drawVideoFrame(ctx, opts) {
  const {
    width,
    height,
    scene,
    globalTimeSec = 0,
    sceneElapsedSec = 0,
    sceneDurationSec = 3,
    sceneIndex = 0,
    totalScenes = 1,
    themeId = 'dark',
    bgImage = null,
    hasExternalVideoBg = false,
    sceneImage = null,
    showSubtitles = true,
    subtitleStyle = 'kinetic_pop',
    subtitleScale = 1.0,
    subtitleSize = null,
    subtitleX = 0.5,
    subtitleY = null,
    transitionType = 'fade',
    isStaticPreview = false,
    showSubtitleGuides = false,
    snapCenterX = false,
  } = opts;

  const theme = resolveVideoTheme(themeId);
  const isVertical = height > width;
  const speed = clampSceneSpeed(scene?.speed);
  const progress = Math.max(0, Math.min(1, sceneElapsedSec / Math.max(0.1, sceneDurationSec)));
  const sceneEnter = (isStaticPreview || (sceneIndex === 0 && sceneElapsedSec <= 0.04))
    ? 1
    : (0.45 + 0.55 * easeOutCubic(Math.min(1, sceneElapsedSec / 0.26)));
  const kenBurnsZoom = 1.0 + progress * 0.08;
  const hasMediaBg = Boolean(hasExternalVideoBg || bgImage);
  const hasActiveMotion = Boolean(!sceneImage && scene?.motion && scene.motion.type && scene.motion.type !== 'none');

  ctx.save();
  ctx.clearRect(0, 0, width, height);

  // 1. 纯黑 / 纯白双色高级质感底，或用户上传的图片/视频底图
  if (hasExternalVideoBg) {
    const scrim = ctx.createLinearGradient(0, 0, 0, height);
    scrim.addColorStop(0, 'rgba(6, 9, 16, 0.44)');
    scrim.addColorStop(0.5, 'rgba(6, 9, 16, 0.22)');
    scrim.addColorStop(1, 'rgba(6, 9, 16, 0.72)');
    ctx.fillStyle = scrim;
    ctx.fillRect(0, 0, width, height);
  } else if (bgImage) {
    drawImageCover(ctx, bgImage, 0, 0, width, height, kenBurnsZoom);
    const scrim = ctx.createLinearGradient(0, 0, 0, height);
    scrim.addColorStop(0, 'rgba(6, 9, 16, 0.44)');
    scrim.addColorStop(0.5, 'rgba(6, 9, 16, 0.24)');
    scrim.addColorStop(1, 'rgba(6, 9, 16, 0.74)');
    ctx.fillStyle = scrim;
    ctx.fillRect(0, 0, width, height);
  } else {
    const grad = ctx.createLinearGradient(0, 0, width * 0.4, height);
    grad.addColorStop(0, theme.bgTop);
    grad.addColorStop(1, theme.bgBottom);
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, width, height);

    const t = globalTimeSec * 0.65;
    const orbs = [
      { cx: width * (0.25 + 0.12 * Math.sin(t)), cy: height * (0.24 + 0.08 * Math.cos(t * 0.8)), r: width * 0.68, color: theme.orbA },
      { cx: width * (0.76 + 0.10 * Math.cos(t * 0.9)), cy: height * (0.72 + 0.09 * Math.sin(t * 0.7)), r: width * 0.72, color: theme.orbB },
    ];
    for (const o of orbs) {
      const rg = ctx.createRadialGradient(o.cx, o.cy, 8, o.cx, o.cy, o.r);
      rg.addColorStop(0, o.color);
      rg.addColorStop(1, 'transparent');
      ctx.fillStyle = rg;
      ctx.fillRect(0, 0, width, height);
    }
  }

  const padX = isVertical ? Math.round(width * 0.075) : Math.round(width * 0.07);

  // 2. 前景视觉层（包裹镜头转场：顶部小眉标 + 单幕配图 / 跨行业动态视觉积木 / 文本锚点）
  ctx.save();
  applySceneTransition(ctx, { width, height, sceneElapsedSec, transitionType, isStaticPreview });

  let topFocusBottomY = isVertical ? 116 : 74;
  const badgeText = String(scene?.badge || '').trim();
  if (badgeText) {
    ctx.save();
    ctx.globalAlpha *= sceneEnter;
    const badgeFs = isVertical ? 22 : 18;
    ctx.font = `700 ${badgeFs}px ${FONT_STACK}`;
    const bw = ctx.measureText(badgeText).width + 30;
    const bh = isVertical ? 38 : 32;
    const bx = (width - bw) / 2;
    const by = isVertical ? 54 : 34;
    ctx.fillStyle = hasMediaBg ? 'rgba(0, 0, 0, 0.48)' : theme.badgeBg;
    ctx.strokeStyle = hasMediaBg ? 'rgba(255, 255, 255, 0.26)' : theme.badgeBorder;
    ctx.lineWidth = 1.2;
    drawRoundedRect(ctx, bx, by, bw, bh, 999);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = hasMediaBg ? '#ffffff' : theme.badgeText;
    ctx.textBaseline = 'middle';
    ctx.fillText(badgeText, bx + 15, by + bh / 2 + 1);
    ctx.restore();
    topFocusBottomY = by + bh + (isVertical ? 24 : 16);
  }

  const visualAnchor = String(scene?.visualText || '').trim();
  if (sceneImage) {
    const imgW = isVertical ? Math.round(width * 0.78) : Math.round(width * 0.42);
    const imgH = isVertical ? Math.round(height * 0.25) : Math.round(height * 0.34);
    const imgX = Math.round((width - imgW) / 2);
    const imgY = topFocusBottomY + 6;
    ctx.save();
    ctx.globalAlpha *= sceneEnter;
    ctx.translate(0, (1 - sceneEnter) * 16);
    ctx.shadowColor = 'rgba(0, 0, 0, 0.28)';
    ctx.shadowBlur = 24;
    ctx.shadowOffsetY = 10;
    drawRoundedRect(ctx, imgX, imgY, imgW, imgH, 18);
    ctx.fillStyle = '#000';
    ctx.fill();
    ctx.shadowColor = 'transparent';
    ctx.clip();
    drawImageCover(ctx, sceneImage, imgX, imgY, imgW, imgH, 1.0 + progress * 0.06);
    ctx.restore();
    topFocusBottomY = imgY + imgH + (isVertical ? 28 : 18);
  }

  if (hasActiveMotion) {
    const motionBox = {
      x: padX,
      y: topFocusBottomY + (isVertical ? 14 : 6),
      w: width - padX * 2,
      h: isVertical ? Math.round(height * 0.50) : Math.round(height * 0.52),
    };
    drawMotionGraphic(ctx, {
      motion: scene.motion,
      box: motionBox,
      sceneElapsedSec,
      sceneDurationSec,
      dark: theme.dark,
      hasMediaBg,
      isVertical,
      isStaticPreview,
    });
    topFocusBottomY = motionBox.y + motionBox.h + 16;
  } else if (visualAnchor) {
    ctx.save();
    ctx.globalAlpha *= sceneEnter;
    ctx.translate(0, (1 - sceneEnter) * 12);
    const anchorFs = isVertical ? 28 : 24;
    ctx.font = `700 ${anchorFs}px ${FONT_STACK}`;
    const maxAnchorW = width - padX * 2 - 44;
    const aLines = wrapSimpleLines(ctx, visualAnchor, maxAnchorW, 2);
    const aLineH = Math.round(anchorFs * 1.38);
    const measuredW = Math.max(...aLines.map(l => ctx.measureText(l).width), 96);
    const boxW = Math.min(width - padX * 2, measuredW + 44);
    const boxH = aLines.length * aLineH + 24;
    const boxX = (width - boxW) / 2;
    const boxY = topFocusBottomY + 4;

    ctx.fillStyle = hasMediaBg ? 'rgba(0, 0, 0, 0.50)' : theme.anchorBg;
    ctx.strokeStyle = hasMediaBg ? 'rgba(255, 255, 255, 0.22)' : theme.anchorBorder;
    ctx.lineWidth = 1.2;
    drawRoundedRect(ctx, boxX, boxY, boxW, boxH, 14);
    ctx.fill();
    ctx.stroke();

    ctx.fillStyle = hasMediaBg ? '#ffffff' : theme.anchorText;
    ctx.textBaseline = 'top';
    aLines.forEach((line, i) => {
      const lw = ctx.measureText(line).width;
      ctx.fillText(line, (width - lw) / 2, boxY + 13 + i * aLineH);
    });
    ctx.restore();
    topFocusBottomY = boxY + boxH + (isVertical ? 24 : 16);
  }
  ctx.restore();

  // 4. 多风格可自由缩放 & 可自由拖拽定位的字幕层
  let subtitleRect = null;
  const activeStyleId = (!showSubtitles || subtitleStyle === 'none') ? 'none' : subtitleStyle;
  const speechSource = String(scene?.narration || visualAnchor || '').trim();
  if (activeStyleId !== 'none' && speechSource) {
    const isPlainFamily = activeStyleId === 'plain' || activeStyleId === 'plain_bar' || activeStyleId === 'pill_karaoke';
    const maxCharsCue = isPlainFamily ? (isVertical ? 16 : 22) : (isVertical ? 10 : 14);
    const cues = buildKineticCues(speechSource, scene?.audioWords, sceneDurationSec, maxCharsCue, speed);
    const curMs = Math.round(sceneElapsedSec * 1000);
    const activeCue = cues.find(c => curMs >= c.startMs && curMs <= c.endMs)
      || cues.find(c => curMs < c.startMs)
      || cues.at(-1);

    if (activeCue?.tokens?.length) {
      const styleMeta = SUBTITLE_STYLES.find(s => s.id === activeStyleId) || SUBTITLE_STYLES[2];
      const resolvedScale = clampSubtitleScale(subtitleSize ?? subtitleScale);
      const baseFs = isPlainFamily
        ? (isVertical ? 34 : 30)
        : (activeStyleId === 'typewriter' ? (isVertical ? 44 : 38) : (isVertical ? 58 : 50));
      const subFs = Math.max(16, Math.min(112, Math.round(baseFs * resolvedScale)));
      const fontWeight = isPlainFamily ? 600 : (activeStyleId === 'typewriter' ? 700 : 900);
      const maxSubW = width - padX * 2 - (activeStyleId === 'plain_bar' || activeStyleId === 'pill_karaoke' ? 40 : 0);

      const useLightWords = hasMediaBg || theme.dark;
      const idleColor = hasMediaBg ? 'rgba(255, 255, 255, 0.45)' : theme.wordIdle;
      const spokenColor = hasMediaBg ? '#ffffff' : theme.wordSpoken;
      const activeColor = hasMediaBg ? '#fde047' : theme.wordActive;
      const strokeColor = hasMediaBg ? 'rgba(0, 0, 0, 0.86)' : theme.wordStroke;

      const normX = Math.max(0.12, Math.min(0.88, Number.isFinite(Number(subtitleX)) ? Number(subtitleX) : 0.5));
      const hasCustomY = subtitleY !== null && subtitleY !== undefined && Number.isFinite(Number(subtitleY));
      const resolveCenter = (blockW, blockH) => {
        const minCx = padX * 0.5 + blockW / 2;
        const maxCx = width - padX * 0.5 - blockW / 2;
        const cx = minCx <= maxCx
          ? Math.max(minCx, Math.min(maxCx, Math.round(normX * width)))
          : Math.round(width / 2);

        const autoDefaultY = hasActiveMotion ? (isVertical ? 0.80 : 0.84) : styleMeta.defaultY;
        const rawCy = hasCustomY
          ? Math.round(Math.max(0.12, Math.min(0.92, Number(subtitleY))) * height)
          : Math.round(autoDefaultY * height);
        const minCy = 66 + blockH / 2;
        const maxCy = height - 66 - blockH / 2;
        const cy = minCy <= maxCy
          ? Math.max(minCy, Math.min(maxCy, rawCy))
          : Math.round(height * 0.65);
        return { cx, cy };
      };

      if (activeStyleId === 'plain' || activeStyleId === 'plain_bar') {
        ctx.save();
        ctx.font = `${fontWeight} ${subFs}px ${FONT_STACK}`;
        const lines = wrapSimpleLines(ctx, activeCue.text, maxSubW, 2);
        const lineH = Math.round(subFs * 1.42);
        const blockH = lines.length * lineH;
        const maxLineW = Math.max(...lines.map(l => ctx.measureText(l).width), 80);
        const boxW = activeStyleId === 'plain_bar' ? Math.min(width - padX * 2, maxLineW + 44) : Math.min(width - padX * 2, maxLineW + 16);
        const boxH = activeStyleId === 'plain_bar' ? blockH + 22 : blockH + 8;
        const { cx, cy } = resolveCenter(boxW, boxH);
        const startY = cy - blockH / 2;

        if (activeStyleId === 'plain_bar') {
          ctx.fillStyle = 'rgba(10, 14, 22, 0.78)';
          drawRoundedRect(ctx, cx - boxW / 2, cy - boxH / 2, boxW, boxH, 12);
          ctx.fill();
        }

        ctx.textBaseline = 'middle';
        ctx.lineJoin = 'round';
        lines.forEach((line, lIdx) => {
          const lw = ctx.measureText(line).width;
          const lx = cx - lw / 2;
          const ly = startY + lIdx * lineH + lineH / 2;
          if (activeStyleId === 'plain') {
            if (useLightWords) {
              ctx.lineWidth = Math.max(4, Math.round(subFs * 0.14));
              ctx.strokeStyle = 'rgba(0, 0, 0, 0.80)';
              ctx.strokeText(line, lx, ly);
              ctx.fillStyle = '#ffffff';
            } else {
              ctx.fillStyle = '#111827';
            }
          } else {
            ctx.fillStyle = '#ffffff';
          }
          ctx.fillText(line, lx, ly);
        });
        ctx.restore();
        subtitleRect = { x: cx - boxW / 2 - 8, y: cy - boxH / 2 - 8, w: boxW + 16, h: boxH + 16, centerX: cx, centerY: cy };
      } else if (activeStyleId === 'typewriter') {
        const fullChars = Array.from(activeCue.text);
        const cueDur = Math.max(220, activeCue.endMs - activeCue.startMs);
        const ratio = Math.max(0, Math.min(1, (curMs - activeCue.startMs) / (cueDur * 0.82)));
        const shownCount = Math.max(1, Math.ceil(fullChars.length * ratio));
        const visibleText = fullChars.slice(0, shownCount).join('');
        const blinkOn = Math.floor(globalTimeSec * 4) % 2 === 0;

        ctx.save();
        ctx.font = `700 ${subFs}px ${FONT_STACK}`;
        const lines = wrapSimpleLines(ctx, visibleText, maxSubW, 3);
        const fullLines = wrapSimpleLines(ctx, activeCue.text, maxSubW, 3);
        const lineH = Math.round(subFs * 1.44);
        const blockH = Math.max(lines.length, 1) * lineH;
        const maxLineW = Math.max(...fullLines.map(l => ctx.measureText(l).width), 96);
        const boxW = Math.min(width - padX * 2, maxLineW + 24);
        const { cx, cy } = resolveCenter(boxW, blockH);
        const startY = cy - blockH / 2;

        ctx.textBaseline = 'middle';
        ctx.lineJoin = 'round';
        lines.forEach((line, lIdx) => {
          const lw = ctx.measureText(line).width;
          const lx = cx - lw / 2;
          const ly = startY + lIdx * lineH + lineH / 2;
          if (strokeColor !== 'transparent') {
            ctx.lineWidth = 6;
            ctx.strokeStyle = strokeColor;
            ctx.strokeText(line, lx, ly);
          }
          ctx.fillStyle = spokenColor;
          ctx.fillText(line, lx, ly);
          if (lIdx === lines.length - 1 && blinkOn) {
            ctx.fillStyle = activeColor;
            drawRoundedRect(ctx, lx + lw + 6, ly - subFs * 0.42, 4, subFs * 0.84, 2);
            ctx.fill();
          }
        });
        ctx.restore();
        subtitleRect = { x: cx - boxW / 2 - 10, y: cy - blockH / 2 - 10, w: boxW + 20, h: blockH + 20, centerX: cx, centerY: cy };
      } else {
        const cueAgeSec = Math.max(0, (curMs - activeCue.startMs) / 1000);
        const cueSpring = overshootSpring(Math.min(1, cueAgeSec / 0.26));
        const lines = wrapTokensToLines(ctx, activeCue.tokens, maxSubW, subFs, fontWeight);
        const lineH = Math.round(subFs * 1.44);
        const blockH = lines.length * lineH;
        const maxLineW = Math.max(...lines.map(l => l.width), 100);
        const boxW = activeStyleId === 'pill_karaoke' ? Math.min(width - padX * 2, maxLineW + 48) : Math.min(width - padX * 2, maxLineW + 24);
        const boxH = activeStyleId === 'pill_karaoke' ? blockH + 24 : blockH + 12;
        const { cx, cy } = resolveCenter(boxW, boxH);
        const startY = cy - blockH / 2;

        ctx.save();
        if (activeStyleId === 'pill_karaoke') {
          ctx.fillStyle = 'rgba(12, 16, 28, 0.84)';
          ctx.strokeStyle = 'rgba(255, 255, 255, 0.16)';
          ctx.lineWidth = 1.2;
          drawRoundedRect(ctx, cx - boxW / 2, cy - boxH / 2, boxW, boxH, 999);
          ctx.fill();
          ctx.stroke();
        }

        ctx.font = `${fontWeight} ${subFs}px ${FONT_STACK}`;
        ctx.textBaseline = 'middle';
        ctx.lineJoin = 'round';
        const showStroke = activeStyleId !== 'pill_karaoke' && strokeColor !== 'transparent';
        ctx.lineWidth = showStroke ? (isVertical ? 8 : 7) : 0;

        lines.forEach((lineObj, lIdx) => {
          let xCursor = cx - lineObj.width / 2;
          const baseY = startY + lIdx * lineH + lineH / 2;

          for (const tok of lineObj.items) {
            const isCurrent = curMs >= tok.startMs && curMs <= tok.endMs + 90;
            const isSpoken = curMs > tok.endMs + 90;
            const tokAgeSec = Math.max(0, (curMs - tok.startMs) / 1000);
            const tokSpring = isCurrent ? overshootSpring(Math.min(1, tokAgeSec / 0.22)) : 1;

            const scale = activeStyleId === 'kinetic_pop'
              ? (isCurrent ? (0.86 + 0.24 * tokSpring) : (0.94 + 0.06 * cueSpring))
              : (activeStyleId === 'word_box' && isCurrent ? (0.94 + 0.10 * tokSpring) : 1);
            const liftY = activeStyleId === 'kinetic_pop'
              ? (isCurrent ? (1 - tokSpring) * 14 : (1 - cueSpring) * 10)
              : 0;

            const tcx = xCursor + tok.width / 2;
            ctx.save();
            ctx.translate(tcx, baseY + liftY);
            ctx.scale(scale, scale);

            if (activeStyleId === 'word_box' && isCurrent) {
              const padBoxX = 10;
              const padBoxY = 6;
              ctx.fillStyle = activeColor;
              drawRoundedRect(ctx, -tok.width / 2 - padBoxX, -subFs / 2 - padBoxY, tok.width + padBoxX * 2, subFs + padBoxY * 2, 12);
              ctx.fill();
              ctx.fillStyle = theme.dark || hasMediaBg ? '#0b1020' : '#ffffff';
              ctx.fillText(tok.renderText, -tok.width / 2, 0);
            } else if (activeStyleId === 'neon_glow') {
              ctx.shadowColor = isCurrent ? activeColor : (theme.wordGlow || activeColor);
              ctx.shadowBlur = isCurrent ? 30 : 14;
              ctx.strokeStyle = isCurrent ? activeColor : 'rgba(15, 23, 42, 0.72)';
              ctx.lineWidth = isCurrent ? 4 : 3;
              ctx.strokeText(tok.renderText, -tok.width / 2, 0);
              ctx.fillStyle = isCurrent ? '#ffffff' : (isSpoken ? '#e0f2fe' : 'rgba(226, 232, 240, 0.42)');
              ctx.fillText(tok.renderText, -tok.width / 2, 0);
            } else if (activeStyleId === 'pill_karaoke') {
              ctx.fillStyle = (isCurrent || isSpoken) ? activeColor : 'rgba(255, 255, 255, 0.62)';
              ctx.fillText(tok.renderText, -tok.width / 2, 0);
            } else {
              if (isCurrent && theme.wordGlow) {
                ctx.shadowColor = theme.wordGlow;
                ctx.shadowBlur = 24;
              } else if (useLightWords) {
                ctx.shadowColor = 'rgba(0, 0, 0, 0.45)';
                ctx.shadowBlur = 14;
                ctx.shadowOffsetY = 4;
              }
              if (showStroke) {
                ctx.strokeStyle = strokeColor;
                ctx.strokeText(tok.renderText, -tok.width / 2, 0);
              }
              ctx.fillStyle = isCurrent ? activeColor : (isSpoken ? spokenColor : idleColor);
              ctx.fillText(tok.renderText, -tok.width / 2, 0);
            }

            ctx.restore();
            xCursor += tok.width;
          }
        });
        ctx.restore();
        subtitleRect = { x: cx - boxW / 2 - 10, y: cy - boxH / 2 - 10, w: boxW + 20, h: boxH + 20, centerX: cx, centerY: cy };
      }

      // 仅在预览悬停或拖拽字幕时显示剪映风虚线定位框与居中磁吸参考线（导出 MP4 永不绘制）
      if (showSubtitleGuides && subtitleRect) {
        ctx.save();
        if (snapCenterX) {
          ctx.strokeStyle = 'rgba(255, 36, 66, 0.85)';
          ctx.lineWidth = 2;
          ctx.setLineDash([8, 6]);
          ctx.beginPath();
          ctx.moveTo(width / 2, 32);
          ctx.lineTo(width / 2, height - 32);
          ctx.stroke();
        }
        ctx.strokeStyle = 'rgba(255, 36, 66, 0.82)';
        ctx.fillStyle = 'rgba(255, 36, 66, 0.08)';
        ctx.lineWidth = 2;
        ctx.setLineDash([7, 5]);
        drawRoundedRect(ctx, subtitleRect.x, subtitleRect.y, subtitleRect.w, subtitleRect.h, 12);
        ctx.fill();
        ctx.stroke();
        ctx.restore();
      }
    }
  }

  ctx.restore();
  return { subtitleRect };
}

export function base64ToUint8Array(base64) {
  const bin = atob(base64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i += 1) bytes[i] = bin.charCodeAt(i);
  return bytes;
}

function bytesToReadableStream(bytes) {
  return new ReadableStream({
    start(controller) {
      controller.enqueue(bytes);
      controller.close();
    },
  });
}

async function streamToBlob(readableStream, mimeType = 'video/mp4') {
  const reader = readableStream.getReader();
  const chunks = [];
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    if (value) chunks.push(value);
  }
  return new Blob(chunks, { type: mimeType });
}

class KineticOverlayClip {
  constructor(opts) {
    this.opts = opts;
    this.width = opts.width;
    this.height = opts.height;
    this.timeline = opts.timeline;
    this.meta = {
      width: opts.width,
      height: opts.height,
      duration: Math.round(opts.timeline.totalSec * 1e6),
    };
    this.ready = Promise.resolve(this.meta);
    this.canvas = typeof OffscreenCanvas !== 'undefined'
      ? new OffscreenCanvas(opts.width, opts.height)
      : Object.assign(document.createElement('canvas'), { width: opts.width, height: opts.height });
    this.ctx = this.canvas.getContext('2d');
  }

  async tick(timeUs) {
    if (timeUs > this.meta.duration) return { state: 'done' };
    const timeSec = Math.max(0, timeUs / 1e6);
    const entry = this.timeline.entries.find(e => timeSec >= e.startSec && timeSec < e.endSec)
      || this.timeline.entries.at(-1);
    if (!entry) return { state: 'done' };

    drawVideoFrame(this.ctx, {
      width: this.width,
      height: this.height,
      scene: entry.scene,
      globalTimeSec: timeSec,
      sceneElapsedSec: Math.max(0, timeSec - entry.startSec),
      sceneDurationSec: entry.durationSec,
      sceneIndex: entry.index,
      totalScenes: this.timeline.entries.length,
      themeId: this.opts.themeId,
      bgImage: this.opts.bgImageBitmap,
      hasExternalVideoBg: this.opts.hasExternalVideoBg,
      sceneImage: this.opts.sceneImages.get(entry.scene.id) || null,
      showSubtitles: this.opts.showSubtitles,
      subtitleStyle: this.opts.subtitleStyle,
      subtitleScale: this.opts.subtitleScale,
      subtitleX: this.opts.subtitleX,
      subtitleY: this.opts.subtitleY,
      transitionType: this.opts.transitionType || 'fade',
      isStaticPreview: false,
      showSubtitleGuides: false,
      snapCenterX: false,
    });

    const video = new VideoFrame(this.canvas, { timestamp: Math.round(timeUs) });
    return { video, state: 'success' };
  }

  async clone() { return this; }

  destroy() {
    this.ctx = null;
    this.canvas = null;
  }
}

// 基于 B站开源 WebAV (@webav/av-cliper) 硬件加速合成标准 H.264/AAC MP4
export async function exportMp4WithWebAv({
  scenes,
  aspectRatio = '9:16',
  themeId = 'dark',
  bgImageBitmap = null,
  bgVideoFile = null,
  sceneImages = new Map(),
  sceneAudioBlobs = new Map(),
  masterVoiceBlob = null,
  bgmFile = null,
  bgmVolume = 0.16,
  showSubtitles = true,
  subtitleStyle = 'kinetic_pop',
  subtitleScale = 1.0,
  subtitleX = 0.5,
  subtitleY = null,
  transitionType = 'fade',
  onProgress = null,
}) {
  const { Combinator, OffscreenSprite, AudioClip, MP4Clip, fixFMP4Duration } = await import('@webav/av-cliper');
  const { width, height } = getVideoDimensions(aspectRatio);
  const supported = await Combinator.isSupported({ width, height, bitrate: 4_500_000 });
  if (!supported) {
    throw new Error('当前浏览器不支持 WebCodecs MP4 硬件合成，请使用最新版 Edge 或 Chrome 浏览器。');
  }

  const timeline = buildTimeline(scenes);
  const totalUs = Math.round(timeline.totalSec * 1e6);

  // 先统一按单幕独立倍速（WSOLA 保调）混出主配音轨，天然兼容 AI MP3 + 上传音频 + 麦克风 WebM
  const voiceWavBuf = await renderCombinedVoiceWavBuffer(scenes, {
    sceneAudioBlobs,
    masterVoiceBlob,
    sampleRate: 24000,
  });
  const hasAnyAudio = Boolean(voiceWavBuf || bgmFile);

  const com = new Combinator({
    width,
    height,
    fps: 30,
    bitrate: 4_500_000,
    bgColor: resolveVideoTheme(themeId).dark ? '#080a10' : '#fbfbfa',
    ...(hasAnyAudio ? {} : { audio: false }),
  });

  if (typeof onProgress === 'function') {
    com.on('OutputProgress', p => onProgress(Math.max(0, Math.min(1, Number(p) || 0))));
  }

  const sprites = [];
  try {
    if (bgVideoFile) {
      const baseClip = new MP4Clip(bgVideoFile.stream(), { audio: false });
      await baseClip.ready;
      const clipDurUs = Math.max(500_000, baseClip.meta.duration || totalUs);
      const vidW = baseClip.meta.width || width;
      const vidH = baseClip.meta.height || height;
      const scale = Math.max(width / vidW, height / vidH);
      const drawW = Math.round(vidW * scale);
      const drawH = Math.round(vidH * scale);
      const drawX = Math.round((width - drawW) / 2);
      const drawY = Math.round((height - drawH) / 2);

      let offsetUs = 0;
      let loopIdx = 0;
      while (offsetUs < totalUs && loopIdx < 30) {
        const segClip = loopIdx === 0 ? baseClip : await baseClip.clone();
        const spr = new OffscreenSprite(segClip);
        const segDur = Math.min(clipDurUs, totalUs - offsetUs);
        spr.time = { offset: offsetUs, duration: segDur };
        spr.rect.x = drawX;
        spr.rect.y = drawY;
        spr.rect.w = drawW;
        spr.rect.h = drawH;
        spr.zIndex = 0;
        await com.addSprite(spr);
        sprites.push(spr);
        offsetUs += segDur;
        loopIdx += 1;
      }
    }

    const overlayClip = new KineticOverlayClip({
      width,
      height,
      timeline,
      themeId,
      bgImageBitmap,
      hasExternalVideoBg: Boolean(bgVideoFile),
      sceneImages,
      showSubtitles,
      subtitleStyle,
      subtitleScale,
      subtitleX,
      subtitleY,
      transitionType,
    });
    const overlaySpr = new OffscreenSprite(overlayClip);
    overlaySpr.time = { offset: 0, duration: totalUs };
    overlaySpr.zIndex = 1;
    await com.addSprite(overlaySpr, { main: true });
    sprites.push(overlaySpr);

    if (voiceWavBuf) {
      const voiceClip = new AudioClip(bytesToReadableStream(new Uint8Array(voiceWavBuf)), { volume: 1 });
      await voiceClip.ready;
      const voiceSpr = new OffscreenSprite(voiceClip);
      voiceSpr.time = { offset: 0, duration: Math.min(totalUs, voiceClip.meta.duration || totalUs) };
      await com.addSprite(voiceSpr);
      sprites.push(voiceSpr);
    }

    if (bgmFile) {
      const bgmClip = new AudioClip(bgmFile.stream(), {
        loop: true,
        volume: Math.max(0.02, Math.min(0.8, Number(bgmVolume) || 0.16)),
      });
      await bgmClip.ready;
      const bgmSpr = new OffscreenSprite(bgmClip);
      bgmSpr.time = { offset: 0, duration: totalUs };
      await com.addSprite(bgmSpr);
      sprites.push(bgmSpr);
    }

    const rawStream = com.output({ maxTime: totalUs });
    const fixedStream = typeof fixFMP4Duration === 'function'
      ? await fixFMP4Duration(rawStream)
      : rawStream;
    const blob = await streamToBlob(fixedStream, 'video/mp4');
    return { blob, durationSec: timeline.totalSec, width, height };
  } finally {
    for (const spr of sprites) {
      try { spr.destroy(); } catch { /* 已销毁 */ }
    }
    try { com.destroy(); } catch { /* 已销毁 */ }
  }
}
