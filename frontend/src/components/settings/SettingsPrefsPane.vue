<template>
  <div id="settings-pane-prefs" class="pref-pane">
    <section class="pref-section">
      <h3>{{ wb.l('外观', 'Appearance') }}</h3>
      <div class="pref-card">
        <div class="pref-row">
          <div class="pref-text">
            <b>{{ wb.l('主题模式', 'Theme Mode') }}</b>
          </div>
          <div class="pref-seg" role="radiogroup" :aria-label="wb.l('主题模式', 'Theme Mode')">
            <button
              v-for="opt in themeOptions"
              :key="opt.value"
              type="button"
              role="radio"
              :aria-checked="wb.prefs.themeMode === opt.value"
              :data-theme-mode="opt.value"
              class="pref-seg-btn"
              :class="{ on: wb.prefs.themeMode === opt.value }"
              @click="wb.prefs.themeMode = opt.value"
            >
              {{ opt.label }}
            </button>
          </div>
        </div>

        <div class="pref-row">
          <div class="pref-text">
            <b>{{ wb.l('主色调', 'Accent Color') }}</b>
          </div>
          <n-select
            id="pref-accent-select"
            v-model:value="wb.prefs.accentColor"
            :options="accentOptions"
            :render-label="renderAccentLabel"
            size="small"
            class="pref-select"
            :aria-label="wb.l('主色调', 'Accent Color')"
          />
        </div>

        <div class="pref-row">
          <div class="pref-text">
            <b>{{ wb.l('页面背景', 'Canvas Background') }}</b>
          </div>
          <n-select
            id="pref-bg-select"
            v-model:value="wb.prefs.bgPreset"
            :options="bgOptions"
            :render-label="renderBgLabel"
            size="small"
            class="pref-select"
            :aria-label="wb.l('页面背景', 'Canvas Background')"
          />
        </div>

        <div class="pref-row">
          <div class="pref-text">
            <b>{{ wb.l('液态玻璃风格', 'Liquid Glass') }}</b>
          </div>
          <n-switch id="pref-liquid-glass" v-model:value="wb.prefs.liquidGlass" />
        </div>

        <div class="pref-row">
          <div class="pref-text">
            <b>{{ wb.l('界面语言', 'Language') }}</b>
          </div>
          <n-select
            id="pref-locale-select"
            v-model:value="wb.prefs.locale"
            :options="LOCALE_OPTIONS"
            size="small"
            class="pref-select"
            :aria-label="wb.l('界面语言', 'Language')"
          />
        </div>

        <div class="pref-row">
          <div class="pref-text">
            <b>{{ wb.l('字体大小', 'Font Size') }}</b>
          </div>
          <div class="pref-seg" role="radiogroup" :aria-label="wb.l('字体大小', 'Font Size')">
            <button
              v-for="opt in fontOptions"
              :key="opt.value"
              type="button"
              role="radio"
              :aria-checked="wb.prefs.fontSize === opt.value"
              :data-font-size="opt.value"
              class="pref-seg-btn"
              :class="{ on: wb.prefs.fontSize === opt.value }"
              @click="wb.prefs.fontSize = opt.value"
            >
              {{ opt.label }}
            </button>
          </div>
        </div>

        <div class="pref-row">
          <div class="pref-text">
            <b>{{ wb.l('侧边栏默认状态', 'Default Sidebar') }}</b>
          </div>
          <div class="pref-seg" role="radiogroup" :aria-label="wb.l('侧边栏默认状态', 'Default Sidebar')">
            <button
              v-for="opt in sidebarOptions"
              :key="opt.value"
              type="button"
              role="radio"
              :aria-checked="wb.prefs.sidebarDefault === opt.value"
              :data-sidebar-default="opt.value"
              class="pref-seg-btn"
              :class="{ on: wb.prefs.sidebarDefault === opt.value }"
              @click="wb.prefs.sidebarDefault = opt.value"
            >
              {{ opt.label }}
            </button>
          </div>
        </div>
      </div>
    </section>

    <section class="pref-section">
      <h3>{{ wb.l('写作', 'Writing') }}</h3>
      <div class="pref-card">
        <div class="pref-row">
          <div class="pref-text">
            <b>{{ wb.l('发布前检查默认附加 AI 核查', 'AI Fact-Check by Default') }}</b>
          </div>
          <n-switch id="pref-default-ai-verify" v-model:value="wb.prefs.defaultAiVerify" />
        </div>
        <div class="pref-row">
          <div class="pref-text">
            <b>{{ wb.l('关闭页面前提醒未保存修改', 'Warn on Unsaved Changes') }}</b>
          </div>
          <n-switch id="pref-ask-before-leave" v-model:value="wb.prefs.askBeforeLeave" />
        </div>
      </div>
    </section>
  </div>
</template>

<script setup>
import { computed, h } from 'vue';
import { NSelect, NSwitch } from 'naive-ui';
import { ACCENT_PRESETS, BG_PRESETS } from '../../theme.js';
import { LOCALE_OPTIONS } from '../../i18n/index.js';

const props = defineProps({
  wb: { type: Object, required: true },
});

const themeOptions = computed(() => [
  { value: 'light', label: props.wb.l('浅色', 'Light') },
  { value: 'dark', label: props.wb.l('深色', 'Dark') },
  { value: 'system', label: props.wb.l('跟随系统', 'System') },
]);

const accentOptions = computed(() => Object.values(ACCENT_PRESETS).map(preset => ({
  label: props.wb.isEn.value ? (preset.labelEn || preset.label) : preset.label,
  value: preset.id,
  swatch: preset.swatch,
})));

const bgOptions = computed(() => Object.values(BG_PRESETS).map(preset => ({
  label: props.wb.isEn.value ? (preset.labelEn || preset.label) : preset.label,
  value: preset.id,
  swatch: props.wb.resolvedDark.value ? preset.swatchDark : preset.swatchLight,
  isPattern: preset.id === 'dots' || preset.id === 'grid',
})));

function renderAccentLabel(option) {
  return h(
    'span',
    { style: 'display:inline-flex;align-items:center;gap:8px;' },
    [
      h('span', {
        class: 'accent-dot',
        style: `background:${option.swatch || 'var(--accent)'};`,
      }),
      h('span', null, option.label),
    ],
  );
}

function renderBgLabel(option) {
  return h(
    'span',
    { style: 'display:inline-flex;align-items:center;gap:8px;' },
    [
      h('span', {
        style: [
          'width:16px',
          'height:12px',
          'border-radius:4px',
          'flex-shrink:0',
          'border:1px solid rgba(128,128,140,0.35)',
          `background:${option.swatch || '#fafafa'}`,
          option.isPattern ? 'background-size:6px 6px' : '',
        ].filter(Boolean).join(';'),
      }),
      h('span', null, option.label),
    ],
  );
}

const fontOptions = computed(() => [
  { value: 's', label: props.wb.l('小', 'Small') },
  { value: 'm', label: props.wb.l('标准', 'Standard') },
  { value: 'l', label: props.wb.l('大', 'Large') },
]);

const sidebarOptions = computed(() => [
  { value: 'expanded', label: props.wb.l('展开', 'Expanded') },
  { value: 'collapsed', label: props.wb.l('折叠', 'Collapsed') },
  { value: 'remember', label: props.wb.l('记住上次', 'Remember') },
]);
</script>

<style scoped>
.pref-select {
  width: 168px;
  flex-shrink: 0;
}
</style>
