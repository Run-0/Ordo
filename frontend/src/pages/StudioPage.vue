<template>
  <section id="page-studio" class="page-shell page-shell--wide" aria-labelledby="studio-title">
    <div class="ios-header-row">
      <div class="ios-segmented" role="tablist">
        <button
          type="button"
          class="ios-seg-btn"
          :class="{ active: wb.studioTab.value === 'write' }"
          data-studio-tab="write"
          :disabled="wb.busy.value"
          @click="wb.studioTab.value = 'write'"
        >
          {{ wb.l('编辑正文', 'Write & Edit') }}
        </button>
        <button
          v-if="!isPublished"
          type="button"
          class="ios-seg-btn"
          :class="{ active: wb.studioTab.value === 'check' }"
          data-studio-tab="check"
          :disabled="wb.busy.value"
          @click="wb.studioTab.value = 'check'"
        >
          {{ wb.l('确认并送入待发布', 'Check & Approve') }}
        </button>
      </div>
      <div style="display:flex;align-items:center;gap:10px;">
        <n-button
          v-if="wb.studioTab.value === 'write' && hasCitationAside && asideCollapsed"
          id="expand-citations-btn"
          secondary
          size="small"
          @click="asideCollapsed = false"
        >
          {{ wb.l(`展开引用依据 (${citations.length || retrievedChunks.length})`, `Show Citations (${citations.length || retrievedChunks.length})`) }}
        </n-button>
        <span id="save-indicator" class="muted-label" role="status">{{ saveLabel }}</span>
      </div>
    </div>

    <div class="ios-card">
      <h1 id="studio-title" class="sr-only" tabindex="-1">{{ wb.l('创作空间', 'Writing Studio') }}</h1>

      <div v-show="!item" id="editor-empty" style="padding:36px 16px;text-align:center;">
        <n-empty :description="resumeItem ? wb.l('创作空间已腾空（另有未完成选题可随时继续）', 'Studio cleared (unfinished drafts available)') : wb.l('当前没有正在写作的草稿', 'No active draft selected')">
          <template #extra>
            <div style="display:flex;justify-content:center;gap:8px;flex-wrap:wrap;">
              <n-button v-if="resumeItem" id="resume-draft-btn" size="small" type="primary" secondary @click="wb.openItem(resumeItem.id)">
                {{ wb.l(`继续写「${shortTitle(resumeItem.title)}」`, `Resume "${shortTitle(resumeItem.title)}"`) }}
              </n-button>
              <n-button size="small" secondary @click="wb.navigate('planning')">{{ wb.l('去挑选选题', 'Pick a Topic') }}</n-button>
              <n-button v-if="approvedCount > 0" id="empty-go-publish-btn" size="small" quaternary @click="wb.navigate('publish')">
                {{ wb.l(`查看待发布队列 (${approvedCount})`, `Ready Queue (${approvedCount})`) }}
              </n-button>
            </div>
          </template>
        </n-empty>
      </div>

      <div v-show="Boolean(item)" id="editor-content" style="display:flex;flex-direction:column;gap:16px;">
        <div v-if="isPublished" id="studio-readonly-banner" class="ios-inset-panel" style="flex-direction:row;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;">
          <span>{{ item?.externalRecord ? '外部平台发布记录（由小红书数据表导入，仅作复盘归档）' : '正在查看已发布内容（只读历史记录）' }}</span>
          <n-button size="small" secondary @click="wb.navigate('report')">返回数据复盘</n-button>
        </div>

        <div v-if="isApproved" id="studio-approved-banner" class="ios-inset-panel" style="flex-direction:row;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;background:var(--ok-bg);border:1px solid var(--ok-border);">
          <span style="font-size:13px;color:var(--ok-text);">这篇内容已在「待发布」队列中；修改保存后会退回草稿重新检查。</span>
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
            <n-button id="exit-approved-studio-btn" size="small" secondary :disabled="wb.busy.value" @click="exitApprovedKeepStatus(false)">
              保留待发布并腾空
            </n-button>
            <n-button id="back-to-publish-btn" size="small" type="primary" secondary :disabled="wb.busy.value" @click="exitApprovedKeepStatus(true)">
              回待发布页
            </n-button>
          </div>
        </div>

        <!-- 页签 1：编辑正文 -->
        <div v-show="wb.studioTab.value === 'write'" id="studio-tab-write" class="studio-write-grid" :class="{ 'has-aside': hasCitationAside && !asideCollapsed }">
          <form id="editor-form" class="editor-canvas" :class="{ 'is-streaming': isStreamingDraft }" @submit.prevent="saveManualDraft">
            <label class="sr-only" for="editor-title">内容标题</label>
            <textarea
              id="editor-title"
              ref="editorTitleRef"
              v-model="wb.editorTitle.value"
              name="title"
              class="editor-title-input"
              rows="1"
              required
              maxlength="200"
              :placeholder="wb.l('输入文章标题', 'Enter article title')"
              :readonly="isPublished || isStreamingDraft"
              :disabled="wb.busy.value"
              @keydown.enter.prevent="saveManualDraft"
              @input="syncEditorTitleHeight"
            />

            <div v-if="!isPublished" id="studio-bound-sources-bar" class="studio-bound-sources-bar">
              <span class="studio-bound-label">{{ wb.l('参考资料', 'Sources') }}</span>
              <n-select
                ref="boundSourcesSelectRef"
                id="studio-sources-select"
                class="studio-sources-select"
                size="small"
                multiple
                filterable
                clearable
                :max-tag-count="3"
                :value="boundSourceIds"
                :options="sourceSelectOptions"
                :placeholder="wb.l('选择或更换参考资料', 'Bind reference sources')"
                :disabled="wb.busy.value || isStreamingDraft || updatingSources"
                @update:value="updateBoundSources"
              />
              <EvidenceBadge
                v-if="draftEvidenceGrade"
                :wb="wb"
                :grade="draftEvidenceGrade"
                :groundedness="draftGroundedness"
                size="small"
              />
            </div>

            <label class="sr-only" for="editor-body">{{ wb.l('正文草稿', 'Draft body') }}</label>
            <textarea
              id="editor-body"
              ref="editorBodyRef"
              v-model="wb.editorBody.value"
              name="body"
              class="editor-body-textarea"
              rows="16"
              maxlength="20000"
              :placeholder="item?.externalRecord ? wb.l('该记录由外部数据表导入。', 'Imported from platform metrics file.') : wb.l('在此编写正文，或点击下方「AI 资料起草」…', 'Write your draft here, or click AI Draft below…')"
              :readonly="isPublished || isStreamingDraft"
              :disabled="wb.busy.value"
              @select="captureBodySelection"
              @mouseup="captureBodySelection"
              @keyup="captureBodySelection"
            ></textarea>

            <p v-if="editorError" id="editor-error" class="form-error" role="alert">{{ editorError }}</p>

            <div class="editor-bar">
              <div class="editor-bar-left">
                <template v-if="!isPublished">
                  <n-button id="save-draft" attr-type="submit" type="primary" size="small" :disabled="wb.busy.value || isStreamingDraft || !wb.editorDirty.value">
                    {{ wb.l('保存修改', 'Save') }}
                  </n-button>
                  <ModelSelector id="studio-model-selector" :wb="wb" />
                  <n-button
                    v-if="!hasBody"
                    id="ai-draft"
                    secondary
                    size="small"
                    :loading="isAiDrafting"
                    :disabled="wb.busy.value || wb.aiTask.active || !aiCanClick"
                    @click="() => runAiDraft()"
                  >
                    {{ isAiDrafting ? wb.l(`起草中 (${wb.formatElapsed(wb.aiTask.elapsedSec)})`, `Drafting (${wb.formatElapsed(wb.aiTask.elapsedSec)})`) : wb.l('AI 资料起草', 'AI Draft') }}
                  </n-button>
                  <n-button
                    v-else
                    id="toggle-ai-refine-btn"
                    secondary
                    size="small"
                    :type="refineOpen ? 'primary' : 'default'"
                    :loading="isAiRefining"
                    :disabled="wb.busy.value || (wb.aiTask.active && !isAiRefining)"
                    @click="toggleRefinePanel"
                  >
                    {{ isAiRefining ? wb.l(`微调中 (${wb.formatElapsed(wb.aiTask.elapsedSec)})`, `Refining (${wb.formatElapsed(wb.aiTask.elapsedSec)})`) : wb.l('AI 局部微调', 'AI Refine') }}
                  </n-button>
                  <n-button id="copy-draft-btn" secondary size="small" :disabled="wb.busy.value || isStreamingDraft" @click="copyBody">
                    {{ wb.l('复制正文', 'Copy') }}
                  </n-button>
                </template>
                <template v-else>
                  <n-button id="copy-draft-btn" secondary size="small" :disabled="wb.busy.value" @click="copyBody">
                    {{ wb.l('复制正文', 'Copy') }}
                  </n-button>
                  <n-button id="export-draft" quaternary size="small" :disabled="wb.busy.value || !hasBody" @click="exportTxt">
                    {{ wb.l('导出 TXT', 'Export TXT') }}
                  </n-button>
                  <n-button v-if="itemVersions.length > 0" id="open-versions-btn" quaternary size="small" :disabled="wb.busy.value" @click="versionsModalOpen = true">
                    {{ wb.l(`历史版本 (${itemVersions.length})`, `History (${itemVersions.length})`) }}
                  </n-button>
                </template>
              </div>
              <div class="editor-bar-right">
                <span id="body-count" class="muted-label">{{ bodyLen }} {{ wb.l('字', 'chars') }}</span>
                <n-dropdown
                  v-if="!isPublished"
                  trigger="click"
                  placement="top-end"
                  :options="moreMenuOptions"
                  :disabled="wb.busy.value || isStreamingDraft"
                  @select="handleMoreMenuSelect"
                >
                  <n-button id="studio-more-btn" quaternary size="small" :disabled="wb.busy.value || isStreamingDraft">
                    {{ wb.l('更多 ⋯', 'More ⋯') }}
                  </n-button>
                </n-dropdown>
              </div>
            </div>

            <div v-if="refineSummary" id="ai-refine-summary" class="refine-result-strip" role="status">
              <span class="refine-result-text">{{ refineSummary }}</span>
              <div class="refine-result-actions">
                <n-button
                  v-if="lastRefineVersionId"
                  id="undo-ai-refine-btn"
                  quaternary
                  size="tiny"
                  type="primary"
                  :disabled="wb.busy.value || isStreamingDraft"
                  @click="undoLastRefine"
                >
                  {{ wb.l('撤回', 'Undo') }}
                </n-button>
                <button type="button" class="refine-strip-close" :aria-label="wb.l('关闭提示', 'Dismiss')" @click="dismissRefineSummary">×</button>
              </div>
            </div>

            <div v-if="!isPublished && hasBody && refineOpen" id="ai-refine-panel" class="refine-command-bar">
              <span v-if="selectedRange" id="refine-selection-chip" class="refine-scope-chip" :title="selectedRange.text">
                <span>{{ wb.l(`已选 ${selectedRange.text.length} 字`, `${selectedRange.text.length} chars`) }}</span>
                <button
                  type="button"
                  class="refine-chip-clear"
                  :aria-label="wb.l('取消选中改为微调全文', 'Switch to full draft')"
                  @click="selectedRange = null"
                >×</button>
              </span>
              <input
                id="ai-refine-instruction"
                ref="refineInputRef"
                v-model="refineInstruction"
                type="text"
                class="refine-command-input"
                maxlength="300"
                :placeholder="selectedRange
                  ? wb.l('只改选中段落，如：改得更口语 / 删掉铺垫 / 换个更有吸引力的说法', 'Edit selection, e.g. more conversational or concise')
                  : wb.l('告诉 AI 怎么改（划选正文可只改局部），如：开头换痛点设问 / 精简到200字', 'Tell AI how to edit (highlight text to edit a passage)')"
                :disabled="wb.busy.value || wb.aiTask.active"
                @keydown.enter.prevent="runAiRefine"
                @keydown.esc="refineOpen = false"
              />
              <n-button
                id="run-ai-refine-btn"
                type="primary"
                size="small"
                :loading="isAiRefining"
                :disabled="wb.busy.value || wb.aiTask.active || !aiCanClick || !refineInstruction.trim()"
                @click="runAiRefine"
              >
                {{ selectedRange ? wb.l('改选中段', 'Edit Selection') : wb.l('微调', 'Refine') }}
              </n-button>
            </div>

            <div v-if="!isPublished && !aiCanClick && !(wb.aiTask.active && wb.aiTask.page === 'studio')" id="ai-draft-status-hint" class="ai-status-inline" role="status">
              <span class="muted-label">{{ aiUnavailableReason }}</span>
              <div style="display:flex;align-items:center;gap:6px;flex-shrink:0;">
                <n-button
                  v-if="wb.connectionView.value?.lockInfo?.kind === 'stale' && wb.connectionView.value?.lockInfo?.canClear"
                  id="studio-unlock-stale-btn"
                  quaternary
                  size="tiny"
                  type="warning"
                  :disabled="wb.busy.value"
                  @click="wb.clearStaleLock(editorError)"
                >
                  解除残留锁
                </n-button>
                <n-button
                  id="studio-refresh-ai-status"
                  quaternary
                  size="tiny"
                  :disabled="wb.busy.value || Boolean(wb.aiConnection.loading)"
                  @click="wb.loadConnectionStatus()"
                >
                  刷新状态
                </n-button>
                <n-button
                  id="studio-open-ai-settings"
                  quaternary
                  size="tiny"
                  :disabled="wb.busy.value"
                  @click="wb.openSettings('ai')"
                >
                  AI 设置
                </n-button>
              </div>
            </div>

            <AiThinkingCard
              v-if="wb.aiTask.active && wb.aiTask.page === 'studio' && wb.aiTask.subTask !== 'verify'"
              :label="wb.aiTask.label"
              :steps="wb.aiTask.steps"
              :status-text="streamStatusText"
              :elapsed-sec="wb.aiTask.elapsedSec"
              :cancelling="wb.aiTask.cancelling"
              compact
              @cancel="wb.cancelActiveAiTask()"
            />
          </form>

          <section v-if="hasCitationAside && !asideCollapsed" id="editor-ai" class="ios-inset-panel" :aria-label="wb.l('引用依据摘录', 'Citations')">
            <div class="citation-aside-head">
              <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;min-width:0;">
                <h3 class="citation-aside-title">
                  {{ citations.length ? wb.l(`引用依据摘录 (${citations.length})`, `Citations (${citations.length})`) : wb.l('知识切片参考', 'Matched Knowledge') }}
                </h3>
                <EvidenceBadge
                  v-if="draftEvidenceGrade"
                  :wb="wb"
                  :grade="draftEvidenceGrade"
                  :groundedness="draftGroundedness"
                  source-type="knowledge"
                  show-source-type
                />
              </div>
              <n-button
                id="collapse-citations-btn"
                quaternary
                size="tiny"
                @click="asideCollapsed = true"
              >
                {{ wb.l('收起', 'Hide') }}
              </n-button>
            </div>
            <div v-if="citations.length" class="citation-list">
              <div v-for="(c, idx) in citations" :key="idx" class="citation-card">
                <div class="citation-card-head">
                  <n-tag size="tiny" round type="info" :bordered="false">{{ wb.l(`依据 ${c.ref}`, `Ref ${c.ref}`) }}</n-tag>
                  <strong class="citation-card-title">{{ c.sourceTitle || wb.l('参考资料', 'Source') }}</strong>
                </div>
                <p class="citation-quote">“{{ c.quote }}”</p>
              </div>
            </div>

            <details v-if="retrievedChunks.length" class="citation-chunks-details" :open="!citations.length">
              <summary class="citation-chunks-summary">{{ wb.l(`命中的知识切片（${retrievedChunks.length} 个）`, `Matched chunks (${retrievedChunks.length})`) }}</summary>
              <div class="citation-list" style="margin-top:8px;">
                <div v-for="(chunk, idx) in retrievedChunks" :key="idx" class="citation-card">
                  <div class="citation-card-head">
                    <n-tag size="tiny" round :bordered="false">{{ chunk.evidenceId || `E${idx + 1}` }}</n-tag>
                    <strong class="citation-card-title" style="font-size:12.5px;color:var(--text-secondary);">{{ chunk.sourceTitle }}</strong>
                  </div>
                  <p class="citation-quote">{{ chunk.text }}</p>
                </div>
              </div>
            </details>
          </section>
        </div>

        <!-- 页签 2：确认并送入待发布 -->
        <div v-show="wb.studioTab.value === 'check'" id="studio-tab-check" style="display:flex;flex-direction:column;gap:14px;">
          <div style="display:flex;flex-direction:column;gap:8px;">
            <strong style="font-size:13.5px;color:var(--text-secondary);">关联资料（<span id="reference-count">{{ linkedSources.length }}</span>）</strong>
            <div id="editor-sources" style="display:flex;flex-direction:column;gap:6px;">
              <p v-if="!linkedSources.length" class="muted-label">暂无关联资料，可前往「知识库」补充。</p>
              <div v-for="refEntry in linkedSources" :key="refEntry.id" class="ios-row" style="padding:8px 12px;">
                <div style="display:flex;align-items:center;gap:8px;">
                  <AppIcon name="book" />
                  <a v-if="refEntry.url" :href="refEntry.url" class="muted-link" target="_blank" rel="noopener noreferrer" referrerpolicy="no-referrer">{{ refEntry.title }}</a>
                  <span v-else>{{ refEntry.title }}</span>
                </div>
              </div>
            </div>
          </div>

          <div class="ios-inset-panel" style="gap:10px;padding:12px 14px;">
            <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;">
              <n-button id="review-draft" secondary size="small" :loading="wb.aiTask.active && wb.aiTask.page === 'studio' && wb.aiTask.subTask === 'verify'" :disabled="wb.busy.value || wb.aiTask.active || isPublished || !validText" @click="runReview">
                {{ (wb.aiTask.active && wb.aiTask.page === 'studio' && wb.aiTask.subTask === 'verify')
                  ? wb.l(`核查中 (${wb.formatElapsed(wb.aiTask.elapsedSec)})`, `Checking (${wb.formatElapsed(wb.aiTask.elapsedSec)})`)
                  : wb.l('运行发布前检查', 'Run Pre-Publish Check') }}
              </n-button>
              <label style="display:inline-flex;align-items:center;gap:8px;cursor:pointer;">
                <input
                  id="ai-verify-toggle"
                  v-model="aiVerifyChecked"
                  type="checkbox"
                  class="ios-checkbox"
                  :disabled="wb.busy.value || isPublished || !validText || !aiCanClick"
                />
                <span style="font-size:13px;color:var(--text-secondary);">{{ wb.l('附加 AI 对照资料核查', 'Also run AI fact-check against sources') }}</span>
              </label>
            </div>
          </div>

          <AiThinkingCard
            v-if="wb.aiTask.active && wb.aiTask.page === 'studio' && wb.aiTask.subTask === 'verify'"
            :label="wb.aiTask.label"
            :steps="wb.aiTask.steps"
            :elapsed-sec="wb.aiTask.elapsedSec"
            :cancelling="wb.aiTask.cancelling"
            compact
            @cancel="wb.cancelActiveAiTask()"
          />

          <div id="review-results">
            <p v-if="!item?.review" class="muted-label">点击上方「运行发布前检查」，通过后即可送入待发布。</p>
            <div v-else class="check-list review-compact-wrap">
              <div class="review-summary-bar" :class="reviewBlockers.length ? 'is-blocked' : 'is-passed'">
                <div class="review-summary-main">
                  <span class="review-status-dot" aria-hidden="true"></span>
                  <strong>
                    {{ reviewBlockers.length ? `需先修复 ${reviewBlockers.length} 项必改问题` : '检查已通过，可确认进入待发布' }}
                  </strong>
                  <span v-if="reviewDetails.length" class="review-summary-meta">
                    · {{ reviewDetails.length }} 条明细
                  </span>
                </div>
                <n-button
                  v-if="reviewDetails.length"
                  id="toggle-review-details-btn"
                  quaternary
                  size="tiny"
                  @click="reviewDetailsOpen = !reviewDetailsOpen"
                >
                  {{ reviewDetailsOpen ? '收起明细' : '查看明细' }}
                </n-button>
              </div>

              <ul v-if="reviewBlockers.length" class="review-detail-list is-blocker-list">
                <li v-for="(chk, idx) in reviewBlockers" :key="`b-${idx}`" class="review-detail-row blocker">
                  <span class="review-detail-dot" aria-hidden="true"></span>
                  <span>{{ chk.message }}</span>
                </li>
              </ul>

              <ul v-if="reviewDetailsOpen && reviewDetails.length" id="review-details-list" class="review-detail-list">
                <li v-for="(chk, idx) in reviewDetails" :key="`d-${idx}`" class="review-detail-row" :class="chk.level">
                  <span class="review-detail-dot" aria-hidden="true"></span>
                  <span>{{ chk.message }}</span>
                </li>
              </ul>

              <p class="review-footnote">
                发布前请人工复核核心事实与步骤。
              </p>
            </div>
          </div>

          <form v-if="!isPublished" id="approve-form" class="ios-inset-panel" style="gap:12px;" @submit.prevent="submitApprove">
            <label style="display:flex;align-items:center;gap:10px;cursor:pointer;">
              <input
                id="human-confirm"
                v-model="humanConfirmed"
                type="checkbox"
                class="ios-checkbox"
                :disabled="wb.busy.value || !reviewed || blocked || isPublished"
              />
              <span style="font-size:14px;">{{ wb.l('我已人工核对正文与引用内容无误，允许进入待发布', 'I have manually verified the draft and citations and approve it for publishing') }}</span>
            </label>
            <div style="display:flex;gap:10px;flex-wrap:wrap;">
              <n-button
                id="approve-draft"
                attr-type="submit"
                type="primary"
                size="small"
                :disabled="wb.busy.value || isPublished || wb.editorDirty.value || !reviewed || blocked || !humanConfirmed"
              >
                {{ wb.l('确认进入待发布', 'Approve for Publishing') }}
              </n-button>
              <n-button v-if="item?.status === 'approved'" id="go-publish-btn" secondary size="small" data-go="publish" @click="wb.navigate('publish')">
                {{ wb.l('前往发布管理', 'Go to Publishing') }}
              </n-button>
            </div>
            <p v-if="approveError" id="approve-error" class="form-error" role="alert">{{ approveError }}</p>
            <p id="approve-hint" class="muted-label">{{ approveHint }}</p>
          </form>

          <div v-if="isPublished" id="published-info" class="ios-inset-panel" style="gap:6px;">
            <span class="muted-label">{{ item?.externalRecord ? '已发布（平台表导入）' : '已手工标记发布' }}</span>
            <p class="muted-label">发布时间：{{ formatDate(item?.publishedAt) }}</p>
          </div>
        </div>
      </div>
    </div>

    <n-modal
      v-model:show="versionsModalOpen"
      :mask-closable="true"
      :close-on-esc="true"
      transform-origin="center"
    >
      <div id="draft-versions-panel" class="versions-modal-card" role="dialog" aria-modal="true" aria-labelledby="versions-modal-title">
        <div class="versions-modal-header">
          <div>
            <h2 id="versions-modal-title" style="font-size:16px;font-weight:650;">草稿历史版本</h2>
            <p class="muted-label" style="font-size:12px;margin-top:2px;">每次手动保存、AI 起草或局部微调前自动保留最近 10 版，可随时回退。</p>
          </div>
          <n-button id="close-versions-modal" quaternary size="small" @click="versionsModalOpen = false">关闭</n-button>
        </div>

        <div class="versions-modal-body">
          <p v-if="!itemVersions.length" class="muted-label">当前内容还没有历史版本快照。</p>
          <article v-for="(ver, idx) in itemVersions" :key="ver.id" class="version-card">
            <div class="version-card-head">
              <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                <strong style="font-size:13.5px;">第 {{ ver.revision }} 版</strong>
                <n-tag size="tiny" round :bordered="false" type="info">{{ versionSourceLabel(ver.source) }}</n-tag>
                <span class="muted-label" style="font-size:12px;">{{ formatDate(ver.savedAt) }}</span>
              </div>
              <n-button
                v-if="!isPublished"
                :id="`restore-version-${idx}`"
                size="tiny"
                secondary
                type="primary"
                :disabled="wb.busy.value || wb.aiTask.active"
                @click="restoreVersion(ver)"
              >
                恢复此版本
              </n-button>
            </div>
            <p v-if="ver.note" class="muted-label" style="font-size:12px;">{{ ver.note }}</p>
            <div class="version-title">{{ ver.title }}</div>
            <pre class="version-preview">{{ ver.body }}</pre>
          </article>
        </div>
      </div>
    </n-modal>

    <n-modal
      v-model:show="weakEvidenceModal.open"
      :mask-closable="true"
      :close-on-esc="true"
      transform-origin="center"
    >
      <div id="weak-evidence-modal" class="weak-modal-card" role="dialog" aria-modal="true" aria-labelledby="weak-evidence-modal-title">
        <div class="versions-modal-header">
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
            <h2 id="weak-evidence-modal-title" style="font-size:16px;font-weight:650;">{{ wb.l('资料依据偏弱', 'Weak Evidence') }}</h2>
            <EvidenceBadge :wb="wb" grade="weak" source-type="knowledge" show-source-type />
          </div>
          <n-button quaternary size="small" @click="weakEvidenceModal.open = false">{{ wb.l('关闭', 'Close') }}</n-button>
        </div>

        <p id="weak-evidence-reason" style="font-size:14px;line-height:1.65;color:var(--text-primary);margin:0;">
          {{ weakEvidenceModal.details?.evidence?.reason || weakEvidenceModal.message }}
        </p>

        <div v-if="weakEvidenceModal.details?.missingTerms?.length" style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
          <span class="muted-label" style="font-size:12.5px;">{{ wb.l('缺少关键词：', 'Missing:') }}</span>
          <n-tag v-for="term in weakEvidenceModal.details.missingTerms" :key="term" size="tiny" round type="warning" :bordered="false">{{ term }}</n-tag>
        </div>

        <div v-if="weakEvidenceModal.details?.evidence?.items?.length" class="weak-evidence-snippets">
          <div v-for="ev in weakEvidenceModal.details.evidence.items.slice(0, 3)" :key="ev.id" class="citation-card">
            <div class="citation-card-head">
              <n-tag size="tiny" round :bordered="false">{{ ev.id }}</n-tag>
              <strong class="citation-card-title">{{ ev.sourceTitle }}</strong>
            </div>
            <p class="citation-quote">{{ ev.snippet }}</p>
          </div>
        </div>

        <div class="weak-modal-actions">
          <n-button id="weak-go-sources-btn" secondary size="small" @click="goSourcesFromWeakModal">
            {{ wb.l('去知识库补料', 'Add Sources') }}
          </n-button>
          <n-button id="weak-rebind-btn" secondary size="small" @click="focusBoundSourcesFromWeakModal">
            {{ wb.l('换绑定资料', 'Change Sources') }}
          </n-button>
          <n-button id="weak-proceed-btn" type="warning" size="small" :disabled="wb.busy.value || wb.aiTask.active" @click="confirmWeakEvidenceDraft">
            {{ wb.l('仍然生成（标弱依据）', 'Generate Anyway (Weak)') }}
          </n-button>
        </div>
      </div>
    </n-modal>
  </section>
