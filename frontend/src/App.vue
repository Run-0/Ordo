<template>
  <n-config-provider
    :theme="wb.resolvedDark.value ? darkTheme : null"
    :theme-overrides="activeThemeOverrides"
    :locale="wb.isEn.value ? enUS : zhCN"
    :date-locale="wb.isEn.value ? dateEnUS : dateZhCN"
  >
    <AppToastHost :wb="wb" />
    <!-- 仅在开启液态玻璃时挂载 @wxperia/liquid-glass-vue 按键折射滤镜 -->
    <LiquidGlassStage v-if="wb.prefs.liquidGlass" />
    <a class="skip-link" href="#main-content">{{ wb.l('跳到主要内容', 'Skip to main content') }}</a>

    <div v-if="wb.bootLoading.value" id="boot-state" class="ios-card" style="max-width:440px;margin:60px auto;text-align:center;" role="status">
      <n-spin size="medium" />
      <p class="muted-label">{{ wb.l('正在读取工作台环境…', 'Loading workbench…') }}</p>
    </div>

    <AuthPage v-else-if="wb.authRequired.value" :wb="wb" />

    <div v-else class="app-layout">
      <SidebarNav
        :wb="wb"
        :active-page="wb.settingsOpen.value ? '' : wb.page.value"
        :settings-active="wb.settingsOpen.value"
        :collapsed="wb.sidebarCollapsed.value"
        :liquid-glass="wb.prefs.liquidGlass"
        @navigate="wb.navigate($event)"
        @toggle-collapse="wb.sidebarCollapsed.value = !wb.sidebarCollapsed.value"
        @open-settings="wb.openSettings('prefs')"
      />

      <main id="main-content" class="main-content" :class="{ 'main-content--flush': !wb.settingsOpen.value && wb.page.value === 'video' }" tabindex="-1" :aria-busy="(wb.busy.value || wb.aiTask.active) ? 'true' : undefined">
        <div v-if="wb.bootError.value" id="boot-error" class="ios-card" style="max-width:520px;margin:48px auto;">
          <strong style="font-size:16px;">{{ wb.l('无法读取工作台数据', 'Unable to load workbench data') }}</strong>
          <p id="boot-error-message" class="muted-label" style="color:var(--text-secondary);">{{ wb.bootError.value }}</p>
          <div>
            <n-button id="retry-state" secondary size="small" :disabled="wb.busy.value" @click="wb.boot()">
              {{ wb.l('重试读取', 'Retry') }}
            </n-button>
          </div>
        </div>

        <div v-else id="pages">
          <Transition name="ios-page"><PlanningPage v-show="!wb.settingsOpen.value && wb.page.value === 'planning'" :wb="wb" /></Transition>
          <Transition name="ios-page"><IdeaPage v-show="!wb.settingsOpen.value && wb.page.value === 'idea'" :wb="wb" /></Transition>
          <Transition name="ios-page"><StudioPage v-show="!wb.settingsOpen.value && wb.page.value === 'studio'" :wb="wb" /></Transition>
          <Transition name="ios-page"><VideoPage v-if="videoMounted" v-show="!wb.settingsOpen.value && wb.page.value === 'video'" :wb="wb" /></Transition>
          <Transition name="ios-page"><SourcesPage v-show="!wb.settingsOpen.value && wb.page.value === 'sources'" :wb="wb" /></Transition>
          <Transition name="ios-page"><PublishPage v-show="!wb.settingsOpen.value && wb.page.value === 'publish'" :wb="wb" /></Transition>
          <Transition name="ios-page"><ReportPage v-show="!wb.settingsOpen.value && wb.page.value === 'report'" :wb="wb" /></Transition>
          <Transition name="ios-page"><DiagnosePage v-show="!wb.settingsOpen.value && wb.page.value === 'diagnose'" :wb="wb" /></Transition>
          <SettingsModal :wb="wb" />
        </div>
      </main>
    </div>

    <n-modal
      :show="wb.confirmModal.show"
      :mask-closable="true"
      :close-on-esc="true"
      transform-origin="center"
      @update:show="show => { if (!show) wb.resolveConfirm(false); }"
    >
      <div
        id="confirm-dialog"
        class="confirm-dialog-card"
        :class="{ 'is-dark': wb.resolvedDark.value }"
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="confirm-dialog-title"
        aria-describedby="confirm-dialog-desc"
      >
        <h3 id="confirm-dialog-title" class="confirm-dialog-title">
          {{ wb.confirmModal.title }}
        </h3>
        <p id="confirm-dialog-desc" class="confirm-dialog-desc">
          {{ wb.confirmModal.content }}
        </p>
        <div class="confirm-dialog-actions">
          <button
            id="confirm-dialog-cancel"
            type="button"
            class="ios-alert-btn ios-alert-btn-cancel"
            @click="wb.resolveConfirm(false)"
          >
            {{ wb.confirmModal.negativeText }}
          </button>
          <button
            id="confirm-dialog-ok"
            type="button"
            class="ios-alert-btn"
            :class="wb.confirmModal.type === 'error' ? 'ios-alert-btn-error' : wb.confirmModal.type === 'warning' ? 'ios-alert-btn-warning' : 'ios-alert-btn-primary'"
            @click="wb.resolveConfirm(true)"
          >
            {{ wb.confirmModal.positiveText }}
          </button>
        </div>
      </div>
    </n-modal>

    <div
      v-if="wb.aiTask.active && (wb.settingsOpen.value || !wb.aiTask.page || wb.page.value !== wb.aiTask.page)"
      id="ai-background-pill"
      class="ai-bg-pill"
      role="status"
      aria-live="polite"
    >
      <span class="ai-bg-dot" aria-hidden="true"></span>
      <span>{{ wb.isEn.value ? `${wb.aiTask.label} running (${wb.formatElapsed(wb.aiTask.elapsedSec)})` : `${wb.aiTask.label}后台运行中（${wb.formatElapsed(wb.aiTask.elapsedSec)}）` }}</span>
      <n-button v-if="wb.aiTask.page" size="tiny" type="primary" secondary @click="wb.returnToActiveAiTask()">
        {{ wb.l('回到查看', 'View') }}
      </n-button>
      <n-button size="tiny" type="error" secondary :loading="wb.aiTask.cancelling" @click="wb.cancelActiveAiTask()">
        {{ wb.l('停止', 'Stop') }}
      </n-button>
    </div>

    <div id="toast-region" class="toast-region" role="status" aria-live="polite" aria-atomic="true">
      <div v-if="wb.toast.message" :key="wb.toast.key" class="ios-toast" :class="{ error: wb.toast.error }">
        {{ wb.toast.message }}
      </div>
    </div>
  </n-config-provider>
