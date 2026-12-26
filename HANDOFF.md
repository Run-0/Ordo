# Ordo v2 交接卡（HANDOFF）

> 更新日期：2026-12-26 | 分支：`main`（本地基线提交 `b3fa182`；工作区已完成 Phase 1 工程护栏与模型连接层重构，待用户确认后提交）

## 当前状态
1. **已保底提交（`b3fa182`，未推送远程）**：完成 OpenAI Responses API 全栈支持与 Flyway `V16`、设置页独立新建渠道与去冗文案、视频主线定向重规划（`currentPlan` 增量演化）及防 8K 截断提示词优化。
2. **Phase 1 — 反“打补丁”工程护栏与一键体检脚本（工作区未提交）**：
   - 制度落盘：[AGENTS.md](file:///e:/ordo-v2/AGENTS.md)、[docs/dev-and-test.md](file:///e:/ordo-v2/docs/dev-and-test.md)、[docs/roadmap.md](file:///e:/ordo-v2/docs/roadmap.md) 确立 600 行单文件棘轮红线、同类 Bug 二次重构制度与行业参考留痕（LiteLLM / Vercel AI SDK / Cherry Studio / Anthropic / Dify）。
   - 新增零依赖体检脚本 [scripts/arch-check.mjs](file:///e:/ordo-v2/scripts/arch-check.mjs)（检查新文件 ≤600 行、超标老文件只减不增、前端 `v-html`/`innerHTML` 禁令及 `.env`/`temp/` 误暂存）。
3. **Phase 1 — 模型连接与协议层模块化拆分（3 个超千行文件全部压至 <600 行，对外接口 100% 兼容）**：
   - **Python `app/llm/`**：[client.py](file:///e:/ordo-v2/agent-python/app/llm/client.py)（1,627 → 524 行）拆为 `types.py`、`security.py`、`dialects.py`、`adapters/__init__.py`、`adapters/chat_completions.py`、`adapters/responses_api.py`，消除 3 份重复护栏与用量代码。
   - **前端 `settings/`**：[SettingsAiPane.vue](file:///e:/ordo-v2/frontend/src/components/settings/SettingsAiPane.vue)（1,520 → 515 行）拆出 `providerDialect.js`、`SettingsBudgetGuardCard.vue`、`SettingsAddProviderView.vue`、`SettingsModelPicker.vue`。
   - **Java `connection/service/`**：[ConnectionService.java](file:///e:/ordo-v2/backend-java/src/main/java/com/ordo/modules/connection/service/ConnectionService.java)（1,030 → 583 行）拆出 `ProviderStateStore.java` 与 `ProviderProbeSupport.java`。

## 验证证据（全部 ¥0）
- `node scripts/arch-check.mjs --strict`：**PASS**（176 个源码文件，0 棘轮违例、0 安全/XSS 违例；超标文件数由 34 降至 31）。
- `backend-java .\mvnw.cmd test`：**137/137 PASS**（0 失败，0 跳过）。
- `agent-python uv run pytest -q`：**91/91 PASS**（116.94s，含本地无头 Chrome E2E）。
- `frontend npm run build`：**PASS**（793ms，已输出至 `frontend/dist`）。

## 未验证项（如实标明）
- 尚未重跑无头浏览器回归 `node evaluation/ui-check.mjs`；尚未消耗真实 BYOK 额度验证线上模型调用；本地运行中的 `backend-java :8080` 与 `agent-python :8001` 守护进程尚未重启加载 Phase 1 重构后的后端代码（前端 `dist` 已生效）。

## 当前运行中的本地守护进程
- `backend-java`：`http://127.0.0.1:8080`（Flyway `v16`）| `agent-python`：`http://127.0.0.1:8001`

## 下一步
- 等用户确认是否提交 Phase 1 重构（`git commit`），随后按计划进入 **Phase 2**（拆分视频引擎核心：`scene_code_graph.py` / `storyboard_graph.py` 的 Prompt 模板、编排与校验解耦 + `useVideoStudio.js` 领域切片）。