</template>

<script setup>
import { ref, computed, watch, nextTick } from 'vue';
import { NButton, NTag, NEmpty, NModal, NDropdown, NSelect } from 'naive-ui';
import AppIcon from '../components/AppIcon.vue';
import ModelSelector from '../components/ModelSelector.vue';
import AiThinkingCard from '../components/AiThinkingCard.vue';
import EvidenceBadge from '../components/EvidenceBadge.vue';
import { formatDate, safeUrl } from '../composables/useWorkbench.js';

const props = defineProps({
  wb: { type: Object, required: true },
});

const editorTitleRef = ref(null);
const editorBodyRef = ref(null);
function syncEditorTitleHeight() {
  if (/[\r\n]/.test(props.wb.editorTitle.value || '')) props.wb.editorTitle.value = props.wb.editorTitle.value.replace(/[\r\n]+/g, ' ');
  const el = editorTitleRef.value;
  if (!el) return;
  el.style.height = 'auto';
  el.style.height = `${el.scrollHeight}px`;
}
watch(() => [props.wb.editorTitle.value, props.wb.page.value], () => { void nextTick(syncEditorTitleHeight); }, { immediate: true });
const refineInputRef = ref(null);
const boundSourcesSelectRef = ref(null);
const updatingSources = ref(false);
const weakEvidenceModal = ref({ open: false, message: '', details: null });
const editorError = ref('');
const approveError = ref('');
const aiVerifyChecked = ref(props.wb.prefs.defaultAiVerify);
const humanConfirmed = ref(false);
const versionsModalOpen = ref(false);
const refineOpen = ref(false);
const refineInstruction = ref('');
const refineSummary = ref('');
const lastRefineVersionId = ref('');
const selectedRange = ref(null);
const isStreamingDraft = ref(false);
const streamStatusText = ref('');
const reviewDetailsOpen = ref(false);
const asideCollapsed = ref(false);