</template>

<script setup>
import { computed, defineAsyncComponent, onMounted, onBeforeUnmount, ref, watch } from 'vue';
import { NConfigProvider, NSpin, NButton, NModal, darkTheme, zhCN, dateZhCN, enUS, dateEnUS } from 'naive-ui';
import { buildThemeOverrides } from './theme.js';
import { useWorkbench } from './composables/useWorkbench.js';
import AppToastHost from './components/AppToastHost.vue';
import SidebarNav from './components/SidebarNav.vue';
import LiquidGlassStage from './components/LiquidGlassStage.vue';
import AuthPage from './components/AuthPage.vue';
import SettingsModal from './components/SettingsModal.vue';
import PlanningPage from './pages/PlanningPage.vue';
import IdeaPage from './pages/IdeaPage.vue';
import StudioPage from './pages/StudioPage.vue';
import SourcesPage from './pages/SourcesPage.vue';
import PublishPage from './pages/PublishPage.vue';
import ReportPage from './pages/ReportPage.vue';
import DiagnosePage from './pages/DiagnosePage.vue';

const VideoPage = defineAsyncComponent(() => import('./pages/VideoPage.vue'));

const wb = useWorkbench();
const videoMounted = ref(false);
watch(
  () => wb.page.value,
  (p) => {
    if (p === 'video') videoMounted.value = true;
  },
  { immediate: true },
);
const activeThemeOverrides = computed(() => buildThemeOverrides({
  dark: wb.resolvedDark.value,
  accent: wb.prefs.accentColor,
  liquidGlass: wb.prefs.liquidGlass,
  fontSize: wb.prefs.fontSize,
}));

