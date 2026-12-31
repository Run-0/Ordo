<template>
  <!-- 生成与项目设置弹窗（n-modal 内层根元素不加 v-if） -->
  <n-modal :show="s.settingsDrawerOpen" :mask-closable="true" :close-on-esc="true" @update:show="v => { s.settingsDrawerOpen = v; }">
    <div id="video-settings-modal" class="vp-modal-card vp-settings-modal">
      <div class="vp-modal-head">
        <h3>生成与项目设置</h3>
        <button type="button" class="vp-icon-close" aria-label="关闭设置弹窗" @click="s.settingsDrawerOpen = false">×</button>
      </div>
      <div v-if="s.errorMsg" class="vp-modal-inline-error" role="alert">
        <span>{{ s.errorMsg }}</span>
        <button type="button" class="vp-icon-close" aria-label="关闭错误提示" @click="s.clearErrorState">×</button>
      </div>
      <div class="vp-settings-grid single-col">
        <div class="vp-settings-col">
          <div class="vp-field">
            <label>主生成模型</label>
            <ModelSelector id="video-model-selector" :wb="wb" />
          </div>

          <div class="vp-field">
            <label>看图审片模型（可选）</label>
            <n-select
              id="video-vlm-selector"
              v-model:value="s.selectedVlmKey"
              size="small"
              :options="s.vlmSelectOptions"
              :consistent-menu-width="false"
              :disabled="s.busy"
              placeholder="关闭"
            />
          </div>

          <div v-if="s.activeProject" class="vp-field">
            <div class="vp-field-head">
              <label>视觉风格</label>
              <n-button text size="tiny" type="primary" :disabled="s.busy" @click="s.settingsDrawerOpen = false; s.openStyleModal()">
                + 自定义风格
              </n-button>
            </div>
            <n-select
              :value="s.activeProject.styleId || ''"
              size="small"
              :options="s.styleSelectOptions"
              :disabled="s.busy"
              @update:value="s.runSwitchProjectStyle"
            />
          </div>

          <div v-if="s.activeProject" class="vp-field">
            <label>电影字幕风格</label>
            <div id="video-settings-subtitle-picker" class="vp-audio-seg" role="radiogroup" aria-label="电影字幕风格">
              <button
                v-for="opt in s.subtitleStyleOptions"
                :key="opt.value"
                type="button"
                role="radio"
                :aria-checked="s.activeSubtitleStyle === opt.value"
                class="vp-audio-seg-btn"
                :class="{ active: s.activeSubtitleStyle === opt.value }"
                :disabled="s.busy"
                @click="s.runUpdateProjectSettings({ subtitleStyle: opt.value })"
              >
                {{ opt.label }}
              </button>
            </div>
          </div>

          <div v-if="s.activeProject" class="vp-field">
            <label>背景声音</label>
            <div id="video-settings-audio-picker" class="vp-audio-seg" role="radiogroup" aria-label="项目背景声音">
              <button
                v-for="opt in s.audioModeOptions"
                :key="opt.value"
                type="button"
                role="radio"
                :aria-checked="(s.activeProject.audioMode || 'cinema_sfx') === opt.value"
                class="vp-audio-seg-btn"
                :class="{ active: (s.activeProject.audioMode || 'cinema_sfx') === opt.value }"
                :disabled="s.busy"
                @click="s.runUpdateProjectSettings({ audioMode: opt.value })"
              >
                {{ opt.label }}
              </button>
            </div>
          </div>

          <div v-if="s.activeProject && s.activeProject.audioMode === 'narrated'" class="vp-field">
            <label>配音声线</label>
            <n-select
              id="video-settings-voice-select"
              :value="s.activeProject.voiceId || 'zh-CN-XiaoxiaoNeural'"
              size="small"
              :options="s.voicePresetOptions"
              :disabled="s.busy"
              @update:value="val => s.runUpdateProjectSettings({ audioMode: 'narrated', voiceId: val })"
            />
          </div>

          <div v-if="s.activeProject && (s.activeProject.audioMode === 'beat_sync' || s.activeProject.audioMode === 'narrated')" class="vp-field">
            <label>{{ s.activeProject.audioMode === 'narrated' ? '背景配乐（轻柔垫底）' : '配乐曲目' }}</label>
            <n-select
              id="video-settings-bgm-select"
              :value="s.activeProject.audioMode === 'narrated' ? (s.activeProject.bgmId || '') : (s.activeProject.bgmId || (s.bgmSelectOptions[0]?.value || ''))"
              size="small"
              :options="s.activeProject.audioMode === 'narrated' ? s.narratedBgmSelectOptions : s.bgmSelectOptions"
              :disabled="s.busy"
              @update:value="val => s.runUpdateProjectSettings({ audioMode: s.activeProject.audioMode, bgmId: val })"
            />
          </div>

          <div class="vp-field">
            <label>默认导出帧率</label>
            <div id="video-settings-fps-picker" class="vp-fps-seg" role="radiogroup" aria-label="默认导出帧率">
              <button
                type="button"
                role="radio"
                :aria-checked="s.exportFps === 60"
                class="vp-audio-seg-btn"
                :class="{ active: s.exportFps === 60 }"
                :disabled="s.busy"
                @click="s.runUpdateProjectSettings({ targetFps: 60 })"
              >
                60fps（流畅）
              </button>
              <button
                type="button"
                role="radio"
                :aria-checked="s.exportFps === 30"
                class="vp-audio-seg-btn"
                :class="{ active: s.exportFps === 30 }"
                :disabled="s.busy"
                @click="s.runUpdateProjectSettings({ targetFps: 30 })"
              >
                30fps（更快导出）
              </button>
            </div>
          </div>

          <template v-if="s.activeProject">
            <hr class="vp-divider" />
            <div class="vp-field">
              <label>项目维护</label>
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
            </div>
          </template>
        </div>
      </div>
    </div>
  </n-modal>

  <!-- AI 看图精修弹窗（n-modal 内层根元素不加 v-if） -->
  <n-modal :show="s.vlmRefineModalOpen" :mask-closable="true" :close-on-esc="true" @update:show="v => { s.vlmRefineModalOpen = v; }">
    <div id="video-vlm-refine-modal" class="vp-modal-card vp-vlm-modal">
      <div class="vp-modal-head">
        <h3>AI 看图精修{{ s.activeScene ? ` · 第 ${s.activeScene.sceneOrder} 段` : '' }}</h3>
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

  <!-- 自定义风格弹窗（n-modal 内层根元素不加 v-if） -->
  <n-modal :show="s.styleModalOpen" :mask-closable="true" :close-on-esc="true" @update:show="v => { s.styleModalOpen = v; s.clearErrorState(); }">
    <div class="vp-modal-card">
      <div class="vp-modal-head">
        <h3>自定义风格</h3>
        <div class="vp-modal-head-ops">
          <n-button size="tiny" secondary :disabled="s.busy" @click="s.triggerStyleFileUpload">导入文档</n-button>
          <button type="button" class="vp-icon-close" @click="s.styleModalOpen = false">×</button>
        </div>
      </div>

      <div v-if="s.errorMsg" class="vp-modal-inline-error" role="alert">
        <span>{{ s.errorMsg }}</span>
        <button type="button" class="vp-icon-close" aria-label="关闭错误提示" @click="s.clearErrorState">×</button>
      </div>

      <div class="vp-modal-body">
        <div class="vp-field">
          <label>风格名称</label>
          <n-input v-model:value="s.styleImportForm.name" maxlength="40" placeholder="如：任天堂清新红白风" />
        </div>
        <div class="vp-field">
          <label>画风描述</label>
          <n-input
            v-model:value="s.styleImportForm.rawInput"
            type="textarea"
            :autosize="{ minRows: 4, maxRows: 8 }"
            maxlength="12000"
            placeholder="用一句话描述想要的配色、字体或氛围（也可点右上角导入风格文档）"
          />
        </div>

        <div class="vp-btn-row">
          <n-button
            type="primary"
            size="small"
            :loading="s.busyAction === 'compile_style'"
            :disabled="s.busy || !s.styleImportForm.rawInput.trim()"
            @click="s.runImportStyle"
          >
            生成风格
          </n-button>
          <n-button
            v-if="s.importedStyle"
            size="small"
            secondary
            :loading="s.busyAction === 'preview_style'"
            :disabled="s.busy"
            @click="s.runPreviewImportedStyle"
          >
            预览 5 秒
          </n-button>
          <n-button v-if="s.importedStyle" size="small" type="primary" ghost @click="s.useImportedStyle">
            选用
          </n-button>
        </div>

        <div v-if="s.importedAdaptNotes.length" class="vp-adapt-box">
          <div v-for="(note, i) in s.importedAdaptNotes" :key="i">• {{ note }}</div>
        </div>

        <div v-if="s.importedStyle" class="vp-field">
          <div class="vp-field-head">
            <label>编译结果</label>
            <n-button text size="tiny" type="primary" :disabled="s.busy" @click="s.saveEditedStyle">保存微调</n-button>
          </div>
          <n-input v-model:value="s.importedStyle.compiledStyleMarkdown" type="textarea" :autosize="{ minRows: 4, maxRows: 7 }" size="small" />
        </div>

        <div v-if="s.stylePreviewResult.previewClipUrl || s.stylePreviewResult.previewFrameUrl" class="vp-tryon-preview">
          <img v-if="s.stylePreviewResult.previewFrameUrl" :src="s.stylePreviewResult.previewFrameUrl" alt="试妆静帧" class="vp-tryon-img" />
          <video v-if="s.stylePreviewResult.previewClipUrl" :src="s.stylePreviewResult.previewClipUrl" controls playsinline class="vp-tryon-video" />
        </div>

        <div v-if="s.customStyles.length" class="vp-custom-style-list">
          <label>已导入的自定义风格</label>
          <div v-for="st in s.customStyles" :key="st.id" class="vp-custom-style-item">
            <span>{{ st.name }}</span>
            <div class="vp-field-ops">
              <n-button text size="tiny" type="primary" :disabled="s.busy" @click="s.selectAndCloseStyle(st.id)">选用</n-button>
              <n-button text size="tiny" type="error" :disabled="s.busy" @click="s.runDeleteStyle(st.id)">删除</n-button>
            </div>
          </div>
        </div>
      </div>
    </div>
  </n-modal>
</template>

<script setup>
import { NButton, NInput, NModal, NSelect } from 'naive-ui';
import ModelSelector from '../ModelSelector.vue';

defineProps({
  wb: { type: Object, required: true },
  s: { type: Object, required: true },
});
</script>