const item = computed(() => props.wb.currentItem.value);
const isPublished = computed(() => item.value?.status === 'published');
const isApproved = computed(() => item.value?.status === 'approved');
const itemVersions = computed(() => Array.isArray(item.value?.versions) ? item.value.versions : []);
const isAiDrafting = computed(() => props.wb.aiTask.active && props.wb.aiTask.page === 'studio' && props.wb.aiTask.subTask === 'draft');
const isAiRefining = computed(() => props.wb.aiTask.active && props.wb.aiTask.page === 'studio' && props.wb.aiTask.subTask === 'refine');

const moreMenuOptions = computed(() => {
  const opts = [];
  if (itemVersions.value.length > 0) {
    opts.push({ label: `历史版本 (${itemVersions.value.length})`, key: 'versions' });
  }
  if (hasBody.value) {
    opts.push({
      label: '重新 AI 资料起草',
      key: 'ai-draft',
      disabled: !aiCanClick.value || props.wb.aiTask.active,
    });
  }
  opts.push({ label: '导出 TXT', key: 'export', disabled: !hasBody.value });
  opts.push({ type: 'divider', key: 'div-actions' });
  opts.push({ label: '清空正文', key: 'clear', disabled: !hasBody.value });
  opts.push({ label: '腾空退出', key: 'exit' });
  opts.push({ label: '移入归档', key: 'archive', props: { style: 'color:var(--err-text);' } });
  return opts;
});

