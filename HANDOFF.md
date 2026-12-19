# HANDOFF（精简交接卡 · 每次换新会话只覆盖此文件）

> **新 AI 开工铁律**：先读 [AGENTS.md](AGENTS.md) 与本文件，**禁止上来通读全库**；先定位局部文件再读，需要架构取舍与后续规划再按需查阅 [docs/roadmap.md](docs/roadmap.md)。

---

## 1. 当前基线与已完成成果

- **仓库状态**：`main` 分支（前次提交 `28f725d` 完成流式防超时、`V10` 协议方言/三态解耦与进度条横排修复）；本轮完成 **Part 1（`video_*` 解除输出 `max_tokens` 硬上限）+ Part 2（Java/Vue/Python 三端按域名自动识别自定义渠道 `thinkingDialect`，含百炼 `*.maas.aliyuncs.com`）** 并推送至 GitHub，等待真实模型 E2E 验收。
- **核心架构**：前端 Vue 3 + Naive UI → `backend-java`（Spring Boot 3.4.3 / JDK 17 / Flyway `V1`–`V10`，`:8080`）→ `agent-python`（FastAPI / LangGraph / Python 3.12 / RAG / TTS / 视频编排，`:8001`）→ `render-worker-node`（Node 22 + `@napi-rs/canvas` 原生 Skia + FFmpeg `rawvideo` 管道，`:8002`）。
- **本轮新增要点（基于 `28f725d`）**：
  - **Part 1（`video_*` 放开输出上限）**：`client.py` 新增 `_is_unbounded_video_task()`，对 `video_*` 任务默认不传 `max_tokens`（显式正整数透传，`< 1` 拦截）；非视频接口严守 `MAX_OUTPUT_TOKENS = 1_600`、`12000` 字节请求上限、并发锁、每日预算与 0 自动重试；截断日志与报错显示 `max_tokens=unbounded`，且 `reasoning_tokens >= 85%` 时追加思考耗尽提示。移除 `scene_code_graph.py`、`storyboard_graph.py`（3 处）、`style_compiler.py` 的硬编码 `max_output_tokens`，同步更新 [AGENTS.md](AGENTS.md) 与 [docs/dev-and-test.md](docs/dev-and-test.md)。
  - **Part 2（修复自定义渠道思考方言静默失效）**：核查库中 `custom-4f3553a1`（阿里云百炼）实际域名为 `ws-euzedvrwnwoyhez4.cn-beijing.maas.aliyuncs.com` 且原存为 `('off', 'none')`，导致 `_apply_thinking_mode` 静默跳过。已在 `PresetProviders.java`、`ConnectionService.java`、`SettingsAiPane.vue`、`client.py` 三端统一按**主机名精确或子域名匹配**推断方言（覆盖 `dashscope.aliyuncs.com`、`dashscope-intl.aliyuncs.com`、`maas.aliyuncs.com`、`deepseek.com`、`volces.com`、`bigmodel.cn`、`xiaomimimo.com`、`api.openai.com`，防路径伪造）；前端切到开启/关闭思考或打开已存官方域名渠道时自动填充方言，仍为 `none` 时显示橙色警告；Python 运行时遇到 `('off'|'on', 'none')` 亦按 `clean_base_url` 兜底发送对应参数。
- **前轮基线要点**：`28f725d`（流式 `180s`/`120s` 超时、`chat_stream` 剥离 `<think>`、`V10` 迁移、`.vp-stepper` 横排修复）、`8308655`（`V9` 与 16:9 提示词精简）、`9e531b4`（Batch 1–3）。
- **最新实测验证证据（均 `¥0` 本地/模拟）**：
  - `agent-python` `uv run pytest tests/test_llm_client.py tests/test_video_engine.py -q`：**19 passed**（`45.14s`）；覆盖 `video_*` 省略 `max_tokens`、非视频 `>1600` 拦截、域名兜底（含 `maas.aliyuncs.com` 与路径伪造拦截）、`max_tokens=unbounded` 与思考耗尽提示。
  - `backend-java` `.\mvnw.cmd test -B "-Dtest=ConnectionServiceTest,VideoServiceTest"`：**14/14 passed**（`BUILD SUCCESS`, `31.35s`）；补齐了 `ssrfGuard` mock 透传 stub 与 `inferThinkingDialect` / 保存自动补齐断言。
  - `frontend` `npm run build`：**PASS**（`✓ built in 1.33s`）。
  - 在线服务：`agent-python`（`:8001`）与 `backend-java`（`:8080`）已重启，`render-worker-node`（`:8002`）保持在线；`GET /api/health` 返回 `ok: true`（`postgres` `pgvector 1.0.0`、`redis`、`pythonAgent` 均 `up`），`GET /` 返回 HTTP `200`。
  - 数据库：`flyway_schema_history` 最新仍为 **`V10`**，`V1`–`V10` 零修改。
- **明确未验证项**：
  - 真实阿里云百炼模型端到端验收（设置页方言自动识别并保存、强制刷新后确认 4 步横排、点「生成第 1 段 30 秒样片」及全片导出 1080p MP4/SRT）；
  - 本轮未重跑 Java 全量 123 项、Python 全量及 `render-worker-node` `npm test`（前轮均通过）；`evaluation/ui-check.mjs` 无头回归与 WSL2 `docker compose up -d --build` 容器化验收待后续执行。

---

## 2. 核心目录与关键入口

- **架构与演进说明**：[docs/roadmap.md](docs/roadmap.md)
- **原生 Skia 渲染服务**：`render-worker-node/`（`server.mjs`, `core/lib.js`, `core/ctx_proxy.js`, `core/readcheck.js`, `core/sandbox_runner.mjs`）
- **Python 视频引擎**：`agent-python/app/video/`（`facts/`, `styles/`, `audio/`, `workflows/`, `router.py`, `renderer_client.py`）
- **Java 视频模块**：`backend-java/src/main/java/com/ordo/modules/video/` + `gateway/PythonVideoClient.java` + `db/migration/V3..V10`
- **前端视频工作台与设置**：`frontend/src/pages/VideoPage.vue` + `frontend/src/components/settings/SettingsAiPane.vue`

---

## 3. 绝对不能违反的反向约束

1. **视频模块红线**：`app/video/facts/` 禁止硬编码导入 `app/rag/`；`knowledgeMode`（`NONE`/`KB`）接口强校验；前端禁止直接执行 LLM JS；`render-worker-node` 严禁接入公网或持有 PG/Redis/OSS 密钥；非视频接口严守 `MAX_OUTPUT_TOKENS = 1_600`，`video_*` 任务不传 `max_tokens` 上限（由每日预算、并发锁、`12000` 字节请求上限与 0 自动重试保障费用安全）；16:9 未放行第 1 段样片前严禁触发第 2..N 段生成。
2. **全局既有红线**：严禁篡改已执行的 Flyway `V1`–`V10`；所有 SQL 严格按 `user_id` 隔离；`<n-modal>` 内层根元素不加 `v-if`；未经用户明确授权禁止 `git commit` / `git push`。

---

## 4. 下一步待办

1. 访问 `http://127.0.0.1:8080` 按 `Ctrl + F5` 强刷后，在 **设置 → 阿里云百炼** 确认方言自动显示为 `阿里云百炼 / Qwen（enable_thinking）` 并保存，再跑通 4 步视频真实模型 E2E 验收（含第 1 段 30s 样片与 1080p MP4/SRT 导出）。
2. 更新 `evaluation/ui-check.mjs` 适配四步视频页并在 WSL2 执行 `docker compose up -d --build` 容器化全栈验收。
