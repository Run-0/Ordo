<template>
  <aside class="vp-pane vp-inspector-pane ios-card">
    <div class="vp-pane-head">
      <div v-ios-slide class="vp-seg-tabs" role="tablist" aria-label="右侧工作模式">
        <button
          type="button"
          role="tab"
          :aria-selected="s.inspectorTab === 'tweak'"
          class="vp-seg-tab"
          :class="{ active: s.inspectorTab === 'tweak' }"
          @click="s.inspectorTab = 'tweak'"
        >
          AI 微调
          <span v-if="s.selectedCueItems.length" class="vp-tab-count">{{ s.selectedCueItems.length }}</span>
        </button>
        <button
          v-if="s.activeScene?.codeContent"
          id="video-inspector-direct-tab"
          type="button"
          role="tab"
          :aria-selected="s.inspectorTab === 'direct'"
          class="vp-seg-tab"
          :class="{ active: s.inspectorTab === 'direct' }"
          @click="s.inspectorTab = 'direct'"
        >
          文字与运镜
          <span v-if="s.directTweakChangeCount > 0" class="vp-tab-count">{{ s.directTweakChangeCount }}</span>
        </button>
        <button
          type="button"
          role="tab"
          :aria-selected="s.inspectorTab === 'script'"
          class="vp-seg-tab"
          :class="{ active: s.inspectorTab === 'script' }"
          @click="s.inspectorTab = 'script'"
        >
          分镜剧本
        </button>
      </div>
      <div class="vp-pane-head-ops">
        <n-button
          v-if="s.activeScene?.codeContent"
          id="video-version-history-btn"
          text
          size="tiny"
          :type="s.versionHistoryOpen ? 'primary' : 'default'"
          :disabled="s.busy"
          @click="s.versionHistoryOpen = !s.versionHistoryOpen"
        >
          版本 v{{ s.activeScene.codeVersion || 1 }}<template v-if="s.activeScene.codeHistory?.length"> ({{ s.activeScene.codeHistory.length }})</template> {{ s.versionHistoryOpen ? '▴' : '▾' }}
        </n-button>
        <n-button text size="tiny" type="primary" :disabled="s.busy" @click="s.openStyleModal">自定义风格</n-button>
      </div>
    </div>

    <!-- 版本历史 -->
    <div v-if="s.activeScene?.codeContent && s.versionHistoryOpen" id="video-version-history-panel" class="vp-version-panel">
      <div class="vp-version-panel-head">
        <strong>版本历史</strong>
      </div>
      <div class="vp-version-list">
        <div
          class="vp-version-item current"
          :class="{ viewing: s.previewingHistoryIndex === null }"
          role="button"
          tabindex="0"
          @click="s.selectVersionForPreview(null)"
          @keydown.enter="s.selectVersionForPreview(null)"
        >
          <div class="vp-version-meta">
            <span class="vp-version-tag">当前 v{{ s.activeScene.codeVersion || 1 }}</span>
            <span class="vp-status-pill" :class="'st-' + (s.activeScene.status || 'DRAFT').toLowerCase()">
              {{ s.formatSceneStatus(s.activeScene.status) }}
            </span>
            <span v-if="s.previewingHistoryIndex === null" class="vp-ver-viewing-pill">正在观看</span>
            <div class="vp-version-ops" @click.stop>
              <n-button
                v-if="s.activeScene.codeHistory?.length"
                id="video-delete-current-version-btn"
                size="tiny"
                quaternary
                type="error"
                :loading="s.busyAction === 'delete_version'"
                :disabled="s.busy"
                @click="s.runDeleteSceneVersion('current', -1)"
              >
                删除当前版
              </n-button>
            </div>
          </div>
          <div class="vp-version-desc">{{ s.activeScene.currentInstruction || '当前生效版本' }}</div>
        </div>
        <div
          v-for="(ver, vidx) in (s.activeScene.codeHistory || [])"
          :key="`${ver.codeVersion}_${ver.savedAt}_${vidx}`"
          class="vp-version-item"
          :class="{ viewing: s.previewingHistoryIndex === vidx }"
          role="button"
          tabindex="0"
          @click="s.selectVersionForPreview(vidx)"
          @keydown.enter="s.selectVersionForPreview(vidx)"
        >
          <div class="vp-version-meta">
            <span class="vp-version-tag">v{{ ver.codeVersion ?? (vidx + 1) }}</span>
            <span class="vp-version-time">{{ s.formatShortTime(ver.savedAt) }}</span>
            <span v-if="s.previewingHistoryIndex === vidx" class="vp-ver-viewing-pill">正在预览</span>
            <div class="vp-version-ops" @click.stop>
              <n-button
                size="tiny"
                secondary
                type="primary"
                :loading="s.busyAction === 'rollback'"
                :disabled="s.busy"
                @click="s.runRollbackSceneCode(ver.historyIndex ?? vidx)"
              >
                设为当前版
              </n-button>
              <n-button
                size="tiny"
                quaternary
                type="error"
                class="vp-ver-del-btn"
                :loading="s.busyAction === 'delete_version'"
                :disabled="s.busy"
                @click="s.runDeleteSceneVersion('history', ver.historyIndex ?? vidx)"
              >
                删除
              </n-button>
            </div>
          </div>
          <div class="vp-version-desc">{{ ver.instruction || '初版生成' }}</div>
        </div>
        <div v-if="!(s.activeScene.codeHistory?.length)" class="vp-version-empty">
          暂无历史版本
        </div>
      </div>
    </div>

    <!-- 右栏 Tab 1：画面微调 -->
    <div v-if="s.activeScene && s.inspectorTab === 'tweak'" class="vp-tweak-pane">
      <div class="vp-tweak-scroll">
        <template v-if="s.sceneEdit.subtitles.length">
          <div v-if="s.activeScene?.codeContent" class="vp-tweak-bar">
            <span class="vp-tweak-hint">分句时间轴</span>
            <n-button
              text
              size="tiny"
              type="primary"
              :disabled="s.busy"
              @click="s.toggleSelectAllCues"
            >
              {{ s.selectedCueIndices.length === s.sceneEdit.subtitles.length ? '取消全选' : '全选' }}
            </n-button>
          </div>

          <div class="vp-cue-list">
            <div
              v-for="(sub, sidx) in s.sceneEdit.subtitles"
              :key="sidx"
              class="vp-cue-card"
              :class="{
                selected: s.isCueSelected(sidx),
                playing: s.activePlayingCueIndex === sidx,
              }"
              @click="!s.busy && (s.activeScene?.codeContent ? s.toggleCueSelect(sidx) : s.seekToCue(sub))"
            >
              <div class="vp-cue-head">
                <div class="vp-cue-head-left">
                  <n-checkbox
                    v-if="s.activeScene?.codeContent"
                    :checked="s.isCueSelected(sidx)"
                    :disabled="s.busy"
                    @click.stop
                    @update:checked="s.toggleCueSelect(sidx)"
                  />
                  <button
                    type="button"
                    class="vp-cue-time-btn"
                    :title="'点击跳转到 ' + Number(sub.startSec || 0).toFixed(1) + 's 预览'"
                    @click.stop="s.seekToCue(sub)"
                  >
                    ▶ {{ s.formatCueRange(sub) }}
                  </button>
                  <span
                    class="vp-mini-tag"
                    :class="{ 'vp-tag-blank': sub.drawMode === 'blank' || sub.mode === 'center_blank' }"
                  >
                    {{ s.formatDrawMode(sub) }}
                  </span>
                </div>
                <span v-if="s.isCueSelected(sidx)" class="vp-cue-selected-badge">已选微调</span>
              </div>

              <div class="vp-cue-text">{{ sub.text || '（无字幕空档期）' }}</div>

              <div
                v-if="sub.verb || sub.subject"
                class="vp-cue-desc"
              >
                {{ sub.subject ? `${sub.subject} · ` : '' }}{{ sub.verb }}
              </div>

              <!-- 选中后原地展开该片段专属微调输入框 -->
              <div v-if="s.isCueSelected(sidx)" class="vp-cue-inline-edit" @click.stop>
                <n-input
                  v-model:value="s.cueInstructions[sidx]"
                  type="textarea"
                  :autosize="{ minRows: 1, maxRows: 3 }"
                  size="small"
                  :disabled="s.busy"
                  placeholder="输入这一段的修改要求"
                />
              </div>
            </div>
          </div>
        </template>

        <div v-else class="vp-legacy-narration">
          <p class="vp-legacy-narration-text">{{ s.sceneEdit.narration || '暂无文案' }}</p>
        </div>
      </div>

      <!-- 吸底固定微调操作区 -->
      <div class="vp-tweak-footer">
        <template v-if="s.activeScene?.codeContent">
          <div v-if="s.selectedCueItems.length" class="vp-selected-chips-bar">
            <span class="vp-chips-label">已选 {{ s.selectedCueItems.length }} 段</span>
            <div class="vp-chips-list">
              <span v-for="item in s.selectedCueItems" :key="item.idx" class="vp-range-chip">
                <span>{{ item.displayRange }}</span>
                <button
                  type="button"
                  class="vp-chip-x"
                  :aria-label="'取消选中 ' + item.displayRange"
                  @click="s.removeSelectedCue(item.idx)"
                >
                  ×
                </button>
              </span>
            </div>
            <button type="button" class="vp-chips-clear" @click="s.clearSelectedCues">清空</button>
          </div>

          <n-input
            v-model:value="s.rewriteInstruction"
            type="textarea"
            :autosize="{ minRows: 2, maxRows: 3 }"
            size="small"
            :disabled="s.busy"
            :placeholder="s.commonInstructionPlaceholder"
          />

          <div
            v-if="s.activeScene?.sceneOrder === 1 && !s.selectedVlmKey"
            class="vp-tweak-hint"
            style="font-size:11.5px;line-height:1.45;padding:4px 2px;"
          >
            提示：首段出片后可点左侧「AI 看图精修」按需选用看图模型精修细节，后续段落会自动继承首段锚点，最省额度。
          </div>

          <div class="vp-scene-edit-actions">
            <n-button
              id="video-partial-edit-scene-btn"
              type="primary"
              size="small"
              block
              :loading="s.busyAction === 'scene_code'"
              :disabled="s.busy || !s.canSubmitPartialEdit"
              @click="s.runRegenerateSceneCode(true)"
            >
              {{
                s.selectedCueItems.length
                  ? `局部微调并预览（已选 ${s.selectedCueItems.length} 段）`
                  : '局部微调并预览'
              }}
            </n-button>
            <div class="vp-scene-edit-sub-row">
              <n-button
                id="video-regen-scene-btn"
                size="small"
                secondary
                style="flex: 1;"
                :loading="s.busyAction === 'scene_code'"
                :disabled="s.busy"
                @click="s.runRegenerateSceneCode(false)"
              >
                整段重新生成
              </n-button>
              <n-button
                v-if="s.activeScene?.codeHistory?.length"
                id="video-rollback-scene-btn"
                size="small"
                tertiary
                :loading="s.busyAction === 'rollback'"
                :disabled="s.busy"
                @click="s.runRollbackSceneCode(0)"
              >
                撤销 ({{ s.activeScene.codeHistory.length }})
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
          :loading="s.busyAction === 'scene_code'"
          :disabled="s.busy"
          @click="s.runRegenerateSceneCode(false)"
        >
          生成本段并预览
        </n-button>
      </div>
    </div>

    <!-- 右栏 Tab 2：文字与布局（0 额度无代码直改） -->
    <VideoDirectTweakTab v-else-if="s.activeScene && s.inspectorTab === 'direct'" :s="s" />

    <!-- 右栏 Tab 3：分镜剧本 -->
    <div v-else-if="s.activeScene && s.inspectorTab === 'script'" class="vp-inspector">
      <div class="vp-field">
        <label>段落标题</label>
        <n-input v-model:value="s.sceneEdit.keyword" size="small" :maxlength="64" />
      </div>

      <div class="vp-field">
        <label>本段镜头配方</label>
        <n-select
          id="video-scene-recipe-select"
          v-model:value="s.sceneEdit.drawMode"
          size="small"
          :options="s.segmentVisualModeOptions"
          :disabled="s.busy"
          :menu-props="{ onWheel: containDropdownWheel }"
        />
      </div>

      <div class="vp-field">
        <label>统一舞台与画面意图</label>
        <n-input v-model:value="s.sceneEdit.visualIntent" type="textarea" :autosize="{ minRows: 2, maxRows: 4 }" size="small" />
      </div>

      <div v-if="s.sceneEdit.subtitles.length" class="vp-sub-list">
        <label>逐句字幕文案 ({{ s.sceneEdit.subtitles.length }} 句)</label>
        <div v-for="(sub, sidx) in s.sceneEdit.subtitles" :key="sidx" class="vp-sub-row">
          <div class="vp-sub-meta">
            <span class="vp-sub-time">{{ s.formatCueRange(sub) }}</span>
            <span class="vp-mini-tag" :class="{ 'vp-tag-blank': sub.drawMode === 'blank' || sub.mode === 'center_blank' }">
              {{ s.formatDrawMode(sub) }}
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
        <n-input v-model:value="s.sceneEdit.narration" type="textarea" :autosize="{ minRows: 3, maxRows: 5 }" size="small" />
      </div>

      <n-button size="small" type="primary" secondary block :loading="s.busyAction === 'save_scene'" :disabled="s.busy" @click="s.saveActiveScene">
        保存分镜修改
      </n-button>
      <div
        v-if="s.activeScene?.status === 'DRAFT' && s.activeScene?.codeContent"
        id="video-scene-draft-redraw-bar"
        class="vp-qc-warn-box"
        style="margin-top: 8px; display: flex; align-items: center; justify-content: space-between; gap: 8px;"
      >
        <span>剧本已改动，当前预览为旧版</span>
        <n-button
          id="video-redraw-draft-scene-btn"
          size="tiny"
          type="primary"
          :loading="s.busyAction === 'scene_code'"
          :disabled="s.busy"
          @click="s.runRegenerateSceneCode(false)"
        >
          立即重画本段
        </n-button>
      </div>
    </div>
  </aside>
</template>

<script setup>
import { NButton, NCheckbox, NInput, NSelect } from 'naive-ui';
import VideoDirectTweakTab from './VideoDirectTweakTab.vue';

defineProps({
  s: { type: Object, required: true },
});

function containDropdownWheel(event) {
  event.stopPropagation();
  const menu = event.currentTarget;
  const scroller = menu?.querySelector?.('.n-scrollbar-container, .v-vl') || menu;
  if (!scroller) return;
  const maxScroll = scroller.scrollHeight - scroller.clientHeight;
  if (maxScroll <= 1) {
    event.preventDefault();
    return;
  }
  const atTop = scroller.scrollTop <= 0 && event.deltaY < 0;
  const atBottom = scroller.scrollTop >= maxScroll - 1 && event.deltaY > 0;
  if (atTop || atBottom) {
    event.preventDefault();
  }
}
</script>
