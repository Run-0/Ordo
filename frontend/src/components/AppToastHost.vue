<template>
  <Teleport to="body">
    <div
      id="ios-toast-host"
      class="ios-top-toast-host"
      :class="{ 'is-dark-island': isDark }"
      role="region"
      aria-label="系统通知"
      aria-live="polite"
    >
      <TransitionGroup :name="isDark ? 'ios-island-toast' : 'ios-frost-toast'" tag="div" class="ios-top-toast-stack">
        <div
          v-for="item in items"
          :key="item.id"
          class="ios-top-toast n-notification"
          :class="[
            isDark ? 'is-island' : 'is-frost',
            item.content ? 'is-banner' : 'is-pill',
            `is-${item.type}`,
          ]"
          :role="item.type === 'error' ? 'alert' : 'status'"
          @click="dismiss(item.id)"
          @mouseenter="pauseTimer(item.id)"
          @mouseleave="resumeTimer(item.id)"
        >
          <span class="ios-toast-glyph" aria-hidden="true">
            <svg v-if="item.type === 'success'" width="17" height="17" viewBox="0 0 20 20" fill="none">
              <circle cx="10" cy="10" r="9" fill="#34c759" />
              <path d="M6.3 10.2l2.4 2.4 4.9-5.2" stroke="#ffffff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />
            </svg>
            <svg v-else-if="item.type === 'warning'" width="17" height="17" viewBox="0 0 20 20" fill="none">
              <circle cx="10" cy="10" r="9" fill="#ff9f0a" />
              <path d="M10 6.3v4.5M10 13.7h.01" stroke="#ffffff" stroke-width="2" stroke-linecap="round" />
            </svg>
            <svg v-else-if="item.type === 'error'" width="17" height="17" viewBox="0 0 20 20" fill="none">
              <circle cx="10" cy="10" r="9" fill="#ff3b30" />
              <path d="M7.2 7.2l5.6 5.6M12.8 7.2l-5.6 5.6" stroke="#ffffff" stroke-width="2" stroke-linecap="round" />
            </svg>
            <svg v-else width="17" height="17" viewBox="0 0 20 20" fill="none">
              <circle cx="10" cy="10" r="9" fill="#007aff" />
              <path d="M10 9v4.6M10 6.4h.01" stroke="#ffffff" stroke-width="2" stroke-linecap="round" />
            </svg>
          </span>
          <div class="ios-toast-copy">
            <div class="ios-toast-title">{{ item.title }}</div>
            <div v-if="item.content" class="ios-toast-desc">{{ item.content }}</div>
          </div>
        </div>
      </TransitionGroup>
    </div>
  </Teleport>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';

const props = defineProps({
  wb: { type: Object, required: true },
});

const MAX_VISIBLE = 3;
const items = ref([]);
const timers = new Map();
let nextId = 1;

const isDark = computed(() => Boolean(props.wb?.resolvedDark?.value));

function clearTimer(id) {
  const handle = timers.get(id);
  if (handle) {
    window.clearTimeout(handle);
    timers.delete(id);
  }
}

function dismiss(id) {
  clearTimer(id);
  items.value = items.value.filter((it) => it.id !== id);
}

function scheduleDismiss(id, ms) {
  clearTimer(id);
  if (!ms || ms <= 0) return;
  const handle = window.setTimeout(() => {
    dismiss(id);
  }, ms);
  timers.set(id, handle);
}

function pauseTimer(id) {
  clearTimer(id);
}

function resumeTimer(id) {
  const found = items.value.find((it) => it.id === id);
  if (!found) return;
  const resumeMs = found.type === 'error' || found.type === 'warning' ? 2400 : 1400;
  scheduleDismiss(id, resumeMs);
}

function push(type, rawOpts = {}) {
  const opts = typeof rawOpts === 'string' ? { title: rawOpts } : (rawOpts || {});
  const title = String(opts.title || '').trim();
  const content = opts.content != null && String(opts.content).trim() ? String(opts.content).trim() : '';
  if (!title && !content) return;

  const duration = typeof opts.duration === 'number'
    ? opts.duration
    : (type === 'error' || type === 'warning' ? 5600 : (content ? 4200 : 2900));

  // Avoid noisy duplicate back-to-back toasts with identical copy
  const dup = items.value.find((it) => it.type === type && it.title === (title || content) && it.content === (title ? content : ''));
  if (dup) {
    scheduleDismiss(dup.id, duration);
    return;
  }

  const id = nextId++;
  const entry = {
    id,
    type,
    title: title || content,
    content: title ? content : '',
    duration,
  };
  // Like native iOS / Dynamic Island: a new short status pill cleanly replaces
  // any previous short success/info pill instead of piling up over the topbar,
  // while preserving active error/warning or rich-banner alerts.
  const isShortStatus = !entry.content && (type === 'success' || type === 'info');
  let nextList = items.value;
  if (isShortStatus) {
    nextList = items.value.filter((it) => {
      const drop = !it.content && (it.type === 'success' || it.type === 'info');
      if (drop) clearTimer(it.id);
      return !drop;
    });
  }
  const kept = [entry, ...nextList];
  if (kept.length > MAX_VISIBLE) {
    kept.slice(MAX_VISIBLE).forEach((it) => clearTimer(it.id));
  }
  items.value = kept.slice(0, MAX_VISIBLE);
  scheduleDismiss(id, duration);
}

