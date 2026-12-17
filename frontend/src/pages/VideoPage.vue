<template>
  <section id="page-video" class="vp-shell" aria-labelledby="video-title">
    <h1 id="video-title" class="sr-only" tabindex="-1">{{ wb.l('视频制作', 'Video Studio') }}</h1>

    <!-- 顶部精简操作条（对齐剪映 / OpenCut 顶部栏） -->
    <header class="vp-topbar">
      <div class="vp-topbar-left">
        <n-select
          id="video-item-select"
          :value="selectedItemId"
          size="small"
          :options="itemSelectOptions"
          :disabled="busyAny"
          class="vp-item-select"
          @update:value="onItemSelectChange"
        />
        <n-button
          id="video-ai-storyboard-btn"
          secondary
          size="small"
          :loading="generatingStoryboard && storyboardMode === 'ai'"
          :disabled="busyAny || !aiCanClick || !selectedArticle"
          @click="runStoryboard('ai')"
        >
          {{ wb.l('AI 拆镜', 'AI Split') }}
        </n-button>
        <n-button
          id="video-local-storyboard-btn"
          quaternary
          size="small"
          :loading="generatingStoryboard && storyboardMode === 'local'"
          :disabled="busyAny || !selectedArticle"
          @click="runStoryboard('local')"
        >
          {{ wb.l('本地拆镜', 'Local Split') }}
        </n-button>
      </div>

      <div class="vp-topbar-center">
        <div class="pref-seg-group">
          <button
            type="button"
            class="pref-seg-btn"
            :class="{ active: aspectRatio === '9:16' }"
            :disabled="exporting"
            @click="aspectRatio = '9:16'"
          >
            9:16
          </button>
          <button
            type="button"
            class="pref-seg-btn"
            :class="{ active: aspectRatio === '16:9' }"
            :disabled="exporting"
            @click="aspectRatio = '16:9'"
          >
            16:9
          </button>
        </div>
      </div>

      <div class="vp-topbar-right">
        <n-button
          v-if="exportedUrl"
          id="video-reopen-export-btn"
          quaternary
          size="small"
          @click="exportModalOpen = true"
        >
          {{ wb.l('成品', 'Result') }}
        </n-button>
        <n-button
          id="video-export-srt-btn"
          quaternary
          size="small"
          :disabled="busyAny || !scenes.length"
          @click="downloadSrt"
        >
          SRT
        </n-button>
        <n-button
          id="video-export-audio-btn"
          quaternary
          size="small"
          :loading="exportingAudio"
          :disabled="busyAny || !scenes.length"
          @click="downloadCombinedAudio"
        >
          {{ wb.l('导出配音', 'Audio') }}
        </n-button>
        <n-button
          id="video-export-mp4-btn"
          type="primary"
          size="small"
          :loading="exporting"
          :disabled="busyAny || !scenes.length"
          @click="runExportMp4"
        >
          {{ exporting ? exportStatusText : wb.l('导出 MP4', 'Export MP4') }}
        </n-button>
      </div>
    </header>

    <p v-if="videoError" id="video-error" class="vp-error-bar" role="alert">
      <span>{{ videoError }}</span>
      <button type="button" class="vp-error-close" @click="videoError = ''">×</button>
    </p>

    <!-- 中间主体：剪映 / OpenCut 弹性三栏工作区（支持拖动分隔条自由调宽） -->
    <div ref="mainGridRef" class="vp-main-grid" :style="mainGridStyle">
      <!-- 左栏：分镜脚本 + 单幕独立倍速 + 单幕真声录制/上传 -->
      <aside class="vp-pane vp-left-pane">
        <div class="vp-pane-head">
          <span class="vp-pane-title">{{ wb.l('分镜', 'Scenes') }} ({{ scenes.length }})</span>
          <n-button
            id="video-add-scene-btn"
            quaternary
            size="tiny"
            :disabled="busyAny || scenes.length >= 10"
            @click="addScene"
          >
            {{ wb.l('+ 加一幕', '+ Scene') }}
          </n-button>
        </div>

        <div id="video-scenes-list" class="vp-scenes-scroll">
          <article
            v-for="(scene, idx) in scenes"
            :key="scene.id"
            class="vp-scene-card"
            :class="{ active: activeSceneIndex === idx }"
            @click="jumpToScene(idx)"
          >
            <div class="vp-scene-head">
              <div class="vp-scene-head-left">
                <span class="vp-scene-idx">#{{ idx + 1 }}</span>
                <input
                  v-model="scene.badge"
                  type="text"
                  class="vp-badge-input"
                  maxlength="12"
                  :placeholder="wb.l('标签', 'Tag')"
                  :disabled="busyAny"
                  @click.stop
                />
                <span class="vp-scene-dur">{{ getSceneDurationSec(scene).toFixed(1) }}s</span>
                <button
                  type="button"
                  class="vp-motion-chip"
                  :class="{ 'is-active': scene.motion?.type && scene.motion.type !== 'none' }"
                  @click.stop="openSceneMotion(idx)"
                >
                  {{ getMotionLabel(scene.motion?.type || 'none', wb.isEn.value) }}
                </button>
                <span v-if="scene.audioSource === 'upload' || scene.audioSource === 'record'" class="vp-voice-tag is-real">
                  {{ wb.l('真声', 'Real') }}
                </span>
                <span v-else-if="scene.audioBase64" class="vp-voice-tag is-ai">AI</span>
              </div>

              <div class="vp-scene-head-ops" @click.stop>
                <button type="button" class="vp-icon-op" :disabled="busyAny || idx === 0" :aria-label="wb.l('上移', 'Up')" @click="moveScene(idx, -1)">↑</button>
                <button type="button" class="vp-icon-op" :disabled="busyAny || idx === scenes.length - 1" :aria-label="wb.l('下移', 'Down')" @click="moveScene(idx, 1)">↓</button>
                <button type="button" class="vp-icon-op is-danger" :disabled="busyAny || scenes.length <= 1" :aria-label="wb.l('删除', 'Delete')" @click="removeScene(idx)">×</button>
              </div>
            </div>

            <input
              v-model="scene.visualText"
              type="text"
              class="vp-visual-input"
              maxlength="48"
              :placeholder="wb.l('上方定格公式或金句（选填）', 'Top anchor text (optional)')"
              :disabled="busyAny"
              @click.stop
              @input="renderPreviewAt(previewTimeSec)"
            />

            <textarea
              v-model="scene.narration"
              rows="3"
              class="vp-narration-input"
              maxlength="300"
              :placeholder="wb.l('这一幕的口播字幕内容', 'Narration & captions')"
              :disabled="busyAny"
              @click.stop
              @input="markTtsStale(scene)"
            ></textarea>

            <!-- 单幕独立倍速（滑块 + 鼠标滚轮自由调节） -->
            <div class="vp-speed-row" @click.stop @wheel.prevent="ev => onSceneSpeedWheel(scene, ev)">
              <span class="vp-speed-label">{{ wb.l('倍速', 'Speed') }}</span>
              <input
                v-model.number="scene.speed"
                type="range"
                min="0.5"
                max="2.0"
                step="0.05"
                class="vp-mini-slider vp-scene-speed-slider"
                :disabled="busyAny"
                :aria-label="wb.l('镜头倍速', 'Scene speed')"
                @input="onSceneSpeedInput(scene)"
              />
              <button
                type="button"
                class="vp-speed-val"
                :class="{ 'is-changed': Math.abs(scene.speed - 1) > 0.01 }"
                :title="wb.l('点击恢复 1.0x', 'Reset to 1.0x')"
                @click="resetSceneSpeed(scene)"
              >
                {{ Number(scene.speed || 1).toFixed(2).replace(/\.00$/, '.0').replace(/(\.\d)0$/, '$1') }}x
              </button>
            </div>

            <!-- 单幕素材与真声行 -->
            <div class="vp-scene-actions" @click.stop>
              <button
                type="button"
                class="vp-chip-btn"
                :class="{ 'is-rec': recordingTarget === scene.id }"
                :disabled="busyAny || (recordingTarget && recordingTarget !== scene.id)"
                @click="toggleSceneRecord(scene)"
              >
                <span v-if="recordingTarget === scene.id" class="vp-rec-dot" aria-hidden="true"></span>
                {{ recordingTarget === scene.id ? `${wb.l('停止', 'Stop')} ${formatDuration(recordingSec)}` : wb.l('录音', 'Rec') }}
              </button>

              <label class="vp-chip-btn">
                <input
                  type="file"
                  accept="audio/*,.mp3,.wav,.m4a,.aac,.ogg,.webm"
                  style="display:none;"
                  :disabled="busyAny"
                  @change="ev => onSceneAudioUpload(scene, ev)"
                />
                {{ wb.l('传声音', 'Voice') }}
              </label>

              <button
                v-if="scene.audioSource === 'upload' || scene.audioSource === 'record'"
                type="button"
                class="vp-chip-btn is-danger"
                @click="clearSceneCustomAudio(scene)"
              >
                {{ wb.l('清真声', 'Clear') }}
              </button>

              <label class="vp-chip-btn">
                <input
                  type="file"
                  accept="image/png,image/jpeg,image/webp"
                  style="display:none;"
                  :disabled="busyAny"
                  @change="ev => onSceneImgSelected(scene, ev)"
                />
                {{ scene.imageName ? wb.l('换图', 'Img') : wb.l('配图', 'Image') }}
              </label>

              <button
                v-if="scene.imageName"
                type="button"
                class="vp-chip-btn is-danger"
                @click="clearSceneImg(scene)"
              >
                ×
              </button>

              <button
                type="button"
                class="vp-chip-btn vp-chip-listen"
                :disabled="busyAny || (!scene.narration.trim() && scene.audioSource === 'none')"
                @click="auditionScene(scene)"
              >
                {{ auditioningSceneId === scene.id ? '…' : wb.l('试听', 'Play') }}
              </button>
            </div>
          </article>
        </div>
      </aside>

      <!-- 可拖动竖向分隔条：左右调节分镜栏与预览画布比例（双击复位） -->
      <div
        id="video-split-resizer"
        class="vp-resizer"
        :class="{ 'is-dragging': resizingSplit }"
        role="separator"
        aria-orientation="vertical"
        :aria-label="wb.l('拖动调节分镜与画布宽度', 'Resize scenes and stage')"
        @pointerdown="onResizerPointerDown"
        @pointermove="onResizerPointerMove"
        @pointerup="onResizerPointerUp"
        @pointercancel="onResizerPointerUp"
        @dblclick="resetSplitRatio"
      >
        <span class="vp-resizer-grip" aria-hidden="true"></span>
      </div>

      <!-- 中栏：居中大画布预览舞台（支持鼠标直接拖拽字幕 + 自动配音带声音播放） -->
      <main class="vp-stage-pane">
        <div class="vp-stage-viewport">
          <div class="vp-canvas-frame" :class="aspectRatio === '16:9' ? 'is-wide' : 'is-vertical'">
            <canvas
              ref="previewCanvasRef"
              :width="dims.width"
              :height="dims.height"
              class="vp-preview-canvas"
              :class="{
                'is-grab': hoveringSubtitle && !draggingSubtitle && !isPlaying,
                'is-grabbing': draggingSubtitle,
              }"
              @pointerdown="onCanvasPointerDown"
              @pointermove="onCanvasPointerMove"
              @pointerup="onCanvasPointerUp"
              @pointercancel="onCanvasPointerUp"
              @pointerleave="onCanvasPointerLeave"
            ></canvas>
          </div>
        </div>

        <div v-if="exporting" class="vp-export-progress" role="progressbar" :aria-valuenow="Math.round(exportProgress * 100)">
          <div class="vp-export-progress-fill" :style="{ width: `${Math.round(exportProgress * 100)}%` }"></div>
        </div>

        <!-- 播放控制条 -->
        <div class="vp-transport">
          <n-button
            id="video-preview-play-btn"
            size="small"
            :type="isPlaying ? 'primary' : 'default'"
            :secondary="!isPlaying"
            :loading="preparingPlay"
            :disabled="exporting || !scenes.length"
            @click="togglePreviewPlay"
          >
            {{ preparingPlay ? synthProgressText : (isPlaying ? wb.l('暂停', 'Pause') : wb.l('播放预览', 'Play')) }}
          </n-button>

          <input
            type="range"
            min="0"
            :max="timeline.totalSec"
            step="0.02"
            :value="previewTimeSec"
            class="vp-scrub-slider"
            :disabled="exporting || !scenes.length"
            @input="onScrubInput"
          />

          <span class="vp-timecode">{{ formatDuration(previewTimeSec) }} / {{ formatDuration(timeline.totalSec) }}</span>

          <button
            id="video-mute-btn"
            type="button"
            class="vp-mute-btn"
            :class="{ 'is-muted': isMuted }"
            :aria-label="isMuted ? wb.l('取消静音', 'Unmute') : wb.l('静音', 'Mute')"
            @click="toggleMute"
          >
            {{ isMuted ? wb.l('静音', 'Muted') : wb.l('有声', 'Sound') }}
          </button>
        </div>
      </main>

      <!-- 右栏：标签式属性检查器（字幕 / 动画 / 配音 / 背景） -->
      <aside class="vp-pane vp-inspector-pane">
        <div class="vp-inspector-tabs" role="tablist">
          <button
            type="button"
            class="vp-insp-tab"
            :class="{ active: inspectorTab === 'subtitle' }"
            data-inspector-tab="subtitle"
            @click="inspectorTab = 'subtitle'"
          >
            {{ wb.l('字幕', 'Captions') }}
          </button>
          <button
            type="button"
            class="vp-insp-tab"
            :class="{ active: inspectorTab === 'motion' }"
            data-inspector-tab="motion"
            @click="inspectorTab = 'motion'"
          >
            {{ wb.l('动画', 'Motion') }}
          </button>
          <button
            type="button"
            class="vp-insp-tab"
            :class="{ active: inspectorTab === 'voice' }"
            data-inspector-tab="voice"
            @click="inspectorTab = 'voice'"
          >
            {{ wb.l('配音', 'Voice') }}
          </button>
          <button
            type="button"
            class="vp-insp-tab"
            :class="{ active: inspectorTab === 'bg' }"
            data-inspector-tab="bg"
            @click="inspectorTab = 'bg'"
          >
            {{ wb.l('背景', 'Backdrop') }}
          </button>
        </div>

        <div class="vp-inspector-body">
          <!-- 属性页 1：字幕样式、滑轮字号、位置复位 -->
          <div v-show="inspectorTab === 'subtitle'" class="vp-insp-section">
            <div class="vp-group">
              <div class="vp-group-head">
                <span class="vp-group-label">{{ wb.l('字幕样式', 'Style') }}</span>
              </div>
              <div id="video-subtitle-style-grid" class="vp-style-grid">
                <button
                  v-for="st in SUBTITLE_STYLES"
                  :key="st.id"
                  type="button"
                  class="vp-style-card"
                  :class="{ active: subtitleStyle === st.id }"
                  :data-subtitle-style="st.id"
                  :disabled="exporting"
                  @click="selectSubtitleStyle(st.id)"
                >
                  <span class="vp-style-preview" :class="`is-${st.id}`">{{ st.id === 'none' ? '∅' : 'Aa' }}</span>
                  <span class="vp-style-name">{{ wb.isEn.value ? st.labelEn : st.label }}</span>
                </button>
              </div>
            </div>

            <div class="vp-group" @wheel.prevent="onSubtitleSizeWheel">
              <div class="vp-group-head">
                <span class="vp-group-label">{{ wb.l('字号大小', 'Font Size') }}</span>
                <button
                  type="button"
                  class="vp-val-reset"
                  :disabled="subtitleStyle === 'none'"
                  @click="subtitleScalePercent = 100"
                >
                  {{ subtitleScalePercent }}%
                </button>
              </div>
              <input
                id="video-subtitle-size-slider"
                v-model.number="subtitleScalePercent"
                type="range"
                min="50"
                max="180"
                step="2"
                class="vp-range-slider"
                :disabled="exporting || subtitleStyle === 'none'"
              />
            </div>

            <div class="vp-group">
              <div class="vp-group-head">
                <span class="vp-group-label">{{ wb.l('字幕位置', 'Position') }}</span>
                <span class="vp-coord-readout">X {{ Math.round(subtitleX * 100) }}% · Y {{ Math.round(resolvedSubtitleY * 100) }}%</span>
              </div>
              <div class="vp-pos-btns">
                <button
                  type="button"
                  class="vp-chip-btn"
                  :disabled="exporting || subtitleStyle === 'none'"
                  @click="setSubtitlePresetPos(0.5, 0.80)"
                >
                  {{ wb.l('底部', 'Bottom') }}
                </button>
                <button
                  type="button"
                  class="vp-chip-btn"
                  :disabled="exporting || subtitleStyle === 'none'"
                  @click="setSubtitlePresetPos(0.5, 0.52)"
                >
                  {{ wb.l('居中', 'Center') }}
                </button>
                <button
                  type="button"
                  class="vp-chip-btn"
                  :disabled="exporting || subtitleStyle === 'none'"
                  @click="resetSubtitlePosition"
                >
                  {{ wb.l('复位', 'Reset') }}
                </button>
              </div>
            </div>
          </div>

          <!-- 属性页 2：当前镜头动画与全局转场 -->
          <div v-show="inspectorTab === 'motion'" class="vp-insp-section">
            <div v-if="activeScene" class="vp-group">
              <div class="vp-group-head">
                <span class="vp-group-label">{{ wb.l('画面动画', 'Scene Motion') }}</span>
                <span class="vp-coord-readout">#{{ activeSceneIndex + 1 }} {{ activeScene.badge || '' }}</span>
              </div>
              <div id="video-motion-grid" class="vp-style-grid">
                <button
                  v-for="mt in MOTION_TYPES"
                  :key="mt.id"
                  type="button"
                  class="vp-style-card"
                  :class="{ active: (activeScene.motion?.type || 'none') === mt.id }"
                  :data-motion-type="mt.id"
                  :disabled="exporting"
                  @click="setActiveSceneMotionType(mt.id)"
                >
                  <span class="vp-motion-glyph">{{ mt.glyph }}</span>
                  <span class="vp-style-name">{{ wb.isEn.value ? mt.labelEn : mt.label }}</span>
                </button>
              </div>
            </div>

            <!-- 动态参数编辑（按当前积木类型显示对应精简字段） -->
            <div v-if="activeScene && activeScene.motion?.type === 'highlight'" class="vp-group">
              <div class="vp-group-head">
                <span class="vp-group-label">{{ wb.l('金句内容', 'Highlight') }}</span>
              </div>
              <input
                v-model="activeScene.motion.text"
                type="text"
                maxlength="44"
                class="vp-insp-input"
                :placeholder="wb.l('主金句', 'Main line')"
                @input="renderPreviewAt(previewTimeSec)"
              />
              <input
                v-model="activeScene.motion.keyword"
                type="text"
                maxlength="14"
                class="vp-insp-input"
                :placeholder="wb.l('荧光笔高亮关键词', 'Keyword to highlight')"
                @input="renderPreviewAt(previewTimeSec)"
              />
            </div>

            <div v-else-if="activeScene && activeScene.motion?.type === 'steps'" class="vp-group">
              <div class="vp-group-head">
                <span class="vp-group-label">{{ wb.l('步骤内容（每行一步）', 'Steps (one per line)') }}</span>
              </div>
              <textarea
                :value="(activeScene.motion.items || []).join('\n')"
                rows="4"
                class="vp-insp-textarea"
                :placeholder="wb.l('每行写一步，最多 4 步', 'Up to 4 lines')"
                @input="onStepsTextInput"
              ></textarea>
            </div>

            <div v-else-if="activeScene && activeScene.motion?.type === 'compare'" class="vp-group">
              <div class="vp-group-head">
                <span class="vp-group-label">{{ wb.l('对比项', 'Comparison') }}</span>
              </div>
              <input
                v-model="activeScene.motion.leftLabel"
                type="text"
                maxlength="10"
                class="vp-insp-input"
                :placeholder="wb.l('误区标签', 'Wrong label')"
                @input="renderPreviewAt(previewTimeSec)"
              />
              <input
                v-model="activeScene.motion.leftText"
                type="text"
                maxlength="34"
                class="vp-insp-input"
                :placeholder="wb.l('划掉的内容', 'Strike text')"
                @input="renderPreviewAt(previewTimeSec)"
              />
              <input
                v-model="activeScene.motion.rightLabel"
                type="text"
                maxlength="10"
                class="vp-insp-input"
                :placeholder="wb.l('正确标签', 'Right label')"
                @input="renderPreviewAt(previewTimeSec)"
              />
              <input
                v-model="activeScene.motion.rightText"
                type="text"
                maxlength="34"
                class="vp-insp-input"
                :placeholder="wb.l('高亮的内容', 'Highlight text')"
                @input="renderPreviewAt(previewTimeSec)"
              />
            </div>

            <div v-else-if="activeScene && activeScene.motion?.type === 'stat'" class="vp-group">
              <div class="vp-group-head">
                <span class="vp-group-label">{{ wb.l('核心数字', 'Stat Metric') }}</span>
                <span class="vp-coord-readout">{{ activeScene.motion.percent || 82 }}%</span>
              </div>
              <input
                v-model="activeScene.motion.value"
                type="text"
                maxlength="14"
                class="vp-insp-input"
                :placeholder="wb.l('如 85% / 3倍 / π²/4', 'e.g. 85% / 3x')"
                @input="renderPreviewAt(previewTimeSec)"
              />
              <input
                v-model="activeScene.motion.label"
                type="text"
                maxlength="26"
                class="vp-insp-input"
                :placeholder="wb.l('指标说明', 'Label')"
                @input="renderPreviewAt(previewTimeSec)"
              />
              <input
                v-model.number="activeScene.motion.percent"
                type="range"
                min="10"
                max="100"
                step="2"
                class="vp-range-slider"
                @input="renderPreviewAt(previewTimeSec)"
              />
            </div>

            <div v-else-if="activeScene && activeScene.motion?.type === 'bars'" class="vp-group">
              <div class="vp-group-head">
                <span class="vp-group-label">{{ wb.l('柱状数据', 'Bars') }}</span>
                <button
                  v-if="(activeScene.motion.items || []).length < 4"
                  type="button"
                  class="vp-val-reset"
                  @click="addBarItem"
                >
                  +
                </button>
              </div>
              <div v-for="(bar, bIdx) in (activeScene.motion.items || [])" :key="bIdx" class="vp-bar-edit-row">
                <input
                  v-model="bar.label"
                  type="text"
                  maxlength="10"
                  class="vp-insp-input"
                  :placeholder="wb.l('项名', 'Label')"
                  @input="renderPreviewAt(previewTimeSec)"
                />
                <input
                  v-model.number="bar.value"
                  type="number"
                  min="0"
                  max="100000"
                  class="vp-insp-input vp-insp-num"
                  @input="syncBarDisplay(bar)"
                />
                <button
                  v-if="(activeScene.motion.items || []).length > 2"
                  type="button"
                  class="vp-icon-op is-danger"
                  @click="removeBarItem(bIdx)"
                >
                  ×
                </button>
              </div>
            </div>

            <div v-else-if="activeScene && activeScene.motion?.type === 'curve'" class="vp-group">
              <div class="vp-group-head">
                <span class="vp-group-label">{{ wb.l('曲线形态', 'Curve Shape') }}</span>
              </div>
              <input
                v-model="activeScene.motion.title"
                type="text"
                maxlength="22"
                class="vp-insp-input"
                :placeholder="wb.l('图表标题', 'Title')"
                @input="renderPreviewAt(previewTimeSec)"
              />
              <input
                v-model="activeScene.motion.xLabel"
                type="text"
                maxlength="10"
                class="vp-insp-input"
                :placeholder="wb.l('横轴标签（如 0 → π）', 'X Axis')"
                @input="renderPreviewAt(previewTimeSec)"
              />
              <div class="vp-curve-presets">
                <button
                  v-for="cp in CURVE_PRESETS"
                  :key="cp.id"
                  type="button"
                  class="vp-chip-btn"
                  @click="applyCurvePreset(cp)"
                >
                  {{ cp.label }}
                </button>
              </div>
            </div>

            <!-- 全局镜头转场 -->
            <div class="vp-group">
              <div class="vp-group-head">
                <span class="vp-group-label">{{ wb.l('镜头转场', 'Transition') }}</span>
              </div>
              <div id="video-transition-grid" class="vp-trans-grid">
                <button
                  v-for="tr in TRANSITION_TYPES"
                  :key="tr.id"
                  type="button"
                  class="vp-chip-btn"
                  :class="{ 'is-selected': transitionType === tr.id }"
                  :data-transition="tr.id"
                  :disabled="exporting"
                  @click="transitionType = tr.id"
                >
                  {{ wb.isEn.value ? tr.labelEn : tr.label }}
                </button>
              </div>
            </div>
          </div>

          <!-- 属性页 3：配音（AI 音色 + 作者整段真声 + BGM） -->
          <div v-show="inspectorTab === 'voice'" class="vp-insp-section">
            <div class="vp-group">
              <div class="vp-group-head">
                <span class="vp-group-label">{{ wb.l('AI 声线', 'AI Voice') }}</span>
              </div>
              <n-select
                id="video-voice-select"
                v-model:value="selectedVoice"
                size="small"
                :options="voiceOptions"
                :disabled="busyAny"
              />
              <n-button
                id="video-synth-all-btn"
                secondary
                size="small"
                block
                :loading="synthesizingAll"
                :disabled="busyAny || selectedVoice === 'none' || !scenes.length"
                @click="synthesizeAllScenes"
              >
                {{ synthesizingAll ? synthProgressText : wb.l('批量生成配音', 'Generate All Voices') }}
              </n-button>
            </div>

            <div class="vp-group">
              <div class="vp-group-head">
                <span class="vp-group-label">{{ wb.l('导入我的声音（整段）', 'My Voiceover') }}</span>
              </div>
              <input
                ref="masterVoiceInputRef"
                type="file"
                accept="audio/*,.mp3,.wav,.m4a,.aac,.ogg,.webm"
                style="display:none;"
                @change="onMasterVoiceUpload"
              />
              <div class="vp-btn-pair">
                <n-button
                  id="video-upload-my-voice-btn"
                  size="small"
                  secondary
                  :disabled="busyAny"
                  @click="masterVoiceInputRef?.click()"
                >
                  {{ masterVoiceName ? wb.l('更换音频', 'Replace') : wb.l('上传音频', 'Upload') }}
                </n-button>
                <n-button
                  id="video-record-my-voice-btn"
                  size="small"
                  :type="recordingTarget === '__master__' ? 'error' : 'default'"
                  :secondary="recordingTarget !== '__master__'"
                  :disabled="busyAny || (recordingTarget && recordingTarget !== '__master__')"
                  @click="toggleMasterRecord"
                >
                  {{ recordingTarget === '__master__' ? `${wb.l('停止', 'Stop')} ${formatDuration(recordingSec)}` : wb.l('按麦录音', 'Record') }}
                </n-button>
              </div>
              <div v-if="masterVoiceName" class="vp-file-pill is-real">
                <span>{{ shortName(masterVoiceName) }}</span>
                <button type="button" class="vp-pill-x" @click="clearMasterVoice">×</button>
              </div>
            </div>

            <div class="vp-group">
              <div class="vp-group-head">
                <span class="vp-group-label">{{ wb.l('背景音乐', 'BGM') }}</span>
                <span v-if="bgmFile" class="vp-coord-readout">{{ Math.round(bgmVolume * 100) }}%</span>
              </div>
              <input
                ref="bgmInputRef"
                type="file"
                accept="audio/*,.mp3,.wav,.m4a,.ogg"
                style="display:none;"
                @change="onBgmSelected"
              />
              <n-button size="small" secondary block :disabled="busyAny" @click="bgmInputRef?.click()">
                {{ bgmFile ? wb.l('更换背景音乐', 'Replace BGM') : wb.l('上传背景音乐', 'Upload BGM') }}
              </n-button>
              <div v-if="bgmFile" class="vp-file-pill">
                <span>{{ shortName(bgmFile.name) }}</span>
                <button type="button" class="vp-pill-x" @click="clearBgm">×</button>
              </div>
              <input
                v-if="bgmFile"
                v-model.number="bgmVolume"
                type="range"
                min="0.04"
                max="0.5"
                step="0.02"
                class="vp-range-slider"
              />
            </div>
          </div>

          <!-- 属性页 3：背景（仅保留深黑 / 纯白 + 自定义上传） -->
          <div v-show="inspectorTab === 'bg'" class="vp-insp-section">
            <div class="vp-group">
              <div class="vp-group-head">
                <span class="vp-group-label">{{ wb.l('基础背景', 'Base Backdrop') }}</span>
              </div>
              <div id="video-theme-grid" class="vp-theme-cards">
                <button
                  type="button"
                  class="vp-theme-card is-dark"
                  :class="{ active: themeId === 'dark' }"
                  data-theme-card="dark"
                  :disabled="exporting"
                  @click="themeId = 'dark'"
                >
                  <span class="vp-theme-swatch is-dark"></span>
                  <span>{{ wb.l('深黑', 'Dark') }}</span>
                </button>
                <button
                  type="button"
                  class="vp-theme-card is-light"
                  :class="{ active: themeId === 'light' }"
                  data-theme-card="light"
                  :disabled="exporting"
                  @click="themeId = 'light'"
                >
                  <span class="vp-theme-swatch is-light"></span>
                  <span>{{ wb.l('纯白', 'Light') }}</span>
                </button>
              </div>
            </div>

            <div class="vp-group">
              <div class="vp-group-head">
                <span class="vp-group-label">{{ wb.l('自定义画面背景', 'Custom Media') }}</span>
              </div>
              <input
                ref="bgMediaInputRef"
                type="file"
                accept="image/png,image/jpeg,image/webp,video/mp4"
                style="display:none;"
                @change="onBgMediaSelected"
              />
              <n-button size="small" secondary block :disabled="busyAny" @click="bgMediaInputRef?.click()">
                {{ bgMediaName ? wb.l('更换图片 / MP4', 'Replace Media') : wb.l('上传图片 / MP4', 'Upload Image / MP4') }}
              </n-button>
              <div v-if="bgMediaName" class="vp-file-pill">
                <span>{{ shortName(bgMediaName) }}</span>
                <button type="button" class="vp-pill-x" @click="clearBgMedia">×</button>
              </div>
            </div>
          </div>
        </div>
      </aside>
    </div>

    <!-- 底部：剪映 / OpenCut 风格水平镜头轨道条 -->
    <footer class="vp-timeline-wrap">
      <div
        ref="timelineTrackRef"
        id="video-timeline-track"
        class="vp-timeline-track"
        @pointerdown="onTimelinePointerDown"
        @pointermove="onTimelinePointerMove"
        @pointerup="onTimelinePointerUp"
        @pointercancel="onTimelinePointerUp"
      >
        <div
          v-for="entry in timeline.entries"
          :key="entry.scene.id"
          class="vp-track-clip"
          :class="{ active: activeSceneIndex === entry.index }"
          :style="{ flex: `${Math.max(0.5, entry.durationSec)} 1 0%` }"
          @click.stop="jumpToScene(entry.index)"
        >
          <div class="vp-track-clip-top">
            <span class="vp-track-num">#{{ entry.index + 1 }}</span>
            <span class="vp-track-title">{{ entry.scene.badge || shortText(entry.scene.narration, 10) }}</span>
          </div>
          <div class="vp-track-clip-meta">
            <span>{{ entry.durationSec.toFixed(1) }}s</span>
            <span v-if="Math.abs(entry.speed - 1) > 0.01" class="vp-track-speed">{{ entry.speed.toFixed(1) }}x</span>
            <span
              v-if="entry.scene.audioSource === 'upload' || entry.scene.audioSource === 'record'"
              class="vp-track-dot is-real"
            ></span>
            <span v-else-if="entry.scene.audioBase64" class="vp-track-dot is-ai"></span>
          </div>
        </div>

        <div
          class="vp-playhead"
          :style="{ left: `${Math.max(0, Math.min(100, (previewTimeSec / timeline.totalSec) * 100))}%` }"
          aria-hidden="true"
        ></div>
      </div>
    </footer>

    <!-- 导出成品回放弹窗（不挤压三栏工作区） -->
    <n-modal
      v-model:show="exportModalOpen"
      :mask-closable="true"
      :close-on-esc="true"
      transform-origin="center"
    >
      <div id="video-exported-card" class="vp-export-modal" role="dialog" aria-modal="true">
        <div class="vp-export-modal-head">
          <strong>{{ wb.l('已生成标准 MP4', 'MP4 Ready') }} · {{ exportedSizeText }}</strong>
          <div style="display:flex;gap:8px;">
            <n-button id="video-download-mp4-btn" type="primary" size="small" @click="downloadExportedMp4">
              {{ wb.l('下载 MP4', 'Download MP4') }}
            </n-button>
            <n-button quaternary size="small" @click="exportModalOpen = false">
              {{ wb.l('关闭', 'Close') }}
            </n-button>
          </div>
        </div>
        <video v-if="exportedUrl" :src="exportedUrl" controls playsinline class="vp-exported-video"></video>
      </div>
    </n-modal>
  </section>
