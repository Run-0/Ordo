<template>
  <!-- 生成与项目设置：右侧滑出检查器抽屉（不含模型选择，不遮挡左侧画布与预演） -->
  <Teleport to="body">
    <Transition name="vp-drawer-fade">
      <div
        v-if="s.settingsDrawerOpen"
        class="vp-drawer-backdrop"
        aria-hidden="true"
        @click="closeDrawerDiscard"
      />
    </Transition>
    <Transition name="vp-drawer-slide">
      <aside
        v-if="s.settingsDrawerOpen"
        id="video-settings-modal"
        class="vp-settings-drawer"
        role="dialog"
        aria-modal="true"
        aria-label="生成与项目设置"
      >
        <div class="vp-drawer-head">
          <div class="vp-drawer-title-wrap">
            <h3>生成与项目设置</h3>
            <p class="vp-drawer-sub">
              {{ s.activeProject ? '可自由调整多项参数，点击底部「完成」后统一应用' : '设置默认导出规格与自定义画风库' }}
            </p>
          </div>
          <button type="button" class="vp-icon-close vp-drawer-close" aria-label="关闭设置抽屉" @click="closeDrawerDiscard">×</button>
        </div>

        <div v-if="s.jobProgress?.active" class="vp-drawer-progress" role="status" aria-live="polite">
          <div class="vp-drawer-progress-top">
            <span class="vp-drawer-progress-msg">{{ s.jobProgress.message || '后台任务执行中…' }}</span>
            <strong v-if="!s.jobProgress.indeterminate">{{ s.jobProgress.percent }}%</strong>
            <n-button
              size="tiny"
              type="error"
              secondary
              :loading="s.jobProgress.cancelling"
              :disabled="s.jobProgress.cancelling"
              @click="s.stopActiveVideoTask"
            >
              {{ s.jobProgress.cancelling ? '停止中…' : '停止' }}
            </n-button>
          </div>
          <div class="vp-progress-track">
            <div
              class="vp-progress-fill"
              :class="{ indeterminate: s.jobProgress.indeterminate }"
              :style="s.jobProgress.indeterminate ? undefined : { width: `${s.jobProgress.percent}%` }"
            />
          </div>
        </div>

        <div v-if="s.errorMsg" class="vp-modal-inline-error vp-drawer-inline-error" role="alert">
          <span>{{ s.errorMsg }}</span>
          <button type="button" class="vp-icon-close" aria-label="关闭错误提示" @click="s.clearErrorState">×</button>
        </div>

        <div class="vp-drawer-body">
          <!-- 项目内：画风、电影字幕与背景声音（自由草稿态，绝不中途锁死） -->
          <section v-if="s.activeProject" class="vp-drawer-card">
            <div class="vp-drawer-card-title">当前项目音画参数</div>

            <div class="vp-field">
              <div class="vp-field-head">
                <label>视觉风格</label>
                <n-button text size="tiny" type="primary" :disabled="s.busy" @click="openStyleFromDrawer">
                  + 自定义风格
                </n-button>
              </div>
              <VideoRichSelect
                id="video-settings-style-select"
                v-model="draft.styleId"
                :options="richStyleOptions"
                :disabled="s.busy"
                aria-label="项目视觉风格"
                compact
              >
                <template #footer>
                  <button type="button" class="vrs-footer-action" :disabled="s.busy" @click="openStyleFromDrawer">
                    + 自定义视觉风格…
                  </button>
                </template>
              </VideoRichSelect>
            </div>

            <div class="vp-field">
              <label>电影字幕</label>
              <VideoRichSelect
                id="video-settings-subtitle-picker"
                v-model="draft.subtitleStyle"
                :options="richSubtitleOptions"
                :disabled="s.busy"
                aria-label="电影字幕风格"
                compact
              />
            </div>

            <div class="vp-field">
              <label>背景声音</label>
              <VideoRichSelect
                id="video-settings-audio-picker"
                :model-value="draft.audioMode"
                :options="richAudioOptions"
                :disabled="s.busy"
                aria-label="项目背景声音"
                compact
                @update:model-value="onDraftAudioModeChange"
              />
            </div>

            <div class="vp-collapse-panel" :class="{ open: showDrawerAudioExtras }">
              <div class="vp-collapse-inner">
                <div class="vp-drawer-audio-extras">
                  <div v-if="draft.audioMode === 'narrated'" class="vp-field">
                    <label>配音声线（可试听）</label>
                    <VideoRichSelect
                      id="video-settings-voice-select"
                      v-model="draft.voiceId"
                      :options="richVoiceOptions"
                      :disabled="s.busy"
                      :preview-playing-key="s.audioPreviewPlayingKey"
                      :preview-loading-key="s.audioPreviewLoadingKey"
                      aria-label="项目配音声线"
                      compact
                      @preview="s.previewAudioOption"
                    />
                  </div>

                  <div v-if="draft.audioMode === 'beat_sync' || draft.audioMode === 'narrated'" class="vp-field">
                    <label>{{ draft.audioMode === 'narrated' ? '背景配乐（轻柔垫底 · 可试听）' : '配乐曲目（可试听）' }}</label>
                    <VideoRichSelect
                      id="video-settings-bgm-select"
                      v-model="draft.bgmId"
                      :options="richDrawerBgmOptions"
                      :disabled="s.busy"
                      :preview-playing-key="s.audioPreviewPlayingKey"
                      :preview-loading-key="s.audioPreviewLoadingKey"
                      aria-label="项目背景配乐"
                      compact
                      @preview="s.previewAudioOption"
                    />
                  </div>
                </div>
              </div>
            </div>
          </section>

          <!-- 导出帧率规格 -->
          <section class="vp-drawer-card">
            <div class="vp-drawer-card-title">渲染与导出规格</div>
            <div class="vp-drawer-fps-row">
              <div class="vp-drawer-fps-copy">
                <div class="vp-drawer-fps-label">默认导出帧率</div>
                <div class="vp-drawer-fps-hint">60fps 运镜更顺滑，30fps 导出快一倍</div>
              </div>
              <div id="video-settings-fps-picker" v-ios-slide class="vp-fps-seg vp-fps-seg-compact" role="radiogroup" aria-label="默认导出帧率">
                <button
                  type="button"
                  role="radio"
                  :aria-checked="draft.targetFps === 60"
                  class="vp-audio-seg-btn"
                  :class="{ active: draft.targetFps === 60 }"
                  :disabled="s.busy"
                  @click="draft.targetFps = 60"
                >
                  60fps
                </button>
                <button
                  type="button"
                  role="radio"
                  :aria-checked="draft.targetFps === 30"
                  class="vp-audio-seg-btn"
                  :class="{ active: draft.targetFps === 30 }"
                  :disabled="s.busy"
                  @click="draft.targetFps = 30"
                >
                  30fps
                </button>
              </div>
            </div>
          </section>

          <!-- 新建视频态：自定义画风库入口（让设置抽屉实用不空旷） -->
          <section v-if="!s.activeProject" class="vp-drawer-card">
            <div class="vp-drawer-card-head">
              <span class="vp-drawer-card-title">自定义画风库</span>
              <span class="vp-drawer-count">{{ s.customStyles.length }} 套</span>
            </div>
            <p class="vp-drawer-desc">
              用一句话或 Markdown 风格文档编译专属视觉皮肤，所有视频项目均可复用。
            </p>
            <div v-if="s.customStyles.length" class="vp-drawer-style-tags">
              <button
                v-for="st in s.customStyles.slice(0, 6)"
                :key="st.id"
                type="button"
                class="vp-drawer-style-chip vss-clickable-chip"
                @click="s.settingsDrawerOpen = false; s.startEditCustomStyle(st)"
              >
                {{ st.name }}
              </button>
            </div>
            <n-button size="small" secondary block :disabled="s.busy" @click="openStyleFromDrawer">
              管理或新建自定义风格
            </n-button>
          </section>

          <!-- 项目维护（仅进入项目后展示） -->
          <section v-if="s.activeProject" class="vp-drawer-card vp-drawer-card-danger">
            <div class="vp-drawer-card-title">项目维护</div>
            <div class="vp-drawer-ops-row">
              <n-button
                id="video-local-storyboard-btn"
                size="small"
                secondary
                style="flex: 1;"
                :loading="s.busyAction === 'storyboard'"
                :disabled="s.busy"
                @click="s.settingsDrawerOpen = false; s.handleStoryboardAction()"
              >
                {{ wb.l('重新分镜', 'Re-split') }}
              </n-button>
              <n-button
                size="small"
                quaternary
                type="error"
                :disabled="s.busy"
                @click="s.settingsDrawerOpen = false; s.runDeleteActiveProject()"
              >
                删除项目
              </n-button>
            </div>
          </section>
        </div>

        <div class="vp-drawer-foot">
          <span class="vp-drawer-foot-hint" :class="{ 'is-dirty': pendingChangeCount > 0 }">
            {{ pendingChangeCount > 0 ? `有 ${pendingChangeCount} 项修改，点击「完成」开始应用` : '调整完后点击「完成」统一生效' }}
          </span>
          <div class="vp-drawer-foot-actions">
            <n-button v-if="pendingChangeCount > 0" size="small" quaternary @click="closeDrawerDiscard">
              取消
            </n-button>
            <n-button
              id="video-settings-apply-btn"
              size="small"
              type="primary"
              :disabled="s.busy && pendingChangeCount > 0"
              @click="applyDrawerAndClose"
            >
              {{ pendingChangeCount > 0 ? '完成并应用' : '完成' }}
            </n-button>
          </div>
        </div>
      </aside>
    </Transition>
  </Teleport>

  <!-- AI 看图精修弹窗（看图审片模型仅在此按需选用） -->
  <n-modal :show="s.vlmRefineModalOpen" :mask-closable="true" :close-on-esc="true" @update:show="v => { s.vlmRefineModalOpen = v; }">
    <div id="video-vlm-refine-modal" class="vp-modal-card vp-vlm-modal" role="dialog" aria-modal="true" aria-labelledby="video-vlm-refine-title">
      <div class="vp-modal-head">
        <h3 id="video-vlm-refine-title">AI 看图精修{{ s.activeScene ? ` · 第 ${s.activeScene.sceneOrder} 段` : '' }}</h3>
        <button type="button" class="vp-icon-close" aria-label="关闭看图精修弹窗" @click="s.vlmRefineModalOpen = false">×</button>
      </div>
      <div class="vp-modal-body">
        <div v-if="s.selectedCueItems.length" class="vp-selected-chips-bar">
          <span class="vp-chips-label">已锁 {{ s.selectedCueItems.length }} 句</span>
          <div class="vp-chips-list">
            <span v-for="item in s.selectedCueItems" :key="item.idx" class="vp-range-chip">
              <span>{{ item.displayRange }}</span>
            </span>
          </div>
        </div>
        <div v-if="s.activeScene?.blindContactSheetUrl || s.activeScene?.contactSheetUrl" class="vp-vlm-sheet-preview">
          <img
            :src="s.activeScene.blindContactSheetUrl || s.activeScene.contactSheetUrl"
            alt="当前段落 6 帧审片抽查图"
          />
        </div>
        <div class="vp-field">
          <label>看图模型</label>
          <n-select
            id="video-vlm-modal-selector"
            v-model:value="s.selectedVlmKey"
            size="small"
            :options="s.vlmSelectOptions"
            :consistent-menu-width="false"
            :disabled="s.busy"
            placeholder="选择支持看图的模型"
          />
        </div>
        <div class="vp-field">
          <label>修改重点（可选）</label>
          <n-input
            id="video-vlm-focus-input"
            v-model:value="s.vlmRefineFocusInput"
            type="textarea"
            :autosize="{ minRows: 2, maxRows: 4 }"
            size="small"
            :disabled="s.busy"
            placeholder="告诉 AI 重点调整哪里，留空则自动诊断"
          />
        </div>
        <div class="vp-vlm-modal-footer">
          <n-button size="small" quaternary @click="s.vlmRefineModalOpen = false">取消</n-button>
          <n-button
            id="video-vlm-start-btn"
            size="small"
            type="primary"
            :loading="s.busyAction === 'vlm_refine'"
            :disabled="s.busy || !s.selectedVlmKey"
            @click="s.submitVlmRefineFromModal"
          >
            开始精修
          </n-button>
        </div>
      </div>
    </div>
  </n-modal>

  <!-- 自定义视觉风格工坊弹窗 -->
  <VideoStyleStudioModal :s="s" />
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, watch } from 'vue';
import { NButton, NInput, NModal, NSelect } from 'naive-ui';
import VideoRichSelect from './VideoRichSelect.vue';
import VideoStyleStudioModal from './VideoStyleStudioModal.vue';
import { SUBTITLE_STYLE_META, buildGroupedRichStyleOptions } from '../../composables/video/videoStudioConstants.js';
import { BUILTIN_BGM_ID_SET, buildGroupedRichBgmOptions, buildGroupedRichVoiceOptions, normalizeFrontendVoiceId } from '../../composables/video/useVideoAudioPreview.js';

