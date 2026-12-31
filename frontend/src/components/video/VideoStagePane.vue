<template>
  <section class="vp-pane vp-stage-pane ios-card">
    <div class="vp-pane-head">
      <div class="vp-stage-title-group">
        <strong
          :title="
            s.previewTab === 'full'
              ? (s.activeProject.outputVideoUrl ? '整片成片 (1080p)' : '整片预览 (30fps)')
              : (s.activeScene
                ? `第 ${s.activeScene.sceneOrder} 段 · ${s.activeScene.keyword || s.activeScene.badge || ''}`
                : '预览')
          "
        >
          {{
            s.previewTab === 'full'
              ? (s.activeProject.outputVideoUrl ? '整片成片 (1080p)' : '整片预览 (30fps)')
              : (s.activeScene
                ? `第 ${s.activeScene.sceneOrder} 段 · ${s.activeScene.keyword || s.activeScene.badge || ''}`
                : '预览')
          }}
        </strong>
        <span v-if="s.previewTab !== 'full' && s.activeScene" class="vp-status-pill" :class="'st-' + (s.activeScene.status || 'DRAFT').toLowerCase()">
          {{ s.formatSceneStatus(s.activeScene.status) }}
        </span>
        <span
          v-if="s.previewTab !== 'full' && s.activeSceneVlmDegraded"
          id="video-vlm-degraded-tag"
          class="vp-mini-tag vp-tag-vlm-degraded"
          :title="s.activeSceneVlmDegradedReason"
        >
          审片未触发
        </span>
        <span v-if="s.previewTab !== 'full' && s.activePreviewSnapshot" class="vp-mini-tag vp-tag-hist-view">
          历史 v{{ s.activePreviewSnapshot.codeVersion ?? ((s.previewingHistoryIndex ?? 0) + 1) }}
        </span>
        <span v-else-if="s.previewTab !== 'full' && s.activeScene?.codeVersion > 1" class="vp-mini-tag">
          v{{ s.activeScene.codeVersion }}
        </span>
      </div>

      <div class="vp-pane-head-ops">
        <n-button
          v-if="s.previewTab === 'full' && s.allScenesHavePreview"
          size="tiny"
          secondary
          :loading="s.busyAction === 'preview_full'"
          :disabled="s.busy"
          @click="s.runBuildFullPreview"
        >
          刷新整片
        </n-button>
        <n-button
          v-if="s.activeScene?.codeContent && s.previewTab !== 'full'"
          id="video-vlm-refine-btn"
          size="tiny"
          secondary
          type="primary"
          :title="s.selectedCueItems.length ? `AI 看图精修（已选 ${s.selectedCueItems.length} 句）` : 'AI 看图精修'"
          :loading="s.busyAction === 'vlm_refine'"
          :disabled="s.busy"
          @click="s.openVlmRefineModal"
        >
          {{ s.selectedCueItems.length ? `看图精修 (${s.selectedCueItems.length}句)` : 'AI 看图精修' }}
        </n-button>
        <div class="vp-seg-tabs" role="tablist" aria-label="预览模式切换">
          <button
            type="button"
            role="tab"
            :aria-selected="s.previewTab === 'scene'"
            class="vp-seg-tab"
            :class="{ active: s.previewTab === 'scene' }"
            @click="s.previewTab = 'scene'"
          >
            单段视频
          </button>
          <button
            v-if="s.hasContactSheet"
            type="button"
            role="tab"
            :aria-selected="s.previewTab === 'sheet'"
            class="vp-seg-tab"
            :class="{ active: s.previewTab === 'sheet' }"
            @click="s.previewTab = 'sheet'"
          >
            6 帧抽查
          </button>
          <button
            type="button"
            role="tab"
            :aria-selected="s.previewTab === 'full'"
            class="vp-seg-tab"
            :class="{ active: s.previewTab === 'full' }"
            @click="s.previewTab = 'full'"
          >
            整片预览
          </button>
        </div>
      </div>
    </div>

    <div class="vp-stage-wrap">
      <!-- 历史版本只读预览条 -->
      <div v-if="s.previewTab !== 'full' && s.activePreviewSnapshot" id="video-history-preview-banner" class="vp-history-preview-banner">
        <div class="vp-history-preview-text">
          <strong>历史版本 v{{ s.activePreviewSnapshot.codeVersion ?? ((s.previewingHistoryIndex ?? 0) + 1) }}</strong>
          <span v-if="s.activePreviewSnapshot.instruction"> · {{ s.activePreviewSnapshot.instruction }}</span>
        </div>
        <div class="vp-history-preview-ops">
          <n-button id="video-exit-history-preview-btn" size="tiny" secondary @click="s.previewingHistoryIndex = null">
            回到当前版
          </n-button>
          <n-button
            id="video-apply-history-preview-btn"
            size="tiny"
            type="primary"
            :loading="s.busyAction === 'rollback'"
            :disabled="s.busy"
            @click="s.runRollbackSceneCode(s.activePreviewSnapshot.historyIndex ?? s.previewingHistoryIndex)"
          >
            恢复此版
          </n-button>
        </div>
      </div>

      <!-- 首段样片验收引导条 -->
      <div
        v-if="s.previewTab !== 'full' && !s.activePreviewSnapshot && s.activeScene?.sceneOrder === 1 && s.firstSceneHasPreview && !s.activeProject.sampleApproved && s.scenes.length > 1"
        id="video-pilot-approve-banner"
        class="vp-history-preview-banner"
      >
        <div class="vp-history-preview-text">
          <strong>第 1 段样片已就绪</strong>
          <span> · 满意后放行，后续第 2–{{ s.scenes.length }} 段将自动沿用本段配色、材质与微调偏好</span>
        </div>
        <div class="vp-history-preview-ops">
          <n-button size="tiny" secondary :disabled="s.busy" @click="s.inspectorTab = 'tweak'">
            先微调本段
          </n-button>
          <n-button
            size="tiny"
            type="primary"
            :loading="s.busyAction === 'approve_sample' || s.busyAction === 'gen_all'"
            :disabled="s.busy"
            @click="s.approveAndGenerateAll"
          >
            画风满意，生成全片
          </n-button>
        </div>
      </div>

      <!-- Tab: 单段视频 / 整片预览 -->
      <template v-if="s.previewTab === 'scene' || s.previewTab === 'full'">
        <div class="vp-cinema-frame" :class="{ portrait: s.isPortraitVideo }">
          <video
            v-if="s.previewTab === 'full' && s.fullPreviewVideoUrl"
            :key="s.fullPreviewVideoUrl"
            :src="s.fullPreviewVideoUrl"
            controls
            playsinline
            class="vp-video-el"
          />
          <div v-else-if="s.previewTab === 'full'" class="vp-stage-empty">
            <n-button
              v-if="s.allScenesHavePreview"
              id="video-build-full-preview-btn"
              size="small"
              type="primary"
              :loading="s.busyAction === 'preview_full'"
              :disabled="s.busy"
              @click="s.runBuildFullPreview"
            >
              拼接整片预览
            </n-button>
            <div v-else-if="!s.activeProject.sampleApproved && s.scenes.length > 1" class="vp-stage-empty-ops">
              <n-button
                size="small"
                type="primary"
                :loading="s.busyAction === 'gen_sample'"
                :disabled="s.busy"
                @click="s.runGenerateFirstSample"
              >
                先生成第 1 段样片验收
              </n-button>
              <n-button
                size="small"
                quaternary
                :loading="s.busyAction === 'gen_all'"
                :disabled="s.busy"
                @click="s.runGenerateAllScenes({ skipSampleGate: true })"
              >
                跳过样片直接全片
              </n-button>
            </div>
            <n-button
              v-else
              size="small"
              type="primary"
              :loading="s.busyAction === 'gen_all'"
              :disabled="s.busy || !s.scenes.length"
              @click="s.runGenerateAllScenes"
            >
              生成全部并预览整片
            </n-button>
          </div>
          <video
            v-else-if="s.displayedPreviewClipUrl"
            :ref="s.setSceneVideoEl"
            :key="s.displayedPreviewClipUrl + '_' + (s.activePreviewSnapshot ? ('hist_' + s.previewingHistoryIndex) : ('cur_' + (s.activeScene?.codeVersion || 1) + '_' + (s.activeScene?.updatedAt || '')))"
            :src="s.displayedPreviewClipUrl"
            controls
            playsinline
            class="vp-video-el"
            @loadedmetadata="s.onSceneVideoLoaded"
            @timeupdate="s.onSceneVideoTimeUpdate"
            @seeked="s.onSceneVideoTimeUpdate"
          />
          <div v-else-if="s.activePreviewSnapshot" class="vp-stage-empty">
            <div class="vp-stage-empty-ops">
              <n-button size="small" secondary @click="s.previewingHistoryIndex = null">回到当前版</n-button>
            </div>
          </div>
          <div v-else class="vp-stage-empty">
            <div class="vp-stage-empty-ops">
              <n-button
                v-if="s.activeScene?.codeContent"
                id="video-rerender-preview-btn"
                size="small"
                type="primary"
                :loading="s.busyAction === 'preview_only'"
                :disabled="s.busy"
                @click="s.runPreviewSceneOnly(30)"
              >
                重新渲染预览
              </n-button>
              <n-button
                v-if="s.activeScene?.codeContent"
                size="small"
                secondary
                :loading="s.busyAction === 'preview_only'"
                :disabled="s.busy"
                @click="s.runPreviewSceneOnly(15)"
              >
                快速预览
              </n-button>
              <n-button
                size="small"
                :type="s.activeScene?.codeContent ? 'default' : 'primary'"
                :secondary="Boolean(s.activeScene?.codeContent)"
                :loading="s.busyAction === 'scene_code' || s.busyAction === 'gen_sample'"
                :disabled="!s.activeScene || s.busy"
                @click="s.runRegenerateSceneCode(false)"
              >
                {{
                  s.activeScene?.codeContent
                    ? '重新生成本段'
                    : (s.activeScene?.sceneOrder === 1 ? '生成第 1 段样片' : '生成本段预览')
                }}
              </n-button>
            </div>
          </div>
        </div>

        <!-- 当前播放字幕实时提示条 -->
        <div v-if="s.previewTab === 'scene' && s.activePlayingCue" class="vp-live-cue-bar">
          <span class="vp-live-cue-time">{{ s.formatCueRange(s.activePlayingCue) }}</span>
          <span class="vp-live-cue-text">{{ s.activePlayingCue.text }}</span>
        </div>

        <!-- 预览补渲提示与质检诊断条 -->
        <div v-if="s.previewTab !== 'full' && s.activeScenePreviewWarning" id="video-preview-warning-box" class="vp-qc-warn-box vp-warn-recoverable">
          <div>
            <strong>预览待补渲：</strong>
            <span>{{ s.activeScenePreviewWarning }}</span>
          </div>
          <div class="vp-recovery-actions">
            <n-button id="video-warn-rerender-30-btn" size="tiny" type="primary" secondary :loading="s.busyAction === 'preview_only'" :disabled="s.busy" @click="s.runPreviewSceneOnly(30)">
              重新渲染预览
            </n-button>
            <n-button size="tiny" secondary :loading="s.busyAction === 'preview_only'" :disabled="s.busy" @click="s.runPreviewSceneOnly(15)">
              快速预览
            </n-button>
            <n-button size="tiny" secondary :loading="s.busyAction === 'scene_code'" :disabled="s.busy" @click="s.runOptimizeScenePerformance">
              精简绘制
            </n-button>
            <n-button v-if="s.previewTab === 'scene' && s.hasContactSheet" size="tiny" tertiary @click="s.previewTab = 'sheet'">
              6 帧抽查
            </n-button>
          </div>
        </div>
        <div
          v-else-if="s.previewTab === 'scene' && s.showCompactQcDiagBar"
          id="video-qc-diag-bar"
          class="vp-qc-diag-card"
          :class="{ 'vp-qc-diag-stalled': s.qcFixTrend?.stalled }"
        >
          <div class="vp-qc-diag-head">
            <div class="vp-qc-diag-summary">
              <span class="vp-qc-diag-dot" aria-hidden="true" />
              <span>{{ s.qcDiagHeadline }}</span>
            </div>
            <div class="vp-qc-diag-ops">
              <button
                v-if="s.activeQcDiagItems.length > 0"
                id="video-qc-toggle-btn"
                type="button"
                class="vp-qc-diag-link"
                @click="s.qcDiagExpanded = !s.qcDiagExpanded"
              >
                {{ s.qcDiagExpanded ? '收起清单 ▴' : `查看清单 (${s.activeQcDiagItems.length}) ▾` }}
              </button>
              <template v-if="s.qcFixTrend?.stalled">
                <n-button
                  id="video-qc-guided-regen-btn"
                  size="tiny"
                  type="primary"
                  :loading="s.busyAction === 'scene_code'"
                  :disabled="s.busy"
                  @click="s.runGuidedRegenerateFromQc"
                >
                  整段重新生成
                </n-button>
                <n-button
                  v-if="s.activeScene?.codeHistory?.length"
                  id="video-qc-rollback-btn"
                  size="tiny"
                  secondary
                  :loading="s.busyAction === 'rollback'"
                  :disabled="s.busy"
                  @click="s.runRollbackSceneCode(0)"
                >
                  撤回上一版
                </n-button>
                <n-button
                  id="video-qc-fix-btn"
                  size="tiny"
                  tertiary
                  :loading="s.busyAction === 'scene_code'"
                  :disabled="s.busy || (s.activeQcDiagItems.length > 0 && s.selectedQcDiagIds.length === 0)"
                  @click="s.runFixSelectedQcIssues"
                >
                  继续按清单修
                </n-button>
              </template>
              <n-button
                v-else
                id="video-qc-fix-btn"
                size="tiny"
                type="warning"
                secondary
                :loading="s.busyAction === 'scene_code'"
                :disabled="s.busy || (s.activeQcDiagItems.length > 0 && s.selectedQcDiagIds.length === 0)"
                @click="s.runFixSelectedQcIssues"
              >
                {{ s.selectedQcDiagIds.length > 0 && s.selectedQcDiagIds.length < s.activeQcDiagItems.length
                  ? `修复已选 (${s.selectedQcDiagIds.length})`
                  : '一键按清单修复' }}
              </n-button>
              <n-button
                id="video-qc-dismiss-btn"
                size="tiny"
                quaternary
                :disabled="s.busy"
                @click="s.dismissActiveSceneQc"
              >
                忽略
              </n-button>
            </div>
          </div>
          <div v-if="s.qcDiagExpanded && s.activeQcDiagItems.length > 0" id="video-qc-diag-list" class="vp-qc-diag-list">
            <label
              v-for="item in s.activeQcDiagItems"
              :key="item.id"
              class="vp-qc-diag-item"
              :class="{ unchecked: !s.selectedQcDiagIds.includes(item.id) }"
            >
              <input
                type="checkbox"
                class="vp-qc-diag-check"
                :checked="s.selectedQcDiagIds.includes(item.id)"
                @change="s.toggleQcDiagItem(item.id)"
              />
              <span class="vp-qc-diag-tag" :class="item.kind">{{ item.badge }}</span>
              <span class="vp-qc-diag-text">{{ item.text }}</span>
            </label>
          </div>
        </div>
      </template>

      <!-- Tab: 6 帧抽查 -->
      <template v-else-if="s.previewTab === 'sheet'">
        <div v-if="s.displayedContactSheetUrl || s.displayedBlindContactSheetUrl" class="vp-sheet-box">
          <div class="vp-sheet-head">
            <div class="vp-sheet-tabs">
              <button
                type="button"
                class="vp-sheet-tab"
                :class="{ active: s.sheetViewMode === 'subtitled' }"
                @click="s.sheetViewMode = 'subtitled'"
              >
                含字幕版
              </button>
              <button
                v-if="s.displayedBlindContactSheetUrl"
                type="button"
                class="vp-sheet-tab"
                :class="{ active: s.sheetViewMode === 'blind' }"
                @click="s.sheetViewMode = 'blind'"
              >
                无字幕盲测版
              </button>
            </div>
            <a
              :href="s.sheetViewMode === 'blind' && s.displayedBlindContactSheetUrl ? s.displayedBlindContactSheetUrl : s.displayedContactSheetUrl"
              target="_blank"
              rel="noopener"
              class="vp-sheet-ext-link"
            >
              新标签查看大图 ↗
            </a>
          </div>
          <a
            :href="s.sheetViewMode === 'blind' && s.displayedBlindContactSheetUrl ? s.displayedBlindContactSheetUrl : s.displayedContactSheetUrl"
            target="_blank"
            rel="noopener"
          >
            <img
              :src="s.sheetViewMode === 'blind' && s.displayedBlindContactSheetUrl ? s.displayedBlindContactSheetUrl : s.displayedContactSheetUrl"
              alt="6 帧关键帧拼图"
              class="vp-sheet-img"
            />
          </a>
        </div>
        <div v-else-if="s.displayedPreviewFrames.length" class="vp-kf-strip">
          <img
            v-for="(url, kidx) in s.displayedPreviewFrames"
            :key="url"
            :src="url"
            :alt="'关键帧 ' + (kidx + 1)"
            class="vp-kf-thumb"
          />
        </div>
        <div
          v-if="s.showCompactQcDiagBar"
          id="video-qc-diag-bar-sheet"
          class="vp-qc-diag-card"
          :class="{ 'vp-qc-diag-stalled': s.qcFixTrend?.stalled }"
        >
          <div class="vp-qc-diag-head">
            <div class="vp-qc-diag-summary">
              <span class="vp-qc-diag-dot" aria-hidden="true" />
              <span>{{ s.qcDiagHeadline }}</span>
            </div>
            <div class="vp-qc-diag-ops">
              <button
                v-if="s.activeQcDiagItems.length > 0"
                type="button"
                class="vp-qc-diag-link"
                @click="s.qcDiagExpanded = !s.qcDiagExpanded"
              >
                {{ s.qcDiagExpanded ? '收起清单 ▴' : `查看清单 (${s.activeQcDiagItems.length}) ▾` }}
              </button>
              <template v-if="s.qcFixTrend?.stalled">
                <n-button
                  size="tiny"
                  type="primary"
                  :loading="s.busyAction === 'scene_code'"
                  :disabled="s.busy"
                  @click="s.runGuidedRegenerateFromQc"
                >
                  整段重新生成
                </n-button>
                <n-button
                  v-if="s.activeScene?.codeHistory?.length"
                  size="tiny"
                  secondary
                  :loading="s.busyAction === 'rollback'"
                  :disabled="s.busy"
                  @click="s.runRollbackSceneCode(0)"
                >
                  撤回上一版
                </n-button>
                <n-button
                  size="tiny"
                  tertiary
                  :loading="s.busyAction === 'scene_code'"
                  :disabled="s.busy || (s.activeQcDiagItems.length > 0 && s.selectedQcDiagIds.length === 0)"
                  @click="s.runFixSelectedQcIssues"
                >
                  继续按清单修
                </n-button>
              </template>
              <n-button
                v-else
                size="tiny"
                type="warning"
                secondary
                :loading="s.busyAction === 'scene_code'"
                :disabled="s.busy || (s.activeQcDiagItems.length > 0 && s.selectedQcDiagIds.length === 0)"
                @click="s.runFixSelectedQcIssues"
              >
                {{ s.selectedQcDiagIds.length > 0 && s.selectedQcDiagIds.length < s.activeQcDiagItems.length
                  ? `修复已选 (${s.selectedQcDiagIds.length})`
                  : '一键按清单修复' }}
              </n-button>
              <n-button size="tiny" quaternary :disabled="s.busy" @click="s.dismissActiveSceneQc">
                忽略
              </n-button>
            </div>
          </div>
          <div v-if="s.qcDiagExpanded && s.activeQcDiagItems.length > 0" class="vp-qc-diag-list">
            <label
              v-for="item in s.activeQcDiagItems"
              :key="item.id"
              class="vp-qc-diag-item"
              :class="{ unchecked: !s.selectedQcDiagIds.includes(item.id) }"
            >
              <input
                type="checkbox"
                class="vp-qc-diag-check"
                :checked="s.selectedQcDiagIds.includes(item.id)"
                @change="s.toggleQcDiagItem(item.id)"
              />
              <span class="vp-qc-diag-tag" :class="item.kind">{{ item.badge }}</span>
              <span class="vp-qc-diag-text">{{ item.text }}</span>
            </label>
          </div>
        </div>
        <div v-if="s.activeScenePreviewWarning" id="video-preview-warning-box-sheet" class="vp-qc-warn-box vp-warn-recoverable">
          <div>
            <strong>预览待补渲：</strong>
            <span>{{ s.activeScenePreviewWarning }}</span>
          </div>
          <div class="vp-recovery-actions">
            <n-button id="video-warn-rerender-30-btn" size="tiny" type="primary" secondary :loading="s.busyAction === 'preview_only'" :disabled="s.busy" @click="s.runPreviewSceneOnly(30)">
              重新渲染预览
            </n-button>
            <n-button size="tiny" secondary :loading="s.busyAction === 'preview_only'" :disabled="s.busy" @click="s.runPreviewSceneOnly(15)">
              快速预览
            </n-button>
            <n-button size="tiny" secondary :loading="s.busyAction === 'scene_code'" :disabled="s.busy" @click="s.runOptimizeScenePerformance">
              精简绘制
            </n-button>
          </div>
        </div>
      </template>
    </div>
  </section>
</template>

<script setup>
import { NButton } from 'naive-ui';

defineProps({
  s: { type: Object, required: true },
});
</script>
