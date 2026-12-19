# HANDOFF（精简交接卡 · 每次换新会话只覆盖此文件）

> **新 AI 开工铁律**：先读 [AGENTS.md](AGENTS.md) 与本文件，**禁止上来通读全库**；先定位局部文件再读，需要架构取舍与后续规划再按需查阅 [docs/roadmap.md](docs/roadmap.md)。

---

## 1. 当前基线与已完成成果

- **仓库状态**：`main` 分支（前次提交 `8308655` 完成 V9 服务商级 `thinkingMode` 与 16:9 提示词精简）；本轮完成 **Part 1–3：样片流式防超时 + `V10` 协议方言/三态开关解耦 + 剥离 `<think>` + 4 步进度条横排修复** 并推送至 GitHub，等待真实模型 E2E 验收。
- **核心架构**：前端 Vue 3 + Naive UI → `backend-java`（Spring Boot 3.4.3 / JDK 17 / Flyway `V1`–`V10`，`:8080`）→ `agent-python`（FastAPI / LangGraph / Python 3.12 / RAG / TTS / 视频编排，`:8001`）→ `render-worker-node`（Node 22 + `@napi-rs/canvas` 原生 Skia + FFmpeg `rawvideo` 管道，`:8002`）。
- **本轮新增要点（基于 `8308655`）**：
  - **Part 1（超时与流式防超时）**：`client.py` 新增 `_resolve_allowed_max_tokens` 与 `_resolve_timeout_sec`（`video_scene_code*` ≥ `180s`、分镜/概念/风格或开启思考/推理模型 ≥ `120s`、默认 `65s`），`_build_client(..., stream_mode=True)` 区分连接/分块读取超时；`chat_stream()` 支持任务白名单 `max_output_tokens` 及截断脱敏 `head`/`tail` 日志；`scene_code_graph.py` 切用 `chat_stream(..., max_output_tokens=6144)` 并在提取 JS 前剥离 `<think>...</think>`。
  - **Part 2（`V10` 协议方言 + 三态开关）**：新增 `V10__provider_thinking_dialect_and_mode.sql`，拆分 `thinking_dialect`（`none`/`dashscope`/`deepseek_object`/`openai_effort`）与 `thinking_mode`（`default`/`off`/`on`，全部预设统一默认 `default` 避免跨模型 400）；预设自动匹配方言（`Qwen→dashscope`、`DeepSeek/MiMo/Zhipu/Doubao→deepseek_object`、`OpenAI→openai_effort`）；透传 Java（`PresetProviders`/`Connection*`/`VideoService`/`Ai*Service`）→ Python（`client.py`/`video/router.py`/`workflows/router.py`）；`_PURE_REASONING_MODEL_RE` 防纯推理模型误传关闭参数；HTTP 400 命中思考参数时追加切回「跟随模型默认」提示；`SettingsAiPane.vue` 改为三态下拉 + 条件展开方言下拉。
  - **Part 3（UI 布局修复）**：`VideoPage.vue` `.vp-stepper` 增加 `flex-direction: row; justify-content: center;`，修复被 `.ios-card` 覆写导致 4 步竖排的问题。
- **前轮基线要点**：Batch 1–3（`9e531b4`：`4096`/`6144` 上限白名单、`extract_json_object`、`<=11,200B` 分级裁剪、`skipConcepts: true`、`is_infra_error` `503`、字幕带检测与自适应缩字、音效与临时目录清理）与 `V9` 截断安全摘要日志（`8308655`）。
- **最新实测验证证据（均 `¥0` 本地/模拟）**：
  - 数据库（只读核查）：PG `flyway_schema_history` 最新 **`V10`**（`provider thinking dialect and mode`, `success=True`）；`DeepSeek`/`Zhipu` 为 `(default, deepseek_object)`，自定义 `阿里云百炼` 为 `(default, none)`；`V1`–`V9` 零修改。
  - `frontend` `npm run build`：**PASS**（`✓ built in 1.05s`）；
  - `agent-python`：`test_llm_client.py` + `test_step8_streaming.py` + `test_video_engine.py`（补测 `chat_stream` + `<think>` 剥离 + 方言/三态/超时/400 提示）修测试桩后 **26/26 PASS**；`test_workflows_step7.py` **6/6 PASS**；
  - `backend-java` `.\mvnw.cmd test -B -Dtest=ConnectionServiceTest,VideoServiceTest`：**PASS**（`BUILD SUCCESS`）；
  - 在线服务：`agent-python`（`:8001`）与 `backend-java`（`:8080`）已重启，`render-worker-node`（`:8002`）在线，`GET /api/health` 全绿、`GET /` 返回 `200`。
- **明确未验证项**：
  - 真实模型手工验收（阿里云百炼切换多模型不报 400、视频工作台 4 步横排肉眼确认、点击「生成第 1 段 30 秒样片」及全片导出 1080p MP4/SRT）；
  - 本轮未重跑 Java 全量 123 项、Python 全量及 `render-worker-node` `npm test`（前轮均通过）；`evaluation/ui-check.mjs` 无头浏览器回归与 WSL2 `docker compose up -d --build` 容器化全栈实测待后续执行。

---

## 2. 核心目录与关键入口

- **架构与演进说明**：[docs/roadmap.md](docs/roadmap.md)
- **原生 Skia 渲染服务**：`render-worker-node/`（`server.mjs`, `core/lib.js`, `core/ctx_proxy.js`, `core/readcheck.js`, `core/sandbox_runner.mjs`）
- **Python 视频引擎**：`agent-python/app/video/`（`facts/`, `styles/`, `audio/`, `workflows/`, `router.py`, `renderer_client.py`）
- **Java 视频模块**：`backend-java/src/main/java/com/ordo/modules/video/` + `gateway/PythonVideoClient.java` + `db/migration/V3..V10`
- **前端视频工作台**：`frontend/src/pages/VideoPage.vue` + `frontend/src/composables/useWorkbench.js`

---

## 3. 绝对不能违反的反向约束

1. **视频模块红线**：`app/video/facts/` 禁止硬编码导入 `app/rag/`；`knowledgeMode`（`NONE`/`KB`）接口强校验；前端禁止直接执行 LLM JS；`render-worker-node` 严禁接入公网或持有 PG/Redis/OSS 密钥；Token 上限白名单：`video_scene_code*` ≤ `6144`，`video_storyboard*`/`video_concepts*`/`video_style_compile*` ≤ `4096`，其余严守 `1600`；16:9 未放行第 1 段样片前严禁触发第 2..N 段生成。
2. **全局既有红线**：严禁篡改已执行的 Flyway `V1`–`V10`；所有 SQL 严格按 `user_id` 隔离；`<n-modal>` 内层根元素不加 `v-if`；未经用户明确授权禁止 `git commit` / `git push`。

---

## 4. 下一步待办

1. 在 `http://127.0.0.1:8080` 用真实模型跑通 4 步 E2E 验收（找具象形象 / 跳过形象分镜 / 改字幕出首段 30s 样片与双套 6 帧拼图 / 放行全片与导出 MP4/SRT）。
2. 更新 `evaluation/ui-check.mjs` 适配四步视频页并在 WSL2 执行 `docker compose up -d --build` 容器化全栈验收。
