<template>
  <aside id="sidebar" class="sidebar" :class="{ 'is-collapsed': collapsed }" :aria-label="l('主导航', 'Main navigation')">
    <div class="sidebar-top">
      <div v-if="!collapsed" class="sidebar-brand" aria-label="Ordo">
        <OrdoLogo :size="22" class="sidebar-brand-logo" />
        <span class="sidebar-brand-name">Ordo</span>
      </div>
      <n-tooltip placement="right" :disabled="!collapsed" :delay="60" :duration="80">
        <template #trigger>
          <button
            id="toggle-sidebar-btn"
            class="icon-btn sidebar-toggle-btn"
            :class="{ 'is-collapsed-brand': collapsed }"
            type="button"
            :aria-label="collapsed ? l('展开侧边栏', 'Expand sidebar') : l('收起侧边栏', 'Collapse sidebar')"
            @click="$emit('toggle-collapse')"
          >
            <template v-if="collapsed">
              <OrdoLogo :size="22" class="collapsed-brand-icon" />
              <AppIcon name="sidebar" class="collapsed-expand-icon" />
            </template>
            <AppIcon v-else name="sidebar" />
          </button>
        </template>
        {{ l('展开侧边栏', 'Expand sidebar') }}
      </n-tooltip>
    </div>

    <nav
      ref="navElRef"
      class="sidebar-nav"
      @pointermove="navPill.onPointerMove"
      @pointerdown="navPill.onPointerDown"
      @pointerleave="navPill.onPointerLeave"
    >
      <div
        v-if="liquidGlass"
        class="lg-glide-pill"
        :class="{ 'is-hovering': navPill.pill.hovering, 'is-pressed': navPill.pill.pressed }"
        :style="navPill.pillStyle()"
        aria-hidden="true"
      ></div>
      <div
        v-if="liquidGlass"
        class="lg-hover-pill"
        :class="{ 'is-instant': navPill.hoverPill.instant, 'is-pressed': navPill.hoverPill.pressed }"
        :style="navPill.hoverPillStyle()"
        aria-hidden="true"
      ></div>
      <div class="tree-group" :class="{ collapsed: planCollapsed }">
        <n-tooltip placement="right" :disabled="!collapsed" :delay="60" :duration="80">
          <template #trigger>
            <button
              class="tree-parent"
              type="button"
              :aria-expanded="!planCollapsed"
              :aria-label="l('选题策划', 'Planning')"
              @click="onGroupClick('plan')"
            >
              <AppIcon name="plan" />
              <span class="nav-label">{{ l('选题策划', 'Planning') }}</span>
              <AppIcon name="chevron" class="chevron-icon" />
            </button>
          </template>
          {{ l('选题策划', 'Planning') }}
        </n-tooltip>
        <div class="tree-children">
          <button
            class="nav-link"
            :class="{ active: activePage === 'planning' }"
            :aria-current="activePage === 'planning' ? 'page' : undefined"
            data-page="planning"
            type="button"
            @click="$emit('navigate', 'planning')"
          >
            <span class="nav-label">{{ l('待写选题', 'Topic Queue') }}</span>
          </button>
          <button
            class="nav-link"
            :class="{ active: activePage === 'idea' }"
            :aria-current="activePage === 'idea' ? 'page' : undefined"
            data-page="idea"
            type="button"
            @click="$emit('navigate', 'idea')"
          >
            <span class="nav-label">{{ l('评估新想法', 'Evaluate Idea') }}</span>
          </button>
        </div>
      </div>

      <n-tooltip placement="right" :disabled="!collapsed" :delay="60" :duration="80">
        <template #trigger>
          <button
            class="nav-link top-link"
            :class="{ active: activePage === 'studio' }"
            :aria-current="activePage === 'studio' ? 'page' : undefined"
            :aria-label="l('创作空间', 'Studio')"
            data-page="studio"
            type="button"
            @click="$emit('navigate', 'studio')"
          >
            <AppIcon name="studio" />
            <span class="nav-label">{{ l('创作空间', 'Studio') }}</span>
          </button>
        </template>
        {{ l('创作空间', 'Studio') }}
      </n-tooltip>

      <n-tooltip placement="right" :disabled="!collapsed" :delay="60" :duration="80">
        <template #trigger>
          <button
            class="nav-link top-link"
            :class="{ active: activePage === 'video' }"
            :aria-current="activePage === 'video' ? 'page' : undefined"
            :aria-label="l('视频制作', 'Video Studio')"
            data-page="video"
            type="button"
            @click="$emit('navigate', 'video')"
          >
            <AppIcon name="video" />
            <span class="nav-label">{{ l('视频制作', 'Video Studio') }}</span>
          </button>
        </template>
        {{ l('视频制作', 'Video Studio') }}
      </n-tooltip>

      <n-tooltip placement="right" :disabled="!collapsed" :delay="60" :duration="80">
        <template #trigger>
          <button
            class="nav-link top-link"
            :class="{ active: activePage === 'sources' }"
            :aria-current="activePage === 'sources' ? 'page' : undefined"
            :aria-label="l('知识库', 'Knowledge Base')"
            data-page="sources"
            type="button"
            @click="$emit('navigate', 'sources')"
          >
            <AppIcon name="book" />
            <span class="nav-label">{{ l('知识库', 'Knowledge Base') }}</span>
          </button>
        </template>
        {{ l('知识库', 'Knowledge Base') }}
      </n-tooltip>

      <div class="tree-group" :class="{ collapsed: publishCollapsed }">
        <n-tooltip placement="right" :disabled="!collapsed" :delay="60" :duration="80">
          <template #trigger>
            <button
              class="tree-parent"
              type="button"
              :aria-expanded="!publishCollapsed"
              :aria-label="l('发布与复盘', 'Publish & Review')"
              @click="onGroupClick('publish')"
            >
              <AppIcon name="publish" />
              <span class="nav-label">{{ l('发布与复盘', 'Publish & Review') }}</span>
              <AppIcon name="chevron" class="chevron-icon" />
            </button>
          </template>
          {{ l('发布与复盘', 'Publish & Review') }}
        </n-tooltip>
        <div class="tree-children">
          <button
            class="nav-link"
            :class="{ active: activePage === 'publish' }"
            :aria-current="activePage === 'publish' ? 'page' : undefined"
            data-page="publish"
            type="button"
            @click="$emit('navigate', 'publish')"
          >
            <span class="nav-label">{{ l('发布管理', 'Publishing') }}</span>
          </button>
          <button
            class="nav-link"
            :class="{ active: activePage === 'report' }"
            :aria-current="activePage === 'report' ? 'page' : undefined"
            data-page="report"
            type="button"
            @click="$emit('navigate', 'report')"
          >
            <span class="nav-label">{{ l('数据复盘', 'Analytics') }}</span>
          </button>
          <button
            class="nav-link"
            :class="{ active: activePage === 'diagnose' }"
            :aria-current="activePage === 'diagnose' ? 'page' : undefined"
            data-page="diagnose"
            type="button"
            @click="$emit('navigate', 'diagnose')"
          >
            <span class="nav-label">{{ l('AI 诊断', 'AI Diagnose') }}</span>
          </button>
        </div>
      </div>
    </nav>

    <div class="sidebar-footer">
      <n-tooltip placement="right" :disabled="!collapsed" :delay="60" :duration="80">
        <template #trigger>
          <button
            id="open-settings-modal"
            class="nav-link top-link"
            :class="{ active: settingsActive }"
            :aria-label="l('设置', 'Settings')"
            type="button"
            @click="$emit('open-settings')"
          >
            <AppIcon name="settings" />
            <span class="nav-label">{{ l('设置', 'Settings') }}</span>
          </button>
        </template>
        {{ l('设置', 'Settings') }}
      </n-tooltip>
    </div>
  </aside>