const LIQUID_BTN_SELECTOR = '.n-button:not(.n-button--disabled), .n-base-selection:not(.n-base-selection--disabled), .pref-seg-btn, .filter-pill-btn, .ios-seg-btn, .diag-history-chip, .icon-btn, #open-settings-modal';
let glassRaf = 0;
let activeLiquidBtn = null;
const switchMorphTimers = new WeakMap();

function triggerLiquidSwitchMorph(event) {
  if (!wb.prefs.liquidGlass) return;
  const sw = event.target?.closest?.('.n-switch:not(.n-switch--disabled)');
  if (!sw) return;
  const prev = switchMorphTimers.get(sw);
  if (prev) window.clearTimeout(prev);
  sw.classList.add('lg-switch-morphing');
  const timer = window.setTimeout(() => {
    sw.classList.remove('lg-switch-morphing');
    switchMorphTimers.delete(sw);
  }, 360);
  switchMorphTimers.set(sw, timer);
}

function resetLiquidBtn(el) {
  if (!el) return;
  el.classList.remove('lg-btn-hover');
  el.style.removeProperty('--btn-tx');
  el.style.removeProperty('--btn-ty');
  el.style.removeProperty('--btn-sx');
  el.style.removeProperty('--btn-sy');
  el.style.removeProperty('--btn-mx');
  el.style.removeProperty('--btn-my');
  el.style.removeProperty('--btn-angle');
}

function onGlassPointerMove(event) {
  if (!wb.prefs.liquidGlass) {
    if (activeLiquidBtn) {
      resetLiquidBtn(activeLiquidBtn);
      activeLiquidBtn = null;
    }
    return;
  }
  const target = event.target?.closest?.(LIQUID_BTN_SELECTOR) || null;
  if (activeLiquidBtn && activeLiquidBtn !== target) {
    resetLiquidBtn(activeLiquidBtn);
    activeLiquidBtn = null;
  }
  if (!target) return;
  activeLiquidBtn = target;
  if (glassRaf) return;
  const clientX = event.clientX;
  const clientY = event.clientY;
  glassRaf = window.requestAnimationFrame(() => {
    glassRaf = 0;
    if (!activeLiquidBtn || !activeLiquidBtn.isConnected) return;
    const rect = activeLiquidBtn.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const nx = Math.max(-1, Math.min(1, ((clientX - rect.left) / rect.width) * 2 - 1));
    const ny = Math.max(-1, Math.min(1, ((clientY - rect.top) / rect.height) * 2 - 1));
    const mx = (((nx + 1) / 2) * 100).toFixed(1);
    const my = (((ny + 1) / 2) * 100).toFixed(1);
    const tx = (nx * 2.6).toFixed(2);
    const ty = (ny * 1.8).toFixed(2);
    const sx = (1 + Math.abs(nx) * 0.028).toFixed(3);
    const sy = (1 + Math.abs(ny) * 0.022).toFixed(3);
    const angle = (135 + nx * 38).toFixed(1);
    activeLiquidBtn.classList.add('lg-btn-hover');
    activeLiquidBtn.style.setProperty('--btn-mx', `${mx}%`);
    activeLiquidBtn.style.setProperty('--btn-my', `${my}%`);
    activeLiquidBtn.style.setProperty('--btn-tx', `${tx}px`);
    activeLiquidBtn.style.setProperty('--btn-ty', `${ty}px`);
    activeLiquidBtn.style.setProperty('--btn-sx', sx);
    activeLiquidBtn.style.setProperty('--btn-sy', sy);
    activeLiquidBtn.style.setProperty('--btn-angle', `${angle}deg`);
  });
}

function onGlassPointerLeaveDoc() {
  if (activeLiquidBtn) {
    resetLiquidBtn(activeLiquidBtn);
    activeLiquidBtn = null;
  }
}

async function onHashChange() {
  if (!(await wb.navigate(wb.pageFromHash(), { updateHistory: false }))) {
    window.history.replaceState(null, '', `#${wb.page.value}`);
  }
}

function onWindowFocus() {
  if (!wb.busy.value && !wb.aiTask.active) wb.loadConnectionStatus();
}