function handleMoreMenuSelect(key) {
  if (key === 'versions') versionsModalOpen.value = true;
  else if (key === 'ai-draft') void runAiDraft();
  else if (key === 'export') exportTxt();
  else if (key === 'clear') clearEditorBody();
  else if (key === 'exit') exitCurrentStudio();
  else if (key === 'archive') archiveItem();
}

function scrollEditorToBottom() {
  void nextTick(() => {
    const el = editorBodyRef.value;
    if (el) el.scrollTop = el.scrollHeight;
  });
}
const approvedCount = computed(() => (props.wb.state.value?.items || []).filter(i => i.status === 'approved' && !i.archived).length);
const resumeItem = computed(() => {
  const active = (props.wb.state.value?.items || []).filter(i => !i.archived && !['published', 'approved'].includes(i.status));
  const last = active.find(i => i.id === props.wb.lastDismissedId.value);
  return last || active[0] || null;
});
const hasBody = computed(() => Boolean(props.wb.editorBody.value.trim()));
const validText = computed(() => hasBody.value && Boolean(props.wb.editorTitle.value.trim()));
const bodyLen = computed(() => [...(props.wb.editorBody.value || '')].length);
const aiReady = computed(() => Boolean(props.wb.connectionView.value?.canGenerateDraft));
const aiServerReady = computed(() => {
  const data = props.wb.connectionData.value;
  return Boolean(data?.configured === true && data?.availability?.canGenerateDraft === true);
});
const aiCanClick = computed(() => aiReady.value || aiServerReady.value);
const aiUnavailableReason = computed(() => props.wb.connectionView.value?.reason || 'AI 暂不可用，请检查配置或刷新状态。');

