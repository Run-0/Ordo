<template>
  <section id="page-video" class="vp-page" aria-labelledby="video-title">
    <h1 id="video-title" class="sr-only" tabindex="-1">{{ wb.l('视频制作', 'Video Studio') }}</h1>

    <!-- 顶栏：精简对齐 -->
    <header class="vp-topbar ios-card">
      <div class="vp-topbar-group">
        <n-select
          id="video-project-select"
          :value="activeProjectId"
          size="small"
          class="vp-select-project"
          :options="projectSelectOptions"
          :placeholder="wb.l('切换项目', 'Switch project')"
          :disabled="busy"
          clearable
          @update:value="onProjectSelect"
        />
        <n-button id="video-new-project-btn" size="small" secondary :disabled="busy" @click="startNewProject">
          {{ wb.l('新建', 'New') }}
        </n-button>
        <n-button
          v-if="activeProject"
          size="small"
          quaternary
          type="error"
          :disabled="busy"
          @click="runDeleteActiveProject"
        >
          删除
        </n-button>
      </div>

      <div class="vp-topbar-group">
        <ModelSelector id="video-model-selector" :wb="wb" />
        <n-select
          v-if="activeProject"
          :value="activeProject.styleId || ''"
          size="small"
          class="vp-select-style-top"
          :options="styleSelectOptions"
          :disabled="busy"
          @update:value="runSwitchProjectStyle"
        />
        <n-button
          id="video-local-storyboard-btn"
          size="small"
          secondary
          :loading="busyAction === 'storyboard'"
          :disabled="busy || (!activeProject && !canCreateProject)"
          @click="handleStoryboardAction"
        >
          {{ activeProject ? wb.l('重新分镜', 'Re-split') : wb.l('生成分镜', 'Storyboard') }}
        </n-button>
        <n-button-group size="small">
          <n-button
            id="video-export-mp4-btn"
            type="primary"
            size="small"
            :loading="busyAction === 'render'"
            :disabled="busy || !activeProject || scenes.length === 0"
            @click="runRenderProject(exportFps)"
          >
            {{ busyAction === 'render' ? '导出中…' : wb.l('导出 MP4', 'Export MP4') }}
          </n-button>
          <n-dropdown
            trigger="click"
            :options="exportDropdownOptions"
            :disabled="busy || !activeProject || scenes.length === 0"
            @select="onExportMenuSelect"
          >
            <n-button
              id="video-export-dropdown-btn"
              type="primary"
              size="small"
              class="vp-split-arrow"
              :disabled="busy || !activeProject || scenes.length === 0"
              aria-label="更多导出选项"
            >
              ▾
            </n-button>
          </n-dropdown>
        </n-button-group>
      </div>
    </header>

    <p v-if="errorMsg" id="video-error" class="vp-error-bar" role="alert">
      <span>{{ errorMsg }}</span>
      <button type="button" class="vp-icon-close" @click="errorMsg = ''">×</button>
    </p>

    <!-- 实时异步任务进度条（SSE 推送） -->
    <div v-if="jobProgress.active" id="video-progress-bar" class="vp-progress-bar ios-card" role="status" aria-live="polite">
      <div class="vp-progress-top">
        <span class="vp-progress-msg">{{ jobProgress.message }}</span>
        <strong class="vp-progress-pct">{{ jobProgress.percent }}%</strong>
      </div>
      <div class="vp-progress-track">
        <div class="vp-progress-fill" :style="{ width: `${jobProgress.percent}%` }" />
      </div>
    </div>

    <!-- 隐藏的本地配乐与风格文件上传输入 -->
    <input
      ref="bgmFileInputRef"
      type="file"
      accept=".mp3,.wav,.m4a,.ogg,.flac,audio/*"
      class="sr-only"
      @change="onBgmFileSelected"
    />
    <input
      ref="styleFileInputRef"
      type="file"
      accept=".md,.txt,text/markdown,text/plain"
      class="sr-only"
      @change="onStyleFileSelected"
    />

    <!-- 新建视频工作区：宽幅双栏、紧凑干净、无冗余解释小字 -->
    <div v-if="!activeProject" class="vp-create-wrap">
      <div class="vp-create-card ios-card">
        <div class="vp-create-head">
          <h2 class="vp-create-title">{{ wb.l('新建视频', 'New Video') }}</h2>
          <div class="vp-create-head-actions">
            <n-select
              v-if="articleOptions.length"
              :value="importItemId"
              size="small"
              clearable
              class="vp-select-article"
              :options="articleOptions"
              :placeholder="wb.l('从已有文章带入', 'Import from article')"
              @update:value="onImportArticle"
            />
            <label class="vp-kb-switch" for="video-kb-toggle">
              <n-switch id="video-kb-toggle" v-model:value="useKnowledgeBase" size="small" :disabled="busy" />
              <span>{{ wb.l('关联知识库', 'Use KB') }}</span>
              <span v-if="useKnowledgeBase" class="vp-kb-count" :class="{ empty: knowledgeSourceCount === 0 }">
                {{ knowledgeSourceCount === 0 ? '资料库为空' : `${knowledgeSourceCount} 篇` }}
              </span>
            </label>
          </div>
        </div>

        <div class="vp-create-grid">
          <!-- 左：选题与正文 -->
          <div class="vp-col-main">
            <div class="vp-field">
              <label for="video-topic-input">视频选题</label>
              <n-input
                v-model:value="createForm.topic"
                :input-props="{ id: 'video-topic-input', maxlength: 200 }"
                placeholder="输入视频主题或标题"
                :disabled="busy"
              />
            </div>

            <div class="vp-field vp-field-grow">
              <label>参考正文（选填）</label>
              <n-input
                v-model:value="createForm.referenceText"
                type="textarea"
                :autosize="{ minRows: 7, maxRows: 12 }"
                placeholder="粘贴提纲、干货段落或数据"
                :disabled="busy"
              />
            </div>
          </div>

          <!-- 右：风格 / 声音 / 配乐配置 -->
          <div class="vp-col-side">
            <div class="vp-field">
              <div class="vp-field-head">
                <label>视觉风格</label>
                <n-button id="video-open-style-modal-btn" text size="tiny" type="primary" :disabled="busy" @click="openStyleModal">
                  + 导入风格
                </n-button>
              </div>
              <n-select
                v-model:value="createForm.styleId"
                :options="styleSelectOptions"
                :disabled="busy"
              />
            </div>

            <div class="vp-field">
              <label>声音驱动</label>
              <n-select
                v-model:value="createForm.audioMode"
                :options="audioModeOptions"
                :disabled="busy"
              />
            </div>

            <div class="vp-field">
              <div class="vp-field-head">
                <label>配乐 BGM</label>
                <div class="vp-field-ops">
                  <n-button
                    v-if="createForm.bgmId"
                    text
                    size="tiny"
                    type="error"
                    :disabled="busy"
                    @click="runDeleteBgm(createForm.bgmId)"
                  >
                    删除
                  </n-button>
                  <n-button
                    id="video-upload-bgm-btn"
                    text
                    size="tiny"
                    type="primary"
                    :loading="busyAction === 'upload_bgm'"
                    :disabled="busy"
                    @click="triggerBgmUpload"
                  >
                    + 导入配乐
                  </n-button>
                </div>
              </div>
              <n-select
                v-model:value="createForm.bgmId"
                :options="bgmSelectOptions"
                :disabled="busy"
                @update:value="onBgmChange"
              />
            </div>

            <div v-show="createForm.audioMode === 'narrated'" class="vp-field">
              <label>口播音色</label>
              <n-select
                id="video-voice-select"
                v-model:value="createForm.voiceId"
                :options="voiceSelectOptions"
                :disabled="busy"
              />
            </div>

            <div v-if="createForm.audioMode === 'narrated'" class="vp-inline-switch">
              <n-switch v-model:value="createForm.burnSubtitles" size="small" :disabled="busy" />
              <span>烧录底部硬字幕</span>
            </div>

            <div class="vp-side-foot">
              <n-button
                id="video-start-create-btn"
                type="primary"
                block
                :loading="busyAction === 'storyboard'"
                :disabled="!canCreateProject || busy"
                @click="createAndGenerateStoryboard"
              >
                生成分镜
              </n-button>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- 三栏单幕工作台（已有项目） -->
    <div v-else class="vp-studio-grid">
      <!-- 左栏：单幕列表 -->
      <aside class="vp-pane ios-card">
        <div class="vp-pane-head">
          <strong>分镜 ({{ scenes.length }})</strong>
          <div class="vp-pane-head-ops">
            <n-button
              id="video-gen-all-scenes-btn"
              size="tiny"
              type="primary"
              secondary
              :loading="busyAction === 'gen_all'"
              :disabled="busy || !scenes.length"
              @click="runGenerateAllScenes"
            >
              一键生成全部画面
            </n-button>
          </div>
        </div>

        <div v-if="activeVisualBible" class="vp-visual-bible">
          <strong>视觉主线：</strong>{{ activeVisualBible }}
        </div>

        <div id="video-scenes-list" class="vp-scenes-scroll">
          <article
            v-for="scene in scenes"
            :key="scene.id"
            class="vp-scene-card"
            :class="{ active: activeSceneId === scene.id, warn: scene.status === 'QC_WARN' }"
            @click="activeSceneId = scene.id"
          >
            <div class="vp-scene-head">
              <span class="vp-scene-idx">#{{ scene.sceneOrder }}</span>
              <span v-if="scene.shotType" class="vp-shot-pill">{{ formatShotType(scene.shotType) }}</span>
              <span class="vp-status-pill" :class="'st-' + (scene.status || 'DRAFT').toLowerCase()">
                {{ formatSceneStatus(scene.status) }}
              </span>
              <span class="vp-scene-dur">{{ Number(scene.durationSec || 4).toFixed(1) }}s</span>
            </div>
            <div class="vp-scene-kw">{{ scene.keyword || scene.badge }}</div>
            <p class="vp-scene-nar">{{ scene.narration }}</p>
            <div v-if="scene.citation || scene.factVerificationTag" class="vp-scene-tags">
              <span v-if="scene.factVerificationTag" class="vp-mini-tag">{{ scene.factVerificationTag }}</span>
              <span v-if="scene.citation && scene.citation !== scene.factVerificationTag" class="vp-mini-tag">{{ scene.citation }}</span>
            </div>
          </article>
        </div>
      </aside>

      <!-- 中栏：服务端 Skia 预览舞台（支持单幕预览 & 整片串联预览） -->
      <section class="vp-pane ios-card">
        <div class="vp-pane-head">
          <strong>{{ previewTab === 'full' ? (activeProject.outputVideoUrl ? '整片成片 (1080p)' : '整片预览 (30fps)') : (activeScene ? `第 ${activeScene.sceneOrder} 幕` : '预览') }}</strong>
          <div class="vp-pane-head-ops">
            <n-button
              v-if="previewTab === 'full' && allScenesHavePreview"
              size="tiny"
              secondary
              :loading="busyAction === 'preview_full'"
              :disabled="busy"
              @click="runBuildFullPreview"
            >
              刷新整片
            </n-button>
            <n-select
              v-model:value="previewTab"
              size="tiny"
              style="width: 112px;"
              :options="previewTabOptions"
            />
          </div>
        </div>

        <div class="vp-stage-wrap">
          <div class="vp-phone-frame">
            <video
              v-if="previewTab === 'full' && fullPreviewVideoUrl"
              :key="fullPreviewVideoUrl"
              :src="fullPreviewVideoUrl"
              controls
              playsinline
              class="vp-video-el"
            />
            <div v-else-if="previewTab === 'full'" class="vp-stage-empty">
              <n-button
                v-if="allScenesHavePreview"
                id="video-build-full-preview-btn"
                size="small"
                type="primary"
                :loading="busyAction === 'preview_full'"
                :disabled="busy"
                @click="runBuildFullPreview"
              >
                拼接整片预览
              </n-button>
              <n-button
                v-else
                size="small"
                type="primary"
                :loading="busyAction === 'gen_all'"
                :disabled="busy || !scenes.length"
                @click="runGenerateAllScenes"
              >
                生成全部并预览整片
              </n-button>
            </div>
            <video
              v-else-if="activeScene?.previewClipUrl"
              :key="activeScene.previewClipUrl + '_' + activeScene.codeVersion + '_' + (activeScene.updatedAt || '')"
              :src="activeScene.previewClipUrl"
              controls
              playsinline
              class="vp-video-el"
            />
            <div v-else class="vp-stage-empty">
              <n-button
                size="small"
                type="primary"
                :loading="busyAction === 'scene_code'"
                :disabled="!activeScene || busy"
                @click="runRegenerateSceneCode"
              >
                生成本幕预览
              </n-button>
            </div>
          </div>

          <div v-if="previewTab === 'scene' && activeScene?.previewFrames?.length" class="vp-kf-strip">
            <img
              v-for="(url, kidx) in activeScene.previewFrames"
              :key="url"
              :src="url"
              :alt="'关键帧 ' + (kidx + 1)"
              class="vp-kf-thumb"
            />
          </div>

          <div v-if="previewTab === 'scene' && activeScene?.status === 'QC_WARN'" class="vp-qc-warn-box">
            <strong>质检告警：</strong>
            <span v-if="activeQcWarnings.length">{{ activeQcWarnings.join('；') }}</span>
            <span v-else>建议右侧输入微调指令单幕重写。</span>
          </div>
        </div>
      </section>

      <!-- 右栏：单幕微调 -->
      <aside class="vp-pane ios-card">
        <div class="vp-pane-head">
          <strong>单幕微调</strong>
          <n-button text size="tiny" type="primary" :disabled="busy" @click="openStyleModal">导入风格</n-button>
        </div>

        <div v-if="activeScene" class="vp-inspector">
          <div class="vp-field">
            <label>标题关键词</label>
            <n-input v-model:value="sceneEdit.keyword" size="small" />
          </div>
          <div class="vp-field">
            <label>文案</label>
            <n-input v-model:value="sceneEdit.narration" type="textarea" :autosize="{ minRows: 3, maxRows: 5 }" size="small" />
          </div>
          <div class="vp-field">
            <label>画面意图</label>
            <n-input v-model:value="sceneEdit.visualIntent" type="textarea" :autosize="{ minRows: 2, maxRows: 4 }" size="small" />
          </div>
          <div v-if="activeProject?.audioMode === 'beat_sync'" class="vp-field">
            <label>节拍时长</label>
            <n-select v-model:value="sceneEdit.beatCount" size="small" :options="beatCountOptions" />
          </div>

          <n-button size="small" secondary block :loading="busyAction === 'save_scene'" :disabled="busy" @click="saveActiveScene">
            保存文案
          </n-button>

          <hr class="vp-divider" />

          <div class="vp-field">
            <label>画面微调指令</label>
            <n-input
              v-model:value="rewriteInstruction"
              type="textarea"
              :autosize="{ minRows: 2, maxRows: 3 }"
              size="small"
              placeholder="如：换成左右对比卡片"
            />
          </div>
          <n-button
            id="video-regen-scene-btn"
            type="primary"
            size="small"
            block
            :loading="busyAction === 'scene_code'"
            :disabled="busy"
            @click="runRegenerateSceneCode"
          >
            单幕重写并预览
          </n-button>
        </div>
      </aside>
    </div>

    <!-- 风格导入与 5 秒试妆弹窗（n-modal 内层根元素不加 v-if） -->
    <n-modal :show="styleModalOpen" :mask-closable="true" :close-on-esc="true" @update:show="v => { styleModalOpen = v; }">
      <div class="vp-modal-card">
        <div class="vp-modal-head">
          <h3>导入风格</h3>
          <div class="vp-modal-head-ops">
            <n-button size="tiny" secondary :disabled="busy" @click="triggerStyleFileUpload">上传 .md 文件</n-button>
            <button type="button" class="vp-icon-close" @click="styleModalOpen = false">×</button>
          </div>
        </div>

        <div class="vp-modal-body">
          <div class="vp-field">
            <label>风格名称</label>
            <n-input v-model:value="styleImportForm.name" maxlength="40" placeholder="输入风格名称" />
          </div>
          <div class="vp-field">
            <label>风格文档或描述</label>
            <n-input
              v-model:value="styleImportForm.rawInput"
              type="textarea"
              :autosize="{ minRows: 5, maxRows: 8 }"
              maxlength="12000"
              placeholder="粘贴 lemo-opuscar / vibe-knowledge 的 STYLE.md（最高 12000 字）或描述配色与氛围"
            />
          </div>

          <div class="vp-btn-row">
            <n-button
              type="primary"
              size="small"
              :loading="busyAction === 'compile_style'"
              :disabled="busy || !styleImportForm.rawInput.trim()"
              @click="runImportStyle"
            >
              编译风格
            </n-button>
            <n-button
              v-if="importedStyle"
              size="small"
              secondary
              :loading="busyAction === 'preview_style'"
              :disabled="busy"
              @click="runPreviewImportedStyle"
            >
              5 秒试妆
            </n-button>
            <n-button v-if="importedStyle" size="small" type="primary" ghost @click="useImportedStyle">
              选用
            </n-button>
          </div>

          <div v-if="importedAdaptNotes.length" class="vp-adapt-box">
            <div v-for="(note, i) in importedAdaptNotes" :key="i">• {{ note }}</div>
          </div>

          <div v-if="importedStyle" class="vp-field">
            <div class="vp-field-head">
              <label>编译结果</label>
              <n-button text size="tiny" type="primary" :disabled="busy" @click="saveEditedStyle">保存微调</n-button>
            </div>
            <n-input v-model:value="importedStyle.compiledStyleMarkdown" type="textarea" :autosize="{ minRows: 4, maxRows: 7 }" size="small" />
          </div>

          <div v-if="stylePreviewResult.previewClipUrl || stylePreviewResult.previewFrameUrl" class="vp-tryon-preview">
            <img v-if="stylePreviewResult.previewFrameUrl" :src="stylePreviewResult.previewFrameUrl" alt="试妆静帧" class="vp-tryon-img" />
            <video v-if="stylePreviewResult.previewClipUrl" :src="stylePreviewResult.previewClipUrl" controls playsinline class="vp-tryon-video" />
          </div>

          <div v-if="customStyles.length" class="vp-custom-style-list">
            <label>已导入的自定义风格</label>
            <div v-for="st in customStyles" :key="st.id" class="vp-custom-style-item">
              <span>{{ st.name }}</span>
              <div class="vp-field-ops">
                <n-button text size="tiny" type="primary" :disabled="busy" @click="selectAndCloseStyle(st.id)">选用</n-button>
                <n-button text size="tiny" type="error" :disabled="busy" @click="runDeleteStyle(st.id)">删除</n-button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </n-modal>
  </section>
