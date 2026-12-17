<template>
  <n-modal
    :show="show"
    :mask-closable="!verifying"
    :close-on-esc="!verifying"
    transform-origin="center"
    @update:show="val => { if (!val) closeModal(); }"
  >
    <div
      id="slider-captcha-modal"
      class="captcha-card"
      :class="{ 'is-shake': shaking }"
      :data-challenge-id="challenge?.challengeId || ''"
      role="dialog"
      aria-modal="true"
      aria-labelledby="slider-captcha-title"
    >
      <div class="captcha-head">
        <span id="slider-captcha-title" class="captcha-title">
          {{ wb.l('安全验证', 'Security check') }}
        </span>
        <div class="captcha-head-actions">
          <button
            id="captcha-refresh-btn"
            type="button"
            class="captcha-icon-btn"
            :disabled="loading || verifying"
            :title="wb.l('换一张', 'Refresh')"
            :aria-label="wb.l('刷新拼图', 'Refresh puzzle')"
            @click="loadChallenge"
          >
            <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <path d="M21 12a9 9 0 1 1-2.64-6.36" />
              <polyline points="21 3 21 9 15 9" />
            </svg>
          </button>
          <button
            id="captcha-close-btn"
            type="button"
            class="captcha-icon-btn"
            :disabled="verifying"
            :title="wb.l('关闭', 'Close')"
            :aria-label="wb.l('关闭验证', 'Close')"
            @click="closeModal"
          >
            <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <line x1="18" y1="6" x2="6" y2="18" />
              <line x1="6" y1="6" x2="18" y2="18" />
            </svg>
          </button>
        </div>
      </div>

      <div class="captcha-stage" :style="{ width: `${stageW}px`, height: `${stageH}px` }">
        <div v-if="loading && !challenge" class="captcha-loading">
          <n-spin size="small" />
        </div>
        <template v-else-if="challenge">
          <img
            class="captcha-bg"
            :src="challenge.bgImage"
            :width="stageW"
            :height="stageH"
            alt=""
            draggable="false"
          />
          <img
            id="captcha-piece-img"
            class="captcha-piece"
            :class="{ 'is-dragging': dragging, 'is-success': status === 'success' }"
            :src="challenge.pieceImage"
            :width="tileSize"
            :height="tileSize"
            :style="{ left: `${offsetX}px`, top: `${challenge.y}px` }"
            alt=""
            draggable="false"
          />
        </template>
        <div v-if="status === 'success'" class="captcha-success-mask">
          <span class="captcha-check-badge" aria-hidden="true">✓</span>
        </div>
      </div>

      <div
        ref="trackRef"
        class="captcha-track"
        :class="{ 'is-dragging': dragging, 'is-success': status === 'success', 'is-error': status === 'error' }"
        :style="{ width: `${stageW}px` }"
      >
        <div class="captcha-track-fill" :style="{ width: offsetX > 0 ? `${thumbX + THUMB_W / 2}px` : '0px' }"></div>
        <span class="captcha-track-hint" :style="{ opacity: offsetX > 12 || status !== 'idle' ? 0 : 1 }">
          {{ wb.l('向右滑动完成拼图', 'Slide to complete') }}
        </span>
        <button
          id="captcha-slider-thumb"
          type="button"
          class="captcha-thumb"
          :class="{ 'is-dragging': dragging, 'is-success': status === 'success', 'is-error': status === 'error' }"
          :style="{ transform: `translate3d(${thumbX}px, 0, 0)` }"
          :disabled="loading || verifying || !challenge || status === 'success'"
          :aria-label="wb.l('拖动滑块对齐拼图', 'Drag slider to fit puzzle')"
          @pointerdown="onPointerDown"
          @pointermove="onPointerMove"
          @pointerup="onPointerUp"
          @pointercancel="onPointerUp"
        >
          <span v-if="status === 'success'" aria-hidden="true">✓</span>
          <span v-else-if="verifying" class="captcha-thumb-dot" aria-hidden="true"></span>
          <svg v-else viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <polyline points="9 6 15 12 9 18" />
          </svg>
        </button>
      </div>

      <p v-if="errorMsg" id="captcha-error-msg" class="captcha-error" role="alert">{{ errorMsg }}</p>
    </div>
  </n-modal>
</template>

<script setup>
import { ref, computed, watch } from 'vue';
import { NModal, NSpin } from 'naive-ui';

const props = defineProps({
  show: { type: Boolean, default: false },
  wb: { type: Object, required: true },
});

const emit = defineEmits(['close', 'verified']);

const THUMB_W = 44;
const TRACK_PAD = 3;

