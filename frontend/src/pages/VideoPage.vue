<template>
  <section id="page-video" class="vp-page" aria-labelledby="video-title">
    <h1 id="video-title" class="sr-only" tabindex="-1">{{ wb.l('视频制作', 'Video Studio') }}</h1>

    <!-- 顶栏：极简单行（项目管理 + 设置抽屉 + 导出） -->
    <header class="vp-topbar ios-card">
      <div class="vp-topbar-group vp-topbar-left">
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
      </div>

      <div class="vp-topbar-group vp-topbar-right">
        <n-button
          id="video-settings-drawer-btn"
          size="small"
          secondary
          :disabled="busy"
          @click="settingsDrawerOpen = true"
        >
          <span>生成设置</span>
          <span v-if="activeStyleName" class="vp-btn-meta">{{ activeStyleName }}</span>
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

    <div v-if="errorMsg" id="video-error" class="vp-error-bar" role="alert">
      <div class="vp-error-main">
        <span class="vp-error-text">{{ errorMsg }}</span>
        <div v-if="errorRecoveryActions.length" class="vp-recovery-actions">
          <n-button
            v-for="act in errorRecoveryActions"
            :key="act.key"
            size="tiny"
            :type="act.primary ? 'primary' : 'default'"
            secondary
            :disabled="busy"
            @click="runRecoveryAction(act.key)"
          >
            {{ act.label }}
          </n-button>
        </div>
      </div>
      <button type="button" class="vp-icon-close" @click="clearErrorState">×</button>
    </div>

    <!-- 实时任务进度条（覆盖异步 SSE 与同步 LLM 请求，统一支持停止生成） -->
    <div v-if="jobProgress.active" id="video-progress-bar" class="vp-progress-bar ios-card" role="status" aria-live="polite">
      <div class="vp-progress-top">
        <span class="vp-progress-msg">{{ jobProgress.message }}</span>
        <div class="vp-progress-right">
          <strong v-if="!jobProgress.indeterminate" class="vp-progress-pct">{{ jobProgress.percent }}%</strong>
          <n-button
            id="video-stop-btn"
            size="tiny"
            type="error"
            secondary
            :loading="jobProgress.cancelling"
            :disabled="jobProgress.cancelling"
            @click="stopActiveVideoTask"
          >
            {{ jobProgress.cancelling ? '停止中…' : '停止生成' }}
          </n-button>
        </div>
      </div>
      <div class="vp-progress-track">
        <div
          class="vp-progress-fill"
          :class="{ indeterminate: jobProgress.indeterminate }"
          :style="jobProgress.indeterminate ? undefined : { width: `${jobProgress.percent}%` }"
        />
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

    <!-- 新建视频工作区 -->
    <div v-if="!activeProject" class="vp-create-wrap">
      <div class="vp-create-card ios-card">
        <div class="vp-create-head">
          <div class="vp-create-title-row">
            <h2 class="vp-create-title">{{ wb.l('新建视频', 'New Video') }}</h2>
          </div>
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
          <!-- 左：选题、可选表达倾向与参考素材 -->
          <div class="vp-col-main">
            <div class="vp-field">
              <label for="video-topic-input">视频选题</label>
              <n-input
                v-model:value="createForm.topic"
                :input-props="{ id: 'video-topic-input', maxlength: 200 }"
                placeholder="输入想讲的主题或观点"
                :disabled="busy"
              />
            </div>

            <div class="vp-field">
              <label>画面画法</label>
              <div id="video-visual-mode-chips" class="vp-chip-row" role="radiogroup" aria-label="画面画法">
                <button
                  v-for="opt in visualModeOptions"
                  :key="opt.value"
                  type="button"
                  role="radio"
                  :aria-checked="createForm.visualMode === opt.value"
                  class="vp-dir-chip"
                  :class="{ active: createForm.visualMode === opt.value }"
                  :disabled="busy"
                  @click="createForm.visualMode = opt.value"
                >
                  {{ opt.label }}
                </button>
              </div>
              <n-input
                v-model:value="createForm.directionNote"
                :input-props="{ id: 'video-direction-input', maxlength: 240 }"
                size="small"
                clearable
                placeholder="补充画面或讲法要求（选填）"
                :disabled="busy"
              />
            </div>

            <div class="vp-field vp-field-grow">
              <label>参考素材（选填）</label>
              <n-input
                v-model:value="createForm.referenceText"
                type="textarea"
                :autosize="{ minRows: 6, maxRows: 11 }"
                placeholder="粘贴提纲、正文或数据"
                :disabled="busy"
              />
            </div>
          </div>

          <!-- 右：可视化风格卡与合并后的背景声音 -->
          <div class="vp-col-side">
            <div class="vp-field">
              <div class="vp-field-head">
                <label>视觉风格</label>
                <n-button id="video-open-style-modal-btn" text size="tiny" type="primary" :disabled="busy" @click="openStyleModal">
                  + 自定义风格
                </n-button>
              </div>
              <div id="video-style-grid" class="vp-style-grid" role="radiogroup" aria-label="视觉风格">
                <button
                  type="button"
                  role="radio"
                  :aria-checked="!createForm.styleId"
                  class="vp-style-card"
                  :class="{ active: !createForm.styleId }"
                  :disabled="busy"
                  @click="createForm.styleId = ''"
                >
                  <span class="vp-style-swatch vp-style-swatch-auto" aria-hidden="true">
                    <span class="vp-swatch-auto-dot" />
                  </span>
                  <span class="vp-style-name">AI 自动匹配</span>
                </button>
                <button
                  v-for="st in styles"
                  :key="st.id"
                  type="button"
                  role="radio"
                  :aria-checked="createForm.styleId === st.id"
                  class="vp-style-card"
                  :class="{ active: createForm.styleId === st.id }"
                  :disabled="busy"
                  @click="createForm.styleId = st.id"
                >
                  <span class="vp-style-swatch" :style="getStyleSwatchBg(st)" aria-hidden="true">
                    <span class="vp-swatch-card" :style="getStyleSwatchCard(st)">
                      <span class="vp-swatch-line" :style="getStyleSwatchInk(st)" />
                      <span class="vp-swatch-bar" :style="getStyleSwatchAccent(st)" />
                    </span>
                  </span>
                  <span class="vp-style-name">{{ st.name }}</span>
                </button>
              </div>
            </div>

            <div class="vp-field">
              <label>背景声音</label>
              <div id="video-audio-mode-picker" class="vp-audio-seg" role="radiogroup" aria-label="背景声音">
                <button
                  v-for="opt in audioModeOptions"
                  :key="opt.value"
                  type="button"
                  role="radio"
                  :aria-checked="createForm.audioMode === opt.value"
                  class="vp-audio-seg-btn"
                  :class="{ active: createForm.audioMode === opt.value }"
                  :disabled="busy"
                  @click="onAudioModeChange(opt.value)"
                >
                  {{ opt.label }}
                </button>
              </div>
            </div>

            <div v-if="createForm.audioMode === 'beat_sync'" class="vp-field">
              <div class="vp-field-head">
                <label>选择配乐</label>
                <div class="vp-field-ops">
                  <n-button
                    v-if="createForm.bgmId && !createForm.bgmId.startsWith('pulse-') && !createForm.bgmId.startsWith('data-') && !createForm.bgmId.startsWith('warm-')"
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
                    + 上传 MP3
                  </n-button>
                </div>
              </div>
              <n-select
                id="video-bgm-select"
                v-model:value="createForm.bgmId"
                :options="bgmSelectOptions"
                :disabled="busy"
                @update:value="onBgmChange"
              />
            </div>

            <div class="vp-side-foot">
              <n-button
                id="video-start-create-btn"
                type="primary"
                block
                :loading="busyAction === 'concepts'"
                :disabled="!canCreateProject || busy"
                @click="createAndFindConcepts"
              >
                规划分镜结构
              </n-button>
              <n-button
                id="video-quick-storyboard-btn"
                size="small"
                quaternary
                block
                :loading="busyAction === 'storyboard'"
                :disabled="!canCreateProject || busy"
                @click="createAndGenerateStoryboard"
              >
                跳过规划，直接出分镜
              </n-button>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- 已有项目：轻量 4 步导演条 + 动态工作台 -->
    <template v-else>
      <div v-if="isLandscapeCinema" class="vp-stepper-wrap">
        <nav class="vp-stepper" aria-label="制作流程">
          <button
            type="button"
            class="vp-step-item"
            :class="{ active: studioStep === 'concepts', done: conceptMetaphorsDraft.length > 0 }"
            @click="studioStep = 'concepts'"
          >
            <span v-if="conceptMetaphorsDraft.length > 0 && studioStep !== 'concepts'" class="vp-step-dot" aria-hidden="true" />
            <span>论点与图表</span>
          </button>
          <button
            type="button"
            class="vp-step-item"
            :class="{ active: studioStep === 'storyboard', done: scenes.length > 0 && studioStep !== 'storyboard' }"
            :disabled="scenes.length === 0"
            @click="focusStoryboardStep"
          >
            <span v-if="scenes.length > 0 && studioStep !== 'storyboard'" class="vp-step-dot" aria-hidden="true" />
            <span>段落分镜 ({{ scenes.length }})</span>
          </button>
          <button
            type="button"
            class="vp-step-item"
            :class="{ active: studioStep === 'sample', done: activeProject.sampleApproved }"
            :disabled="scenes.length === 0"
            @click="focusFirstSample"
          >
            <span v-if="activeProject.sampleApproved && studioStep !== 'sample'" class="vp-step-dot" aria-hidden="true" />
            <span>30s 样片验收</span>
          </button>
          <button
            type="button"
            class="vp-step-item"
            :class="{ active: studioStep === 'export', done: Boolean(activeProject.outputVideoUrl) }"
            :disabled="scenes.length === 0"
            @click="openFullPreviewTab"
          >
            <span v-if="activeProject.outputVideoUrl && studioStep !== 'export'" class="vp-step-dot" aria-hidden="true" />
            <span>全片与导出</span>
          </button>
        </nav>
      </div>

      <!-- Step 1 视图：分段结构与视觉形式确认/编辑 -->
      <div v-if="isLandscapeCinema && (studioStep === 'concepts' || scenes.length === 0)" class="vp-concepts-panel ios-card">
        <div class="vp-concepts-head">
          <div>
            <h2 class="vp-create-title">{{ activeProject.title || activeProject.topic }}</h2>
            <p v-if="conceptsMeta.oneLineThesis" class="vp-thesis-line">{{ conceptsMeta.oneLineThesis }}</p>
          </div>
          <div class="vp-concepts-actions">
            <n-select
              id="video-concepts-style-select"
              :value="activeProject.styleId || ''"
              size="small"
              style="width: 176px;"
              :options="styleSelectOptions"
              :disabled="busy"
              @update:value="runSwitchProjectStyle"
            />
            <n-button id="video-regen-concepts-btn" size="small" secondary :loading="busyAction === 'concepts'" :disabled="busy" @click="runGenerateConcepts">
              重新规划
            </n-button>
            <n-button size="small" secondary :loading="busyAction === 'save_concepts'" :disabled="busy" @click="runSaveConcepts">
              保存修改
            </n-button>
            <n-button
              id="video-confirm-concepts-btn"
              size="small"
              type="primary"
              :loading="busyAction === 'storyboard'"
              :disabled="busy"
              @click="confirmConceptsAndStoryboard"
            >
              生成分镜 →
            </n-button>
          </div>
        </div>

        <div class="vp-concepts-regen-bar">
          <n-input
            id="video-concepts-direction-input"
            v-model:value="conceptsDirectionHint"
            size="small"
            clearable
            :disabled="busy"
            placeholder="输入想调整的方向或切角（选填）"
            @keyup.enter="runGenerateConcepts"
          />
          <span v-if="lockedConceptCount > 0" class="vp-concepts-lock-pill">
            已锁定 {{ lockedConceptCount }} 项
          </span>
        </div>

        <div v-if="conceptHistoryList.length > 0" id="video-concepts-history-bar" class="vp-concepts-history-bar">
          <span class="vp-concepts-history-label">历史方案</span>
          <span class="vp-concepts-ver-pill active">v{{ currentConceptVersion }}</span>
          <button
            v-for="(hist, hIdx) in conceptHistoryList"
            :key="`${hist.version}-${hIdx}`"
            type="button"
            class="vp-concepts-ver-pill"
            :disabled="busy"
            @click="restoreConceptHistory(hIdx)"
          >
            v{{ hist.version || (hIdx + 1) }}
            <span v-if="hist.conceptMetaphors?.[0]?.everydayMetaphor" class="vp-concepts-ver-preview">
              · {{ String(hist.conceptMetaphors[0].everydayMetaphor).slice(0, 12) }}
            </span>
          </button>
        </div>

        <div class="vp-concepts-bible-row">
          <div class="vp-field">
            <label>全片视觉基调</label>
            <n-input v-model:value="conceptsVisualBible" type="textarea" :autosize="{ minRows: 2, maxRows: 4 }" size="small" />
          </div>
          <div v-if="conceptsMeta.ahaMoment" class="vp-aha-box">
            <strong>核心反转：</strong>{{ conceptsMeta.ahaMoment }}
          </div>
        </div>

        <div class="vp-metaphor-grid">
          <article
            v-for="(item, idx) in conceptMetaphorsDraft"
            :key="idx"
            class="vp-metaphor-card"
            :class="{ locked: Boolean(item.locked) }"
          >
            <div class="vp-metaphor-head">
              <span class="vp-scene-idx">#{{ idx + 1 }}</span>
              <div class="vp-metaphor-head-ops">
                <button
                  type="button"
                  class="vp-metaphor-lock-btn"
                  :class="{ active: Boolean(item.locked) }"
                  :disabled="busy"
                  @click="item.locked = !item.locked"
                >
                  {{ item.locked ? '已锁定' : '锁定' }}
                </button>
                <n-button text size="tiny" type="error" :disabled="busy" @click="removeMetaphor(idx)">删除</n-button>
              </div>
            </div>
            <div class="vp-field">
              <label>本段论点</label>
              <n-input v-model:value="item.concept" size="small" placeholder="本段核心观点" />
            </div>
            <div class="vp-field">
              <label>画面画法</label>
              <n-select
                v-model:value="item.visualMode"
                size="small"
                :options="segmentVisualModeOptions"
                :disabled="busy"
              />
            </div>
            <div class="vp-field">
              <label>视觉演法</label>
              <n-input v-model:value="item.everydayMetaphor" size="small" placeholder="如：俯视公路车流刹车波 / 白板逐笔草图 / 全屏巨型大字" />
            </div>
            <div class="vp-field">
              <label>核心内容</label>
              <n-input v-model:value="item.visualAnchor" size="small" placeholder="要上屏的数字、步骤或对比项" />
            </div>
            <div class="vp-field">
              <label>亮点 / 反转</label>
              <n-input v-model:value="item.whyItClicks" type="textarea" :autosize="{ minRows: 2, maxRows: 3 }" size="small" />
            </div>
          </article>
          <button type="button" class="vp-metaphor-add" :disabled="busy" @click="addMetaphor">+ 添加段落</button>
        </div>
      </div>

      <!-- Steps 2–4 主工作台：顶部段落切换条 + 左右双宽栏 -->
      <div v-else class="vp-studio-shell">
        <!-- 顶部横向段落切换条（替代原左栏） -->
        <div class="vp-scene-bar ios-card">
          <div id="video-scenes-list" class="vp-scene-strip" role="tablist" aria-label="视频段落列表">
            <button
              v-for="scene in scenes"
              :key="scene.id"
              type="button"
              role="tab"
              :aria-selected="activeSceneId === scene.id"
              class="vp-scene-pill"
              :class="{ active: activeSceneId === scene.id, warn: scene.status === 'QC_WARN' }"
              @click="activeSceneId = scene.id"
            >
              <span class="vp-scene-pill-idx">#{{ scene.sceneOrder }}</span>
              <span class="vp-scene-pill-title">{{ scene.keyword || scene.badge || `第 ${scene.sceneOrder} 段` }}</span>
              <span class="vp-scene-pill-dur">{{ Number(scene.durationSec || 4).toFixed(1) }}s</span>
              <span
                class="vp-status-dot"
                :class="'st-' + (scene.status || 'DRAFT').toLowerCase()"
                :title="formatSceneStatus(scene.status)"
              />
              <span v-if="isLandscapeCinema && scene.sceneOrder === 1 && !activeProject.sampleApproved" class="vp-shot-pill">
                样片
              </span>
            </button>
          </div>

          <div class="vp-scene-bar-ops">
            <n-button
              v-if="activeVisualBible"
              size="tiny"
              quaternary
              @click="visualBibleExpanded = !visualBibleExpanded"
            >
              视觉主线 {{ visualBibleExpanded ? '▴' : '▾' }}
            </n-button>
            <n-button
              v-if="isLandscapeCinema && !activeProject.sampleApproved && scenes.length > 1 && !firstSceneHasPreview"
              id="video-gen-sample-btn"
              size="small"
              type="primary"
              :loading="busyAction === 'gen_sample'"
              :disabled="busy"
              @click="runGenerateFirstSample"
            >
              先出第 1 段样片
            </n-button>
            <n-button
              v-else-if="isLandscapeCinema && !activeProject.sampleApproved && scenes.length > 1 && firstSceneHasPreview"
              id="video-approve-sample-btn"
              size="small"
              type="primary"
              :loading="busyAction === 'gen_all'"
              :disabled="busy"
              @click="approveAndGenerateAll"
            >
              画风满意，生成全片
            </n-button>
            <n-button
              v-else
              id="video-gen-all-scenes-btn"
              size="small"
              type="primary"
              secondary
              :loading="busyAction === 'gen_all'"
              :disabled="busy || !scenes.length"
              @click="runGenerateAllScenes"
            >
              生成全部画面
            </n-button>
          </div>
        </div>

        <!-- 可折叠视觉主线说明 -->
        <div v-if="activeVisualBible && visualBibleExpanded" class="vp-visual-bible-drawer ios-card">
          <div class="vp-visual-bible-text">
            <strong>{{ activeStyleName || '视觉基调' }}：</strong>
            <span>{{ activeVisualBible }}</span>
          </div>
          <button type="button" class="vp-icon-close" aria-label="收起视觉主线" @click="visualBibleExpanded = false">×</button>
        </div>

        <!-- 道具重绘后的旧段落同步提示条 -->
        <div v-if="propSyncUnlinkedScenes.length" id="video-props-sync-bar" class="vp-props-sync-bar ios-card">
          <div class="vp-props-sync-text">
            <strong>新道具已就绪：</strong>
            <span>{{ propSyncUnlinkedScenes.map((s) => `第 ${s.sceneOrder} 段`).join('、') }}尚未同步。</span>
          </div>
          <div class="vp-props-sync-ops">
            <n-button
              id="video-sync-props-scenes-btn"
              size="tiny"
              type="primary"
              :loading="busyAction === 'sync_props'"
              :disabled="busy"
              @click="runSyncPropsToScenes()"
            >
              同步旧段落 ({{ propSyncUnlinkedScenes.length }})
            </n-button>
            <button type="button" class="vp-icon-close" aria-label="关闭同步提示" @click="propSyncUnlinkedScenes = []">×</button>
          </div>
        </div>

        <!-- 左右双宽栏主体 -->
        <div class="vp-studio-dual">
          <!-- 左宽栏：大预览舞台（单段视频 / 6 帧抽查 / 整片预览） -->
          <section class="vp-pane vp-stage-pane ios-card">
            <div class="vp-pane-head">
              <div class="vp-stage-title-group">
                <strong>
                  {{
                    previewTab === 'full'
                      ? (activeProject.outputVideoUrl ? '整片成片 (1080p)' : '整片预览 (30fps)')
                      : (activeScene
                        ? `第 ${activeScene.sceneOrder} ${isLandscapeCinema ? '段' : '幕'} · ${activeScene.keyword || activeScene.badge || ''}`
                        : '预览')
                  }}
                </strong>
                <span v-if="previewTab !== 'full' && activeScene" class="vp-status-pill" :class="'st-' + (activeScene.status || 'DRAFT').toLowerCase()">
                  {{ formatSceneStatus(activeScene.status) }}
                </span>
                <span
                  v-if="previewTab !== 'full' && activeSceneVlmDegraded"
                  id="video-vlm-degraded-tag"
                  class="vp-mini-tag vp-tag-vlm-degraded"
                  :title="activeSceneVlmDegradedReason"
                >
                  审片未触发
                </span>
                <span v-if="previewTab !== 'full' && activePreviewSnapshot" class="vp-mini-tag vp-tag-hist-view">
                  历史 v{{ activePreviewSnapshot.codeVersion ?? ((previewingHistoryIndex ?? 0) + 1) }}
                </span>
                <span v-else-if="previewTab !== 'full' && activeScene?.codeVersion > 1" class="vp-mini-tag">
                  v{{ activeScene.codeVersion }}
                </span>
              </div>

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
                <n-button
                  v-if="activeScene?.codeContent && previewTab !== 'full'"
                  id="video-vlm-refine-btn"
                  size="tiny"
                  secondary
                  type="primary"
                  :loading="busyAction === 'vlm_refine'"
                  :disabled="busy"
                  @click="openVlmRefineModal"
                >
                  AI 看图精修
                </n-button>
                <div class="vp-seg-tabs" role="tablist" aria-label="预览模式切换">
                  <button
                    type="button"
                    role="tab"
                    :aria-selected="previewTab === 'scene'"
                    class="vp-seg-tab"
                    :class="{ active: previewTab === 'scene' }"
                    @click="previewTab = 'scene'"
                  >
                    {{ isLandscapeCinema ? '单段视频' : '单幕视频' }}
                  </button>
                  <button
                    v-if="hasContactSheet"
                    type="button"
                    role="tab"
                    :aria-selected="previewTab === 'sheet'"
                    class="vp-seg-tab"
                    :class="{ active: previewTab === 'sheet' }"
                    @click="previewTab = 'sheet'"
                  >
                    6 帧抽查
                  </button>
                  <button
                    type="button"
                    role="tab"
                    :aria-selected="previewTab === 'full'"
                    class="vp-seg-tab"
                    :class="{ active: previewTab === 'full' }"
                    @click="previewTab = 'full'"
                  >
                    整片预览
                  </button>
                </div>
              </div>
            </div>

            <div class="vp-stage-wrap">
              <!-- 历史版本只读预览条 -->
              <div v-if="previewTab !== 'full' && activePreviewSnapshot" id="video-history-preview-banner" class="vp-history-preview-banner">
                <div class="vp-history-preview-text">
                  <strong>历史版本 v{{ activePreviewSnapshot.codeVersion ?? ((previewingHistoryIndex ?? 0) + 1) }}</strong>
                  <span v-if="activePreviewSnapshot.instruction"> · {{ activePreviewSnapshot.instruction }}</span>
                </div>
                <div class="vp-history-preview-ops">
                  <n-button id="video-exit-history-preview-btn" size="tiny" secondary @click="previewingHistoryIndex = null">
                    回到当前版
                  </n-button>
                  <n-button
                    id="video-apply-history-preview-btn"
                    size="tiny"
                    type="primary"
                    :loading="busyAction === 'rollback'"
                    :disabled="busy"
                    @click="runRollbackSceneCode(activePreviewSnapshot.historyIndex ?? previewingHistoryIndex)"
                  >
                    恢复此版
                  </n-button>
                </div>
              </div>

              <!-- Tab: 单段视频 / 整片预览 -->
              <template v-if="previewTab === 'scene' || previewTab === 'full'">
                <div :class="isLandscapeCinema ? 'vp-cinema-frame' : 'vp-phone-frame'">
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
                      v-else-if="isLandscapeCinema && !activeProject.sampleApproved && scenes.length > 1"
                      size="small"
                      type="primary"
                      :loading="busyAction === 'gen_sample'"
                      :disabled="busy"
                      @click="runGenerateFirstSample"
                    >
                      先生成第 1 段样片验收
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
                    v-else-if="displayedPreviewClipUrl"
                    ref="sceneVideoRef"
                    :key="displayedPreviewClipUrl + '_' + (activePreviewSnapshot ? ('hist_' + previewingHistoryIndex) : ('cur_' + (activeScene?.codeVersion || 1) + '_' + (activeScene?.updatedAt || '')))"
                    :src="displayedPreviewClipUrl"
                    controls
                    playsinline
                    class="vp-video-el"
                    @loadedmetadata="onSceneVideoLoaded"
                    @timeupdate="onSceneVideoTimeUpdate"
                    @seeked="onSceneVideoTimeUpdate"
                  />
                  <div v-else-if="activePreviewSnapshot" class="vp-stage-empty">
                    <div class="vp-stage-empty-ops">
                      <n-button size="small" secondary @click="previewingHistoryIndex = null">回到当前版</n-button>
                    </div>
                  </div>
                  <div v-else class="vp-stage-empty">
                    <div class="vp-stage-empty-ops">
                      <n-button
                        v-if="activeScene?.codeContent"
                        id="video-rerender-preview-btn"
                        size="small"
                        type="primary"
                        :loading="busyAction === 'preview_only'"
                        :disabled="busy"
                        @click="runPreviewSceneOnly(30)"
                      >
                        重新渲染预览
                      </n-button>
                      <n-button
                        v-if="activeScene?.codeContent"
                        size="small"
                        secondary
                        :loading="busyAction === 'preview_only'"
                        :disabled="busy"
                        @click="runPreviewSceneOnly(15)"
                      >
                        快速预览
                      </n-button>
                      <n-button
                        size="small"
                        :type="activeScene?.codeContent ? 'default' : 'primary'"
                        :secondary="Boolean(activeScene?.codeContent)"
                        :loading="busyAction === 'scene_code' || busyAction === 'gen_sample'"
                        :disabled="!activeScene || busy"
                        @click="runRegenerateSceneCode(false)"
                      >
                        {{
                          activeScene?.codeContent
                            ? '重新生成本段'
                            : (isLandscapeCinema && activeScene?.sceneOrder === 1 ? '生成第 1 段样片' : '生成本段预览')
                        }}
                      </n-button>
                    </div>
                  </div>
                </div>

                <!-- 当前播放字幕实时提示条 -->
                <div v-if="previewTab === 'scene' && activePlayingCue" class="vp-live-cue-bar">
                  <span class="vp-live-cue-time">{{ formatCueRange(activePlayingCue) }}</span>
                  <span class="vp-live-cue-text">{{ activePlayingCue.text }}</span>
                </div>

                <!-- 预览补渲提示与质检诊断条 -->
                <div v-if="previewTab !== 'full' && activeScenePreviewWarning" id="video-preview-warning-box" class="vp-qc-warn-box vp-warn-recoverable">
                  <div>
                    <strong>预览待补渲：</strong>
                    <span>{{ activeScenePreviewWarning }}</span>
                  </div>
                  <div class="vp-recovery-actions">
                    <n-button id="video-warn-rerender-30-btn" size="tiny" type="primary" secondary :loading="busyAction === 'preview_only'" :disabled="busy" @click="runPreviewSceneOnly(30)">
                      重新渲染预览
                    </n-button>
                    <n-button size="tiny" secondary :loading="busyAction === 'preview_only'" :disabled="busy" @click="runPreviewSceneOnly(15)">
                      快速预览
                    </n-button>
                    <n-button size="tiny" secondary :loading="busyAction === 'scene_code'" :disabled="busy" @click="runOptimizeScenePerformance">
                      精简绘制
                    </n-button>
                    <n-button v-if="previewTab === 'scene' && hasContactSheet" size="tiny" tertiary @click="previewTab = 'sheet'">
                      6 帧抽查
                    </n-button>
                  </div>
                </div>
                <div
                  v-else-if="previewTab === 'scene' && showCompactQcDiagBar"
                  id="video-qc-diag-bar"
                  class="vp-qc-diag-card"
                >
                  <div class="vp-qc-diag-head">
                    <div class="vp-qc-diag-summary">
                      <span class="vp-qc-diag-dot" aria-hidden="true" />
                      <span>{{ qcDiagHeadline }}</span>
                    </div>
                    <div class="vp-qc-diag-ops">
                      <button
                        v-if="activeQcDiagItems.length > 0"
                        id="video-qc-toggle-btn"
                        type="button"
                        class="vp-qc-diag-link"
                        @click="qcDiagExpanded = !qcDiagExpanded"
                      >
                        {{ qcDiagExpanded ? '收起清单 ▴' : `查看清单 (${activeQcDiagItems.length}) ▾` }}
                      </button>
                      <n-button
                        id="video-qc-fix-btn"
                        size="tiny"
                        type="warning"
                        secondary
                        :loading="busyAction === 'scene_code'"
                        :disabled="busy || (activeQcDiagItems.length > 0 && selectedQcDiagIds.length === 0)"
                        @click="runFixSelectedQcIssues"
                      >
                        {{ selectedQcDiagIds.length > 0 && selectedQcDiagIds.length < activeQcDiagItems.length
                          ? `修复已选 (${selectedQcDiagIds.length})`
                          : '一键按清单修复' }}
                      </n-button>
                      <n-button
                        id="video-qc-dismiss-btn"
                        size="tiny"
                        quaternary
                        :disabled="busy"
                        @click="dismissActiveSceneQc"
                      >
                        忽略
                      </n-button>
                    </div>
                  </div>
                  <div v-if="qcDiagExpanded && activeQcDiagItems.length > 0" id="video-qc-diag-list" class="vp-qc-diag-list">
                    <label
                      v-for="item in activeQcDiagItems"
                      :key="item.id"
                      class="vp-qc-diag-item"
                      :class="{ unchecked: !selectedQcDiagIds.includes(item.id) }"
                    >
                      <input
                        type="checkbox"
                        class="vp-qc-diag-check"
                        :checked="selectedQcDiagIds.includes(item.id)"
                        @change="toggleQcDiagItem(item.id)"
                      />
                      <span class="vp-qc-diag-tag" :class="item.kind">{{ item.badge }}</span>
                      <span class="vp-qc-diag-text">{{ item.text }}</span>
                    </label>
                  </div>
                </div>
              </template>

              <!-- Tab: 6 帧抽查 -->
              <template v-else-if="previewTab === 'sheet'">
                <div v-if="displayedContactSheetUrl || displayedBlindContactSheetUrl" class="vp-sheet-box">
                  <div class="vp-sheet-head">
                    <div class="vp-sheet-tabs">
                      <button
                        type="button"
                        class="vp-sheet-tab"
                        :class="{ active: sheetViewMode === 'subtitled' }"
                        @click="sheetViewMode = 'subtitled'"
                      >
                        含字幕版
                      </button>
                      <button
                        v-if="displayedBlindContactSheetUrl"
                        type="button"
                        class="vp-sheet-tab"
                        :class="{ active: sheetViewMode === 'blind' }"
                        @click="sheetViewMode = 'blind'"
                      >
                        无字幕盲测版
                      </button>
                    </div>
                    <a
                      :href="sheetViewMode === 'blind' && displayedBlindContactSheetUrl ? displayedBlindContactSheetUrl : displayedContactSheetUrl"
                      target="_blank"
                      rel="noopener"
                      class="vp-sheet-ext-link"
                    >
                      新标签查看大图 ↗
                    </a>
                  </div>
                  <a
                    :href="sheetViewMode === 'blind' && displayedBlindContactSheetUrl ? displayedBlindContactSheetUrl : displayedContactSheetUrl"
                    target="_blank"
                    rel="noopener"
                  >
                    <img
                      :src="sheetViewMode === 'blind' && displayedBlindContactSheetUrl ? displayedBlindContactSheetUrl : displayedContactSheetUrl"
                      alt="6 帧关键帧拼图"
                      class="vp-sheet-img"
                    />
                  </a>
                </div>
                <div v-else-if="displayedPreviewFrames.length" class="vp-kf-strip">
                  <img
                    v-for="(url, kidx) in displayedPreviewFrames"
                    :key="url"
                    :src="url"
                    :alt="'关键帧 ' + (kidx + 1)"
                    class="vp-kf-thumb"
                  />
                </div>
                <div
                  v-if="showCompactQcDiagBar"
                  id="video-qc-diag-bar-sheet"
                  class="vp-qc-diag-card"
                >
                  <div class="vp-qc-diag-head">
                    <div class="vp-qc-diag-summary">
                      <span class="vp-qc-diag-dot" aria-hidden="true" />
                      <span>{{ qcDiagHeadline }}</span>
                    </div>
                    <div class="vp-qc-diag-ops">
                      <button
                        v-if="activeQcDiagItems.length > 0"
                        type="button"
                        class="vp-qc-diag-link"
                        @click="qcDiagExpanded = !qcDiagExpanded"
                      >
                        {{ qcDiagExpanded ? '收起清单 ▴' : `查看清单 (${activeQcDiagItems.length}) ▾` }}
                      </button>
                      <n-button
                        size="tiny"
                        type="warning"
                        secondary
                        :loading="busyAction === 'scene_code'"
                        :disabled="busy || (activeQcDiagItems.length > 0 && selectedQcDiagIds.length === 0)"
                        @click="runFixSelectedQcIssues"
                      >
                        {{ selectedQcDiagIds.length > 0 && selectedQcDiagIds.length < activeQcDiagItems.length
                          ? `修复已选 (${selectedQcDiagIds.length})`
                          : '一键按清单修复' }}
                      </n-button>
                      <n-button size="tiny" quaternary :disabled="busy" @click="dismissActiveSceneQc">
                        忽略
                      </n-button>
                    </div>
                  </div>
                  <div v-if="qcDiagExpanded && activeQcDiagItems.length > 0" class="vp-qc-diag-list">
                    <label
                      v-for="item in activeQcDiagItems"
                      :key="item.id"
                      class="vp-qc-diag-item"
                      :class="{ unchecked: !selectedQcDiagIds.includes(item.id) }"
                    >
                      <input
                        type="checkbox"
                        class="vp-qc-diag-check"
                        :checked="selectedQcDiagIds.includes(item.id)"
                        @change="toggleQcDiagItem(item.id)"
                      />
                      <span class="vp-qc-diag-tag" :class="item.kind">{{ item.badge }}</span>
                      <span class="vp-qc-diag-text">{{ item.text }}</span>
                    </label>
                  </div>
                </div>
                <div v-if="activeScenePreviewWarning" id="video-preview-warning-box-sheet" class="vp-qc-warn-box vp-warn-recoverable">
                  <div>
                    <strong>预览待补渲：</strong>
                    <span>{{ activeScenePreviewWarning }}</span>
                  </div>
                  <div class="vp-recovery-actions">
                    <n-button id="video-warn-rerender-30-btn" size="tiny" type="primary" secondary :loading="busyAction === 'preview_only'" :disabled="busy" @click="runPreviewSceneOnly(30)">
                      重新渲染预览
                    </n-button>
                    <n-button size="tiny" secondary :loading="busyAction === 'preview_only'" :disabled="busy" @click="runPreviewSceneOnly(15)">
                      快速预览
                    </n-button>
                    <n-button size="tiny" secondary :loading="busyAction === 'scene_code'" :disabled="busy" @click="runOptimizeScenePerformance">
                      精简绘制
                    </n-button>
                  </div>
                </div>
              </template>
            </div>
          </section>

          <!-- 右宽栏：双标签面板（画面微调 / 分镜剧本） -->
          <aside class="vp-pane vp-inspector-pane ios-card">
            <div class="vp-pane-head">
              <div class="vp-seg-tabs" role="tablist" aria-label="右侧工作模式">
                <button
                  type="button"
                  role="tab"
                  :aria-selected="inspectorTab === 'tweak'"
                  class="vp-seg-tab"
                  :class="{ active: inspectorTab === 'tweak' }"
                  @click="inspectorTab = 'tweak'"
                >
                  画面微调
                  <span v-if="selectedCueItems.length" class="vp-tab-count">{{ selectedCueItems.length }}</span>
                </button>
                <button
                  type="button"
                  role="tab"
                  :aria-selected="inspectorTab === 'script'"
                  class="vp-seg-tab"
                  :class="{ active: inspectorTab === 'script' }"
                  @click="inspectorTab = 'script'"
                >
                  分镜剧本
                </button>
              </div>
              <div class="vp-pane-head-ops">
                <n-button
                  v-if="activeScene?.codeContent"
                  id="video-version-history-btn"
                  text
                  size="tiny"
                  :type="versionHistoryOpen ? 'primary' : 'default'"
                  :disabled="busy"
                  @click="versionHistoryOpen = !versionHistoryOpen"
                >
                  版本 v{{ activeScene.codeVersion || 1 }}<template v-if="activeScene.codeHistory?.length"> ({{ activeScene.codeHistory.length }})</template> {{ versionHistoryOpen ? '▴' : '▾' }}
                </n-button>
                <n-button text size="tiny" type="primary" :disabled="busy" @click="openStyleModal">自定义风格</n-button>
              </div>
            </div>

            <!-- 版本历史 -->
            <div v-if="activeScene?.codeContent && versionHistoryOpen" id="video-version-history-panel" class="vp-version-panel">
              <div class="vp-version-panel-head">
                <strong>版本历史</strong>
              </div>
              <div class="vp-version-list">
                <div
                  class="vp-version-item current"
                  :class="{ viewing: previewingHistoryIndex === null }"
                  role="button"
                  tabindex="0"
                  @click="selectVersionForPreview(null)"
                  @keydown.enter="selectVersionForPreview(null)"
                >
                  <div class="vp-version-meta">
                    <span class="vp-version-tag">当前 v{{ activeScene.codeVersion || 1 }}</span>
                    <span class="vp-status-pill" :class="'st-' + (activeScene.status || 'DRAFT').toLowerCase()">
                      {{ formatSceneStatus(activeScene.status) }}
                    </span>
                    <span v-if="previewingHistoryIndex === null" class="vp-ver-viewing-pill">正在观看</span>
                    <div class="vp-version-ops" @click.stop>
                      <n-button
                        v-if="activeScene.codeHistory?.length"
                        id="video-delete-current-version-btn"
                        size="tiny"
                        quaternary
                        type="error"
                        :loading="busyAction === 'delete_version'"
                        :disabled="busy"
                        @click="runDeleteSceneVersion('current', -1)"
                      >
                        删除当前版
                      </n-button>
                    </div>
                  </div>
                  <div class="vp-version-desc">{{ activeScene.currentInstruction || '当前生效版本' }}</div>
                </div>
                <div
                  v-for="(ver, vidx) in (activeScene.codeHistory || [])"
                  :key="`${ver.codeVersion}_${ver.savedAt}_${vidx}`"
                  class="vp-version-item"
                  :class="{ viewing: previewingHistoryIndex === vidx }"
                  role="button"
                  tabindex="0"
                  @click="selectVersionForPreview(vidx)"
                  @keydown.enter="selectVersionForPreview(vidx)"
                >
                  <div class="vp-version-meta">
                    <span class="vp-version-tag">v{{ ver.codeVersion ?? (vidx + 1) }}</span>
                    <span class="vp-version-time">{{ formatShortTime(ver.savedAt) }}</span>
                    <span v-if="previewingHistoryIndex === vidx" class="vp-ver-viewing-pill">正在预览</span>
                    <div class="vp-version-ops" @click.stop>
                      <n-button
                        size="tiny"
                        secondary
                        type="primary"
                        :loading="busyAction === 'rollback'"
                        :disabled="busy"
                        @click="runRollbackSceneCode(ver.historyIndex ?? vidx)"
                      >
                        设为当前版
                      </n-button>
                      <n-button
                        size="tiny"
                        quaternary
                        type="error"
                        class="vp-ver-del-btn"
                        :loading="busyAction === 'delete_version'"
                        :disabled="busy"
                        @click="runDeleteSceneVersion('history', ver.historyIndex ?? vidx)"
                      >
                        删除
                      </n-button>
                    </div>
                  </div>
                  <div class="vp-version-desc">{{ ver.instruction || '初版生成' }}</div>
                </div>
                <div v-if="!(activeScene.codeHistory?.length)" class="vp-version-empty">
                  暂无历史版本
                </div>
              </div>
            </div>

            <!-- 右栏 Tab 1：画面微调 -->
            <div v-if="activeScene && inspectorTab === 'tweak'" class="vp-tweak-pane">
              <div class="vp-tweak-scroll">
                <template v-if="sceneEdit.subtitles.length">
                  <div v-if="activeScene?.codeContent" class="vp-tweak-bar">
                    <span class="vp-tweak-hint">分句时间轴</span>
                    <n-button
                      text
                      size="tiny"
                      type="primary"
                      :disabled="busy"
                      @click="toggleSelectAllCues"
                    >
                      {{ selectedCueIndices.length === sceneEdit.subtitles.length ? '取消全选' : '全选' }}
                    </n-button>
                  </div>

                  <div class="vp-cue-list">
                    <div
                      v-for="(sub, sidx) in sceneEdit.subtitles"
                      :key="sidx"
                      class="vp-cue-card"
                      :class="{
                        selected: isCueSelected(sidx),
                        playing: activePlayingCueIndex === sidx,
                      }"
                      @click="activeScene?.codeContent ? toggleCueSelect(sidx) : seekToCue(sub)"
                    >
                      <div class="vp-cue-head">
                        <div class="vp-cue-head-left">
                          <n-checkbox
                            v-if="activeScene?.codeContent"
                            :checked="isCueSelected(sidx)"
                            :disabled="busy"
                            @click.stop
                            @update:checked="toggleCueSelect(sidx)"
                          />
                          <button
                            type="button"
                            class="vp-cue-time-btn"
                            :title="'点击跳转到 ' + Number(sub.startSec || 0).toFixed(1) + 's 预览'"
                            @click.stop="seekToCue(sub)"
                          >
                            ▶ {{ formatCueRange(sub) }}
                          </button>
                          <span
                            class="vp-mini-tag"
                            :class="{ 'vp-tag-blank': sub.drawMode === 'blank' || sub.mode === 'center_blank' }"
                          >
                            {{ formatDrawMode(sub) }}
                          </span>
                        </div>
                        <span v-if="isCueSelected(sidx)" class="vp-cue-selected-badge">已选微调</span>
                      </div>

                      <div class="vp-cue-text">{{ sub.text || '（无字幕空档期）' }}</div>

                      <div
                        v-if="sub.verb || sub.subject"
                        class="vp-cue-desc"
                      >
                        {{ sub.subject ? `${sub.subject} · ` : '' }}{{ sub.verb }}
                      </div>

                      <!-- 选中后原地展开该片段专属微调输入框 -->
                      <div v-if="isCueSelected(sidx)" class="vp-cue-inline-edit" @click.stop>
                        <n-input
                          v-model:value="cueInstructions[sidx]"
                          type="textarea"
                          :autosize="{ minRows: 1, maxRows: 3 }"
                          size="small"
                          :disabled="busy"
                          placeholder="输入这一段的修改要求"
                        />
                      </div>
                    </div>
                  </div>
                </template>

                <!-- 兼容无多句字幕的 9:16 旧项目 -->
                <div v-else class="vp-legacy-narration">
                  <p class="vp-legacy-narration-text">{{ sceneEdit.narration || '暂无文案' }}</p>
                </div>
              </div>

              <!-- 吸底固定微调操作区 -->
              <div class="vp-tweak-footer">
                <template v-if="activeScene?.codeContent">
                  <div v-if="selectedCueItems.length" class="vp-selected-chips-bar">
                    <span class="vp-chips-label">已选 {{ selectedCueItems.length }} 段</span>
                    <div class="vp-chips-list">
                      <span v-for="item in selectedCueItems" :key="item.idx" class="vp-range-chip">
                        <span>{{ item.displayRange }}</span>
                        <button
                          type="button"
                          class="vp-chip-x"
                          :aria-label="'取消选中 ' + item.displayRange"
                          @click="removeSelectedCue(item.idx)"
                        >
                          ×
                        </button>
                      </span>
                    </div>
                    <button type="button" class="vp-chips-clear" @click="clearSelectedCues">清空</button>
                  </div>

                  <n-input
                    ref="rewriteInputRef"
                    v-model:value="rewriteInstruction"
                    type="textarea"
                    :autosize="{ minRows: 2, maxRows: 3 }"
                    size="small"
                    :disabled="busy"
                    :placeholder="commonInstructionPlaceholder"
                  />

                  <div class="vp-scene-edit-actions">
                    <n-button
                      id="video-partial-edit-scene-btn"
                      type="primary"
                      size="small"
                      block
                      :loading="busyAction === 'scene_code'"
                      :disabled="busy || !canSubmitPartialEdit"
                      @click="runRegenerateSceneCode(true)"
                    >
                      {{
                        selectedCueItems.length
                          ? `局部微调并预览（已选 ${selectedCueItems.length} 段）`
                          : '局部微调并预览'
                      }}
                    </n-button>
                    <div class="vp-scene-edit-sub-row">
                      <n-button
                        id="video-regen-scene-btn"
                        size="small"
                        secondary
                        style="flex: 1;"
                        :loading="busyAction === 'scene_code'"
                        :disabled="busy"
                        @click="runRegenerateSceneCode(false)"
                      >
                        {{ isLandscapeCinema ? '整段重新生成' : '单幕重新生成' }}
                      </n-button>
                      <n-button
                        v-if="activeScene?.codeHistory?.length"
                        id="video-rollback-scene-btn"
                        size="small"
                        tertiary
                        :loading="busyAction === 'rollback'"
                        :disabled="busy"
                        @click="runRollbackSceneCode(0)"
                      >
                        撤销 ({{ activeScene.codeHistory.length }})
                      </n-button>
                    </div>
                  </div>
                </template>
                <n-button
                  v-else
                  id="video-regen-scene-btn"
                  type="primary"
                  size="small"
                  block
                  :loading="busyAction === 'scene_code'"
                  :disabled="busy"
                  @click="runRegenerateSceneCode(false)"
                >
                  {{ isLandscapeCinema ? '生成本段并预览' : '生成本幕并预览' }}
                </n-button>
              </div>
            </div>

            <!-- 右栏 Tab 2：分镜剧本（集中编辑标题、舞台意图、逐句字幕文本与节拍） -->
            <div v-else-if="activeScene && inspectorTab === 'script'" class="vp-inspector">
              <div class="vp-field">
                <label>{{ isLandscapeCinema ? '段落标题' : '标题关键词' }}</label>
                <n-input v-model:value="sceneEdit.keyword" size="small" />
              </div>

              <div class="vp-field">
                <label>{{ isLandscapeCinema ? '统一舞台与道具意图' : '画面意图' }}</label>
                <n-input v-model:value="sceneEdit.visualIntent" type="textarea" :autosize="{ minRows: 2, maxRows: 4 }" size="small" />
              </div>

              <div v-if="sceneEdit.subtitles.length" class="vp-sub-list">
                <label>逐句字幕文案 ({{ sceneEdit.subtitles.length }} 句)</label>
                <div v-for="(sub, sidx) in sceneEdit.subtitles" :key="sidx" class="vp-sub-row">
                  <div class="vp-sub-meta">
                    <span class="vp-sub-time">{{ formatCueRange(sub) }}</span>
                    <span class="vp-mini-tag" :class="{ 'vp-tag-blank': sub.drawMode === 'blank' || sub.mode === 'center_blank' }">
                      {{ formatDrawMode(sub) }}
                    </span>
                  </div>
                  <n-input v-model:value="sub.text" size="tiny" placeholder="底部单行字幕" />
                  <div v-if="sub.verb || sub.subject" class="vp-sub-verb">
                    {{ sub.subject ? `${sub.subject} · ` : '' }}{{ sub.verb }}
                  </div>
                </div>
              </div>

              <div v-else class="vp-field">
                <label>文案</label>
                <n-input v-model:value="sceneEdit.narration" type="textarea" :autosize="{ minRows: 3, maxRows: 5 }" size="small" />
              </div>

              <div v-if="activeProject?.audioMode === 'beat_sync'" class="vp-field">
                <label>节拍时长</label>
                <n-select v-model:value="sceneEdit.beatCount" size="small" :options="beatCountOptions" />
              </div>

              <n-button size="small" type="primary" secondary block :loading="busyAction === 'save_scene'" :disabled="busy" @click="saveActiveScene">
                保存分镜修改
              </n-button>
            </div>
          </aside>
        </div>
      </div>
    </template>

    <!-- 生成与项目设置居中双栏弹窗（n-modal 内层根元素不加 v-if） -->
    <n-modal :show="settingsDrawerOpen" :mask-closable="true" :close-on-esc="true" @update:show="v => { settingsDrawerOpen = v; }">
      <div id="video-settings-modal" class="vp-modal-card vp-settings-modal">
        <div class="vp-modal-head">
          <h3>生成与项目设置</h3>
          <button type="button" class="vp-icon-close" aria-label="关闭设置弹窗" @click="settingsDrawerOpen = false">×</button>
        </div>
        <div v-if="errorMsg" class="vp-modal-inline-error" role="alert">
          <span>{{ errorMsg }}</span>
          <button type="button" class="vp-icon-close" aria-label="关闭错误提示" @click="clearErrorState">×</button>
        </div>
        <div class="vp-settings-grid" :class="{ 'single-col': !(activeProject && isLandscapeCinema) }">
          <!-- 左栏：模型、审片、画风与项目维护 -->
          <div class="vp-settings-col">
            <div class="vp-field">
              <label>主生成模型</label>
              <ModelSelector id="video-model-selector" :wb="wb" />
            </div>

            <div class="vp-field">
              <label>看图审片模型（可选）</label>
              <n-select
                id="video-vlm-selector"
                v-model:value="selectedVlmKey"
                size="small"
                :options="vlmSelectOptions"
                :consistent-menu-width="false"
                :disabled="busy"
                placeholder="关闭"
              />
            </div>

            <div v-if="activeProject" class="vp-field">
              <div class="vp-field-head">
                <label>视觉风格</label>
                <n-button text size="tiny" type="primary" :disabled="busy" @click="settingsDrawerOpen = false; openStyleModal()">
                  + 自定义风格
                </n-button>
              </div>
              <n-select
                :value="activeProject.styleId || ''"
                size="small"
                :options="styleSelectOptions"
                :disabled="busy"
                @update:value="runSwitchProjectStyle"
              />
            </div>

            <template v-if="activeProject">
              <hr class="vp-divider" />
              <div class="vp-field">
                <label>项目维护</label>
                <div class="vp-drawer-ops-row">
                  <n-button
                    id="video-local-storyboard-btn"
                    size="small"
                    secondary
                    style="flex: 1;"
                    :loading="busyAction === 'storyboard'"
                    :disabled="busy"
                    @click="settingsDrawerOpen = false; handleStoryboardAction()"
                  >
                    {{ wb.l('重新分镜', 'Re-split') }}
                  </n-button>
                  <n-button
                    size="small"
                    quaternary
                    type="error"
                    :disabled="busy"
                    @click="settingsDrawerOpen = false; runDeleteActiveProject()"
                  >
                    删除项目
                  </n-button>
                </div>
              </div>
            </template>
          </div>

          <!-- 右栏：历史项目已生成的专属道具库（新信息动效项目默认使用确定性组件库，不再自动生成手绘道具） -->
          <div v-if="activeProject && isLandscapeCinema && activePropLibrary.ready" id="video-props-card" class="vp-settings-col vp-props-col">
            <div class="vp-budget-row">
              <div>
                <div class="vp-budget-title">本片专属可动道具库</div>
                <div class="vp-budget-sub">
                  {{
                    activePropLibrary.ready
                      ? `已精绘 ${activePropLibrary.propCount || activePropLibrary.manifest.length} 个全片共享矢量道具`
                      : '首次出样片时自动按选题动态生成'
                  }}
                </div>
              </div>
              <n-button
                v-if="activePropLibrary.sheetUrl"
                id="video-open-props-modal-btn"
                size="tiny"
                secondary
                type="primary"
                @click="propSheetModalOpen = true"
              >
                看高清定妆图
              </n-button>
            </div>

            <div v-if="activePropLibrary.sheetUrl" class="vp-prop-mini-thumb" @click="propSheetModalOpen = true">
              <img :src="activePropLibrary.sheetUrl" alt="本片道具 2×2 定妆缩略图" />
            </div>

            <div v-if="activePropLibrary.manifest.length" class="vp-prop-chips">
              <span v-for="p in activePropLibrary.manifest" :key="p.name" class="vp-prop-chip" :title="p.params">
                {{ p.label || p.name }}
              </span>
            </div>

            <n-input
              id="video-props-instruction-input"
              v-model:value="propInstruction"
              type="textarea"
              :autosize="{ minRows: 2, maxRows: 3 }"
              size="small"
              placeholder="可选：输入道具精修意见，如「微波炉画正视角、手掌补齐五指」"
              :disabled="busy"
            />
            <div class="vp-prop-ops">
              <n-button
                id="video-regen-props-btn"
                size="small"
                type="primary"
                secondary
                block
                :loading="busyAction === 'regen_props'"
                :disabled="busy"
                @click="runRegenerateProjectProps"
              >
                {{ activePropLibrary.ready ? '重新精绘并同步到视频' : '立即生成本片道具' }}
              </n-button>
            </div>

            <div v-if="propSyncUnlinkedScenes.length" class="vp-prop-unlinked-box">
              <div class="vp-budget-note">
                待同步段落：{{ propSyncUnlinkedScenes.map((s) => `第 ${s.sceneOrder} 段`).join('、') }}
              </div>
              <n-button
                size="tiny"
                type="primary"
                block
                :loading="busyAction === 'sync_props'"
                :disabled="busy"
                @click="settingsDrawerOpen = false; runSyncPropsToScenes()"
              >
                同步这些段落
              </n-button>
            </div>
          </div>
        </div>
      </div>
    </n-modal>

    <!-- AI 看图精修弹窗（n-modal 内层根元素不加 v-if） -->
    <n-modal :show="vlmRefineModalOpen" :mask-closable="true" :close-on-esc="true" @update:show="v => { vlmRefineModalOpen = v; }">
      <div id="video-vlm-refine-modal" class="vp-modal-card vp-vlm-modal">
        <div class="vp-modal-head">
          <h3>AI 看图精修{{ activeScene ? ` · 第 ${activeScene.sceneOrder} 段` : '' }}</h3>
          <button type="button" class="vp-icon-close" aria-label="关闭看图精修弹窗" @click="vlmRefineModalOpen = false">×</button>
        </div>
        <div class="vp-modal-body">
          <div v-if="activeScene?.blindContactSheetUrl || activeScene?.contactSheetUrl" class="vp-vlm-sheet-preview">
            <img
              :src="activeScene.blindContactSheetUrl || activeScene.contactSheetUrl"
              alt="当前段落 6 帧审片抽查图"
            />
          </div>
          <div class="vp-field">
            <label>看图模型</label>
            <n-select
              id="video-vlm-modal-selector"
              v-model:value="selectedVlmKey"
              size="small"
              :options="vlmSelectOptions"
              :consistent-menu-width="false"
              :disabled="busy"
              placeholder="选择支持看图的模型"
            />
          </div>
          <div class="vp-field">
            <label>修改重点（可选）</label>
            <n-input
              id="video-vlm-focus-input"
              v-model:value="vlmRefineFocusInput"
              type="textarea"
              :autosize="{ minRows: 2, maxRows: 4 }"
              size="small"
              :disabled="busy"
              placeholder="告诉 AI 重点调整哪里，留空则自动诊断"
            />
          </div>
          <div class="vp-vlm-modal-footer">
            <n-button size="small" quaternary @click="vlmRefineModalOpen = false">取消</n-button>
            <n-button
              id="video-vlm-start-btn"
              size="small"
              type="primary"
              :loading="busyAction === 'vlm_refine'"
              :disabled="busy || !selectedVlmKey"
              @click="submitVlmRefineFromModal"
            >
              开始精修
            </n-button>
          </div>
        </div>
      </div>
    </n-modal>

    <!-- 本片专属道具定妆照弹窗（n-modal 内层根元素不加 v-if） -->
    <n-modal :show="propSheetModalOpen" :mask-closable="true" :close-on-esc="true" @update:show="v => { propSheetModalOpen = v; }">
      <div id="video-props-modal" class="vp-modal-card vp-modal-wide">
        <div class="vp-modal-head">
          <h3>本片专属道具</h3>
          <n-button size="tiny" quaternary @click="propSheetModalOpen = false">关闭</n-button>
        </div>
        <div class="vp-modal-body">
          <div v-if="activePropLibrary.sheetUrl" class="vp-prop-sheet-wrap">
            <img :src="activePropLibrary.sheetUrl" alt="本片专属道具定妆图" class="vp-prop-sheet-img" />
          </div>
          <div v-else class="vp-version-empty">暂无道具定妆图</div>
          <div v-if="activePropLibrary.manifest.length" class="vp-prop-manifest-list">
            <div v-for="p in activePropLibrary.manifest" :key="p.name" class="vp-prop-manifest-item">
              <strong>{{ p.label || p.name }}</strong>
            </div>
          </div>
          <n-input
            v-model:value="propInstruction"
            size="small"
            placeholder="输入道具调整意见（可选）"
            :disabled="busy"
          />
          <div class="vp-btn-row">
            <n-button
              size="small"
              type="primary"
              :loading="busyAction === 'regen_props'"
              :disabled="busy"
              @click="runRegenerateProjectProps"
            >
              重新绘制道具
            </n-button>
          </div>
        </div>
      </div>
    </n-modal>

    <!-- 自定义风格弹窗（n-modal 内层根元素不加 v-if） -->
    <n-modal :show="styleModalOpen" :mask-closable="true" :close-on-esc="true" @update:show="v => { styleModalOpen = v; }">
      <div class="vp-modal-card">
        <div class="vp-modal-head">
          <h3>自定义风格</h3>
          <div class="vp-modal-head-ops">
            <n-button size="tiny" secondary :disabled="busy" @click="triggerStyleFileUpload">导入文档</n-button>
            <button type="button" class="vp-icon-close" @click="styleModalOpen = false">×</button>
          </div>
        </div>

        <div class="vp-modal-body">
          <div class="vp-field">
            <label>风格名称</label>
            <n-input v-model:value="styleImportForm.name" maxlength="40" placeholder="如：任天堂清新红白风" />
          </div>
          <div class="vp-field">
            <label>画风描述</label>
            <n-input
              v-model:value="styleImportForm.rawInput"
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
              :loading="busyAction === 'compile_style'"
              :disabled="busy || !styleImportForm.rawInput.trim()"
              @click="runImportStyle"
            >
              生成风格
            </n-button>
            <n-button
              v-if="importedStyle"
              size="small"
              secondary
              :loading="busyAction === 'preview_style'"
              :disabled="busy"
              @click="runPreviewImportedStyle"
            >
              预览 5 秒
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
import { NButton, NButtonGroup, NCheckbox, NDropdown, NInput, NModal, NSelect, NSwitch } from 'naive-ui';
import ModelSelector from '../components/ModelSelector.vue';

