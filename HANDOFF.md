# HANDOFF（精简交接卡 · 每次换新会话只覆盖此文件）

> **新 AI 开工铁律**：先读 [AGENTS.md](AGENTS.md) 与本文件，**禁止上来通读全库**；先定位局部文件再读，需要架构取舍与后续规划再按需查阅 [docs/roadmap.md](docs/roadmap.md)。

---

## 1. 当前基线与已完成成果

- **仓库状态**：`main` 分支（前次提交 `81bb4a6` 完成 `video_*` 解除输出 `max_tokens` 硬上限与三端域名方言推断）；本轮修复 **沙箱模块顶层作用域缺少 `lib` / `mulberry32` 导致 `ReferenceError: lib is not defined` 的 Bug**，补回归单测并推送至 GitHub，等待真实模型 E2E 验收。
- **核心架构**：前端 Vue 3 + Naive UI → `backend-java`（Spring Boot 3.4.3 / JDK 17 / Flyway `V1`–`V10`，`:8080`）→ `agent-python`（FastAPI / LangGraph / Python 3.12 / RAG / TTS / 视频编排，`:8001`）→ `render-worker-node`（Node 22 + `@napi-rs/canvas` 原生 Skia + FFmpeg `rawvideo` 管道，`:8002`）。
- **本轮新增要点（基于 `81bb4a6`）**：
  - **`render-worker-node/core/sandbox_runner.mjs`**：`compileSceneInSandbox(code, { width = 1920, height = 1080, reserveSubtitleBand = false, styleMeta = null } = {})` 向顶层 `sandbox` 注入 `mulberry32` 与只读冻结对象 `lib = createLib({ width, height, reserveSubtitleBand, styleMeta })`（`createCanvas` 为 `null`，保持原有隔离边界；`render(..., lib, ...)` 仍由完整实例参数覆写）；`runSandboxJob` 编译时传入真实 `{ width, height, reserveSubtitleBand, styleMeta }`，消除 Prompt 要求顶层调用 `lib.mulberry32(seed)` / `lib.W` / `lib.H` 与沙箱矛盾的问题。
  - **`render-worker-node/tests/render_worker.test.mjs`**：新增回归单测 `compileSceneInSandbox injects top-level lib (W/H/mulberry32) and bare mulberry32`，验证顶层 `lib.mulberry32(42)`、`mulberry32(42)`、`lib.W * 0.5`、`lib.H * 0.5` 在独立编译（`1080x1920`）与 `runSandboxJob` QC（`1920x1080`）下均可正常编译并确定性通过质检。
- **前轮基线要点**：`81bb4a6`（`video_*` 默认不传 `max_tokens`、三端按域名推断 `thinkingDialect` 含百炼 `*.maas.aliyuncs.com`、橙色提示与 `max_tokens=unbounded` 日志）、`28f725d`（流式 `180s`/`120s` 超时、`<think>` 剥离、`V10`、`.vp-stepper` 横排）、`8308655`（`V9` 与 16:9 提示词精简）、`9e531b4`（Batch 1–3）。
- **最新实测验证证据（均 `¥0` 本地/模拟）**：
  - `render-worker-node` `npm test`（本轮）：**10/10 passed**（`19.4s`，含新增顶层 `lib`/`mulberry32` 回归用例）。
  - `agent-python` `test_llm_client.py` + `test_video_engine.py`（`81bb4a6`）：**19 passed**（`45.14s`）；`backend-java` `ConnectionServiceTest,VideoServiceTest`（`81bb4a6`）：**14/14 passed**；`frontend` `npm run build`（`81bb4a6`）：**PASS**（`1.33s`）。
  - 在线服务：`render-worker-node`（`:8002`）已重启生效，`agent-python`（`:8001`）与 `backend-java`（`:8080`）保持在线（`81bb4a6` 已验证 `/api/health` 全绿、`/` 返回 `200`）。
  - 数据库：`flyway_schema_history` 最新仍为 **`V10`**，`V1`–`V10` 零修改。
- **明确未验证项**：
  - 真实阿里云百炼模型端到端验收（设置页方言自动识别并保存、强刷确认 4 步横排、点「生成第 1 段 30 秒样片」及全片导出 1080p MP4/SRT）；
  - 本轮未重跑 Python/Java 单测（仅改 `render-worker-node`）及 Java 全量 123 项、Python 全量；`evaluation/ui-check.mjs` 无头回归与 WSL2 `docker compose up -d --build` 容器化验收待后续执行。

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
