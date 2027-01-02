<template>
  <div id="source-tab-subtitle" style="display:flex;flex-direction:column;gap:14px;">
    <div
      id="subtitle-upload-box"
      class="dropzone"
      :class="{ 'drag-over': subDragOver }"
      @click="triggerSubPick"
      @dragover.prevent="subDragOver = true"
      @dragleave="subDragOver = false"
      @drop.prevent="onSubDrop"
    >
      <input ref="subFileInput" id="subtitle-file-input" type="file" accept=".srt,.vtt,.txt" class="sr-only" @change="onSubPicked" />
      <div id="subtitle-drop-trigger">
        <strong>{{ wb.l('点击或拖入 .srt / .vtt / .txt 字幕文件', 'Click or drop a .srt / .vtt / .txt subtitle file') }}</strong>
        <span>{{ wb.l('自动去除时间码并拼成完整口播稿', 'Automatically strips timestamps into clean spoken transcript') }}</span>
      </div>
    </div>

    <form id="subtitle-form" style="display:flex;flex-direction:column;gap:14px;" @submit.prevent="submitSubtitleSource">
      <div>
        <label for="subtitle-title" style="display:block;font-size:13px;font-weight:500;margin-bottom:4px;">
          {{ wb.l('视频标题', 'Video Title') }}
        </label>
        <n-input
          v-model:value="subTitle"
          :placeholder="wb.l('输入视频标题', 'Enter video title')"
          :input-props="{ id: 'subtitle-title', name: 'title', required: true, maxlength: 200 }"
          :disabled="wb.busy.value"
        />
      </div>
      <div>
        <label for="subtitle-content" style="display:block;font-size:13px;font-weight:500;margin-bottom:4px;">
          {{ wb.l('口播正文', 'Transcript') }}
        </label>
        <n-input
          v-model:value="subContent"
          type="textarea"
          :rows="7"
          :placeholder="wb.l('粘贴口播台词或从上方导入字幕', 'Paste spoken transcript or drop a subtitle file above')"
          :input-props="{ id: 'subtitle-content', name: 'content', required: true, maxlength: 20000 }"
          :disabled="wb.busy.value"
        />
      </div>
      <p v-if="subtitleError" id="subtitle-error" class="form-error" role="alert">{{ subtitleError }}</p>
      <div>
        <n-button id="save-subtitle-btn" attr-type="submit" type="primary" size="small" :disabled="wb.busy.value">
          {{ wb.l('保存字幕资料', 'Save Transcript') }}
        </n-button>
      </div>
    </form>
  </div>
</template>

<script setup>
import { ref } from 'vue';
import { NButton, NInput } from 'naive-ui';

const props = defineProps({
  wb: { type: Object, required: true },
});

const subDragOver = ref(false);
const subTitle = ref('');
const subContent = ref('');
const subtitleError = ref('');
const subFileInput = ref(null);

function cleanSubtitleToTranscript(raw) {
  if (!raw || typeof raw !== 'string') return { title: '', content: '' };
  const t = raw.replace(/^WEBVTT[^\n]*\n+/i, '')
    .replace(/^\d+[\r\n]+(?=\d{1,2}:\d{2})/gm, '')
    .replace(/^\d{1,2}:\d{2}:\d{2}[,\.]\d{3}\s*-->\s*\d{1,2}:\d{2}:\d{2}[,\.]\d{3}[^\r\n]*$/gm, '')
    .replace(/^\d{1,2}:\d{2}[,\.]\d{3}\s*-->\s*\d{1,2}:\d{2}[,\.]\d{3}[^\r\n]*$/gm, '')
    .replace(/^\s*\d+\s*$/gm, '')
    .replace(/<\/?\d{2}:\d{2}[^>]*>/g, '');
  const cleaned = t.split(/\r?\n/).map(l => l.trim()).filter(Boolean).join(' ');
  const first = (cleaned.split(/[。！？!?]/)[0] || '').trim();
  const title = first.length >= 3 ? (first.length > 35 ? `${first.slice(0, 34)}…` : first) : '短视频口播文案';
  return { title, content: cleaned };
}

function triggerSubPick() {
  if (!props.wb.busy.value) subFileInput.value?.click();
}

function onSubPicked(e) {
  const file = e.target.files?.[0];
  e.target.value = '';
  if (file) handleSubtitleFile(file);
}

function onSubDrop(e) {
  subDragOver.value = false;
  const file = e.dataTransfer?.files?.[0];
  if (file) handleSubtitleFile(file);
}

async function handleSubtitleFile(file) {
  try {
    const { title, content } = cleanSubtitleToTranscript(await file.text());
    if (!content) return props.wb.showToast(props.wb.l('未提取到有效字幕文本', 'No valid subtitle text found'), true);
    subTitle.value = title;
    subContent.value = content;
    props.wb.showToast(props.wb.l(`已提取 ${content.length} 字口播台词`, `Extracted ${content.length} chars of transcript`));
  } catch (err) {
    props.wb.showToast(props.wb.l(`读取字幕失败：${err.message}`, `Failed to read subtitle: ${err.message}`), true);
  }
}

function submitSubtitleSource() {
  const title = subTitle.value.trim();
  const content = subContent.value.trim();
  if (!title || !content) {
    subtitleError.value = props.wb.l('请填写标题和口播正文。', 'Please provide title and transcript.');
    return;
  }
  props.wb.runAction(subtitleError, async () => {
    await props.wb.writeState('/api/sources', 'POST', { title, content, sourceType: 'video_transcript' });
    subTitle.value = '';
    subContent.value = '';
    props.wb.sourceTab.value = 'all';
    props.wb.showToast(props.wb.l('已保存到知识库', 'Saved to Knowledge Base'));
  });
}
</script>
