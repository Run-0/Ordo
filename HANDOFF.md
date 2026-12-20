# HANDOFF（精简交接卡 · 每次换新会话只覆盖此文件）

> **新 AI 开工铁律**：先读 [AGENTS.md](AGENTS.md) 与本文件，**禁止上来通读全库**；先定位局部文件再读，需要架构取舍与后续规划再按需查阅 [docs/roadmap.md](docs/roadmap.md)。

---

## 1. 当前基线与已完成成果

- **仓库状态**：`main` 分支，近三次提交：`5fa7acb`（预览防裁切 + 局部微调 + `V11` 回退）→ `d193c6e`（分镜 JSON 清洗与解析失败重试）→ 本次提交（**视频全链路超时根治：单段代码生成改 `async: true` 后台任务 + SSE/轮询**）。在线服务已重启，等待真实模型 E2E 验收。
- **本次提交要点（基于 `d193c6e`）**：
  - **`VideoService.java`**：`regenerateSceneCode()` 支持 `async: true`——先校验 VLM 配置、插入 `video_jobs`（`SCENE_CODE`）、推送 `QUEUED/RUNNING/DONE/FAILED`，在 `videoJobExecutor` 后台执行并自动拼接全片预览，接口 <1s 返回 `{ jobId }`；默认 `async: false` 保持同步（供 `executeRenderProject` 等旧调用）。
  - **超时预算对齐**：`PythonVideoClient` `DEFAULT 240s / PLAN 420s / RENDER 900s`；`VideoProgressHub` SSE `900s`（25s 心跳）；前端 `useWorkbench.js` 视频长调用 `420s`、普通 AI 长调用 `180s`、SSE `900s`；`VideoPage.vue` 轮询 `360×2s`（容忍 5 次连续瞬时失败），根除原 `150s` `AbortController` 导致的「请求超时，请检查状态后重试」。
  - **`d193c6e` 要点**：`storyboard_graph.py` 新增 `_sanitize_llm_json()`（修复字符串内裸换行/未转义引号/`//` 注释/尾逗号）、`_format_json_parse_error()` 精确行列定位，16:9 分镜首轮解析失败自动带错重试 1 次。
  - **单测**：`VideoServiceTest.regenerateSceneCodeAsyncReturnsJobIdAndUpdatesDoneOrFailed`、`test_storyboard_json_sanitize_and_parse_error_retry`。
- **`5fa7acb` 要点**：
- **核心架构**：前端 Vue 3 + Naive UI → `backend-java`（Spring Boot 3.4.3 / JDK 17 / Flyway `V1`–`V11`，`:8080`）→ `agent-python`（FastAPI / LangGraph / Python 3.12 / RAG / TTS / 视频编排，`:8001`）→ `render-worker-node`（Node 22 + `@napi-rs/canvas` 原生 Skia + FFmpeg `rawvideo` 管道，`:8002`）。
  - **`render-worker-node/core/sandbox_runner.mjs`**：`renderMp4ViaPipe` 在 `renderScale !== 1` 时先于全分辨率离屏 `stageCanvas`（`1920×1080`）完成绘制（含字幕与淡入淡出），再高质量 `drawImage` 缩放到 `outCanvas`（`960×540`），避免场景调用 `ctx.setTransform(1,0,0,1,0,0)` 或读 `ctx.canvas.width` 导致只剩左上 1/4；`renderScale === 1` 保持零拷贝直出。
  - **`agent-python/app/llm/client.py`**：新增 `MAX_VIDEO_CODE_REQUEST_BYTES = 32_000` 与 `_resolve_max_request_bytes()`，仅 `video_scene_code*` 放宽至 `32_000` 字节；普通接口与 `video_vlm_qc` 文本载荷仍严守 `12_000` 字节。
  - **`agent-python/app/video/workflows/scene_code_graph.py`**：新增 `// [SEG N: start-end]` 区块注释规范、`SEARCH/REPLACE` 补丁解析（含未闭合检测与行尾空白容错，失配跳过无效沙箱并在下一轮强制整文件输出，末轮失配报 `422 SCENE_CODE_PATCH_FAILED` 保旧稿）、不截断 JS 的动态字节预算（超限直接清空 `existing_code` 并回退提示词），以及 `16:9` 按指令时间区间加权的 6 帧采样。
  - **`agent-python/app/video/router.py`**：`GenerateSceneCodeRequest` 透传 `existingCode`；每次生成产物写入独立子目录 `scenes/{sceneId}/v_{ver_tag}/...`，防止新版本覆盖旧预览视频/拼图导致回退失效。
  - **Flyway `V11` + Java 回退接口**：新增 `V11__video_scene_code_history.sql`（`video_scenes.code_history_json JSONB`）；`VideoRepository.java`、`VideoService.java`、`VideoController.java` 支持透传 `existingCode`、自动归档最近 5 版快照（返回前端的 `codeHistory` 仅含元信息）、新增 `POST /api/video/scenes/{sceneId}/rollback`（严格按 `user_id` 隔离，重签旧预览 URL 并自增 `code_version`）。
  - **`frontend/src/pages/VideoPage.vue`**：字幕时间轴卡片新增「微调此段」快捷按钮（补齐 `nextTick` 导入）；右侧拆为「局部微调并预览」「整段/单幕重新生成」「撤销 (N)」；空状态按钮显式传 `runRegenerateSceneCode(false)`；微调完成播放器自动 `seek` 至目标区间起始秒数。
  - **护栏文档与单测**：同步 `AGENTS.md` §5 与 `docs/dev-and-test.md`；补齐 `render_worker.test.mjs`、`test_llm_client.py`、`test_video_engine.py`（实际文件，原文档误写 `test_video_workflow.py`）、`VideoServiceTest.java`。
