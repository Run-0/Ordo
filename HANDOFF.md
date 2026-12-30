# Ordo v2 交接卡（HANDOFF）

> 更新日期：2026-12-30 | 分支：`main`（未提交改动停留在本地工作区，待用户审阅后提交）

## 当前状态
1. **Ordo 安全与费用护栏 15 条 P1 + 5 条同文件强耦合 P2 全部修复（`audit-guard-llm` 审计闭环）**：
   - **Java 并发锁、超时与执行器**：`AiConcurrencyLockService` 新增 `tryAcquireAsync` 避免误打断回收 Tomcat 线程、`cancelActiveForUser` 原子声明释放防 `cancelledReleasedTokens` 泄漏、`tryAcquire` 先删旧 `metaKey` 并在写失败时回滚+补偿解锁、`releaseRedisLock` 隔离 Redis 异常并保存/恢复中断标志；`VideoExecutionSupport` 单幕锁租期 `600s → 930s` 覆盖 `PythonVideoClient.RENDER_TIMEOUT_MS(900s)`；`PythonWorkflowClient.postSse` 补硬总截止时间（`155s`）+ 空闲超时（`90s`）；`AsyncConfig.aiSseExecutor` 切 `CallerRunsPolicy` + 优雅停机 + 恢复调用方 MDC，`AiStreamingService` 补拒绝兜底；`PythonRagClient.indexSource` 超时 `15s → 120s` 并做错误脱敏（不漏内网 URL）。
   - **日预算账本与截断计费**：`AiDailyBudgetService` `SETTLE_SCRIPT` 遇缺 key 不再写 `"0"`、`PRE_DEDUCT_SCRIPT` 取 `max(redis, dbBaseline)`、新增 `preDeductForDay` 消除跨北京时间零点竞态；HTTP 200 截断（`length`/`content_filter`）保持 `status='failed'`，记录真实已计费 token/费用并计入当日 ¥5 预算（同步更新 `client.py`/`types.py`、`AiStreamingService`、`AiWorkflowService`、`VideoExecutionSupport` 与 `ConnectionRepository`）。
   - **Python LLM 安全、OOM 防护与协议完备性**：拆出 `agent-python/app/llm/adapters/base.py` 彻底消除 `adapters/__init__.py` 循环依赖 Warning；`security.py` 实现 `SsrfPinnedAsyncTransport`（异步非阻塞 fail-closed DNS + 连接层 IP 绑定防重绑定，保留 TLS SNI），并与 Java `SsrfGuard` 同步封堵尾点域名、单标签主机、简写/八进制/十六进制 IPv4 及非法端口；`chat_completions.py` / `responses_api.py` / `_check_deepseek_balance` 强制响应字节上限（错误体 `8KB`、正文/SSE 流 `4MB`）并拦截 3xx 重定向；`dialects.py` + `client.py` 对远端错误与 `ai_usage_logs` 做 BYOK 密钥脱敏；修复流内 `error`、缺 `[DONE]` 提前断开、`response.cancelled`、空 `error.message` 与 VLM 兜底 token 估算（改用 `vlm_text_bytes`）。
2. **Ordo CI 与 `.veriloop/` 配置收口**：
   - `.github/workflows/ci.yml` 保持 `arch-check.mjs --strict` 与 `Run-0/veriloop@v0`（`v0.2.2`）双跑并更新版本注释；沉淀 `PIT-0005` / `PIT-0006` 坑卡、扩展 `cross-layer-contracts.md`（契约 #6/#7）与 `_index.yaml` 标签；清理 `.veriloop/reports/bench-video-audit` 与 `audit-bundle.json`。

## 验证证据（全部 ¥0）
- `backend-java` Maven 单测：**156 / 156 PASS**（新增 17 项回归测试覆盖锁、预算、SSE 截止、RAG 脱敏、SSRF、截断计费与线程池）。
- `agent-python` pytest：**100 / 100 PASS**（新增 7 项回归测试覆盖异步 SSRF IP 绑定、密钥脱敏、响应上限、流错误/取消、VLM token 估算与截断计费）。
- `node scripts/arch-check.mjs --strict`：**PASS**（203 源码文件，25 历史超限文件零增长，0 违例）。
- `veriloop check --full --base HEAD`：`gate-1-architecture` **0 error / 0 warning**（历史 2 条循环依赖 Warning 已清零）、`gate-5-rules` **0 error / 0 warning**、`gate-3-scope` 0 棘轮违例；仅 `gate-2-integrity` 提示未提交的受保护文件 `.github/workflows/ci.yml` 与 `.veriloop/rules/_index.yaml`（提交时带 `[guardrail-update]` 即可通过）。

## 未验证项（如实标明）
- 本轮未改动前端与 Node 渲染器，故未重跑 `frontend` build / `ui-check.mjs` / `render-worker-node` 测试；尚未重启本地守护进程（`:8080` / `:8001`）加载新代码；未做真实付费模型调用；所有改动暂留工作区未 `git commit` / `git push`，远端 GitHub Actions 首次运行待推送后观察。

## 下一步
- 1）审阅工作区 `git diff`，确认后使用带 `[guardrail-update]` 的 commit message 提交并按需推送以触发 GitHub Actions 5 Job 验证；2）按需重启本地 `backend-java` / `agent-python` 加载新护栏；3）后续按优先级消化剩余 15 条 P2 隐患（完整列表见 `.veriloop/reports/audit-guard-llm/aicr-latest.md`）。
