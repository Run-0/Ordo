# Ordo v2 交接卡（HANDOFF）

> 更新日期：2026-12-26 | 分支：`main`（本地含 `277cd26` 及本轮 Responses API / 定向重规划 / 防 8K 截断保底提交；尚未推送远程）

## 当前状态
1. **前期基线（已推送 `origin/main` `76d02b3` + 本地 `277cd26`）**：完成 V5/V6 HTML+SVG 视频引擎、分句硬锁微调、5 档时长、10 张镜头配方卡、无头浏览器瘦身与 `V15` 加固；`277cd26` 修复 Linux/macOS 下 `AF_UNIX` 108B 路径回退及 0-Token 模板标点截断。
2. **OpenAI Responses API 全栈支持与 Flyway `V16`**：
   - 新增 `V16__provider_api_protocol.sql` 持久化渠道协议字段 `api_protocol`（`openai_chat` / `openai_responses`），`SsrfGuard` 与 `client.py` 自动识别并去除末尾 `/responses` 路径；
   - `agent-python` 完整支持 `/responses` SSE 流式与 JSON 响应、多模态图输入、`reasoning.effort` 及 Codex/GPT-5 中转站兼容，保留所有字节/Token/余额/0 重试护栏；
   - 设置页 [SettingsAiPane.vue](file:///e:/ordo-v2/frontend/src/components/settings/SettingsAiPane.vue) 改为独立的「添加自定义渠道」视图并精简冗余小字文案。
3. **视频主线定向重规划（`currentPlan` 增量演化）**：
   - 论点页输入想法后点「重新规划」自动识别为基于当前屏幕方案（含未保存手改）定向改写，不拉黑未锁卡片且不注入无关随机透镜；空框重规划保留防重复重抽；
   - 移除硬编码商业/KPI 透镜为题材中立透镜，持久化 `lastDirectionHint` 并在「生成分镜 →」透传（含未先点重规划的框内想法）。
4. **防 8K 截断与清晰上限诊断**：
   - 收紧 `scene_code_graph.py` 与 `shot_recipes.py`（`geometry_proof`/`editorial_infographic`/`timeline_journey`/`whiteboard_sketch`）：强制唯一共享底轨舞台 + 轻量分句覆层（≤35 行）+ JS 循环生成网格，目标 `160–320` 行 / `≤12KB`；
   - `client.py` 在 `finish_reason=length` 且 `max_tokens=unbounded` 时输出明确的白话模型上限提示。

## 验证证据（全部 ¥0）
- `backend-java .\mvnw.cmd test`：**141/141 PASS**（25 测类，0 失败，含 `SsrfGuardTest`/`ConnectionServiceTest`/`ConnectionControllerTest`/`VideoServiceTest` 新增用例）。
- `agent-python uv run pytest -q`：**91/91 PASS**（`152.42s`，含 `test_llm_client.py` Responses API & 提示用例与 `test_video_engine.py` 定向重规划/防膨胀用例）。
- `frontend npm run build`：**PASS**（`4.48s`，0 警告）。
- 本地实机联调：Flyway `V16` 迁移成功，`GET http://127.0.0.1:8080/api/health` 全部组件 `up`（`mailMode: smtp`）。

## 未验证项（如实标明）
- 尚未消耗真实 BYOK 模型额度实跑第 2 段防 8K 截断、定向重规划与 Codex Responses API 中转站；尚未重跑无头浏览器 `evaluation/ui-check.mjs`。

## 当前运行中的本地守护进程
- `backend-java`：`http://127.0.0.1:8080`（Flyway `v16`）| `agent-python`：`http://127.0.0.1:8001`

## 下一步（已获用户批准的规范化演进路线）
- 即将启动 **Phase 1**：落盘「防打补丁」工程护栏与一键架构体检脚本（`AGENTS.md` / `docs/dev-and-test.md` / `docs/roadmap.md` / `scripts/arch-check.mjs`），并将超长模块拆解为规范架构（`app/llm/client.py` 协议适配器拆分、`SettingsAiPane.vue` 拆子组件、`ConnectionService.java` 拆职责服务）。
