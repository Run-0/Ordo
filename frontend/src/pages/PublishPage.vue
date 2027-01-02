<template>
  <section id="page-publish" class="page-shell" aria-labelledby="publish-page-title">
    <div class="ios-header-row">
      <n-tabs
        type="segment"
        :value="publishTab"
        style="max-width:280px;"
        @update:value="val => { publishTab = val; }"
      >
        <n-tab name="pending" data-publish-tab="pending">{{ wb.l('待发布队列', 'Ready Queue') }}</n-tab>
        <n-tab name="history" data-publish-tab="history">{{ wb.l('已发布记录', 'Published') }}</n-tab>
      </n-tabs>
      <span id="publish-count-chip" class="muted-label">
        {{ publishTab === 'pending'
          ? wb.l(`${formatNumber(approvedItems.length)} 篇待发布`, `${formatNumber(approvedItems.length)} ready`)
          : wb.l(`${formatNumber(publishedItems.length)} 篇已发布`, `${formatNumber(publishedItems.length)} published`) }}
      </span>
    </div>

    <div class="ios-card">
      <h1 id="publish-page-title" class="sr-only" tabindex="-1">{{ wb.l('发布管理', 'Publishing') }}</h1>

      <!-- 页签 1：待发布队列 -->
      <div v-if="publishTab === 'pending'" id="publish-pending-list" class="ios-list" :aria-label="wb.l('待发布内容队列', 'Ready queue')">
        <div v-if="!approvedItems.length" style="padding:36px 16px;text-align:center;">
          <n-empty :description="wb.l('暂无待发布内容', 'No approved items waiting to publish')">
            <template #extra>
              <n-button size="small" secondary @click="wb.navigate('studio')">{{ wb.l('前往创作空间', 'Open Studio') }}</n-button>
            </template>
          </n-empty>
        </div>

        <div v-for="item in approvedItems" :key="item.id" class="ios-row-col publish-task-card">
          <div class="ios-header-row">
            <strong class="ios-row-title">{{ item.title }}</strong>
            <n-tag size="small" round type="success" :bordered="false">{{ wb.l('待发布', 'Ready') }}</n-tag>
          </div>
          <p class="ios-row-desc">{{ previewOf(item.body) }}</p>

          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <n-button size="small" secondary @click="copyFull(item)">{{ wb.l('复制正文', 'Copy Text') }}</n-button>
            <n-button class="edit-approved-draft-btn" size="small" quaternary @click="wb.openItem(item.id, { allowApproved: true })">{{ wb.l('修改草稿', 'Edit Draft') }}</n-button>
          </div>

          <form class="publish-register-bar publish-register-stack" @submit.prevent="submitPublish(item)">
            <div class="publish-field-row">
              <div style="flex:1;min-width:200px;">
                <label class="sr-only" :for="`pub-title-${item.id}`">{{ wb.l('小红书实际发布标题（若改动过）', 'Published title alias') }}</label>
                <input
                  :id="`pub-title-${item.id}`"
                  :value="titleInputs[item.id] ?? item.title"
                  type="text"
                  maxlength="200"
                  class="ios-url-input publish-title-input"
                  :placeholder="wb.l('实际发布标题（未改保持默认）', 'Published title (keep default if unchanged)')"
                  :disabled="wb.busy.value"
                  @input="e => { titleInputs[item.id] = e.target.value; }"
                />
              </div>
              <n-button attr-type="submit" type="primary" size="small" :disabled="wb.busy.value">{{ wb.l('标记已发布', 'Mark Published') }}</n-button>
            </div>
            <span class="muted-label" style="font-size:12px;">
              {{ wb.l('发完点「标记已发布」；若平台改过标题可在此填写，便于后续导表匹配。', 'Click "Mark Published" once posted. Update title alias here if modified on platform.') }}
            </span>
          </form>
          <p v-if="errors[item.id]" class="form-error" role="alert">{{ errors[item.id] }}</p>
        </div>
      </div>

      <!-- 页签 2：已发布记录（从数据复盘独立迁出） -->
      <div v-else id="publish-history-list" class="ios-list" aria-label="已发布内容记录">
        <div v-if="!publishedItems.length" style="padding:36px 16px;text-align:center;">
          <n-empty description="暂无已发布记录">
            <template #extra>
              <n-button size="small" secondary @click="publishTab = 'pending'">查看待发布队列</n-button>
            </template>
          </n-empty>
        </div>

        <div
          v-for="item in publishedItems"
          :key="item.id"
          class="ios-row is-clickable publish-history-row"
          style="flex-wrap:wrap;gap:10px;"
          @click="onHistoryRowClick($event, item.id)"
        >
          <div class="ios-row-main" style="min-width:220px;">
            <div class="ios-row-title" style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
              <span>{{ item.publishedTitle || item.title }}</span>
              <n-tag v-if="item.externalRecord" size="tiny" type="info" :bordered="false">外部导入</n-tag>
              <n-tag v-else-if="item.publishedTitle && item.publishedTitle !== item.title" size="tiny" type="warning" :bordered="false">
                改标题发布
              </n-tag>
            </div>
            <div v-if="item.publishedTitle && item.publishedTitle !== item.title" class="muted-label" style="font-size:12px;margin-top:2px;">
              创作原稿标题：{{ item.title }}
            </div>
            <div class="ios-row-meta" style="margin-top:4px;">
              <span>{{ formatDate(item.publishedAt) }}</span>
              <span class="muted-label">{{ item.externalRecord ? '平台表导入' : '已手工标记发布' }}</span>
            </div>

            <form
              v-if="editingTitleId === item.id"
              class="alias-edit-bar"
              @submit.prevent="savePublishedTitle(item)"
              @click.stop
            >
              <input
                v-model="editingTitleDraft"
                type="text"
                maxlength="200"
                class="ios-url-input"
                placeholder="输入实际发布标题（留空恢复原稿）"
                :disabled="wb.busy.value"
              />
              <n-button attr-type="submit" size="tiny" type="primary" :disabled="wb.busy.value">保存别名</n-button>
              <n-button size="tiny" quaternary :disabled="wb.busy.value" @click="editingTitleId = ''">取消</n-button>
            </form>
            <p v-if="aliasErrors[item.id]" class="form-error" role="alert" style="margin-top:6px;">{{ aliasErrors[item.id] }}</p>
          </div>

          <div class="ios-row-meta">
            <n-button
              v-if="!item.externalRecord"
              size="tiny"
              quaternary
              :disabled="wb.busy.value"
              @click.stop="startEditTitle(item)"
            >
              {{ item.publishedTitle ? wb.l('改发布标题', 'Edit Alias') : wb.l('补填平台标题', 'Add Alias') }}
            </n-button>
            <n-button size="tiny" quaternary @click.stop="wb.openItem(item.id, { allowPublished: true })">{{ wb.l('查看原稿', 'View Draft') }}</n-button>
            <n-button size="tiny" secondary @click.stop="wb.navigate('report')">{{ wb.l('去数据复盘', 'Analytics') }}</n-button>
          </div>
        </div>
      </div>
    </div>
  </section>
