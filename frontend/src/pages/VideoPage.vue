<template>
  <section id="page-video" class="vp-page" aria-labelledby="video-title">
    <h1 id="video-title" class="sr-only" tabindex="-1">{{ wb.l('视频制作', 'Video Studio') }}</h1>

    <!-- 顶栏：极简单行（项目管理 + 设置抽屉 + 导出） -->
    <header class="vp-topbar ios-card">
      <div class="vp-topbar-group vp-topbar-left">
        <n-select
          id="video-project-select"
          :value="s.activeProjectId"
          size="small"
          class="vp-select-project"
          :options="s.projectSelectOptions"
          :placeholder="wb.l('切换项目', 'Switch project')"
          :disabled="s.busy"
          clearable
          @update:value="s.onProjectSelect"
        />
        <n-button id="video-new-project-btn" size="small" secondary :disabled="s.busy" @click="s.startNewProject">
          {{ wb.l('新建', 'New') }}
        </n-button>
      </div>

      <div class="vp-topbar-group vp-topbar-right">
        <ModelSelector id="video-model-selector" :wb="wb" />
        <n-button
          id="video-settings-drawer-btn"
          size="small"
          secondary
          :disabled="s.busy"
          @click="s.settingsDrawerOpen = true"
        >
          <span>生成设置</span>
          <span v-if="s.activeStyleName" class="vp-btn-meta">{{ s.activeStyleName }}</span>
        </n-button>
        <n-button-group size="small">
          <n-button
            id="video-export-mp4-btn"
            type="primary"
            size="small"
            :loading="s.busyAction === 'render'"
            :disabled="s.busy || !s.activeProject || s.scenes.length === 0"
            @click="s.runRenderProject(s.exportFps)"
          >
            {{ s.busyAction === 'render' ? '导出中…' : wb.l('导出 MP4', 'Export MP4') }}
          </n-button>
          <n-dropdown
            trigger="manual"
            :show="exportMenuOpen"
            :options="s.exportDropdownOptions"
            :disabled="s.busy || !s.activeProject || s.scenes.length === 0"
            @clickoutside="exportMenuOpen = false"
            @select="handleExportMenuSelect"
          >
            <n-button
              id="video-export-dropdown-btn"
              type="primary"
              size="small"
              class="vp-split-arrow"
              :disabled="s.busy || !s.activeProject || s.scenes.length === 0"
              aria-label="更多导出选项"
              @click="exportMenuOpen = !exportMenuOpen"
            >
              ▾
            </n-button>
          </n-dropdown>
        </n-button-group>
      </div>
    </header>

    <div v-if="s.errorMsg && !s.styleModalOpen && !s.settingsDrawerOpen" id="video-error" class="vp-error-bar" role="alert">
      <div class="vp-error-main">
        <span class="vp-error-text">{{ s.errorMsg }}</span>
        <div v-if="s.errorRecoveryActions.length" class="vp-recovery-actions">
          <n-button
            v-for="act in s.errorRecoveryActions"
            :key="act.key"
            size="tiny"
            :type="act.primary ? 'primary' : 'default'"
            secondary
            :disabled="s.busy"
            @click="s.runRecoveryAction(act.key)"
          >
            {{ act.label }}
          </n-button>
        </div>
      </div>
      <button type="button" class="vp-icon-close" @click="s.clearErrorState">×</button>
    </div>

    <!-- 实时任务进度条（覆盖异步 SSE 与同步 LLM 请求，统一支持停止生成） -->
    <div v-if="s.jobProgress.active" id="video-progress-bar" class="vp-progress-bar ios-card" role="status" aria-live="polite">
      <div class="vp-progress-top">
        <span class="vp-progress-msg">{{ s.jobProgress.message }}</span>
        <div class="vp-progress-right">
          <strong v-if="!s.jobProgress.indeterminate" class="vp-progress-pct">{{ s.jobProgress.percent }}%</strong>
          <n-button
            id="video-stop-btn"
            size="tiny"
            type="error"
            secondary
            :loading="s.jobProgress.cancelling"
            :disabled="s.jobProgress.cancelling"
            @click="s.stopActiveVideoTask"
          >
            {{ s.jobProgress.cancelling ? '停止中…' : '停止生成' }}
          </n-button>
        </div>
      </div>
      <div class="vp-progress-track">
        <div
          class="vp-progress-fill"
          :class="{ indeterminate: s.jobProgress.indeterminate }"
          :style="s.jobProgress.indeterminate ? undefined : { width: `${s.jobProgress.percent}%` }"
        />
      </div>
    </div>

    <!-- 隐藏的本地配乐与风格文件上传输入 -->
    <input
      :ref="s.setBgmFileInput"
      type="file"
      accept=".mp3,.wav,.m4a,.ogg,.flac,audio/*"
      class="sr-only"
      @change="s.onBgmFileSelected"
    />
    <input
      :ref="s.setStyleFileInput"
      type="file"
      accept=".md,.txt,text/markdown,text/plain"
      class="sr-only"
      @change="s.onStyleFileSelected"
    />

    <!-- 新建视频工作区 -->
    <VideoCreateView v-if="!s.activeProject" :wb="wb" :s="s" />

    <!-- 已有项目：轻量 4 步导演条 + 动态工作台 -->
    <template v-else>
      <div class="vp-stepper-wrap">
        <nav v-ios-slide:pill class="vp-stepper" aria-label="制作流程">
          <button
            type="button"
            class="vp-step-item"
            :class="{ active: s.studioStep === 'concepts', done: s.conceptMetaphorsDraft.length > 0 }"
            @click="s.studioStep = 'concepts'"
          >
            <span v-if="s.conceptMetaphorsDraft.length > 0 && s.studioStep !== 'concepts'" class="vp-step-dot" aria-hidden="true" />
            <span>论点与图表</span>
          </button>
          <button
            type="button"
            class="vp-step-item"
            :class="{ active: s.studioStep === 'storyboard', done: s.scenes.length > 0 && s.studioStep !== 'storyboard' }"
            :disabled="s.scenes.length === 0"
            @click="s.focusStoryboardStep"
          >
            <span v-if="s.scenes.length > 0 && s.studioStep !== 'storyboard'" class="vp-step-dot" aria-hidden="true" />
            <span>段落分镜 ({{ s.scenes.length }})</span>
          </button>
          <button
            type="button"
            class="vp-step-item"
            :class="{ active: s.studioStep === 'sample', done: s.activeProject.sampleApproved }"
            :disabled="s.scenes.length === 0"
            @click="s.focusFirstSample"
          >
            <span v-if="s.activeProject.sampleApproved && s.studioStep !== 'sample'" class="vp-step-dot" aria-hidden="true" />
            <span>首段样片验收</span>
          </button>
          <button
            type="button"
            class="vp-step-item"
            :class="{ active: s.studioStep === 'export', done: Boolean(s.activeProject.outputVideoUrl) }"
            :disabled="s.scenes.length === 0"
            @click="s.openFullPreviewTab"
          >
            <span v-if="s.activeProject.outputVideoUrl && s.studioStep !== 'export'" class="vp-step-dot" aria-hidden="true" />
            <span>全片与导出</span>
          </button>
        </nav>
      </div>

      <!-- Step 1 视图：分段结构与视觉形式确认/编辑 -->
      <VideoConceptsView v-if="s.studioStep === 'concepts' || s.scenes.length === 0" :s="s" />

      <!-- Steps 2–4 主工作台：顶部段落切换条 + 左右双宽栏 -->
      <div v-else class="vp-studio-shell">
        <div class="vp-scene-bar ios-card">
          <div id="video-scenes-list" class="vp-scene-strip" role="tablist" aria-label="视频段落列表">
            <button
              v-for="scene in s.scenes"
              :key="scene.id"
              type="button"
              role="tab"
              :aria-selected="s.activeSceneId === scene.id"
              class="vp-scene-pill"
              :class="{ active: s.activeSceneId === scene.id, warn: scene.status === 'QC_WARN' }"
              @click="s.activeSceneId = scene.id"
            >
              <span class="vp-scene-pill-idx">#{{ scene.sceneOrder }}</span>
              <span class="vp-scene-pill-title">{{ scene.keyword || scene.badge || `第 ${scene.sceneOrder} 段` }}</span>
              <span class="vp-scene-pill-dur">{{ Number(scene.durationSec || 4).toFixed(1) }}s</span>
              <span
                class="vp-status-dot"
                :class="'st-' + (scene.status || 'DRAFT').toLowerCase()"
                :title="s.formatSceneStatus(scene.status)"
              />
              <span v-if="scene.sceneOrder === 1 && !s.activeProject.sampleApproved" class="vp-shot-pill">
                样片
              </span>
            </button>
          </div>

          <div class="vp-scene-bar-ops">
            <n-button
              v-if="s.activeVisualBible || s.activePilotStyleAnchor"
              size="tiny"
              quaternary
              @click="s.visualBibleExpanded = !s.visualBibleExpanded"
            >
              视觉主线 {{ s.visualBibleExpanded ? '▴' : '▾' }}
            </n-button>
            <template v-if="!s.activeProject.sampleApproved && s.scenes.length > 1 && !s.firstSceneHasPreview">
              <n-button
                id="video-gen-sample-btn"
                size="small"
                type="primary"
                :loading="s.busyAction === 'gen_sample'"
                :disabled="s.busy"
                @click="s.runGenerateFirstSample"
              >
                先出第 1 段样片
              </n-button>
              <n-button
                id="video-skip-sample-gen-all-btn"
                size="small"
                quaternary
                :loading="s.busyAction === 'gen_all'"
                :disabled="s.busy"
                @click="s.runGenerateAllScenes({ skipSampleGate: true })"
              >
                跳过样片直接全片
              </n-button>
            </template>
            <n-button
              v-else-if="!s.activeProject.sampleApproved && s.scenes.length > 1 && s.firstSceneHasPreview"
              id="video-approve-sample-btn"
              size="small"
              type="primary"
              :loading="s.busyAction === 'approve_sample' || s.busyAction === 'gen_all'"
              :disabled="s.busy"
              @click="s.approveAndGenerateAll"
            >
              画风满意，生成全片
            </n-button>
            <n-button
              v-else
              id="video-gen-all-scenes-btn"
              size="small"
              type="primary"
              secondary
              :loading="s.busyAction === 'gen_all'"
              :disabled="s.busy || !s.scenes.length"
              @click="s.runGenerateAllScenes"
            >
              生成全部画面
            </n-button>
          </div>
        </div>

        <div
          v-if="s.activeProject?.knowledgeMode === 'KB' && (s.kbCitations.length || s.kbEvidenceGrade === 'weak')"
          id="video-studio-kb-bar"
          class="vp-kb-evidence-strip vp-kb-evidence-bar ios-card"
        >
          <span
            v-if="s.kbEvidenceGrade === 'weak'"
            class="vp-kb-grade-pill weak"
            :title="s.kbEvidenceWarnings[0] || '知识库仅弱命中相关片段，部分细节将结合通用知识补充'"
          >
            知识库仅弱命中 · 部分内容结合通用知识补充
          </span>
          <template v-if="s.kbCitations.length">
            <span class="vp-kb-cite-label">知识库引用：</span>
            <span
              v-for="cite in s.kbCitations"
              :key="cite.title"
              class="vp-kb-citation-chip"
              :title="cite.claims.length ? `${cite.title}：\n${cite.claims.join('；')}` : cite.title"
            >
              {{ cite.title }}
            </span>
          </template>
        </div>

        <div v-if="(s.activeVisualBible || s.activePilotStyleAnchor) && s.visualBibleExpanded" class="vp-visual-bible-drawer ios-card">
          <div class="vp-visual-bible-text">
            <div v-if="s.activeVisualBible">
              <strong>{{ s.activeStyleName || '视觉基调' }}：</strong>
              <span>{{ s.activeVisualBible }}</span>
            </div>
            <div v-if="s.activePilotStyleAnchor">
              <strong>已锁定首段锚点：</strong>
              <span>{{ s.activePilotStyleAnchor }}</span>
            </div>
          </div>
          <button type="button" class="vp-icon-close" aria-label="收起视觉主线" @click="s.visualBibleExpanded = false">×</button>
        </div>

        <div class="vp-studio-dual">
          <VideoStagePane :s="s" />
          <VideoInspectorPane :s="s" />
        </div>
      </div>
    </template>

    <VideoModals :wb="wb" :s="s" />
  </section>
</template>

<script setup>
import { ref } from 'vue';
import { NButton, NButtonGroup, NDropdown, NSelect } from 'naive-ui';
import { useVideoStudio } from '../composables/useVideoStudio.js';
import VideoCreateView from '../components/video/VideoCreateView.vue';
import VideoConceptsView from '../components/video/VideoConceptsView.vue';
import VideoStagePane from '../components/video/VideoStagePane.vue';
import VideoInspectorPane from '../components/video/VideoInspectorPane.vue';
import VideoModals from '../components/video/VideoModals.vue';
import ModelSelector from '../components/ModelSelector.vue';
import '../components/video/video-shell.css';
import '../components/video/video-stage.css';
import '../components/video/video-inspector.css';
import '../components/video/video-rich-select.css';
import '../components/video/video-live-stage.css';
import '../components/video/video-modals-drawer.css';
import '../components/video/video-style-studio.css';
import '../components/video/video-audio-preview.css';

const props = defineProps({
  wb: { type: Object, required: true },
});

const s = useVideoStudio(props.wb);
const exportMenuOpen = ref(false);
function handleExportMenuSelect(key) {
  exportMenuOpen.value = false;
  s.onExportMenuSelect(key);
}
</script>