</template>

<script setup>
import { ref, reactive, computed, watch, onMounted, onBeforeUnmount, nextTick } from 'vue';
import { NButton, NSelect, NModal } from 'naive-ui';
import {
  SUBTITLE_STYLES,
  MOTION_TYPES,
  TRANSITION_TYPES,
  CURVE_PRESETS,
  getMotionLabel,
  createDefaultMotion,
  clampSceneSpeed,
  getVideoDimensions,
  getSceneDurationSec,
  buildTimeline,
  buildSrtContent,
  exportCombinedAudioWav,
  drawVideoFrame,
  exportMp4WithWebAv,
  base64ToUint8Array,
} from '../utils/videoStudioEngine.js';

const props = defineProps({
  wb: { type: Object, required: true },
});

const DEFAULT_VOICES = [
  { id: 'zh-CN-XiaoxiaoNeural', label: '晓晓 · 自然女声', labelEn: 'Xiaoxiao (ZH Female)' },
  { id: 'zh-CN-YunxiNeural', label: '云希 · 阳光男声', labelEn: 'Yunxi (ZH Male)' },
  { id: 'zh-CN-XiaoyiNeural', label: '晓伊 · 温柔女声', labelEn: 'Xiaoyi (ZH Warm)' },
  { id: 'zh-CN-YunjianNeural', label: '云健 · 稳重男声', labelEn: 'Yunjian (ZH Steady)' },
  { id: 'zh-CN-YunyangNeural', label: '云扬 · 播音男声', labelEn: 'Yunyang (ZH News)' },
];

