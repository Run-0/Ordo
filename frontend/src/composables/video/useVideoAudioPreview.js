import { ref } from 'vue';
import { voicePresetOptions as DEFAULT_VOICE_PRESETS } from './videoStudioConstants.js';

export const VOICE_PREVIEW_SAMPLE_TEXT = '生活就像海洋，只有意志坚强的人才能到达彼岸。';

const VALID_VOICE_ID_SET = new Set(DEFAULT_VOICE_PRESETS.map((v) => v.value));

export const LEGACY_VOICE_REMAP = {
  'zh-CN-XiaoyiNeural': 'zh-CN-XiaoxiaoNeural:warm',
  'zh-CN-YunyangNeural': 'zh-CN-YunjianNeural',
};

const VOICE_GROUP_META = [
  { key: 'mandarin', label: '质感普通话 · 核心精选' },
  { key: 'taiwan', label: '温润台湾腔 · 情感与美学' },
  { key: 'bilingual', label: '中英混排 · 播客对话感' },
];

export function normalizeFrontendVoiceId(raw) {
  const clean = String(raw || '').trim();
  const mapped = LEGACY_VOICE_REMAP[clean] || clean;
  return VALID_VOICE_ID_SET.has(mapped) ? mapped : 'zh-CN-XiaoxiaoNeural';
}

export function buildGroupedRichVoiceOptions(voiceOptions = []) {
  const buckets = { mandarin: [], taiwan: [], bilingual: [] };
  for (const opt of voiceOptions || []) {
    if (!opt?.value) continue;
    const cat = opt.category || 'mandarin';
    const bucket = buckets[cat] || buckets.mandarin;
    bucket.push({
      value: opt.value,
      label: opt.label,
      hint: opt.hint || '免费高质感声线',
      glyph: 'mic',
      previewType: 'voice',
      previewKey: `voice:${opt.value}`,
    });
  }
  const result = [];
  for (const grp of VOICE_GROUP_META) {
    const items = buckets[grp.key];
    if (!items.length) continue;
    result.push({ isGroupHeader: true, key: `voice-grp-${grp.key}`, label: grp.label });
    result.push(...items);
  }
  return result;
}

// Minimal offline fallback only; full names/hints are loaded from /api/video/bgm (Python single source of truth).
export const FALLBACK_BUILTIN_BGMS = [
  { id: 'boombap-vinyl-88', name: '复古黑胶 Boom Bap', bpm: 88, category: 'hiphop_classic', isBuiltin: true },
  { id: 'boombap-midnight-92', name: '深夜电台 Boom Bap', bpm: 92, category: 'hiphop_classic', isBuiltin: true },
  { id: 'jazzhop-nujabes-84', name: 'Nujabes 爵士嘻哈', bpm: 84, category: 'hiphop_classic', isBuiltin: true },
  { id: 'boombap-ny90s-90', name: '纽约 90s Boom Bap', bpm: 90, category: 'hiphop_classic', isBuiltin: true },
  { id: 'trap-dark-136', name: '暗黑极简 Trap', bpm: 136, category: 'hiphop_modern', isBuiltin: true },
  { id: 'trap-velvet-140', name: '丝绒节奏 Trap', bpm: 140, category: 'hiphop_modern', isBuiltin: true },
  { id: 'drill-uk-142', name: 'UK Drill', bpm: 142, category: 'hiphop_modern', isBuiltin: true },
  { id: 'gfunk-westcoast-95', name: '西海岸 G-Funk', bpm: 95, category: 'hiphop_modern', isBuiltin: true },
  { id: 'trap-cloud-130', name: '空灵云端 Trap', bpm: 130, category: 'hiphop_modern', isBuiltin: true },
  { id: 'cinema-cello-76', name: '电影大提琴脉冲', bpm: 76, category: 'cinema', isBuiltin: true },
  { id: 'zen-felt-piano-72', name: '京都毛毡钢琴', bpm: 72, category: 'cinema', isBuiltin: true },
  { id: 'editorial-plucks-104', name: '刊物极简拨弦', bpm: 104, category: 'cinema', isBuiltin: true },
  { id: 'warm-study-96', name: '轻盈 Lo-Fi 鼓点', bpm: 96, category: 'classic', isBuiltin: true },
  { id: 'pulse-minimal-120', name: '极简鼓点', bpm: 120, category: 'classic', isBuiltin: true },
  { id: 'data-drive-128', name: '利落卡点', bpm: 128, category: 'classic', isBuiltin: true },
];