function onVisibilityChange() {
  if (!document.hidden && !wb.busy.value && !wb.aiTask.active) void wb.loadConnectionStatus();
}

function onBeforeUnload(event) {
  const unsaved = wb.editorDirty.value || wb.metricsDirty.value || wb.profileDirty.value;
  // 关闭「未保存提醒」只影响未保存输入；模型请求进行中始终提醒，避免误断导致白花费用。
  if (wb.busy.value || wb.aiTask.active || (wb.prefs.askBeforeLeave && unsaved)) {
    event.preventDefault();
    event.returnValue = '';
  }
}

let escBlockedByOverlay = false;

const FLOATING_MENU_SELS = [
  '.n-base-select-menu',
  '.n-dropdown-menu',
  '.n-popover:not(.n-tooltip)',
];

function isOverlayVisible(el) {
  const st = window.getComputedStyle(el);
  if (st.display === 'none' || st.visibility === 'hidden' || parseFloat(st.opacity) <= 0.05) return false;
  return el.getBoundingClientRect().height > 0;
}

function hasVisibleSelector(selectors) {
  return selectors.some((sel) => Array.from(document.querySelectorAll(sel)).some(isOverlayVisible));
}

function hasOpenFloatingOverlay() {
  return hasVisibleSelector([
    ...FLOATING_MENU_SELS,
    '.n-modal-body-wrapper .n-modal',
    '.vrs-root.is-open',
  ]);
}

function onKeyDownCapture(event) {
  if (event.key === 'Escape') {
    escBlockedByOverlay = hasOpenFloatingOverlay();
  }
}

function onKeyDown(event) {
  if (event.key !== 'Escape') return;
  const blocked = escBlockedByOverlay;
  escBlockedByOverlay = false;
  if (blocked || event.defaultPrevented || hasOpenFloatingOverlay()) {
    if (hasVisibleSelector(FLOATING_MENU_SELS)) {
      window.setTimeout(() => {
        if (hasVisibleSelector(FLOATING_MENU_SELS)) {
          document.body.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true, composed: true }));
          document.body.dispatchEvent(new MouseEvent('mouseup', { bubbles: true, cancelable: true, composed: true }));
        }
      }, 0);
    }
    return;
  }
  if (wb.settingsOpen.value && !wb.confirmModal.show) {
    wb.closeSettings();
  }
}

onMounted(() => {
  window.addEventListener('hashchange', onHashChange);
  window.addEventListener('focus', onWindowFocus);
  document.addEventListener('visibilitychange', onVisibilityChange);
  window.addEventListener('beforeunload', onBeforeUnload);
  window.addEventListener('keydown', onKeyDownCapture, true);
  window.addEventListener('keydown', onKeyDown);
  window.addEventListener('pointermove', onGlassPointerMove, { passive: true });
  document.addEventListener('pointerdown', triggerLiquidSwitchMorph, { passive: true });
  document.addEventListener('click', triggerLiquidSwitchMorph, { passive: true });
  document.addEventListener('pointerleave', onGlassPointerLeaveDoc, { passive: true });
  wb.boot();
});

onBeforeUnmount(() => {
  window.removeEventListener('hashchange', onHashChange);
  window.removeEventListener('focus', onWindowFocus);
  document.removeEventListener('visibilitychange', onVisibilityChange);
  window.removeEventListener('beforeunload', onBeforeUnload);
  window.removeEventListener('keydown', onKeyDownCapture, true);
  window.removeEventListener('keydown', onKeyDown);
  window.removeEventListener('pointermove', onGlassPointerMove);
  document.removeEventListener('pointerdown', triggerLiquidSwitchMorph);
  document.removeEventListener('click', triggerLiquidSwitchMorph);
  document.removeEventListener('pointerleave', onGlassPointerLeaveDoc);
  if (activeLiquidBtn) resetLiquidBtn(activeLiquidBtn);
  if (glassRaf) window.cancelAnimationFrame(glassRaf);
});
</script>

<style scoped>
.toast-region {
  position: fixed;
  top: 16px;
  left: 50%;
  transform: translateX(-50%);
  z-index: 3600;
  pointer-events: none;
}