const props = defineProps({
  wb: { type: Object, required: true },
});

const busyAction = ref('');
const busy = computed(() => Boolean(busyAction.value));
const errorMsg = ref('');
const lastFailedAction = ref(''); // 'partial_edit' | 'scene_regen' | 'gen_all' | 'gen_sample' | 'render' | 'preview_only' | ''
const versionHistoryOpen = ref(false);
const previewingHistoryIndex = ref(null); // null = live active version, number = read-only preview of codeHistory[idx]
const propSyncUnlinkedScenes = ref([]);
const jobProgress = reactive({
  active: false,
  percent: 0,
  message: '',
  jobId: '',
  indeterminate: false,
  cancelling: false,
});
let videoAbortController = null;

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
const studioStep = ref('concepts'); // 'concepts' | 'storyboard' | 'sample' | 'export'
const previewTab = ref('scene'); // 'scene' | 'sheet' | 'full'
const sheetViewMode = ref('subtitled'); // 'subtitled' | 'blind'
const inspectorTab = ref('tweak'); // 'tweak' | 'script'
const settingsDrawerOpen = ref(false);
const visualBibleExpanded = ref(false);
const selectedCueIndices = ref([]);
const cueInstructions = reactive({});
const videoCurrentTime = ref(-1);
const exportFps = ref(60);
const importItemId = ref(null);
const selectedVlmKey = ref(''); // '' = disabled, or 'providerId::model'