const mainGridRef = ref(null);
const previewCanvasRef = ref(null);
const timelineTrackRef = ref(null);
const bgMediaInputRef = ref(null);
const bgmInputRef = ref(null);
const masterVoiceInputRef = ref(null);

const SPLIT_STORAGE_KEY = 'workbench.video.split.v1';
function loadSavedSplitRatios() {
  try {
    const raw = JSON.parse(window.localStorage.getItem(SPLIT_STORAGE_KEY) || '{}') || {};
    const v = Number(raw['9:16']);
    const w = Number(raw['16:9']);
    return {
      '9:16': Number.isFinite(v) && v >= 0.28 && v <= 0.58 ? v : 0.44,
      '16:9': Number.isFinite(w) && w >= 0.28 && w <= 0.58 ? w : 0.34,
    };
  } catch {
    return { '9:16': 0.44, '16:9': 0.34 };
  }
}
const splitRatios = reactive(loadSavedSplitRatios());
const resizingSplit = ref(false);
const mainGridStyle = computed(() => {
  const r = aspectRatio.value === '16:9' ? splitRatios['16:9'] : splitRatios['9:16'];
  return {
    '--vp-left-fr': `${Number(r.toFixed(3))}fr`,
    '--vp-stage-fr': `${Number((1 - r).toFixed(3))}fr`,
  };
});

function saveSplitRatios() {
  try {
    window.localStorage.setItem(SPLIT_STORAGE_KEY, JSON.stringify({
      '9:16': splitRatios['9:16'],
      '16:9': splitRatios['16:9'],
    }));
  } catch { /* 忽略 */ }
}

function onResizerPointerDown(ev) {
  if (window.innerWidth <= 1080 || !mainGridRef.value) return;
  resizingSplit.value = true;
  ev.currentTarget?.setPointerCapture?.(ev.pointerId);
}

function onResizerPointerMove(ev) {
  if (!resizingSplit.value || !mainGridRef.value) return;
  const gridRect = mainGridRef.value.getBoundingClientRect();
  const inspEl = mainGridRef.value.querySelector('.vp-inspector-pane');
  const inspW = inspEl ? inspEl.getBoundingClientRect().width : 284;
  const usableW = Math.max(400, gridRect.width - inspW - 24);
  const rawLeft = ev.clientX - gridRect.left;
  const nextRatio = Math.max(0.28, Math.min(0.58, Number((rawLeft / usableW).toFixed(3))));
  const key = aspectRatio.value === '16:9' ? '16:9' : '9:16';
  splitRatios[key] = nextRatio;
}

function onResizerPointerUp(ev) {
  if (!resizingSplit.value) return;
  resizingSplit.value = false;
  ev.currentTarget?.releasePointerCapture?.(ev.pointerId);
  saveSplitRatios();
}

function resetSplitRatio() {
  const key = aspectRatio.value === '16:9' ? '16:9' : '9:16';
  splitRatios[key] = key === '16:9' ? 0.34 : 0.44;
  saveSplitRatios();
}

const selectedItemId = ref('__blank__');
const inspectorTab = ref('subtitle');
const scenes = ref([]);
const aspectRatio = ref('9:16');
const themeId = ref('dark');
const subtitleStyle = ref('kinetic_pop');
const subtitleScalePercent = ref(100);
const subtitleX = ref(0.5);
const subtitleY = ref(null);
const transitionType = ref('fade');

const voicePresets = ref(DEFAULT_VOICES);
const selectedVoice = ref('zh-CN-XiaoxiaoNeural');
const isMuted = ref(false);

const generatingStoryboard = ref(false);
const storyboardMode = ref('local');
const synthesizingAll = ref(false);
const preparingPlay = ref(false);
const synthProgressText = ref('');
const auditioningSceneId = ref('');
const exporting = ref(false);
const exportingAudio = ref(false);
const exportProgress = ref(0);
const exportStatusText = ref('');
const videoError = ref('');

