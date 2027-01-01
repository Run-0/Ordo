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

      <!-- 方案 C：左列专注选题与素材，右列 2×3 整齐下拉参数 + 生成入口 -->
      <div class="vp-create-grid vp-create-grid-v2">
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
            <label for="video-direction-input">补充画面或讲法要求（选填）</label>
            <n-input
              v-model:value="s.createForm.directionNote"
              :input-props="{ id: 'video-direction-input', maxlength: 240 }"
              clearable
              placeholder="例如：多用俯视动态演示、节奏紧凑、开头直击痛点"
              :disabled="s.busy"
            />
          </div>

          <div class="vp-field vp-field-grow">
            <label>参考素材（选填）</label>
            <n-input
              v-model:value="s.createForm.referenceText"
              type="textarea"
              :autosize="{ minRows: 7, maxRows: 12 }"
              placeholder="粘贴提纲、正文或数据"
              :disabled="s.busy"
            />
          </div>
        </div>

        <div class="vp-col-side vp-col-side-v2">
          <div class="vp-param-grid">
            <div class="vp-field">
              <label>画面比例</label>
              <VideoRichSelect
                id="video-aspect-ratio-chips"
                v-model="s.createForm.aspectRatio"
                :options="richAspectOptions"
                :disabled="s.busy"
                aria-label="画面比例"
              />
            </div>

            <div class="vp-field">
              <label>目标时长</label>
              <VideoRichSelect
                id="video-duration-chips"
                v-model="s.createForm.targetDurationSec"
                :options="richDurationOptions"
                :disabled="s.busy"
                aria-label="目标时长"
              />
            </div>

            <div class="vp-field vp-field-span2">
              <div class="vp-field-head">
                <label>视觉风格</label>
                <n-button id="video-open-style-modal-btn" text size="tiny" type="primary" :disabled="s.busy" @click="s.openStyleModal">
                  + 自定义
                </n-button>
              </div>
              <VideoRichSelect
                id="video-style-grid"
                v-model="s.createForm.styleId"
                :options="richStyleOptions"
                :disabled="s.busy"
                aria-label="视觉风格"
              >
                <template #footer>
                  <button
                    type="button"
                    class="vrs-footer-action"
                    :disabled="s.busy"
                    @click="s.openStyleModal"
                  >
                    + 自定义视觉风格…
                  </button>
                </template>
              </VideoRichSelect>
            </div>

            <div class="vp-field">
              <label>电影字幕</label>
              <VideoRichSelect
                id="video-subtitle-style-picker"
                v-model="s.createForm.subtitleStyle"
                :options="richSubtitleOptions"
                :disabled="s.busy"
                aria-label="电影字幕样式"
              />
            </div>

            <div class="vp-field">
              <label>背景声音</label>
              <VideoRichSelect
                id="video-audio-mode-picker"
                :model-value="s.createForm.audioMode"
                :options="richAudioOptions"
                :disabled="s.busy"
                aria-label="背景声音"
                @update:model-value="s.onAudioModeChange"
              />
            </div>
          </div>

          <!-- 条件展开：配音声线与背景配乐（平滑高度过渡） -->
          <div class="vp-collapse-panel" :class="{ open: showVoiceOrBgm }">
            <div class="vp-collapse-inner">
              <div class="vp-audio-extra-box">
                <div v-if="s.createForm.audioMode === 'narrated'" class="vp-field">
                  <label>配音声线（免费本地对齐 · 可试听）</label>
                  <VideoRichSelect
                    id="video-voice-select"
                    v-model="s.createForm.voiceId"
                    :options="richVoiceOptions"
                    :disabled="s.busy"
                    :preview-playing-key="s.audioPreviewPlayingKey"
                    :preview-loading-key="s.audioPreviewLoadingKey"
                    aria-label="配音声线"
                    compact
                    @preview="s.previewAudioOption"
                  />
                </div>

                <div v-if="s.createForm.audioMode === 'beat_sync' || s.createForm.audioMode === 'narrated'" class="vp-field">
                  <div class="vp-field-head">
                    <label>{{ s.createForm.audioMode === 'narrated' ? '背景配乐（轻柔垫底 · 可试听）' : '选择配乐（可试听）' }}</label>
                    <div class="vp-field-ops">
                      <n-button
                        v-if="canDeleteSelectedBgm"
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
                  <VideoRichSelect
                    id="video-bgm-select"
                    v-model="s.createForm.bgmId"
                    :options="richBgmOptions"
                    :disabled="s.busy"
                    :preview-playing-key="s.audioPreviewPlayingKey"
                    :preview-loading-key="s.audioPreviewLoadingKey"
                    aria-label="背景配乐"
                    compact
                    @update:model-value="s.onBgmChange"
                    @preview="s.previewAudioOption"
                  />
                </div>
              </div>
            </div>
          </div>

          <div class="vp-side-foot vp-side-foot-v2">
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
import { computed } from 'vue';
import { NButton, NInput, NSelect, NSwitch } from 'naive-ui';
import VideoRichSelect from './VideoRichSelect.vue';
import { SUBTITLE_STYLE_META, buildGroupedRichStyleOptions } from '../../composables/video/videoStudioConstants.js';
import { BUILTIN_BGM_ID_SET, buildGroupedRichBgmOptions, buildGroupedRichVoiceOptions } from '../../composables/video/useVideoAudioPreview.js';

