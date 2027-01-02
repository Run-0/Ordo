<template>
  <div id="source-tab-all" style="display:flex;flex-direction:column;gap:14px;">
    <div id="source-filter-pills" style="display:flex;flex-wrap:wrap;gap:8px;">
      <button
        v-for="pill in sourceFilterDefs"
        :key="pill.value"
        type="button"
        class="filter-pill-btn"
        :class="{ active: sourceFilter === pill.value }"
        :data-source-filter="pill.value"
        @click="sourceFilter = pill.value"
      >
        {{ pill.label }}
      </button>
    </div>

    <p v-if="sourceListError" id="source-list-error" class="form-error" role="alert">{{ sourceListError }}</p>

    <div id="source-list" class="ios-list">
      <div v-if="!filteredSources.length" style="padding:36px 16px;text-align:center;">
        <n-empty :description="wb.l('当前分类暂无资料', 'No sources in this filter yet')">
          <template #extra>
            <n-button size="small" secondary @click="wb.sourceTab.value = 'text'">
              {{ wb.l('新建文字资料', 'Add Document') }}
            </n-button>
          </template>
        </n-empty>
      </div>

      <article v-for="source in filteredSources" :key="source.id" class="ios-row-col source-card">
        <div class="ios-header-row">
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;min-width:0;">
            <n-tag size="small" round :type="badgeOf(source).tagType" :class="badgeOf(source).extraClass" :bordered="false">
              {{ badgeOf(source).label }}
            </n-tag>
            <strong class="ios-row-title">{{ source.title }}</strong>
          </div>
          <div style="display:inline-flex;align-items:center;gap:6px;flex-shrink:0;">
            <n-button
              size="tiny"
              secondary
              type="primary"
              :data-direct-draft-source="source.id"
              :disabled="wb.busy.value || wb.aiTask.active"
              @click="directDraftFromSource(source)"
            >
              {{ wb.l('直接起草', 'Draft') }}
            </n-button>
            <button
              v-if="source.kind !== 'builtin'"
              type="button"
              class="icon-btn"
              :data-edit-source="source.id"
              :aria-label="wb.l(`修改资料：${source.title}`, `Edit source: ${source.title}`)"
              :title="wb.l('修改资料', 'Edit source')"
              :disabled="wb.busy.value"
              @click="$emit('edit-source', source)"
            >
              <AppIcon name="studio" />
            </button>
            <button
              type="button"
              class="icon-btn"
              :aria-label="wb.l(`删除资料：${source.title}`, `Delete source: ${source.title}`)"
              :title="usedCountOf(source.id) ? wb.l('已被内容引用，不能删除', 'Referenced by items, cannot delete') : wb.l('删除资料', 'Delete source')"
              :disabled="wb.busy.value || usedCountOf(source.id) > 0"
              @click="deleteSource(source)"
            >
              <AppIcon name="trash" />
            </button>
          </div>
        </div>

        <p class="ios-row-desc">{{ previewContent(source.content) }}</p>

        <details v-if="String(source.content || '').length > 220" class="source-expand">
          <summary style="cursor:pointer;font-size:12.5px;color:var(--accent);">
            {{ wb.l('展开全文', 'Show full text') }}
          </summary>
          <p style="margin-top:8px;font-size:13.5px;color:var(--text-secondary);white-space:pre-wrap;line-height:1.7;">{{ source.content }}</p>
        </details>

        <div class="ios-row-meta">
          <span>
            {{ usedCountOf(source.id)
              ? wb.l(`被引用 ${usedCountOf(source.id)} 次`, `Cited ${usedCountOf(source.id)}x`)
              : wb.l('未被引用', 'Not cited') }}
          </span>
          <span>{{ formatDate(source.createdAt) }}</span>
        </div>
      </article>
    </div>

    <n-modal
      v-model:show="reuseModal.open"
      :mask-closable="true"
      :close-on-esc="true"
      transform-origin="center"
    >
      <div id="reuse-source-modal" class="edit-source-card" style="width:min(460px, 92vw);" role="dialog" aria-modal="true" aria-labelledby="reuse-source-title">
        <div class="ios-header-row">
          <h2 id="reuse-source-title" style="font-size:16px;font-weight:650;margin:0;">
            {{ wb.l('该资料已使用过', 'Source Already Used') }}
          </h2>
          <n-button quaternary size="small" @click="reuseModal.open = false">{{ wb.l('取消', 'Cancel') }}</n-button>
        </div>
        <p style="font-size:14px;line-height:1.65;margin:0;color:var(--text-primary);">
          {{ reuseModal.draftItem
            ? wb.l(`已有未发布草稿「${reuseModal.draftItem.title}」，可直接继续写，或基于该资料再起一篇新稿。`, `Unpublished draft "${reuseModal.draftItem.title}" already uses this source.`)
            : wb.l(`该资料已关联 ${reuseModal.usedCount} 篇已发布或归档内容，确认基于它再起一篇新稿吗？`, `This source is linked to ${reuseModal.usedCount} published/archived item(s). Create a new draft?`) }}
        </p>
        <div style="display:flex;justify-content:flex-end;gap:8px;flex-wrap:wrap;padding-top:4px;">
          <n-button
            v-if="reuseModal.draftItem"
            id="reuse-open-existing-btn"
            type="primary"
            size="small"
            :disabled="wb.busy.value"
            @click="openExistingDraftFromReuse"
          >
            {{ wb.l('继续写旧草稿', 'Open Existing Draft') }}
          </n-button>
          <n-button
            id="reuse-create-new-btn"
            :type="reuseModal.draftItem ? 'default' : 'primary'"
            :secondary="Boolean(reuseModal.draftItem)"
            size="small"
            :disabled="wb.busy.value"
            @click="createNewDraftFromReuse"
          >
            {{ wb.l('新建一篇', 'Create New Draft') }}
          </n-button>
        </div>
      </div>
    </n-modal>
  </div>