const exportedUrl = ref('');
const exportedSizeBytes = ref(0);
const exportModalOpen = ref(false);

// 画布字幕拖拽交互状态
const hoveringSubtitle = ref(false);
const draggingSubtitle = ref(false);
const snapCenterX = ref(false);
let lastSubtitleRect = null;
let dragOffsetX = 0;
let dragOffsetY = 0;
let pointerDownCanvasPos = null;
let timelineScrubbing = false;

// 录音器状态
const recordingTarget = ref(''); // '' | '__master__' | scene.id
const recordingSec = ref(0);
let mediaRecorder = null;
let recordingStream = null;
let recordingChunks = [];
let recordingTimer = 0;

// 媒体资源（纯内存对象，不走 Vue 深度代理）
const bgMediaName = ref('');
const bgmFile = ref(null);
const bgmVolume = ref(0.16);
const masterVoiceName = ref('');
let masterVoiceBlob = null;
let masterVoiceUrl = '';
let bgImageBitmap = null;
let bgVideoFile = null;
let bgVideoEl = null;
let bgVideoUrl = '';
let bgmUrl = '';
const sceneImages = new Map();
const sceneAudioBlobs = new Map(); // scene.id -> Blob (上传或录制的真声)
const sceneAudioUrls = new Map();

// 实时预览播放状态
const isPlaying = ref(false);
const previewTimeSec = ref(0);
let previewRaf = 0;
let playStartPerf = 0;
let playOffsetSec = 0;
let lastAudioSceneId = '';
let activeVoiceAudioEl = null;
let activeMasterAudioEl = null;
let activeBgmAudioEl = null;
let audioUnlockCtx = null;

const availableArticles = computed(() => {
  const list = props.wb.state.value?.items || [];
  return list
    .filter(item => !item.archived && String(item.body || '').trim().length > 0)
    .sort((a, b) => (Date.parse(b.updatedAt || b.createdAt) || 0) - (Date.parse(a.updatedAt || a.createdAt) || 0));
});

const selectedArticle = computed(() => (
  selectedItemId.value && selectedItemId.value !== '__blank__'
    ? availableArticles.value.find(it => it.id === selectedItemId.value) || null
    : null
));

const itemSelectOptions = computed(() => [
  ...availableArticles.value.map(it => ({
    value: it.id,
    label: it.title || props.wb.l('未命名稿件', 'Untitled'),
  })),
  { value: '__blank__', label: props.wb.l('空白脚本', 'Blank Script') },
]);

const aiCanClick = computed(() => Boolean(props.wb.connectionView.value?.canGenerateDraft));
const busyAny = computed(() => Boolean(
  props.wb.busy.value || generatingStoryboard.value || synthesizingAll.value || preparingPlay.value || exporting.value || exportingAudio.value,
));
const dims = computed(() => getVideoDimensions(aspectRatio.value));
const timeline = computed(() => buildTimeline(scenes.value));

const activeSceneIndex = computed(() => {
  const t = previewTimeSec.value;
  const hit = timeline.value.entries.find(e => t >= e.startSec && t < e.endSec);
  return hit ? hit.index : Math.max(0, timeline.value.entries.length - 1);
});

const activeScene = computed(() => scenes.value[activeSceneIndex.value] || null);

const resolvedSubtitleY = computed(() => {
  if (subtitleY.value !== null && Number.isFinite(Number(subtitleY.value))) return Number(subtitleY.value);
  const sc = activeScene.value;
  if (sc?.motion?.type && sc.motion.type !== 'none' && !sceneImages.has(sc.id)) {
    return aspectRatio.value === '16:9' ? 0.84 : 0.80;
  }
  const meta = SUBTITLE_STYLES.find(s => s.id === subtitleStyle.value);
  return meta ? meta.defaultY : 0.78;
});

const voiceOptions = computed(() => [
  ...voicePresets.value.map(v => ({
    value: v.id,
    label: props.wb.isEn.value ? (v.labelEn || v.label) : v.label,
  })),
  { value: 'none', label: props.wb.l('关闭 AI 配音', 'No AI Voice') },
]);

const exportedSizeText = computed(() => {
  const kb = exportedSizeBytes.value / 1024;
  return kb >= 1024 ? `${(kb / 1024).toFixed(2)} MB` : `${Math.max(1, Math.round(kb))} KB`;
});

let uidSeq = 0;
function makeScene(raw = {}) {
  uidSeq += 1;
  return {
    id: `sc-${Date.now()}-${uidSeq}`,
    badge: String(raw.badge || ''),
    visualText: String(raw.visualText ?? raw.headline ?? ''),
    narration: String(raw.narration || ''),
    motion: raw.motion && typeof raw.motion === 'object'
      ? structuredClone(raw.motion)
      : { type: 'none' },
    speed: clampSceneSpeed(raw.speed ?? 1.0),
    imageName: '',
    audioSource: 'none', // 'none' | 'tts' | 'upload' | 'record'
    audioName: '',
    audioBase64: '',
    audioDurationMs: 0,
    audioWords: [],
    audioVoice: '',
  };
}

function shortName(name) {
  const s = String(name || '');
  return s.length > 20 ? `${s.slice(0, 11)}…${s.slice(-6)}` : s;
}

function shortText(text, max = 10) {
  const s = String(text || '').trim();
  return s.length > max ? `${s.slice(0, max)}…` : (s || '镜头');
}

function formatDuration(sec) {
  const total = Math.max(0, Math.floor(Number(sec) || 0));
  const m = String(Math.floor(total / 60)).padStart(2, '0');
  const s = String(total % 60).padStart(2, '0');
  return `${m}:${s}`;
}

function revokeSceneAudioUrl(sceneId) {
  const old = sceneAudioUrls.get(sceneId);
  if (old) {
    URL.revokeObjectURL(old);
    sceneAudioUrls.delete(sceneId);
  }
}

function getScenePlayableUrl(scene) {
  if (sceneAudioUrls.has(scene.id)) return sceneAudioUrls.get(scene.id);
  const customBlob = sceneAudioBlobs.get(scene.id);
  if (customBlob) {
    const url = URL.createObjectURL(customBlob);
    sceneAudioUrls.set(scene.id, url);
    return url;
  }
  if (scene.audioBase64) {
    const blob = new Blob([base64ToUint8Array(scene.audioBase64)], { type: 'audio/mpeg' });
    const url = URL.createObjectURL(blob);
    sceneAudioUrls.set(scene.id, url);
    return url;
  }
  return '';
}

function markTtsStale(scene) {
  // 仅当本幕是 AI 配音时才清旧缓存；作者上传/录制的真声保留不动
  if (scene.audioSource === 'tts' && scene.audioBase64) {
    revokeSceneAudioUrl(scene.id);
    scene.audioBase64 = '';
    scene.audioDurationMs = 0;
    scene.audioWords = [];
    scene.audioSource = 'none';
  }
  renderPreviewAt(previewTimeSec.value);
}

async function decodeBlobDurationMs(blob) {
  const ctx = new (window.AudioContext || window.webkitAudioContext)();
  try {
    const ab = await blob.arrayBuffer();
    const decoded = await ctx.decodeAudioData(ab.slice(0));
    return Math.max(300, Math.round(decoded.duration * 1000));
  } finally {
    try { await ctx.close(); } catch { /* 已关闭 */ }
  }
}

function renderPreviewAt(timeSec) {
  const canvas = previewCanvasRef.value;
  if (!canvas) return;
  const ctx = canvas.getContext('2d');
  if (!ctx) return;
  const { entries } = timeline.value;
  const entry = entries.find(e => timeSec >= e.startSec && timeSec < e.endSec) || entries.at(-1);
  if (!entry) {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    lastSubtitleRect = null;
    return;
  }

  const hasLiveVideoBg = Boolean(bgVideoEl && bgVideoEl.readyState >= 2);
  if (hasLiveVideoBg) {
    const iw = bgVideoEl.videoWidth || canvas.width;
    const ih = bgVideoEl.videoHeight || canvas.height;
    const scale = Math.max(canvas.width / iw, canvas.height / ih);
    const dw = iw * scale;
    const dh = ih * scale;
    ctx.drawImage(bgVideoEl, (canvas.width - dw) / 2, (canvas.height - dh) / 2, dw, dh);
  }

  const res = drawVideoFrame(ctx, {
    width: canvas.width,
    height: canvas.height,
    scene: entry.scene,
    globalTimeSec: timeSec,
    sceneElapsedSec: Math.max(0, timeSec - entry.startSec),
    sceneDurationSec: entry.durationSec,
    sceneIndex: entry.index,
    totalScenes: entries.length,
    themeId: themeId.value,
    bgImage: bgImageBitmap,
    hasExternalVideoBg: hasLiveVideoBg,
    sceneImage: sceneImages.get(entry.scene.id) || null,
    showSubtitles: subtitleStyle.value !== 'none',
    subtitleStyle: subtitleStyle.value,
    subtitleScale: subtitleScalePercent.value / 100,
    subtitleX: subtitleX.value,
    subtitleY: subtitleY.value,
    transitionType: transitionType.value,
    isStaticPreview: !isPlaying.value && Math.abs(timeSec - entry.startSec) <= 0.42,
    showSubtitleGuides: !isPlaying.value && (hoveringSubtitle.value || draggingSubtitle.value),
    snapCenterX: draggingSubtitle.value && snapCenterX.value,
  });
  lastSubtitleRect = res?.subtitleRect || null;
}

// ---------- 画布直接拖拽字幕 ----------
function clientToCanvasPoint(ev) {
  const canvas = previewCanvasRef.value;
  if (!canvas) return null;
  const rect = canvas.getBoundingClientRect();
  if (!rect.width || !rect.height) return null;
  return {
    x: ((ev.clientX - rect.left) / rect.width) * canvas.width,
    y: ((ev.clientY - rect.top) / rect.height) * canvas.height,
  };
}

function pointInSubtitleRect(pt) {
  if (!pt || !lastSubtitleRect || subtitleStyle.value === 'none') return false;
  return (
    pt.x >= lastSubtitleRect.x &&
    pt.x <= lastSubtitleRect.x + lastSubtitleRect.w &&
    pt.y >= lastSubtitleRect.y &&
    pt.y <= lastSubtitleRect.y + lastSubtitleRect.h
  );
}

function onCanvasPointerDown(ev) {
  if (exporting.value || !scenes.value.length) return;
  const pt = clientToCanvasPoint(ev);
  if (!pt) return;
  pointerDownCanvasPos = { x: ev.clientX, y: ev.clientY };

  if (!isPlaying.value && pointInSubtitleRect(pt)) {
    draggingSubtitle.value = true;
    hoveringSubtitle.value = true;
    dragOffsetX = pt.x - lastSubtitleRect.centerX;
    dragOffsetY = pt.y - lastSubtitleRect.centerY;
    snapCenterX.value = Math.abs(subtitleX.value - 0.5) < 0.025;
    ev.currentTarget?.setPointerCapture?.(ev.pointerId);
    renderPreviewAt(previewTimeSec.value);
  }
}

function onCanvasPointerMove(ev) {
  if (exporting.value || !scenes.value.length) return;
  const canvas = previewCanvasRef.value;
  const pt = clientToCanvasPoint(ev);
  if (!pt || !canvas) return;

  if (draggingSubtitle.value) {
    let nx = (pt.x - dragOffsetX) / canvas.width;
    let ny = (pt.y - dragOffsetY) / canvas.height;
    if (Math.abs(nx - 0.5) < 0.025) {
      nx = 0.5;
      snapCenterX.value = true;
    } else {
      snapCenterX.value = false;
    }
    subtitleX.value = Math.max(0.12, Math.min(0.88, Number(nx.toFixed(3))));
    subtitleY.value = Math.max(0.12, Math.min(0.92, Number(ny.toFixed(3))));
    renderPreviewAt(previewTimeSec.value);
    return;
  }

  if (!isPlaying.value) {
    const inside = pointInSubtitleRect(pt);
    if (inside !== hoveringSubtitle.value) {
      hoveringSubtitle.value = inside;
      renderPreviewAt(previewTimeSec.value);
    }
  }
}

function onCanvasPointerUp(ev) {
  if (draggingSubtitle.value) {
    draggingSubtitle.value = false;
    snapCenterX.value = false;
    ev.currentTarget?.releasePointerCapture?.(ev.pointerId);
    renderPreviewAt(previewTimeSec.value);
    pointerDownCanvasPos = null;
    return;
  }
  if (pointerDownCanvasPos) {
    const dist = Math.hypot(ev.clientX - pointerDownCanvasPos.x, ev.clientY - pointerDownCanvasPos.y);
    pointerDownCanvasPos = null;
    if (dist < 6) {
      void togglePreviewPlay();
    }
  }
}

function onCanvasPointerLeave() {
  if (!draggingSubtitle.value && hoveringSubtitle.value) {
    hoveringSubtitle.value = false;
    renderPreviewAt(previewTimeSec.value);
  }
}