const checks = computed(() => item.value?.review?.checks || []);
const reviewBlockers = computed(() => checks.value.filter(c => c.level === 'blocker'));
const reviewDetails = computed(() => {
  const redundantBoilerplate = [
    /^AI 草稿尚未经过事实核查/,
    /^本次检查只运行本地文字规则/,
  ];
  const seen = new Set();
  const out = [];
  for (const chk of checks.value) {
    if (chk.level === 'blocker') continue;
    const raw = String(chk.message || '').trim();
    if (!raw || redundantBoilerplate.some(re => re.test(raw))) continue;
    const clean = raw.replace(/；不代表事实、版权或平台审核通过。?$/, '');
    if (seen.has(clean)) continue;
    seen.add(clean);
    out.push({ level: chk.level, message: clean });
  }
  return out;
});
const reviewed = computed(() => Boolean(item.value?.review && item.value.review.revision === item.value.revision && !props.wb.editorDirty.value));
const blocked = computed(() => reviewBlockers.value.length > 0);

const saveLabel = computed(() => {
  if (!item.value) return '';
  if (isPublished.value) return '只读历史';
  return props.wb.editorDirty.value ? '有未保存修改' : '已保存';
});

const approveHint = computed(() => {
  if (isPublished.value) return '已发布';
  if (props.wb.editorDirty.value) return '正文有修改，请先回「编辑正文」保存再检查。';
  if (!reviewed.value) return '请先运行发布前检查。';
  if (blocked.value) return '存在待修复项，请修改正文后重新检查。';
  if (item.value?.status === 'approved') return '已确认，可前往发布管理。';
  return '勾选核实声明后即可确认进入待发布。';
});

const citations = computed(() => Array.isArray(item.value?.ai?.citations) ? item.value.ai.citations : []);
const retrievedChunks = computed(() => Array.isArray(item.value?.ai?.retrievedChunks) ? item.value.ai.retrievedChunks : []);
const hasCitationAside = computed(() => Boolean(item.value?.ai) && (citations.value.length > 0 || retrievedChunks.value.length > 0));
const draftGroundedness = computed(() => item.value?.ai?.groundedness || '');
const draftEvidenceGrade = computed(() => {
  if (item.value?.ai?.evidence?.grade) return item.value.ai.evidence.grade;
  if (item.value?.ai?.groundedness === 'weak') return 'weak';
  if (item.value?.ai?.groundedness === 'ungrounded') return 'none';
  if (item.value?.ai?.groundedness === 'grounded') return 'strong';
  return '';
});
const boundSourceIds = computed(() => Array.isArray(item.value?.sourceIds) ? item.value.sourceIds : []);
const sourceSelectOptions = computed(() => {
  const all = props.wb.state.value?.sources || [];
  return all.map(s => ({
    label: s.kind === 'builtin' ? `${s.title}（内置）` : s.title,
    value: s.id,
  }));
});

const linkedSources = computed(() => {
  const sids = Array.isArray(item.value?.sourceIds) ? item.value.sourceIds : [];
  const all = props.wb.state.value?.sources || [];
  return sids.map(sid => {
    const src = all.find(s => s.id === sid);
    if (!src) return { id: sid, title: `资料不可用：${sid}`, url: null };
    return { id: sid, title: src.title, url: safeUrl(src.url) };
  });
});

watch(() => item.value?.id, () => {
  versionsModalOpen.value = false;
  refineOpen.value = false;
  refineInstruction.value = '';
  refineSummary.value = '';
  lastRefineVersionId.value = '';
  selectedRange.value = null;
  reviewDetailsOpen.value = false;
  weakEvidenceModal.value = { open: false, message: '', details: null };
});

async function updateBoundSources(nextIds) {
  const cur = item.value;
  if (!cur || cur.status === 'published' || updatingSources.value) return;
  const cleanIds = Array.isArray(nextIds) ? nextIds.slice(0, 10) : [];
  updatingSources.value = true;
  editorError.value = '';
  try {
    await props.wb.writeState(
      `/api/items/${encodeURIComponent(cur.id)}/sources`,
      'PATCH',
      { sourceIds: cleanIds, expectedRevision: cur.revision },
      { editorRefresh: false },
    );
    props.wb.showToast(cleanIds.length
      ? props.wb.l(`已更新参考资料（${cleanIds.length} 份）`, `Updated ${cleanIds.length} bound source(s)`)
      : props.wb.l('已清空绑定资料', 'Cleared bound sources'));
  } catch (error) {
    const message = error instanceof Error ? error.message : '更新参考资料失败。';
    editorError.value = message;
    props.wb.showToast(message, true);
  } finally {
    updatingSources.value = false;
  }
}

function goSourcesFromWeakModal() {
  weakEvidenceModal.value.open = false;
  props.wb.sourcePrefillTitle.value = item.value?.title || '';
  props.wb.navigate('sources', { focus: false });
}

function focusBoundSourcesFromWeakModal() {
  weakEvidenceModal.value.open = false;
  nextTick(() => {
    boundSourcesSelectRef.value?.focus?.();
  });
}

function confirmWeakEvidenceDraft() {
  weakEvidenceModal.value.open = false;
  void runAiDraft({ allowWeakEvidence: true, skipConfirm: true });
}

watch(() => props.wb.editorBody.value, () => {
  if (!isStreamingDraft.value && selectedRange.value) {
    const curText = props.wb.editorBody.value || '';
    const { start, end, text } = selectedRange.value;
    if (curText.slice(start, end) !== text) {
      selectedRange.value = null;
    }
  }
});