</template>

<script setup>
import { ref, watch } from 'vue';
import { NTooltip } from 'naive-ui';
import AppIcon from './AppIcon.vue';
import OrdoLogo from './OrdoLogo.vue';
import { useLiquidNavPill } from '../composables/useLiquidNavPill.js';

const props = defineProps({
  wb: { type: Object, default: null },
  activePage: { type: String, required: true },
  settingsActive: { type: Boolean, default: false },
  collapsed: { type: Boolean, default: false },
  liquidGlass: { type: Boolean, default: false },
});

function l(zh, en) {
  return props.wb ? props.wb.l(zh, en) : zh;
}

const emit = defineEmits(['navigate', 'toggle-collapse', 'open-settings']);

const navElRef = ref(null);
const planCollapsed = ref(false);
const publishCollapsed = ref(false);

function onGroupClick(group) {
  if (props.collapsed) {
    if (group === 'plan') planCollapsed.value = false;
    if (group === 'publish') publishCollapsed.value = false;
    emit('toggle-collapse');
    return;
  }
  if (group === 'plan') planCollapsed.value = !planCollapsed.value;
  if (group === 'publish') publishCollapsed.value = !publishCollapsed.value;
}

const navPill = useLiquidNavPill(
  navElRef,
  '.nav-link',
  () => props.liquidGlass,
  [() => props.activePage, () => props.settingsActive, () => props.collapsed, planCollapsed, publishCollapsed, () => props.wb?.prefs?.locale],
  { hoverSelector: '.nav-link, .tree-parent' },
);

watch(() => props.activePage, page => {
  if (page === 'planning' || page === 'idea') planCollapsed.value = false;
  if (page === 'publish' || page === 'report' || page === 'diagnose') publishCollapsed.value = false;
});
</script>