// ---------- 字幕控制 ----------
function selectSubtitleStyle(id) {
  subtitleStyle.value = id;
  renderPreviewAt(previewTimeSec.value);
}

function onSubtitleSizeWheel(ev) {
  if (exporting.value || subtitleStyle.value === 'none') return;
  const delta = ev.deltaY < 0 ? 4 : -4;
  subtitleScalePercent.value = Math.max(50, Math.min(180, subtitleScalePercent.value + delta));
}

function setSubtitlePresetPos(nx, ny) {
  subtitleX.value = nx;
  subtitleY.value = ny;
  renderPreviewAt(previewTimeSec.value);
}

function resetSubtitlePosition() {
  subtitleX.value = 0.5;
  subtitleY.value = null;
  renderPreviewAt(previewTimeSec.value);
}

// ---------- 动画积木编辑 ----------
function openSceneMotion(idx) {
  jumpToScene(idx);
  inspectorTab.value = 'motion';
}

function setActiveSceneMotionType(type) {
  const sc = activeScene.value;
  if (!sc) return;
  if (sc.motion?.type === type) return;
  sc.motion = createDefaultMotion(type, sc);
  renderPreviewAt(previewTimeSec.value);
}

function onStepsTextInput(ev) {
  const sc = activeScene.value;
  if (!sc || sc.motion?.type !== 'steps') return;
  sc.motion.items = String(ev.target.value || '')
    .split('\n')
    .map(s => s.trim().slice(0, 34))
    .filter(Boolean)
    .slice(0, 4);
  renderPreviewAt(previewTimeSec.value);
}

function syncBarDisplay(bar) {
  const val = Math.max(0, Number(bar.value) || 0);
  bar.value = val;
  bar.display = String(val);
  renderPreviewAt(previewTimeSec.value);
}

function addBarItem() {
  const sc = activeScene.value;
  if (!sc || sc.motion?.type !== 'bars') return;
  if (!Array.isArray(sc.motion.items)) sc.motion.items = [];
  if (sc.motion.items.length >= 4) return;
  sc.motion.items.push({ label: `项 ${sc.motion.items.length + 1}`, value: 60, display: '60' });
  renderPreviewAt(previewTimeSec.value);
}

function removeBarItem(idx) {
  const sc = activeScene.value;
  if (!sc || sc.motion?.type !== 'bars' || (sc.motion.items || []).length <= 2) return;
  sc.motion.items.splice(idx, 1);
  renderPreviewAt(previewTimeSec.value);
}

function applyCurvePreset(preset) {
  const sc = activeScene.value;
  if (!sc || sc.motion?.type !== 'curve') return;
  sc.motion.points = [...preset.points];
  sc.motion.xLabel = preset.xLabel;
  if (!sc.motion.title) sc.motion.title = preset.label;
  renderPreviewAt(previewTimeSec.value);
}

// ---------- 单幕独立倍速 ----------
function onSceneSpeedInput(scene) {
  scene.speed = clampSceneSpeed(scene.speed);
  if (activeVoiceAudioEl && isPlaying.value) {
    activeVoiceAudioEl.playbackRate = scene.speed;
  }
  previewTimeSec.value = Math.min(previewTimeSec.value, timeline.value.totalSec);
  renderPreviewAt(previewTimeSec.value);
}

function onSceneSpeedWheel(scene, ev) {
  if (busyAny.value) return;
  const step = ev.deltaY < 0 ? 0.05 : -0.05;
  scene.speed = clampSceneSpeed((Number(scene.speed) || 1) + step);
  onSceneSpeedInput(scene);
}

function resetSceneSpeed(scene) {
  if (busyAny.value) return;
  scene.speed = 1.0;
  onSceneSpeedInput(scene);
}

// ---------- 底部时间轴条拖动 ----------
function scrubTimelineFromPointer(ev) {
  const track = timelineTrackRef.value;
  if (!track || !scenes.value.length) return;
  const rect = track.getBoundingClientRect();
  if (!rect.width) return;
  const ratio = Math.max(0, Math.min(1, (ev.clientX - rect.left) / rect.width));
  pausePreview();
  previewTimeSec.value = Number((ratio * timeline.value.totalSec).toFixed(3));
  if (bgVideoEl && bgVideoEl.readyState >= 2) {
    bgVideoEl.currentTime = previewTimeSec.value % Math.max(0.5, bgVideoEl.duration || 1);
  }
  renderPreviewAt(previewTimeSec.value);
}

function onTimelinePointerDown(ev) {
  if (exporting.value || !scenes.value.length) return;
  timelineScrubbing = true;
  ev.currentTarget?.setPointerCapture?.(ev.pointerId);
  scrubTimelineFromPointer(ev);
}

function onTimelinePointerMove(ev) {
  if (!timelineScrubbing) return;
  scrubTimelineFromPointer(ev);
}

function onTimelinePointerUp(ev) {
  if (!timelineScrubbing) return;
  timelineScrubbing = false;
  ev.currentTarget?.releasePointerCapture?.(ev.pointerId);
}

// ---------- 实时播放预览（点播放自动带声音） ----------
function unlockBrowserAudio() {
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (AudioCtx) {
      if (!audioUnlockCtx) audioUnlockCtx = new AudioCtx();
      if (audioUnlockCtx.state === 'suspended') audioUnlockCtx.resume().catch(() => {});
    }
  } catch { /* 忽略 */ }
}

function stopAudioPlayback() {
  if (activeVoiceAudioEl) {
    activeVoiceAudioEl.pause();
    activeVoiceAudioEl = null;
  }
  if (activeMasterAudioEl) {
    activeMasterAudioEl.pause();
    activeMasterAudioEl = null;
  }
  if (activeBgmAudioEl) {
    activeBgmAudioEl.pause();
    activeBgmAudioEl = null;
  }
  if (bgVideoEl) bgVideoEl.pause();
  lastAudioSceneId = '';
}

function pausePreview() {
  isPlaying.value = false;
  if (previewRaf) {
    cancelAnimationFrame(previewRaf);
    previewRaf = 0;
  }
  stopAudioPlayback();
}

function toggleMute() {
  isMuted.value = !isMuted.value;
  if (activeVoiceAudioEl) activeVoiceAudioEl.muted = isMuted.value;
  if (activeMasterAudioEl) activeMasterAudioEl.muted = isMuted.value;
  if (activeBgmAudioEl) activeBgmAudioEl.muted = isMuted.value;
}

function playSceneVoiceAt(scene, offsetInSceneSec) {
  if (activeVoiceAudioEl) {
    activeVoiceAudioEl.pause();
    activeVoiceAudioEl = null;
  }
  const hasCustom = sceneAudioBlobs.has(scene.id);
  // 若本幕有单独真声，则暂静音整段真声避免重音；否则恢复整段真声
  if (activeMasterAudioEl) {
    activeMasterAudioEl.muted = isMuted.value || hasCustom;
  }
  if (!hasCustom && (selectedVoice.value === 'none' || !scene.audioBase64)) return;
  const url = getScenePlayableUrl(scene);
  if (!url) return;
  const speed = clampSceneSpeed(scene.speed);
  const el = new Audio(url);
  el.playbackRate = speed;
  if ('preservesPitch' in el) el.preservesPitch = true;
  el.muted = isMuted.value;
  el.currentTime = Math.max(0, offsetInSceneSec * speed);
  el.play().catch(() => {});
  activeVoiceAudioEl = el;
}

async function ensureVoicesForPlay() {
  if (selectedVoice.value === 'none' || masterVoiceBlob) return true;
  const needTts = scenes.value.filter(sc => (
    !sceneAudioBlobs.has(sc.id)
    && sc.narration.trim()
    && (!sc.audioBase64 || sc.audioVoice !== selectedVoice.value)
  ));
  if (!needTts.length) return true;
  preparingPlay.value = true;
  videoError.value = '';
  try {
    for (let i = 0; i < needTts.length; i += 1) {
      synthProgressText.value = `${i + 1}/${needTts.length}`;
      await synthesizeScene(needTts[i]);
    }
    return true;
  } catch (err) {
    videoError.value = err?.message || '自动配音失败，将以静音继续预览。';
    return true;
  } finally {
    preparingPlay.value = false;
    synthProgressText.value = '';
  }
}

async function togglePreviewPlay() {
  if (isPlaying.value) {
    pausePreview();
    renderPreviewAt(previewTimeSec.value);
    return;
  }
  if (!scenes.value.length || preparingPlay.value) return;
  unlockBrowserAudio();

  // 核心体验修复：点「播放预览」时若有未配音的镜头，自动先补齐声音再播放
  await ensureVoicesForPlay();

  if (previewTimeSec.value >= timeline.value.totalSec - 0.08) {
    previewTimeSec.value = 0;
  }
  isPlaying.value = true;
  hoveringSubtitle.value = false;
  draggingSubtitle.value = false;
  playOffsetSec = previewTimeSec.value;
  playStartPerf = performance.now();
  lastAudioSceneId = '';

  if (bgVideoEl && bgVideoEl.readyState >= 2) {
    bgVideoEl.currentTime = playOffsetSec % Math.max(0.5, bgVideoEl.duration || 1);
    bgVideoEl.play().catch(() => {});
  }
  if (masterVoiceBlob && masterVoiceUrl) {
    const mEl = new Audio(masterVoiceUrl);
    mEl.muted = isMuted.value;
    mEl.currentTime = Math.max(0, playOffsetSec);
    mEl.play().catch(() => {});
    activeMasterAudioEl = mEl;
  }
  if (bgmFile.value && bgmUrl) {
    const bgmEl = new Audio(bgmUrl);
    bgmEl.loop = true;
    bgmEl.volume = bgmVolume.value;
    bgmEl.muted = isMuted.value;
    bgmEl.currentTime = playOffsetSec;
    bgmEl.play().catch(() => {});
    activeBgmAudioEl = bgmEl;
  }

  const tick = now => {
    if (!isPlaying.value) return;
    const elapsed = playOffsetSec + (now - playStartPerf) / 1000;
    if (elapsed >= timeline.value.totalSec) {
      previewTimeSec.value = timeline.value.totalSec;
      renderPreviewAt(timeline.value.totalSec);
      pausePreview();
      return;
    }
    previewTimeSec.value = elapsed;
    const entry = timeline.value.entries.find(e => elapsed >= e.startSec && elapsed < e.endSec);
    if (entry && entry.scene.id !== lastAudioSceneId) {
      lastAudioSceneId = entry.scene.id;
      playSceneVoiceAt(entry.scene, elapsed - entry.startSec);
    }
    renderPreviewAt(elapsed);
    previewRaf = requestAnimationFrame(tick);
  };
  previewRaf = requestAnimationFrame(tick);
}

function onScrubInput(ev) {
  pausePreview();
  previewTimeSec.value = Number(ev.target.value) || 0;
  if (bgVideoEl && bgVideoEl.readyState >= 2) {
    bgVideoEl.currentTime = previewTimeSec.value % Math.max(0.5, bgVideoEl.duration || 1);
  }
  renderPreviewAt(previewTimeSec.value);
}

function jumpToScene(idx) {
  const entry = timeline.value.entries[idx];
  if (!entry) return;
  pausePreview();
  previewTimeSec.value = entry.startSec + Math.min(0.35, entry.durationSec * 0.25);
  renderPreviewAt(previewTimeSec.value);
}

// ---------- 分镜编辑 ----------
function addScene() {
  scenes.value.push(makeScene({
    badge: '',
    visualText: '',
    narration: '',
  }));
  nextTick(() => jumpToScene(scenes.value.length - 1));
}

function moveScene(idx, delta) {
  const nextIdx = idx + delta;
  if (nextIdx < 0 || nextIdx >= scenes.value.length) return;
  const list = [...scenes.value];
  const [moved] = list.splice(idx, 1);
  list.splice(nextIdx, 0, moved);
  scenes.value = list;
  nextTick(() => renderPreviewAt(previewTimeSec.value));
}

function removeScene(idx) {
  if (scenes.value.length <= 1) return;
  const [removed] = scenes.value.splice(idx, 1);
  if (removed) {
    revokeSceneAudioUrl(removed.id);
    sceneAudioBlobs.delete(removed.id);
    sceneImages.get(removed.id)?.close?.();
    sceneImages.delete(removed.id);
  }
  previewTimeSec.value = Math.min(previewTimeSec.value, timeline.value.totalSec);
  nextTick(() => renderPreviewAt(previewTimeSec.value));
}

function clearAllSceneAssets() {
  for (const sc of scenes.value) {
    revokeSceneAudioUrl(sc.id);
    sceneAudioBlobs.delete(sc.id);
    sceneImages.get(sc.id)?.close?.();
    sceneImages.delete(sc.id);
  }
}

let storyboardSeq = 0;