const bgmFileInputRef = ref(null);
const styleFileInputRef = ref(null);

const useKnowledgeBase = ref(false);
const createForm = reactive({
  contentTrack: 'auto',
  visualMode: 'auto',
  directionNote: '',
  topic: '',
  referenceText: '',
  styleId: '',
  audioMode: 'cinema_sfx',
  burnSubtitles: false,
  bgmId: '',
  bgmBpm: 120,
  bgmBeatOffsetMs: 0,
  voiceId: 'zh-CN-XiaoxiaoNeural',
});

// Step 1 editable concept metaphors state
const conceptsWorldPreset = ref('nocturne');
const conceptsVisualBible = ref('');
const conceptMetaphorsDraft = ref([]);
const conceptsDirectionHint = ref('');
const conceptsMeta = reactive({ oneLineThesis: '', ahaMoment: '', version: 1, history: [] });

const lockedConceptCount = computed(() => conceptMetaphorsDraft.value.filter((m) => Boolean(m?.locked)).length);
const currentConceptVersion = computed(() => Math.max(1, Number(conceptsMeta.version || 1)));
const conceptHistoryList = computed(() => (Array.isArray(conceptsMeta.history) ? conceptsMeta.history : []));

const sceneEdit = reactive({
  badge: '',
  keyword: '',
  narration: '',
  visualIntent: '',
  beatCount: 8,
  subtitles: [],
});
const rewriteInstruction = ref('');

const styleModalOpen = ref(false);
const propSheetModalOpen = ref(false);
const vlmRefineModalOpen = ref(false);
const vlmRefineFocusInput = ref('');
const qcDiagExpanded = ref(false);
const selectedQcDiagIds = ref([]);
const propInstruction = ref('');
const styleImportForm = reactive({ name: '', rawInput: '' });
const importedStyle = ref(null);
const importedAdaptNotes = ref([]);
const stylePreviewResult = reactive({ previewFrameUrl: '', previewClipUrl: '' });

const audioModeOptions = [
  { label: '仅画面音效', value: 'cinema_sfx' },
  { label: '节奏配乐', value: 'beat_sync' },
  { label: '纯静音', value: 'silent' },
];
const segmentVisualModeOptions = [
  { label: '动态仿真舞台', value: 'simulation_stage' },
  { label: '手绘白板笔迹', value: 'whiteboard_sketch' },
  { label: '全屏大字快剪', value: 'kinetic_typo' },
  { label: '无框信息图', value: 'editorial_infographic' },
];
const visualModeOptions = [
  { label: 'AI 自动混搭', value: 'auto' },
  { label: '动态仿真', value: 'simulation_stage' },
  { label: '手绘白板', value: 'whiteboard_sketch' },
  { label: '大字快剪', value: 'kinetic_typo' },
  { label: '无框信息图', value: 'editorial_infographic' },
];

function getStyleSwatchBg(st) {
  const stops = Array.isArray(st?.meta?.bgStops) && st.meta.bgStops.length >= 2
    ? st.meta.bgStops
    : ['#0B1221', '#162238'];
  return {
    background: `linear-gradient(135deg, ${stops[0]} 0%, ${stops[1]} 100%)`,
  };
}

function getStyleSwatchCard(st) {
  return {
    background: st?.meta?.surface || 'rgba(30, 41, 59, 0.85)',
    borderColor: st?.meta?.surfaceBorder || 'rgba(148, 163, 184, 0.25)',
    borderRadius: st?.meta?.cardRadius === '8px' ? '3px' : '5px',
  };
}

function getStyleSwatchInk(st) {
  return { background: st?.meta?.textPrimary || '#F8FAFC' };
}

function getStyleSwatchAccent(st) {
  return { background: st?.meta?.accent || '#F59E0B' };
}
const beatCountOptions = [
  { label: '4 拍', value: 4 },
  { label: '6 拍', value: 6 },
  { label: '8 拍', value: 8 },
  { label: '12 拍', value: 12 },
  { label: '16 拍', value: 16 },
];

const isLandscapeCinema = computed(() => (activeProject.value?.aspectRatio || '16:9') !== '9:16');
const activeScene = computed(() => scenes.value.find((s) => s.id === activeSceneId.value) || scenes.value[0] || null);
const firstSceneHasPreview = computed(() => Boolean(scenes.value[0]?.previewClipUrl));
const activeVisualBible = computed(() => String(activeProject.value?.factBundle?.visualBible || '').trim());
const activePropLibrary = computed(() => {
  const pl = activeProject.value?.propLibrary;
  if (!pl || typeof pl !== 'object') {
    return { ready: false, propCount: 0, manifest: [], sheetUrl: '' };
  }
  return {
    ready: Boolean(pl.ready),
    propCount: Number(pl.propCount || (Array.isArray(pl.manifest) ? pl.manifest.length : 0)),
    manifest: Array.isArray(pl.manifest) ? pl.manifest : [],
    sheetUrl: String(pl.sheetUrl || ''),
  };
});
const customStyles = computed(() => styles.value.filter((s) => s.userId != null));
const activeStyleName = computed(() => {
  const sid = activeProject.value?.styleId;
  if (!sid) return '';
  const found = styles.value.find((s) => s.id === sid);
  return found?.name || '';
});
const activePreviewSnapshot = computed(() => {
  const idx = previewingHistoryIndex.value;
  if (idx == null || !Array.isArray(activeScene.value?.codeHistory)) return null;
  return activeScene.value.codeHistory[idx] || null;
});
const displayedPreviewClipUrl = computed(() => (
  activePreviewSnapshot.value
    ? String(activePreviewSnapshot.value.previewClipUrl || '')
    : String(activeScene.value?.previewClipUrl || '')
));
const displayedContactSheetUrl = computed(() => (
  activePreviewSnapshot.value
    ? String(activePreviewSnapshot.value.contactSheetUrl || '')
    : String(activeScene.value?.contactSheetUrl || '')
));
const displayedBlindContactSheetUrl = computed(() => (
  activePreviewSnapshot.value
    ? String(activePreviewSnapshot.value.blindContactSheetUrl || '')
    : String(activeScene.value?.blindContactSheetUrl || '')
));
const displayedPreviewFrames = computed(() => (
  activePreviewSnapshot.value
    ? (Array.isArray(activePreviewSnapshot.value.previewFrames) ? activePreviewSnapshot.value.previewFrames : [])
    : (Array.isArray(activeScene.value?.previewFrames) ? activeScene.value.previewFrames : [])
));
const hasContactSheet = computed(() =>
  Boolean(
    displayedContactSheetUrl.value
    || displayedBlindContactSheetUrl.value
    || displayedPreviewFrames.value.length
  )
);