</template>

<script setup>
import { ref, computed } from 'vue';
import { NTag, NButton, NEmpty, NModal } from 'naive-ui';
import AppIcon from '../AppIcon.vue';
import { formatDate, sortNewest } from '../../composables/workbench/workbenchFormatters.js';
import { addPlannedItems } from '../../composables/usePlanningAndPlaybook.js';

const props = defineProps({
  wb: { type: Object, required: true },
  allSources: { type: Array, default: () => [] },
});

defineEmits(['edit-source']);

const sourceFilterDefs = computed(() => [
  { value: 'all', label: props.wb.l('全部', 'All') },
  { value: 'unused', label: props.wb.l('未引用', 'Unused') },
  { value: 'text', label: props.wb.l('参考文本', 'Text Notes') },
  { value: 'video_transcript', label: props.wb.l('视频字幕', 'Transcripts') },
]);

const sourceFilter = ref('all');
const sourceListError = ref('');
const reuseModal = ref({ open: false, source: null, draftItem: null, usedCount: 0 });

function usedCountOf(sourceId) {
  return (props.wb.state.value?.items || []).filter(item => (item.sourceIds || []).includes(sourceId)).length;
}

const filteredSources = computed(() => sortNewest(props.allSources).filter(s => {
  if (sourceFilter.value === 'all') return true;
  if (sourceFilter.value === 'unused') return usedCountOf(s.id) === 0;
  const isSub = s.sourceType === 'video_transcript';
  return sourceFilter.value === 'video_transcript' ? isSub : !isSub;
}));

function badgeOf(source) {
  if (source.kind === 'builtin') return { label: props.wb.l('内置示例', 'Built-in'), tagType: 'default', extraClass: 'pill' };
  if (source.sourceType === 'video_transcript') return { label: props.wb.l('视频字幕', 'Transcript'), tagType: 'info', extraClass: 'pill-video' };
  return { label: props.wb.l('参考文本', 'Text'), tagType: 'default', extraClass: 'pill' };
}

function previewContent(val) {
  const s = String(val || '');
  return s.length > 220 ? `${s.slice(0, 220)}…` : s;
}

