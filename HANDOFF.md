# HANDOFF（精简交接卡 · 每次换新会话只覆盖此文件）

> **新 AI 开工铁律**：先读 [AGENTS.md](AGENTS.md) 与本文件，**禁止上来通读全库**；先定位局部文件再读，需要架构取舍与后续规划再按需查阅 [docs/roadmap.md](docs/roadmap.md)。

---

## 1. 当前基线与已完成成果

- **仓库状态**：`main` 分支（前一已推提交 `2f0bce5` 为 V3 16:9 电影引擎升级）；当前已完成 **V3 全链路 Bug 修复（Batch 1–3）并推送至 GitHub**，等待真实模型 4 步手工 E2E 验收。
- **核心架构**：前端 Vue 3 + Naive UI → `backend-java`（Spring Boot 3.4.3 / JDK 17 / Flyway `V1`–`V8`，`:8080`）→ `agent-python`（FastAPI / LangGraph / Python 3.12 / RAG / TTS / 视频编排，`:8001`）→ `render-worker-node`（Node 22 + `@napi-rs/canvas` 原生 Skia + FFmpeg `rawvideo` 管道，`:8002`）。
- **本轮 Batch 1–3 修复要点**：
  - **Batch 1（P0 截断 / 字节 / 跳过概念 / 超时）**：`client.py` 新增 `MAX_VIDEO_PLAN_OUTPUT_TOKENS = 4_096`（覆盖 `video_storyboard*`/`video_concepts*`/`video_style_compile*`），保留 `video_scene_code*` `6_144` 上限；仅官方域名（`api.deepseek.com`/`api.xiaomimimo.com`）注入 `thinking: disabled`；截断报错透出 `finish_reason`/`completion_tokens`/`max_tokens`；同步 `AGENTS.md` §5、`docs/dev-and-test.md`、`test_llm_client.py`。`storyboard_graph.py`/`scene_code_graph.py`/`style_compiler.py`/`router.py` 新增 `extract_json_object`（去 `<think>` + 括号配平）、`_safe_float`、`<=11,200B` UTF-8 分级裁剪、`segmentOrder` 排序、`validationWarnings` 透传、`finally` 收集 `usage_records`、端到端 `skipConcepts: true`（跳过 1A 不再偷调概念 LLM）；`renderer_client.py` 标记 `is_infra_error=True` 使基础设施故障直返 `503 RENDER_WORKER_UNAVAILABLE`。Java/Node 对齐超时（`180s`/`240s`/`360s`、锁租约 `360L`、SSE `600s` + 25s 心跳、422 `detail` 回退、30/60fps 统一公式）。
  - **Batch 2（P0/P1 渲染 / 质检 / 工作台）**：`lib.js` 支持 `defaultSubtitles` 运行时覆盖、16:9 底部字幕单行自适应缩字（45→42→38px，超长双行上移 `H*0.84`），移除暴露给 LLM 的 `applySegmentFade`；`sandbox_runner.mjs` 新增词法级 `stripJsComments`、补齐 `Error`/`RegExp`/`Symbol`/TypedArray/`Path2D`、`ff.stdin.on('error')` 防 `EPIPE`、主题色淡入淡出、精确 `midSampleIndex`、`fileURLToPath` `isMain`；`ctx_proxy.js` 补记 `color`；`readcheck.js` 对齐 `midSampleIndex`、改进 `measureSubtitleBandPollution`（四角+底部 `98.5%`+垂直边缘）并更新 `FREEZE_FRAME` 文案。`VideoPage.vue` 建项后立即挂接防僵尸项目、跳过形象传 `skipConcepts: true`、`awaitVideoJob` 补进度文案与超时抛错、前后端收紧 `firstSceneHasPreview` 只认 `previewClipUrl`、明确 4 步状态、状态自愈与 `startNewProject()` 重置（保留已核实存在的 `GET /api/tts/voices`）。
  - **Batch 3（P1/P2 健壮性与清理）**：`VideoRepository.updateProjectStyle` 仅从 `RENDERED` 回退；`VideoService` 将 VLM 校验前置到 `insertJob` 前、状态白名单降级 `QC_WARN`、`generateSceneCodeInternal(..., parentJobId)` 复用父 Job、`worldPreset` 回退、统一签名 URL、`timingWarning`/`previewWarning` WARN 日志。Python `mux.py` 跳过 `silent`/`none`/空串音效（修 `ev.get("type") or "tick"` 漏网）、超 36 个均匀抽样、`voice_concat.txt` 单引号转义；`scene_templates.py` `narrated` 省略 `drawCinemaSubtitle`、锚定 `pivotY=700` 防特写压入字幕带；`builtins.py`/`no_kb_provider.py` 清理 V2/PPT 残留描述；`router.py` 各端点 `finally` 清理临时 `work_dir`。