const vlmSelectOptions = computed(() => {
  const base = [{ label: '关闭', value: '' }];
  const list = props.wb.connectionData?.value?.providers;
  if (!Array.isArray(list)) return base;
  const groups = list
    .filter((p) => p.hasKey)
    .map((p) => {
      const models = Array.isArray(p.visibleModels)
        ? p.visibleModels
        : (Array.isArray(p.selectedModels) ? p.selectedModels : (Array.isArray(p.models) ? p.models : []));
      return {
        type: 'group',
        label: p.name,
        key: `vlm-${p.id}`,
        children: models.map((m) => ({
          label: `VLM · ${p.name} / ${m}`,
          value: `${p.id}::${m}`,
        })),
      };
    })
    .filter((g) => g.children.length > 0);
  return [...base, ...groups];
});

function buildVlmBodyFields() {
  const raw = String(selectedVlmKey.value || '').trim();
  const sep = raw.indexOf('::');
  if (sep <= 0) return {};
  return {
    vlmProviderId: raw.slice(0, sep),
    vlmModel: raw.slice(sep + 2),
  };
}

const activeScenePreviewWarning = computed(() =>
  String(activeScene.value?.previewWarning || activeScene.value?.qcReport?.previewWarning || '').trim()
);

const activeSceneVlmDegraded = computed(() =>
  Boolean(activeScene.value?.qcReport?.level2Vlm?.degraded)
);

const activeSceneVlmDegradedReason = computed(() =>
  String(activeScene.value?.qcReport?.level2Vlm?.feedback || 'VLM 视觉审片本次调用异常已降级放行，未完成视觉校验。').trim()
);

const errorRecoveryActions = computed(() => {
  const msg = String(errorMsg.value || '');
  if (!msg) return [];
  const actions = [];
  const hasCode = Boolean(activeScene.value?.codeContent);
  const isRenderTimeout = /渲染超时|熔断|SLOW_FRAME_PERF|单帧绘制耗时|渲染服务暂时不可用/i.test(msg);
  const isCodeOrPatchFail = /补丁|运行期错误|JS 执行失败|上下文超出|64KB/i.test(msg);
  const isBudgetCap = /每日防刷上限|DAILY_LIMIT_REACHED/i.test(msg);

  if (isBudgetCap) {
    actions.push({ key: 'open_ai_settings', label: '去系统设置调整预算', primary: true });
  }
  if (isRenderTimeout && hasCode) {
    actions.push({ key: 'optimize_perf', label: '精简绘制开销', primary: true });
    actions.push({ key: 'preview_15fps', label: '快速预览 (15fps)', primary: false });
  }
  if (isCodeOrPatchFail && activeScene.value) {
    actions.push({ key: 'full_rewrite', label: '改用整段重写', primary: true });
  }
  if (lastFailedAction.value === 'gen_all' && activeProject.value) {
    actions.push({ key: 'resume_all', label: '从失败段断点续跑', primary: true });
  } else if (lastFailedAction.value === 'partial_edit' && canSubmitPartialEdit.value && !isRenderTimeout && !isBudgetCap) {
    actions.push({ key: 'retry_partial', label: '重试本次微调', primary: !isCodeOrPatchFail });
  } else if (lastFailedAction.value === 'scene_regen' && activeScene.value && !isCodeOrPatchFail && !isBudgetCap) {
    actions.push({ key: 'full_rewrite', label: '重试生成本段', primary: true });
  }
  if (activeScene.value?.codeHistory?.length) {
    actions.push({ key: 'rollback_prev', label: '回退上一版', primary: false });
  }
  return actions.slice(0, 4);
});

function clearErrorState() {
  errorMsg.value = '';
  lastFailedAction.value = '';
}

function formatShortTime(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const hh = String(d.getHours()).padStart(2, '0');
  const mm = String(d.getMinutes()).padStart(2, '0');
  return `${hh}:${mm}`;
}

function isCancelledError(err) {
  return Boolean(err?.cancelled || err?.code === 'USER_CANCELLED');
}

function beginSyncVideoProgress(message, meta = {}) {
  videoAbortController = new AbortController();
  jobProgress.active = true;
  jobProgress.percent = 0;
  jobProgress.message = message || '正在调用大模型处理中…';
  jobProgress.jobId = '';
  jobProgress.indeterminate = true;
  jobProgress.cancelling = false;
  props.wb.registerVideoTask?.({
    label: meta.label || '视频制作任务',
    jobId: '',
    projectId: meta.projectId !== undefined ? meta.projectId : (activeProjectId.value || ''),
    sceneId: meta.sceneId || '',
    startedAt: meta.startedAt || Date.now(),
    onCancel: stopActiveVideoTask,
  });
  return videoAbortController.signal;
}

function endVideoProgress() {
  jobProgress.active = false;
  jobProgress.percent = 0;
  jobProgress.message = '';
  jobProgress.jobId = '';
  jobProgress.indeterminate = false;
  jobProgress.cancelling = false;
  videoAbortController = null;
  props.wb.clearVideoTask?.();
}

async function stopActiveVideoTask() {
  if (!jobProgress.active && !busy.value) return;
  jobProgress.cancelling = true;
  const activeJobId = jobProgress.jobId;
  const ctrl = videoAbortController;
  videoAbortController = null;
  if (ctrl) {
    try { ctrl.abort('USER_CANCELLED'); } catch { /* ignore */ }
  }
  try {
    if (activeJobId) {
      await props.wb.request(`/api/video/jobs/${activeJobId}/cancel`, {
        method: 'POST',
        body: {},
        timeoutMs: 8000,
      });
    } else {
      await props.wb.request('/api/ai/cancel', {
        method: 'POST',
        body: {},
        timeoutMs: 8000,
      });
    }
  } catch {
    // Best-effort backend cancel
  }
}

function selectVersionForPreview(idx) {
  previewingHistoryIndex.value = idx;
  if (idx != null) {
    const snap = activeScene.value?.codeHistory?.[idx];
    if (snap && !snap.previewClipUrl && (snap.contactSheetUrl || snap.blindContactSheetUrl || snap.previewFrames?.length)) {
      previewTab.value = 'sheet';
    } else {
      previewTab.value = 'scene';
    }
  } else {
    previewTab.value = 'scene';
  }
}

function formatPlainQcText(issueOrMsg) {
  if (issueOrMsg && typeof issueOrMsg === 'object' && String(issueOrMsg.userMessage || '').trim()) {
    return String(issueOrMsg.userMessage).trim();
  }
  const raw = typeof issueOrMsg === 'string' ? issueOrMsg : String(issueOrMsg?.message || '');
  if (!raw.trim()) return '';
  let text = raw.trim();
  let timePrefix = '';
  const tm = text.match(/^t=(\d+(?:\.\d+)?)s\s*/i);
  if (tm) {
    timePrefix = `第 ${Number(tm[1]).toFixed(1)} 秒：`;
    text = text.slice(tm[0].length);
  }
  text = text
    .replace(/\s*\((?:bottom|box|top|left|right)=[^)]*\)/gi, '')
    .replace(/；检测到[\s\S]*$/g, '')
    .replace(/文字「([^」]+)」侵入底部字幕带/, '文字「$1」位置偏低，可能会被底部字幕挡住')
    .replace(/文字「([^」]+)」超出画面安全区/, '文字「$1」贴近或超出画面边缘，建议往里收一点')
    .replace(/文字「([^」]+)」与「([^」]+)」发生重叠/, '「$1」与「$2」两段文字有重叠')
    .replace(/\s*\b(SUBTITLE_BAND_POLLUTION|SAFE_AREA_OVERFLOW|TEXT_OVERLAP|CSS_SYNTAX_ERROR|SUBTITLE_MISSING|FREEZE_FRAME)\b\s*/g, ' ')
    .trim();
  return `${timePrefix}${text}`;
}

const activeQcDiagItems = computed(() => {
  const qc = activeScene.value?.qcReport;
  if (!qc || typeof qc !== 'object') return [];
  const items = [];
  const seen = new Set();
  const pushUnique = (id, badge, kind, text, fixInstruction = '') => {
    const clean = String(text || '').trim();
    if (!clean || seen.has(clean)) return;
    seen.add(clean);
    items.push({ id, badge, kind, text: clean, fixInstruction: String(fixInstruction || '').trim() });
  };
  const l1 = qc.level1 || qc;
  if (Array.isArray(l1?.issues)) {
    const groupedSubBand = new Map();
    const pendingOrder = [];
    l1.issues.forEach((it, idx) => {
      const rawMsg = String(it?.message || '').trim();
      const fixMsg = String(it?.fixHint || rawMsg).trim();
      if (!rawMsg && !it?.userMessage) return;
      // Merge legacy fragmented same-row SUBTITLE_BAND_POLLUTION items into one plain-Chinese entry
      const isSubBand = it?.code === 'SUBTITLE_BAND_POLLUTION' || rawMsg.includes('侵入底部字幕带');
      const box0 = Array.isArray(it?.boxes) && it.boxes[0] ? it.boxes[0] : null;
      const tMatch = rawMsg.match(/^t=(\d+(?:\.\d+)?)s/i);
      const fragMatch = rawMsg.match(/文字「([^」]+)」/);
      if (isSubBand && !it?.userMessage && box0 && tMatch && fragMatch) {
        const yBucket = Math.round(Number(box0.y || 0) / 14);
        const gKey = `${tMatch[1]}::${yBucket}`;
        if (!groupedSubBand.has(gKey)) {
          const entry = {
            kind: 'sub_group',
            id: `l1-sub-${idx}`,
            timeSec: Number(tMatch[1]),
            fragments: [],
            fixes: [],
          };
          groupedSubBand.set(gKey, entry);
          pendingOrder.push(entry);
        }
        const entry = groupedSubBand.get(gKey);
        entry.fragments.push({ x: Number(box0.x || 0), text: fragMatch[1] });
        if (fixMsg) entry.fixes.push(fixMsg);
      } else {
        pendingOrder.push({
          kind: 'single',
          id: `l1-${idx}`,
          text: formatPlainQcText(it),
          fix: fixMsg,
        });
      }
    });
    pendingOrder.forEach((entry) => {
      if (entry.kind === 'sub_group') {
        entry.fragments.sort((a, b) => a.x - b.x);
        const merged = entry.fragments.map((f) => f.text).join('').slice(0, 48);
        pushUnique(
          entry.id,
          '画面质检',
          'l1',
          `第 ${entry.timeSec.toFixed(1)} 秒：文字「${merged}」位置偏低，可能会被底部字幕挡住`,
          entry.fixes.join('\n'),
        );
      } else {
        pushUnique(entry.id, '画面质检', 'l1', entry.text, entry.fix);
      }
    });
  }
  if (Array.isArray(l1?.warnings)) {
    l1.warnings.forEach((w, idx) => {
      const rawMsg = String(w?.message || '').trim();
      const fixMsg = String(w?.fixHint || rawMsg).trim();
      if (!rawMsg && !w?.userMessage) return;
      pushUnique(`l1-warn-${idx}`, '构图建议', 'l1', formatPlainQcText(w), fixMsg);
    });
  }
  const vlm = qc.level2Vlm;
  if (vlm && typeof vlm === 'object' && !vlm.skipped && vlm.passed === false) {
    const defects = Array.isArray(vlm.defects) ? vlm.defects.filter((d) => d && (d.issue || d.fixInstruction)) : [];
    if (defects.length > 0) {
      defects.slice(0, 5).forEach((d, idx) => {
        const frameTag = d.frame ? `帧${String(d.frame).replace(/^帧/, '')}` : `建议${idx + 1}`;
        const summary = formatPlainQcText(String(d.issue || d.fixInstruction || '').trim());
        const fix = String(d.fixInstruction || d.issue || '').trim();
        pushUnique(`vlm-${idx}`, frameTag, 'vlm', summary, `[${frameTag}] ${summary}${fix && fix !== summary ? ` -> ${fix}` : ''}`);
      });
    } else if (vlm.feedback) {
      pushUnique('vlm-fb', '视觉审片', 'vlm', formatPlainQcText(vlm.feedback), vlm.feedback);
    }
  }
  return items;
});

const showCompactQcDiagBar = computed(() => {
  if (!activeScene.value || activeScenePreviewWarning.value) return false;
  if (activeScene.value.qcReport?.qcDismissed) return false;
  return activeScene.value.status === 'QC_WARN' || activeQcDiagItems.value.length > 0;
});

const qcDiagHeadline = computed(() => {
  const qc = activeScene.value?.qcReport || {};
  const attempts = Number(qc.attempts || qc.qcAttempts || 0);
  const count = activeQcDiagItems.value.length;
  if (attempts >= 2 && count > 0) {
    return `后台已自动修复 ${attempts} 轮，仍有 ${count} 项建议优化`;
  }
  if (count > 0) {
    return `质检发现 ${count} 项待优化，可直接按清单一键修复`;
  }
  return '本段存在质检提示，可一键自动修复或忽略放行';
});

watch(activeQcDiagItems, (items) => {
  selectedQcDiagIds.value = items.map((it) => it.id);
  qcDiagExpanded.value = false;
}, { immediate: true });

function toggleQcDiagItem(id) {
  if (selectedQcDiagIds.value.includes(id)) {
    selectedQcDiagIds.value = selectedQcDiagIds.value.filter((x) => x !== id);
  } else {
    selectedQcDiagIds.value = [...selectedQcDiagIds.value, id];
  }
}

async function runFixSelectedQcIssues() {
  if (!activeScene.value || busy.value) return;
  const chosen = activeQcDiagItems.value.filter((it) => selectedQcDiagIds.value.includes(it.id));
  const lines = chosen.map((it, i) => `${i + 1}. ${it.fixInstruction || it.text}`);
  const instruction = lines.length > 0
    ? `请仅针对以下质检清单精准修复，保留其余正常镜头与道具造型：\n${lines.join('\n')}`
    : '请根据上一轮质检反馈修复本段构图、居中与动作问题，保留原有正常镜头。';
  await runRegenerateSceneCode(true, instruction);
}

async function dismissActiveSceneQc() {
  if (!activeScene.value || busy.value) return;
  const sceneId = activeScene.value.id;
  try {
    const res = await props.wb.request(`/api/video/scenes/${sceneId}/dismiss-qc`, { method: 'POST' });
    if (res?.scene) {
      const idx = scenes.value.findIndex((s) => s.id === sceneId);
      if (idx >= 0) scenes.value[idx] = res.scene;
    }
    qcDiagExpanded.value = false;
    props.wb.notify?.({ type: 'success', title: '已忽略告警，本段按通过放行' });
  } catch (err) {
    errorMsg.value = err.message;
  }
}

const kbBlocked = computed(() => useKnowledgeBase.value && knowledgeSourceCount.value === 0);
const canCreateProject = computed(() => !kbBlocked.value && createForm.topic.trim().length > 0);

const articleOptions = computed(() =>
  (props.wb.state?.items || []).map((it) => ({ label: it.title || it.id, value: it.id }))
);
const projectSelectOptions = computed(() =>
  projects.value.map((p) => ({ label: `${p.aspectRatio === '9:16' ? '[9:16] ' : ''}${p.title || p.topic}`, value: p.id }))
);
const styleSelectOptions = computed(() => [
  { label: 'AI 自动匹配', value: '' },
  ...styles.value.map((s) => ({ label: s.name, value: s.id })),
]);
const bgmSelectOptions = computed(() => {
  const list = bgmTracks.value.map((b) => ({ label: `${b.name} (${b.bpm} BPM)`, value: b.id }));
  return list.length ? list : [{ label: '极简鼓点 · 科技律动 (120 BPM)', value: 'pulse-minimal-120' }];
});
const voiceSelectOptions = computed(() =>
  voices.value.map((v) => ({ label: v.label || v.id, value: v.id }))
);
const fullPreviewVideoUrl = computed(() =>
  activeProject.value?.outputVideoUrl || activeProject.value?.previewVideoUrl || ''
);
const allScenesHavePreview = computed(() =>
  scenes.value.length > 0 && scenes.value.every((s) => Boolean(s.previewClipUrl || s.renderedClipUrl))
);
const exportDropdownOptions = computed(() => [
  { label: '导出 1080p 60fps MP4', key: 'export_60' },
  { label: '导出 1080p 30fps MP4', key: 'export_30' },
  { label: '导出纯静音 MP4', key: 'export_silent_30' },
  { label: '导出无字幕纯静音 MP4', key: 'export_silent_nosub_30' },
  { type: 'divider', key: 'd1' },
  { label: '下载成片 MP4', key: 'download_mp4', disabled: !activeProject.value?.outputVideoUrl },
  { label: '下载字幕 SRT', key: 'download_srt', disabled: !activeProject.value?.outputSrtUrl },
]);

function formatShotType(st) {
  const map = {
    hook_title: '开场引入',
    hero_demo: '核心演示',
    split_compare: '对照实验',
    data_reveal: '规律揭示',
    finale_punch: '定格收尾',
  };
  return map[st] || '';
}

function formatDrawMode(sub) {
  if (!sub) return '动作';
  if (sub.drawMode === 'blank' || sub.mode === 'center_blank') return '留白';
  const map = {
    concrete_action: '动作',
    camera_zoom: '运镜',
    mass_simulation: '群聚',
    diagram: '示意',
    schematic: '示意',
    transition: '转场',
    hero_reveal: '揭示',
    compare: '对照',
  };
  return map[sub.drawMode] || '动作';
}

function formatCueRange(sub) {
  const s = Number(sub?.startSec || 0).toFixed(1);
  const e = Number(sub?.endSec || 0).toFixed(1);
  return `${s}s–${e}s`;
}

function formatCueTag(sub) {
  const s = Number(sub?.startSec || 0).toFixed(1);
  const e = Number(sub?.endSec || 0).toFixed(1);
  return `[${s}s-${e}s]`;
}

const selectedCueItems = computed(() => {
  const subs = sceneEdit.subtitles || [];
  return selectedCueIndices.value
    .filter((idx) => idx >= 0 && idx < subs.length)
    .map((idx) => {
      const sub = subs[idx];
      return {
        idx,
        sub,
        startSec: Number(sub?.startSec || 0),
        endSec: Number(sub?.endSec || 0),
        displayRange: formatCueRange(sub),
        tagRange: formatCueTag(sub),
        note: String(cueInstructions[idx] || '').trim(),
      };
    })
    .sort((a, b) => (a.startSec - b.startSec) || (a.idx - b.idx));
});

const activePlayingCueIndex = computed(() => {
  const t = videoCurrentTime.value;
  if (t < 0 || !sceneEdit.subtitles.length) return -1;
  return sceneEdit.subtitles.findIndex((sub, idx) => {
    const start = Number(sub?.startSec || 0);
    const end = Number(sub?.endSec || 0);
    const isLast = idx === sceneEdit.subtitles.length - 1;
    return t >= start && (isLast ? t <= end + 0.2 : t < end);
  });
});

const activePlayingCue = computed(() =>
  activePlayingCueIndex.value >= 0 ? sceneEdit.subtitles[activePlayingCueIndex.value] : null
);

const commonInstructionPlaceholder = computed(() =>
  selectedCueItems.value.length > 0
    ? '输入选中片段的统一修改要求（可选）'
    : '输入本段画面修改要求'
);

const composedEditInstruction = computed(() => {
  const common = rewriteInstruction.value.trim();
  const items = selectedCueItems.value;
  if (!items.length) return common;

  const hasPerCueNotes = items.some((it) => it.note.length > 0);
  if (!hasPerCueNotes) {
    if (!common) return '';
    const ranges = items.map((it) => it.tagRange).join('、');
    return `请针对以下时间区间统一进行局部微调，未提及区间保持不变：\n${ranges}\n修改要求：${common}`;
  }

  const lines = ['请按以下时间区间进行局部微调，未提及区间保持不变：'];
  for (const it of items) {
    lines.push(`- ${it.tagRange} ${it.note || '（按下方公共要求调整）'}`);
  }
  if (common) {
    lines.push(`公共修改要求：${common}`);
  }
  return lines.join('\n');
});

const canSubmitPartialEdit = computed(() => Boolean(composedEditInstruction.value.trim()));

function isCueSelected(idx) {
  return selectedCueIndices.value.includes(idx);
}

function toggleCueSelect(idx) {
  const pos = selectedCueIndices.value.indexOf(idx);
  if (pos >= 0) {
    selectedCueIndices.value = selectedCueIndices.value.filter((i) => i !== idx);
  } else {
    selectedCueIndices.value = [...selectedCueIndices.value, idx];
  }
}

function removeSelectedCue(idx) {
  selectedCueIndices.value = selectedCueIndices.value.filter((i) => i !== idx);
}

function clearSelectedCues() {
  selectedCueIndices.value = [];
  Object.keys(cueInstructions).forEach((k) => { delete cueInstructions[k]; });
}

