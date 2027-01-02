<template>
          <div id="settings-pane-archived">
            <div id="archived-list" class="ios-list">
              <p v-if="!archivedItems.length" class="muted-label">{{ wb.l('暂无归档选题', 'No archived items') }}</p>
              <div v-for="item in archivedItems" :key="item.id" class="ios-row">
                <div class="ios-row-main">
                  <div class="ios-row-title">{{ item.title }}</div>
                  <div v-if="item.angle" class="ios-row-desc">{{ item.angle }}</div>
                </div>
                <div class="ios-row-meta">
                  <n-button size="small" secondary :disabled="wb.busy.value" @click="unarchiveItem(item)">{{ wb.l('恢复', 'Restore') }}</n-button>
                  <n-button size="small" quaternary type="error" :disabled="wb.busy.value || item.status === 'published'" @click="deleteArchivedItem(item)">{{ wb.l('删除', 'Delete') }}</n-button>
                </div>
              </div>
            </div>
          </div>
</template>

<script setup>
import { computed } from 'vue';
import { NButton } from 'naive-ui';
import { unarchiveWorkItem, deleteWorkItem } from '../../composables/usePlanningAndPlaybook.js';

const props = defineProps({
  wb: { type: Object, required: true },
});

const archivedItems = computed(() => (props.wb.state.value?.items || []).filter(i => i.archived));

function unarchiveItem(item) {
  props.wb.runAction(null, async () => {
    await unarchiveWorkItem(props.wb, item.id, { editorRefresh: true });
    props.wb.showToast('已恢复到待写选题');
  });
}

async function deleteArchivedItem(item) {
  if (item.status === 'published') return;
  const ok = await props.wb.confirmAction({
    title: '彻底删除已归档内容',
    content: `确定彻底删除「${item.title}」吗？删除后无法恢复。`,
    positiveText: '彻底删除',
    type: 'error',
  });
  if (!ok) return;
  props.wb.runAction(null, async () => {
    await deleteWorkItem(props.wb, item.id, { editorRefresh: true });
    props.wb.showToast('已彻底删除');
  });
}
</script>