export const BUILTIN_BGM_ID_SET = new Set(FALLBACK_BUILTIN_BGMS.map((b) => b.id));
const BUILTIN_BGM_BY_ID = new Map(FALLBACK_BUILTIN_BGMS.map((b) => [b.id, b]));

const BGM_GROUP_META = [
  { key: 'custom', label: '我的上传配乐' },
  { key: 'hiphop_classic', label: '经典嘻哈 · Boom Bap & 爵士嘻哈' },
  { key: 'hiphop_modern', label: '现代律动 · Trap / Drill / G-Funk' },
  { key: 'cinema', label: '电影与刊物氛围' },
  { key: 'classic', label: '经典节奏律动' },
];

export function buildGroupedRichBgmOptions(tracks = [], { includeNone = false } = {}) {
  const source = Array.isArray(tracks) && tracks.length ? tracks : FALLBACK_BUILTIN_BGMS;
  const buckets = { custom: [], hiphop_classic: [], hiphop_modern: [], cinema: [], classic: [] };
  for (const raw of source) {
    if (!raw?.id) continue;
    const meta = BUILTIN_BGM_BY_ID.get(raw.id);
    const isCustom = raw.isBuiltin === false || (!BUILTIN_BGM_ID_SET.has(raw.id) && Boolean(raw.mediaUrl));
    const rawCat = raw.category === 'hiphop' ? meta?.category : raw.category;
    const cat = isCustom ? 'custom' : (rawCat || meta?.category || 'classic');
    const bucket = buckets[cat] || buckets.classic;
    const bpm = Number(raw.bpm || meta?.bpm || 120);
    bucket.push({
      value: raw.id,
      label: `${raw.name || meta?.name || raw.id} (${bpm} BPM)`,
      hint: raw.hint || meta?.hint || (isCustom ? '用户自定义上传音频' : ''),
      glyph: 'music',
      previewType: 'bgm',
      previewKey: `bgm:${raw.id}`,
    });
  }
  const result = [];
  if (includeNone) {
    result.push({
      value: '',
      label: '无配乐（人声 + 微弱氛围音）',
      hint: '纯净旁白，零配乐干扰',
      glyph: 'mute',
      previewType: '',
      previewKey: '',
    });
  }
  for (const grp of BGM_GROUP_META) {
    const items = buckets[grp.key];
    if (!items.length) continue;
    result.push({ isGroupHeader: true, key: `bgm-grp-${grp.key}`, label: grp.label });
    result.push(...items);
  }
  return result;
}

function base64ToBlobUrl(base64, mimeType = 'audio/mpeg') {
  const binStr = window.atob(base64);
  const len = binStr.length;
  const bytes = new Uint8Array(len);
  for (let i = 0; i < len; i += 1) {
    bytes[i] = binStr.charCodeAt(i);
  }
  const blob = new Blob([bytes], { type: mimeType || 'audio/mpeg' });
  return URL.createObjectURL(blob);
}

