# Ordo v2 交接卡（HANDOFF）

> 更新日期：2027-01-02 | 当前分支：`main`（HEAD `12e655d`，本地含前序功能改动 + 架构治理阶段 1 全部修复，均未提交）

## 当前状态
1. **架构治理阶段 1（P0 + P1）已完成并全量验证**：
   - **解除循环依赖**：抽出无依赖底层音频原语 `agent-python/app/video/audio/bgm_dsp_core.py`，形成 `bgm_dsp_core ← bgm_synth_stereo ← bgm_synth_hiphop ← bgm_synth` 严格单向依赖（`veriloop gate-1-architecture` 0 error / 0 warning）。
   - **加固并去重视频设置服务**：`VideoPreviewAndStyleService` 与 `VideoSettingsApplyService` 重复逻辑收口至后者（`PUT /style`、`PUT /settings` 保持 100% 向后兼容）；补齐 `PIT-0001` 取消守卫（Python 返回后落库前二次校验 + 子任务注册到 `childFutures`）、可选 `TransactionOperations` 事务边界、4 线程有界定时回收线程池（`@PreDestroy` 回收）、BGM 白名单校验；清除空 `catch` 与 `@SuppressWarnings` 逃生舱；为 `POST /apply-settings` 与 `GET /bgm/{id}/preview` 补齐 `RedisRateLimiter` 限流。
   - **跨栈目录收口 + 缓存去重 + 悬空风格修复**：修复 `bgm_catalog.py` 悬空风格引用（`ordo-ny-editorial` → `ordo-editorial-poster`）并移除 Python 端重复 `_BGM_PREVIEW_CACHE`（保留 Java 网关单份有限缓存）；9 组配音提示词收口至 Python `edge_tts_service.py`，前端 `useVideoStudio.js` 启动自动拉取 `/api/tts/voices`；瘦身 Java/前端离线配乐回退表，清除 `useVideoAudioPreview.js` 两处空 `catch`。
   - **升级架构守卫与文档依赖对齐**：`scripts/arch-check.mjs` 新增跨栈目录一致性检查（15 BGM / 9 声线与兼容映射 / 9 字幕 / 18 内置风格 SQL-vs-Python / `recommendedStyle` 完整性）与 `.css` 600 行棘轮；`agent-python/pyproject.toml` 显式声明 `numpy>=2.0.0` 并同步 `uv.lock`；清理 `AGENTS.md` / `README.md` / `docs/*` 中过时的 `WebAV` 描述、补齐 `render-worker-node`（`:8002`）与 `deploy/docker-compose.prod.yml` 6 服务内存注释。
   - **同步历史遗留测试断言**：更新 `agent-python/tests/test_video_engine.py` 两处旧断言（3→15 首 BGM、单声道→真立体声 4 小节循环精确字节数 `1_411_244`），在 `VideoCinemaPhase1Test.java` 新增 BGM 白名单与 `PIT-0001` 取消守卫单测。
2. **前序未提交功能（随工作区一并等待分批提交）**：跨供应商温度双保险 + 18 套高定视觉风格 / 19 种镜头配方 + 设置抽屉草稿态与异步进度条 + 15 首真立体声多轨 DSP 配乐 + 9 款精选声线与内联试听。

## 验证证据（全部 ¥0）
- `backend-java`：`.\mvnw.cmd test` → **179/179 PASS**（0 失败、0 跳过）
- `agent-python`：`uv run pytest -q` → **119/119 PASS**（0 失败、0 跳过）；`uv lock --check` → **PASS**
- `render-worker-node`：`npm --prefix render-worker-node test` → **11/11 PASS**
- `frontend`：`npm --prefix frontend run build` → **PASS**（`2.97s`）
- `node scripts/arch-check.mjs --strict` → **PASS**（235 源码+CSS，0 棘轮/越界/目录漂移）
- `veriloop check --fast`：`gate-1-architecture` **0 error / 0 warning**，`gate-5-rules` **0 error / 0 warning**；仅保留 1 条预期的 `integrity:protected-path-edit`（用户明确批准升级 `scripts/arch-check.mjs`，提交时在 commit message 加 `[guardrail-update]` 即可消除）
- 未实测项：未执行真实付费 LLM 调用；未运行无头浏览器 `evaluation/ui-check.mjs`（阶段 2 动页面与 CSS 后再跑）。

## 下一步
1. 待用户审阅阶段 1 改动并明确授权后，按逻辑拆为 4 个本地提交（`fix(llm)` / `feat(video)` / `feat(audio)` / `chore(arch)` 带 `[guardrail-update]`），**不推送远程**；
2. 切入阶段 2（“零千行文件”定向瘦身）：分 3 批拆解 6 个超千行单文件（`evidence_gate.py`、`ItemService.java`、`useWorkbench.js`、`StudioPage.vue`、`SourcesPage.vue`、`scene_templates.py`）并合并瘦身 `video-studio.css` / `video-studio-v2.css`。
