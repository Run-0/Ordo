<template>
  <section
    v-show="wb.settingsOpen.value"
    id="settings-modal"
    class="settings-page"
    role="dialog"
    aria-modal="true"
    aria-labelledby="settings-modal-title"
  >
    <div class="settings-page-header">
      <h1 id="settings-modal-title" class="ios-page-title" tabindex="-1">{{ wb.l('设置', 'Settings') }}</h1>
      <n-button id="close-settings-modal" quaternary size="small" :aria-label="wb.l('关闭设置', 'Close settings')" @click="wb.closeSettings()">
        {{ wb.l('返回工作台', 'Back to Workbench') }}
      </n-button>
    </div>

    <div class="settings-modal-shell">
      <nav
        ref="settingsNavRef"
        class="settings-modal-nav"
        :aria-label="wb.l('设置导航', 'Settings navigation')"
        @pointermove="settingsPill.onPointerMove"
        @pointerdown="settingsPill.onPointerDown"
        @pointerleave="settingsPill.onPointerLeave"
      >
        <div
          v-if="wb.prefs.liquidGlass"
          class="lg-glide-pill"
          :class="{ 'is-hovering': settingsPill.pill.hovering, 'is-pressed': settingsPill.pill.pressed }"
          :style="settingsPill.pillStyle()"
          aria-hidden="true"
        ></div>
        <div
          v-if="wb.prefs.liquidGlass"
          class="lg-hover-pill"
          :class="{ 'is-instant': settingsPill.hoverPill.instant, 'is-pressed': settingsPill.hoverPill.pressed }"
          :style="settingsPill.hoverPillStyle()"
          aria-hidden="true"
        ></div>
        <template v-for="group in navGroups" :key="group.title">
          <div class="settings-nav-group">{{ group.title }}</div>
          <button
            v-for="entry in group.items"
            :id="`settings-tab-${entry.key}`"
            :key="entry.key"
            type="button"
            class="settings-nav-btn"
            :class="{ active: activeTab === entry.key }"
            :aria-current="activeTab === entry.key ? 'page' : undefined"
            @click="switchTab(entry.key)"
          >
            <span>{{ entry.label }}</span>
            <n-tag v-if="entry.key === 'archived'" id="archived-tasks-badge" size="small" round :bordered="false">
              {{ archivedItems.length }}
            </n-tag>
          </button>
        </template>
      </nav>

      <div class="settings-modal-content">
        <header class="settings-pane-head">
          <h2>{{ currentMeta.label }}</h2>
        </header>
        <SettingsPrefsPane v-show="activeTab === 'prefs'" :wb="wb" />
        <SettingsProfilePane v-show="activeTab === 'profile'" :wb="wb" />
        <SettingsAiPane v-show="activeTab === 'ai'" :wb="wb" />
        <SettingsEmbeddingPane v-show="activeTab === 'embedding'" :wb="wb" />
        <SettingsLogsPane v-show="activeTab === 'logs'" :wb="wb" />
        <SettingsArchivedPane v-show="activeTab === 'archived'" :wb="wb" />
        <SettingsAccountPane v-show="activeTab === 'account'" :wb="wb" />
      </div>
    </div>
  </section>
</template>

<script setup>
import { ref, computed } from 'vue';
import { NButton, NTag } from 'naive-ui';
import { useLiquidNavPill } from '../composables/useLiquidNavPill.js';
import SettingsPrefsPane from './settings/SettingsPrefsPane.vue';
import SettingsProfilePane from './settings/SettingsProfilePane.vue';
import SettingsAiPane from './settings/SettingsAiPane.vue';
import SettingsEmbeddingPane from './settings/SettingsEmbeddingPane.vue';
import SettingsLogsPane from './settings/SettingsLogsPane.vue';
import SettingsArchivedPane from './settings/SettingsArchivedPane.vue';
import SettingsAccountPane from './settings/SettingsAccountPane.vue';

const props = defineProps({
  wb: { type: Object, required: true },
});

const isMultiTenant = computed(() => props.wb.auth?.mode === 'multi_tenant');
const activeTab = computed(() => props.wb.settingsTab.value);
const settingsNavRef = ref(null);
const settingsPill = useLiquidNavPill(
  settingsNavRef,
  '.settings-nav-btn',
  () => props.wb.prefs.liquidGlass && props.wb.settingsOpen.value,
  [activeTab, () => props.wb.settingsOpen.value, () => props.wb.prefs.fontSize, () => props.wb.prefs.locale],
);
const archivedItems = computed(() => (props.wb.state.value?.items || []).filter(i => i.archived));

const accountLabel = computed(() => (
  isMultiTenant.value
    ? props.wb.l('账号与安全', 'Account & Security')
    : props.wb.l('工作区与备份', 'Workspace & Backup')
));

const tabMeta = computed(() => ({
  prefs: {
    label: props.wb.l('外观与偏好', 'Appearance & Preferences'),
    desc: props.wb.l('主题、主色调、背景、语言与界面风格，立即生效。', 'Theme, accent color, background, language, and visual style.'),
  },
  profile: {
    label: props.wb.l('账号人设底稿', 'Account Profile'),
    desc: props.wb.l('AI 选题与起草参考，改完保存生效。', 'Used by AI for topic planning and drafting once saved.'),
  },
  ai: {
    label: props.wb.l('模型与连接', 'Models & Connections'),
    desc: props.wb.l('配置模型渠道、密钥与每日费用上限。', 'Manage API providers, keys, visible models, and daily cost limits.'),
  },
  embedding: {
    label: props.wb.l('文本向量化', 'Text Embeddings'),
    desc: props.wb.l('配置知识库语义检索使用的向量化模型与维度。', 'Configure the embedding model and vector dimension for knowledge retrieval.'),
  },
  logs: {
    label: props.wb.l('运行记录', 'Usage Logs'),
    desc: props.wb.l('模型调用用量与估算费用记录。', 'Inspect AI calls, token usage, latency, and estimated cost.'),
  },
  archived: {
    label: props.wb.l('归档管理', 'Archived'),
    desc: props.wb.l('已归档内容，可恢复或彻底删除。', 'Restore or permanently delete archived items.'),
  },
  account: {
    label: accountLabel.value,
    desc: isMultiTenant.value
      ? props.wb.l('账号安全与个人数据备份。', 'Account security and personal data backup.')
      : props.wb.l('数据备份与恢复。', 'Export or restore workspace backups.'),
  },
}));

const currentMeta = computed(() => tabMeta.value[activeTab.value] || tabMeta.value.prefs);

const navGroups = computed(() => [
  {
    title: props.wb.l('通用', 'General'),
    items: [
      { key: 'prefs', label: props.wb.l('外观与偏好', 'Appearance') },
      { key: 'profile', label: props.wb.l('账号人设底稿', 'Profile') },
    ],
  },
  {
    title: 'AI',
    items: [
      { key: 'ai', label: props.wb.l('模型与连接', 'Models & API') },
      { key: 'embedding', label: props.wb.l('文本向量化', 'Text Embeddings') },
      { key: 'logs', label: props.wb.l('运行记录', 'Usage Logs') },
    ],
  },
  {
    title: props.wb.l('数据', 'Data'),
    items: [
      { key: 'archived', label: props.wb.l('归档管理', 'Archived') },
      { key: 'account', label: accountLabel.value },
    ],
  },
]);

function switchTab(tab) {
  props.wb.settingsTab.value = tab;
}
</script>
