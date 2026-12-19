# HANDOFF（精简交接卡 · 每次换新会话只覆盖此文件）

> **新 AI 开工铁律**：先读 [AGENTS.md](AGENTS.md) 与本文件，**禁止上来通读全库**；先定位局部文件再读，需要架构取舍与后续规划再按需查阅 [docs/roadmap.md](docs/roadmap.md)。

---

## 1. 当前基线与已完成成果

- **仓库状态**：`main` 分支（前次提交 `9e531b4` 完成 V3 Batch 1–3 修复）；本轮新增 **服务商级深度思考控制（`V9`）+ 精简 16:9 场景代码提示词 + 截断安全摘要日志**，正在进行真实模型 4 步手工 E2E 验收。
- **核心架构**：前端 Vue 3 + Naive UI → `backend-java`（Spring Boot 3.4.3 / JDK 17 / Flyway `V1`–`V9`，`:8080`）→ `agent-python`（FastAPI / LangGraph / Python 3.12 / RAG / TTS / 视频编排，`:8001`）→ `render-worker-node`（Node 22 + `@napi-rs/canvas` 原生 Skia + FFmpeg `rawvideo` 管道，`:8002`）。
- **本轮新增要点**：
  - **服务商级 `thinkingMode`（`V9__provider_thinking_mode.sql`）**：在 `user_providers` 新增 `thinking_mode`（`default` / `off_enable_thinking` / `off_thinking_disabled` / `off_reasoning_effort`），内置预设默认保持原行为（`DeepSeek`/`MiMo`→`off_thinking_disabled`，`Qwen`→`off_enable_thinking`，自定义渠道→`default`）；透传 `ConnectionController`/`ConnectionService`/`ConnectionRepository`/`AiStreamingService`/`AiWorkflowService`/`VideoService` → Python `video/router.py`、`workflows/router.py`、`llm/client.py`；删除 `client.py` 域名/模型硬编码正则（仅对纯推理模型 `reasoner`/`r1`/`qwq`/`-thinking` 自动跳过关闭）；`SettingsAiPane.vue` 新增「深度思考控制」下拉框。
  - **16:9 代码截断治理（守住 `6144` 上限）**：`scene_code_graph.py` 精简 16:9 提示词（目标 120–220 行、少注释、循环/公式替代冗长字面量数组，不再重复抄写 `SUBTITLES`，改用渲染器注入的 `defaultSubtitles`）；`client.py` 截断报错补充 `reasoning_tokens`（服务端返回时），并在服务端 `WARN` 日志记录脱敏 `head`/`tail` 各 120 字符摘要。
- **前轮 Batch 1–3 修复要点**：
  - **Batch 1**：`MAX_VIDEO_PLAN_OUTPUT_TOKENS = 4_096`、`video_scene_code*` `6_144`、`extract_json_object`、`_safe_float`、`<=11,200B` 分级裁剪、`skipConcepts: true`、`is_infra_error` → `503`、Java/Node 超时与 SSE 心跳对齐。
  - **Batch 2**：`lib.js` `defaultSubtitles` 与 16:9 单行自适应缩字、`sandbox_runner.mjs` 词法级 `stripJsComments`/TypedArray/`Path2D`/防 `EPIPE`、`readcheck.js` 字幕带污染检测、`VideoPage.vue` 4 步状态与防僵尸项目。
  - **Batch 3**：`VideoService` VLM 前置校验/父 Job 复用/`QC_WARN` 白名单、`mux.py` 跳过 `silent`/`none`/空串音效、`scene_templates.py` `pivotY=700` 防压字幕带、`router.py` `finally` 清理临时目录。
- **最新实测验证证据（均 `¥0` 本地/模拟）**：
  - 数据库：Flyway 迁移新增 `V9`（`V1`–`V8` 零修改），重启 `backend-java` 后核查生效；
  - `agent-python` `uv run pytest -q`：**66/66 PASS**（51.2s）；
  - `backend-java` `.\mvnw.cmd test -B`：**123/123 PASS**（`BUILD SUCCESS`，53.2s）；
  - `frontend` `npm run build`：**PASS**（`✓ built in 954ms`）；
  - `render-worker-node` `npm test`（本轮未改此目录）：前轮 **9/9 PASS**。
- **明确未验证项**：
  - 自定义「阿里云百炼」渠道在 UI 选定 `off_enable_thinking` 后重跑第 3 步 `video_scene_code_try1`（以及后续 4 步真实模型全链路）；
  - `evaluation/ui-check.mjs` 无头浏览器回归与 WSL2 `docker compose up -d --build` 容器化全栈实测。

---

## 2. 核心目录与关键入口

- **架构与演进说明**：[docs/roadmap.md](docs/roadmap.md)
- **原生 Skia 渲染服务**：`render-worker-node/`（`server.mjs`, `core/lib.js`, `core/ctx_proxy.js`, `core/readcheck.js`, `core/sandbox_runner.mjs`）
- **Python 视频引擎**：`agent-python/app/video/`（`facts/`, `styles/`, `audio/`, `workflows/`, `router.py`, `renderer_client.py`）
- **Java 视频模块**：`backend-java/src/main/java/com/ordo/modules/video/` + `gateway/PythonVideoClient.java` + `db/migration/V3..V9`
- **前端视频工作台**：`frontend/src/pages/VideoPage.vue` + `frontend/src/composables/useWorkbench.js`

---

## 3. 绝对不能违反的反向约束

1. **视频模块红线**：`app/video/facts/` 禁止硬编码导入 `app/rag/`；`knowledgeMode`（`NONE`/`KB`）接口强校验；前端禁止直接执行 LLM JS；`render-worker-node` 严禁接入公网或持有 PG/Redis/OSS 密钥；Token 上限白名单：`video_scene_code*` ≤ `6144`，`video_storyboard*`/`video_concepts*`/`video_style_compile*` ≤ `4096`，其余严守 `1600`；16:9 未放行第 1 段样片前严禁触发第 2..N 段生成。
2. **全局既有红线**：严禁篡改已执行的 Flyway `V1`–`V9`；所有 SQL 严格按 `user_id` 隔离；`<n-modal>` 内层根元素不加 `v-if`；未经用户明确授权禁止 `git commit` / `git push`。

---

## 4. 下一步待办

1. 在 `http://127.0.0.1:8080` 用真实模型跑通 4 步 E2E 验收（找具象形象 / 跳过形象分镜 / 改字幕出首段 30s 样片与双套 6 帧拼图 / 放行全片与导出 MP4/SRT）。
2. 更新 `evaluation/ui-check.mjs` 适配四步视频页并在 WSL2 执行 `docker compose up -d --build` 容器化全栈验收。
