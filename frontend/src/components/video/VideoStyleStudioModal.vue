<template>
  <!-- 自定义视觉风格工坊：可视化调色与氛围开关（0 Token）+ AI/STYLE.md 文档编译 + 已有风格再编辑 -->
  <n-modal :show="s.styleModalOpen" :mask-closable="true" :close-on-esc="true" @update:show="v => { s.styleModalOpen = v; s.clearErrorState(); }">
    <div id="video-style-modal" class="vp-modal-card vp-style-modal-v2 vp-style-studio-modal" role="dialog" aria-modal="true" aria-labelledby="video-style-modal-title">
      <div class="vp-modal-head">
        <div class="vp-style-head-left">
          <h3 id="video-style-modal-title">
            {{ s.styleVisualForm.editingStyleId ? '编辑自定义风格' : '自定义视觉风格' }}
          </h3>
          <n-button
            v-if="s.styleVisualForm.editingStyleId"
            text
            size="tiny"
            type="primary"
            :disabled="s.busy"
            @click="s.resetVisualStyleForm"
          >
            + 新建空白
          </n-button>
        </div>
        <div class="vp-modal-head-ops">
          <n-button v-if="s.styleModalTab === 'ai'" size="tiny" secondary :disabled="s.busy" @click="s.triggerStyleFileUpload">导入文档</n-button>
          <button type="button" class="vp-icon-close" aria-label="关闭自定义风格弹窗" @click="s.styleModalOpen = false; s.clearErrorState()">×</button>
        </div>
      </div>

      <div v-if="s.errorMsg" class="vp-modal-inline-error" role="alert">
        <span>{{ s.errorMsg }}</span>
        <button type="button" class="vp-icon-close" aria-label="关闭错误提示" @click="s.clearErrorState">×</button>
      </div>

      <div class="vp-modal-body">
        <!-- 双模式切换 -->
        <div class="vss-mode-tabs" role="tablist" aria-label="自定义风格方式">
          <button
            type="button"
            role="tab"
            class="vss-mode-tab"
            :class="{ active: s.styleModalTab === 'visual' }"
            :aria-selected="s.styleModalTab === 'visual'"
            @click="s.styleModalTab = 'visual'"
          >
            可视化色板（0 Token）
          </button>
          <button
            type="button"
            role="tab"
            class="vss-mode-tab"
            :class="{ active: s.styleModalTab === 'ai' }"
            :aria-selected="s.styleModalTab === 'ai'"
            @click="s.styleModalTab = 'ai'"
          >
            AI / STYLE.md 文档编译
          </button>
        </div>

        <!-- 模式 A：可视化调色 + 氛围纹理开关 -->
        <div v-if="s.styleModalTab === 'visual'" class="vss-visual-pane">
          <div class="vss-top-row">
            <div class="vp-field">
              <label>风格名称</label>
              <n-input v-model:value="s.styleVisualForm.name" size="small" maxlength="40" placeholder="如：深夜暖金、墨绿黑板" />
            </div>
            <div class="vp-field">
              <label>基于内置风格复制（可选）</label>
              <n-select
                :value="s.styleVisualForm.baseStyleId || null"
                size="small"
                clearable
                :options="builtinBaseOptions"
                placeholder="选一套当底板一键载入"
                :disabled="s.busy"
                @update:value="s.applyBaseStylePreset"
              />
            </div>
          </div>

          <!-- 实时画布微缩预览 -->
          <div class="vss-preview-stage" :style="previewBgStyle">
            <div v-if="s.styleVisualForm.atmosphere.paperFiber" class="vss-atmo-layer vss-atmo-paper" :class="{ light: isLightTone }" />
            <div v-if="s.styleVisualForm.atmosphere.halftone" class="vss-atmo-layer vss-atmo-halftone" :class="{ light: isLightTone }" />
            <div v-if="s.styleVisualForm.atmosphere.glow" class="vss-atmo-layer vss-atmo-glow" :style="previewGlowStyle" />
            <div v-if="s.styleVisualForm.atmosphere.scanlines" class="vss-atmo-layer vss-atmo-scanlines" />
            <div v-if="s.styleVisualForm.atmosphere.filmGrain" class="vss-atmo-layer vss-atmo-grain" />
            <div v-if="s.styleVisualForm.atmosphere.vignette" class="vss-atmo-layer vss-atmo-vignette" :class="{ light: isLightTone }" />

            <div class="vss-preview-content" :class="{ serif: s.styleVisualForm.fontTone === 'serif' }">
              <span class="vss-preview-kicker" :style="{ color: s.styleVisualForm.accent }">ORDO CINEMA</span>
              <div class="vss-preview-title" :style="{ color: s.styleVisualForm.textPrimary }">
                {{ s.styleVisualForm.name.trim() || '画面氛围与排印预览' }}
              </div>
              <div class="vss-preview-sub" :style="{ color: s.styleVisualForm.textSecondary }">
                配色、字体与氛围纹理均 0 Token 实时生效
              </div>
            </div>
            <div class="vss-preview-caption" :style="previewCaptionStyle">
              电影字幕随主题色自动适配
            </div>
          </div>

          <!-- 4 色板 + 字体/明暗 -->
          <div class="vss-color-grid">
            <label class="vss-color-chip">
              <span class="vss-color-label">背景主色</span>
              <span class="vss-color-input-wrap">
                <input v-model="s.styleVisualForm.bg0" type="color" class="vss-color-input" @input="onBgColorPicked" />
                <span class="vss-color-hex">{{ s.styleVisualForm.bg0 }}</span>
              </span>
            </label>
            <label class="vss-color-chip">
              <span class="vss-color-label">背景渐变</span>
              <span class="vss-color-input-wrap">
                <input v-model="s.styleVisualForm.bg1" type="color" class="vss-color-input" />
                <span class="vss-color-hex">{{ s.styleVisualForm.bg1 }}</span>
              </span>
            </label>
            <label class="vss-color-chip">
              <span class="vss-color-label">主文字色</span>
              <span class="vss-color-input-wrap">
                <input v-model="s.styleVisualForm.textPrimary" type="color" class="vss-color-input" />
                <span class="vss-color-hex">{{ s.styleVisualForm.textPrimary }}</span>
              </span>
            </label>
            <label class="vss-color-chip">
              <span class="vss-color-label">主题强调色</span>
              <span class="vss-color-input-wrap">
                <input v-model="s.styleVisualForm.accent" type="color" class="vss-color-input" />
                <span class="vss-color-hex">{{ s.styleVisualForm.accent }}</span>
              </span>
            </label>
          </div>

          <div class="vss-meta-row">
            <div class="vss-seg-group">
              <span class="vss-mini-label">字体气质</span>
              <div class="vss-pills">
                <button type="button" class="vss-pill" :class="{ active: s.styleVisualForm.fontTone === 'sans' }" @click="s.styleVisualForm.fontTone = 'sans'">现代黑体</button>
                <button type="button" class="vss-pill" :class="{ active: s.styleVisualForm.fontTone === 'serif' }" @click="s.styleVisualForm.fontTone = 'serif'">电影宋体</button>
              </div>
            </div>
            <div class="vss-seg-group">
              <span class="vss-mini-label">画面明暗</span>
              <div class="vss-pills">
                <button type="button" class="vss-pill" :class="{ active: s.styleVisualForm.tone === 'dark' }" @click="onSwitchTone('dark')">深色幕</button>
                <button type="button" class="vss-pill" :class="{ active: s.styleVisualForm.tone === 'light' }" @click="onSwitchTone('light')">浅色纸</button>
              </div>
            </div>
          </div>

          <div class="vp-field">
            <label>氛围纹理开关（本地 0 Token 渲染）</label>
            <div class="vss-atmo-chips">
              <button
                v-for="item in ATMO_OPTIONS"
                :key="item.key"
                type="button"
                class="vss-atmo-chip"
                :class="{ active: s.styleVisualForm.atmosphere[item.key] }"
                @click="s.styleVisualForm.atmosphere[item.key] = !s.styleVisualForm.atmosphere[item.key]"
              >
                {{ item.label }}
              </button>
            </div>
          </div>

          <div class="vp-btn-row">
            <n-button
              id="video-save-visual-style-btn"
              type="primary"
              size="small"
              :loading="s.busyAction === 'compile_style'"
              :disabled="s.busy"
              @click="s.runSaveVisualStyle"
            >
              {{ s.styleVisualForm.editingStyleId ? '保存修改' : '保存风格' }}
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
              立即选用
            </n-button>
          </div>
        </div>

        <!-- 模式 B：原有 AI 一句话 / 导入 STYLE.md 文档编译 -->
        <div v-else class="vss-ai-pane">
          <div class="vp-field">
            <label>风格名称</label>
            <n-input v-model:value="s.styleImportForm.name" size="small" maxlength="40" placeholder="如：任天堂清新红白风" />
          </div>
          <div class="vp-field">
            <label>画风描述或 STYLE.md 规范</label>
            <n-input
              v-model:value="s.styleImportForm.rawInput"
              type="textarea"
              :autosize="{ minRows: 4, maxRows: 8 }"
              maxlength="12000"
              placeholder="用一句话描述配色、字体或氛围（也可点右上角导入 GitHub 上的 STYLE.md 文档）"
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
              AI 编译风格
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
              立即选用
            </n-button>
          </div>

          <div v-if="s.importedAdaptNotes.length" class="vp-adapt-box">
            <div v-for="(note, i) in s.importedAdaptNotes" :key="i">• {{ note }}</div>
          </div>

          <div v-if="s.importedStyle" class="vp-field">
            <div class="vp-field-head">
              <label>编译规范 Markdown（可手动微调）</label>
              <n-button text size="tiny" type="primary" :disabled="s.busy" @click="s.saveEditedStyle">保存微调</n-button>
            </div>
            <n-input v-model:value="s.importedStyle.compiledStyleMarkdown" type="textarea" :autosize="{ minRows: 4, maxRows: 7 }" size="small" />
          </div>
        </div>

        <!-- 5 秒试妆结果 -->
        <div v-if="s.stylePreviewResult.previewClipUrl || s.stylePreviewResult.previewFrameUrl" class="vp-tryon-preview">
          <img v-if="s.stylePreviewResult.previewFrameUrl" :src="s.stylePreviewResult.previewFrameUrl" alt="试妆静帧" class="vp-tryon-img" />
          <video v-if="s.stylePreviewResult.previewClipUrl" :src="s.stylePreviewResult.previewClipUrl" controls playsinline class="vp-tryon-video" />
        </div>

        <!-- 已保存自定义风格管理列表（支持编辑 / 选用 / 删除） -->
        <div v-if="s.customStyles.length" class="vp-custom-style-list">
          <label>已保存的自定义风格（{{ s.customStyles.length }} 套）</label>
          <div v-for="st in s.customStyles" :key="st.id" class="vp-custom-style-item">
            <span class="vss-saved-name">
              <span class="vrs-swatch" :style="s.getStyleSwatchBg(st)" aria-hidden="true">
                <span class="vrs-swatch-accent-dot" :style="s.getStyleSwatchAccent(st)" />
              </span>
              <span>{{ st.name }}</span>
            </span>
            <div class="vp-field-ops">
              <n-button text size="tiny" :disabled="s.busy" @click="s.startEditCustomStyle(st)">编辑</n-button>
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
import { computed } from 'vue';
import { NButton, NInput, NModal, NSelect } from 'naive-ui';