const props = defineProps({
  wb: { type: Object, required: true },
  s: { type: Object, required: true },
});

const draft = reactive({
  styleId: '',
  subtitleStyle: 'cinematic_serif',
  audioMode: 'cinema_sfx',
  voiceId: 'zh-CN-XiaoxiaoNeural',
  bgmId: '',
  targetFps: 60,
});

function isKnownDrawerBgm(id) {
  if (!id) return false;
  return BUILTIN_BGM_ID_SET.has(id) || (props.s.bgmTracks || []).some((b) => b.id === id);
}

function syncDraftFromProject() {
  const proj = props.s.activeProject;
  draft.styleId = proj?.styleId || '';
  draft.subtitleStyle = props.s.activeSubtitleStyle || 'cinematic_serif';
  draft.audioMode = proj?.audioMode || 'cinema_sfx';
  draft.voiceId = normalizeFrontendVoiceId(proj?.voiceId);
  const rawBgm = proj?.bgmId || '';
  if (draft.audioMode === 'beat_sync') {
    draft.bgmId = isKnownDrawerBgm(rawBgm) ? rawBgm : (props.s.bgmSelectOptions?.[0]?.value || 'pulse-minimal-120');
  } else if (draft.audioMode === 'narrated') {
    draft.bgmId = isKnownDrawerBgm(rawBgm) ? rawBgm : '';
  } else {
    draft.bgmId = '';
  }
  draft.targetFps = props.s.exportFps === 30 ? 30 : 60;
}