async function runStoryboard(mode = 'local', explicitItemId = null) {
  const targetId = explicitItemId || selectedItemId.value;
  const art = targetId && targetId !== '__blank__'
    ? availableArticles.value.find(it => it.id === targetId) || null
    : null;
  if (!art?.id) return;
  const seq = ++storyboardSeq;
  pausePreview();
  videoError.value = '';
  generatingStoryboard.value = true;
  storyboardMode.value = mode;
  try {
    const res = await props.wb.request(`/api/items/${encodeURIComponent(art.id)}/video-storyboard`, {
      method: 'POST',
      body: { mode, aspectRatio: aspectRatio.value },
    });
    if (seq !== storyboardSeq) return;
    clearAllSceneAssets();
    scenes.value = (res.scenes || []).map(sc => makeScene(sc));
    previewTimeSec.value = 0;
    if (res.mode === 'ai') {
      props.wb.showToast(props.wb.l(`AI 已拆镜（${scenes.value.length} 幕）`, `AI storyboard ready (${scenes.value.length} scenes)`));
    }
    await nextTick();
    renderPreviewAt(0);
  } catch (err) {
    if (seq === storyboardSeq) {
      videoError.value = err?.message || '分镜生成失败。';
    }
  } finally {
    if (seq === storyboardSeq) {
      generatingStoryboard.value = false;
    }
  }
}

function clearExportedMp4() {
  if (exportedUrl.value) {
    URL.revokeObjectURL(exportedUrl.value);
    exportedUrl.value = '';
  }
  exportedSizeBytes.value = 0;
  exportModalOpen.value = false;
}

async function onItemSelectChange(val) {
  selectedItemId.value = val;
  pausePreview();
  stopRecordingIfActive();
  videoError.value = '';
  clearAllSceneAssets();
  clearBgMedia();
  clearBgm();
  clearMasterVoice();
  clearExportedMp4();
  previewTimeSec.value = 0;
  if (val === '__blank__') {
    storyboardSeq += 1;
    scenes.value = [makeScene({ badge: '', visualText: '', narration: '' })];
    await nextTick();
    renderPreviewAt(0);
    return;
  }
  scenes.value = [];
  await nextTick();
  renderPreviewAt(0);
  await runStoryboard('local', val);
}

// ---------- AI 配音合成 ----------
async function synthesizeScene(scene) {
  const text = String(scene.narration || '').trim();
  if (!text || selectedVoice.value === 'none') return null;
  const res = await props.wb.request('/api/tts/synthesize', {
    method: 'POST',
    body: { text, voice: selectedVoice.value, rate: 0 },
  });
  revokeSceneAudioUrl(scene.id);
  sceneAudioBlobs.delete(scene.id);
  scene.audioBase64 = res.audioBase64 || '';
  scene.audioDurationMs = Number(res.durationMs) || 0;
  scene.audioWords = Array.isArray(res.words) ? res.words : [];
  scene.audioVoice = selectedVoice.value;
  scene.audioSource = 'tts';
  scene.audioName = '';
  return res;
}

async function synthesizeAllScenes() {
  if (selectedVoice.value === 'none' || !scenes.value.length) return;
  pausePreview();
  videoError.value = '';
  synthesizingAll.value = true;
  try {
    // 跳过作者已上传/录制真声的镜头，不误覆盖
    const targets = scenes.value.filter(s => !sceneAudioBlobs.has(s.id) && s.narration.trim());
    for (let i = 0; i < targets.length; i += 1) {
      synthProgressText.value = `${i + 1}/${targets.length}`;
      await synthesizeScene(targets[i]);
    }
    props.wb.showToast(props.wb.l('配音已就绪', 'Voices ready'));
    renderPreviewAt(previewTimeSec.value);
  } catch (err) {
    videoError.value = err?.message || '配音合成失败。';
  } finally {
    synthesizingAll.value = false;
    synthProgressText.value = '';
  }
}

async function auditionScene(scene) {
  pausePreview();
  videoError.value = '';
  auditioningSceneId.value = scene.id;
  try {
    const hasCustom = sceneAudioBlobs.has(scene.id);
    if (!hasCustom) {
      if (selectedVoice.value === 'none') throw new Error('当前已关闭 AI 配音，请先选择声线或上传真声。');
      if (!scene.audioBase64 || scene.audioVoice !== selectedVoice.value) {
        await synthesizeScene(scene);
      }
    }
    const url = getScenePlayableUrl(scene);
    if (url) {
      const el = new Audio(url);
      el.playbackRate = clampSceneSpeed(scene.speed);
      if ('preservesPitch' in el) el.preservesPitch = true;
      el.muted = isMuted.value;
      activeVoiceAudioEl = el;
      await el.play();
    }
  } catch (err) {
    videoError.value = err?.message || '试听失败。';
  } finally {
    auditioningSceneId.value = '';
  }
}

// ---------- 作者真声导入：上传音频 + 网页麦克风录音 ----------
async function attachCustomAudioToScene(scene, blob, name, sourceType) {
  const durationMs = await decodeBlobDurationMs(blob);
  revokeSceneAudioUrl(scene.id);
  sceneAudioBlobs.set(scene.id, blob);
  scene.audioBase64 = '';
  scene.audioWords = [];
  scene.audioVoice = '';
  scene.audioDurationMs = durationMs;
  scene.audioSource = sourceType;
  scene.audioName = name;
  renderPreviewAt(previewTimeSec.value);
}

async function onSceneAudioUpload(scene, ev) {
  const file = ev.target.files?.[0];
  ev.target.value = '';
  if (!file) return;
  pausePreview();
  videoError.value = '';
  try {
    await attachCustomAudioToScene(scene, file, file.name, 'upload');
    props.wb.showToast(props.wb.l(`已导入真声（${(scene.audioDurationMs / 1000).toFixed(1)}s）`, 'Voice imported'));
  } catch {
    videoError.value = '无法解码该音频文件，请使用常见 MP3 / WAV / M4A 格式。';
  }
}

function clearSceneCustomAudio(scene) {
  revokeSceneAudioUrl(scene.id);
  sceneAudioBlobs.delete(scene.id);
  scene.audioSource = 'none';
  scene.audioName = '';
  scene.audioDurationMs = 0;
  scene.audioBase64 = '';
  scene.audioWords = [];
  renderPreviewAt(previewTimeSec.value);
}

async function onMasterVoiceUpload(ev) {
  const file = ev.target.files?.[0];
  ev.target.value = '';
  if (!file) return;
  pausePreview();
  videoError.value = '';
  try {
    const durMs = await decodeBlobDurationMs(file);
    if (masterVoiceUrl) URL.revokeObjectURL(masterVoiceUrl);
    masterVoiceBlob = file;
    masterVoiceUrl = URL.createObjectURL(file);
    masterVoiceName.value = `${file.name} (${(durMs / 1000).toFixed(1)}s)`;
    props.wb.showToast(props.wb.l('已导入整段作者真声', 'Master voiceover imported'));
  } catch {
    videoError.value = '无法解码该音频文件，请更换 MP3 / WAV / M4A 格式。';
  }
}

function clearMasterVoice() {
  pausePreview();
  if (masterVoiceUrl) {
    URL.revokeObjectURL(masterVoiceUrl);
    masterVoiceUrl = '';
  }
  masterVoiceBlob = null;
  masterVoiceName.value = '';
}

function pickRecorderMimeType() {
  if (typeof MediaRecorder === 'undefined') return '';
  const candidates = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg;codecs=opus'];
  return candidates.find(m => MediaRecorder.isTypeSupported(m)) || '';
}

function stopRecordingIfActive() {
  if (recordingTimer) {
    clearInterval(recordingTimer);
    recordingTimer = 0;
  }
  if (mediaRecorder && mediaRecorder.state !== 'inactive') {
    try { mediaRecorder.stop(); } catch { /* 已停止 */ }
  }
  if (recordingStream) {
    recordingStream.getTracks().forEach(t => t.stop());
    recordingStream = null;
  }
  recordingTarget.value = '';
  recordingSec.value = 0;
}

async function startMicRecording(targetKey, onFinished) {
  if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
    videoError.value = '当前浏览器不支持网页麦克风录音，请直接点击「传声音 / 上传音频」导入录音文件。';
    return;
  }
  pausePreview();
  videoError.value = '';
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    recordingStream = stream;
    recordingChunks = [];
    const mimeType = pickRecorderMimeType();
    const rec = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);
    mediaRecorder = rec;
    recordingTarget.value = targetKey;
    recordingSec.value = 0;
    const startedAt = Date.now();
    recordingTimer = window.setInterval(() => {
      recordingSec.value = Math.floor((Date.now() - startedAt) / 1000);
      if (recordingSec.value >= 120) rec.stop();
    }, 250);

    rec.ondataavailable = ev => {
      if (ev.data && ev.data.size > 0) recordingChunks.push(ev.data);
    };
    rec.onstop = async () => {
      if (recordingTimer) {
        clearInterval(recordingTimer);
        recordingTimer = 0;
      }
      if (recordingStream) {
        recordingStream.getTracks().forEach(t => t.stop());
        recordingStream = null;
      }
      const blob = new Blob(recordingChunks, { type: rec.mimeType || 'audio/webm' });
      recordingChunks = [];
      recordingTarget.value = '';
      recordingSec.value = 0;
      if (blob.size > 200) {
        await onFinished(blob);
      }
    };
    rec.start();
  } catch (err) {
    stopRecordingIfActive();
    videoError.value = err?.name === 'NotAllowedError'
      ? '浏览器未授予麦克风权限，请在地址栏允许麦克风后重试，或直接上传录音文件。'
      : '未能打开麦克风，请检查麦克风设备或改用上传音频。';
  }
}

async function toggleSceneRecord(scene) {
  if (recordingTarget.value === scene.id) {
    mediaRecorder?.stop();
    return;
  }
  await startMicRecording(scene.id, async blob => {
    try {
      await attachCustomAudioToScene(scene, blob, '麦克风录音', 'record');
      props.wb.showToast(props.wb.l(`已录好真声（${(scene.audioDurationMs / 1000).toFixed(1)}s）`, 'Voice recorded'));
    } catch {
      videoError.value = '录音保存失败，请重试。';
    }
  });
}

async function toggleMasterRecord() {
  if (recordingTarget.value === '__master__') {
    mediaRecorder?.stop();
    return;
  }
  await startMicRecording('__master__', async blob => {
    try {
      const durMs = await decodeBlobDurationMs(blob);
      if (masterVoiceUrl) URL.revokeObjectURL(masterVoiceUrl);
      masterVoiceBlob = blob;
      masterVoiceUrl = URL.createObjectURL(blob);
      masterVoiceName.value = `麦克风整段录音 (${(durMs / 1000).toFixed(1)}s)`;
      props.wb.showToast(props.wb.l('整段真声已录好', 'Master voiceover recorded'));
    } catch {
      videoError.value = '整段录音解码失败，请重试。';
    }
  });
}

// ---------- 背景与单幕配图 / BGM ----------
async function onBgMediaSelected(ev) {
  const file = ev.target.files?.[0];
  ev.target.value = '';
  if (!file) return;
  pausePreview();
  clearBgMedia();
  videoError.value = '';
  try {
    if (file.type.startsWith('video/')) {
      bgVideoFile = file;
      bgVideoUrl = URL.createObjectURL(file);
      const vid = document.createElement('video');
      vid.src = bgVideoUrl;
      vid.muted = true;
      vid.loop = true;
      vid.playsInline = true;
      await new Promise((resolve, reject) => {
        vid.onloadeddata = resolve;
        vid.onerror = () => reject(new Error('无法读取该视频文件，请确认是常见 H.264 编码的 MP4。'));
      });
      bgVideoEl = vid;
      bgMediaName.value = file.name;
    } else {
      bgImageBitmap = await createImageBitmap(file);
      bgMediaName.value = file.name;
    }
    renderPreviewAt(previewTimeSec.value);
  } catch (err) {
    clearBgMedia();
    videoError.value = err?.message || '背景素材读取失败。';
  }
}

function clearBgMedia() {
  bgImageBitmap?.close?.();
  bgImageBitmap = null;
  bgVideoFile = null;
  if (bgVideoEl) {
    bgVideoEl.pause();
    bgVideoEl.src = '';
    bgVideoEl = null;
  }
  if (bgVideoUrl) {
    URL.revokeObjectURL(bgVideoUrl);
    bgVideoUrl = '';
  }
  bgMediaName.value = '';
  renderPreviewAt(previewTimeSec.value);
}

async function onSceneImgSelected(scene, ev) {
  const file = ev.target.files?.[0];
  ev.target.value = '';
  if (!file) return;
  try {
    sceneImages.get(scene.id)?.close?.();
    const bmp = await createImageBitmap(file);
    sceneImages.set(scene.id, bmp);
    scene.imageName = file.name;
    renderPreviewAt(previewTimeSec.value);
  } catch {
    videoError.value = '配图读取失败，请上传常见 PNG / JPG / WebP 图片。';
  }
}

function clearSceneImg(scene) {
  sceneImages.get(scene.id)?.close?.();
  sceneImages.delete(scene.id);
  scene.imageName = '';
  renderPreviewAt(previewTimeSec.value);
}