function toggleSelectAllCues() {
  if (selectedCueIndices.value.length === sceneEdit.subtitles.length) {
    selectedCueIndices.value = [];
  } else {
    selectedCueIndices.value = sceneEdit.subtitles.map((_, idx) => idx);
  }
}

function syncConceptsFromProject(proj) {
  if (!proj) return;
  conceptsWorldPreset.value = proj.worldPreset || 'nocturne';
  conceptsVisualBible.value = String(proj.factBundle?.visualBible || '');
  conceptsMeta.oneLineThesis = String(proj.factBundle?.oneLineThesis || '');
  conceptsMeta.ahaMoment = String(proj.factBundle?.ahaMoment || '');
  conceptsMeta.version = Number(proj.factBundle?.conceptVersion || 1);
  conceptsMeta.history = Array.isArray(proj.factBundle?.conceptHistory) ? proj.factBundle.conceptHistory : [];
  const list = Array.isArray(proj.conceptMetaphors) ? proj.conceptMetaphors : [];
  conceptMetaphorsDraft.value = list.map((m) => ({
    concept: m.concept || '',
    visualMode: segmentVisualModeOptions.some((o) => o.value === m.visualMode) ? m.visualMode : 'simulation_stage',
    everydayMetaphor: m.everydayMetaphor || '',
    visualAnchor: m.visualAnchor || '',
    whyItClicks: m.whyItClicks || '',
    locked: Boolean(m.locked),
  }));
}

watch(vlmSelectOptions, (opts) => {
  if (!selectedVlmKey.value) return;
  const valid = new Set();
  for (const item of opts || []) {
    if (Array.isArray(item?.children)) {
      item.children.forEach((child) => { if (child?.value) valid.add(child.value); });
    } else if (item?.value !== undefined) {
      valid.add(item.value);
    }
  }
  if (!valid.has(selectedVlmKey.value)) {
    selectedVlmKey.value = '';
  }
});

watch(activeScene, (sc, prevSc) => {
  if (!sc) return;
  const switchedScene = !prevSc || prevSc.id !== sc.id;
  if (!sc.blindContactSheetUrl && sheetViewMode.value === 'blind') {
    sheetViewMode.value = 'subtitled';
  }
  if (previewTab.value === 'sheet' && !sc.contactSheetUrl && !sc.blindContactSheetUrl && !(sc.previewFrames?.length)) {
    previewTab.value = 'scene';
  }
  sceneEdit.badge = sc.badge || '';
  sceneEdit.keyword = sc.keyword || '';
  sceneEdit.narration = sc.narration || '';
  sceneEdit.visualIntent = sc.visualIntent || '';
  sceneEdit.beatCount = sc.beatCount || 8;
  sceneEdit.subtitles = Array.isArray(sc.subtitles)
    ? sc.subtitles.map((s) => ({ ...s }))
    : [];
  if (switchedScene) {
    clearSelectedCues();
    rewriteInstruction.value = '';
    videoCurrentTime.value = -1;
    versionHistoryOpen.value = false;
    previewingHistoryIndex.value = null;
    inspectorTab.value = sc.codeContent ? 'tweak' : 'script';
  } else if (previewingHistoryIndex.value != null && (!Array.isArray(sc.codeHistory) || previewingHistoryIndex.value >= sc.codeHistory.length)) {
    previewingHistoryIndex.value = null;
  }
});

watch(activeProjectId, () => {
  propSyncUnlinkedScenes.value = [];
  previewingHistoryIndex.value = null;
});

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
    const [stRes, bgmRes, projRes, activeRes] = await Promise.all([
      props.wb.request('/api/video/styles').catch(() => ({ styles: [], knowledgeSourceCount: 0 })),
      props.wb.request('/api/video/bgm').catch(() => ({ tracks: [] })),
      props.wb.request('/api/video/projects').catch(() => ({ projects: [], knowledgeSourceCount: 0 })),
      props.wb.request('/api/video/jobs/active').catch(() => ({ activeJob: null })),
    ]);
    styles.value = stRes.styles || [];
    knowledgeSourceCount.value = Number(stRes.knowledgeSourceCount ?? projRes.knowledgeSourceCount ?? 0);
    bgmTracks.value = bgmRes.tracks || [];
    projects.value = projRes.projects || [];
    if (createForm.audioMode === 'beat_sync' && !createForm.bgmId && bgmTracks.value.length) {
      createForm.bgmId = bgmTracks.value[0].id;
      onBgmChange(createForm.bgmId);
    }
    if (activeRes?.activeJob?.id) {
      void resumeRecoveredVideoJob(activeRes.activeJob, { focusTarget: false });
    }
  } catch (err) {
    errorMsg.value = err.message;
  }
}

async function resumeRecoveredVideoJob(activeJob, { focusTarget = false } = {}) {
  const jobId = String(activeJob?.id || '').trim();
  if (!jobId) return;
  if (jobProgress.active && jobProgress.jobId === jobId) return;

  const projectId = String(activeJob.projectId || '').trim();
  const sceneId = String(activeJob.sceneId || '').trim();
  const taskLabel = String(activeJob.taskLabel || '视频制作任务').trim();
  const parsedStart = activeJob.createdAt ? Date.parse(activeJob.createdAt) : NaN;
  const startedAt = Number.isFinite(parsedStart) ? parsedStart : Date.now();

  if (projectId && (focusTarget || !activeProjectId.value)) {
    await loadProjectDetail(projectId, { preserveError: true, targetSceneId: sceneId });
  }

  let succeeded = false;
  try {
    await awaitVideoJob(jobId, `${taskLabel}进行中…`, {
      label: taskLabel,
      projectId,
      sceneId,
      startedAt,
      recovered: true,
    });
    succeeded = true;
    props.wb.notify?.({ type: 'success', title: `${taskLabel}已完成，已为你同步最新结果` });
  } catch (err) {
    if (isCancelledError(err)) {
      props.wb.notify?.({ type: 'info', title: '已停止生成，原有画面已保留' });
    } else {
      errorMsg.value = err.message;
    }
  } finally {
    endVideoProgress();
    try {
      const projRes = await props.wb.request('/api/video/projects').catch(() => null);
      if (projRes?.projects) projects.value = projRes.projects;
      if (projectId && activeProjectId.value === projectId) {
        await loadProjectDetail(projectId, { preserveError: !succeeded, targetSceneId: sceneId });
      }
    } catch {
      // ignore refresh error
    }
  }
}

function onImportArticle(itemId) {
  importItemId.value = itemId;
  const item = (props.wb.state?.items || []).find((x) => x.id === itemId);
  if (!item) return;
  createForm.topic = item.title || '';
  createForm.referenceText = (item.body || '').slice(0, 2000);
}

function onAudioModeChange(mode) {
  createForm.audioMode = mode;
  if (mode === 'beat_sync') {
    if (!createForm.bgmId) {
      createForm.bgmId = bgmTracks.value[0]?.id || 'pulse-minimal-120';
    }
    onBgmChange(createForm.bgmId);
  } else {
    createForm.bgmId = '';
  }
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
  studioStep.value = 'concepts';
  previewTab.value = 'scene';
  sheetViewMode.value = 'subtitled';
  inspectorTab.value = 'tweak';
  visualBibleExpanded.value = false;
  clearSelectedCues();
  rewriteInstruction.value = '';
  videoCurrentTime.value = -1;
  exportFps.value = 60;
  conceptsWorldPreset.value = 'nocturne';
  conceptsVisualBible.value = '';
  conceptMetaphorsDraft.value = [];
  conceptsMeta.oneLineThesis = '';
  conceptsMeta.ahaMoment = '';
  errorMsg.value = '';
}

function focusStoryboardStep() {
  studioStep.value = 'storyboard';
  previewTab.value = 'scene';
}

function focusFirstSample() {
  studioStep.value = 'sample';
  previewTab.value = 'scene';
  if (scenes.value[0]) activeSceneId.value = scenes.value[0].id;
}

function openFullPreviewTab() {
  studioStep.value = 'export';
  previewTab.value = 'full';
}

function addMetaphor() {
  conceptMetaphorsDraft.value.push({
    concept: '',
    visualMode: createForm.visualMode !== 'auto' ? createForm.visualMode : 'simulation_stage',
    everydayMetaphor: '',
    visualAnchor: '',
    whyItClicks: '',
    locked: false,
  });
}

function removeMetaphor(idx) {
  conceptMetaphorsDraft.value.splice(idx, 1);
}

async function loadProjectDetail(projectId, { preserveError = false, targetSceneId = '' } = {}) {
  if (!projectId) return;
  if (!preserveError) errorMsg.value = '';
  try {
    const data = await props.wb.request(`/api/video/projects/${projectId}`);
    activeProjectId.value = projectId;
    activeProject.value = data.project;
    syncConceptsFromProject(data.project);
    scenes.value = data.scenes || [];
    const matchedTarget = targetSceneId && scenes.value.some((s) => s.id === targetSceneId);
    activeSceneId.value = matchedTarget ? targetSceneId : (scenes.value[0]?.id || '');
    exportFps.value = data.project?.targetFps === 30 ? 30 : 60;
    const hasFullVideo = Boolean(data.project?.outputVideoUrl || data.project?.previewVideoUrl);
    if (scenes.value.length === 0) {
      studioStep.value = 'concepts';
    } else if (hasFullVideo) {
      studioStep.value = 'export';
    } else if (Boolean(scenes.value[0]?.previewClipUrl)) {
      studioStep.value = 'sample';
    } else {
      studioStep.value = 'storyboard';
    }
    if (matchedTarget && (studioStep.value === 'concepts' || studioStep.value === 'storyboard')) {
      studioStep.value = 'sample';
    }
    previewTab.value = (matchedTarget || !hasFullVideo) ? 'scene' : 'full';
  } catch (err) {
    errorMsg.value = err.message;
  }
}

async function createBaseProject() {
  const knowledgeMode = useKnowledgeBase.value ? 'KB' : 'NONE';
  const directionHint = createForm.directionNote.trim();
  const created = await props.wb.request('/api/video/projects', {
    method: 'POST',
    body: {
      itemId: importItemId.value,
      topic: createForm.topic.trim(),
      referenceText: createForm.referenceText.trim(),
      knowledgeMode,
      styleId: createForm.styleId || '',
      audioMode: createForm.audioMode,
      burnSubtitles: createForm.audioMode === 'narrated' ? createForm.burnSubtitles : false,
      targetFps: exportFps.value,
      aspectRatio: '16:9',
      contentTrack: 'auto',
      visualMode: createForm.visualMode,
      directionHint,
      worldPreset: 'nocturne',
      bgmId: createForm.audioMode === 'beat_sync' ? (createForm.bgmId || '') : '',
      bgmBpm: createForm.bgmBpm,
      bgmBeatOffsetMs: createForm.bgmBeatOffsetMs,
      voiceId: createForm.voiceId,
    },
  });
  return created.project;
}

async function createAndFindConcepts() {
  if (!canCreateProject.value) return;
  errorMsg.value = '';
  busyAction.value = 'concepts';
  try {
    const proj = await createBaseProject();
    // Attach immediately so a transient /concepts failure retries on this project instead of spawning zombies
    projects.value = [proj, ...projects.value.filter((p) => p.id !== proj.id)];
    activeProjectId.value = proj.id;
    activeProject.value = proj;
    syncConceptsFromProject(proj);
    scenes.value = [];
    studioStep.value = 'concepts';

    const signal = beginSyncVideoProgress('正在规划分镜结构…', {
      label: '视频结构规划',
      projectId: proj.id,
    });
    const res = await props.wb.request(`/api/video/projects/${proj.id}/concepts`, {
      method: 'POST',
      body: { knowledgeMode: proj.knowledgeMode },
      signal,
    });
    const updated = res.project || proj;
    projects.value = [updated, ...projects.value.filter((p) => p.id !== proj.id)];
    activeProjectId.value = proj.id;
    activeProject.value = updated;
    syncConceptsFromProject(updated);
    scenes.value = [];
    studioStep.value = 'concepts';
    props.wb.notify?.({ type: 'success', title: `已规划 ${conceptMetaphorsDraft.value.length} 个段落` });
  } catch (err) {
    if (isCancelledError(err)) {
      props.wb.notify?.({ type: 'info', title: '已停止生成，项目已保留' });
    } else {
      errorMsg.value = err.message;
    }
  } finally {
    endVideoProgress();
    busyAction.value = '';
  }
}

async function runGenerateConcepts() {
  if (!activeProject.value) return;
  errorMsg.value = '';
  busyAction.value = 'concepts';
  try {
    const lockedCards = conceptMetaphorsDraft.value
      .filter((m) => Boolean(m?.locked) && (String(m.concept || '').trim() || String(m.everydayMetaphor || '').trim()))
      .map((m) => ({
        concept: String(m.concept || '').trim(),
        visualMode: String(m.visualMode || 'simulation_stage').trim(),
        everydayMetaphor: String(m.everydayMetaphor || '').trim(),
        visualAnchor: String(m.visualAnchor || '').trim(),
        whyItClicks: String(m.whyItClicks || '').trim(),
      }));
    const hint = conceptsDirectionHint.value.trim();
    const signal = beginSyncVideoProgress(
      lockedCards.length > 0
        ? `保留 ${lockedCards.length} 项，重新规划其余段落…`
        : '正在重新规划分镜结构…',
      {
        label: '视频结构规划',
        projectId: activeProject.value.id,
      }
    );
    const res = await props.wb.request(`/api/video/projects/${activeProject.value.id}/concepts`, {
      method: 'POST',
      body: {
        knowledgeMode: activeProject.value.knowledgeMode,
        directionHint: hint,
        lockedMetaphors: lockedCards,
      },
      signal,
    });
    if (res.project) {
      activeProject.value = res.project;
      syncConceptsFromProject(res.project);
    }
    conceptsDirectionHint.value = '';
    props.wb.notify?.({ type: 'success', title: `已生成新规划 v${currentConceptVersion.value}` });
  } catch (err) {
    if (isCancelledError(err)) {
      props.wb.notify?.({ type: 'info', title: '已停止生成，原有形象已保留' });
    } else {
      errorMsg.value = err.message;
    }
  } finally {
    endVideoProgress();
    busyAction.value = '';
  }
}

async function restoreConceptHistory(historyIndex) {
  if (!activeProject.value || busy.value) return;
  errorMsg.value = '';
  busyAction.value = 'save_concepts';
  try {
    const res = await props.wb.request(`/api/video/projects/${activeProject.value.id}/concepts`, {
      method: 'PUT',
      body: { restoreHistoryIndex: historyIndex },
    });
    if (res.project) {
      activeProject.value = res.project;
      syncConceptsFromProject(res.project);
    }
    props.wb.notify?.({ type: 'success', title: `已切回形象方案 v${currentConceptVersion.value}` });
  } catch (err) {
    errorMsg.value = err.message;
  } finally {
    busyAction.value = '';
  }
}

async function runSaveConcepts() {
  if (!activeProject.value) return;
  errorMsg.value = '';
  busyAction.value = 'save_concepts';
  try {
    const res = await props.wb.request(`/api/video/projects/${activeProject.value.id}/concepts`, {
      method: 'PUT',
      body: {
        worldPreset: conceptsWorldPreset.value,
        visualBible: conceptsVisualBible.value.trim(),
        conceptMetaphors: conceptMetaphorsDraft.value,
      },
    });
    if (res.project) {
      activeProject.value = res.project;
      syncConceptsFromProject(res.project);
    }
    props.wb.notify?.({ type: 'success', title: '规划已保存' });
  } catch (err) {
    errorMsg.value = err.message;
  } finally {
    busyAction.value = '';
  }
}

async function confirmConceptsAndStoryboard() {
  if (!activeProject.value) return;
  errorMsg.value = '';
  busyAction.value = 'storyboard';
  try {
    await props.wb.request(`/api/video/projects/${activeProject.value.id}/concepts`, {
      method: 'PUT',
      body: {
        worldPreset: conceptsWorldPreset.value,
        visualBible: conceptsVisualBible.value.trim(),
        conceptMetaphors: conceptMetaphorsDraft.value,
      },
    });
    const signal = beginSyncVideoProgress('正在调用模型策划连续段落分镜…', {
      label: '视频分镜策划',
      projectId: activeProject.value.id,
    });
    const sb = await props.wb.request(`/api/video/projects/${activeProject.value.id}/storyboard`, {
      method: 'POST',
      body: {
        knowledgeMode: activeProject.value.knowledgeMode,
        worldPreset: conceptsWorldPreset.value,
        conceptMetaphors: conceptMetaphorsDraft.value,
        sceneCount: 3,
        synthesizeTts: activeProject.value.audioMode === 'narrated',
      },
      signal,
    });
    if (sb.project) {
      activeProject.value = sb.project;
      syncConceptsFromProject(sb.project);
    }
    scenes.value = sb.scenes || [];
    activeSceneId.value = scenes.value[0]?.id || '';
    studioStep.value = 'storyboard';
    previewTab.value = 'scene';
    const warnCount = Array.isArray(sb.validationWarnings) ? sb.validationWarnings.length : 0;
    props.wb.notify?.({
      type: warnCount > 0 ? 'warning' : 'success',
      title: warnCount > 0
        ? `连续段落分镜已生成（含 ${warnCount} 条静态检查告警，建议微调）`
        : `连续段落分镜已生成（${scenes.value.length} 段），请先生成第 1 段样片验收`,
    });
  } catch (err) {
    if (isCancelledError(err)) {
      props.wb.notify?.({ type: 'info', title: '已停止生成分镜，原有内容已保留' });
    } else {
      errorMsg.value = err.message;
    }
  } finally {
    endVideoProgress();
    busyAction.value = '';
  }
}

async function createAndGenerateStoryboard() {
  if (!canCreateProject.value) return;
  errorMsg.value = '';
  busyAction.value = 'storyboard';
  try {
    const proj = await createBaseProject();
    // Attach immediately so retry after /storyboard error reuses the same project
    projects.value = [proj, ...projects.value.filter((p) => p.id !== proj.id)];
    activeProjectId.value = proj.id;
    activeProject.value = proj;
    syncConceptsFromProject(proj);
    scenes.value = [];
    studioStep.value = 'concepts';

    const signal = beginSyncVideoProgress('正在调用模型策划分镜剧本…', {
      label: '视频分镜策划',
      projectId: proj.id,
    });
    const sb = await props.wb.request(`/api/video/projects/${proj.id}/storyboard`, {
      method: 'POST',
      body: {
        knowledgeMode: proj.knowledgeMode,
        skipConcepts: true,
        sceneCount: 3,
        synthesizeTts: proj.audioMode === 'narrated',
      },
      signal,
    });
    const enrichedProj = sb.project || {
      ...proj,
      factBundle: sb.factBundle || proj.factBundle || {},
      status: 'STORYBOARD_READY',
    };
    projects.value = [enrichedProj, ...projects.value.filter((p) => p.id !== proj.id)];
    activeProjectId.value = proj.id;
    activeProject.value = enrichedProj;
    syncConceptsFromProject(enrichedProj);
    scenes.value = sb.scenes || [];
    activeSceneId.value = scenes.value[0]?.id || '';
    studioStep.value = 'storyboard';
    previewTab.value = 'scene';
    const warnCount = Array.isArray(sb.validationWarnings) ? sb.validationWarnings.length : 0;
    props.wb.notify?.({
      type: warnCount > 0 ? 'warning' : 'success',
      title: warnCount > 0
        ? `分镜已生成（${scenes.value.length} 段，含 ${warnCount} 条告警）`
        : `分镜已生成（${scenes.value.length} 段）`,
    });
  } catch (err) {
    if (isCancelledError(err)) {
      props.wb.notify?.({ type: 'info', title: '已停止生成分镜，项目已保留' });
    } else {
      errorMsg.value = err.message;
    }
  } finally {
    endVideoProgress();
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
    const signal = beginSyncVideoProgress('正在重新策划分镜剧本…', {
      label: '视频分镜策划',
      projectId: activeProject.value.id,
    });
    const sb = await props.wb.request(`/api/video/projects/${activeProject.value.id}/storyboard`, {
      method: 'POST',
      body: {
        knowledgeMode: activeProject.value.knowledgeMode,
        worldPreset: conceptsWorldPreset.value || activeProject.value.worldPreset,
        conceptMetaphors: conceptMetaphorsDraft.value,
        sceneCount: isLandscapeCinema.value ? 3 : Math.max(3, scenes.value.length || 4),
        synthesizeTts: activeProject.value.audioMode === 'narrated',
      },
      signal,
    });
    if (sb.project) {
      activeProject.value = sb.project;
      syncConceptsFromProject(sb.project);
    }
    scenes.value = sb.scenes || [];
    activeSceneId.value = scenes.value[0]?.id || '';
    studioStep.value = 'storyboard';
    previewTab.value = 'scene';
    const warnCount = Array.isArray(sb.validationWarnings) ? sb.validationWarnings.length : 0;
    props.wb.notify?.({
      type: warnCount > 0 ? 'warning' : 'success',
      title: warnCount > 0 ? `分镜已重新生成（含 ${warnCount} 条告警）` : '分镜已重新生成',
    });
  } catch (err) {
    if (isCancelledError(err)) {
      props.wb.notify?.({ type: 'info', title: '已停止重分镜，原分镜已保留' });
    } else {
      errorMsg.value = err.message;
    }
  } finally {
    endVideoProgress();
    busyAction.value = '';
  }
}

async function saveActiveScene() {
  if (!activeScene.value) return;
  errorMsg.value = '';
  busyAction.value = 'save_scene';
  try {
    const body = {
      badge: sceneEdit.badge,
      keyword: sceneEdit.keyword,
      narration: sceneEdit.subtitles.length
        ? sceneEdit.subtitles.map((s) => s.text).filter(Boolean).join(' ')
        : sceneEdit.narration,
      visualIntent: sceneEdit.visualIntent,
      beatCount: sceneEdit.beatCount,
    };
    if (sceneEdit.subtitles.length) {
      body.subtitles = sceneEdit.subtitles;
    }
    const res = await props.wb.request(`/api/video/scenes/${activeScene.value.id}`, {
      method: 'PUT',
      body,
    });
    const idx = scenes.value.findIndex((s) => s.id === activeScene.value.id);
    if (idx >= 0) scenes.value[idx] = res.scene;
    props.wb.notify?.({ type: 'success', title: '分镜修改已保存' });
  } catch (err) {
    errorMsg.value = err.message;
  } finally {
    busyAction.value = '';
  }
}