</template>

<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue';
import { NButton, NButtonGroup, NDropdown, NInput, NModal, NSelect, NSwitch } from 'naive-ui';
import ModelSelector from '../components/ModelSelector.vue';

const props = defineProps({
  wb: { type: Object, required: true },
});

const busyAction = ref('');
const busy = computed(() => Boolean(busyAction.value));
const errorMsg = ref('');
const jobProgress = reactive({
  active: false,
  percent: 0,
  message: '',
});

const styles = ref([]);
const bgmTracks = ref([]);
const voices = ref([
  { id: 'zh-CN-XiaoxiaoNeural', label: '晓晓 · 女声' },
  { id: 'zh-CN-YunxiNeural', label: '云希 · 男声' },
  { id: 'zh-CN-XiaoyiNeural', label: '晓伊 · 温柔女声' },
]);
const knowledgeSourceCount = ref(0);
const projects = ref([]);
const activeProjectId = ref(null);
const activeProject = ref(null);
const scenes = ref([]);
const activeSceneId = ref('');
const previewTab = ref('scene');
const exportFps = ref(60);
const importItemId = ref(null);

const bgmFileInputRef = ref(null);
const styleFileInputRef = ref(null);

const useKnowledgeBase = ref(false);
const createForm = reactive({
  topic: '',
  referenceText: '',
  styleId: '', // 默认无
  audioMode: 'beat_sync',
  burnSubtitles: true,
  bgmId: '', // 默认无
  bgmBpm: 120,
  bgmBeatOffsetMs: 0,
  voiceId: 'zh-CN-XiaoxiaoNeural',
});

