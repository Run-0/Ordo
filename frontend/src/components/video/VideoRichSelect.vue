<template>
  <div
    :id="id || undefined"
    ref="rootRef"
    class="vrs-root"
    :class="{ 'is-open': open, 'is-disabled': disabled, 'is-drop-up': dropUp, 'is-compact': compact }"
  >
    <div class="vrs-trigger-shell" :class="{ 'has-preview': Boolean(activeOption?.previewKey) }">
      <button
        ref="triggerRef"
        type="button"
        class="vrs-trigger"
        :disabled="disabled"
        :aria-label="ariaLabel || placeholder"
        :aria-expanded="open"
        aria-haspopup="listbox"
        @click="toggleOpen"
        @keydown.escape.stop.prevent="close"
        @keydown.arrow-down.prevent="openMenu"
      >
        <span class="vrs-trigger-main">
          <span v-if="activeOption?.swatch" class="vrs-swatch" :class="{ 'is-auto': activeOption.swatch.auto }" :style="activeOption.swatch.bgStyle" aria-hidden="true">
            <span v-if="activeOption.swatch.auto" class="vrs-swatch-auto-dot" />
            <span v-else class="vrs-swatch-accent-dot" :style="activeOption.swatch.accentStyle" />
          </span>
          <span v-else-if="activeOption?.ratioIcon" class="vrs-ratio-icon" :class="`is-${activeOption.ratioIcon}`" aria-hidden="true" />
          <span v-else-if="activeOption?.badge" class="vrs-badge" :class="activeOption.badgeClass || ''" aria-hidden="true">
            {{ activeOption.badge }}
          </span>
          <span v-else-if="activeOption?.glyph" class="vrs-glyph" aria-hidden="true">
            <svg v-if="activeOption.glyph === 'mic'" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <rect x="9" y="2" width="6" height="11" rx="3" /><path d="M5 10v1a7 7 0 0 0 14 0v-1" /><line x1="12" y1="18" x2="12" y2="22" />
            </svg>
            <svg v-else-if="activeOption.glyph === 'spark'" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M12 3l1.9 5.3L19 10l-5.1 1.7L12 17l-1.9-5.3L5 10l5.1-1.7L12 3z" />
            </svg>
            <svg v-else-if="activeOption.glyph === 'music'" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M9 18V5l12-2v13" /><circle cx="6" cy="18" r="3" /><circle cx="18" cy="16" r="3" />
            </svg>
            <svg v-else-if="activeOption.glyph === 'mute'" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5" /><line x1="23" y1="9" x2="17" y2="15" /><line x1="17" y1="9" x2="23" y2="15" />
            </svg>
            <svg v-else-if="activeOption.glyph === 'clock'" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <circle cx="12" cy="12" r="9" /><polyline points="12 7 12 12 15 14" />
            </svg>
            <svg v-else width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <rect x="3" y="5" width="18" height="14" rx="2" /><path d="M8 5v14M16 5v14" />
            </svg>
          </span>
          <span class="vrs-trigger-label">{{ activeOption ? activeOption.label : placeholder }}</span>
        </span>
        <svg class="vrs-chevron" width="14" height="14" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
          <path d="M5 7.5L10 12.5L15 7.5" stroke-linecap="round" stroke-linejoin="round" />
        </svg>
      </button>
      <button
        v-if="activeOption?.previewKey"
        type="button"
        class="vrs-trigger-preview-btn"
        :class="{
          'is-playing': isOptionPlaying(activeOption),
          'is-loading': isOptionLoading(activeOption),
        }"
        :aria-label="isOptionPlaying(activeOption) ? `停止试听 ${activeOption.label}` : `试听 ${activeOption.label}`"
        :title="isOptionPlaying(activeOption) ? '停止试听' : '试听当前项'"
        @click.stop.prevent="onPreviewClick(activeOption)"
      >
        <span v-if="isOptionLoading(activeOption)" class="vrs-preview-spinner" aria-hidden="true" />
        <svg v-else-if="isOptionPlaying(activeOption)" width="10" height="10" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
          <rect x="3" y="3" width="10" height="10" rx="2" />
        </svg>
        <svg v-else width="10" height="10" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
          <path d="M4.2 2.8a.9.9 0 0 1 1.35-.78l8.1 4.98a.9.9 0 0 1 0 1.56l-8.1 4.98A.9.9 0 0 1 4.2 12.76V2.8z" />
        </svg>
      </button>
    </div>

    <Teleport to="body">
      <div
        v-if="open"
        ref="menuRef"
        class="vrs-menu is-teleported is-open"
        :class="{ 'is-drop-up': dropUp, 'is-compact': compact }"
        :style="menuStyle"
        role="listbox"
        :aria-label="ariaLabel || placeholder"
        @wheel="onMenuWheel"
      >
        <div class="vrs-menu-list" :style="menuListStyle">
          <template v-for="opt in options" :key="opt.isGroupHeader ? (opt.key || opt.label) : String(opt.value)">
            <div v-if="opt.isGroupHeader" class="vrs-group-header" role="presentation">{{ opt.label }}</div>
            <div v-else class="vrs-option-row" :class="{ active: isSelected(opt.value), 'has-preview': Boolean(opt.previewKey) }">
              <button
                type="button"
                role="option"
                class="vrs-option"
                :class="{ active: isSelected(opt.value) }"
                :aria-selected="isSelected(opt.value)"
                :disabled="disabled || Boolean(opt.disabled)"
                @click="selectOption(opt)"
              >
                <span class="vrs-option-left">
                  <span v-if="opt.swatch" class="vrs-swatch" :class="{ 'is-auto': opt.swatch.auto }" :style="opt.swatch.bgStyle" aria-hidden="true">
                    <span v-if="opt.swatch.auto" class="vrs-swatch-auto-dot" />
                    <span v-else class="vrs-swatch-accent-dot" :style="opt.swatch.accentStyle" />
                  </span>
                  <span v-else-if="opt.ratioIcon" class="vrs-ratio-icon" :class="`is-${opt.ratioIcon}`" aria-hidden="true" />
                  <span v-else-if="opt.badge" class="vrs-badge" :class="opt.badgeClass || ''" aria-hidden="true">
                    {{ opt.badge }}
                  </span>
                  <span v-else-if="opt.glyph" class="vrs-glyph" aria-hidden="true">
                    <svg v-if="opt.glyph === 'mic'" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                      <rect x="9" y="2" width="6" height="11" rx="3" /><path d="M5 10v1a7 7 0 0 0 14 0v-1" /><line x1="12" y1="18" x2="12" y2="22" />
                    </svg>
                    <svg v-else-if="opt.glyph === 'spark'" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                      <path d="M12 3l1.9 5.3L19 10l-5.1 1.7L12 17l-1.9-5.3L5 10l5.1-1.7L12 3z" />
                    </svg>
                    <svg v-else-if="opt.glyph === 'music'" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                      <path d="M9 18V5l12-2v13" /><circle cx="6" cy="18" r="3" /><circle cx="18" cy="16" r="3" />
                    </svg>
                    <svg v-else-if="opt.glyph === 'mute'" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                      <polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5" /><line x1="23" y1="9" x2="17" y2="15" /><line x1="17" y1="9" x2="23" y2="15" />
                    </svg>
                    <svg v-else-if="opt.glyph === 'clock'" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                      <circle cx="12" cy="12" r="9" /><polyline points="12 7 12 12 15 14" />
                    </svg>
                    <svg v-else width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                      <rect x="3" y="5" width="18" height="14" rx="2" /><path d="M8 5v14M16 5v14" />
                    </svg>
                  </span>
                  <span class="vrs-option-text">
                    <span class="vrs-option-label">{{ opt.label }}</span>
                    <span v-if="opt.hint" class="vrs-option-hint">{{ opt.hint }}</span>
                  </span>
                </span>
                <svg v-if="isSelected(opt.value)" class="vrs-check" width="14" height="14" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2.2" aria-hidden="true">
                  <path d="M4.5 10.2l3.4 3.4 7.6-7.6" stroke-linecap="round" stroke-linejoin="round" />
                </svg>
              </button>
              <button
                v-if="opt.previewKey"
                type="button"
                class="vrs-preview-btn"
                :class="{
                  'is-playing': isOptionPlaying(opt),
                  'is-loading': isOptionLoading(opt),
                }"
                :aria-label="isOptionPlaying(opt) ? `停止试听 ${opt.label}` : `试听 ${opt.label}`"
                :title="isOptionPlaying(opt) ? '停止试听' : '试听'"
                @click.stop.prevent="onPreviewClick(opt)"
              >
                <span v-if="isOptionLoading(opt)" class="vrs-preview-spinner" aria-hidden="true" />
                <svg v-else-if="isOptionPlaying(opt)" width="10" height="10" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
                  <rect x="3" y="3" width="10" height="10" rx="2" />
                </svg>
                <svg v-else width="10" height="10" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
                  <path d="M4.2 2.8a.9.9 0 0 1 1.35-.78l8.1 4.98a.9.9 0 0 1 0 1.56l-8.1 4.98A.9.9 0 0 1 4.2 12.76V2.8z" />
                </svg>
                <span>{{ isOptionPlaying(opt) ? '停' : (isOptionLoading(opt) ? '…' : '试听') }}</span>
              </button>
            </div>
          </template>
        </div>
        <div v-if="$slots.footer" class="vrs-menu-footer" @click="close">
          <slot name="footer" />
        </div>
      </div>
    </Teleport>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';