- **前轮基线要点**：`21d53f9`（沙箱顶层注入 `lib`/`mulberry32`）、`81bb4a6`（`video_*` 默认不传 `max_tokens` 与三端域名推断含 `*.maas.aliyuncs.com`）、`28f725d`（流式超时、`<think>` 剥离、`V10`、`.vp-stepper` 横排）。
- **最新实测验证证据（均 `¥0` 本地/模拟）**：
  - 本次：`backend-java` `.\mvnw.cmd test -B "-Dtest=VideoServiceTest"` **13/13 passed**；`frontend` `npm run build` **PASS**；重启 `:8080` 后 `/api/health` `ok: true`。`d193c6e`：`test_video_engine.py` **15 passed**。
  - 以下为 `5fa7acb` 时的结果：
  - `render-worker-node` `npm test`：**11/11 passed**（`22.2s`，含像素级防裁切回归用例）。
  - `agent-python` `uv run pytest tests/test_llm_client.py tests/test_video_engine.py -q`：**21 passed**（`60.5s`）。
  - `backend-java` `.\mvnw.cmd test -B "-Dtest=VideoServiceTest,ConnectionServiceTest"`：**15/15 passed**, `BUILD SUCCESS`（`32.9s`）。
  - `frontend` `npm run build`：**PASS**（`1.43s`）。
  - 在线服务与数据库：`render-worker-node`（`:8002`）、`agent-python`（`:8001`）、`backend-java`（`:8080`，托管最新 `frontend/dist/`）均已重启；`GET /api/health` 返回 `ok: true`（`postgres: up (pgvector 1.0.0)`、`redis: up`、`pythonAgent: up`），`/` 返回 `200`；`flyway_schema_history` 最新为 `('11', 'video scene code history', True)`，`code_history_json` 为 `jsonb`。
- **明确未验证项**：
  - 真实模型端到端验收（`Ctrl + F5` 强刷后验证分镜不再 `STORYBOARD_PARSE_ERROR`、单段生成返回 `jobId` 且进度条不再 150s 中断、预览居中无裁切、区间微调与 6 帧聚焦、播放器自动跳转、一键撤销恢复实际旧视频/拼图、整段重新生成及全片导出 1080p MP4/SRT）；
  - Java 全量（123+ 项）、Python 全量、`evaluation/ui-check.mjs` 无头回归与 WSL2 `docker compose up -d --build` 容器化验收。

---

## 2. 核心目录与关键入口

- **架构与演进说明**：[docs/roadmap.md](docs/roadmap.md)
- **原生 Skia 渲染服务**：`render-worker-node/`（`server.mjs`, `core/lib.js`, `core/ctx_proxy.js`, `core/readcheck.js`, `core/sandbox_runner.mjs`）
- **Python 视频引擎**：`agent-python/app/video/`（`facts/`, `styles/`, `audio/`, `workflows/`, `router.py`, `renderer_client.py`）
- **Java 视频模块**：`backend-java/src/main/java/com/ordo/modules/video/` + `gateway/PythonVideoClient.java` + `db/migration/V3..V11`
- **前端视频工作台与设置**：`frontend/src/pages/VideoPage.vue` + `frontend/src/components/settings/SettingsAiPane.vue`

---

## 3. 绝对不能违反的反向约束

1. **视频模块红线**：`app/video/facts/` 禁止硬编码导入 `app/rag/`；`knowledgeMode`（`NONE`/`KB`）接口强校验；前端禁止直接执行 LLM JS；`render-worker-node` 严禁接入公网或持有 PG/Redis/OSS 密钥；普通接口与 `video_vlm_qc` 文本严守 `12_000` 字节请求上限（仅 `video_scene_code*` 局部精修放宽至 `32_000` 字节）；非视频接口严守 `MAX_OUTPUT_TOKENS = 1_600`，`video_*` 不传 `max_tokens`（由每日预算、并发锁与 0 自动重试保障费用安全）；16:9 未放行第 1 段样片前严禁触发第 2..N 段生成。
2. **全局既有红线**：严禁篡改已执行的 Flyway `V1`–`V11`；所有 SQL 严格按 `user_id` 隔离；`<n-modal>` 内层根元素不加 `v-if`；未经用户明确授权禁止 `git commit` / `git push`。

---

## 4. 下一步待办

1. 访问 `http://127.0.0.1:8080` 按 `Ctrl + F5` 强刷后，完成 4 步视频真实模型 E2E 验收（预览无裁切、区间微调/自动跳转、撤销恢复旧画面、整段重写与 1080p MP4/SRT 导出）。
2. 更新 `evaluation/ui-check.mjs` 适配四步视频页并在 WSL2 执行 `docker compose up -d --build` 容器化全栈验收。