const sceneEdit = reactive({
  badge: '',
  keyword: '',
  narration: '',
  visualIntent: '',
  beatCount: 8,
});
const rewriteInstruction = ref('');

const styleModalOpen = ref(false);
const styleImportForm = reactive({ name: '', rawInput: '' });
const importedStyle = ref(null);
const importedAdaptNotes = ref([]);
const stylePreviewResult = reactive({ previewFrameUrl: '', previewClipUrl: '' });

const fpsOptions = [
  { label: '30fps', value: 30 },
  { label: '60fps', value: 60 },
];
const audioModeOptions = [
  { label: '纯音乐踩点', value: 'beat_sync' },
  { label: 'AI 口播旁白', value: 'narrated' },
];
const beatCountOptions = [
  { label: '4 拍', value: 4 },
  { label: '6 拍', value: 6 },
  { label: '8 拍', value: 8 },
  { label: '12 拍', value: 12 },
  { label: '16 拍', value: 16 },
];

const activeScene = computed(() => scenes.value.find((s) => s.id === activeSceneId.value) || scenes.value[0] || null);
const activeVisualBible = computed(() => String(activeProject.value?.factBundle?.visualBible || '').trim());
const customStyles = computed(() => styles.value.filter((s) => s.userId != null));
const activeQcWarnings = computed(() => {
  const qc = activeScene.value?.qcReport;
  if (!qc || typeof qc !== 'object') return [];
  const list = [];
  const l1 = qc.level1 || qc;
  if (Array.isArray(l1?.issues)) {
    l1.issues.forEach((it) => { if (it?.message) list.push(String(it.message)); });
  }
  if (Array.isArray(l1?.warnings)) {
    l1.warnings.forEach((it) => { if (it?.message) list.push(String(it.message)); });
  }
  if (qc.level2Vlm?.feedback) list.push(String(qc.level2Vlm.feedback));
  return list.slice(0, 3);
});
const kbBlocked = computed(() => useKnowledgeBase.value && knowledgeSourceCount.value === 0);
const canCreateProject = computed(() => !kbBlocked.value && createForm.topic.trim().length > 0);