</template>

<script setup>
import { reactive, ref, computed } from 'vue';
import { NTabs, NTab, NTag, NButton, NEmpty } from 'naive-ui';
import { formatDate, formatNumber, sortNewest } from '../composables/workbench/workbenchFormatters.js';

const props = defineProps({
  wb: { type: Object, required: true },
});

const publishTab = ref('pending');
const titleInputs = reactive({});
const errors = reactive({});
const editingTitleId = ref('');
const editingTitleDraft = ref('');
const aliasErrors = reactive({});

const approvedItems = computed(() => {
  return (props.wb.state.value?.items || []).filter(item => item.status === 'approved' && !item.archived);
});

const publishedItems = computed(() => {
  const items = (props.wb.state.value?.items || []).filter(item => item.status === 'published');
  return sortNewest(items, 'publishedAt');
});

function previewOf(body) {
  const clean = String(body || '').trim();
  return clean.length > 160 ? `${clean.slice(0, 160)}…` : clean;
}

async function copyFull(item) {
  const text = (item.title ? `${item.title}\n\n` : '') + (item.body || '');
  try {
    await navigator.clipboard.writeText(text);
    props.wb.showToast('标题与正文已复制');
  } catch {
    props.wb.showToast('复制失败，请手动选中复制。', true);
  }
}

function submitPublish(item) {
  const errRef = {
    get value() { return errors[item.id] || ''; },
    set value(v) { errors[item.id] = v; },
  };
  props.wb.runAction(errRef, async () => {
    const customTitle = (titleInputs[item.id] ?? '').trim();
    const payload = {};
    if (customTitle && customTitle !== item.title) {
      payload.publishedTitle = customTitle;
    }
    await props.wb.writeState(
      `/api/items/${encodeURIComponent(item.id)}/publish`,
      'POST',
      payload,
      { editorRefresh: true },
    );
    delete titleInputs[item.id];
    props.wb.invalidateReport();
    props.wb.showToast('已标记发布，可在「已发布记录」或「数据复盘」查看。');
  });
}

function onHistoryRowClick(event, id) {
  if (event.target.closest('a, button, form, input')) return;
  props.wb.openItem(id, { allowPublished: true });
}

function startEditTitle(item) {
  editingTitleId.value = item.id;
  editingTitleDraft.value = item.publishedTitle || item.title;
  aliasErrors[item.id] = '';
}

function savePublishedTitle(item) {
  const errRef = {
    get value() { return aliasErrors[item.id] || ''; },
    set value(v) { aliasErrors[item.id] = v; },
  };
  props.wb.runAction(errRef, async () => {
    await props.wb.writeState(
      `/api/items/${encodeURIComponent(item.id)}/published-title`,
      'PATCH',
      { publishedTitle: editingTitleDraft.value },
    );
    editingTitleId.value = '';
    props.wb.invalidateReport();
    props.wb.showToast('已更新平台发布标题别名');
  });
}
</script>

<style scoped>
.publish-register-stack {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 6px;
}

.publish-field-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.alias-edit-bar {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  margin-top: 8px;
}

.ios-url-input {
  width: 100%;
  box-sizing: border-box;
  height: 32px;
  padding: 0 12px;
  border-radius: 9px;
  border: 1px solid var(--border-default);
  background: var(--bg-surface);
  font-size: 13.5px;
  color: var(--text-primary);
  outline: none;
}

.ios-url-input:focus {
  border-color: var(--accent);
}
</style>