function captureBodySelection() {
  if (isPublished.value || isStreamingDraft.value) return;
  const el = editorBodyRef.value;
  if (!el) return;
  const start = el.selectionStart;
  const end = el.selectionEnd;
  if (typeof start === 'number' && typeof end === 'number' && end > start) {
    const text = el.value.slice(start, end);
    if (text.trim().length >= 2) {
      selectedRange.value = { start, end, text };
      return;
    }
  }
  selectedRange.value = null;
}

function toggleRefinePanel() {
  refineOpen.value = !refineOpen.value;
  if (refineOpen.value) {
    nextTick(() => refineInputRef.value?.focus());
  }
}

function dismissRefineSummary() {
  refineSummary.value = '';
  lastRefineVersionId.value = '';
}

watch(
  [() => props.wb.pendingRefineInstruction.value, () => item.value?.id, () => hasBody.value],
  ([pending]) => {
    if (!pending || !item.value || isPublished.value || !hasBody.value) return;
    refineOpen.value = true;
    refineInstruction.value = pending;
    props.wb.pendingRefineInstruction.value = '';
    props.wb.showToast('已将诊断建议填入下方微调框，直接点「按指令微调」即可');
  },
  { immediate: true },
);

watch([() => item.value?.id, () => item.value?.revision], () => {
  humanConfirmed.value = false;
  editorError.value = '';
  approveError.value = '';
  reviewDetailsOpen.value = false;
});

function versionSourceLabel(source) {
  if (source === 'ai-draft') return 'AI 起草前';
  if (source === 'ai-refine') return 'AI 微调前';
  if (source === 'restore') return '版本恢复前';
  return '手动保存前';
}

watch([aiCanClick, validText, isPublished], () => {
  if (isPublished.value || !validText.value || !aiCanClick.value) {
    aiVerifyChecked.value = props.wb.prefs.defaultAiVerify;
  }
});

function saveManualDraft() {
  props.wb.runAction(editorError, async () => {
    await props.wb.saveEditorIfDirty();
    props.wb.showToast('已保存');
  });
}

async function runAiDraft({ allowWeakEvidence = false, skipConfirm = false } = {}) {
  const cur = item.value;
  if (!cur || props.wb.busy.value || props.wb.aiTask.active || cur.status === 'published') return;
  editorError.value = '';
  try {
    const latest = await props.wb.loadConnectionStatus();
    if (!latest || !props.wb.connectionView.value?.canGenerateDraft) {
      throw new Error(`${props.wb.connectionView.value?.reason || 'AI 暂不可用'} 未发送请求。`);
    }
    if (!skipConfirm) {
      const hasBound = Array.isArray(cur.sourceIds) && cur.sourceIds.length > 0;
      const data = props.wb.connectionData.value;
      const modelDesc = data?.providerName && data?.model ? `（${data.providerName} · ${data.model}）` : '';
      const notes = [`将向模型${modelDesc}发送定位与${hasBound ? '已绑定资料' : '相关资料'}生成初稿（受单次请求长度与安全护栏保护）。`];
      if (props.wb.editorDirty.value) notes.push('当前有未保存修改，起草成功后将覆盖标题与正文。');
      else if (cur.body) notes.push('起草成功后将替换现有正文并清除检查记录。');
      const confirmed = await props.wb.confirmAction({
        title: '确认发起 AI 起草',
        content: notes.join(' '),
        positiveText: '开始起草',
        type: props.wb.editorDirty.value || cur.body ? 'warning' : 'primary',
      });
      if (!confirmed) return;
    }
    if (!props.wb.connectionView.value?.canGenerateDraft) throw new Error('状态已过期，请刷新后重试。');
    await props.wb.runAiTask({
      page: 'studio',
      subTask: 'draft',
      label: 'AI 资料起草',
      steps: ['检索匹配资料', '流式生成正文', '校验并保存草稿'],
      errorRef: editorError,
      task: async () => {
        const prevTitle = props.wb.editorTitle.value;
        const prevBody = props.wb.editorBody.value;
        isStreamingDraft.value = true;
        streamStatusText.value = '正在准备资料并开始起草…';
        try {
          const nextState = await props.wb.requestSse(`/api/items/${encodeURIComponent(cur.id)}/ai-draft`, {
            body: allowWeakEvidence ? { allowWeakEvidence: true } : {},
            onStatus: msg => { streamStatusText.value = msg; },
            onDelta: delta => {
              streamStatusText.value = '正在流式生成正文…';
              if (typeof delta?.title === 'string' && delta.title) props.wb.editorTitle.value = delta.title;
              if (typeof delta?.body === 'string') {
                props.wb.editorBody.value = delta.body;
                scrollEditorToBottom();
              }
            },
          });
          props.wb.applyServerState(nextState, { editorRefresh: true });
          refineSummary.value = '';
          props.wb.showToast(allowWeakEvidence ? '已按弱依据生成草稿，发布前请人工核实' : 'AI 草稿已生成并保存');
        } catch (err) {
          props.wb.editorTitle.value = prevTitle;
          props.wb.editorBody.value = prevBody;
          if (err?.code === 'weak_evidence' && err?.data?.details?.canProceedWithWeakEvidence) {
            weakEvidenceModal.value = {
              open: true,
              message: err.message,
              details: err.data.details,
            };
            return;
          }
          throw err;
        } finally {
          isStreamingDraft.value = false;
          streamStatusText.value = '';
        }
      },
    });
  } catch (error) {
    const message = error instanceof Error ? error.message : '操作没有完成，输入已保留。';
    editorError.value = message;
    props.wb.showToast(message, true);
  }
}

async function runAiRefine() {
  const cur = item.value;
  if (!cur || props.wb.busy.value || props.wb.aiTask.active || cur.status === 'published' || !hasBody.value) return;
  const instruction = refineInstruction.value.trim();
  if (!instruction) {
    editorError.value = '请先输入一句修改要求。';
    return;
  }
  const activeSelection = selectedRange.value ? { ...selectedRange.value } : null;
  editorError.value = '';
  try {
    const latest = await props.wb.loadConnectionStatus();
    if (!latest || !props.wb.connectionView.value?.canGenerateDraft) {
      throw new Error(`${props.wb.connectionView.value?.reason || 'AI 暂不可用'} 未发送请求。`);
    }
    if (props.wb.editorDirty.value) {
      await props.wb.saveEditorIfDirty();
    }
    const latestCur = props.wb.currentItem.value;
    if (!latestCur || latestCur.status === 'published') {
      throw new Error('当前内容状态已变化，无法发起微调。');
    }
    await props.wb.runAiTask({
      page: 'studio',
      subTask: 'refine',
      label: activeSelection ? 'AI 局部改写' : 'AI 局部微调',
      steps: activeSelection
        ? ['锁定选中片段与上下文', '流式改写选中内容', '无损替换并保留旧版']
        : ['读取修改指令与正文', '流式改写正文', '校验并保留旧版'],
      errorRef: editorError,
      task: async () => {
        const prevTitle = props.wb.editorTitle.value;
        const prevBody = props.wb.editorBody.value;
        isStreamingDraft.value = true;
        streamStatusText.value = activeSelection ? '正在精准改写选中片段…' : '正在按指令改写正文…';
        try {
          const reqBody = {
            instruction,
            expectedRevision: latestCur.revision,
            ...(activeSelection ? { selection: activeSelection } : {}),
          };
          const res = await props.wb.requestSse(`/api/items/${encodeURIComponent(latestCur.id)}/ai-refine`, {
            body: reqBody,
            onStatus: msg => { streamStatusText.value = msg; },
            onDelta: delta => {
              streamStatusText.value = activeSelection ? '正在流式替换选中片段…' : '正在流式改写正文…';
              if (typeof delta?.title === 'string' && delta.title) props.wb.editorTitle.value = delta.title;
              if (typeof delta?.body === 'string') {
                props.wb.editorBody.value = delta.body;
                if (!activeSelection) scrollEditorToBottom();
              }
            },
          });
          props.wb.applyServerState(res.state, { editorRefresh: true });
          const updatedCur = props.wb.currentItem.value;
          refineSummary.value = typeof res?.changeSummary === 'string' ? res.changeSummary : '已按指令完成微调。';
          lastRefineVersionId.value = res?.undoVersionId || updatedCur?.versions?.[0]?.id || '';
          refineInstruction.value = '';
          selectedRange.value = null;
          props.wb.showToast(activeSelection ? '已完成选中片段改写' : '已完成 AI 微调');
        } catch (err) {
          props.wb.editorTitle.value = prevTitle;
          props.wb.editorBody.value = prevBody;
          throw err;
        } finally {
          isStreamingDraft.value = false;
          streamStatusText.value = '';
        }
      },
    });
  } catch (error) {
    const message = error instanceof Error ? error.message : '微调没有完成，原稿已保留。';
    editorError.value = message;
    props.wb.showToast(message, true);
  }
}