const articleOptions = computed(() =>
  (props.wb.state?.items || []).map((it) => ({ label: it.title || it.id, value: it.id }))
);
const projectSelectOptions = computed(() =>
  projects.value.map((p) => ({ label: p.title || p.topic, value: p.id }))
);
const styleSelectOptions = computed(() => [
  { label: '无', value: '' },
  ...styles.value.map((s) => ({ label: s.name, value: s.id })),
]);
const bgmSelectOptions = computed(() => [
  { label: '无', value: '' },
  ...bgmTracks.value.map((b) => ({ label: `${b.name} (${b.bpm} BPM)`, value: b.id })),
]);
const voiceSelectOptions = computed(() =>
  voices.value.map((v) => ({ label: v.label || v.id, value: v.id }))
);
const previewTabOptions = computed(() => [
  { label: '单幕预览', value: 'scene' },
  { label: '整片预览', value: 'full' },
]);
const fullPreviewVideoUrl = computed(() =>
  activeProject.value?.outputVideoUrl || activeProject.value?.previewVideoUrl || ''
);
const allScenesHavePreview = computed(() =>
  scenes.value.length > 0 && scenes.value.every((s) => Boolean(s.previewClipUrl || s.renderedClipUrl))
);
const exportDropdownOptions = computed(() => [
  { label: '导出 1080p 60fps MP4（默认）', key: 'export_60' },
  { label: '导出 1080p 30fps MP4（极速）', key: 'export_30' },
  { type: 'divider', key: 'd1' },
  { label: '下载成片 MP4', key: 'download_mp4', disabled: !activeProject.value?.outputVideoUrl },
  { label: '下载字幕 SRT', key: 'download_srt', disabled: !activeProject.value?.outputSrtUrl },
]);

function formatShotType(st) {
  const map = {
    hook_title: '开场大字',
    hero_demo: '主体特写',
    split_compare: '分屏对比',
    data_reveal: '数据图解',
    finale_punch: '定格收尾',
  };
  return map[st] || '';
}

watch(activeScene, (sc) => {
  if (!sc) return;
  sceneEdit.badge = sc.badge || '';
  sceneEdit.keyword = sc.keyword || '';
  sceneEdit.narration = sc.narration || '';
  sceneEdit.visualIntent = sc.visualIntent || '';
  sceneEdit.beatCount = sc.beatCount || 8;
});

// 登录态就绪或切回视频页时自动刷新数据（解决未登录态挂载时 401）
watch(
  () => [props.wb.auth?.user?.id, props.wb.page?.value],
  ([uid, page]) => {
    if (uid && page === 'video') {
      bootstrapVideoStudio();
    }
  }
);

function formatSceneStatus(st) {
  const map = {
    DRAFT: '草稿',
    TIMING_READY: '待预览',
    CODE_READY: '预览就绪',
    QC_WARN: '质检告警',
    QC_FAILED: '失败',
    RENDERED: '已渲染',
  };
  return map[st] || st || '草稿';
}

async function bootstrapVideoStudio() {
  if (props.wb.authRequired?.value) return;
  try {
    const [stRes, bgmRes, projRes, voiceRes] = await Promise.all([
      props.wb.request('/api/video/styles').catch(() => ({ styles: [], knowledgeSourceCount: 0 })),
      props.wb.request('/api/video/bgm').catch(() => ({ tracks: [] })),
      props.wb.request('/api/video/projects').catch(() => ({ projects: [], knowledgeSourceCount: 0 })),
      props.wb.request('/api/tts/voices').catch(() => ({ voices: [] })),
    ]);
    styles.value = stRes.styles || [];
    knowledgeSourceCount.value = Number(stRes.knowledgeSourceCount ?? projRes.knowledgeSourceCount ?? 0);
    bgmTracks.value = bgmRes.tracks || [];
    projects.value = projRes.projects || [];
    if (Array.isArray(voiceRes.voices) && voiceRes.voices.length) {
      voices.value = voiceRes.voices;
    }
  } catch (err) {
    errorMsg.value = err.message;
  }
}

function onImportArticle(itemId) {
  importItemId.value = itemId;
  const item = (props.wb.state?.items || []).find((x) => x.id === itemId);
  if (!item) return;
  createForm.topic = item.title || '';
  createForm.referenceText = (item.body || '').slice(0, 2000);
}

function onBgmChange(id) {
  const found = bgmTracks.value.find((b) => b.id === id);
  createForm.bgmBpm = found?.bpm || 120;
  createForm.bgmBeatOffsetMs = found?.beatOffsetMs || 0;
}

