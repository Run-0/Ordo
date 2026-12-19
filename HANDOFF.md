# HANDOFF（精简交接卡 · 每次换新会话只覆盖此文件）

> **新 AI 开工铁律**：先读 [AGENTS.md](AGENTS.md) 与本文件，**禁止上来通读全库**；先定位局部文件再读，需要架构取舍与后续规划再按需查阅 [docs/roadmap.md](docs/roadmap.md)。

---

## 1. 当前基线与已完成成果

- **仓库状态**：`main` 分支（最新已推提交 `27744d3` 为 V2 视频引擎）；当前工作区已完成 **Ordo 视频引擎 V3 升级（16:9 纯无旁白代码知识短片 · 连续长段 + 两阶段找具象形象 + 6144 无拘束手绘 + 6 帧无字幕 VLM 盲测 + 30 秒样片门禁）**，待用户真实模型验收后再决定提交。
- **核心架构**：前端 Vue 3 + Naive UI → `backend-java`（Spring Boot 3.4.3 / JDK 17 / Flyway `V1`–`V8`，`:8080`）→ `agent-python`（FastAPI / LangGraph / Python 3.12 / RAG / TTS / 视频编排，`:8001`）→ `render-worker-node`（Node 22 + `@napi-rs/canvas` 原生 Skia + FFmpeg `rawvideo` 管道，`:8002`）。
- **本次 V3 升级（M1–M4 全部落地）**：
  - **M1 渲染器与电影音效底座**：`render-worker-node` 默认 `1920×1080`（兼容历史 `9:16`），新增 `drawRadialGlow`、`drawPathProgress`、`drawCinemaSubtitle`（支持 `center_blank` 与底部 80%–95% 严锁及无字幕留白空档）、`withCamera` `0.25x–4.0x` 大幅推拉、段首尾 `0.35s` 黑场淡入淡出（全程维持 `<1s -c:v copy` 无损瞬拼与 0ms SRT 漂移）、双套 6 帧 3×2 接触表（含字幕 + 隐藏字幕盲测版）、`SUBTITLE_BAND_POLLUTION` 与 `HERO_SCALE_TOO_SMALL` 硬质检；`sfx.py`/`mux.py` 新增 `click`/`riser`/`reveal`/`bass_drop`、`-28dBFS` 空间底噪及 `subtitles[]` SRT 导出。
  - **M2 两阶段导演 + 6144 手绘 + 盲测闭环**：`AGENTS.md` / `docs/dev-and-test.md` / `client.py` 仅对 `video_scene_code*` 放宽至 `6144` tokens（并为 `video_vlm_qc` 隔离图像载荷限额，文本仍守 12KB）；新增 `POST /internal/video/concepts`（Node 1A 找日常具象物 + 自动推荐 `nocturne`/`fable`）、PPT 词静态门禁、150–350 行从零精绘 Prompt、无字幕 6 帧 VLM 盲测 4 问与最多 3 轮定向精修。
  - **M3 Flyway `V7`–`V8` 与 Java 样片门禁/VLM 透传**：`V7__video_cinema_16x9_segments.sql` 将新行默认值升级为 `16:9` / `cinema_sfx` 并新增 `world_preset`/`concept_metaphors_json`/`sample_approved`/`subtitles_json`/`draw_mode`/`sample_times_json`/`contact_sheet_url`/`blind_contact_sheet_url`，`V8__video_audio_mode_cinema_sfx.sql` 补齐 `video_projects_audio_mode_check` 约束允许 `cinema_sfx`；新增 `concepts`（POST/PUT）与 `sample-approve` 接口、16:9 未放行第 1 段样片前拦阻第 2..N 段生成（`409 SAMPLE_APPROVAL_REQUIRED`）、复用 `ConnectionService` BYOK 加密体系的可选 VLM 透传与记账。
  - **M4 前端四步导演工作台**：`VideoPage.vue` 上线四步条（1 找具象形象可编辑卡片 → 2 连续段落字幕时间轴 → 3 首段 30 秒样片与含/无字幕 6 帧拼图验收门禁 → 4 全片预览与导出 MP4 ▾）、16:9 宽屏播放器及顶栏可选审片视觉模型下拉。
- **最新自动化验证证据（均 `¥0` 成本）**：
  - `render-worker-node` `npm test`：**8/8 PASS**；
  - `agent-python` `uv run pytest tests/test_video_engine.py -v`：**10/10 PASS**；
  - `backend-java` `.\mvnw.cmd test`：**PASS**；
  - `frontend` `npm run build`：**PASS**（`✓ built in 1.56s`）。
- **明确未验证项**：
  - 需用户在 `http://127.0.0.1:8080` 用真实代码模型（及可选视觉模型）实跑一条 16:9 纯无旁白短片，验收首段 30 秒样片与 6 帧盲测拼图质量；
  - `evaluation/ui-check.mjs` 尚未适配新版四步视频页并跑无头回归；尚未在 WSL2 容器内全栈 `docker compose up -d --build` 实测。

---

## 2. 核心目录与关键入口

- **架构与演进说明**：[docs/roadmap.md](docs/roadmap.md)
- **原生 Skia 渲染服务**：`render-worker-node/`（`server.mjs`, `core/lib.js`, `core/readcheck.js`, `core/sandbox_runner.mjs`）
- **Python 视频引擎**：`agent-python/app/video/`（`facts/`, `styles/`, `audio/`, `workflows/`, `router.py`, `cli.py`）
- **Java 视频模块**：`backend-java/src/main/java/com/ordo/modules/video/` + `db/migration/V3..V8`
- **前端视频工作台**：`frontend/src/pages/VideoPage.vue` + `frontend/src/composables/useWorkbench.js`

---

## 3. 绝对不能违反的反向约束

1. **视频模块红线**：`app/video/facts/` 禁止硬编码导入 `app/rag/`；`knowledgeMode`（`NONE`/`KB`）接口强校验；前端禁止直接执行 LLM JS；`render-worker-node` 严禁接入公网或持有 PG/Redis/OSS 密钥；仅 `video_scene_code*` 允许 `6144` tokens 上限，其他 LLM 调用严守 `1600` tokens；16:9 模式未通过第 1 段样片验收前严禁触发第 2..N 段生成。
2. **全局既有红线**：严禁篡改已执行的 Flyway `V1`–`V8`；所有 SQL 严格按 `user_id` 隔离；`<n-modal>` 内层根元素不加 `v-if`；未经用户明确授权禁止 `git commit` / `git push`。

---

## 4. 下一步待办

1. 用户在 `http://127.0.0.1:8080` 实测 16:9 纯无旁白四步流（找具象形象 → 连续分镜 → 第 1 段 30 秒样片 & 6 帧无字幕拼图 → 放行全片与导出 MP4），按真实生成效果微调 Prompt 或拟音细节。
2. 更新 `evaluation/ui-check.mjs` 并在 WSL2 中执行 `docker compose up -d --build` 容器化全栈验收。