async function undoLastRefine() {
  const cur = item.value;
  const verId = lastRefineVersionId.value;
  if (!cur || !verId || props.wb.busy.value || props.wb.aiTask.active || cur.status === 'published') return;
  await props.wb.runAction(editorError, async () => {
    await props.wb.writeState(
      `/api/items/${encodeURIComponent(cur.id)}/restore-version`,
      'POST',
      { versionId: verId, expectedRevision: cur.revision },
      { editorRefresh: true },
    );
    refineSummary.value = '';
    lastRefineVersionId.value = '';
    selectedRange.value = null;
    props.wb.showToast('已撤回本次微调');
  });
}

async function restoreVersion(version) {
  const cur = item.value;
  if (!cur || props.wb.busy.value || props.wb.aiTask.active || cur.status === 'published') return;
  const dirtyNote = props.wb.editorDirty.value ? '当前页面还有未保存的编辑内容，恢复后会直接覆盖；' : '';
  const ok = await props.wb.confirmAction({
    title: `恢复至第 ${version.revision} 版？`,
    content: `${dirtyNote}系统会先把当前已保存正文保留为一条新快照，再恢复所选历史版本，并清除旧的发布前检查结果。`,
    positiveText: '确认恢复',
    type: 'warning',
  });
  if (!ok) return;
  await props.wb.runAction(editorError, async () => {
    await props.wb.writeState(
      `/api/items/${encodeURIComponent(cur.id)}/restore-version`,
      'POST',
      { versionId: version.id, expectedRevision: cur.revision },
      { editorRefresh: true },
    );
    versionsModalOpen.value = false;
    refineSummary.value = '';
    props.wb.showToast(`已恢复至第 ${version.revision} 版，请重新运行发布前检查`);
  });
}

async function copyBody() {
  const text = props.wb.editorBody.value;
  if (!text.trim()) return props.wb.showToast('正文为空', true);
  try {
    await navigator.clipboard.writeText(text);
    props.wb.showToast('正文已复制');
  } catch {
    props.wb.showToast('复制失败，请手动选中复制。', true);
  }
}

function downloadDraft(saved) {
  const sources = props.wb.state.value?.sources || [];
  const refs = (saved.sourceIds || []).map(id => sources.find(s => s.id === id)).filter(Boolean);
  const sourceText = refs.length
    ? '\n\n参考资料：\n' + refs.map((s, i) => `${i + 1}. ${s.title}${safeUrl(s.url) ? '\n' + safeUrl(s.url) : ''}`).join('\n')
    : '';
  const blob = new Blob([`\uFEFF${saved.title}\n\n${saved.body || ''}${sourceText}`], { type: 'text/plain;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `${(saved.title || '内容草稿').replace(/[<>:"/\\|?*\u0000-\u001f]/g, '_').slice(0, 80)}.txt`;
  document.body.append(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 10000);
}

function exportTxt() {
  const cur = item.value;
  if (!cur) return;
  props.wb.runAction(editorError, async () => {
    await props.wb.saveEditorIfDirty();
    const saved = props.wb.currentItem.value;
    if (!saved?.body?.trim()) throw new Error('正文为空，无法导出。');
    downloadDraft(saved);
  });
}

function archiveItem() {
  const cur = item.value;
  if (!cur || cur.status === 'published') return;
  props.wb.runAction(editorError, async () => {
    await props.wb.saveEditorIfDirty();
    await props.wb.writeState(`/api/items/${encodeURIComponent(cur.id)}/archive`, 'POST', {}, { editorRefresh: true });
    props.wb.selectedId.value = null;
    props.wb.syncEditorFromCurrent(true);
    props.wb.showToast('已移入归档');
  });
}

async function runReview() {
  const cur = item.value;
  if (!cur || props.wb.busy.value || props.wb.aiTask.active) return;
  const wantAi = Boolean(aiVerifyChecked.value && aiCanClick.value && validText.value);
  if (!wantAi) {
    props.wb.runAction(approveError, async () => {
      await props.wb.saveEditorIfDirty();
      await props.wb.writeState(
        `/api/items/${encodeURIComponent(cur.id)}/review`,
        'POST',
        {},
        { editorRefresh: true },
      );
      props.wb.showToast('发布前检查已完成');
    });
    return;
  }

  approveError.value = '';
  try {
    await props.wb.saveEditorIfDirty();
    const latest = await props.wb.loadConnectionStatus();
    if (!latest || !props.wb.connectionView.value?.canGenerateDraft) {
      throw new Error(`${props.wb.connectionView.value?.reason || 'AI 暂不可用'} 未发起 AI 核查，请取消勾选或先解决连接问题。`);
    }
    const okVerify = await props.wb.confirmAction({
      title: '发起 AI 对照核查',
      content: '将把当前正文与知识库资料发给 AI 进行一致性对照核查（受单次请求长度与安全护栏保护），继续吗？',
      positiveText: '开始核查',
      type: 'primary',
    });
    if (!okVerify) return;
    await props.wb.runAiTask({
      page: 'studio',
      subTask: 'verify',
      label: 'AI 对照核查',
      steps: ['先过本地规则与格式阻断检查', '提取正文结论与知识库逐条对比', '合并写入发布前检查清单'],
      errorRef: approveError,
      task: async () => {
        await props.wb.writeState(
          `/api/items/${encodeURIComponent(cur.id)}/review`,
          'POST',
          { aiVerify: true },
          { editorRefresh: true },
        );
        props.wb.showToast('本地检查与 AI 对照核查已完成');
      },
    });
  } catch (error) {
    const message = error instanceof Error ? error.message : '发布前检查未能完成。';
    approveError.value = message;
    props.wb.showToast(message, true);
  }
}

function shortTitle(val) {
  const s = String(val || '').trim();
  return s.length > 16 ? `${s.slice(0, 16)}…` : s;
}

async function clearEditorBody() {
  if (!hasBody.value || isPublished.value || props.wb.busy.value) return;
  const ok = await props.wb.confirmAction({
    title: '清空当前正文',
    content: '仅清空编辑框中的正文文字以便重写，不会删除或归档当前选题；未点击「保存修改」前不会覆盖已保存版本。',
    positiveText: '清空文本框',
    type: 'warning',
  });
  if (!ok) return;
  props.wb.editorBody.value = '';
  editorError.value = '';
  props.wb.showToast('已清空文本框，可重新编写或使用 AI 资料起草');
}

async function exitCurrentStudio() {
  if (props.wb.busy.value || isPublished.value) return;
  if (!(await props.wb.confirmLeaveEditor())) return;
  props.wb.clearStudioView();
  props.wb.showToast('已退出当前编辑，创作空间已腾空');
}

async function exitApprovedKeepStatus(goPublish = false) {
  if (props.wb.busy.value) return;
  if (!(await props.wb.confirmLeaveEditor())) return;
  props.wb.clearStudioView();
  if (goPublish) {
    await props.wb.navigate('publish');
    return;
  }
  props.wb.showToast('已保留待发布状态并腾空创作空间');
}

function submitApprove() {
  const cur = item.value;
  if (!cur || props.wb.busy.value) return;
  props.wb.runAction(approveError, async () => {
    if (props.wb.editorDirty.value) throw new Error('正文有未保存修改，请先保存。');
    if (!humanConfirmed.value) throw new Error('请先勾选确认声明。');
    props.wb.allowApprovedView.value = true;
    await props.wb.writeState(`/api/items/${encodeURIComponent(cur.id)}/approve`, 'POST', {}, { editorRefresh: true });
    props.wb.showToast('已确认进入待发布');
  });
}
</script>

<style scoped>
.ios-segmented {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding-bottom: 4px;
  border-bottom: 1px solid var(--border-subtle);
  flex-wrap: wrap;
}

.ios-seg-btn {
  position: relative;
  border: none;
  background: transparent;
  padding: 7px 12px 9px;
  border-radius: 10px;
  font-size: 14px;
  font-weight: 500;
  color: var(--text-faint);
  cursor: pointer;
  transition: background-color 0.18s ease, color 0.18s ease;
}

.ios-seg-btn:hover {
  background: var(--bg-hover-subtle);
  color: var(--text-secondary);
}

.ios-seg-btn.active {
  color: var(--text-primary);
  font-weight: 600;
}

.ios-seg-btn.active::before {
  content: "";
  position: absolute;
  left: 12px;
  right: 12px;
  bottom: 1px;
  height: 2.5px;
  border-radius: 999px;
  background: var(--accent);
  pointer-events: none;
}

.ios-checkbox {
  width: 17px;
  height: 17px;
  accent-color: var(--accent);
  cursor: pointer;
  flex-shrink: 0;
}

.ai-status-inline {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 8px 12px;
  border-radius: 10px;
  background: var(--bg-inset);
  border: 1px solid var(--border-subtle);
  font-size: 12.5px;
}

.editor-bar-left {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  min-width: 0;
}

.editor-bar-right {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

.refine-result-strip {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 6px 10px 6px 12px;
  border-radius: 10px;
  background: var(--bg-inset);
  border: 1px solid var(--border-subtle);
  color: var(--text-secondary);
  font-size: 12.5px;
  line-height: 1.5;
}

.refine-result-text {
  min-width: 0;
  flex: 1;
}

.refine-result-actions {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
}

.refine-strip-close {
  border: none;
  background: transparent;
  color: var(--text-muted);
  cursor: pointer;
  width: 22px;
  height: 22px;
  border-radius: 6px;
  font-size: 15px;
  line-height: 1;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  transition: background-color 0.15s ease, color 0.15s ease;
}

.refine-strip-close:hover {
  background: var(--bg-hover-subtle);
  color: var(--text-primary);
}

.refine-command-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 5px 6px 5px 12px;
  border-radius: 12px;
  background: var(--bg-surface);
  border: 1px solid var(--border-default);
  transition: border-color 0.16s ease, box-shadow 0.16s ease;
}

.refine-command-bar:focus-within {
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-ring);
}

.refine-scope-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 6px 2px 8px;
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--accent);
  font-size: 12px;
  font-weight: 500;
  white-space: nowrap;
  flex-shrink: 0;
}

