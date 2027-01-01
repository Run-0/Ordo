<template>
  <div id="video-storyboard-live-stage" class="vp-live-stage-shell">
    <!-- 真实画幅与风格联动的零额度分镜预演画布 -->
    <div class="vp-live-stage-backdrop">
      <div
        class="vp-live-frame"
        :class="[
          s.isPortraitVideo ? 'is-portrait' : 'is-landscape',
          activeStylePalette.isLight ? 'is-light-canvas' : 'is-dark-canvas',
          playing ? 'is-playing' : '',
        ]"
        :style="{ background: activeStylePalette.bg, color: activeStylePalette.text }"
        @click="togglePlay"
      >
        <!-- 顶部画布信息条 -->
        <div class="vp-live-hud-top">
          <div class="vp-live-hud-left">
            <span class="vp-live-pill" :style="hudPillStyle">
              第 {{ s.activeScene?.sceneOrder || 1 }} 段 · {{ recipeLabel }}
            </span>
            <span class="vp-live-pill is-subtle" :style="hudPillStyle">
              {{ styleDisplayName }}
            </span>
          </div>
          <div class="vp-live-hud-right">
            <span class="vp-live-pill is-subtle" :style="hudPillStyle">
              {{ s.isPortraitVideo ? '9:16' : '16:9' }} · {{ audioModeLabel }}
            </span>
          </div>
        </div>

        <!-- 中央画面内容预演（随当前分句平滑切换并模拟运镜/转场气质） -->
        <div class="vp-live-center">
          <Transition :name="cueTransitionName" mode="out-in">
            <div
              :key="activeCueKey"
              class="vp-live-card"
              :class="`cam-${activeCueCamera}`"
              :style="stageCardStyle"
            >
              <div class="vp-live-card-meta">
                <span class="vp-live-card-tag" :style="{ background: activeStylePalette.accentSoft, color: activeStylePalette.accent }">
                  {{ currentCueBadge }}
                </span>
                <span class="vp-live-card-cam">{{ currentCueCameraLabel }}</span>
              </div>

              <div class="vp-live-card-title">
                {{ currentCueHeadline }}
              </div>

              <div v-if="currentCueAction" class="vp-live-card-desc">
                {{ currentCueAction }}
              </div>

              <div class="vp-live-rhythm-bars" aria-hidden="true">
                <span class="vp-live-bar is-main" :style="{ background: activeStylePalette.accent }" />
                <span class="vp-live-bar is-sub" :style="{ background: activeStylePalette.text }" />
                <span class="vp-live-bar is-tiny" :style="{ background: activeStylePalette.accent }" />
              </div>
            </div>
          </Transition>
        </div>

        <!-- 底部电影字幕实时渲染（随右侧剧本修改 / 抽屉换字幕样式毫秒刷新） -->
        <div class="vp-live-subtitle-zone">
          <span v-if="s.activeSubtitleStyle === 'none'" class="vp-live-sub-muted">
            （已设为隐藏字幕）
          </span>
          <span
            v-else
            class="vp-live-subtitle"
            :class="`sub-${s.activeSubtitleStyle}`"
          >
            {{ currentCueSubtitleText }}
          </span>
        </div>

        <!-- 暂停态轻提示角标 -->
        <div v-if="!playing" class="vp-live-badge-corner" :style="hudPillStyle">
          <span>实时分镜预演 · 点击画布试播</span>
        </div>
      </div>
    </div>

    <!-- 剪辑软件式分句时间轴播放条 + 一键出片入口 -->
    <div class="vp-live-controls">
      <div class="vp-live-transport">
        <button
          id="video-storyboard-play-btn"
          type="button"
          class="vp-live-play-btn"
          :aria-label="playing ? '暂停分镜预演' : '播放分镜预演'"
          @click="togglePlay"
        >
          <svg v-if="playing" width="14" height="14" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true">
            <rect x="4.5" y="3.5" width="4" height="13" rx="1.2" />
            <rect x="11.5" y="3.5" width="4" height="13" rx="1.2" />
          </svg>
          <svg v-else width="14" height="14" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true">
            <path d="M5.5 3.8c0-.9.98-1.45 1.75-.98l9.2 5.7c.72.45.72 1.51 0 1.96l-9.2 5.7c-.77.47-1.75-.08-1.75-.98V3.8z" />
          </svg>
        </button>

        <span class="vp-live-timecode">
          {{ localTime.toFixed(1) }}s / {{ totalDuration.toFixed(1) }}s
        </span>

        <div class="vp-live-timeline" role="slider" aria-label="分镜预演进度条" :aria-valuemin="0" :aria-valuemax="Number(totalDuration.toFixed(1))" :aria-valuenow="Number(localTime.toFixed(1))">
          <button
            v-for="(seg, idx) in cueTimelineSegments"
            :key="idx"
            type="button"
            class="vp-live-seg"
            :class="{ active: idx === activeCueIndex, passed: idx < activeCueIndex }"
            :style="{ flexGrow: seg.weight }"
            :title="`${seg.start.toFixed(1)}s–${seg.end.toFixed(1)}s · ${seg.text || '分镜片段'}`"
            @click="jumpToTime(seg.start + 0.04)"
          >
            <span
              class="vp-live-seg-fill"
              :style="{ width: segFillPercent(seg, idx) }"
            />
          </button>
        </div>
      </div>

      <div class="vp-live-actions">
        <n-button
          v-if="s.activeScene?.codeContent"
          id="video-rerender-preview-btn"
          size="small"
          type="primary"
          :loading="s.busyAction === 'preview_only'"
          :disabled="s.busy"
          @click="s.runPreviewSceneOnly(30)"
        >
          重新渲染预览
        </n-button>
        <n-button
          v-if="s.activeScene?.codeContent"
          size="small"
          secondary
          :loading="s.busyAction === 'preview_only'"
          :disabled="s.busy"
          @click="s.runPreviewSceneOnly(15)"
        >
          快速预览
        </n-button>
        <n-button
          id="video-stage-gen-scene-btn"
          size="small"
          :type="s.activeScene?.codeContent ? 'default' : 'primary'"
          :secondary="Boolean(s.activeScene?.codeContent)"
          :loading="s.busyAction === 'scene_code' || s.busyAction === 'gen_sample'"
          :disabled="!s.activeScene || s.busy"
          @click="s.runRegenerateSceneCode(false)"
        >
          {{
            s.activeScene?.codeContent
              ? '重新生成本段'
              : (s.activeScene?.sceneOrder === 1 ? '生成第 1 段样片' : '生成本段画面')
          }}
        </n-button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { NButton } from 'naive-ui';