const sceneVideoRef = ref(null);
const rewriteInputRef = ref(null);
const pendingSeekSec = ref(null);

function extractStartSecFromInstruction(text) {
  const m = String(text || '').match(/(\d+(?:\.\d+)?)\s*(?:s|秒)?\s*[-–~至到]\s*(\d+(?:\.\d+)?)\s*(?:s|秒)?/i);
  if (!m) return null;
  const start = Number(m[1]);
  return Number.isFinite(start) && start >= 0 ? start : null;
}

function seekToCue(sub) {
  const target = Math.max(0, Number(sub?.startSec || 0) + 0.08);
  previewTab.value = 'scene';
  videoCurrentTime.value = target;
  if (sceneVideoRef.value && Number.isFinite(sceneVideoRef.value.duration) && sceneVideoRef.value.duration > 0.1) {
    const maxSeek = Math.max(0, sceneVideoRef.value.duration - 0.1);
    sceneVideoRef.value.currentTime = Math.min(target, maxSeek);
  } else {
    pendingSeekSec.value = target;
  }
}

function onSceneVideoTimeUpdate(event) {
  const el = event?.target || sceneVideoRef.value;
  if (!el) return;
  const t = Number(el.currentTime);
  if (Number.isFinite(t)) {
    videoCurrentTime.value = t;
  }
}

function onSceneVideoLoaded() {
  if (pendingSeekSec.value == null || !sceneVideoRef.value) return;
  const rawDur = Number(sceneVideoRef.value.duration);
  const maxSeek = Number.isFinite(rawDur) && rawDur > 0.1 ? rawDur - 0.1 : pendingSeekSec.value;
  const target = Math.min(Math.max(0, pendingSeekSec.value), maxSeek);
  sceneVideoRef.value.currentTime = target;
  videoCurrentTime.value = target;
  pendingSeekSec.value = null;
}

async function runRegenerateSceneCode(preserveExistingCode = true, instructionOverride = null) {
  if (!activeScene.value || !activeProject.value) return;
  const projectId = activeProject.value.id;
  const sceneId = activeScene.value.id;
  clearErrorState();
  busyAction.value = 'scene_code';
  const ins = instructionOverride !== null
    ? String(instructionOverride).trim()
    : (preserveExistingCode ? composedEditInstruction.value.trim() : rewriteInstruction.value.trim());
  const focusSec = preserveExistingCode
    ? (selectedCueItems.value.length ? selectedCueItems.value[0].startSec : extractStartSecFromInstruction(ins))
    : null;
  let succeeded = false;
  try {
    const res = await props.wb.request(`/api/video/scenes/${sceneId}/regenerate-code`, {
      method: 'POST',
      body: {
        instruction: ins,
        preserveExistingCode: Boolean(preserveExistingCode),
        async: true,
        ...buildVlmBodyFields(),
      },
    });
    if (res.async && res.jobId) {
      await awaitVideoJob(
        res.jobId,
        preserveExistingCode && ins
          ? '正在局部微调代码、质检并生成 30fps 预览…'
          : '正在生成本段代码、6 帧拼图与 30fps 预览…',
        {
          label: preserveExistingCode && ins ? '视频单段代码精修' : '视频单段代码生成',
          projectId,
          sceneId,
        }
      );
      await loadProjectDetail(projectId, { preserveError: false });
      activeSceneId.value = sceneId;
    } else if (res.scene) {
      const idx = scenes.value.findIndex((s) => s.id === sceneId);
      if (idx >= 0) scenes.value[idx] = res.scene;
    }
    succeeded = true;
    previewingHistoryIndex.value = null;
    pendingSeekSec.value = focusSec;
    const latestScene = scenes.value.find((s) => s.id === sceneId);
    const hasPreviewWarn = Boolean(latestScene?.previewWarning || latestScene?.qcReport?.previewWarning);
    previewTab.value = (hasPreviewWarn && !latestScene?.previewClipUrl && hasContactSheet.value) ? 'sheet' : 'scene';
    inspectorTab.value = 'tweak';
    if (instructionOverride === null) {
      clearSelectedCues();
      rewriteInstruction.value = '';
    }
    props.wb.notify?.({
      type: (latestScene?.status === 'QC_WARN' || hasPreviewWarn) ? 'warning' : 'success',
      title: hasPreviewWarn
        ? '本段已保存，可重新渲染预览'
        : (latestScene?.status === 'QC_WARN' ? '预览已生成（含质检告警）' : '本段预览已生成'),
    });
  } catch (err) {
    if (isCancelledError(err)) {
      props.wb.notify?.({ type: 'info', title: '已停止生成，原有画面已保留' });
    } else {
      lastFailedAction.value = preserveExistingCode ? 'partial_edit' : 'scene_regen';
      errorMsg.value = err.message;
    }
  } finally {
    endVideoProgress();
    busyAction.value = '';
    if (!succeeded) {
      try {
        await loadProjectDetail(projectId, { preserveError: true });
      } catch {
        // Keep the primary error message visible
      }
    }
  }
}

async function runPreviewSceneOnly(previewFps = 30) {
  if (!activeScene.value) return;
  const sceneId = activeScene.value.id;
  clearErrorState();
  busyAction.value = 'preview_only';
  try {
    const signal = beginSyncVideoProgress(`正在重新渲染 ${previewFps}fps 预览…`, {
      label: '视频预览重渲染',
      projectId: activeProject.value?.id || '',
      sceneId,
    });
    const res = await props.wb.request(`/api/video/scenes/${sceneId}/preview-only`, {
      method: 'POST',
      body: { previewFps },
      signal,
    });
    if (res.scene) {
      const idx = scenes.value.findIndex((s) => s.id === sceneId);
      if (idx >= 0) scenes.value[idx] = res.scene;
    }
    previewingHistoryIndex.value = null;
    previewTab.value = 'scene';
    props.wb.notify?.({ type: 'success', title: `已更新 ${previewFps}fps 预览` });
  } catch (err) {
    if (isCancelledError(err)) {
      props.wb.notify?.({ type: 'info', title: '已停止重渲染，原有预览已保留' });
    } else {
      lastFailedAction.value = 'preview_only';
      errorMsg.value = err.message;
    }
  } finally {
    endVideoProgress();
    busyAction.value = '';
  }
}

async function runOptimizeScenePerformance() {
  if (!activeScene.value?.codeContent) return;
  const perfIns = '请优化本段 Canvas 2D 绘制性能防止渲染超时：把大量静态重复元素（如满碗米粒、点阵、复杂背景）在模块顶层用 lib.createCanvas(lib.W, lib.H) 离屏预渲染一次，在 render(t) 中直接 ctx.drawImage 复用；减少每帧循环内 shadowBlur 与上百个独立渐变，确保单帧耗时 < 60ms，同时完整保留当前视觉构图与微调效果。';
  await runRegenerateSceneCode(true, perfIns);
}

async function runRegenerateProjectProps() {
  if (!activeProject.value) return;
  const projectId = activeProject.value.id;
  clearErrorState();
  busyAction.value = 'regen_props';
  let succeeded = false;
  try {
    const res = await props.wb.request(`/api/video/projects/${projectId}/props/regenerate`, {
      method: 'POST',
      body: {
        instruction: propInstruction.value.trim(),
        preserveExistingCode: Boolean(activePropLibrary.value.ready),
        async: true,
      },
    });
    let payload = res;
    if (res.async && res.jobId) {
      settingsDrawerOpen.value = false;
      propSheetModalOpen.value = false;
      const jobOut = await awaitVideoJob(res.jobId, '正在精绘本片专属矢量道具并智能同步到视频…', {
        label: '视频本片专属道具生成',
        projectId,
      });
      payload = jobOut || {};
    }
    succeeded = true;
    await loadProjectDetail(projectId, { preserveError: false });
    const refreshed = Array.isArray(payload.autoRefreshedSceneIds) ? payload.autoRefreshedSceneIds : [];
    const unlinked = Array.isArray(payload.unlinkedScenes) ? payload.unlinkedScenes : [];
    propSyncUnlinkedScenes.value = unlinked;
    propInstruction.value = '';
    if (refreshed.length > 0 && unlinked.length === 0) {
      props.wb.notify?.({ type: 'success', title: `道具已更新，已刷新 ${refreshed.length} 段预览` });
    } else if (refreshed.length > 0 && unlinked.length > 0) {
      props.wb.notify?.({ type: 'success', title: `已刷新 ${refreshed.length} 段预览，另有 ${unlinked.length} 段待同步` });
    } else if (unlinked.length > 0) {
      props.wb.notify?.({ type: 'warning', title: `道具已更新，${unlinked.length} 个旧段落待同步` });
    } else {
      props.wb.notify?.({ type: 'success', title: '道具已更新' });
    }
    if (activePropLibrary.value.sheetUrl && !refreshed.length) {
      propSheetModalOpen.value = true;
    }
  } catch (err) {
    if (isCancelledError(err)) {
      props.wb.notify?.({ type: 'info', title: '已停止道具精绘，原有道具与视频已保留' });
    } else {
      errorMsg.value = err.message;
    }
  } finally {
    endVideoProgress();
    busyAction.value = '';
    if (!succeeded) {
      try {
        await loadProjectDetail(projectId, { preserveError: true });
      } catch {
      }
    }
  }
}

async function runSyncPropsToScenes(sceneIdsOverride = null) {
  if (!activeProject.value) return;
  const projectId = activeProject.value.id;
  const targetIds = Array.isArray(sceneIdsOverride) && sceneIdsOverride.length
    ? sceneIdsOverride
    : propSyncUnlinkedScenes.value.map((s) => s.sceneId).filter(Boolean);
  if (!targetIds.length) return;
  clearErrorState();
  busyAction.value = 'sync_props';
  let succeeded = false;
  try {
    const res = await props.wb.request(`/api/video/projects/${projectId}/props/sync-scenes`, {
      method: 'POST',
      body: {
        sceneIds: targetIds,
        async: true,
        ...buildVlmBodyFields(),
      },
    });
    if (res.async && res.jobId) {
      await awaitVideoJob(res.jobId, `正在为 ${targetIds.length} 个旧段落接入新道具并重绘预览…`, {
        label: '视频道具同步重绘',
        projectId,
      });
    }
    succeeded = true;
    propSyncUnlinkedScenes.value = [];
    await loadProjectDetail(projectId, { preserveError: false });
    previewTab.value = 'scene';
    props.wb.notify?.({ type: 'success', title: `已完成 ${targetIds.length} 个旧段落的新道具接入与视频刷新` });
  } catch (err) {
    if (isCancelledError(err)) {
      props.wb.notify?.({ type: 'info', title: '已停止接入同步，已完成段落已保留' });
    } else {
      errorMsg.value = err.message;
    }
  } finally {
    endVideoProgress();
    busyAction.value = '';
    if (!succeeded) {
      try {
        await loadProjectDetail(projectId, { preserveError: true });
      } catch {
      }
    }
  }
}

function openVlmRefineModal() {
  if (!activeScene.value || !activeProject.value) return;
  vlmRefineFocusInput.value = composedEditInstruction.value.trim();
  vlmRefineModalOpen.value = true;
}

async function submitVlmRefineFromModal() {
  if (!selectedVlmKey.value) {
    props.wb.notify?.({
      type: 'warning',
      title: '请先选择一个多模态视觉模型（VLM），再开始看图精修',
    });
    return;
  }
  const focusText = vlmRefineFocusInput.value.trim();
  vlmRefineModalOpen.value = false;
  await runVlmRefineScene(focusText);
}

async function runVlmRefineScene(focusOverride = null) {
  if (!activeScene.value || !activeProject.value) return;
  if (!selectedVlmKey.value) {
    vlmRefineModalOpen.value = true;
    props.wb.notify?.({
      type: 'warning',
      title: '请先选择一个多模态视觉模型（VLM），再点击「开始 VLM 看图精修」',
    });
    return;
  }
  const projectId = activeProject.value.id;
  const sceneId = activeScene.value.id;
  const instructionText = typeof focusOverride === 'string'
    ? focusOverride.trim()
    : composedEditInstruction.value.trim();
  clearErrorState();
  busyAction.value = 'vlm_refine';
  let succeeded = false;
  try {
    const res = await props.wb.request(`/api/video/scenes/${sceneId}/vlm-refine`, {
      method: 'POST',
      body: {
        instruction: instructionText,
        async: true,
        ...buildVlmBodyFields(),
      },
    });
    let finalRes = res;
    if (res.async && res.jobId) {
      finalRes = (await awaitVideoJob(res.jobId, 'VLM 正在审阅 6 帧无字幕拼图并定点精修造型与构图…', {
        label: '视频VLM看图精修',
        projectId,
        sceneId,
      })) || res;
      await loadProjectDetail(projectId, { preserveError: false });
      activeSceneId.value = sceneId;
    } else if (res.scene) {
      const idx = scenes.value.findIndex((s) => s.id === sceneId);
      if (idx >= 0) scenes.value[idx] = res.scene;
    }
    succeeded = true;
    previewingHistoryIndex.value = null;
    previewTab.value = 'scene';
    props.wb.notify?.({
      type: 'success',
      title: finalRes.refined === false
        ? 'VLM 看图审片已通过，当前画面未发现严重造型或构图缺陷'
        : 'VLM 看图审片并完成定点精修，新预览已更新',
    });
  } catch (err) {
    if (isCancelledError(err)) {
      props.wb.notify?.({ type: 'info', title: '已停止 VLM 看图精修，原有画面已保留' });
    } else {
      errorMsg.value = err.message;
    }
  } finally {
    endVideoProgress();
    busyAction.value = '';
    if (!succeeded) {
      try {
        await loadProjectDetail(projectId, { preserveError: true });
      } catch {
      }
    }
  }
}

async function runRecoveryAction(actionKey) {
  if (actionKey === 'open_ai_settings') {
    props.wb.openSettings?.('ai');
  } else if (actionKey === 'open_settings') {
    settingsDrawerOpen.value = true;
  } else if (actionKey === 'optimize_perf') {
    await runOptimizeScenePerformance();
  } else if (actionKey === 'preview_15fps') {
    await runPreviewSceneOnly(15);
  } else if (actionKey === 'full_rewrite') {
    await runRegenerateSceneCode(false);
  } else if (actionKey === 'resume_all') {
    await runGenerateAllScenes();
  } else if (actionKey === 'retry_partial') {
    await runRegenerateSceneCode(true);
  } else if (actionKey === 'rollback_prev') {
    await runRollbackSceneCode(0);
  }
}

async function runRollbackSceneCode(historyIndex = 0) {
  if (!activeScene.value) return;
  const idxArg = typeof historyIndex === 'number' && Number.isFinite(historyIndex) ? historyIndex : 0;
  clearErrorState();
  busyAction.value = 'rollback';
  try {
    const res = await props.wb.request(`/api/video/scenes/${activeScene.value.id}/rollback`, {
      method: 'POST',
      body: { historyIndex: idxArg },
    });
    const idx = scenes.value.findIndex((s) => s.id === activeScene.value.id);
    if (idx >= 0) scenes.value[idx] = res.scene;
    previewingHistoryIndex.value = null;
    previewTab.value = 'scene';
    props.wb.notify?.({ type: 'success', title: '已无损切换为当前生效版（原版本已归档到版本线）' });
  } catch (err) {
    errorMsg.value = err.message;
  } finally {
    busyAction.value = '';
  }
}

async function runDeleteSceneVersion(target = 'history', historyIndex = 0) {
  if (!activeScene.value) return;
  if (target === 'current') {
    const ok = props.wb.confirmAction
      ? await props.wb.confirmAction({
          title: '删除当前版本',
          content: `确认删除当前生效版 v${activeScene.value.codeVersion || 1} 并自动切换到上一版吗？`,
          positiveText: '确认删除',
          type: 'error',
        })
      : window.confirm('确认删除当前生效版并切到上一版？');
    if (!ok) return;
  }
  clearErrorState();
  busyAction.value = 'delete_version';
  try {
    const res = await props.wb.request(`/api/video/scenes/${activeScene.value.id}/versions/delete`, {
      method: 'POST',
      body: { target, historyIndex },
    });
    const idx = scenes.value.findIndex((s) => s.id === activeScene.value.id);
    if (idx >= 0) scenes.value[idx] = res.scene;
    if (target === 'current' || previewingHistoryIndex.value === historyIndex) {
      previewingHistoryIndex.value = null;
    } else if (previewingHistoryIndex.value != null && historyIndex < previewingHistoryIndex.value) {
      previewingHistoryIndex.value = previewingHistoryIndex.value - 1;
    }
    props.wb.notify?.({
      type: 'success',
      title: target === 'current' ? '已删除当前版并切换到上一版' : '已清理该历史版本',
    });
  } catch (err) {
    errorMsg.value = err.message;
  } finally {
    busyAction.value = '';
  }
}

async function awaitVideoJob(jobId, fallbackMsg = '任务执行中…', meta = {}) {
  videoAbortController = new AbortController();
  const signal = videoAbortController.signal;
  jobProgress.active = true;
  jobProgress.percent = 5;
  jobProgress.message = fallbackMsg;
  jobProgress.jobId = jobId;
  jobProgress.indeterminate = false;
  jobProgress.cancelling = false;
  props.wb.registerVideoTask?.({
    label: meta.label || '视频制作任务',
    jobId,
    projectId: meta.projectId !== undefined ? meta.projectId : (activeProjectId.value || ''),
    sceneId: meta.sceneId || '',
    startedAt: meta.startedAt || Date.now(),
    recovered: Boolean(meta.recovered),
    onCancel: stopActiveVideoTask,
  });

  let terminalStatus = '';
  let terminalError = '';
  let terminalResult = null;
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
        if (data.status === 'DONE' || data.status === 'FAILED' || data.status === 'CANCELLED') {
          terminalStatus = data.status;
          terminalError = String(data.errorMessage || data.message || '');
          if (data.data && typeof data.data === 'object') terminalResult = data.data;
          else if (data.result && typeof data.result === 'object') terminalResult = data.result;
        }
      }, { signal });
    }
  } catch (err) {
    if (isCancelledError(err) || signal.aborted) {
      const cancelErr = new Error('已停止生成，原有画面已保留。');
      cancelErr.code = 'USER_CANCELLED';
      cancelErr.cancelled = true;
      throw cancelErr;
    }
    // Fallback to snapshot polling
  }

  let consecutivePollErrors = 0;
  for (let i = 0; i < 360 && !terminalStatus; i++) {
    if (signal.aborted) {
      const cancelErr = new Error('已停止生成，原有画面已保留。');
      cancelErr.code = 'USER_CANCELLED';
      cancelErr.cancelled = true;
      throw cancelErr;
    }
    try {
      const snap = await props.wb.request(`/api/video/jobs/${jobId}`, { timeoutMs: 25000, signal });
      consecutivePollErrors = 0;
      const job = snap.job || {};
      if (typeof job.progress === 'number') jobProgress.percent = job.progress;
      if (typeof job.message === 'string' && job.message.trim()) jobProgress.message = job.message.trim();
      if (job.status === 'DONE' || job.status === 'FAILED' || job.status === 'CANCELLED') {
        terminalStatus = job.status;
        terminalError = String(job.errorMessage || '');
        if (job.result && typeof job.result === 'object') terminalResult = job.result;
        break;
      }
    } catch (pollErr) {
      if (isCancelledError(pollErr) || signal.aborted) {
        const cancelErr = new Error('已停止生成，原有画面已保留。');
        cancelErr.code = 'USER_CANCELLED';
        cancelErr.cancelled = true;
        throw cancelErr;
      }
      consecutivePollErrors += 1;
      if (consecutivePollErrors >= 5) {
        throw pollErr;
      }
    }
    await new Promise((r) => window.setTimeout(r, 2000));
  }

  if (terminalStatus === 'CANCELLED') {
    const cancelErr = new Error('已停止生成，原有画面已保留。');
    cancelErr.code = 'USER_CANCELLED';
    cancelErr.cancelled = true;
    throw cancelErr;
  }
  if (terminalStatus === 'FAILED') {
    throw new Error(terminalError || '后台任务执行失败，请稍后重试。');
  }
  if (!terminalStatus) {
    throw new Error('后台任务等待超时，请刷新项目状态查看最新结果。');
  }
  return terminalResult;
}

async function runGenerateFirstSample() {
  if (!activeProject.value) return;
  const projectId = activeProject.value.id;
  errorMsg.value = '';
  busyAction.value = 'gen_sample';
  let succeeded = false;
  try {
    const res = await props.wb.request(`/api/video/projects/${projectId}/generate-all-scenes`, {
      method: 'POST',
      body: { sampleOnly: true, force: false, async: true, ...buildVlmBodyFields() },
    });
    if (res.async && res.jobId) {
      await awaitVideoJob(res.jobId, '正在生成第 1 段 30 秒样片代码、6 帧拼图与预览…', {
        label: '视频首段样片生成',
        projectId,
        sceneId: scenes.value[0]?.id || '',
      });
    }
    succeeded = true;
  } catch (err) {
    if (isCancelledError(err)) {
      props.wb.notify?.({ type: 'info', title: '已停止生成第 1 段样片' });
    } else {
      errorMsg.value = err.message;
    }
  } finally {
    endVideoProgress();
    busyAction.value = '';
    try {
      await loadProjectDetail(projectId, { preserveError: !succeeded });
      previewTab.value = 'scene';
      if (succeeded) {
        props.wb.notify?.({ type: 'success', title: '第 1 段 30 秒样片已就绪，请检查视频与 6 帧拼图后决定放行' });
      }
    } catch {
    }
  }
}

