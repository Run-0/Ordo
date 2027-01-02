<template>
  <n-modal
    :show="Boolean(source)"
    :mask-closable="!wb.busy.value"
    :close-on-esc="!wb.busy.value"
    transform-origin="center"
    @update:show="show => { if (!show) closeModal(); }"
  >
    <div
      id="edit-source-modal"
      class="edit-source-card"
      role="dialog"
      aria-modal="true"
      aria-labelledby="edit-source-heading"
    >
      <div class="ios-header-row">
        <h2 id="edit-source-heading" style="margin:0;font-size:16px;font-weight:650;color:var(--text-primary);">
          {{ wb.l('修改资料', 'Edit Source') }}
        </h2>
        <n-button quaternary size="tiny" :disabled="wb.busy.value" @click="closeModal">
          {{ wb.l('关闭', 'Close') }}
        </n-button>
      </div>

      <n-alert v-if="usedCount > 0" type="info" :bordered="false">
        {{ wb.l(
          `该资料已被 ${usedCount} 篇内容引用，修改后仅影响后续新起草，不改动已写好的原稿。`,
          `Referenced by ${usedCount} item(s). Changes only affect future AI drafts and keep existing drafts untouched.`
        ) }}
      </n-alert>

      <form id="edit-source-form" style="display:flex;flex-direction:column;gap:12px;" @submit.prevent="submitEditSource">
        <div>
          <label for="edit-source-title" style="display:block;font-size:13px;font-weight:500;margin-bottom:4px;">
            {{ wb.l('资料标题', 'Title') }}
          </label>
          <n-input
            v-model:value="editTitle"
            :placeholder="wb.l('输入资料标题', 'Enter source title')"
            :input-props="{ id: 'edit-source-title', required: true, maxlength: 200 }"
            :disabled="wb.busy.value"
          />
        </div>

        <div>
          <div class="ios-header-row" style="margin-bottom:4px;">
            <label for="edit-source-content" style="font-size:13px;font-weight:500;">
              {{ wb.l('资料正文', 'Content') }}
            </label>
            <span class="muted-label" :style="{ color: editContentLen > 20000 ? 'var(--err-text)' : '' }">
              {{ formatNumber(editContentLen) }} / 20,000 {{ wb.l('字', 'chars') }}
            </span>
          </div>
          <n-input
            v-model:value="editContent"
            type="textarea"
            :rows="11"
            :placeholder="wb.l('输入资料正文', 'Enter source content')"
            :input-props="{ id: 'edit-source-content', required: true }"
            :disabled="wb.busy.value"
          />
        </div>

        <p v-if="editError" id="edit-source-error" class="form-error" role="alert">{{ editError }}</p>

        <div style="display:flex;justify-content:flex-end;gap:8px;">
          <n-button id="cancel-edit-source-btn" size="small" quaternary :disabled="wb.busy.value" @click="closeModal">
            {{ wb.l('取消', 'Cancel') }}
          </n-button>
          <n-button id="save-edit-source-btn" attr-type="submit" type="primary" size="small" :disabled="wb.busy.value || editContentLen > 20000">
            {{ wb.l('保存修改', 'Save Changes') }}
          </n-button>
        </div>
      </form>
    </div>
  </n-modal>
</template>

<script setup>
import { ref, computed, watch } from 'vue';
import { NButton, NInput, NAlert, NModal } from 'naive-ui';
import { formatNumber } from '../../composables/workbench/workbenchFormatters.js';

const props = defineProps({
  wb: { type: Object, required: true },
  source: { type: Object, default: null },
  usedCount: { type: Number, default: 0 },
});

const emit = defineEmits(['close']);

const editTitle = ref('');
const editContent = ref('');
const editError = ref('');
const editContentLen = computed(() => [...(editContent.value || '')].length);

watch(() => props.source, src => {
  editTitle.value = src?.title || '';
  editContent.value = src?.content || '';
  editError.value = '';
}, { immediate: true });

function closeModal() {
  if (props.wb.busy.value) return;
  editError.value = '';
  emit('close');
}

function submitEditSource() {
  const target = props.source;
  if (!target) return;
  const title = editTitle.value.trim();
  const content = editContent.value.trim();
  props.wb.runAction(editError, async () => {
    if (!title || !content) throw new Error(props.wb.l('请填写资料标题和正文。', 'Please provide both title and content.'));
    if ([...content].length > 20000) throw new Error(props.wb.l('资料正文超出 20,000 字上限，请先删减后再保存。', 'Content exceeds the 20,000-character limit.'));
    await props.wb.writeState(`/api/sources/${encodeURIComponent(target.id)}`, 'PATCH', { title, content });
    editError.value = '';
    emit('close');
    props.wb.showToast(props.wb.l('已保存资料修改。', 'Source updated.'));
  });
}
</script>

<style scoped>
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