function triggerBgmUpload() {
  bgmFileInputRef.value?.click();
}

async function onBgmFileSelected(event) {
  const file = event.target?.files?.[0];
  if (event.target) event.target.value = '';
  if (!file) return;
  errorMsg.value = '';
  busyAction.value = 'upload_bgm';
  try {
    const fd = new FormData();
    fd.append('file', file);
    const res = await props.wb.request('/api/video/bgm/upload', {
      method: 'POST',
      body: fd,
    });
    if (res.track) {
      bgmTracks.value = [res.track, ...bgmTracks.value.filter((t) => t.id !== res.track.id)];
      createForm.bgmId = res.track.id;
      createForm.bgmBpm = res.track.bpm || 120;
      createForm.bgmBeatOffsetMs = res.track.beatOffsetMs || 0;
      props.wb.notify?.({ type: 'success', title: `已导入配乐「${res.track.name}」（${res.track.bpm} BPM）` });
    }
  } catch (err) {
    errorMsg.value = err.message;
  } finally {
    busyAction.value = '';
  }
}

function triggerStyleFileUpload() {
  styleFileInputRef.value?.click();
}

async function onStyleFileSelected(event) {
  const file = event.target?.files?.[0];
  if (event.target) event.target.value = '';
  if (!file) return;
  const text = await file.text();
  if (!styleImportForm.name.trim()) {
    styleImportForm.name = file.name.replace(/\.[^.]+$/, '').slice(0, 40);
  }
  styleImportForm.rawInput = text.slice(0, 12000);
}

function onProjectSelect(projectId) {
  if (!projectId) {
    startNewProject();
    return;
  }
  loadProjectDetail(projectId);
}

function startNewProject() {
  activeProjectId.value = null;
  activeProject.value = null;
  scenes.value = [];
  activeSceneId.value = '';
  previewTab.value = 'scene';
  errorMsg.value = '';
}

async function loadProjectDetail(projectId, { preserveError = false } = {}) {
  if (!projectId) return;
  if (!preserveError) errorMsg.value = '';
  try {
    const data = await props.wb.request(`/api/video/projects/${projectId}`);
    activeProjectId.value = projectId;
    activeProject.value = data.project;
    scenes.value = data.scenes || [];
    activeSceneId.value = scenes.value[0]?.id || '';
    exportFps.value = data.project?.targetFps === 30 ? 30 : 60;
    previewTab.value = (data.project?.outputVideoUrl || data.project?.previewVideoUrl) ? 'full' : 'scene';
  } catch (err) {
    errorMsg.value = err.message;
  }
}

async function createAndGenerateStoryboard() {
  if (!canCreateProject.value) return;
  errorMsg.value = '';
  busyAction.value = 'storyboard';
  try {
    const knowledgeMode = useKnowledgeBase.value ? 'KB' : 'NONE';
    const created = await props.wb.request('/api/video/projects', {
      method: 'POST',
      body: {
        itemId: importItemId.value,
        topic: createForm.topic.trim(),
        referenceText: createForm.referenceText.trim(),
        knowledgeMode,
        styleId: createForm.styleId || '',
        audioMode: createForm.audioMode,
        burnSubtitles: createForm.burnSubtitles,
        targetFps: exportFps.value,
        aspectRatio: '9:16',
        bgmId: createForm.bgmId || '',
        bgmBpm: createForm.bgmBpm,
        bgmBeatOffsetMs: createForm.bgmBeatOffsetMs,
        voiceId: createForm.voiceId,
      },
    });
    const proj = created.project;
    const sb = await props.wb.request(`/api/video/projects/${proj.id}/storyboard`, {
      method: 'POST',
      body: {
        knowledgeMode: proj.knowledgeMode,
        sceneCount: 4,
        synthesizeTts: proj.audioMode === 'narrated',
      },
    });
    const enrichedProj = {
      ...proj,
      factBundle: sb.factBundle || proj.factBundle || {},
      status: 'STORYBOARD_READY',
    };
    projects.value = [enrichedProj, ...projects.value.filter((p) => p.id !== proj.id)];
    activeProjectId.value = proj.id;
    activeProject.value = enrichedProj;
    scenes.value = sb.scenes || [];
    activeSceneId.value = scenes.value[0]?.id || '';
    props.wb.notify?.({ type: 'success', title: `分镜已生成（${scenes.value.length} 幕）` });
  } catch (err) {
    errorMsg.value = err.message;
  } finally {
    busyAction.value = '';
  }
}

async function handleStoryboardAction() {
  if (!activeProject.value) {
    await createAndGenerateStoryboard();
    return;
  }
  errorMsg.value = '';
  busyAction.value = 'storyboard';
  try {
    const sb = await props.wb.request(`/api/video/projects/${activeProject.value.id}/storyboard`, {
      method: 'POST',
      body: {
        knowledgeMode: activeProject.value.knowledgeMode,
        sceneCount: Math.max(3, scenes.value.length || 4),
        synthesizeTts: activeProject.value.audioMode === 'narrated',
      },
    });
    if (sb.factBundle && activeProject.value) {
      activeProject.value = { ...activeProject.value, factBundle: sb.factBundle };
    }
    scenes.value = sb.scenes || [];
    activeSceneId.value = scenes.value[0]?.id || '';
    props.wb.notify?.({ type: 'success', title: '分镜已重新生成' });
  } catch (err) {
    errorMsg.value = err.message;
  } finally {
    busyAction.value = '';
  }
}

async function saveActiveScene() {
  if (!activeScene.value) return;
  errorMsg.value = '';
  busyAction.value = 'save_scene';
  try {
    const res = await props.wb.request(`/api/video/scenes/${activeScene.value.id}`, {
      method: 'PUT',
      body: { ...sceneEdit },
    });
    const idx = scenes.value.findIndex((s) => s.id === activeScene.value.id);
    if (idx >= 0) scenes.value[idx] = res.scene;
    props.wb.notify?.({ type: 'success', title: '文案已保存' });
  } catch (err) {
    errorMsg.value = err.message;
  } finally {
    busyAction.value = '';
  }
}

async function runRegenerateSceneCode() {
  if (!activeScene.value) return;
  errorMsg.value = '';
  busyAction.value = 'scene_code';
  try {
    const res = await props.wb.request(`/api/video/scenes/${activeScene.value.id}/regenerate-code`, {
      method: 'POST',
      body: { instruction: rewriteInstruction.value.trim() },
    });
    const idx = scenes.value.findIndex((s) => s.id === activeScene.value.id);
    if (idx >= 0) scenes.value[idx] = res.scene;
    previewTab.value = 'scene';
    rewriteInstruction.value = '';
    props.wb.notify?.({
      type: res.scene?.status === 'QC_WARN' ? 'warning' : 'success',
      title: res.scene?.status === 'QC_WARN' ? '预览已生成（含质检告警）' : '单幕预览已生成',
    });
  } catch (err) {
    errorMsg.value = err.message;
  } finally {
    busyAction.value = '';
  }
}

