# Ordo v2 交接卡（HANDOFF）

> 更新日期：2026-12-31 | 当前分支：`main`（Cinema V2 与解耦物理弹簧运镜层均已合入并推送 `origin/main`）

## 当前状态
1. **Cinema V2 主线已合并入 `main`（`a8b7add`）**：
   - 包含电影感 VFX 原语与 4 套字幕皮肤（默认 `cinematic_serif`）、`16:9` & `9:16` 双画幅全链路、`edge-tts` 词级对齐旁白 + 自动压低 BGM/静音双轨导出、首段样片锚点透传与 `skipSampleGate`、实测发现的 3 个 UI/BGM 问题修复（内置 3 首 BGM 合并返回与切模式重置、纯静音导出菜单自动收起、Toast 移至右下角不遮挡关闭按钮），以及经用户批准同步更新的 `.veriloop/adr/ADR-0001` 与 `cross-layer-contracts.md` Contract #3。
2. **解耦物理弹簧运镜与切幕层（Step B，已提交入 `main`）**：
   - **渲染引擎 (`render-worker-node/core/motion_camera_rig.js`)**：零新增依赖，实现解析阻尼弹簧 `springEval`、确定性呼吸微晃、9 种电影运镜预设（`auto` 智能电影感、`slow_push`、`slow_pull`、`drift_left`、`drift_right`、`focus_pull`、`beat_pulse`、`handheld_calm`、`static`）与 4 种丝滑切幕过渡（`blur_dissolve` 默认、`soft_slide`、`zoom_through`、`cut`）；直接读取 `window.__ORDO_SUBTITLES__[i]` 运行时合成 `transform`/`filter`，与 `#ordo-user-layout-tweak`（`translate`/`scale`）和 HTML 画面代码彻底解耦。
   - **全栈透传与零模型直改**：`storyboard_normalize.py` 规范保留字段；`VideoCinemaOptions.java` + `VideoSceneDirectTweakService.java` 支持 `POST /api/video/scenes/{id}/direct-tweak` 仅提交 `cameraTweaks` 时只改 `subtitles_json` 并重渲本段，**不改 `code_html`、不调 LLM、不连锁影响其他段落**；前端「文字与运镜」直改面板新增每句运镜/切幕下拉选择器，首段新增 VLM 省钱开启提示。

## 验证证据（全部 ¥0）
- `node scripts/arch-check.mjs --strict`：**PASS**（0 越界、0 行数超标回涨、0 Flyway/安全告警）。
- `veriloop check --fast`：**PASS**（0 error）。
- `npm --prefix render-worker-node test`：**10 / 10 PASS**（含 `camera_rig.test.mjs` 解析阻尼弹簧与真实 Chromium 无代码运镜实测渲染）。
- `backend-java` `.\mvnw.cmd test`：**174 / 174 PASS**（含 `VideoCameraRigTest` 与 `listBgmCatalog` 内置 Lo-Fi 合并单测）。
- `agent-python` `uv run pytest -q -k video`：**54 / 54 PASS**（视频全套回归）。
- `npm --prefix frontend run build`：**PASS**（`789ms`，0 告警）。
- 本地三服务已重启就绪：`render-worker-node`（`:8002`）、`agent-python`（`:8001`）、`backend-java`（`:8080`，`GET /api/health` 全部 `up`，`GET /` HTTP `200`）。

## 下一步
1. 持续积累真实选题实片反馈，按需微调运镜曲线参数或扩展画风模板；
2. 清理本地旧实验分支 `exp/video-cinema-v2`（可选）并按 `docs/roadmap.md` 推进下一阶段工程稳定化或论文评测。