export function useVideoAudioPreview({ wb, bgmTracks }) {
  const audioPreviewPlayingKey = ref('');
  const audioPreviewLoadingKey = ref('');
  const objectUrlCache = new Map();
  let currentAudio = null;
  let playSeq = 0;

  function stopAudioPreview() {
    playSeq += 1;
    if (currentAudio) {
      try {
        currentAudio.pause();
        currentAudio.currentTime = 0;
      } catch (err) {
        console.debug('[video-audio-preview] reset audio skipped', err);
      }
      currentAudio = null;
    }
    audioPreviewPlayingKey.value = '';
    audioPreviewLoadingKey.value = '';
  }

  function startAudioUrl(key, url, seq) {
    if (seq !== playSeq) return;
    const audio = new Audio(url);
    currentAudio = audio;
    audioPreviewLoadingKey.value = '';
    audioPreviewPlayingKey.value = key;
    audio.addEventListener('ended', () => {
      if (currentAudio === audio) {
        currentAudio = null;
        audioPreviewPlayingKey.value = '';
      }
    });
    audio.addEventListener('error', () => {
      if (currentAudio === audio) {
        currentAudio = null;
        audioPreviewPlayingKey.value = '';
        wb.notify?.({ type: 'warning', title: '音频试听播放失败，请稍后重试' });
      }
    });
    const playPromise = audio.play();
    if (playPromise && typeof playPromise.catch === 'function') {
      playPromise.catch(() => {
        if (currentAudio === audio) {
          currentAudio = null;
          audioPreviewPlayingKey.value = '';
          wb.notify?.({ type: 'warning', title: '浏览器阻止了音频自动播放，请再次点击试听' });
        }
      });
    }
  }

  async function toggleVoicePreview(voiceId) {
    const cleanVoice = String(voiceId || '').trim();
    if (!cleanVoice) return;
    const key = `voice:${cleanVoice}`;
    if (audioPreviewPlayingKey.value === key || audioPreviewLoadingKey.value === key) {
      stopAudioPreview();
      return;
    }
    stopAudioPreview();
    const seq = ++playSeq;
    const cached = objectUrlCache.get(key);
    if (cached) {
      startAudioUrl(key, cached, seq);
      return;
    }
    audioPreviewLoadingKey.value = key;
    try {
      const res = await wb.request('/api/tts/synthesize', {
        method: 'POST',
        body: {
          text: VOICE_PREVIEW_SAMPLE_TEXT,
          voice: cleanVoice,
          rate: 0,
        },
        timeoutMs: 18000,
      });
      if (seq !== playSeq) return;
      if (!res?.audioBase64) {
        throw new Error('声线试听音频返回为空');
      }
      const url = base64ToBlobUrl(res.audioBase64, res.mimeType || 'audio/mpeg');
      objectUrlCache.set(key, url);
      startAudioUrl(key, url, seq);
    } catch (err) {
      if (seq === playSeq) {
        audioPreviewLoadingKey.value = '';
        audioPreviewPlayingKey.value = '';
        wb.notify?.({ type: 'warning', title: err?.message || '配音声线试听暂不可用，请稍后重试' });
      }
    }
  }

  async function toggleBgmPreview(bgmId) {
    const cleanId = String(bgmId || '').trim();
    if (!cleanId) return;
    const key = `bgm:${cleanId}`;
    if (audioPreviewPlayingKey.value === key || audioPreviewLoadingKey.value === key) {
      stopAudioPreview();
      return;
    }
    stopAudioPreview();
    const seq = ++playSeq;
    const localTrack = (bgmTracks.value || []).find((t) => t.id === cleanId);
    if (localTrack?.mediaUrl) {
      startAudioUrl(key, localTrack.mediaUrl, seq);
      return;
    }
    const cached = objectUrlCache.get(key);
    if (cached) {
      startAudioUrl(key, cached, seq);
      return;
    }
    audioPreviewLoadingKey.value = key;
    try {
      const res = await wb.request(`/api/video/bgm/${encodeURIComponent(cleanId)}/preview`, {
        method: 'GET',
        timeoutMs: 15000,
      });
      if (seq !== playSeq) return;
      if (res?.mediaUrl) {
        startAudioUrl(key, res.mediaUrl, seq);
        return;
      }
      if (!res?.audioBase64) {
        throw new Error('配乐试听音频返回为空');
      }
      const url = base64ToBlobUrl(res.audioBase64, res.mimeType || 'audio/wav');
      objectUrlCache.set(key, url);
      startAudioUrl(key, url, seq);
    } catch (err) {
      if (seq === playSeq) {
        audioPreviewLoadingKey.value = '';
        audioPreviewPlayingKey.value = '';
        wb.notify?.({ type: 'warning', title: err?.message || '配乐试听暂不可用，请稍后重试' });
      }
    }
  }

  function previewAudioOption(opt) {
    if (!opt) return;
    if (opt.previewType === 'voice') {
      void toggleVoicePreview(opt.value);
    } else if (opt.previewType === 'bgm') {
      void toggleBgmPreview(opt.value);
    }
  }

  function disposeAudioPreview() {
    stopAudioPreview();
    for (const url of objectUrlCache.values()) {
      try {
        URL.revokeObjectURL(url);
      } catch (err) {
        console.debug('[video-audio-preview] revokeObjectURL skipped', err);
      }
    }
    objectUrlCache.clear();
  }

  return {
    audioPreviewPlayingKey,
    audioPreviewLoadingKey,
    stopAudioPreview,
    toggleVoicePreview,
    toggleBgmPreview,
    previewAudioOption,
    disposeAudioPreview,
  };
}