async function awaitVideoJob(jobId, fallbackMsg = '任务执行中…') {
  jobProgress.active = true;
  jobProgress.percent = 5;
  jobProgress.message = fallbackMsg;

  let terminalStatus = '';
  let terminalError = '';
  try {
    if (typeof props.wb.streamSseGet === 'function') {
      await props.wb.streamSseGet(`/api/video/jobs/${jobId}/stream`, (_ev, data) => {
        if (!data || typeof data !== 'object') return;
        if (typeof data.progress === 'number') {
          jobProgress.percent = Math.max(0, Math.min(100, data.progress));
        }
        if (typeof data.message === 'string' && data.message.trim()) {
          jobProgress.message = data.message.trim();
        }
        if (data.status === 'DONE' || data.status === 'FAILED') {
          terminalStatus = data.status;
          terminalError = String(data.errorMessage || data.message || '');
        }
      });
    }
  } catch {
    // Fallback to snapshot polling if SSE connection closed transiently
  }

  // Verify terminal status via snapshot polling when SSE closes early
  for (let i = 0; i < 120 && !terminalStatus; i++) {
    const snap = await props.wb.request(`/api/video/jobs/${jobId}`);
    const job = snap.job || {};
    if (typeof job.progress === 'number') jobProgress.percent = job.progress;
    if (job.status === 'DONE' || job.status === 'FAILED') {
      terminalStatus = job.status;
      terminalError = String(job.errorMessage || '');
      break;
    }
    await new Promise((r) => window.setTimeout(r, 1500));
  }

  if (terminalStatus === 'FAILED') {
    throw new Error(terminalError || '后台任务执行失败，请稍后重试。');
  }
}

async function runGenerateAllScenes() {
  if (!activeProject.value) return;
  const projectId = activeProject.value.id;
  errorMsg.value = '';
  busyAction.value = 'gen_all';
  let succeeded = false;
  try {
    const res = await props.wb.request(`/api/video/projects/${projectId}/generate-all-scenes`, {
      method: 'POST',
      body: { force: false, async: true },
    });
    if (res.async && res.jobId) {
      await awaitVideoJob(res.jobId, '正在批量生成各幕动态画面并拼接整片预览…');
    } else if (Array.isArray(res.scenes)) {
      scenes.value = res.scenes;
    }
    succeeded = true;
  } catch (err) {
    errorMsg.value = err.message;
  } finally {
    jobProgress.active = false;
    busyAction.value = '';
    // Always sync latest DB state even on partial failure so already-generated scenes display immediately
    try {
      await loadProjectDetail(projectId, { preserveError: !succeeded });
      if (succeeded && (activeProject.value?.previewVideoUrl || activeProject.value?.outputVideoUrl)) {
        previewTab.value = 'full';
        props.wb.notify?.({ type: 'success', title: `全部 ${scenes.value.length} 幕与整片预览已就绪` });
      }
    } catch {
      // Preserve existing error banner
    }
  }
}

async function runBuildFullPreview() {
  if (!activeProject.value) return;
  errorMsg.value = '';
  busyAction.value = 'preview_full';
  try {
    const res = await props.wb.request(`/api/video/projects/${activeProject.value.id}/preview-full`, {
      method: 'POST',
      body: {},
    });
    if (res.project) {
      activeProject.value = res.project;
    } else if (res.previewVideoUrl) {
      activeProject.value = { ...activeProject.value, previewVideoUrl: res.previewVideoUrl };
    }
    previewTab.value = 'full';
    props.wb.notify?.({ type: 'success', title: '整片 30fps 预览已拼接完成' });
  } catch (err) {
    errorMsg.value = err.message;
  } finally {
    busyAction.value = '';
  }
}

function triggerFileDownload(url, filename) {
  if (!url) return;
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
}

async function onExportMenuSelect(key) {
  if (key === 'export_60') {
    exportFps.value = 60;
    await runRenderProject(60);
  } else if (key === 'export_30') {
    exportFps.value = 30;
    await runRenderProject(30);
  } else if (key === 'download_mp4') {
    triggerFileDownload(activeProject.value?.outputVideoUrl, 'ordo-video-1080p.mp4');
  } else if (key === 'download_srt') {
    triggerFileDownload(activeProject.value?.outputSrtUrl, 'ordo-video.srt');
  }
}

async function runSwitchProjectStyle(newStyleId) {
  if (!activeProject.value) return;
  errorMsg.value = '';
  busyAction.value = 'switch_style';
  try {
    const res = await props.wb.request(`/api/video/projects/${activeProject.value.id}/style`, {
      method: 'PUT',
      body: {
        styleId: newStyleId || '',
        previewSceneId: activeScene.value?.id || '',
      },
    });
    activeProject.value = res.project;
    scenes.value = res.scenes || scenes.value;
    props.wb.notify?.({ type: 'success', title: '已切换风格（0 Token，当前幕预览已更新）' });
  } catch (err) {
    errorMsg.value = err.message;
  } finally {
    busyAction.value = '';
  }
}

async function runRenderProject(fpsOverride) {
  if (!activeProject.value) return;
  const targetFps = (fpsOverride === 30 || fpsOverride === 60) ? fpsOverride : exportFps.value;
  exportFps.value = targetFps;
  errorMsg.value = '';
  busyAction.value = 'render';
  try {
    const res = await props.wb.request(`/api/video/projects/${activeProject.value.id}/render`, {
      method: 'POST',
      body: { fps: targetFps, async: true },
    });
    if (res.async && res.jobId) {
      await awaitVideoJob(res.jobId, `正在导出 ${targetFps}fps MP4 成片…`);
    }
    await loadProjectDetail(activeProject.value.id);
    previewTab.value = 'full';
    if (activeProject.value?.outputVideoUrl) {
      triggerFileDownload(activeProject.value.outputVideoUrl, `ordo-video-1080p-${targetFps}fps.mp4`);
    }
    props.wb.notify?.({ type: 'success', title: `MP4 成片已导出 (${targetFps}fps)` });
  } catch (err) {
    errorMsg.value = err.message;
  } finally {
    jobProgress.active = false;
    busyAction.value = '';
  }
}

async function runDeleteActiveProject() {
  if (!activeProject.value) return;
  const ok = props.wb.confirmAction
    ? await props.wb.confirmAction({
        title: '删除视频项目',
        message: `确认删除「${activeProject.value.title || activeProject.value.topic}」及其所有分镜吗？此操作不可撤销。`,
        confirmText: '确认删除',
        danger: true,
      })
    : window.confirm('确认删除当前视频项目？');
  if (!ok) return;
  errorMsg.value = '';
  busyAction.value = 'delete_project';
  try {
    const pid = activeProject.value.id;
    await props.wb.request(`/api/video/projects/${pid}`, { method: 'DELETE' });
    projects.value = projects.value.filter((p) => p.id !== pid);
    startNewProject();
    props.wb.notify?.({ type: 'success', title: '项目已删除' });
  } catch (err) {
    errorMsg.value = err.message;
  } finally {
    busyAction.value = '';
  }
}

