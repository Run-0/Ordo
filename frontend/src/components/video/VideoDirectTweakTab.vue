<template>
  <div id="video-direct-tweak-pane" class="vp-tweak-pane">
    <div class="vp-tweak-scroll">
      <!-- 1. 一键查找替换（同时覆盖画面文字与动态脚本数字） -->
      <div class="vp-direct-card">
        <div class="vp-direct-card-head">
          <strong>一键查找替换</strong>
          <span v-if="s.directFindText" class="vp-direct-match-pill" :class="{ zero: s.directFindMatchCount === 0 }">
            {{ s.directFindMatchCount > 0 ? `找到 ${s.directFindMatchCount} 处` : '未找到匹配' }}
          </span>
        </div>
        <div class="vp-direct-find-row">
          <n-input
            id="video-direct-find-input"
            v-model:value="s.directFindText"
            size="small"
            clearable
            :disabled="s.busy"
            placeholder="原文字或数字（如 8080%）"
          />
          <span class="vp-direct-arrow" aria-hidden="true">→</span>
          <n-input
            id="video-direct-replace-input"
            v-model:value="s.directReplaceText"
            size="small"
            clearable
            :disabled="s.busy"
            placeholder="改成（如 80%）"
          />
        </div>
      </div>

      <!-- 2. 画面可见文字列表（按分句分组，随播放高亮） -->
      <div class="vp-direct-card">
        <div class="vp-direct-card-head">
          <strong>画面文字直改</strong>
          <span class="vp-tweak-hint">改完点下方重渲染，不消耗模型额度</span>
        </div>

        <template v-if="s.directTextGroups.length">
          <div class="vp-direct-groups">
            <div
              v-for="grp in s.directTextGroups"
              :key="grp.key"
              class="vp-direct-group"
              :class="{ playing: grp.cueIndex >= 0 && s.activePlayingCueIndex === grp.cueIndex }"
            >
              <div class="vp-direct-group-head">
                <span class="vp-direct-group-title">{{ grp.label }}</span>
                <button
                  v-if="grp.sub"
                  type="button"
                  class="vp-cue-time-btn"
                  :title="'跳转到 ' + Number(grp.sub.startSec || 0).toFixed(1) + 's 核对'"
                  @click="s.seekToCue(grp.sub)"
                >
                  ▶ {{ s.formatCueRange(grp.sub) }}
                </button>
              </div>
              <div class="vp-direct-entry-list">
                <div
                  v-for="entry in grp.items"
                  :key="entry.id"
                  class="vp-direct-entry-row"
                  :class="{ dirty: entry.editedText !== entry.originalText }"
                >
                  <n-input
                    v-model:value="entry.editedText"
                    size="small"
                    :type="entry.originalText.length > 26 ? 'textarea' : 'text'"
                    :autosize="entry.originalText.length > 26 ? { minRows: 1, maxRows: 3 } : undefined"
                    :disabled="s.busy"
                    :placeholder="entry.originalText"
                  />
                  <button
                    v-if="entry.editedText !== entry.originalText"
                    type="button"
                    class="vp-direct-undo-mini"
                    title="恢复原文字"
                    @click="entry.editedText = entry.originalText"
                  >
                    还原
                  </button>
                </div>
              </div>
            </div>
          </div>
        </template>
        <div v-else class="vp-direct-empty">
          本段画面文字由动态脚本实时绘制，可直接用上方「一键查找替换」修改数字或文案。
        </div>
      </div>

      <!-- 2.5 分句运镜与切幕（物理弹簧解耦层，零模型重渲不改 HTML） -->
      <div v-if="s.directCameraDraft.length" class="vp-direct-card">
        <div class="vp-direct-card-head">
          <strong>分句运镜与切幕</strong>
          <n-button
            v-if="s.hasAnyCustomCamera"
            text
            size="tiny"
            type="primary"
            :disabled="s.busy"
            @click="s.resetDirectCameraDraft"
          >
            恢复智能默认
          </n-button>
          <span v-else class="vp-tweak-hint">零模型解耦 · 不改画面代码</span>
        </div>

        <div class="vp-direct-groups">
          <div
            v-for="item in s.directCameraDraft"
            :key="item.cueIndex"
            class="vp-direct-group"
            :class="{ playing: s.activePlayingCueIndex === item.cueIndex }"
          >
            <div class="vp-direct-group-head">
              <span class="vp-direct-group-title" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:175px;">
                第 {{ item.cueIndex + 1 }} 句 · {{ item.text || '空档' }}
              </span>
              <button
                type="button"
                class="vp-cue-time-btn"
                :title="'跳转到 ' + Number(item.sub?.startSec || 0).toFixed(1) + 's 核对'"
                @click="s.seekToCue(item.sub)"
              >
                ▶ {{ s.formatCueRange(item.sub) }}
              </button>
            </div>
            <div style="display:grid;grid-template-columns:1fr 1fr;gap:6px;">
              <n-select
                :value="item.cameraPreset"
                size="tiny"
                :options="s.cameraPresetOptions"
                :disabled="s.busy"
                aria-label="运镜预设"
                @update:value="(v) => s.updateDirectCameraField(item.cueIndex, 'cameraPreset', v)"
              />
              <n-select
                :value="item.cueTransition"
                size="tiny"
                :options="s.cueTransitionOptions"
                :disabled="s.busy"
                aria-label="切幕过渡"
                @update:value="(v) => s.updateDirectCameraField(item.cueIndex, 'cueTransition', v)"
              />
            </div>
          </div>
        </div>
      </div>

      <!-- 3. 布局微调（3 项无代码滑块） -->
      <div class="vp-direct-card">
        <div class="vp-direct-card-head">
          <strong>布局微调</strong>
          <n-button
            v-if="s.hasAnyLayoutTweak"
            text
            size="tiny"
            type="primary"
            :disabled="s.busy"
            @click="s.resetDirectLayoutCurrentScope"
          >
            恢复默认
          </n-button>
        </div>

        <div v-if="s.directLayoutScopeOptions.length > 1" class="vp-direct-scope-row">
          <span class="vp-direct-slider-label">作用范围</span>
          <n-select
            id="video-direct-layout-scope"
            v-model:value="s.directLayoutScope"
            size="tiny"
            style="flex: 1;"
            :options="s.directLayoutScopeOptions"
            :disabled="s.busy"
          />
        </div>

        <div class="vp-direct-slider-row">
          <div class="vp-direct-slider-meta">
            <span>画面缩放</span>
            <span class="vp-direct-slider-val">{{ Math.round((s.directActiveLayout.scale || 1) * 100) }}%</span>
          </div>
          <n-slider
            :value="Math.round((s.directActiveLayout.scale || 1) * 100)"
            :min="80"
            :max="120"
            :step="2"
            :disabled="s.busy"
            @update:value="(v) => s.updateDirectLayoutField('scale', Number(v) / 100)"
          />
        </div>

        <div class="vp-direct-slider-row">
          <div class="vp-direct-slider-meta">
            <span>上下微移</span>
            <span class="vp-direct-slider-val">
              {{
                s.directActiveLayout.offsetY === 0
                  ? '默认 0px'
                  : (s.directActiveLayout.offsetY < 0
                    ? `上移 ${Math.abs(s.directActiveLayout.offsetY)}px`
                    : `下移 ${s.directActiveLayout.offsetY}px`)
              }}
            </span>
          </div>
          <n-slider
            :value="s.directActiveLayout.offsetY"
            :min="-120"
            :max="120"
            :step="4"
            :disabled="s.busy"
            @update:value="(v) => s.updateDirectLayoutField('offsetY', Number(v))"
          />
        </div>

        <div class="vp-direct-slider-row">
          <div class="vp-direct-slider-meta">
            <span>左右微移</span>
            <span class="vp-direct-slider-val">
              {{
                s.directActiveLayout.offsetX === 0
                  ? '默认 0px'
                  : (s.directActiveLayout.offsetX < 0
                    ? `左移 ${Math.abs(s.directActiveLayout.offsetX)}px`
                    : `右移 ${s.directActiveLayout.offsetX}px`)
              }}
            </span>
          </div>
          <n-slider
            :value="s.directActiveLayout.offsetX"
            :min="-120"
            :max="120"
            :step="4"
            :disabled="s.busy"
            @update:value="(v) => s.updateDirectLayoutField('offsetX', Number(v))"
          />
        </div>
      </div>
    </div>

    <!-- 吸底零模型重渲染操作区 -->
    <div class="vp-tweak-footer">
      <div class="vp-scene-edit-actions">
        <n-button
          id="video-direct-tweak-apply-btn"
          type="primary"
          size="small"
          block
          :loading="s.busyAction === 'direct_tweak'"
          :disabled="s.busy || !s.hasDirectTweakChanges"
          @click="s.runDirectTweakScene"
        >
          应用并本地重渲染（不耗模型）
        </n-button>
        <div class="vp-scene-edit-sub-row">
          <n-button
            size="small"
            secondary
            style="flex: 1;"
            :disabled="s.busy || !s.hasDirectTweakChanges"
            @click="s.resetDirectTweakDraft"
          >
            重置未保存修改
          </n-button>
          <n-button
            v-if="s.activeScene?.codeHistory?.length"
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
    </div>
  </div>
</template>

<script setup>
import { NButton, NInput, NSelect, NSlider } from 'naive-ui';

defineProps({
  s: { type: Object, required: true },
});
</script>