async function approveAndGenerateAll() {
  if (!activeProject.value) return;
  errorMsg.value = '';
  try {
    const appRes = await props.wb.request(`/api/video/projects/${activeProject.value.id}/sample-approve`, {
      method: 'POST',
      body: {},
    });
    if (appRes.project) activeProject.value = appRes.project;
    await runGenerateAllScenes();
  } catch (err) {
    errorMsg.value = err.message;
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
      body: { force: false, async: true, ...buildVlmBodyFields() },
    });
    if (res.async && res.jobId) {
      await awaitVideoJob(res.jobId, '正在生成剩余段落并无损瞬拼整片预览…', {
        label: '视频全片并发生成',
        projectId,
      });
    } else if (Array.isArray(res.scenes)) {
      scenes.value = res.scenes;
    }
    succeeded = true;
  } catch (err) {
    if (isCancelledError(err)) {
      props.wb.notify?.({ type: 'info', title: '已停止全片生成，已生成的段落已保留' });
    } else {
      lastFailedAction.value = 'gen_all';
      errorMsg.value = err.message;
    }
  } finally {
    endVideoProgress();
    busyAction.value = '';
    try {
      await loadProjectDetail(projectId, { preserveError: !succeeded });
      if (succeeded && (activeProject.value?.previewVideoUrl || activeProject.value?.outputVideoUrl)) {
        previewTab.value = 'full';
        props.wb.notify?.({ type: 'success', title: `全部 ${scenes.value.length} 段与整片预览已就绪` });
      }
    } catch {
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
  } else if (key === 'export_silent_30') {
    await runRenderProject(30, 'silent');
  } else if (key === 'export_silent_nosub_30') {
    await runRenderProject(30, 'silent', true);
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
    props.wb.notify?.({ type: 'success', title: '风格已切换' });
  } catch (err) {
    errorMsg.value = err.message;
  } finally {
    busyAction.value = '';
  }
}

async function runRenderProject(fpsOverride, audioModeOverride = '', hideSubtitles = false) {
  if (!activeProject.value) return;
  const targetFps = (fpsOverride === 30 || fpsOverride === 60) ? fpsOverride : exportFps.value;
  const isSilent = audioModeOverride === 'silent';
  const isNoSubSilent = isSilent && Boolean(hideSubtitles);
  if (!isSilent) exportFps.value = targetFps;
  errorMsg.value = '';
  busyAction.value = 'render';
  try {
    const reqBody = { fps: targetFps, async: true, ...buildVlmBodyFields() };
    if (isSilent) reqBody.audioModeOverride = 'silent';
    if (hideSubtitles) reqBody.hideSubtitles = true;
    const res = await props.wb.request(`/api/video/projects/${activeProject.value.id}/render`, {
      method: 'POST',
      body: reqBody,
    });
    if (res.async && res.jobId) {
      await awaitVideoJob(
        res.jobId,
        isNoSubSilent
          ? '正在导出无字幕纯静音 MP4（剪映二创）…'
          : (isSilent ? '正在导出纯静音 MP4（剪映后期）…' : `正在导出 ${targetFps}fps MP4 成片…`),
        {
          label: isNoSubSilent ? '无字幕纯静音视频导出' : (isSilent ? '纯静音视频导出' : '视频成片导出'),
          projectId: activeProject.value.id,
        },
      );
    }
    await loadProjectDetail(activeProject.value.id);
    previewTab.value = 'full';
    if (activeProject.value?.outputVideoUrl) {
      triggerFileDownload(
        activeProject.value.outputVideoUrl,
        isNoSubSilent
          ? 'ordo-video-1080p-silent-nosub.mp4'
          : (isSilent ? 'ordo-video-1080p-silent.mp4' : `ordo-video-1080p-${targetFps}fps.mp4`),
      );
    }
    props.wb.notify?.({
      type: 'success',
      title: isNoSubSilent
        ? '无字幕纯静音 MP4 已导出'
        : (isSilent ? '纯静音 MP4 已导出' : `MP4 已导出 (${targetFps}fps)`),
    });
  } catch (err) {
    if (isCancelledError(err)) {
      props.wb.notify?.({ type: 'info', title: '已停止 MP4 导出' });
    } else {
      errorMsg.value = err.message;
    }
  } finally {
    endVideoProgress();
    busyAction.value = '';
  }
}