function onBgmSelected(ev) {
  const file = ev.target.files?.[0];
  ev.target.value = '';
  if (!file) return;
  clearBgm();
  bgmFile.value = file;
  bgmUrl = URL.createObjectURL(file);
}

function clearBgm() {
  pausePreview();
  if (bgmUrl) {
    URL.revokeObjectURL(bgmUrl);
    bgmUrl = '';
  }
  bgmFile.value = null;
}

// ---------- 导出：SRT / 音频 / MP4 ----------
function safeFilenameBase() {
  return String(selectedArticle.value?.title || '短视频').replace(/[\\/:*?"<>|]/g, '').slice(0, 28) || '短视频';
}

function triggerBlobDownload(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function downloadSrt() {
  if (!scenes.value.length) return;
  const srt = buildSrtContent(scenes.value);
  triggerBlobDownload(new Blob([srt], { type: 'text/plain;charset=utf-8' }), `${safeFilenameBase()}-字幕.srt`);
  props.wb.showToast(props.wb.l('已导出 SRT 字幕', 'SRT exported'));
}

async function downloadCombinedAudio() {
  if (!scenes.value.length) return;
  pausePreview();
  videoError.value = '';
  exportingAudio.value = true;
  try {
    if (selectedVoice.value !== 'none' && !masterVoiceBlob) {
      const missing = scenes.value.filter(s => !sceneAudioBlobs.has(s.id) && s.narration.trim() && (!s.audioBase64 || s.audioVoice !== selectedVoice.value));
      for (const sc of missing) await synthesizeScene(sc);
    }
    const wavBlob = await exportCombinedAudioWav(scenes.value, { sceneAudioBlobs, masterVoiceBlob });
    triggerBlobDownload(wavBlob, `${safeFilenameBase()}-配音.wav`);
    props.wb.showToast(props.wb.l('已导出 WAV 配音', 'Audio exported'));
  } catch (err) {
    videoError.value = err?.message || '导出配音失败。';
  } finally {
    exportingAudio.value = false;
  }
}

async function runExportMp4() {
  if (!scenes.value.length) return;
  pausePreview();
  stopRecordingIfActive();
  videoError.value = '';
  exporting.value = true;
  exportProgress.value = 0.02;
  exportStatusText.value = props.wb.l('准备配音…', 'Voices…');

  try {
    if (selectedVoice.value !== 'none' && !masterVoiceBlob) {
      const needTts = scenes.value.filter(s => !sceneAudioBlobs.has(s.id) && s.narration.trim() && (!s.audioBase64 || s.audioVoice !== selectedVoice.value));
      for (let i = 0; i < needTts.length; i += 1) {
        exportStatusText.value = `${props.wb.l('配音', 'TTS')} ${i + 1}/${needTts.length}`;
        exportProgress.value = 0.05 + (i / Math.max(1, needTts.length)) * 0.25;
        await synthesizeScene(needTts[i]);
      }
    }

    exportStatusText.value = props.wb.l('合成中 0%', 'Encoding 0%');
    const result = await exportMp4WithWebAv({
      scenes: scenes.value,
      aspectRatio: aspectRatio.value,
      themeId: themeId.value,
      bgImageBitmap,
      bgVideoFile,
      sceneImages,
      sceneAudioBlobs,
      masterVoiceBlob,
      bgmFile: bgmFile.value,
      bgmVolume: bgmVolume.value,
      showSubtitles: subtitleStyle.value !== 'none',
      subtitleStyle: subtitleStyle.value,
      subtitleScale: subtitleScalePercent.value / 100,
      subtitleX: subtitleX.value,
      subtitleY: subtitleY.value,
      transitionType: transitionType.value,
      onProgress: p => {
        const pct = Math.round(p * 100);
        exportProgress.value = 0.30 + p * 0.70;
        exportStatusText.value = `${props.wb.l('合成中', 'Encoding')} ${pct}%`;
      },
    });

    if (exportedUrl.value) URL.revokeObjectURL(exportedUrl.value);
    exportedUrl.value = URL.createObjectURL(result.blob);
    exportedSizeBytes.value = result.blob.size;
    exportProgress.value = 1;
    exportModalOpen.value = true;
    props.wb.showToast(props.wb.l('MP4 合成完成', 'MP4 Ready'));
  } catch (err) {
    videoError.value = err?.message || 'MP4 合成失败。';
  } finally {
    exporting.value = false;
    exportStatusText.value = '';
  }
}

function downloadExportedMp4() {
  if (!exportedUrl.value) return;
  const a = document.createElement('a');
  a.href = exportedUrl.value;
  a.download = `${safeFilenameBase()}-${aspectRatio.value.replace(':', 'x')}.mp4`;
  document.body.appendChild(a);
  a.click();
  a.remove();
}

// ---------- 初始化与生命周期 ----------
let bootstrapped = false;
let lastWbSelectedId = '';
async function ensureBootstrapped() {
  const articles = availableArticles.value;
  const wbSel = String(props.wb.selectedId.value || '');
  if (bootstrapped) {
    // 若用户在创作空间/待写选题切了另一篇带正文的文章，回到视频制作时自动切过去
    if (wbSel && wbSel !== lastWbSelectedId && wbSel !== selectedItemId.value && articles.some(a => a.id === wbSel)) {
      lastWbSelectedId = wbSel;
      await onItemSelectChange(wbSel);
      return;
    }
    await nextTick();
    renderPreviewAt(previewTimeSec.value);
    return;
  }
  lastWbSelectedId = wbSel;
  if (articles.length) {
    const preferred = articles.find(a => a.id === wbSel) || articles[0];
    selectedItemId.value = preferred.id;
    bootstrapped = true;
    await runStoryboard('local', preferred.id);
  } else {
    selectedItemId.value = '__blank__';
    bootstrapped = true;
    await onItemSelectChange('__blank__');
  }
}

watch(() => props.wb.page.value, async nextPage => {
  if (nextPage === 'video') {
    await ensureBootstrapped();
  } else {
    pausePreview();
    stopRecordingIfActive();
  }
});

watch(availableArticles, async list => {
  if (props.wb.page.value === 'video' && !bootstrapped && list.length) {
    await ensureBootstrapped();
  }
});

watch([aspectRatio, themeId, subtitleStyle, subtitleScalePercent, subtitleX, subtitleY, transitionType], async () => {
  await nextTick();
  renderPreviewAt(previewTimeSec.value);
});

watch(bgmVolume, val => {
  if (activeBgmAudioEl) activeBgmAudioEl.volume = val;
});

onMounted(async () => {
  try {
    const res = await props.wb.request('/api/tts/voices');
    if (Array.isArray(res?.voices) && res.voices.length) {
      voicePresets.value = res.voices;
      if (selectedVoice.value !== 'none' && !res.voices.some(v => v.id === selectedVoice.value)) {
        selectedVoice.value = res.voices[0].id;
      }
    }
  } catch { /* 回退内置声线 */ }

  if (props.wb.page.value === 'video') {
    await ensureBootstrapped();
  }
});

onBeforeUnmount(() => {
  pausePreview();
  stopRecordingIfActive();
  clearBgMedia();
  clearBgm();
  clearMasterVoice();
  clearAllSceneAssets();
  if (exportedUrl.value) URL.revokeObjectURL(exportedUrl.value);
  if (audioUnlockCtx) {
    try { audioUnlockCtx.close(); } catch { /* 忽略 */ }
  }
});
</script>

<style scoped>
.vp-shell {
  display: flex;
  flex-direction: column;
  height: calc(100vh - 28px);
  min-height: 620px;
  gap: 10px;
  min-width: 0;
}

/* 顶部操作栏 */
.vp-topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 12px;
  border-radius: 13px;
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  box-shadow: var(--shadow-card);
  flex-wrap: wrap;
}

.vp-topbar-left,
.vp-topbar-center,
.vp-topbar-right {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.vp-item-select {
  width: clamp(220px, 23vw, 360px);
}

.vp-error-bar {
  margin: 0;
  padding: 7px 12px;
  border-radius: 10px;
  background: var(--danger-bg, rgba(220, 38, 38, 0.09));
  border: 1px solid var(--danger-border, rgba(220, 38, 38, 0.25));
  color: var(--danger-text, #dc2626);
  font-size: 12.5px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.vp-error-close {
  border: none;
  background: transparent;
  color: inherit;
  cursor: pointer;
  font-size: 15px;
  line-height: 1;
}

/* 剪映 / OpenCut 弹性三栏主体（随窗口与侧边栏收起自动加宽分镜栏） */
.vp-main-grid {
  flex: 1;
  min-height: 0;
  display: grid;
  grid-template-columns: minmax(340px, var(--vp-left-fr, 0.44fr)) 14px minmax(300px, var(--vp-stage-fr, 0.56fr)) clamp(276px, 19vw, 316px);
  column-gap: 0;
  row-gap: 10px;
}

.vp-resizer {
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: col-resize;
  user-select: none;
  touch-action: none;
}

.vp-resizer-grip {
  width: 4px;
  height: 44px;
  border-radius: 999px;
  background: var(--border-subtle);
  opacity: 0.7;
  transition: background-color 0.15s ease, height 0.15s ease, opacity 0.15s ease;
}

.vp-resizer:hover .vp-resizer-grip,
.vp-resizer.is-dragging .vp-resizer-grip {
  background: var(--accent);
  height: 64px;
  opacity: 1;
}

.vp-pane {
  display: flex;
  flex-direction: column;
  min-height: 0;
  border-radius: 13px;
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  box-shadow: var(--shadow-card);
  overflow: hidden;
}

.vp-pane-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 12px;
  border-bottom: 1px solid var(--divider);
  flex-shrink: 0;
}

.vp-pane-title {
  font-size: 13px;
  font-weight: 650;
  color: var(--text-primary);
}

/* 左栏：分镜脚本 */
.vp-scenes-scroll {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 10px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.vp-scene-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 11px 12px;
  border-radius: 11px;
  border: 1px solid var(--border-subtle);
  background: var(--bg-inset);
  cursor: pointer;
  transition: border-color 0.16s ease, box-shadow 0.16s ease, background-color 0.16s ease;
}

.vp-scene-card:hover {
  border-color: var(--border-hover, rgba(15, 23, 42, 0.22));
}

.vp-scene-card.active {
  background: var(--bg-surface);
  border-color: var(--accent-border);
  box-shadow: 0 0 0 2px var(--accent-soft);
}

.vp-scene-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}

.vp-scene-head-left {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.vp-scene-idx {
  font-size: 11px;
  font-weight: 700;
  color: var(--accent-text);
  background: var(--accent-soft);
  padding: 1px 6px;
  border-radius: 999px;
}

.vp-badge-input {
  width: 96px;
  padding: 2px 6px;
  border-radius: 6px;
  border: 1px solid transparent;
  background: transparent;
  color: var(--text-primary);
  font-size: 12px;
  font-weight: 600;
  font-family: inherit;
}

.vp-badge-input:hover,
.vp-badge-input:focus {
  border-color: var(--border-subtle);
  background: var(--bg-surface);
  outline: none;
}

.vp-scene-dur {
  font-size: 11px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}

.vp-voice-tag {
  font-size: 10px;
  font-weight: 650;
  padding: 1px 5px;
  border-radius: 5px;
}

.vp-voice-tag.is-ai {
  background: var(--accent-soft);
  color: var(--accent-text);
}

.vp-voice-tag.is-real {
  background: rgba(16, 185, 129, 0.14);
  color: #059669;
}

.vp-scene-head-ops {
  display: flex;
  align-items: center;
  gap: 2px;
}

.vp-icon-op {
  width: 21px;
  height: 21px;
  padding: 0;
  border-radius: 6px;
  border: none;
  background: transparent;
  color: var(--text-secondary);
  font-size: 12px;
  cursor: pointer;
}

.vp-icon-op:hover:not(:disabled) {
  background: var(--bg-hover, rgba(15, 23, 42, 0.06));
  color: var(--text-primary);
}

.vp-icon-op.is-danger:hover:not(:disabled) {
  color: #dc2626;
}

.vp-icon-op:disabled {
  opacity: 0.3;
  cursor: not-allowed;
}

.vp-visual-input,
.vp-narration-input {
  width: 100%;
  border-radius: 7px;
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-primary);
  font-family: inherit;
  padding: 5px 8px;
  font-size: 12.5px;
  transition: border-color 0.15s ease;
}

.vp-visual-input {
  font-size: 12px;
  padding: 4px 8px;
}

.vp-narration-input {
  resize: vertical;
  min-height: 64px;
  max-height: 168px;
  field-sizing: content;
  line-height: 1.55;
}

.vp-visual-input:focus,
.vp-narration-input:focus {
  outline: none;
  border-color: var(--accent);
}

/* 单幕独立倍速条 */
.vp-speed-row {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 2px 0;
}

.vp-speed-label {
  font-size: 11px;
  color: var(--text-muted);
  flex-shrink: 0;
}

.vp-mini-slider {
  flex: 1;
  min-width: 0;
  height: 4px;
  accent-color: var(--accent);
  cursor: pointer;
}

.vp-speed-val {
  min-width: 38px;
  padding: 1px 5px;
  border-radius: 6px;
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: 11px;
  font-variant-numeric: tabular-nums;
  cursor: pointer;
}

.vp-speed-val.is-changed {
  border-color: var(--accent-border);
  color: var(--accent-text);
  background: var(--accent-soft);
  font-weight: 600;
}

.vp-scene-actions {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-wrap: wrap;
}

.vp-chip-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 7px;
  border-radius: 7px;
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: 11px;
  cursor: pointer;
  user-select: none;
  transition: border-color 0.14s ease, color 0.14s ease, background-color 0.14s ease;
}

.vp-chip-btn:hover:not(:disabled) {
  border-color: var(--accent-border);
  color: var(--text-primary);
}

.vp-chip-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.vp-chip-btn.is-danger {
  color: #dc2626;
}

.vp-chip-btn.is-rec {
  border-color: rgba(220, 38, 38, 0.5);
  background: rgba(220, 38, 38, 0.10);
  color: #dc2626;
  font-weight: 600;
}

.vp-chip-listen {
  margin-left: auto;
}

.vp-rec-dot {
  width: 6px;
  height: 6px;
  border-radius: 999px;
  background: #dc2626;
  animation: vp-pulse 1s ease-in-out infinite;
}

@keyframes vp-pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.25; }
}