const props = defineProps({
  s: { type: Object, required: true },
});

const ATMO_OPTIONS = [
  { key: 'vignette', label: '电影暗角' },
  { key: 'glow', label: '径向微光' },
  { key: 'filmGrain', label: '胶片颗粒' },
  { key: 'scanlines', label: 'CRT 扫描线' },
  { key: 'halftone', label: '印刷点阵' },
  { key: 'paperFiber', label: '宣纸纤维' },
];

const builtinBaseOptions = computed(() =>
  (props.s.styles || [])
    .filter((st) => st.userId == null)
    .map((st) => ({ label: st.name, value: st.id })),
);

const isLightTone = computed(() => props.s.styleVisualForm.tone === 'light');

const previewBgStyle = computed(() => ({
  background: `linear-gradient(135deg, ${props.s.styleVisualForm.bg0} 0%, ${props.s.styleVisualForm.bg1} 100%)`,
}));

const previewGlowStyle = computed(() => ({
  background: `radial-gradient(circle at 50% 42%, ${props.s.styleVisualForm.accent} 0%, transparent 65%)`,
}));

const previewCaptionStyle = computed(() => ({
  color: props.s.styleVisualForm.textPrimary,
  borderColor: props.s.styleVisualForm.accent,
}));

function hexLuminance(hex) {
  const s = String(hex || '').replace('#', '');
  if (s.length !== 6) return 0.1;
  const r = parseInt(s.slice(0, 2), 16) / 255;
  const g = parseInt(s.slice(2, 4), 16) / 255;
  const b = parseInt(s.slice(4, 6), 16) / 255;
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function onBgColorPicked() {
  const lum = hexLuminance(props.s.styleVisualForm.bg0);
  const nextTone = lum > 0.52 ? 'light' : 'dark';
  if (nextTone !== props.s.styleVisualForm.tone) {
    onSwitchTone(nextTone, false);
  }
}

function onSwitchTone(tone, adjustBg = true) {
  props.s.styleVisualForm.tone = tone;
  if (tone === 'light') {
    if (adjustBg && hexLuminance(props.s.styleVisualForm.bg0) < 0.5) {
      props.s.styleVisualForm.bg0 = '#F8F4EC';
      props.s.styleVisualForm.bg1 = '#EFE7D8';
    }
    props.s.styleVisualForm.textPrimary = '#1C1917';
    props.s.styleVisualForm.textSecondary = '#57534E';
  } else {
    if (adjustBg && hexLuminance(props.s.styleVisualForm.bg0) > 0.5) {
      props.s.styleVisualForm.bg0 = '#0B1221';
      props.s.styleVisualForm.bg1 = '#162238';
    }
    props.s.styleVisualForm.textPrimary = '#F4F1EA';
    props.s.styleVisualForm.textSecondary = '#94A3B8';
  }
}
</script>