watch(
  () => props.s.settingsDrawerOpen,
  (isOpen) => {
    if (isOpen) {
      syncDraftFromProject();
    } else {
      props.s.stopAudioPreview?.();
    }
  },
  { immediate: true },
);

watch(
  () => props.s.activeProject?.id,
  () => {
    if (props.s.settingsDrawerOpen) syncDraftFromProject();
  },
);

function onDraftAudioModeChange(nextMode) {
  const prevMode = draft.audioMode;
  draft.audioMode = nextMode;
  if (nextMode === 'beat_sync') {
    if (!isKnownDrawerBgm(draft.bgmId)) {
      draft.bgmId = props.s.bgmSelectOptions?.[0]?.value || 'pulse-minimal-120';
    }
  } else if (nextMode === 'narrated') {
    if (prevMode === 'beat_sync' || !isKnownDrawerBgm(draft.bgmId)) {
      draft.bgmId = '';
    }
  } else {
    draft.bgmId = '';
  }
}

const pendingChangeCount = computed(() => {
  const proj = props.s.activeProject;
  if (!proj) {
    return draft.targetFps !== (props.s.exportFps === 30 ? 30 : 60) ? 1 : 0;
  }
  let count = 0;
  if ((draft.styleId || '') !== (proj.styleId || '')) count += 1;
  if ((draft.subtitleStyle || 'cinematic_serif') !== (props.s.activeSubtitleStyle || 'cinematic_serif')) count += 1;
  const savedAudio = proj.audioMode || 'cinema_sfx';
  if (draft.audioMode !== savedAudio) count += 1;
  if (draft.audioMode === 'narrated' && draft.voiceId !== normalizeFrontendVoiceId(proj.voiceId)) {
    count += 1;
  }
  const savedBgm = savedAudio === 'beat_sync'
    ? (proj.bgmId || (props.s.bgmSelectOptions?.[0]?.value || 'pulse-minimal-120'))
    : (savedAudio === 'narrated' ? (proj.bgmId || '') : '');
  const nextBgm = draft.audioMode === 'beat_sync' || draft.audioMode === 'narrated' ? (draft.bgmId || '') : '';
  if (nextBgm !== savedBgm) count += 1;
  if (draft.targetFps !== (props.s.exportFps === 30 ? 30 : 60)) count += 1;
  return count;
});