/* 中栏：大画布舞台 */
.vp-stage-pane {
  display: flex;
  flex-direction: column;
  min-height: 0;
  margin-right: 10px;
  border-radius: 13px;
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  box-shadow: var(--shadow-card);
  overflow: hidden;
}

.vp-stage-viewport {
  flex: 1;
  min-height: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 14px;
  background: var(--bg-inset);
  position: relative;
}

.vp-canvas-frame {
  display: flex;
  align-items: center;
  justify-content: center;
  max-width: 100%;
  max-height: 100%;
  height: 100%;
}

.vp-canvas-frame.is-wide {
  width: 100%;
  height: auto;
}

.vp-preview-canvas {
  display: block;
  border-radius: 12px;
  box-shadow: 0 12px 34px rgba(0, 0, 0, 0.22);
  border: 1px solid rgba(128, 128, 128, 0.16);
  touch-action: none;
  user-select: none;
  cursor: pointer;
}

.vp-canvas-frame.is-vertical .vp-preview-canvas {
  height: 100%;
  max-height: 100%;
  width: auto;
  max-width: 100%;
  aspect-ratio: 9 / 16;
}

.vp-canvas-frame.is-wide .vp-preview-canvas {
  width: 100%;
  max-width: 680px;
  height: auto;
  aspect-ratio: 16 / 9;
}

.vp-preview-canvas.is-grab {
  cursor: grab;
}

.vp-preview-canvas.is-grabbing {
  cursor: grabbing;
}

.vp-export-progress {
  height: 3px;
  background: var(--bg-inset);
  overflow: hidden;
}

.vp-export-progress-fill {
  height: 100%;
  background: var(--accent);
  transition: width 0.16s ease;
}

.vp-transport {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px 14px;
  border-top: 1px solid var(--divider);
  background: var(--bg-surface);
  flex-shrink: 0;
}

.vp-scrub-slider {
  flex: 1;
  min-width: 80px;
  accent-color: var(--accent);
  cursor: pointer;
}

.vp-timecode {
  font-size: 12px;
  color: var(--text-secondary);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.vp-mute-btn {
  padding: 4px 9px;
  border-radius: 7px;
  border: 1px solid var(--border-subtle);
  background: var(--bg-inset);
  color: var(--text-secondary);
  font-size: 11.5px;
  cursor: pointer;
}

.vp-mute-btn.is-muted {
  color: #dc2626;
  border-color: rgba(220, 38, 38, 0.35);
}

/* 右栏：属性检查器 */
.vp-inspector-tabs {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  padding: 6px;
  gap: 4px;
  border-bottom: 1px solid var(--divider);
  flex-shrink: 0;
}

.vp-motion-chip {
  padding: 1px 6px;
  border-radius: 6px;
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
  color: var(--text-muted);
  font-size: 10.5px;
  cursor: pointer;
  transition: border-color 0.14s ease, color 0.14s ease;
}

.vp-motion-chip.is-active {
  border-color: var(--accent-border);
  background: var(--accent-soft);
  color: var(--accent-text);
  font-weight: 600;
}

.vp-motion-glyph {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 34px;
  height: 22px;
  border-radius: 6px;
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  font-size: 13px;
  font-weight: 700;
  color: var(--text-primary);
}

.vp-insp-input,
.vp-insp-textarea {
  width: 100%;
  border-radius: 7px;
  border: 1px solid var(--border-subtle);
  background: var(--bg-inset);
  color: var(--text-primary);
  font-family: inherit;
  font-size: 12px;
  padding: 6px 8px;
}

.vp-insp-input:focus,
.vp-insp-textarea:focus {
  outline: none;
  border-color: var(--accent);
  background: var(--bg-surface);
}

.vp-insp-textarea {
  resize: vertical;
  line-height: 1.5;
}

.vp-bar-edit-row {
  display: flex;
  align-items: center;
  gap: 6px;
}

.vp-insp-num {
  width: 72px;
  flex-shrink: 0;
}

.vp-curve-presets,
.vp-trans-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 6px;
}

.vp-curve-presets .vp-chip-btn,
.vp-trans-grid .vp-chip-btn {
  justify-content: center;
  padding: 5px 6px;
}

.vp-chip-btn.is-selected {
  border-color: var(--accent);
  background: var(--accent-soft);
  color: var(--accent-text);
  font-weight: 600;
}

.vp-insp-tab {
  border: none;
  border-radius: 8px;
  padding: 6px 4px;
  background: transparent;
  color: var(--text-secondary);
  font-size: 12.5px;
  font-weight: 500;
  cursor: pointer;
  transition: background-color 0.15s ease, color 0.15s ease;
}

.vp-insp-tab.active {
  background: var(--accent-soft);
  color: var(--accent-text);
  font-weight: 650;
}

.vp-inspector-body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 12px;
}

.vp-insp-section {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.vp-group {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.vp-group-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.vp-group-label {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--text-primary);
}

.vp-coord-readout {
  font-size: 11.5px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}

.vp-val-reset {
  border: 1px solid var(--border-subtle);
  background: var(--bg-inset);
  color: var(--text-primary);
  border-radius: 6px;
  padding: 1px 7px;
  font-size: 11.5px;
  font-variant-numeric: tabular-nums;
  cursor: pointer;
}

.vp-val-reset:hover:not(:disabled) {
  border-color: var(--accent-border);
  color: var(--accent-text);
}

/* 8 种字幕风格视觉卡片网格 */
.vp-style-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 7px;
}

.vp-style-card {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  padding: 8px 6px;
  border-radius: 10px;
  border: 1px solid var(--border-subtle);
  background: var(--bg-inset);
  cursor: pointer;
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}

.vp-style-card:hover:not(:disabled) {
  border-color: var(--accent-border);
}

.vp-style-card.active {
  border-color: var(--accent);
  background: var(--bg-surface);
  box-shadow: 0 0 0 2px var(--accent-soft);
}

.vp-style-preview {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 44px;
  height: 24px;
  padding: 0 8px;
  border-radius: 6px;
  font-size: 13px;
  font-weight: 800;
  background: #141824;
  color: #ffffff;
}

.vp-style-preview.is-plain_bar {
  background: rgba(10, 14, 22, 0.9);
  color: #ffffff;
}

.vp-style-preview.is-kinetic_pop {
  color: #facc15;
  text-shadow: 0 0 8px rgba(250, 204, 21, 0.55);
}

.vp-style-preview.is-word_box {
  background: #facc15;
  color: #0b1020;
}

.vp-style-preview.is-pill_karaoke {
  border-radius: 999px;
  color: #facc15;
}

.vp-style-preview.is-typewriter {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  color: #e2e8f0;
}

.vp-style-preview.is-neon_glow {
  color: #ffffff;
  text-shadow: 0 0 10px #38bdf8, 0 0 4px #facc15;
}

.vp-style-preview.is-none {
  background: transparent;
  color: var(--text-muted);
  border: 1px dashed var(--border-subtle);
}

.vp-style-name {
  font-size: 11.5px;
  color: var(--text-primary);
}

.vp-range-slider {
  width: 100%;
  accent-color: var(--accent);
  cursor: pointer;
}

.vp-pos-btns {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 6px;
}

.vp-pos-btns .vp-chip-btn {
  justify-content: center;
  padding: 5px 6px;
}

.vp-btn-pair {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 7px;
}

.vp-file-pill {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  padding: 5px 9px;
  border-radius: 8px;
  background: var(--bg-inset);
  border: 1px solid var(--border-subtle);
  font-size: 12px;
  color: var(--text-secondary);
}

.vp-file-pill.is-real {
  border-color: rgba(16, 185, 129, 0.35);
  background: rgba(16, 185, 129, 0.08);
  color: #059669;
}

.vp-pill-x {
  border: none;
  background: transparent;
  color: inherit;
  cursor: pointer;
  font-size: 14px;
  line-height: 1;
}

/* 黑白两张背景色卡 */
.vp-theme-cards {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}

.vp-theme-card {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 7px;
  padding: 10px;
  border-radius: 11px;
  border: 1px solid var(--border-subtle);
  background: var(--bg-inset);
  color: var(--text-primary);
  font-size: 12.5px;
  font-weight: 600;
  cursor: pointer;
}

.vp-theme-card.active {
  border-color: var(--accent);
  box-shadow: 0 0 0 2px var(--accent-soft);
}

.vp-theme-swatch {
  width: 100%;
  height: 46px;
  border-radius: 8px;
  border: 1px solid rgba(128, 128, 128, 0.22);
}

.vp-theme-swatch.is-dark {
  background: linear-gradient(145deg, #080a10, #191f2e);
}

.vp-theme-swatch.is-light {
  background: linear-gradient(145deg, #ffffff, #ecece6);
}

/* 底部镜头轨道条 */
.vp-timeline-wrap {
  flex-shrink: 0;
  padding: 8px 10px;
  border-radius: 13px;
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  box-shadow: var(--shadow-card);
}

.vp-timeline-track {
  position: relative;
  display: flex;
  align-items: stretch;
  gap: 4px;
  height: 50px;
  user-select: none;
  touch-action: none;
  cursor: pointer;
}

.vp-track-clip {
  min-width: 44px;
  border-radius: 8px;
  padding: 5px 8px;
  background: var(--bg-inset);
  border: 1px solid var(--border-subtle);
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  overflow: hidden;
  transition: border-color 0.14s ease, background-color 0.14s ease;
}

.vp-track-clip.active {
  background: var(--accent-soft);
  border-color: var(--accent-border);
}

.vp-track-clip-top {
  display: flex;
  align-items: center;
  gap: 5px;
  min-width: 0;
}

.vp-track-num {
  font-size: 10.5px;
  font-weight: 700;
  color: var(--accent-text);
  flex-shrink: 0;
}

.vp-track-title {
  font-size: 11.5px;
  font-weight: 500;
  color: var(--text-primary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.vp-track-clip-meta {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 10.5px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}

.vp-track-speed {
  color: var(--accent-text);
  font-weight: 600;
}

.vp-track-dot {
  width: 6px;
  height: 6px;
  border-radius: 999px;
  margin-left: auto;
}

.vp-track-dot.is-ai {
  background: var(--accent);
}

.vp-track-dot.is-real {
  background: #10b981;
}

.vp-playhead {
  position: absolute;
  top: -3px;
  bottom: -3px;
  width: 2px;
  background: var(--accent);
  pointer-events: none;
  transform: translateX(-1px);
  z-index: 3;
}

.vp-playhead::before {
  content: '';
  position: absolute;
  top: -2px;
  left: -4px;
  width: 10px;
  height: 6px;
  border-radius: 2px;
  background: var(--accent);
}

/* 导出弹窗 */
.vp-export-modal {
  width: min(92vw, 520px);
  border-radius: 16px;
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 12px;
  box-shadow: 0 24px 60px rgba(0, 0, 0, 0.35);
}

.vp-export-modal-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.vp-exported-video {
  display: block;
  margin: 0 auto;
  max-width: 100%;
  max-height: 60vh;
  border-radius: 10px;
  background: #000;
}

@media (max-width: 1080px) {
  .vp-shell {
    height: auto;
    min-height: 0;
  }

  .vp-main-grid {
    grid-template-columns: 1fr;
  }

  .vp-resizer {
    display: none;
  }

  .vp-stage-pane {
    margin-right: 0;
    order: -1;
  }

  .vp-stage-viewport {
    min-height: 360px;
  }

  .vp-canvas-frame.is-vertical .vp-preview-canvas {
    height: 360px;
  }

  .vp-scenes-scroll {
    max-height: 400px;
  }
}
</style>