async function runDeleteBgm(bgmId) {
  if (!bgmId) return;
  errorMsg.value = '';
  busyAction.value = 'delete_bgm';
  try {
    await props.wb.request(`/api/video/bgm/${bgmId}`, { method: 'DELETE' });
    bgmTracks.value = bgmTracks.value.filter((b) => b.id !== bgmId);
    if (createForm.bgmId === bgmId) {
      createForm.bgmId = '';
      createForm.bgmBpm = 120;
      createForm.bgmBeatOffsetMs = 0;
    }
    props.wb.notify?.({ type: 'success', title: '配乐已删除' });
  } catch (err) {
    errorMsg.value = err.message;
  } finally {
    busyAction.value = '';
  }
}

async function runDeleteStyle(styleId) {
  if (!styleId) return;
  errorMsg.value = '';
  busyAction.value = 'delete_style';
  try {
    await props.wb.request(`/api/video/styles/${styleId}`, { method: 'DELETE' });
    styles.value = styles.value.filter((s) => s.id !== styleId);
    if (createForm.styleId === styleId) createForm.styleId = '';
    if (importedStyle.value?.id === styleId) importedStyle.value = null;
    props.wb.notify?.({ type: 'success', title: '自定义风格已删除' });
  } catch (err) {
    errorMsg.value = err.message;
  } finally {
    busyAction.value = '';
  }
}

async function selectAndCloseStyle(styleId) {
  styleModalOpen.value = false;
  if (activeProject.value) {
    await runSwitchProjectStyle(styleId);
  } else {
    createForm.styleId = styleId;
  }
}

function openStyleModal() {
  importedStyle.value = null;
  importedAdaptNotes.value = [];
  stylePreviewResult.previewFrameUrl = '';
  stylePreviewResult.previewClipUrl = '';
  styleModalOpen.value = true;
}

async function runImportStyle() {
  errorMsg.value = '';
  busyAction.value = 'compile_style';
  try {
    const res = await props.wb.request('/api/video/styles/import', {
      method: 'POST',
      body: {
        name: styleImportForm.name.trim() || '自定义风格',
        rawInput: styleImportForm.rawInput.trim(),
      },
    });
    importedStyle.value = res.style;
    importedAdaptNotes.value = res.adaptNotes || [];
    styles.value = [res.style, ...styles.value.filter((s) => s.id !== res.style.id)];
    props.wb.notify?.({ type: 'success', title: '风格编译完成' });
  } catch (err) {
    errorMsg.value = err.message;
  } finally {
    busyAction.value = '';
  }
}

async function saveEditedStyle() {
  if (!importedStyle.value) return;
  busyAction.value = 'compile_style';
  try {
    const res = await props.wb.request(`/api/video/styles/${importedStyle.value.id}`, {
      method: 'PUT',
      body: {
        name: importedStyle.value.name,
        compiledStyleMarkdown: importedStyle.value.compiledStyleMarkdown,
      },
    });
    importedStyle.value = res.style;
    props.wb.notify?.({ type: 'success', title: '风格已更新' });
  } catch (err) {
    errorMsg.value = err.message;
  } finally {
    busyAction.value = '';
  }
}

async function runPreviewImportedStyle() {
  if (!importedStyle.value) return;
  busyAction.value = 'preview_style';
  try {
    const res = await props.wb.request(`/api/video/styles/${importedStyle.value.id}/preview`, {
      method: 'POST',
      body: {},
    });
    stylePreviewResult.previewFrameUrl = res.previewFrameUrl || '';
    stylePreviewResult.previewClipUrl = res.previewClipUrl || '';
    props.wb.notify?.({ type: 'success', title: '5 秒试妆已生成' });
  } catch (err) {
    errorMsg.value = err.message;
  } finally {
    busyAction.value = '';
  }
}

async function useImportedStyle() {
  if (importedStyle.value) {
    await selectAndCloseStyle(importedStyle.value.id);
    return;
  }
  styleModalOpen.value = false;
}

onMounted(() => {
  bootstrapVideoStudio();
});
</script>