const props = defineProps({
  s: { type: Object, required: true },
});

const playing = ref(false);
const localTime = ref(0);
let rafId = 0;
let lastFrameTs = 0;

function isHexColorLight(hex) {
  const m = String(hex || '').trim().match(/^#([0-9a-f]{6})$/i);
  if (!m) return false;
  const num = parseInt(m[1], 16);
  const r = (num >> 16) & 255;
  const g = (num >> 8) & 255;
  const b = num & 255;
  return (0.299 * r + 0.587 * g + 0.114 * b) > 165;
}

const activeStyleObj = computed(() => {
  const sid = props.s.activeProject?.styleId;
  if (!sid) return null;
  return (props.s.styles || []).find((st) => st.id === sid) || null;
});

const styleDisplayName = computed(() => activeStyleObj.value?.name || 'AI 自动匹配');

const activeStylePalette = computed(() => {
  const meta = activeStyleObj.value?.meta;
  if (!meta) {
    return {
      bg: 'linear-gradient(135deg, #0b1221 0%, #1d2848 52%, #291c38 100%)',
      surface: 'rgba(15, 23, 42, 0.58)',
      border: 'rgba(255, 255, 255, 0.16)',
      text: '#f8fafc',
      accent: '#f59e0b',
      accentSoft: 'rgba(245, 158, 11, 0.18)',
      radius: '14px',
      isLight: false,
    };
  }
  const stops = Array.isArray(meta.bgStops) && meta.bgStops.length >= 2
    ? meta.bgStops
    : ['#0b1221', '#162238'];
  const isLight = isHexColorLight(stops[0]);
  const accent = meta.accent || '#f59e0b';
  return {
    bg: `linear-gradient(135deg, ${stops[0]} 0%, ${stops[1]} 100%)`,
    surface: meta.surface || (isLight ? 'rgba(255, 255, 255, 0.84)' : 'rgba(15, 23, 42, 0.62)'),
    border: meta.surfaceBorder || (isLight ? 'rgba(15, 23, 42, 0.10)' : 'rgba(255, 255, 255, 0.15)'),
    text: meta.textPrimary || (isLight ? '#1c1917' : '#f8fafc'),
    accent,
    accentSoft: isLight ? 'rgba(15, 23, 42, 0.08)' : 'rgba(255, 255, 255, 0.12)',
    radius: meta.cardRadius || '14px',
    isLight,
  };
});

const hudPillStyle = computed(() => (
  activeStylePalette.value.isLight
    ? { background: 'rgba(255, 255, 255, 0.72)', borderColor: 'rgba(15, 23, 42, 0.10)', color: activeStylePalette.value.text }
    : { background: 'rgba(15, 23, 42, 0.48)', borderColor: 'rgba(255, 255, 255, 0.16)', color: activeStylePalette.value.text }
));

const stageCardStyle = computed(() => ({
  background: activeStylePalette.value.surface,
  borderColor: activeStylePalette.value.border,
  borderRadius: activeStylePalette.value.radius,
  color: activeStylePalette.value.text,
}));

const audioModeLabel = computed(() => {
  const mode = props.s.activeProject?.audioMode || 'cinema_sfx';
  const opt = (props.s.audioModeOptions || []).find((o) => o.value === mode);
  return opt?.label || '仅画面音效';
});

const recipeLabel = computed(() => {
  const val = props.s.sceneEdit?.drawMode || props.s.activeScene?.drawMode || '';
  for (const grp of props.s.segmentVisualModeOptions || []) {
    const hit = (grp.children || []).find((c) => c.value === val);
    if (hit) return hit.label;
  }
  return '动态演示';
});

const cueTimelineSegments = computed(() => {
  const subs = Array.isArray(props.s.sceneEdit?.subtitles) ? props.s.sceneEdit.subtitles : [];
  if (subs.length > 0) {
    let cursor = 0;
    return subs.map((sub, idx) => {
      const s = Number.isFinite(Number(sub?.startSec)) ? Number(sub.startSec) : cursor;
      const rawEnd = Number.isFinite(Number(sub?.endSec)) && Number(sub.endSec) > s ? Number(sub.endSec) : s + 2.4;
      cursor = rawEnd;
      const dur = Math.max(0.6, rawEnd - s);
      return {
        idx,
        start: s,
        end: rawEnd,
        weight: Math.max(1, Math.round(dur * 10)),
        text: String(sub?.text || '').trim(),
        subject: String(sub?.subject || '').trim(),
        verb: String(sub?.verb || '').trim(),
        drawMode: sub?.drawMode || '',
        mode: sub?.mode || '',
        cameraPreset: String(sub?.cameraPreset || 'auto'),
        cueTransition: String(sub?.cueTransition || 'blur_dissolve'),
      };
    });
  }
  const fallbackDur = Math.max(3, Number(props.s.activeScene?.durationSec || 5));
  return [{
    idx: 0,
    start: 0,
    end: fallbackDur,
    weight: 10,
    text: String(props.s.sceneEdit?.narration || props.s.activeScene?.narration || props.s.sceneEdit?.keyword || '').trim(),
    subject: String(props.s.sceneEdit?.keyword || '').trim(),
    verb: String(props.s.sceneEdit?.visualIntent || '').trim(),
    drawMode: '',
    mode: '',
    cameraPreset: 'auto',
    cueTransition: 'blur_dissolve',
  }];
});

const totalDuration = computed(() => {
  const last = cueTimelineSegments.value[cueTimelineSegments.value.length - 1];
  return Math.max(1, Number(last?.end || props.s.activeScene?.durationSec || 4));
});

const activeCueIndex = computed(() => {
  const segs = cueTimelineSegments.value;
  if (!segs.length) return 0;
  const t = localTime.value;
  const found = segs.findIndex((seg, idx) => {
    const isLast = idx === segs.length - 1;
    return t >= seg.start && (isLast ? t <= seg.end + 0.3 : t < seg.end);
  });
  return found >= 0 ? found : 0;
});

const activeCue = computed(() => cueTimelineSegments.value[activeCueIndex.value] || cueTimelineSegments.value[0]);

const activeCueKey = computed(() => `${props.s.activeScene?.id || 'sc'}-${activeCueIndex.value}`);

const activeCueCamera = computed(() => activeCue.value?.cameraPreset || 'auto');

const cueTransitionName = computed(() => {
  const tr = activeCue.value?.cueTransition || 'blur_dissolve';
  if (tr === 'cut') return 'vp-cue-cut';
  if (tr === 'soft_slide') return 'vp-cue-slide';
  if (tr === 'zoom_through') return 'vp-cue-zoom';
  return 'vp-cue-blur';
});

const currentCueBadge = computed(() => {
  const cue = activeCue.value;
  const tag = props.s.formatDrawMode ? props.s.formatDrawMode(cue) : '画面';
  return `镜头 ${activeCueIndex.value + 1}/${cueTimelineSegments.value.length} · ${tag}`;
});

const currentCueCameraLabel = computed(() => {
  const camVal = activeCueCamera.value;
  const hit = (props.s.cameraPresetOptions || []).find((o) => o.value === camVal);
  return hit ? hit.label.replace(/（默认）/, '') : '智能电影感';
});

const currentCueHeadline = computed(() => {
  const cue = activeCue.value;
  return cue?.subject
    || props.s.sceneEdit?.keyword
    || props.s.activeScene?.keyword
    || props.s.activeProject?.title
    || '分镜画面预览';
});

const currentCueAction = computed(() => {
  const cue = activeCue.value;
  return cue?.verb || props.s.sceneEdit?.visualIntent || '';
});

const currentCueSubtitleText = computed(() => {
  const txt = activeCue.value?.text;
  return txt || props.s.sceneEdit?.keyword || '（本段无字幕文案）';
});

function segFillPercent(seg, idx) {
  if (idx < activeCueIndex.value) return '100%';
  if (idx > activeCueIndex.value) return '0%';
  const span = Math.max(0.1, seg.end - seg.start);
  const ratio = Math.min(1, Math.max(0, (localTime.value - seg.start) / span));
  return `${(ratio * 100).toFixed(1)}%`;
}

function stopLoop() {
  playing.value = false;
  if (rafId) {
    window.cancelAnimationFrame(rafId);
    rafId = 0;
  }
  lastFrameTs = 0;
}

function stepFrame(ts) {
  if (!playing.value) return;
  if (!lastFrameTs) lastFrameTs = ts;
  const dt = Math.min(0.12, (ts - lastFrameTs) / 1000);
  lastFrameTs = ts;
  let next = localTime.value + dt;
  if (next >= totalDuration.value) {
    next = 0;
  }
  localTime.value = next;
  props.s.videoCurrentTime = next;
  rafId = window.requestAnimationFrame(stepFrame);
}

function togglePlay() {
  if (playing.value) {
    stopLoop();
  } else {
    playing.value = true;
    lastFrameTs = 0;
    props.s.videoCurrentTime = localTime.value;
    rafId = window.requestAnimationFrame(stepFrame);
  }
}

function jumpToTime(sec) {
  const clamped = Math.min(Math.max(0, Number(sec) || 0), totalDuration.value);
  localTime.value = clamped;
  props.s.videoCurrentTime = clamped;
}

// Sync when user clicks a cue's "▶" button in right inspector
watch(() => props.s.videoCurrentTime, (val) => {
  if (typeof val !== 'number' || val < 0) return;
  if (Math.abs(val - localTime.value) > 0.18) {
    localTime.value = Math.min(Math.max(0, val), totalDuration.value);
  }
});

// Reset cleanly on scene switch
watch(() => props.s.activeScene?.id, () => {
  stopLoop();
  localTime.value = 0;
});

onBeforeUnmount(() => {
  stopLoop();
});
</script>