const trackRef = ref(null);
const challenge = ref(null);
const loading = ref(false);
const verifying = ref(false);
const dragging = ref(false);
const shaking = ref(false);
const status = ref('idle'); // idle | success | error
const errorMsg = ref('');
const offsetX = ref(0);

const stageW = computed(() => challenge.value?.width || 310);
const stageH = computed(() => challenge.value?.height || 156);
const tileSize = computed(() => challenge.value?.tileSize || 60);
const maxOffset = computed(() => challenge.value?.maxOffset || (stageW.value - tileSize.value));
const maxThumbTravel = computed(() => Math.max(1, stageW.value - THUMB_W - TRACK_PAD * 2));
const thumbX = computed(() => {
  const ratio = maxOffset.value > 0 ? offsetX.value / maxOffset.value : 0;
  return Number((ratio * maxThumbTravel.value).toFixed(2));
});

let startClientX = 0;
let startTime = 0;
let trail = [];
let activePointerId = null;

async function loadChallenge() {
  loading.value = true;
  verifying.value = false;
  dragging.value = false;
  status.value = 'idle';
  errorMsg.value = '';
  offsetX.value = 0;
  trail = [];
  try {
    challenge.value = await props.wb.fetchAuthCaptcha();
  } catch (err) {
    challenge.value = null;
    errorMsg.value = err instanceof Error ? err.message : props.wb.l('加载验证失败，请重试', 'Failed to load puzzle');
  } finally {
    loading.value = false;
  }
}

watch(() => props.show, open => {
  if (open) {
    void loadChallenge();
  } else {
    dragging.value = false;
    activePointerId = null;
  }
});

function closeModal() {
  if (verifying.value) return;
  emit('close');
}

function triggerShake() {
  shaking.value = false;
  window.requestAnimationFrame(() => {
    shaking.value = true;
    window.setTimeout(() => { shaking.value = false; }, 380);
  });
}

function onPointerDown(event) {
  if (loading.value || verifying.value || !challenge.value || status.value === 'success') return;
  dragging.value = true;
  status.value = 'idle';
  errorMsg.value = '';
  activePointerId = event.pointerId;
  startClientX = event.clientX;
  startTime = performance.now();
  offsetX.value = 0;
  trail = [[0, Math.round(event.clientY), 0]];
  try {
    event.currentTarget?.setPointerCapture?.(event.pointerId);
  } catch { /* ignore */ }
}

function onPointerMove(event) {
  if (!dragging.value || activePointerId !== event.pointerId) return;
  const rawDx = event.clientX - startClientX;
  const clampedThumb = Math.max(0, Math.min(maxThumbTravel.value, rawDx));
  const nextOffset = Number(((clampedThumb / maxThumbTravel.value) * maxOffset.value).toFixed(2));
  offsetX.value = nextOffset;
  if (trail.length < 360) {
    trail.push([nextOffset, Math.round(event.clientY), Math.round(performance.now() - startTime)]);
  }
}

async function onPointerUp(event) {
  if (!dragging.value || activePointerId !== event.pointerId) return;
  dragging.value = false;
  activePointerId = null;
  try {
    event.currentTarget?.releasePointerCapture?.(event.pointerId);
  } catch { /* ignore */ }

  const durationMs = Math.round(performance.now() - startTime);
  if (offsetX.value < 16) {
    offsetX.value = 0;
    trail = [];
    return;
  }
  trail.push([offsetX.value, Math.round(event.clientY), durationMs]);

  verifying.value = true;
  try {
    const res = await props.wb.verifyAuthCaptcha({
      challengeId: challenge.value.challengeId,
      offsetX: offsetX.value,
      durationMs,
      trail,
    });
    status.value = 'success';
    window.setTimeout(() => {
      verifying.value = false;
      emit('verified', res.captchaToken);
    }, 260);
  } catch (err) {
    verifying.value = false;
    status.value = 'error';
    errorMsg.value = err instanceof Error ? err.message : props.wb.l('未对齐，请重试', 'Try again');
    triggerShake();
    const shouldRefresh = err?.code === 'CAPTCHA_REFRESH' || err?.code === 'CAPTCHA_EXPIRED';
    window.setTimeout(() => {
      if (!props.show) return;
      if (shouldRefresh) {
        void loadChallenge();
      } else {
        offsetX.value = 0;
        status.value = 'idle';
      }
    }, 420);
  }
}
</script>

<style scoped>
.captcha-card {
  width: 358px;
  max-width: calc(100vw - 32px);
  background: var(--bg-surface);
  border: 1px solid var(--border-default);
  border-radius: 18px;
  box-shadow: var(--shadow-float);
  padding: 18px 24px 20px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 14px;
  user-select: none;
}