.ai-bg-pill {
  position: fixed;
  left: 24px;
  bottom: 24px;
  z-index: 2990;
  display: inline-flex;
  align-items: center;
  gap: 10px;
  padding: 8px 12px 8px 14px;
  border-radius: 999px;
  background: var(--bg-elevated);
  backdrop-filter: blur(22px) saturate(180%);
  -webkit-backdrop-filter: blur(22px) saturate(180%);
  border: 1px solid var(--accent-border);
  box-shadow: var(--shadow-float);
  font-size: 13px;
  color: var(--text-primary);
  font-weight: 500;
  font-variant-numeric: tabular-nums;
  animation: aiPillIn 340ms cubic-bezier(0.22, 1.24, 0.36, 1) both;
}

@keyframes aiPillIn {
  from { opacity: 0; transform: translate3d(0, 14px, 0) scale(0.94); }
  to { opacity: 1; transform: translate3d(0, 0, 0) scale(1); }
}

.ai-bg-dot {
  width: 8px;
  height: 8px;
  border-radius: 999px;
  background: var(--accent);
  animation: ai-bg-pulse 1.5s ease-out infinite;
}

@keyframes ai-bg-pulse {
  0% { box-shadow: 0 0 0 0 var(--accent-border); }
  75% { box-shadow: 0 0 0 7px transparent; }
  100% { box-shadow: 0 0 0 0 transparent; }
}

.ios-toast {
  background: rgba(255, 255, 255, 0.86);
  backdrop-filter: blur(24px) saturate(180%);
  -webkit-backdrop-filter: blur(24px) saturate(180%);
  color: #1d1d1f;
  padding: 9px 18px;
  border-radius: 999px;
  font-size: 13.5px;
  font-weight: 550;
  box-shadow: 0 10px 30px rgba(15, 23, 42, 0.12);
}

.ios-toast.error {
  background: #141416;
  color: #ffffff;
}

.confirm-dialog-card {
  width: min(340px, 88vw);
  background: rgba(255, 255, 255, 0.98);
  backdrop-filter: blur(26px) saturate(140%);
  -webkit-backdrop-filter: blur(26px) saturate(140%);
  border: 0.5px solid rgba(255, 255, 255, 0.92);
  border-radius: 22px;
  padding: 22px 20px 18px;
  box-shadow: 0 24px 56px rgba(15, 23, 42, 0.20), 0 2px 8px rgba(15, 23, 42, 0.08);
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  gap: 8px;
}

.confirm-dialog-card.is-dark {
  background: rgba(30, 33, 42, 0.98);
  border-color: rgba(255, 255, 255, 0.14);
  box-shadow: 0 28px 64px rgba(0, 0, 0, 0.62);
}

.confirm-dialog-title {
  margin: 0;
  font-size: 16px;
  font-weight: 650;
  letter-spacing: -0.015em;
  color: var(--text-primary);
}

.confirm-dialog-desc {
  margin: 0;
  font-size: 13px;
  line-height: 1.55;
  color: var(--text-secondary);
}

.confirm-dialog-actions {
  width: 100%;
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  margin-top: 12px;
}

.ios-alert-btn {
  appearance: none;
  border: none;
  border-radius: 999px;
  padding: 9px 14px;
  font-size: 13.5px;
  font-weight: 600;
  cursor: pointer;
  transition: transform 150ms cubic-bezier(0.22, 1.3, 0.36, 1), filter 150ms ease, background-color 150ms ease;
}

.ios-alert-btn:active {
  transform: scale(0.96);
}

.ios-alert-btn-cancel {
  background: rgba(120, 120, 128, 0.14);
  color: var(--text-primary);
}

.ios-alert-btn-cancel:hover {
  background: rgba(120, 120, 128, 0.22);
}

.ios-alert-btn-primary {
  background: var(--accent);
  color: #ffffff;
}

.ios-alert-btn-warning {
  background: #ff9f0a;
  color: #ffffff;
}

.ios-alert-btn-error {
  background: #ff3b30;
  color: #ffffff;
}

.ios-alert-btn-primary:hover,
.ios-alert-btn-warning:hover,
.ios-alert-btn-error:hover {
  filter: brightness(0.94);
}
</style>
