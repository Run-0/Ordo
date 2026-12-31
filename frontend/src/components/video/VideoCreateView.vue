<template>
  <div class="vp-create-wrap">
    <div class="vp-create-card ios-card">
      <div class="vp-create-head">
        <div class="vp-create-title-row">
          <h2 class="vp-create-title">{{ wb.l('新建视频', 'New Video') }}</h2>
        </div>
        <div class="vp-create-head-actions">
          <n-select
            v-if="s.articleOptions.length"
            :value="s.importItemId"
            size="small"
            clearable
            class="vp-select-article"
            :options="s.articleOptions"
            :placeholder="wb.l('从已有文章带入', 'Import from article')"
            @update:value="s.onImportArticle"
          />
          <div
            class="vp-kb-switch"
            :class="{ disabled: s.busy }"
            @click="onToggleKnowledgeBase"
          >
            <n-switch id="video-kb-toggle" v-model:value="s.useKnowledgeBase" size="small" :disabled="s.busy" />
            <span>{{ wb.l('关联知识库', 'Use KB') }}</span>
            <span v-if="s.useKnowledgeBase" class="vp-kb-count" :class="{ empty: s.knowledgeSourceCount === 0 }">
              {{ s.knowledgeSourceCount === 0 ? '资料库为空' : `${s.knowledgeSourceCount} 篇` }}
            </span>
          </div>
        </div>
      </div>

      <div class="vp-create-grid">
        <!-- 左：选题、画面画法与参考素材 -->
        <div class="vp-col-main">
          <div class="vp-field">
            <label for="video-topic-input">视频选题</label>
            <n-input
              v-model:value="s.createForm.topic"
              :input-props="{ id: 'video-topic-input', maxlength: 200 }"
              placeholder="输入想讲的主题或观点"
              :disabled="s.busy"
            />
          </div>

          <div class="vp-field">
            <label>画面比例</label>
            <div id="video-aspect-ratio-chips" class="vp-chip-row" role="radiogroup" aria-label="画面比例">
              <button
                v-for="opt in s.aspectRatioOptions"
                :key="opt.value"
                type="button"
                role="radio"
                :aria-checked="s.createForm.aspectRatio === opt.value"
                class="vp-dir-chip"
                :class="{ active: s.createForm.aspectRatio === opt.value }"
                :disabled="s.busy"
                @click="s.createForm.aspectRatio = opt.value"
              >
                {{ opt.label }}
              </button>
            </div>
          </div>

          <div class="vp-field">
            <label>画面画法</label>
            <div id="video-visual-mode-chips" class="vp-chip-row" role="radiogroup" aria-label="画面画法">
              <button
                v-for="opt in s.visualModeOptions"
                :key="opt.value"
                type="button"
                role="radio"
                :aria-checked="s.createForm.visualMode === opt.value"
                class="vp-dir-chip"
                :class="{ active: s.createForm.visualMode === opt.value }"
                :disabled="s.busy"
                @click="s.createForm.visualMode = opt.value"
              >
                {{ opt.label }}
              </button>
            </div>
            <n-input
              v-model:value="s.createForm.directionNote"
              :input-props="{ id: 'video-direction-input', maxlength: 240 }"
              size="small"
              clearable
              placeholder="补充画面或讲法要求（选填）"
              :disabled="s.busy"
            />
          </div>

          <div class="vp-field">
            <label>目标时长</label>
            <div id="video-duration-chips" class="vp-chip-row" role="radiogroup" aria-label="目标时长">
              <button
                v-for="opt in s.targetDurationOptions"
                :key="opt.value"
                type="button"
                role="radio"
                :aria-checked="s.createForm.targetDurationSec === opt.value"
                class="vp-dir-chip"
                :class="{ active: s.createForm.targetDurationSec === opt.value }"
                :disabled="s.busy"
                @click="s.createForm.targetDurationSec = opt.value"
              >
                {{ opt.label }}
              </button>
            </div>
          </div>

          <div class="vp-field vp-field-grow">
            <label>参考素材（选填）</label>
            <n-input
              v-model:value="s.createForm.referenceText"
              type="textarea"
              :autosize="{ minRows: 6, maxRows: 11 }"
              placeholder="粘贴提纲、正文或数据"
              :disabled="s.busy"
            />
          </div>
        </div>

        <!-- 右：可视化风格卡与合并后的背景声音 -->
        <div class="vp-col-side">
          <div class="vp-field">
            <div class="vp-field-head">
              <label>视觉风格</label>
              <n-button id="video-open-style-modal-btn" text size="tiny" type="primary" :disabled="s.busy" @click="s.openStyleModal">
                + 自定义风格
              </n-button>
            </div>
            <div id="video-style-grid" class="vp-style-grid" role="radiogroup" aria-label="视觉风格">
              <button
                type="button"
                role="radio"
                :aria-checked="!s.createForm.styleId"
                class="vp-style-card"
                :class="{ active: !s.createForm.styleId }"
                :disabled="s.busy"
                @click="s.createForm.styleId = ''"
              >
                <span class="vp-style-swatch vp-style-swatch-auto" aria-hidden="true">
                  <span class="vp-swatch-auto-dot" />
                </span>
                <span class="vp-style-name">AI 自动匹配</span>
              </button>
              <button
                v-for="st in s.styles"
                :key="st.id"
                type="button"
                role="radio"
                :aria-checked="s.createForm.styleId === st.id"
                class="vp-style-card"
                :class="{ active: s.createForm.styleId === st.id }"
                :title="st.name"
                :disabled="s.busy"
                @click="s.createForm.styleId = st.id"
              >
                <span class="vp-style-swatch" :style="s.getStyleSwatchBg(st)" aria-hidden="true">
                  <span class="vp-swatch-card" :style="s.getStyleSwatchCard(st)">
                    <span class="vp-swatch-line" :style="s.getStyleSwatchInk(st)" />
                    <span class="vp-swatch-bar" :style="s.getStyleSwatchAccent(st)" />
                  </span>
                </span>
                <span class="vp-style-name">{{ st.name }}</span>
              </button>
            </div>
          </div>

          <div class="vp-field">
            <label>电影字幕</label>
            <div id="video-subtitle-style-picker" class="vp-audio-seg" role="radiogroup" aria-label="电影字幕样式">
              <button
                v-for="opt in s.subtitleStyleOptions"
                :key="opt.value"
                type="button"
                role="radio"
                :aria-checked="s.createForm.subtitleStyle === opt.value"
                class="vp-audio-seg-btn"
                :class="{ active: s.createForm.subtitleStyle === opt.value }"
                :disabled="s.busy"
                @click="s.createForm.subtitleStyle = opt.value"
              >
                {{ opt.label }}
              </button>
            </div>
          </div>

          <div class="vp-field">
            <label>背景声音</label>
            <div id="video-audio-mode-picker" class="vp-audio-seg" role="radiogroup" aria-label="背景声音">
              <button
                v-for="opt in s.audioModeOptions"
                :key="opt.value"
                type="button"
                role="radio"
                :aria-checked="s.createForm.audioMode === opt.value"
                class="vp-audio-seg-btn"
                :class="{ active: s.createForm.audioMode === opt.value }"
                :disabled="s.busy"
                @click="s.onAudioModeChange(opt.value)"
              >
                {{ opt.label }}
              </button>
            </div>
          </div>

          <div v-if="s.createForm.audioMode === 'narrated'" class="vp-field">
            <label>配音声线（免费本地对齐）</label>
            <n-select
              id="video-voice-select"
              v-model:value="s.createForm.voiceId"
              :options="s.voicePresetOptions"
              :disabled="s.busy"
            />
          </div>

          <div v-if="s.createForm.audioMode === 'beat_sync' || s.createForm.audioMode === 'narrated'" class="vp-field">
            <div class="vp-field-head">
              <label>{{ s.createForm.audioMode === 'narrated' ? '背景配乐（轻柔垫底）' : '选择配乐' }}</label>
              <div class="vp-field-ops">
                <n-button
                  v-if="s.createForm.bgmId && !s.createForm.bgmId.startsWith('pulse-') && !s.createForm.bgmId.startsWith('data-') && !s.createForm.bgmId.startsWith('warm-')"
                  text
                  size="tiny"
                  type="error"
                  :disabled="s.busy"
                  @click="s.runDeleteBgm(s.createForm.bgmId)"
                >
                  删除
                </n-button>
                <n-button
                  id="video-upload-bgm-btn"
                  text
                  size="tiny"
                  type="primary"
                  :loading="s.busyAction === 'upload_bgm'"
                  :disabled="s.busy"
                  @click="s.triggerBgmUpload"
                >
                  + 上传 MP3
                </n-button>
              </div>
            </div>
            <n-select
              id="video-bgm-select"
              v-model:value="s.createForm.bgmId"
              :options="s.createForm.audioMode === 'narrated' ? s.narratedBgmSelectOptions : s.bgmSelectOptions"
              :disabled="s.busy"
              @update:value="s.onBgmChange"
            />
          </div>

          <div class="vp-side-foot">
            <n-button
              id="video-start-create-btn"
              type="primary"
              block
              :loading="s.busyAction === 'concepts'"
              :disabled="!s.canCreateProject || s.busy"
              @click="s.createAndFindConcepts"
            >
              规划分镜结构
            </n-button>
            <n-button
              id="video-quick-storyboard-btn"
              size="small"
              quaternary
              block
              :loading="s.busyAction === 'storyboard'"
              :disabled="!s.canCreateProject || s.busy"
              @click="s.createAndGenerateStoryboard"
            >
              跳过规划，直接出分镜
            </n-button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { NButton, NInput, NSelect, NSwitch } from 'naive-ui';

const props = defineProps({
  wb: { type: Object, required: true },
  s: { type: Object, required: true },
});

function onToggleKnowledgeBase(event) {
  if (props.s.busy) return;
  if (event?.target?.closest?.('.n-switch')) return;
  props.s.useKnowledgeBase = !props.s.useKnowledgeBase;
}
</script>
