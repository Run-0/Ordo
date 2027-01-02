# Ordo v2 交接卡（HANDOFF）

> 更新日期：2027-01-02 | 当前分支：`main`（全仓架构治理计划 `docs/remediation-plan.md` 进度：**Phase 2 / 6 已完成**；Phase 5 受保护门禁修改已获用户预先授权）

## 当前状态
1. **已完成 Phase 1（`8fef161`）**：修复 Docker `BACKEND_BASE_URL` 与 Python `enomem`/`enospc` 暗伤，清理桶 A 全部 10 项死代码/死 CSS/无用依赖。
2. **已完成 Phase 2（后端 Java 真痛点拆分与 AI/视频用量记账统一）**：
   - **抽取统一 AI 用量助手 `AiUsageSupport.java`**（227 行）：统一 `llmConfig` 组装、`persistAndSumUsage`（补齐视频记账缺失的 `ttftMs` 透传与字符串/`BigDecimal` 金额解析、embedding 费用不计入 LLM 预算）、`resolveEmbeddingPayloadSafe`、`extractUsageRecords`、`findItemInState`、`writeJsonSafe`、`currentTraceId`。
     - `AiStreamingService.java`：735 行 → **574 行**；`AiWorkflowService.java`：612 行 → **477 行**。
   - **拆分 `VideoExecutionSupport.java`**（825 行 → **489 行**）：抽离异步作业/取消/SSE/内部回调至 `VideoJobRuntime.java`（255 行），抽离多租户媒体鉴权与 HMAC 签名至 `VideoMediaSigner.java`（168 行）；视频用量统一接入 `AiUsageSupport`；同步更新 `VideoBatchAndExportService.java`、`VideoSettingsApplyService.java` 的 `RunningVideoJob` 引用。
   - **拆分 `VideoPlanningService.java`**（711 行 → **316 行**）：将概念隐喻策划与分镜编排拆入 `VideoConceptAndStoryboardService.java`（430 行），原服务保留项目/场景 CRUD、样片放行与薄委派。
   - **收敛 `TtsController.java`**（101 行 → **43 行**）：白名单校验、限流、Python RPC 与短音频缓存收拢至 `TtsService.java`（111 行），短缓存对齐 Python `(voice, roundedRate, trimmedText)` + 32 条 FIFO 淘汰语义；补充 `AiUsageSupportTest.java` 与 `TtsControllerTest.java` 回归用例。
3. **健康指标变化**：全仓 >600 行超大文件数由 **20 个降至 16 个**（4 个 Java 真痛点全部清出榜单）。
4. **授权与计划生命周期**：每阶段验证通过后自动本地 `git commit`（严禁自动 `git push`）；`docs/remediation-plan.md` 将于 Phase 6 收官归档删除。

## 验证证据（全部 ¥0）
- `backend-java`：`.\mvnw.cmd test` → **182/182 PASS**（新增 3 个单测，0 失败，0 跳过）
- `node scripts/arch-check.mjs --strict` → **PASS**（266 源文件，16 个 >600 行，0 报错）
- `veriloop check --fast` → **PASS（exit_code=0，0 error）**
- 未实测项：Phase 2 仅改动 `backend-java` 与文档，本阶段未重复跑 Python/Node/Frontend 测试（Phase 1 已全绿，Phase 3/4/6 将覆盖）；未发起真实付费 LLM 调用；未执行 `git push`。

## 下一步
- 执行 **Phase 3（Python 视频路由拆分 + 可退役兼容壳子与历史 Skia 命名清理）**：拆出 `agent-python/app/video/schemas.py` 与 `media_helpers.py`；迁移 6 个 Java 视频单测后删除 `VideoService.java`；规范重命名 `SkiaRenderClient` → `HtmlRenderClient` 并清理旧 Skia/Canvas 2D 文案；修剪 `evidence_gate.py` 冗余 `__all__`。
