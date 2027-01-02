# Ordo v2 交接卡（HANDOFF）

> 更新日期：2027-01-02 | 当前分支：`main`（全仓架构治理计划 `docs/remediation-plan.md` 进度：**Phase 4 / 6 已完成**；Phase 5 受保护门禁修改已获用户预先授权）

## 当前状态
1. **已完成 Phase 1（`8fef161`）**：修复 Docker `BACKEND_BASE_URL` 与 Python `enomem`/`enospc` 暗伤，清理桶 A 全部 10 项死代码/死 CSS/无用依赖。
2. **已完成 Phase 2（`6dbebc5`）**：抽取统一 `AiUsageSupport.java`，4 个 Java 真痛点服务全部压至 `≤600` 行，收敛 `TtsController` 至 `TtsService`。
3. **已完成 Phase 3（`9a3ce17`）**：拆分 `agent-python/app/video/router.py`（708 行 → 444 行），迁完 6 个单测并删除 `VideoService.java`，重命名 `SkiaRenderClient` → `HtmlRenderClient` 并清理旧 Skia/Canvas 2D 文案，修剪 `evidence_gate.py` 冗余导出。
4. **已完成 Phase 4（前端真痛点拆分 + 重复 API/样式/目录收口 + 兼容重导出迁移）**：
   - **拆分 `SettingsEmbeddingPane.vue`**（783 行 → **341 行**）：抽离 `composables/useEmbeddingSettings.js`（501 行），集中管理 5 个 `/api/connection/embedding/*` 调用、2s 轮询与脏状态校验。
   - **拆分 `DiagnosePage.vue`**（752 行 → **237 行**）：抽离 `components/diagnose/DiagnoseResultView.vue`（363 行）与 `composables/useDiagnoseActions.js`（221 行）。
   - **统一 HTTP 通道与高频重复 API 收口**：重构 `utils/ai-connection.js` 复用 `useWorkbenchHttp.js` 统一通道（消除手写 `fetch` 与重复 401 刷新，移除 `useWorkbenchAiTasks.js` 多余鉴权透传）；新建 `composables/useConnectionProviders.js` 与 `composables/usePlanningAndPlaybook.js`，收口各页面重复的 `/api/connection/provider*`、`/api/plan`、`/api/playbook*`、`DELETE /api/items/:id` 调用。
   - **目录归位与国际化统一**：`components/studio/useStudioDraftActions.js` → `composables/useStudioDraftActions.js`；`components/AuthPage.vue` → `pages/AuthPage.vue`（同步拆出 `pages/auth-page.css` 232 行，组件压至 **440 行**）；`PlanningPage.vue` 移除硬编码中文 `STATUS_META` 并统一改用 `wb.statusLabel()`（690 行 → **683 行**）。
   - **移除 `useWorkbench.js` 格式化兼容重导出**：全部 11 个消费方改由 `composables/workbench/workbenchFormatters.js` 直接导入，删除重导出块。
   - **视频样式归位与作用域收紧**：将 `video-audio-preview.css`（204 行 → **40 行**）和 `video-style-studio.css`（330 行 → **288 行**）中散落的 `.vrs-*` 规则全部归位至 `video-rich-select.css`（**547 行**），修正过时注释，并将全局泄漏的 `.n-base-select-menu` 规则收紧至 `.vp-page` / `.vp-style-studio-modal`。
5. **健康指标变化**：全仓 >600 行超大文件数由 **15 个降至 12 个**（初始 20 个，全部 6 个高改频真痛点已 100% 清零）。
6. **授权与计划生命周期**：每阶段验证通过后自动本地 `git commit`（严禁自动 `git push`）；`docs/remediation-plan.md` 将于 Phase 6 收官归档删除。

## 验证证据（全部 ¥0）
- `frontend`：`npm --prefix frontend run build` → **PASS**（2777 modules，976ms，无异常膨胀）
- `node scripts/arch-check.mjs --strict` → **PASS**（273 源文件，12 个 >600 行，0 报错）
- `veriloop check --fast` → **PASS（exit_code=0，0 error，gate-1/gate-5 均 0 warn）**
- 未实测项：未启动本地在线服务执行 `evaluation/ui-check.mjs`（避免污染本地运行库，无头 UI 端到端未测）；Phase 4 仅改动前端与文档，未重复跑 Java/Python/Node 后端测试（将于 Phase 6 全栈终验覆盖）；未执行 `git push`。

## 下一步
- 执行 **Phase 5（全量文档刷新 + 防漂移硬门禁升级：`arch-check.mjs` & `.veriloop/`，提交含 `[guardrail-update]`）**：全量同步 `AGENTS.md`（压至 ≤1,200 汉字且 ≤4 KB）、`README.md` 与 `docs/*.md`；升级 `scripts/arch-check.mjs` 防漂移确定性门禁与 `[DOC-SYNC]` 映射提示；修复并升级 `.veriloop/` 规则库并做干跑验证。
