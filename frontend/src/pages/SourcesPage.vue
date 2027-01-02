<template>
  <section id="page-sources" class="page-shell" aria-labelledby="sources-title">
    <div class="ios-header-row">
      <div class="ios-segmented" role="tablist">
        <button
          type="button"
          class="ios-seg-btn"
          :class="{ active: wb.sourceTab.value === 'all' }"
          data-source-tab="all"
          :disabled="wb.busy.value"
          @click="wb.sourceTab.value = 'all'"
        >
          {{ wb.l('全部资料', 'All Sources') }}
        </button>
        <button
          type="button"
          class="ios-seg-btn"
          :class="{ active: wb.sourceTab.value === 'text' }"
          data-source-tab="text"
          :disabled="wb.busy.value"
          @click="wb.sourceTab.value = 'text'"
        >
          {{ wb.l('新建文字资料', 'Add Document') }}
        </button>
        <button
          type="button"
          class="ios-seg-btn"
          :class="{ active: wb.sourceTab.value === 'subtitle' }"
          data-source-tab="subtitle"
          :disabled="wb.busy.value"
          @click="wb.sourceTab.value = 'subtitle'"
        >
          {{ wb.l('导入视频字幕', 'Import Subtitles') }}
        </button>
      </div>
      <span id="source-total" class="muted-label">
        {{ wb.isEn.value ? `${allSources.length} sources` : `${allSources.length} 份资料` }}
      </span>
    </div>

    <div class="ios-card">
      <h1 id="sources-title" class="sr-only" tabindex="-1">{{ wb.l('知识库', 'Knowledge Base') }}</h1>

      <SourceListTab
        v-show="wb.sourceTab.value === 'all'"
        :wb="wb"
        :all-sources="allSources"
        @edit-source="openEditSource"
      />

      <SourceTextImportTab
        v-show="wb.sourceTab.value === 'text'"
        :wb="wb"
      />

      <SourceSubtitleTab
        v-show="wb.sourceTab.value === 'subtitle'"
        :wb="wb"
      />
    </div>

    <SourceEditModal
      :wb="wb"
      :source="editingSource"
      :used-count="editingUsedCount"
      @close="editingSource = null"
    />
  </section>
</template>

<script setup>
import { ref, computed } from 'vue';
import SourceListTab from '../components/sources/SourceListTab.vue';
import SourceTextImportTab from '../components/sources/SourceTextImportTab.vue';
import SourceSubtitleTab from '../components/sources/SourceSubtitleTab.vue';
import SourceEditModal from '../components/sources/SourceEditModal.vue';

const props = defineProps({
  wb: { type: Object, required: true },
});

const allSources = computed(() => props.wb.state.value?.sources || []);
const editingSource = ref(null);
const editingUsedCount = computed(() => {
  if (!editingSource.value) return 0;
  return (props.wb.state.value?.items || []).filter(item => (item.sourceIds || []).includes(editingSource.value.id)).length;
});

function openEditSource(source) {
  if (!source || source.kind === 'builtin' || props.wb.busy.value) return;
  editingSource.value = source;
}
</script>

<style scoped>
.ios-segmented {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding-bottom: 4px;
  border-bottom: 1px solid var(--border-subtle);
  flex-wrap: wrap;
}

.ios-seg-btn {
  position: relative;
  border: none;
  background: transparent;
  padding: 7px 12px 9px;
  border-radius: 10px;
  font-size: 14px;
  font-weight: 500;
  color: var(--text-faint);
  cursor: pointer;
  transition: background-color 0.18s ease, color 0.18s ease;
}

.ios-seg-btn:hover {
  background: var(--bg-hover-subtle);
  color: var(--text-secondary);
}

.ios-seg-btn.active {
  color: var(--text-primary);
  font-weight: 600;
}

.ios-seg-btn.active::before {
  content: "";
  position: absolute;
  left: 12px;
  right: 12px;
  bottom: 1px;
  height: 2.5px;
  border-radius: 999px;
  background: var(--accent);
  pointer-events: none;
}
</style>
