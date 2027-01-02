# Ordo v2 交接卡（HANDOFF）

> 更新日期：2027-01-02 | 当前分支：`main`（HEAD `0e276ad`，领先 `origin/main` 5 个本地提交；工作区含阶段 2 第二批前端重构改动，未提交）

## 当前状态
1. **已完成并做本地提交（均未 `git push`）**：
   - 阶段 1（4 组）：`7997420`（LLM 温度护栏）、`84b1979`（15 首立体声 BGM/9 音色/无环 DSP）、`d5474e2`（18 高定风格/19 镜头配方/统一异步设置）、`ddf011f`（架构守卫升级与文档同步 `[guardrail-update]`）。
   - 阶段 2A（1 组）：`0e276ad` `refactor(rag,item): split evidence_gate and ItemService under 600 lines`。
2. **阶段 2 第二批（Batch 2B — 前端核心工作台零千行重构，未提交）已完成并验证**：
   - **拆分 `frontend/src/composables/useWorkbench.js`**（1,555 行 → **399 行**薄门面 + 5 个领域模块，100% 保留全部 95 个返回属性与 8 个导出纯函数）：
     - `composables/workbench/workbenchFormatters.js`（150 行）：偏好/主题/格式化工具与 AI 任务预设
     - `composables/workbench/useWorkbenchHttp.js`（346 行）：Session、401 自动刷新、`rawFetch`/`request`/`requestSse`/`streamSseGet`
     - `composables/workbench/useWorkbenchAiTasks.js`（423 行）：AI 长任务计时、锁轮询恢复、取消、用量日志与余额
     - `composables/workbench/useWorkbenchNavigation.js`（303 行）：编辑器脏状态同步、路由导航、打开选题/微调与报告加载
     - `composables/workbench/useWorkbenchAuthAndBackup.js`（225 行）：启动引导、账号认证、导出/恢复工作区备份
   - **拆分 `frontend/src/pages/StudioPage.vue`**（1,572 行 → **564 行** + 5 个子模块，全部 ≤ 565 行，保留全部 DOM 选择器与局部样式）：
     - `components/studio/useStudioDraftActions.js`（345 行）、`StudioCheckTab.vue`（320 行）、`StudioModals.vue`（227 行）、`StudioRefineBar.vue`（226 行）、`StudioCitationAside.vue`（65 行）
   - **拆分 `frontend/src/pages/SourcesPage.vue`**（1,067 行 → **139 行** + 4 个子模块，全部 ≤ 447 行，保留全部 DOM 选择器与 PDF 销毁生命周期）：
     - `components/sources/SourceTextImportTab.vue`（447 行）、`SourceListTab.vue`（307 行）、`SourceEditModal.vue`（139 行）、`SourceSubtitleTab.vue`（125 行）
   - **里程碑**：全仓库所有 `.java` / `.py` / `.js` / `.vue` 业务源码文件均已实现 **0 个超 1,000 行文件**；超 600 行文件数从 28 降至 **23**（仅剩 3 个 CSS 文件 >1,000 行）。

## 验证证据（全部 ¥0）
- `npm --prefix frontend run build` → **PASS**（`✓ built in 743ms`，2,767 modules）
- `node scripts/arch-check.mjs --strict` → **PASS**（256 源码+CSS 文件，0 棘轮违例、0 跨层越界、0 目录漂移）
- `veriloop check --fast` → **PASS（exit_code=0，0 error）**，`gate-1-architecture` 0 error / 0 warning，`gate-5-rules` 0 error / 0 warning
- 未实测项：未发起真实付费 LLM 调用；尚未运行需启动本地双服务的无头浏览器 `node evaluation/ui-check.mjs`（将在阶段 2C 完成视频样式整合后统一跑全量浏览器回归）。

## 下一步
1. 待用户确认是否先将阶段 2B 做 1 个本地提交（`refactor(frontend): split useWorkbench, StudioPage and SourcesPage under 600 lines`，不推送）；
2. **阶段 2 第三批（Batch 2C — 收官）**：
   - 拆分 `agent-python/app/video/workflows/scene_templates.py`（997 行）为 ≤ 600 行模块；
   - 合并去重 `frontend/src/components/video/video-studio.css`（1,532 行）+ `video-studio-v2.css`（1,101 行）为 ≤ 600 行按功能分片的 CSS 模块；
   - 跑 Python 单测、前端构建、双护栏与无头浏览器 `evaluation/ui-check.mjs` 回归验收。