const OPEN_EVENT = 'ordo:vrs-open';
let uidCounter = 1;

const props = defineProps({
  id: { type: String, default: '' },
  modelValue: { type: [String, Number], default: '' },
  options: { type: Array, default: () => [] },
  disabled: { type: Boolean, default: false },
  placeholder: { type: String, default: '请选择' },
  ariaLabel: { type: String, default: '' },
  compact: { type: Boolean, default: false },
  previewPlayingKey: { type: String, default: '' },
  previewLoadingKey: { type: String, default: '' },
});

const emit = defineEmits(['update:modelValue', 'change', 'preview']);

const instanceId = uidCounter++;
const rootRef = ref(null);
const triggerRef = ref(null);
const menuRef = ref(null);
const open = ref(false);
const dropUp = ref(false);
const menuStyle = ref({});
const menuListStyle = ref({});

const activeOption = computed(() =>
  props.options.find((opt) => !opt.isGroupHeader && isSelected(opt.value)) || null,
);

function isSelected(val) {
  return String(val ?? '') === String(props.modelValue ?? '');
}

function isOptionPlaying(opt) {
  return Boolean(opt?.previewKey) && props.previewPlayingKey === opt.previewKey;
}

function isOptionLoading(opt) {
  return Boolean(opt?.previewKey) && props.previewLoadingKey === opt.previewKey;
}