.captcha-card.is-shake {
  animation: captcha-shake 0.34s cubic-bezier(0.36, 0.07, 0.19, 0.97);
}

@keyframes captcha-shake {
  0%, 100% { transform: translateX(0); }
  20% { transform: translateX(-7px); }
  45% { transform: translateX(6px); }
  70% { transform: translateX(-4px); }
  88% { transform: translateX(2px); }
}

.captcha-head {
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.captcha-title {
  font-size: 15px;
  font-weight: 600;
  color: var(--text-primary);
  letter-spacing: -0.01em;
}

.captcha-head-actions {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.captcha-icon-btn {
  width: 28px;
  height: 28px;
  border: none;
  border-radius: 8px;
  background: transparent;
  color: var(--text-muted);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: background-color 0.15s ease, color 0.15s ease;
}

.captcha-icon-btn:hover:not(:disabled) {
  background: var(--bg-hover-subtle);
  color: var(--text-primary);
}

.captcha-icon-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.captcha-stage {
  position: relative;
  border-radius: 12px;
  overflow: hidden;
  border: 1px solid var(--border-subtle);
  background: var(--bg-inset);
  flex-shrink: 0;
}

.captcha-loading {
  width: 100%;
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
}

.captcha-bg {
  display: block;
  width: 100%;
  height: 100%;
  pointer-events: none;
}

.captcha-piece {
  position: absolute;
  pointer-events: none;
  will-change: left;
  transition: left 0.22s cubic-bezier(0.22, 1, 0.36, 1);
}

.captcha-piece.is-dragging {
  transition: none;
}

.captcha-success-mask {
  position: absolute;
  inset: 0;
  background: rgba(16, 185, 129, 0.18);
  backdrop-filter: blur(2px);
  display: flex;
  align-items: center;
  justify-content: center;
}

.captcha-check-badge {
  width: 40px;
  height: 40px;
  border-radius: 999px;
  background: #10b981;
  color: #ffffff;
  font-size: 20px;
  font-weight: 700;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 8px 20px rgba(16, 185, 129, 0.35);
}

.captcha-track {
  position: relative;
  height: 42px;
  border-radius: 12px;
  background: var(--bg-inset);
  border: 1px solid var(--border-subtle);
  display: flex;
  align-items: center;
  padding: 3px;
  overflow: hidden;
}

.captcha-track-fill {
  position: absolute;
  top: 0;
  left: 0;
  bottom: 0;
  background: var(--accent-soft);
  border-radius: 11px 0 0 11px;
  pointer-events: none;
  transition: width 0.22s cubic-bezier(0.22, 1, 0.36, 1), background-color 0.16s ease;
}

.captcha-track.is-dragging .captcha-track-fill {
  transition: none;
}

.captcha-track.is-success .captcha-track-fill {
  background: rgba(16, 185, 129, 0.22);
}

.captcha-track.is-error .captcha-track-fill {
  background: var(--err-bg);
}

.captcha-track-hint {
  position: relative;
  z-index: 1;
  width: 100%;
  text-align: center;
  padding-left: 22px;
  font-size: 13px;
  color: var(--text-muted);
  pointer-events: none;
  transition: opacity 0.14s ease;
}

.captcha-thumb {
  position: absolute;
  left: 3px;
  top: 3px;
  z-index: 2;
  width: 44px;
  height: 34px;
  border-radius: 9px;
  border: 1px solid var(--border-default);
  background: var(--bg-surface);
  color: var(--text-primary);
  box-shadow: 0 2px 8px rgba(15, 23, 42, 0.10);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: grab;
  touch-action: none;
  will-change: transform;
  transition: transform 0.22s cubic-bezier(0.22, 1, 0.36, 1), background-color 0.15s ease, color 0.15s ease, border-color 0.15s ease;
}

.captcha-thumb.is-dragging {
  transition: none;
  cursor: grabbing;
  border-color: var(--accent);
  color: var(--accent);
}

.captcha-thumb.is-success {
  background: #10b981;
  border-color: #10b981;
  color: #ffffff;
}

.captcha-thumb.is-error {
  background: #ef4444;
  border-color: #ef4444;
  color: #ffffff;
}

.captcha-thumb-dot {
  width: 12px;
  height: 12px;
  border: 2px solid currentColor;
  border-top-color: transparent;
  border-radius: 999px;
  animation: captcha-spin 0.7s linear infinite;
}

@keyframes captcha-spin {
  to { transform: rotate(360deg); }
}

.captcha-error {
  margin: -4px 0 0;
  width: 100%;
  text-align: center;
  font-size: 12.5px;
  color: var(--err-text);
}
</style>