- **最新实测验证证据（均 `¥0` 本地/模拟）**：
  - 数据库（只读核查）：PG `flyway_schema_history` 最新 **`V8`**（`video audio mode cinema sfx`, `success=True`），`video_projects_audio_mode_check` 已允许 `cinema_sfx`；`V1`–`V8` 零修改。
  - `render-worker-node` `npm test`：**9/9 PASS**（25.7s）；
  - `agent-python` `uv run pytest -q`：**65/65 PASS**（50.6s）；
  - `backend-java` `.\mvnw.cmd test -B`：**122/122 PASS**（`BUILD SUCCESS`，55.0s，含 `VideoServiceTest` 11/11）；
  - `frontend` `npm run build`：**PASS**（`✓ built in 1.83s`）。
- **明确未验证项**：
  - 真实模型 4 步手工 E2E 验收（立题找具象形象 → 跳过形象出分镜 → 改字幕出首段 30 秒样片与双套 6 帧拼图 → 放行全片与导出 1080p MP4/SRT）；
  - `evaluation/ui-check.mjs` 无头浏览器回归与 WSL2 `docker compose up -d --build` 容器化全栈实测。

---

## 2. 核心目录与关键入口

- **架构与演进说明**：[docs/roadmap.md](docs/roadmap.md)
- **原生 Skia 渲染服务**：`render-worker-node/`（`server.mjs`, `core/lib.js`, `core/ctx_proxy.js`, `core/readcheck.js`, `core/sandbox_runner.mjs`）
- **Python 视频引擎**：`agent-python/app/video/`（`facts/`, `styles/`, `audio/`, `workflows/`, `router.py`, `renderer_client.py`）
- **Java 视频模块**：`backend-java/src/main/java/com/ordo/modules/video/` + `gateway/PythonVideoClient.java` + `db/migration/V3..V8`
- **前端视频工作台**：`frontend/src/pages/VideoPage.vue` + `frontend/src/composables/useWorkbench.js`

---

## 3. 绝对不能违反的反向约束

1. **视频模块红线**：`app/video/facts/` 禁止硬编码导入 `app/rag/`；`knowledgeMode`（`NONE`/`KB`）接口强校验；前端禁止直接执行 LLM JS；`render-worker-node` 严禁接入公网或持有 PG/Redis/OSS 密钥；Token 上限白名单：`video_scene_code*` ≤ `6144`，`video_storyboard*`/`video_concepts*`/`video_style_compile*` ≤ `4096`，其余严守 `1600`；16:9 未放行第 1 段样片前严禁触发第 2..N 段生成。
2. **全局既有红线**：严禁篡改已执行的 Flyway `V1`–`V8`；所有 SQL 严格按 `user_id` 隔离；`<n-modal>` 内层根元素不加 `v-if`；未经用户明确授权禁止 `git commit` / `git push`。

---

## 4. 下一步待办

1. 在 `http://127.0.0.1:8080` 用真实模型跑通 4 步 E2E 验收（找具象形象 / 跳过形象分镜 / 改字幕出首段 30s 样片与双套 6 帧拼图 / 放行全片与导出 MP4/SRT）。
2. 更新 `evaluation/ui-check.mjs` 适配四步视频页并在 WSL2 执行 `docker compose up -d --build` 容器化全栈验收。
