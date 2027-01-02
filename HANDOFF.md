# Ordo v2 交接卡（HANDOFF）

> 更新日期：2027-01-02 | 当前分支：`main`（全仓架构治理计划 `docs/remediation-plan.md` 进度：**Phase 3 / 6 已完成**；Phase 5 受保护门禁修改已获用户预先授权）

## 当前状态
1. **已完成 Phase 1（`8fef161`）**：修复 Docker `BACKEND_BASE_URL` 与 Python `enomem`/`enospc` 暗伤，清理桶 A 全部 10 项死代码/死 CSS/无用依赖。
2. **已完成 Phase 2（`6dbebc5`）**：抽取统一 `AiUsageSupport.java`，将 4 个 Java 真痛点服务（`AiStreamingService`、`AiWorkflowService`、`VideoExecutionSupport`、`VideoPlanningService`）全部压至 `≤600` 行，收敛 `TtsController` 至 `TtsService`。
3. **已完成 Phase 3（Python 视频路由拆分 + 兼容壳子与历史 Skia 命名清理）**：
   - **拆分 `agent-python/app/video/router.py`**（708 行 → **444 行**）：将 11 个 Pydantic 请求模型与 `parse_llm_config` 拆入 `agent-python/app/video/schemas.py`（215 行）；将重复的媒体落盘与混音路径解析（`mux_project` / `preview_mux_project`）提取至 `agent-python/app/video/media_helpers.py`（122 行）。
   - **退役 `VideoService.java` 兼容壳子**：将 6 个 Java 视频单元测试（`VideoAudioPhase2Test`、`VideoCameraRigTest`、`VideoDirectTweakAndQcTrendTest`、`VideoPilotPhase3Test`、`VideoServiceTest`、`VideoStudioPolishTest`）全部迁至真实拆分服务（`VideoAssetService`、`VideoPlanningService`、`VideoRenderOrchestrator`、`VideoExecutionSupport`），0 用例删减、0 断言削弱，确认全仓 0 引用后删除 `VideoService.java`。
   - **清理历史“Skia / Canvas 2D”命名债**：将 `SkiaRenderClient` 规范重命名为 `HtmlRenderClient`（覆盖 `renderer_client.py`、`router.py`、`scene_code_graph.py`、`scene_vlm_audit.py`、`test_video_engine.py`），`level1_skia_qc` → `level1_render_qc`，同步清理 Java/Python 用户可见进度文案与模块注释中的旧 Skia / Canvas 2D 表述（未触碰已执行的 `V3` Flyway 迁移脚本）。
   - **清理 `agent-python/app/rag/evidence_gate.py`**：移除 2 个未用内部导入及 7 个外部 0 引用的冗余 `__all__` 导出。
4. **健康指标变化**：全仓 >600 行超大文件数由 **16 个降至 15 个**（仅剩前端 `SettingsEmbeddingPane.vue` 与 `DiagnosePage.vue` 2 个计划内真痛点待 Phase 4 拆分）。
5. **授权与计划生命周期**：每阶段验证通过后自动本地 `git commit`（严禁自动 `git push`）；`docs/remediation-plan.md` 将于 Phase 6 收官归档删除。

## 验证证据（全部 ¥0）
- `backend-java`：`.\mvnw.cmd test` → **186/186 PASS**（0 失败，0 报错，0 跳过）
- `agent-python`：`uv run pytest -q` → **119/119 PASS**（178.38s，含无头渲染与 FFmpeg 端到端链路）
- `node scripts/arch-check.mjs --strict` → **PASS**（267 源文件，15 个 >600 行，0 报错）
- `veriloop check --fast` → **PASS（exit_code=0，0 error，gate-1/gate-5 均 0 warn）**
- 未实测项：Phase 3 未改动 `render-worker-node` 与 `frontend`，本阶段未重复跑 Node 测试与前端构建（Phase 1 已全绿，Phase 4/6 将覆盖）；未发起真实付费 LLM 调用；未执行 `git push`。

## 下一步
- 执行 **Phase 4（前端真痛点拆分 + 重复 API/样式/目录收口 + 兼容重导出迁移）**：拆分 `SettingsEmbeddingPane.vue`（783 行 → `<450` 行）与 `DiagnosePage.vue`（752 行 → `<450` 行）；统一 `ai-connection.js` HTTP 通道与 16 个非视频页面重复 `/api/*` 调用；归位 `useStudioDraftActions.js` 与 `AuthPage.vue`；`PlanningPage.vue` 接入 `wb.statusLabel()`；移除 `useWorkbench.js` 11 处格式化重导出；收口 `.vrs-*` 样式与全局 `.n-base-select-menu` 泄漏。