async function runDeleteActiveProject() {
  if (!activeProject.value) return;
  const ok = props.wb.confirmAction
    ? await props.wb.confirmAction({
        title: '删除视频项目',
        message: `确认删除「${activeProject.value.title || activeProject.value.topic}」及其所有段落吗？此操作不可撤销。`,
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
    const signal = beginSyncVideoProgress('正在调用模型编译自定义风格…', {
      label: '视频风格编译',
      projectId: activeProjectId.value || '',
    });
    const res = await props.wb.request('/api/video/styles/import', {
      method: 'POST',
      body: {
        name: styleImportForm.name.trim() || '自定义风格',
        rawInput: styleImportForm.rawInput.trim(),
      },
      signal,
    });
    importedStyle.value = res.style;
    importedAdaptNotes.value = res.adaptNotes || [];
    styles.value = [res.style, ...styles.value.filter((s) => s.id !== res.style.id)];
    props.wb.notify?.({ type: 'success', title: '风格编译完成' });
  } catch (err) {
    if (isCancelledError(err)) {
      props.wb.notify?.({ type: 'info', title: '已停止风格编译' });
    } else {
      errorMsg.value = err.message;
    }
  } finally {
    endVideoProgress();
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

watch(() => props.wb.videoReturnRequest?.value, async (req) => {
  if (!req) return;
  if (req.projectId && activeProjectId.value !== req.projectId) {
    await loadProjectDetail(req.projectId, { preserveError: true, targetSceneId: req.sceneId || '' });
  } else if (req.sceneId && activeSceneId.value !== req.sceneId && scenes.value.some((s) => s.id === req.sceneId)) {
    activeSceneId.value = req.sceneId;
    if (studioStep.value === 'concepts' || studioStep.value === 'storyboard') {
      studioStep.value = 'sample';
    }
    previewTab.value = 'scene';
  }
  if (req.jobId && !jobProgress.active) {
    try {
      const snap = await props.wb.request(`/api/video/jobs/${encodeURIComponent(req.jobId)}`);
      const job = snap?.job;
      if (job && !['DONE', 'FAILED', 'CANCELLED'].includes(job.status)) {
        void resumeRecoveredVideoJob({
          ...job,
          taskLabel: req.label || job.taskLabel || '视频制作任务',
        }, { focusTarget: false });
      }
    } catch {
      // ignore if job no longer exists
    }
  }
});

watch(() => props.wb.videoTaskFinishedSeq?.value, async (seq, prev) => {
  if (!seq || seq === prev) return;
  try {
    const projRes = await props.wb.request('/api/video/projects').catch(() => null);
    if (projRes?.projects) projects.value = projRes.projects;
    if (activeProjectId.value) {
      await loadProjectDetail(activeProjectId.value, { preserveError: true });
    }
  } catch {
    // ignore refresh error
  }
});

onMounted(() => {
  bootstrapVideoStudio();
});
</script>

<style scoped>
.vp-page {
  display: flex;
  flex-direction: column;
  width: 100%;
  max-width: 1420px;
  margin: 0 auto;
  padding: 14px 20px 24px;
  gap: 12px;
  min-height: calc(100vh - 20px);
  box-sizing: border-box;
}
.vp-topbar {
  display: flex;
  flex-direction: row;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 9px 14px;
}
.vp-topbar-group {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.vp-select-project { width: 240px; max-width: 54vw; }
.vp-chip-row {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.vp-dir-chip {
  padding: 5px 11px;
  border-radius: 999px;
  border: 1px solid var(--border-subtle, rgba(15, 23, 42, 0.12));
  background: var(--bg-surface, rgba(255, 255, 255, 0.72));
  color: var(--text-secondary);
  font-size: 12.5px;
  font-weight: 500;
  cursor: pointer;
  transition: border-color 0.15s ease, background 0.15s ease, color 0.15s ease;
}
.vp-dir-chip:hover:not(:disabled) {
  border-color: var(--accent, #e11d48);
  color: var(--text-primary);
}
.vp-dir-chip.active {
  border-color: var(--accent, #e11d48);
  background: var(--accent-soft, rgba(225, 29, 72, 0.10));
  color: var(--accent-text, var(--accent, #e11d48));
  font-weight: 600;
}
.vp-style-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
  max-height: 256px;
  overflow-y: auto;
  padding-right: 2px;
}
.vp-style-card {
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 7px 9px;
  border-radius: 10px;
  border: 1px solid var(--border-subtle, rgba(15, 23, 42, 0.10));
  background: var(--bg-surface, rgba(255, 255, 255, 0.72));
  color: var(--text-primary);
  text-align: left;
  cursor: pointer;
  transition: border-color 0.15s ease, background 0.15s ease, box-shadow 0.15s ease;
  min-width: 0;
}
.vp-style-card:hover:not(:disabled) {
  border-color: var(--accent, #e11d48);
}
.vp-style-card.active {
  border-color: var(--accent, #e11d48);
  background: var(--accent-soft, rgba(225, 29, 72, 0.09));
  box-shadow: 0 0 0 1px var(--accent, #e11d48) inset;
}
.vp-style-swatch {
  position: relative;
  width: 44px;
  height: 28px;
  border-radius: 6px;
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 4px;
  box-sizing: border-box;
  border: 1px solid rgba(15, 23, 42, 0.12);
  overflow: hidden;
}
.vp-style-swatch-auto {
  background: linear-gradient(135deg, #0B1221 0%, #3B82F6 45%, #F59E0B 78%, #FBF8F1 100%);
}
.vp-swatch-auto-dot {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: #ffffff;
  box-shadow: 0 0 0 2px rgba(15, 23, 42, 0.22);
}
.vp-swatch-card {
  width: 100%;
  height: 100%;
  border: 1px solid transparent;
  padding: 3px 4px;
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 3px;
}
.vp-swatch-line {
  display: block;
  width: 72%;
  height: 2.5px;
  border-radius: 2px;
  opacity: 0.9;
}
.vp-swatch-bar {
  display: block;
  width: 46%;
  height: 3px;
  border-radius: 2px;
}
.vp-style-name {
  font-size: 12.5px;
  font-weight: 550;
  color: var(--text-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.vp-audio-seg {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 4px;
  padding: 3px;
  border-radius: 10px;
  background: rgba(148, 163, 184, 0.14);
}
.vp-audio-seg-btn {
  border: none;
  background: transparent;
  color: var(--text-secondary);
  font-size: 12.5px;
  font-weight: 500;
  padding: 7px 6px;
  border-radius: 7px;
  cursor: pointer;
  transition: background 0.15s ease, color 0.15s ease, box-shadow 0.15s ease;
  white-space: nowrap;
}
.vp-audio-seg-btn.active {
  background: var(--surface-elevated, #ffffff);
  color: var(--text-primary);
  font-weight: 600;
  box-shadow: 0 1px 4px rgba(15, 23, 42, 0.10);
}
@media (max-width: 520px) {
  .vp-style-grid { grid-template-columns: 1fr; }
}
.vp-btn-meta {
  margin-left: 6px;
  padding: 1px 6px;
  border-radius: 999px;
  font-size: 11px;
  background: rgba(148, 163, 184, 0.16);
  color: var(--text-secondary);
  max-width: 110px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.vp-split-arrow { padding: 0 8px !important; }
.vp-stepper-wrap {
  display: flex;
  justify-content: center;
  padding: 4px 0 2px;
}
.vp-stepper {
  display: inline-flex;
  flex-direction: row;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 5px;
  border-radius: 14px;
  background: rgba(15, 23, 42, 0.045);
  border: 1px solid rgba(15, 23, 42, 0.06);
  flex-wrap: wrap;
}
.vp-step-item {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 7px;
  border: 1px solid transparent;
  background: transparent;
  color: var(--text-secondary, #475569);
  font-size: 14.5px;
  font-weight: 500;
  padding: 10px 26px;
  min-height: 42px;
  border-radius: 10px;
  cursor: pointer;
  transition: background 0.16s ease, color 0.16s ease, border-color 0.16s ease, box-shadow 0.16s ease;
}
.vp-step-item:hover:not(:disabled):not(.active) {
  background: rgba(255, 255, 255, 0.7);
  color: var(--text-primary, #0f172a);
}
.vp-step-item:disabled { opacity: 0.42; cursor: not-allowed; }
.vp-step-item.done:not(.active) {
  color: var(--text-primary, #1e293b);
}
.vp-step-item.active {
  background: var(--surface-elevated, #ffffff);
  border-color: rgba(244, 63, 94, 0.22);
  color: var(--accent, #e11d48);
  font-weight: 650;
  box-shadow: 0 2px 8px rgba(15, 23, 42, 0.07);
}
.vp-step-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #10b981;
  flex-shrink: 0;
}

.vp-concepts-panel {
  padding: 18px 20px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.vp-concepts-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.vp-thesis-line { margin: 4px 0 0; font-size: 13px; color: var(--text-secondary); }
.vp-concepts-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.vp-concepts-regen-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.vp-concepts-regen-bar > :first-child { flex: 1 1 360px; }
.vp-concepts-lock-pill {
  padding: 4px 10px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  color: var(--accent, #e11d48);
  background: var(--accent-soft, rgba(225, 29, 72, 0.10));
  white-space: nowrap;
}
.vp-concepts-history-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  padding: 8px 12px;
  border-radius: 10px;
  background: var(--surface-muted, rgba(15, 23, 42, 0.04));
}
.vp-concepts-history-label { font-size: 12px; font-weight: 600; color: var(--text-secondary); }
.vp-concepts-ver-pill {
  border: 1px solid var(--border-subtle, rgba(15, 23, 42, 0.10));
  background: var(--surface-card, #ffffff);
  color: var(--text-secondary);
  border-radius: 8px;
  padding: 4px 10px;
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.15s ease;
}
.vp-concepts-ver-pill:hover:not(:disabled):not(.active) {
  border-color: var(--accent, #e11d48);
  color: var(--text-primary);
}
.vp-concepts-ver-pill.active {
  border-color: var(--accent, #e11d48);
  background: var(--accent-soft, rgba(225, 29, 72, 0.10));
  color: var(--accent, #e11d48);
  font-weight: 600;
  cursor: default;
}
.vp-concepts-ver-preview { opacity: 0.78; font-weight: 400; }
.vp-concepts-bible-row { display: flex; flex-direction: column; gap: 10px; }
.vp-aha-box {
  padding: 8px 12px;
  border-radius: 10px;
  background: var(--accent-soft, rgba(245, 158, 11, 0.10));
  font-size: 13px;
  color: var(--text-primary);
}
.vp-metaphor-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
  gap: 12px;
}
.vp-metaphor-card {
  padding: 12px;
  border-radius: 12px;
  border: 1px solid var(--border-subtle, rgba(0, 0, 0, 0.09));
  display: flex;
  flex-direction: column;
  gap: 8px;
  transition: border-color 0.15s ease, background 0.15s ease;
}
.vp-metaphor-card.locked {
  border-color: var(--accent, #e11d48);
  background: var(--accent-soft, rgba(225, 29, 72, 0.04));
}
.vp-metaphor-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.vp-metaphor-head-ops { display: flex; align-items: center; gap: 8px; }
.vp-metaphor-lock-btn {
  border: 1px solid var(--border-subtle, rgba(15, 23, 42, 0.14));
  background: transparent;
  color: var(--text-secondary);
  border-radius: 6px;
  padding: 2px 8px;
  font-size: 11.5px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.15s ease;
}
.vp-metaphor-lock-btn:hover:not(:disabled) {
  border-color: var(--accent, #e11d48);
  color: var(--accent, #e11d48);
}
.vp-metaphor-lock-btn.active {
  border-color: var(--accent, #e11d48);
  background: var(--accent, #e11d48);
  color: #ffffff;
}
.vp-metaphor-add {
  min-height: 160px;
  border: 1.5px dashed var(--border-subtle, rgba(148, 163, 184, 0.4));
  border-radius: 12px;
  background: transparent;
  color: var(--text-secondary);
  cursor: pointer;
  font-size: 13px;
}
.vp-metaphor-add:hover { border-color: var(--accent, #f59e0b); color: var(--text-primary); }

.vp-shot-pill {
  font-size: 10.5px;
  padding: 1px 6px;
  border-radius: 999px;
  background: var(--accent-soft, rgba(245, 158, 11, 0.14));
  color: var(--accent-text, #b45309);
}
.vp-pane-head-ops { display: flex; align-items: center; gap: 6px; }
.vp-visual-bible {
  padding: 8px 12px;
  font-size: 12px;
  line-height: 1.5;
  color: var(--text-secondary);
  background: var(--accent-soft, rgba(245, 158, 11, 0.08));
  border-bottom: 1px solid var(--border-subtle, rgba(0, 0, 0, 0.08));
}
.vp-select-article { width: 220px; }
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
.vp-icon-close { border: none; background: transparent; cursor: pointer; font-size: 18px; color: inherit; line-height: 1; }
.vp-create-wrap { width: 100%; }
.vp-create-card { width: 100%; padding: 22px 24px; display: flex; flex-direction: column; gap: 18px; }
.vp-create-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding-bottom: 14px;
  border-bottom: 1px solid var(--border-subtle, rgba(0, 0, 0, 0.08));
}
.vp-create-title-row { display: flex; align-items: center; gap: 10px; }
.vp-create-title { margin: 0; font-size: 17px; font-weight: 650; }
.vp-create-head-actions { display: flex; align-items: center; gap: 16px; flex-wrap: wrap; }
.vp-kb-switch { display: inline-flex; align-items: center; gap: 8px; font-size: 13px; font-weight: 500; color: var(--text-primary); cursor: pointer; }
.vp-kb-count { font-size: 12px; padding: 2px 8px; border-radius: 999px; background: var(--accent-soft, rgba(245, 158, 11, 0.14)); color: var(--accent-text, #b45309); }
.vp-kb-count.empty { background: rgba(239, 68, 68, 0.14); color: #dc2626; }
.vp-create-grid { display: grid; grid-template-columns: minmax(0, 1.55fr) minmax(300px, 1fr); gap: 24px; align-items: start; }
.vp-col-main, .vp-col-side { display: flex; flex-direction: column; gap: 14px; }
.vp-field { display: flex; flex-direction: column; gap: 5px; }
.vp-field label { font-size: 12.5px; font-weight: 550; color: var(--text-secondary); }
.vp-field-head { display: flex; align-items: center; justify-content: space-between; }
.vp-field-ops { display: flex; align-items: center; gap: 10px; }
.vp-progress-bar { padding: 10px 16px; display: flex; flex-direction: column; gap: 6px; }
.vp-progress-top { display: flex; align-items: center; justify-content: space-between; font-size: 13px; }
.vp-progress-msg { color: var(--text-primary); }
.vp-progress-pct { color: var(--accent-text, #b45309); font-variant-numeric: tabular-nums; }
.vp-progress-track { height: 6px; border-radius: 999px; background: rgba(148, 163, 184, 0.22); overflow: hidden; }
.vp-progress-fill { height: 100%; border-radius: 999px; background: var(--accent, #f59e0b); transition: width 0.25s ease; }
.vp-custom-style-list { display: flex; flex-direction: column; gap: 6px; padding-top: 8px; border-top: 1px solid var(--border-subtle, rgba(0, 0, 0, 0.08)); }
.vp-custom-style-list label { font-size: 12px; color: var(--text-secondary); }
.vp-custom-style-item { display: flex; align-items: center; justify-content: space-between; padding: 6px 10px; border-radius: 8px; background: rgba(148, 163, 184, 0.08); font-size: 13px; }
.vp-inline-switch { display: flex; align-items: center; gap: 8px; font-size: 13px; color: var(--text-secondary); padding-top: 2px; }
.vp-silent-hint { padding: 10px 12px; border-radius: 10px; font-size: 12.5px; line-height: 1.5; color: var(--text-secondary); background: rgba(56, 189, 248, 0.08); border: 1px dashed rgba(56, 189, 248, 0.38); }
.vp-side-foot { margin-top: 8px; display: flex; flex-direction: column; gap: 6px; }

.vp-studio-shell {
  display: flex;
  flex-direction: column;
  gap: 12px;
  flex: 1;
  min-height: 0;
}
.vp-scene-bar {
  display: flex;
  flex-direction: row;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 8px 12px;
  flex-wrap: wrap;
}
.vp-scene-strip {
  display: flex;
  align-items: center;
  gap: 8px;
  flex: 1;
  min-width: 0;
  overflow-x: auto;
  padding: 2px 0;
}
.vp-scene-pill {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 6px 12px;
  border-radius: 999px;
  border: 1px solid var(--border-subtle, rgba(0, 0, 0, 0.09));
  background: transparent;
  color: var(--text-primary);
  font-size: 13px;
  cursor: pointer;
  white-space: nowrap;
  flex-shrink: 0;
  transition: border-color 0.15s ease, background 0.15s ease;
}
.vp-scene-pill:hover {
  border-color: var(--accent, #f59e0b);
}
.vp-scene-pill.active {
  border-color: var(--accent, #f59e0b);
  background: var(--accent-soft, rgba(245, 158, 11, 0.11));
  font-weight: 600;
}
.vp-scene-pill.warn {
  border-color: #f59e0b;
}
.vp-scene-pill-idx {
  font-weight: 700;
  font-size: 12px;
  color: var(--text-secondary);
}
.vp-scene-pill.active .vp-scene-pill-idx {
  color: var(--accent-text, #b45309);
}
.vp-scene-pill-title {
  max-width: 170px;
  overflow: hidden;
  text-overflow: ellipsis;
}
.vp-scene-pill-dur {
  font-size: 11.5px;
  color: var(--text-secondary);
  font-variant-numeric: tabular-nums;
}
.vp-status-dot {
  width: 7px;
  height: 7px;
  border-radius: 999px;
  background: rgba(148, 163, 184, 0.55);
  flex-shrink: 0;
}
.vp-status-dot.st-code_ready, .vp-status-dot.st-rendered { background: #10b981; }
.vp-status-dot.st-qc_warn { background: #f59e0b; }
.vp-status-dot.st-qc_failed { background: #ef4444; }
.vp-scene-bar-ops {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}
.vp-visual-bible-drawer {
  display: flex;
  flex-direction: row;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 14px;
  font-size: 12.5px;
  line-height: 1.55;
  color: var(--text-secondary);
  background: var(--accent-soft, rgba(245, 158, 11, 0.08));
}
.vp-visual-bible-text { flex: 1; min-width: 0; }
.vp-visual-bible-text strong { color: var(--text-primary); }

.vp-studio-dual {
  display: grid;
  grid-template-columns: minmax(0, 1.32fr) minmax(380px, 1fr);
  gap: 16px;
  flex: 1;
  min-height: 580px;
  align-items: stretch;
}
.vp-pane {
  display: flex;
  flex-direction: column;
  padding: 0;
  overflow: hidden;
  min-width: 0;
}
.vp-stage-pane, .vp-inspector-pane {
  max-height: calc(100vh - 188px);
  min-height: 560px;
}
.vp-pane-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  padding: 11px 16px;
  border-bottom: 1px solid var(--border-subtle, rgba(0, 0, 0, 0.08));
  font-size: 13.5px;
  flex-shrink: 0;
}
.vp-stage-title-group {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.vp-stage-title-group strong {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.vp-seg-tabs {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 3px;
  border-radius: 10px;
  background: rgba(148, 163, 184, 0.14);
}
.vp-seg-tab {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  border: none;
  background: transparent;
  color: var(--text-secondary);
  font-size: 12px;
  font-weight: 500;
  padding: 4px 10px;
  border-radius: 7px;
  cursor: pointer;
  white-space: nowrap;
  transition: background 0.15s ease, color 0.15s ease;
}
.vp-seg-tab.active {
  background: var(--surface-elevated, #ffffff);
  color: var(--text-primary);
  font-weight: 600;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.08);
}
.vp-tab-count {
  min-width: 16px;
  height: 16px;
  padding: 0 5px;
  border-radius: 999px;
  font-size: 10.5px;
  line-height: 16px;
  text-align: center;
  background: var(--accent, #f59e0b);
  color: #fff;
}
.vp-pill { font-size: 11.5px; padding: 2px 8px; border-radius: 999px; background: var(--accent-soft, rgba(245, 158, 11, 0.14)); color: var(--accent-text, #b45309); }
.vp-status-pill { font-size: 11px; padding: 1px 7px; border-radius: 999px; background: rgba(100, 116, 139, 0.14); white-space: nowrap; }
.vp-status-pill.st-code_ready, .vp-status-pill.st-rendered { background: rgba(16, 185, 129, 0.16); color: #059669; }
.vp-status-pill.st-qc_warn { background: rgba(245, 158, 11, 0.2); color: #d97706; font-weight: 700; }
.vp-mini-tag { font-size: 11px; padding: 1px 6px; border-radius: 6px; background: rgba(148, 163, 184, 0.14); color: var(--text-secondary); white-space: nowrap; }
.vp-tag-blank { background: rgba(99, 102, 241, 0.14); color: #4f46e5; }

.vp-stage-wrap {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: flex-start;
  padding: 18px 20px;
  gap: 12px;
  overflow-y: auto;
}
.vp-cinema-frame {
  width: 100%;
  aspect-ratio: 16 / 9;
  border-radius: 14px;
  overflow: hidden;
  background: #080e1a;
  border: 1.5px solid rgba(148, 163, 184, 0.24);
  display: flex;
  align-items: center;
  justify-content: center;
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
.vp-video-el { width: 100%; height: 100%; object-fit: contain; background: #000; }
.vp-stage-empty { display: flex; align-items: center; justify-content: center; }

.vp-quality-note {
  width: 100%;
  text-align: right;
  font-size: 12px;
  color: var(--text-tertiary, #64748b);
  margin-top: -2px;
  padding: 0 2px;
}

.vp-live-cue-bar {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 12px;
  border-radius: 10px;
  background: rgba(148, 163, 184, 0.10);
  font-size: 13px;
}
.vp-live-cue-time {
  font-family: monospace;
  font-size: 12px;
  color: var(--accent-text, #b45309);
  font-weight: 600;
  white-space: nowrap;
}
.vp-live-cue-text {
  color: var(--text-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.vp-sheet-box {
  width: 100%;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.vp-sheet-head { display: flex; align-items: center; justify-content: space-between; font-size: 12.5px; }
.vp-sheet-tabs { display: flex; gap: 6px; }
.vp-sheet-tab {
  border: 1px solid var(--border-subtle, rgba(0, 0, 0, 0.12));
  background: transparent;
  color: var(--text-secondary);
  font-size: 12px;
  padding: 3px 11px;
  border-radius: 999px;
  cursor: pointer;
}
.vp-sheet-tab.active {
  background: var(--accent-soft, rgba(245, 158, 11, 0.16));
  border-color: var(--accent, #f59e0b);
  color: var(--accent-text, #b45309);
  font-weight: 600;
}
.vp-sheet-ext-link {
  font-size: 12px;
  color: var(--text-secondary);
  text-decoration: none;
}
.vp-sheet-ext-link:hover { color: var(--text-primary); }
.vp-sheet-img {
  width: 100%;
  border-radius: 10px;
  border: 1px solid var(--border-subtle, rgba(0, 0, 0, 0.12));
  display: block;
}
.vp-kf-strip { display: flex; gap: 8px; justify-content: center; flex-wrap: wrap; }
.vp-kf-thumb { width: 92px; aspect-ratio: 9 / 16; object-fit: cover; border-radius: 8px; border: 1px solid var(--border-subtle); }
.vp-vlm-box {
  width: 100%;
  padding: 9px 12px;
  border-radius: 10px;
  background: rgba(59, 130, 246, 0.09);
  color: var(--text-primary);
  font-size: 12.5px;
  line-height: 1.5;
}
.vp-vlm-box.warn { background: rgba(245, 158, 11, 0.14); color: #b45309; }
.vp-qc-warn-box {
  width: 100%;
  padding: 9px 12px;
  border-radius: 10px;
  background: rgba(245, 158, 11, 0.14);
  color: #b45309;
  font-size: 12.5px;
}
.vp-qc-diag-card {
  width: 100%;
  border-radius: 10px;
  border: 1px solid rgba(245, 158, 11, 0.28);
  background: rgba(245, 158, 11, 0.08);
  overflow: hidden;
}
.vp-qc-diag-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 12px;
  flex-wrap: wrap;
}
.vp-qc-diag-summary {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12.5px;
  font-weight: 600;
  color: #92400e;
  min-width: 0;
}
.vp-qc-diag-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #f59e0b;
  flex-shrink: 0;
}
.vp-qc-diag-ops {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}
.vp-qc-diag-link {
  border: none;
  background: transparent;
  color: #b45309;
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  padding: 2px 4px;
}
.vp-qc-diag-link:hover { text-decoration: underline; }
.vp-qc-diag-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 8px 12px 10px;
  border-top: 1px solid rgba(245, 158, 11, 0.18);
  background: rgba(255, 255, 255, 0.55);
}
.vp-qc-diag-item {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  font-size: 12.5px;
  line-height: 1.48;
  color: var(--text-primary);
  cursor: pointer;
}
.vp-qc-diag-item.unchecked { opacity: 0.5; }
.vp-qc-diag-check {
  margin-top: 3px;
  accent-color: var(--accent, #e11d48);
  flex-shrink: 0;
}
.vp-qc-diag-tag {
  flex-shrink: 0;
  padding: 1px 6px;
  border-radius: 6px;
  font-size: 11px;
  font-weight: 600;
  background: rgba(245, 158, 11, 0.16);
  color: #b45309;
}
.vp-qc-diag-tag.l1 {
  background: rgba(239, 68, 68, 0.12);
  color: #b91c1c;
}
.vp-qc-diag-text { flex: 1; min-width: 0; }

/* 右宽栏：画面微调与多段卡片 */
.vp-tweak-pane {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-height: 0;
}
.vp-tweak-scroll {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 12px 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.vp-tweak-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.vp-tweak-hint {
  font-size: 12px;
  color: var(--text-secondary);
}
.vp-cue-list {
  display: flex;
  flex-direction: column;
  gap: 9px;
}
.vp-cue-card {
  position: relative;
  padding: 10px 12px;
  border-radius: 11px;
  border: 1px solid var(--border-subtle, rgba(0, 0, 0, 0.09));
  background: transparent;
  display: flex;
  flex-direction: column;
  gap: 6px;
  cursor: pointer;
  transition: border-color 0.15s ease, background 0.15s ease, box-shadow 0.15s ease;
}
.vp-cue-card:hover {
  border-color: rgba(148, 163, 184, 0.45);
}
.vp-cue-card.playing {
  box-shadow: inset 3px 0 0 #10b981;
}
.vp-cue-card.selected {
  border-color: var(--accent, #f59e0b);
  background: var(--accent-soft, rgba(245, 158, 11, 0.07));
}
.vp-cue-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.vp-cue-head-left {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.vp-cue-time-btn {
  border: none;
  background: rgba(148, 163, 184, 0.13);
  color: var(--text-primary);
  font-family: monospace;
  font-size: 11.5px;
  padding: 2px 7px;
  border-radius: 6px;
  cursor: pointer;
  white-space: nowrap;
}
.vp-cue-time-btn:hover {
  background: var(--accent-soft, rgba(245, 158, 11, 0.2));
  color: var(--accent-text, #b45309);
}
.vp-cue-selected-badge {
  font-size: 11px;
  font-weight: 600;
  color: var(--accent-text, #b45309);
  white-space: nowrap;
}
.vp-cue-text {
  font-size: 13.5px;
  font-weight: 550;
  color: var(--text-primary);
  line-height: 1.45;
}
.vp-cue-desc {
  font-size: 12.5px;
  color: var(--text-secondary);
  line-height: 1.5;
  white-space: normal;
  overflow: visible;
  word-break: break-word;
}
.vp-cue-inline-edit {
  padding-top: 4px;
}
.vp-legacy-narration {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.vp-legacy-narration-text {
  margin: 0;
  padding: 10px 12px;
  border-radius: 10px;
  background: rgba(148, 163, 184, 0.08);
  font-size: 13px;
  line-height: 1.55;
  color: var(--text-primary);
}

/* 吸底微调提交区 */
.vp-tweak-footer {
  flex-shrink: 0;
  padding: 12px 16px 14px;
  border-top: 1px solid var(--border-subtle, rgba(0, 0, 0, 0.08));
  background: var(--surface-elevated, rgba(255, 255, 255, 0.72));
  display: flex;
  flex-direction: column;
  gap: 9px;
}
.vp-selected-chips-bar {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.vp-chips-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--text-secondary);
  white-space: nowrap;
}
.vp-chips-list {
  display: flex;
  align-items: center;
  gap: 5px;
  flex-wrap: wrap;
  flex: 1;
  min-width: 0;
}
.vp-range-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 7px;
  border-radius: 999px;
  background: var(--accent-soft, rgba(245, 158, 11, 0.16));
  color: var(--accent-text, #b45309);
  font-family: monospace;
  font-size: 11.5px;
  font-weight: 600;
}
.vp-chip-x {
  border: none;
  background: transparent;
  color: inherit;
  cursor: pointer;
  font-size: 13px;
  line-height: 1;
  padding: 0 1px;
}
.vp-chips-clear {
  border: none;
  background: transparent;
  color: var(--text-secondary);
  font-size: 12px;
  cursor: pointer;
  padding: 2px 4px;
}
.vp-chips-clear:hover { color: var(--text-primary); }

.vp-inspector {
  flex: 1;
  min-height: 0;
  padding: 14px 16px;
  display: flex;
  flex-direction: column;
  gap: 12px;
  overflow-y: auto;
}
.vp-sub-list { display: flex; flex-direction: column; gap: 8px; }
.vp-sub-list > label { font-size: 12.5px; font-weight: 550; color: var(--text-secondary); }
.vp-sub-row {
  padding: 9px 10px;
  border-radius: 9px;
  border: 1px solid var(--border-subtle, rgba(0, 0, 0, 0.08));
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.vp-sub-meta { display: flex; align-items: center; justify-content: space-between; font-size: 11.5px; }
.vp-scene-edit-actions { display: flex; flex-direction: column; gap: 8px; }
.vp-scene-edit-sub-row { display: flex; gap: 8px; align-items: center; }
.vp-sub-time { font-family: monospace; color: var(--text-secondary); }
.vp-sub-verb { font-size: 11.5px; color: var(--text-secondary); line-height: 1.45; }
.vp-divider { border: none; border-top: 1px solid var(--border-subtle, rgba(0, 0, 0, 0.08)); margin: 4px 0; }
.vp-modal-card.vp-settings-modal {
  width: min(1180px, 94vw);
  max-width: 94vw;
  min-height: min(620px, 84vh);
  max-height: 92vh;
  padding: 28px 34px;
  box-sizing: border-box;
}
.vp-modal-card.vp-vlm-modal {
  width: min(860px, 94vw);
  max-width: 94vw;
  max-height: 90vh;
  padding: 26px 30px;
  box-sizing: border-box;
}
.vp-vlm-sheet-preview {
  border-radius: 12px;
  overflow: hidden;
  border: 1px solid var(--border-subtle, rgba(0, 0, 0, 0.1));
  background: #f8f5ef;
}
.vp-vlm-sheet-preview img {
  display: block;
  width: 100%;
  max-height: 300px;
  object-fit: contain;
}
.vp-vlm-modal-footer {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 10px;
  padding-top: 6px;
}
.vp-modal-inline-error {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 10px 14px;
  margin-bottom: 14px;
  border-radius: 10px;
  border: 1px solid rgba(239, 68, 68, 0.32);
  background: rgba(239, 68, 68, 0.08);
  color: #b91c1c;
  font-size: 13px;
  line-height: 1.45;
}
.vp-settings-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1.35fr);
  gap: 32px;
  align-items: start;
}
.vp-settings-grid.single-col {
  grid-template-columns: 1fr;
}
.vp-settings-col {
  display: flex;
  flex-direction: column;
  gap: 18px;
  min-width: 0;
}
.vp-settings-modal :deep(.workspace-model-select) {
  width: 100%;
  min-width: 0;
  max-width: 100%;
  flex: 0 0 auto;
}
.vp-props-col {
  padding: 22px;
  border-radius: 14px;
  border: 1px solid var(--border-subtle, rgba(0, 0, 0, 0.08));
  background: rgba(148, 163, 184, 0.06);
}
.vp-prop-mini-thumb {
  border-radius: 10px;
  overflow: hidden;
  border: 1px solid var(--border-subtle, rgba(0, 0, 0, 0.1));
  background: #f8f5ef;
  cursor: pointer;
}
.vp-prop-mini-thumb img {
  display: block;
  width: 100%;
  max-height: 320px;
  object-fit: contain;
}
.vp-prop-unlinked-box {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 10px;
  border-radius: 10px;
  border: 1px solid rgba(245, 158, 11, 0.35);
  background: rgba(245, 158, 11, 0.1);
}
.vp-drawer-ops-row {
  display: flex;
  align-items: center;
  gap: 8px;
}
.vp-progress-right {
  display: inline-flex;
  align-items: center;
  gap: 10px;
}
.vp-progress-fill.indeterminate {
  width: 38%;
  animation: vp-progress-slide 1.25s ease-in-out infinite;
}
@keyframes vp-progress-slide {
  0% { transform: translateX(-100%); }
  100% { transform: translateX(300%); }
}
.vp-props-sync-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 14px;
  border-radius: 12px;
  border: 1px solid rgba(245, 158, 11, 0.35);
  background: rgba(245, 158, 11, 0.08);
  font-size: 12.5px;
}
.vp-props-sync-text {
  line-height: 1.5;
  color: var(--text-primary);
}
.vp-props-sync-ops {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}
.vp-history-preview-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  padding: 8px 12px;
  border-radius: 10px;
  border: 1px solid rgba(59, 130, 246, 0.35);
  background: rgba(59, 130, 246, 0.08);
  font-size: 12px;
  margin-bottom: 10px;
}
.vp-history-preview-text {
  line-height: 1.45;
  color: var(--text-primary);
  min-width: 0;
  flex: 1;
}
.vp-history-preview-ops {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}
.vp-tag-hist-view {
  background: rgba(59, 130, 246, 0.14);
  color: #1d4ed8;
}
.vp-tag-vlm-degraded {
  background: rgba(249, 115, 22, 0.16);
  color: #c2410c;
  border: 1px solid rgba(249, 115, 22, 0.34);
  cursor: help;
}
.vp-version-item {
  cursor: pointer;
  transition: border-color 0.15s ease, background 0.15s ease;
}
.vp-version-item:hover {
  border-color: rgba(59, 130, 246, 0.45);
}
.vp-version-item.viewing {
  border-color: #3b82f6;
  box-shadow: 0 0 0 1px rgba(59, 130, 246, 0.25);
  background: rgba(59, 130, 246, 0.07);
}
.vp-ver-viewing-pill {
  font-size: 10.5px;
  font-weight: 600;
  padding: 1px 6px;
  border-radius: 999px;
  background: rgba(59, 130, 246, 0.15);
  color: #1d4ed8;
}
.vp-version-ops {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  margin-left: auto;
}
.vp-settings-drawer-body { display: flex; flex-direction: column; gap: 16px; }
.vp-drawer-ops { display: flex; flex-direction: column; gap: 8px; }
.vp-error-main {
  display: flex;
  flex-direction: column;
  gap: 8px;
  flex: 1;
  min-width: 0;
}
.vp-error-text {
  line-height: 1.5;
}
.vp-recovery-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
}
.vp-warn-recoverable {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.vp-stage-empty-ops {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  justify-content: center;
}
.vp-version-panel {
  border-bottom: 1px solid var(--border-subtle, rgba(0, 0, 0, 0.08));
  padding: 10px 16px;
  background: rgba(148, 163, 184, 0.06);
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: 230px;
  overflow-y: auto;
}
.vp-version-panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 12px;
}
.vp-version-mem-hint {
  font-size: 11px;
  color: var(--text-secondary);
}
.vp-version-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.vp-version-item {
  padding: 8px 10px;
  border-radius: 9px;
  border: 1px solid var(--border-subtle, rgba(0, 0, 0, 0.08));
  background: var(--surface-elevated, rgba(255, 255, 255, 0.8));
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.vp-version-item.current {
  border-color: var(--accent, #f43f5e);
  background: rgba(244, 63, 94, 0.05);
}
.vp-version-meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.vp-version-tag {
  font-family: monospace;
  font-size: 11.5px;
  font-weight: 700;
  color: var(--text-primary);
}
.vp-version-time {
  font-size: 11px;
  color: var(--text-secondary);
  margin-right: auto;
}
.vp-version-desc {
  font-size: 12px;
  line-height: 1.45;
  color: var(--text-secondary);
  word-break: break-word;
}
.vp-version-empty {
  font-size: 12px;
  color: var(--text-secondary);
  padding: 6px 2px;
}
.vp-budget-box {
  padding: 12px;
  border-radius: 12px;
  border: 1px solid var(--border-subtle, rgba(0, 0, 0, 0.08));
  background: rgba(148, 163, 184, 0.06);
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.vp-budget-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.vp-budget-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--text-primary);
}
.vp-budget-sub {
  font-size: 12px;
  color: var(--text-secondary);
  margin-top: 2px;
}
.vp-budget-toggle {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  font-weight: 550;
  color: var(--text-primary);
  cursor: pointer;
  white-space: nowrap;
}
.vp-budget-note {
  margin: 0;
  font-size: 11.5px;
  line-height: 1.5;
  color: var(--text-secondary);
}
.vp-prop-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.vp-prop-chip {
  font-size: 11.5px;
  padding: 2px 8px;
  border-radius: 999px;
  border: 1px solid var(--border-subtle, rgba(0, 0, 0, 0.1));
  background: var(--surface-elevated, #ffffff);
  color: var(--text-primary);
}
.vp-prop-ops {
  display: flex;
  gap: 6px;
}
.vp-modal-card.vp-modal-wide {
  width: min(1120px, 94vw);
  max-width: 94vw;
  padding: 26px 32px;
  box-sizing: border-box;
}
.vp-prop-sheet-wrap {
  border-radius: 12px;
  overflow: hidden;
  border: 1px solid var(--border-subtle, rgba(0, 0, 0, 0.1));
  background: #0b1120;
}
.vp-prop-sheet-img {
  display: block;
  width: 100%;
  height: auto;
}
.vp-prop-manifest-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.vp-prop-manifest-item {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  padding: 6px 10px;
  border-radius: 8px;
  background: rgba(148, 163, 184, 0.08);
}
.vp-prop-manifest-item code {
  font-size: 11.5px;
  color: var(--accent, #f43f5e);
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
.vp-modal-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 14px; }
.vp-modal-head h3 { margin: 0; font-size: 16px; }
.vp-modal-head-ops { display: flex; align-items: center; gap: 10px; }
.vp-modal-body { display: flex; flex-direction: column; gap: 12px; }
.vp-btn-row { display: flex; gap: 8px; align-items: center; }
.vp-adapt-box { padding: 8px 12px; border-radius: 10px; background: rgba(245, 158, 11, 0.12); font-size: 12px; line-height: 1.5; }
.vp-tryon-preview { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; }
.vp-tryon-img, .vp-tryon-video { width: 220px; aspect-ratio: 16 / 9; border-radius: 10px; object-fit: cover; background: #0b1120; }

@media (max-width: 1080px) {
  .vp-create-grid, .vp-studio-dual, .vp-settings-grid {
    grid-template-columns: 1fr;
  }
  .vp-stage-pane, .vp-inspector-pane {
    max-height: none;
    min-height: 0;
  }
  .vp-page {
    padding: 10px 12px 20px;
  }
  .vp-select-project {
    width: 180px;
  }
}
</style>