function closeDrawerDiscard() {
  props.s.stopAudioPreview?.();
  props.s.settingsDrawerOpen = false;
}

function applyDrawerAndClose() {
  props.s.stopAudioPreview?.();
  const payload = {
    styleId: draft.styleId || '',
    subtitleStyle: draft.subtitleStyle || 'cinematic_serif',
    audioMode: draft.audioMode || 'cinema_sfx',
    voiceId: draft.voiceId || 'zh-CN-XiaoxiaoNeural',
    bgmId: (draft.audioMode === 'beat_sync' || draft.audioMode === 'narrated') ? (draft.bgmId || '') : '',
    targetFps: draft.targetFps === 30 ? 30 : 60,
  };
  const hasChanges = pendingChangeCount.value > 0;
  props.s.settingsDrawerOpen = false;
  if (!hasChanges) return;
  if (!props.s.activeProject) {
    props.s.exportFps = payload.targetFps;
    props.wb.notify?.({ type: 'success', title: `默认导出帧率已切换为 ${payload.targetFps}fps` });
    return;
  }
  void props.s.runApplyProjectSettings(payload);
}

const AUDIO_META = {
  narrated: { glyph: 'mic', hint: '自然声线 + 词级对齐' },
  cinema_sfx: { glyph: 'spark', hint: '镜头切换与动作音效' },
  beat_sync: { glyph: 'music', hint: '卡点节奏配乐' },
  silent: { glyph: 'mute', hint: '方便自行后期配音' },
};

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