function onPreviewClick(opt) {
  if (!opt?.previewKey) return;
  emit('preview', opt);
}

function measureDirection() {
  const el = rootRef.value || triggerRef.value;
  if (!el || typeof window === 'undefined') return;
  const rect = el.getBoundingClientRect();
  const vw = window.innerWidth || 1280;
  const vh = window.innerHeight || 800;
  const spaceBelow = vh - rect.bottom - 12;
  const spaceAbove = rect.top - 12;
  const shouldDropUp = spaceBelow < 240 && spaceAbove > spaceBelow;
  dropUp.value = shouldDropUp;
  const width = Math.min(Math.max(rect.width, 236), vw - 24);
  const left = Math.min(Math.max(12, rect.left), Math.max(12, vw - width - 12));
  const availH = shouldDropUp ? spaceAbove - 6 : spaceBelow - 6;
  const listMaxH = Math.max(150, Math.min(340, availH - 18));
  menuStyle.value = shouldDropUp
    ? { left: `${Math.round(left)}px`, bottom: `${Math.round(vh - rect.top + 6)}px`, width: `${Math.round(width)}px` }
    : { left: `${Math.round(left)}px`, top: `${Math.round(rect.bottom + 6)}px`, width: `${Math.round(width)}px` };
  menuListStyle.value = { maxHeight: `${Math.round(listMaxH)}px` };
}

function onViewportChange(event) {
  if (!open.value) return;
  if (event?.type === 'scroll' && menuRef.value && event.target && menuRef.value.contains(event.target)) {
    return;
  }
  measureDirection();
}

function openMenu() {
  if (props.disabled) return;
  measureDirection();
  open.value = true;
  window.dispatchEvent(new CustomEvent(OPEN_EVENT, { detail: instanceId }));
}

function close() {
  open.value = false;
}

function toggleOpen() {
  if (props.disabled) return;
  if (open.value) close();
  else openMenu();
}

function selectOption(opt) {
  if (props.disabled || opt?.disabled) return;
  emit('update:modelValue', opt.value);
  emit('change', opt.value);
  close();
}

function onMenuWheel(event) {
  event.stopPropagation();
  const menu = event.currentTarget;
  const list = menu?.querySelector?.('.vrs-menu-list') || menu;
  if (!list) return;
  const maxScroll = list.scrollHeight - list.clientHeight;
  if (maxScroll <= 1) {
    event.preventDefault();
    return;
  }
  const atTop = list.scrollTop <= 0 && event.deltaY < 0;
  const atBottom = list.scrollTop >= maxScroll - 1 && event.deltaY > 0;
  if (atTop || atBottom) {
    event.preventDefault();
  }
}

function onDocClick(event) {
  if (!open.value) return;
  if (rootRef.value && rootRef.value.contains(event.target)) return;
  if (menuRef.value && menuRef.value.contains(event.target)) return;
  close();
}

function onOtherOpen(event) {
  if (open.value && event.detail !== instanceId) close();
}

function onKeyDown(event) {
  if (open.value && event.key === 'Escape') {
    event.preventDefault();
    event.stopPropagation();
    close();
  }
}

onMounted(() => {
  document.addEventListener('click', onDocClick);
  window.addEventListener(OPEN_EVENT, onOtherOpen);
  window.addEventListener('keydown', onKeyDown, true);
  window.addEventListener('resize', onViewportChange);
  window.addEventListener('scroll', onViewportChange, true);
});

onBeforeUnmount(() => {
  document.removeEventListener('click', onDocClick);
  window.removeEventListener(OPEN_EVENT, onOtherOpen);
  window.removeEventListener('keydown', onKeyDown, true);
  window.removeEventListener('resize', onViewportChange);
  window.removeEventListener('scroll', onViewportChange, true);
});
</script>