<style scoped>
.vp-page {
  display: flex;
  flex-direction: column;
  width: 100%;
  max-width: 1320px;
  margin: 0 auto;
  padding: 16px 22px 24px;
  gap: 14px;
  min-height: calc(100vh - 20px);
  box-sizing: border-box;
}
.vp-topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 10px 16px;
}
.vp-topbar-group {
  display: flex;
  align-items: center;
  gap: 8px;
}
.vp-select-project {
  width: 240px;
}
.vp-select-fps {
  width: 92px;
}
.vp-select-style-top {
  width: 156px;
}
.vp-split-arrow {
  padding: 0 8px !important;
}
.vp-shot-pill {
  font-size: 10.5px;
  padding: 1px 6px;
  border-radius: 999px;
  background: var(--accent-soft, rgba(245, 158, 11, 0.14));
  color: var(--accent-text, #b45309);
}
.vp-pane-head-ops {
  display: flex;
  align-items: center;
  gap: 6px;
}
.vp-visual-bible {
  padding: 8px 12px;
  font-size: 12px;
  line-height: 1.5;
  color: var(--text-secondary);
  background: var(--accent-soft, rgba(245, 158, 11, 0.08));
  border-bottom: 1px solid var(--border-subtle, rgba(0, 0, 0, 0.08));
}
.vp-select-article {
  width: 220px;
}
.vp-error-bar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 10px 14px;
  border-radius: 10px;
  background: rgba(239, 68, 68, 0.12);
  color: #dc2626;
  margin: 0;
  font-size: 13px;
}
.vp-icon-close {
  border: none;
  background: transparent;
  cursor: pointer;
  font-size: 18px;
  color: inherit;
  line-height: 1;
}
.vp-create-wrap {
  width: 100%;
}
.vp-create-card {
  width: 100%;
  padding: 22px 24px;
  display: flex;
  flex-direction: column;
  gap: 18px;
}
.vp-create-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding-bottom: 14px;
  border-bottom: 1px solid var(--border-subtle, rgba(0, 0, 0, 0.08));
}
.vp-create-title {
  margin: 0;
  font-size: 17px;
  font-weight: 650;
}
.vp-create-head-actions {
  display: flex;
  align-items: center;
  gap: 16px;
  flex-wrap: wrap;
}
.vp-kb-switch {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  font-weight: 500;
  color: var(--text-primary);
  cursor: pointer;
}
.vp-kb-count {
  font-size: 12px;
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--accent-soft, rgba(245, 158, 11, 0.14));
  color: var(--accent-text, #b45309);
}
.vp-kb-count.empty {
  background: rgba(239, 68, 68, 0.14);
  color: #dc2626;
}
.vp-create-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.55fr) minmax(300px, 1fr);
  gap: 24px;
  align-items: start;
}
.vp-col-main, .vp-col-side {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.vp-field {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.vp-field label {
  font-size: 13px;
  font-weight: 550;
  color: var(--text-secondary);
}
.vp-field-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.vp-field-ops {
  display: flex;
  align-items: center;
  gap: 10px;
}
.vp-progress-bar {
  padding: 10px 16px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.vp-progress-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 13px;
}
.vp-progress-msg {
  color: var(--text-primary);
}
.vp-progress-pct {
  color: var(--accent-text, #b45309);
  font-variant-numeric: tabular-nums;
}
.vp-progress-track {
  height: 6px;
  border-radius: 999px;
  background: rgba(148, 163, 184, 0.22);
  overflow: hidden;
}
.vp-progress-fill {
  height: 100%;
  border-radius: 999px;
  background: var(--accent, #f59e0b);
  transition: width 0.25s ease;
}
.vp-custom-style-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding-top: 8px;
  border-top: 1px solid var(--border-subtle, rgba(0, 0, 0, 0.08));
}
.vp-custom-style-list label {
  font-size: 12px;
  color: var(--text-secondary);
}
.vp-custom-style-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 6px 10px;
  border-radius: 8px;
  background: rgba(148, 163, 184, 0.08);
  font-size: 13px;
}
.vp-inline-switch {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  color: var(--text-secondary);
  padding-top: 2px;
}
.vp-side-foot {
  margin-top: 8px;
}
.vp-studio-grid {
  display: grid;
  grid-template-columns: 320px minmax(340px, 1fr) 320px;
  gap: 14px;
  flex: 1;
  min-height: 620px;
}
.vp-pane {
  display: flex;
  flex-direction: column;
  padding: 0;
  overflow: hidden;
}
.vp-pane-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 14px;
  border-bottom: 1px solid var(--border-subtle, rgba(0, 0, 0, 0.08));
  font-size: 13.5px;
}
.vp-pill {
  font-size: 11.5px;
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--accent-soft, rgba(245, 158, 11, 0.14));
  color: var(--accent-text, #b45309);
}
.vp-scenes-scroll {
  padding: 10px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  overflow-y: auto;
  flex: 1;
}
.vp-scene-card {
  padding: 10px 12px;
  border-radius: 12px;
  border: 1px solid var(--border-subtle, rgba(0, 0, 0, 0.08));
  cursor: pointer;
  display: flex;
  flex-direction: column;
  gap: 4px;
  transition: border-color 0.15s ease;
}
.vp-scene-card.active {
  border-color: var(--accent, #f59e0b);
  background: var(--accent-soft, rgba(245, 158, 11, 0.08));
}
.vp-scene-card.warn {
  border-color: #f59e0b;
}
.vp-scene-head {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
}
.vp-scene-idx {
  font-weight: 700;
}
.vp-scene-dur {
  margin-left: auto;
  color: var(--text-secondary);
}
.vp-status-pill {
  font-size: 11px;
  padding: 1px 7px;
  border-radius: 999px;
  background: rgba(100, 116, 139, 0.14);
}
.vp-status-pill.st-code_ready, .vp-status-pill.st-rendered {
  background: rgba(16, 185, 129, 0.16);
  color: #059669;
}
.vp-status-pill.st-qc_warn {
  background: rgba(245, 158, 11, 0.2);
  color: #d97706;
  font-weight: 700;
}
.vp-scene-kw {
  font-weight: 650;
  font-size: 13.5px;
}
.vp-scene-nar {
  margin: 0;
  font-size: 12px;
  color: var(--text-secondary);
  line-height: 1.45;
}
.vp-scene-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 2px;
}
.vp-mini-tag {
  font-size: 11px;
  padding: 1px 6px;
  border-radius: 6px;
  background: rgba(148, 163, 184, 0.14);
  color: var(--text-secondary);
}
.vp-stage-wrap {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 16px;
  gap: 12px;
  overflow-y: auto;
}
.vp-phone-frame {
  width: 280px;
  aspect-ratio: 9 / 16;
  border-radius: 20px;
  overflow: hidden;
  background: #0b1120;
  border: 1.5px solid rgba(148, 163, 184, 0.24);
  display: flex;
  align-items: center;
  justify-content: center;
}
.vp-video-el {
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.vp-stage-empty {
  display: flex;
  align-items: center;
  justify-content: center;
}
.vp-kf-strip {
  display: flex;
  gap: 8px;
  justify-content: center;
}
.vp-kf-thumb {
  width: 72px;
  aspect-ratio: 9 / 16;
  object-fit: cover;
  border-radius: 8px;
  border: 1px solid var(--border-subtle);
}
.vp-qc-warn-box {
  padding: 8px 12px;
  border-radius: 10px;
  background: rgba(245, 158, 11, 0.14);
  color: #b45309;
  font-size: 12px;
}
.vp-inspector {
  padding: 14px;
  display: flex;
  flex-direction: column;
  gap: 12px;
  overflow-y: auto;
}
.vp-divider {
  border: none;
  border-top: 1px solid var(--border-subtle, rgba(0, 0, 0, 0.08));
  margin: 2px 0;
}
.vp-modal-card {
  width: min(640px, 94vw);
  max-height: 86vh;
  overflow-y: auto;
  border-radius: 16px;
  background: var(--surface-elevated, #ffffff);
  color: var(--text-primary);
  padding: 18px 20px;
  box-shadow: 0 20px 60px rgba(0, 0, 0, 0.25);
}
.vp-modal-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 14px;
}
.vp-modal-head h3 {
  margin: 0;
  font-size: 16px;
}
.vp-modal-head-ops {
  display: flex;
  align-items: center;
  gap: 10px;
}
.vp-modal-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.vp-btn-row {
  display: flex;
  gap: 8px;
  align-items: center;
}
.vp-adapt-box {
  padding: 8px 12px;
  border-radius: 10px;
  background: rgba(245, 158, 11, 0.12);
  font-size: 12px;
  line-height: 1.5;
}
.vp-tryon-preview {
  display: flex;
  gap: 12px;
  align-items: center;
}
.vp-tryon-img, .vp-tryon-video {
  width: 136px;
  aspect-ratio: 9 / 16;
  border-radius: 10px;
  object-fit: cover;
  background: #0b1120;
}
@media (max-width: 960px) {
  .vp-create-grid, .vp-studio-grid {
    grid-template-columns: 1fr;
  }
}
</style>