const richDrawerBgmOptions = computed(() =>
  buildGroupedRichBgmOptions(props.s.bgmTracks || [], {
    includeNone: draft.audioMode === 'narrated',
  }),
);

const showDrawerAudioExtras = computed(() => {
  const mode = draft.audioMode;
  return mode === 'narrated' || mode === 'beat_sync';
});

function openStyleFromDrawer() {
  props.s.settingsDrawerOpen = false;
  props.s.openStyleModal();
}

let drawerEscBlocked = false;

function isDrawerOverlayVisible(el) {
  const st = window.getComputedStyle(el);
  if (st.display === 'none' || st.visibility === 'hidden' || parseFloat(st.opacity) <= 0.05) return false;
  return el.getBoundingClientRect().height > 0;
}

function hasDrawerInnerOverlay() {
  const sels = ['.vrs-root.is-open', '.vrs-menu.is-open', '.n-base-select-menu', '.n-dropdown-menu', '.n-modal-body-wrapper .n-modal'];
  return sels.some((sel) => Array.from(document.querySelectorAll(sel)).some(isDrawerOverlayVisible));
}

function onDrawerEscCapture(event) {
  if (event.key === 'Escape' && props.s.settingsDrawerOpen) {
    drawerEscBlocked = hasDrawerInnerOverlay();
  }
}

function onDrawerEsc(event) {
  if (event.key !== 'Escape' || !props.s.settingsDrawerOpen) return;
  const blocked = drawerEscBlocked;
  drawerEscBlocked = false;
  if (blocked || event.defaultPrevented || hasDrawerInnerOverlay()) {
    const menuSels = ['.n-base-select-menu', '.n-dropdown-menu'];
    if (menuSels.some((s) => Array.from(document.querySelectorAll(s)).some(isDrawerOverlayVisible))) {
      window.setTimeout(() => {
        if (menuSels.some((s) => Array.from(document.querySelectorAll(s)).some(isDrawerOverlayVisible))) {
          document.body.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true, composed: true }));
          document.body.dispatchEvent(new MouseEvent('mouseup', { bubbles: true, cancelable: true, composed: true }));
        }
      }, 0);
    }
    return;
  }
  closeDrawerDiscard();
}

onMounted(() => {
  window.addEventListener('keydown', onDrawerEscCapture, true);
  window.addEventListener('keydown', onDrawerEsc);
});

onBeforeUnmount(() => {
  window.removeEventListener('keydown', onDrawerEscCapture, true);
  window.removeEventListener('keydown', onDrawerEsc);
});
</script>