.refine-chip-clear {
  border: none;
  background: transparent;
  color: inherit;
  cursor: pointer;
  padding: 0 2px;
  font-size: 13px;
  line-height: 1;
  opacity: 0.8;
}

.refine-chip-clear:hover {
  opacity: 1;
}

.refine-command-input {
  flex: 1;
  min-width: 0;
  border: none;
  outline: none;
  background: transparent;
  color: var(--text-primary);
  font-family: inherit;
  font-size: 13.5px;
  line-height: 1.5;
  padding: 4px 0;
}

.refine-command-input::placeholder {
  color: var(--text-faint);
}

.editor-canvas.is-streaming .editor-body-textarea {
  background: var(--accent-soft);
}

.versions-modal-card {
  width: min(720px, 92vw);
  max-height: 82vh;
  background: var(--bg-elevated);
  backdrop-filter: blur(24px) saturate(180%);
  border: 1px solid var(--border-subtle);
  border-radius: 16px;
  box-shadow: var(--shadow-float);
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.versions-modal-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding: 16px 20px;
  border-bottom: 1px solid var(--divider);
}

.versions-modal-body {
  padding: 16px 20px;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.version-card {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 12px 14px;
  border-radius: 12px;
  border: 1px solid var(--border-subtle);
  background: var(--bg-surface);
}

.version-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}

.version-title {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--text-primary);
}

.version-preview {
  margin: 0;
  padding: 8px 10px;
  border-radius: 8px;
  background: var(--bg-inset);
  font-family: inherit;
  font-size: 12.5px;
  line-height: 1.55;
  color: var(--text-secondary);
  white-space: pre-wrap;
  word-break: break-word;
  max-height: 150px;
  overflow-y: auto;
}

.review-compact-wrap {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.review-summary-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 10px 14px;
  border-radius: 10px;
  font-size: 13.5px;
}

.review-summary-bar.is-passed { background: var(--ok-bg); color: var(--ok-text); }
.review-summary-bar.is-blocked { background: var(--err-bg); color: var(--err-text); }
.review-summary-main { display: inline-flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.review-status-dot { width: 8px; height: 8px; border-radius: 999px; background: currentColor; flex-shrink: 0; }
.review-summary-meta { font-size: 12.5px; opacity: 0.78; }
.review-detail-list { list-style: none; margin: 0; padding: 8px 12px; border-radius: 10px; background: var(--bg-inset); border: 1px solid var(--border-subtle); display: flex; flex-direction: column; gap: 6px; }
.review-detail-list.is-blocker-list { background: var(--err-bg); border-color: var(--err-border); }
.review-detail-row { display: flex; align-items: flex-start; gap: 8px; font-size: 13px; line-height: 1.55; color: var(--text-secondary); }
.review-detail-row.blocker { color: var(--err-text); font-weight: 500; }
.review-detail-dot { width: 6px; height: 6px; border-radius: 999px; margin-top: 7px; flex-shrink: 0; background: var(--text-muted); }
.review-detail-row.pass .review-detail-dot { background: var(--ok-border); }
.review-detail-row.warning .review-detail-dot { background: var(--warn-border); }
.review-detail-row.blocker .review-detail-dot { background: var(--err-border); }
.review-footnote { margin: 0; font-size: 12px; color: var(--text-muted); }

.studio-bound-sources-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 0 10px;
  border-bottom: 1px solid var(--border-subtle);
  flex-wrap: wrap;
}

.studio-bound-label {
  font-size: 12.5px;
  font-weight: 500;
  color: var(--text-secondary);
  flex-shrink: 0;
}

.studio-sources-select {
  flex: 1;
  min-width: 200px;
}

.weak-modal-card {
  width: min(560px, 92vw);
  background: var(--bg-elevated, var(--bg-surface));
  border: 1px solid var(--border-subtle);
  border-radius: 16px;
  padding: 20px;
  display: flex;
  flex-direction: column;
  gap: 14px;
  box-shadow: 0 20px 50px rgba(0, 0, 0, 0.18);
}

.weak-evidence-snippets {
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: 220px;
  overflow-y: auto;
}

.weak-modal-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  flex-wrap: wrap;
  padding-top: 4px;
}
</style>