const notifierApi = {
  success: (opts) => push('success', opts),
  info: (opts) => push('info', opts),
  warning: (opts) => push('warning', opts),
  error: (opts) => push('error', opts),
};

onMounted(() => {
  props.wb.registerNotifier?.(notifierApi);
});

onBeforeUnmount(() => {
  for (const id of Array.from(timers.keys())) clearTimer(id);
  props.wb.registerNotifier?.(null);
});
</script>

<style scoped>
.ios-top-toast-host {
  position: fixed;
  top: 14px;
  left: 50%;
  transform: translateX(-50%);
  z-index: 3600;
  width: min(420px, calc(100vw - 28px));
  pointer-events: none;
}

.ios-top-toast-stack {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  position: relative;
}

.ios-top-toast {
  pointer-events: auto;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 9px;
  max-width: 100%;
  padding: 9px 16px 9px 12px;
  border-radius: 999px;
  font-size: 13.5px;
  line-height: 1.38;
  letter-spacing: -0.01em;
  user-select: none;
  will-change: transform, opacity, filter;
  transform-origin: top center;
}

.ios-top-toast.is-banner {
  width: 100%;
  border-radius: 22px;
  padding: 12px 16px 12px 13px;
  align-items: flex-start;
  gap: 10px;
}

/* 浅色模式：纯正 iOS 毛玻璃胶囊与顶部横幅 */
.ios-top-toast.is-frost {
  background: rgba(255, 255, 255, 0.84);
  backdrop-filter: blur(28px) saturate(190%);
  -webkit-backdrop-filter: blur(28px) saturate(190%);
  border: 0.5px solid rgba(255, 255, 255, 0.94);
  box-shadow:
    0 10px 30px rgba(15, 23, 42, 0.10),
    0 1.5px 4px rgba(15, 23, 42, 0.06),
    inset 0 0.5px 0 rgba(255, 255, 255, 0.96);
  color: #1d1d1f;
}

/* 深色模式：灵动岛黑胶囊（Dynamic Island） */
.ios-top-toast.is-island {
  background: #141416;
  backdrop-filter: blur(20px) saturate(160%);
  -webkit-backdrop-filter: blur(20px) saturate(160%);
  border: 0.5px solid rgba(255, 255, 255, 0.14);
  box-shadow:
    0 14px 36px rgba(0, 0, 0, 0.46),
    0 2px 8px rgba(0, 0, 0, 0.28),
    inset 0 0.5px 0 rgba(255, 255, 255, 0.16);
  color: #f5f5f7;
}

.ios-toast-glyph {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  margin-top: 1px;
}

.ios-toast-copy {
  min-width: 0;
  flex: 1;
}

.ios-toast-title {
  font-weight: 560;
  word-break: break-word;
}

.ios-toast-desc {
  margin-top: 2px;
  font-size: 12.5px;
  line-height: 1.45;
  opacity: 0.72;
  word-break: break-word;
}

/* 浅色 iOS 弹性滑落 + 柔焦上收 */
.ios-frost-toast-enter-active {
  animation: iosToastSpringIn 400ms cubic-bezier(0.22, 1.24, 0.36, 1) both;
}

.ios-frost-toast-leave-active {
  animation: iosToastSpringOut 250ms cubic-bezier(0.4, 0, 0.6, 1) forwards;
}

.ios-frost-toast-move {
  transition: transform 280ms cubic-bezier(0.22, 1, 0.36, 1);
}

/* 深色灵动岛横向弹性舒展 + 回缩 */
.ios-island-toast-enter-active {
  animation: iosIslandExpand 440ms cubic-bezier(0.24, 1.30, 0.38, 1) both;
}

.ios-island-toast-leave-active {
  animation: iosIslandCollapse 240ms cubic-bezier(0.45, 0, 0.7, 1) forwards;
}

.ios-island-toast-move {
  transition: transform 280ms cubic-bezier(0.22, 1, 0.36, 1);
}

@keyframes iosToastSpringIn {
  0% {
    opacity: 0;
    transform: translate3d(0, -24px, 0) scale(0.88);
    filter: blur(4px);
  }
  65% {
    opacity: 1;
    filter: blur(0);
  }
  100% {
    opacity: 1;
    transform: translate3d(0, 0, 0) scale(1);
    filter: blur(0);
  }
}

@keyframes iosToastSpringOut {
  0% {
    opacity: 1;
    transform: translate3d(0, 0, 0) scale(1);
    filter: blur(0);
  }
  100% {
    opacity: 0;
    transform: translate3d(0, -18px, 0) scale(0.9);
    filter: blur(4px);
  }
}

@keyframes iosIslandExpand {
  0% {
    opacity: 0;
    transform: translate3d(0, -16px, 0) scaleX(0.44) scaleY(0.76);
  }
  52% {
    opacity: 1;
  }
  100% {
    opacity: 1;
    transform: translate3d(0, 0, 0) scaleX(1) scaleY(1);
  }
}

@keyframes iosIslandCollapse {
  0% {
    opacity: 1;
    transform: translate3d(0, 0, 0) scaleX(1) scaleY(1);
  }
  100% {
    opacity: 0;
    transform: translate3d(0, -14px, 0) scaleX(0.48) scaleY(0.76);
  }
}

@media (prefers-reduced-motion: reduce) {
  .ios-frost-toast-enter-active,
  .ios-frost-toast-leave-active,
  .ios-island-toast-enter-active,
  .ios-island-toast-leave-active {
    animation-duration: 120ms !important;
  }
}
</style>