const props = defineProps({
  wb: { type: Object, required: true },
  s: { type: Object, required: true },
});

const ASPECT_HINTS = {
  '16:9': { label: '16:9 横屏', hint: 'B站 / 深度长视频', ratioIcon: 'landscape' },
  '9:16': { label: '9:16 竖屏', hint: '抖音 / 小红书', ratioIcon: 'portrait' },
};

const DURATION_HINTS = {
  0: '按素材体量自动规划',
  30: '短平快爆点',
  60: '标准知识短视频',
  120: '完整案例拆解',
  180: '深度专题讲解',
};

const AUDIO_META = {
  narrated: { glyph: 'mic', hint: '自然声线 + 词级对齐' },
  cinema_sfx: { glyph: 'spark', hint: '镜头切换与动作音效' },
  beat_sync: { glyph: 'music', hint: '卡点节奏配乐' },
  silent: { glyph: 'mute', hint: '方便自行后期配音' },
};

const richAspectOptions = computed(() =>
  (props.s.aspectRatioOptions || []).map((opt) => ({
    value: opt.value,
    label: ASPECT_HINTS[opt.value]?.label || opt.label,
    hint: ASPECT_HINTS[opt.value]?.hint || '',
    ratioIcon: ASPECT_HINTS[opt.value]?.ratioIcon || 'landscape',
  })),
);

const richDurationOptions = computed(() =>
  (props.s.targetDurationOptions || []).map((opt) => ({
    value: opt.value,
    label: opt.label,
    hint: DURATION_HINTS[opt.value] || '',
    glyph: 'clock',
  })),
);

const richStyleOptions = computed(() =>
  buildGroupedRichStyleOptions(
    props.s.styles || [],
    props.s.getStyleSwatchBg,
    props.s.getStyleSwatchAccent,
  ),
);

const richSubtitleOptions = computed(() =>
  (props.s.subtitleStyleOptions || []).map((opt) => ({
    value: opt.value,
    label: opt.label,
    hint: SUBTITLE_STYLE_META[opt.value]?.hint || '',
    badge: SUBTITLE_STYLE_META[opt.value]?.badge || 'Aa',
    badgeClass: SUBTITLE_STYLE_META[opt.value]?.badgeClass || '',
  })),
);

const richAudioOptions = computed(() =>
  (props.s.audioModeOptions || []).map((opt) => ({
    value: opt.value,
    label: opt.label,
    hint: AUDIO_META[opt.value]?.hint || '',
    glyph: AUDIO_META[opt.value]?.glyph || 'spark',
  })),
);

const richVoiceOptions = computed(() =>
  buildGroupedRichVoiceOptions(props.s.voicePresetOptions || []),
);

const richBgmOptions = computed(() =>
  buildGroupedRichBgmOptions(props.s.bgmTracks || [], {
    includeNone: props.s.createForm.audioMode === 'narrated',
  }),
);

const showVoiceOrBgm = computed(() =>
  props.s.createForm.audioMode === 'narrated' || props.s.createForm.audioMode === 'beat_sync',
);

const canDeleteSelectedBgm = computed(() => {
  const id = String(props.s.createForm.bgmId || '');
  return Boolean(id) && !BUILTIN_BGM_ID_SET.has(id);
});

function onToggleKnowledgeBase(event) {
  if (props.s.busy) return;
  if (event?.target?.closest?.('.n-switch')) return;
  props.s.useKnowledgeBase = !props.s.useKnowledgeBase;
}
</script>
