# HANDOFF（精简交接卡 · 每次换新会话只覆盖此文件）

> **新 AI 开工铁律**：先读 [AGENTS.md](AGENTS.md) 与本文件，**禁止上来通读全库**；先定位局部文件再读，需要架构取舍与后续规划再按需查阅 [docs/roadmap.md](docs/roadmap.md)。

---

## 1. 当前基线与已完成成果

- **仓库状态**：`main` 分支，已完成**全新 Ordo V2 视频引擎（Phase 1 + Phase 2 + 电影导演系统 + 整片 30fps 瞬拼预览 + 导出下拉框）**全栈落地与回归。
- **核心架构**：前端 Vue 3 + Naive UI → `backend-java`（Spring Boot 3.4.3 / JDK 17 / Flyway `V1`–`V6`，`:8080`）→ `agent-python`（FastAPI / LangGraph / Python 3.12 / RAG / TTS / 视频编排，`:8001`）→ `render-worker-node`（Node 22 + `@napi-rs/canvas` 原生 Skia + FFmpeg `rawvideo` 管道，`:8002`）。
- **核心闭环与本次电影级导演升级**：
  - **`render-worker-node/`**：同构确定性 `core/lib.js`（全套动画数学/缓动函数 `clamp01`/`smoothstep`/`easeOutCubic` 等同时注入 `lib` 与 `vm` 沙箱全局，根治 `clamp01 is not a function` 报错；新增对标 `vibe-knowledge-film` 的三层视差舞台 `drawParallaxStage`、色块角色剪影 `drawSilhouetteFigure`、无框极简电影单行字幕 `drawCinemaCaption` 及 `withCamera`/`drawSpotlight`/`drawKineticHeadline`）、防作弊 `ctx_proxy.js`、`readcheck.js`（像素对比度 `LOW_TEXT_CONTRAST` + 主视觉覆盖率 `LOW_VISUAL_DENSITY`）、短生命周期 `vm` 沙箱与内网 RPC `server.mjs`。
  - **`agent-python/app/video/`**：深度对齐 `HeyChengC/vibe-knowledge-film`「夜曲/寓言」双母版与 80% 纯净画面文法（中间幕去顶部标题盒，仅开场/收尾出大字；分镜接口接收 `styleName`/`styleMeta` 杜绝暖纸写错成纯黑空间）；`style_compiler.py` 支持 12,000 字 `lemo-opuscar` `STYLE.md` 导入与智能提炼；`client.py` 仅对 `video_scene_code*` 放宽至 `3200` tokens；`/projects/preview-mux` 支持 1 秒 `-c:v copy` 无损瞬拼 30fps 整片预览。
  - **`backend-java/`**：Flyway `V3`–`V6`（`V6` 新增 `video_projects.preview_video_url`、`video_scenes.shot_type`/`camera_move` 并更新内置电影风元数据）；新增 `POST /api/video/projects/{id}/preview-full` 并在批量生成/单幕重绘后自动刷新整片预览；异步任务 + SSE 进度推送 + 2 小时 HMAC-SHA256 签名媒体流。
  - **`frontend/`**：`VideoPage.vue` 上线中栏 **「单幕预览 / 整片预览」** 切换（支持 30fps 1 秒瞬拼与 1080p 成片播放）、顶栏收口为单一 **「导出 MP4 ▾」** 组合下拉按钮（默认 60fps MP4，下拉含 30fps MP4 / 下载 MP4 / 下载 SRT）、分镜卡显示景别徽标、支持 12,000 字 `STYLE.md` 导入与项目/自定义风格/自定义配乐删除。
- **最新回归验证证据（全部 `¥0` 真实模型花费）**：
  - `render-worker-node` `npm test`：**7/7 PASS**（含 `LOW_TEXT_CONTRAST` 与导演镜头安全区验证）；
  - `agent-python` `uv run pytest -q`：**61/61 PASS**（含 12k 长风格文档编译、3200 tokens 白名单护栏等）；
  - `backend-java` `.\mvnw.cmd test`：**BUILD SUCCESS**（含 9/9 `VideoServiceTest`）；
  - `frontend` `npm run build`：**PASS**（`✓ built in 1.91s`）；
  - 实时 WSL2 PG 16 + Redis 7 + 3 端应用服务已重启并验证 Flyway `V1`–`V6` 迁移与 `/api/health` 全绿。
- **明确未验证项**：
  - `evaluation/ui-check.mjs` 尚未适配新版视频页选择器并跑无头回归；
  - 尚未在 WSL2 容器内全栈 `docker compose up -d --build` 实测容器化 `render-worker-node` 联调；
  - 新版电影导演系统（`shotType` + `withCamera` + 像素对比度门禁 + 整片 30fps 预览）等待用户在 `http://127.0.0.1:8080` 用真实模型重新生成测试验收。

---

## 2. 核心目录与关键入口

- **架构与演进说明**：[docs/roadmap.md](docs/roadmap.md)
- **原生 Skia 渲染服务**：`render-worker-node/`（`server.mjs`, `core/lib.js`, `core/readcheck.js`, `core/sandbox_runner.mjs`）
- **Python 视频引擎**：`agent-python/app/video/`（`facts/`, `styles/`, `audio/`, `workflows/`, `router.py`）
- **Java 视频模块**：`backend-java/src/main/java/com/ordo/modules/video/` + `db/migration/V3..V6`
- **前端视频工作台**：`frontend/src/pages/VideoPage.vue` + `frontend/src/composables/useWorkbench.js`

---

## 3. 绝对不能违反的反向约束

1. **视频模块红线**：`app/video/facts/` 禁止硬编码导入 `app/rag/`；`knowledgeMode`（`NONE`/`KB`）接口强校验；前端禁止直接执行 LLM JS；`render-worker-node` 严禁接入公网或持有 PG/Redis/OSS 密钥；仅 `video_scene_code*` 允许 `3200` tokens 上限，其他 LLM 调用严守 `1600` tokens。
2. **全局既有红线**：严禁篡改已执行的 Flyway `V1`–`V6`；所有 SQL 严格按 `user_id` 隔离；`<n-modal>` 内层根元素不加 `v-if`；未经用户明确授权禁止 `git commit` / `git push`。

---

## 4. 下一步待办

1. 用户在 `http://127.0.0.1:8080` 新建视频实测电影导演镜头系统、30fps 整片预览与「导出 MP4 ▾」下拉导出体验。
2. 收到用户后续提供的 `lemo-opuscar` / 自定义 `STYLE.md` 后，按需批量内置（新增 `V7` 迁移）。
3. 更新 `evaluation/ui-check.mjs` 视频页断言并跑无头回归，以及在 WSL2 中执行 `docker compose up -d --build` 容器化全栈验收。