async function deleteSource(source) {
  if (props.wb.busy.value) return;
  const ok = await props.wb.confirmAction({
    title: props.wb.l('删除知识库资料', 'Delete Source'),
    content: props.wb.l(`确定删除「${source.title}」吗？删除后无法恢复。`, `Delete "${source.title}"? This cannot be undone.`),
    positiveText: props.wb.l('确认删除', 'Delete'),
    negativeText: props.wb.l('取消', 'Cancel'),
    type: 'error',
  });
  if (!ok) return;
  props.wb.runAction(sourceListError, async () => {
    await props.wb.writeState(`/api/sources/${encodeURIComponent(source.id)}`, 'DELETE', {});
    props.wb.showToast(props.wb.l('已删除资料。', 'Source deleted.'));
  });
}

function buildUniqueDraftTitle(baseTitle) {
  const clean = String(baseTitle || '新草稿').trim().slice(0, 110) || '新草稿';
  const existingTitles = new Set((props.wb.state.value?.items || []).map(i => i.title));
  if (!existingTitles.has(clean)) return clean;
  for (let n = 2; n < 1000; n += 1) {
    const candidate = `${clean} (${n})`;
    if (!existingTitles.has(candidate)) return candidate;
  }
  return `${clean} (${Date.now().toString().slice(-4)})`;
}

function createDraftForSource(source) {
  if (!source || props.wb.busy.value || props.wb.aiTask.active) return;
  const existingIds = new Set((props.wb.state.value?.items || []).map(i => i.id));
  const title = buildUniqueDraftTitle(source.title);
  props.wb.runAction(sourceListError, async () => {
    await addPlannedItems(props.wb, [{
      title,
      angle: '围绕本资料核心要点直接起草',
      reason: '从知识库直接起草',
      sourceIds: [source.id],
    }], { editorRefresh: false });
    const created = (props.wb.state.value?.items || []).find(i => !existingIds.has(i.id));
    if (created) {
      props.wb.studioDismissed.value = false;
      props.wb.selectedId.value = created.id;
      props.wb.studioTab.value = 'write';
      props.wb.syncEditorFromCurrent(true);
      await props.wb.navigate('studio', { focus: false });
      props.wb.showToast(props.wb.l('已绑定资料并进入创作空间', 'Source bound — ready to draft'));
    }
  });
}

function directDraftFromSource(source) {
  if (props.wb.busy.value || props.wb.aiTask.active) return;
  const items = props.wb.state.value?.items || [];
  const related = items.filter(i => (i.sourceIds || []).includes(source.id));
  const sameTitleActive = items.find(i => !i.archived && i.status !== 'published' && i.title === String(source.title || '').trim());
  const draftItem = related.find(i => !i.archived && i.status !== 'published') || sameTitleActive || null;
  if (related.length > 0 || draftItem) {
    reuseModal.value = {
      open: true,
      source,
      draftItem,
      usedCount: Math.max(related.length, draftItem ? 1 : 0),
    };
    return;
  }
  createDraftForSource(source);
}

async function openExistingDraftFromReuse() {
  const target = reuseModal.value.draftItem;
  reuseModal.value.open = false;
  if (!target) return;
  props.wb.studioDismissed.value = false;
  props.wb.selectedId.value = target.id;
  props.wb.studioTab.value = 'write';
  props.wb.syncEditorFromCurrent(true);
  await props.wb.navigate('studio', { focus: false });
}

function createNewDraftFromReuse() {
  const targetSource = reuseModal.value.source;
  reuseModal.value.open = false;
  if (targetSource) createDraftForSource(targetSource);
}
</script>

<style scoped>
.filter-pill-btn {
  display: inline-flex;
  align-items: center;
  padding: 5px 12px;
  border-radius: 999px;
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-muted);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.16s ease;
}

.filter-pill-btn.active {
  background: var(--bg-active-subtle);
  color: var(--text-primary);
  border-color: transparent;
}

.edit-source-card {
  width: min(640px, calc(100vw - 32px));
  max-height: 88vh;
  overflow-y: auto;
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  border-radius: 16px;
  box-shadow: var(--shadow-float);
  padding: 20px 22px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}
</style>
