<template>
  <div class="vp-concepts-panel ios-card">
    <div class="vp-concepts-head">
      <div>
        <div class="vp-create-title-row">
          <h2 class="vp-create-title">{{ s.activeProject.title || s.activeProject.topic }}</h2>
          <span v-if="s.conceptsDurationEstimateText" id="video-concepts-duration-est" class="vp-concepts-lock-pill">
            {{ s.conceptsDurationEstimateText }}
          </span>
        </div>
        <p v-if="s.conceptsMeta.oneLineThesis" class="vp-thesis-line">{{ s.conceptsMeta.oneLineThesis }}</p>
        <div
          v-if="s.activeProject?.knowledgeMode === 'KB' && (s.kbCitations.length || s.kbEvidenceGrade === 'weak')"
          id="video-concepts-kb-bar"
          class="vp-kb-evidence-strip"
        >
          <span
            v-if="s.kbEvidenceGrade === 'weak'"
            class="vp-kb-grade-pill weak"
            :title="s.kbEvidenceWarnings[0] || '知识库仅弱命中相关片段，部分细节将结合通用知识补充'"
          >
            知识库仅弱命中 · 部分内容结合通用知识补充
          </span>
          <template v-if="s.kbCitations.length">
            <span class="vp-kb-cite-label">引用自：</span>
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
      </div>
      <div class="vp-concepts-actions">
        <n-select
          id="video-concepts-duration-select"
          v-model:value="s.conceptsTargetDurationSec"
          size="small"
          style="width: 112px;"
          :options="s.targetDurationOptions"
          :disabled="s.busy"
        />
        <n-select
          id="video-concepts-style-select"
          :value="s.activeProject.styleId || ''"
          size="small"
          style="width: 176px;"
          :options="s.styleSelectOptions"
          :disabled="s.busy"
          @update:value="s.runSwitchProjectStyle"
        />
        <n-button
          id="video-regen-concepts-btn"
          size="small"
          :type="s.conceptsDurationChanged ? 'warning' : 'default'"
          secondary
          :loading="s.busyAction === 'concepts'"
          :disabled="s.busy"
          @click="s.runGenerateConcepts"
        >
          重新规划
        </n-button>
        <n-button size="small" secondary :loading="s.busyAction === 'save_concepts'" :disabled="s.busy" @click="s.runSaveConcepts">
          保存修改
        </n-button>
        <n-button
          id="video-confirm-concepts-btn"
          size="small"
          type="primary"
          :loading="s.busyAction === 'storyboard'"
          :disabled="s.busy"
          @click="s.confirmConceptsAndStoryboard"
        >
          生成分镜 →
        </n-button>
      </div>
    </div>

    <div v-if="s.conceptsDurationChanged" id="video-concepts-duration-hint" class="vp-qc-warn-box" style="margin-bottom: 10px;">
      目标时长已调整，点击「重新规划」按新时长重拆段落；直接点「生成分镜 →」会沿用当前 {{ s.conceptMetaphorsDraft.length }} 张段落卡片。
    </div>

    <div class="vp-concepts-regen-bar">
      <n-input
        id="video-concepts-direction-input"
        v-model:value="s.conceptsDirectionHint"
        size="small"
        clearable
        :disabled="s.busy"
        placeholder="输入想调整的方向或切角（选填）"
        @keyup.enter="s.runGenerateConcepts"
      />
      <span v-if="s.lockedConceptCount > 0" class="vp-concepts-lock-pill">
        已锁定 {{ s.lockedConceptCount }} 项
      </span>
    </div>

    <div v-if="s.conceptHistoryList.length > 0" id="video-concepts-history-bar" class="vp-concepts-history-bar">
      <span class="vp-concepts-history-label">历史方案</span>
      <span class="vp-concepts-ver-pill active">v{{ s.currentConceptVersion }}</span>
      <button
        v-for="(hist, hIdx) in s.conceptHistoryList"
        :key="`${hist.version}-${hIdx}`"
        type="button"
        class="vp-concepts-ver-pill"
        :disabled="s.busy"
        @click="s.restoreConceptHistory(hIdx)"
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
        <n-input v-model:value="s.conceptsVisualBible" type="textarea" :autosize="{ minRows: 2, maxRows: 4 }" size="small" />
      </div>
      <div v-if="s.conceptsMeta.ahaMoment" class="vp-aha-box">
        <strong>核心反转：</strong>{{ s.conceptsMeta.ahaMoment }}
      </div>
    </div>

    <div class="vp-metaphor-grid">
      <article
        v-for="(item, idx) in s.conceptMetaphorsDraft"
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
              :disabled="s.busy"
              @click="item.locked = !item.locked"
            >
              {{ item.locked ? '已锁定' : '锁定' }}
            </button>
            <n-button text size="tiny" type="error" :disabled="s.busy || s.conceptMetaphorsDraft.length <= 1" @click="s.removeMetaphor(idx)">删除</n-button>
          </div>
        </div>
        <div class="vp-field">
          <label>本段论点</label>
          <n-input v-model:value="item.concept" size="small" placeholder="本段核心观点" />
        </div>
        <div class="vp-field">
          <label>镜头配方</label>
          <n-select
            v-model:value="item.visualMode"
            size="small"
            :options="s.segmentVisualModeOptions"
            :disabled="s.busy"
          />
        </div>
        <div class="vp-field">
          <label>视觉演法</label>
          <n-input
            v-model:value="item.everydayMetaphor"
            type="textarea"
            :autosize="{ minRows: 2, maxRows: 4 }"
            size="small"
            placeholder="如：俯视公路车流刹车波 / 白板逐笔草图 / 全屏巨型大字"
          />
        </div>
        <div class="vp-field">
          <label>核心内容</label>
          <n-input
            v-model:value="item.visualAnchor"
            type="textarea"
            :autosize="{ minRows: 2, maxRows: 4 }"
            size="small"
            placeholder="要上屏的数字、步骤或对比项"
          />
        </div>
        <div class="vp-field">
          <label>亮点 / 反转</label>
          <n-input v-model:value="item.whyItClicks" type="textarea" :autosize="{ minRows: 2, maxRows: 3 }" size="small" />
        </div>
      </article>
      <button v-if="s.conceptMetaphorsDraft.length < 10" type="button" class="vp-metaphor-add" :disabled="s.busy" @click="s.addMetaphor">+ 添加段落</button>
    </div>
  </div>
</template>

<script setup>
import { NButton, NInput, NSelect } from 'naive-ui';

defineProps({
  s: { type: Object, required: true },
});
</script>
