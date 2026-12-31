# Ordo v2 交接卡（HANDOFF）

> 更新日期：2026-12-31 | 当前分支：`exp/video-cinema-v2`（基于本地 `main @ b0e56db`，三阶段改造均未提交，零 Flyway 迁移，随时可 `git checkout main` 无损回滚）

## 当前状态
1. **已提交本地主线 `main`（较 `origin/main` 领先 4 个本地提交，待授权推送）**：
   - `1c13644`、`1838f08`、`8c3c6c3`、`b0e56db`（知识库枚举统一、视频 KB Evidence Gate 422 拦截、临时目录边界加固与 VLM 精修修复）。
2. **实验分支 `exp/video-cinema-v2` 已完成 3 阶段升级（未提交，全部通过 ¥0 自动化验证）**：
   - **阶段 1（电影感画质底座 + 9:16 全链路）**：
     - `render-worker-node/core/motion_vfx_primitives.js`（¥0 本地程序化噪声 `noise2D/fbm2D`、粒子场、柔光/光晕、飘渺烟雾 `drawSmokeRibbon`、景深模糊、网点氛围背景与默认 `cinematic_serif` 无框宋体逐字淡入字幕）；
     - 放通 `16:9`（1920×1080）与 `9:16`（1080×1920）双画幅端到端策划、6 帧拼图、DOM 质检、VLM 审片与竖屏响应式预览；精简旧卡片画法约束，保留零模型直改、分句硬锁微调与知识库门禁；前端新增画幅与 4 套字幕皮肤选择。
   - **阶段 2（先配音后对齐 + 配音与 BGM 混音）**：
     - 新增 `agent-python/app/video/audio/narration_align.py`：接入内置 `edge-tts`（`WordBoundary` 逐词时间戳）按句并发合成并生成精确无漂移的字幕时轴、段落时长与单段旁白 MP3（离线/超时自动降级并告警）；
     - `mux.py` 放通 `narrated` 混音通道（人声 + 自动压低 0.15 垫底 BGM / 微弱氛围底噪 + 轻量音效），同时完整保留纯静音导出与 SRT 下载双轨；
     - Java 后端放通 `narrated`、5 款声线校验、`audioUrl` HMAC 签名及改字幕/换声线自动重算对齐；前端新增「AI 配音旁白」模式、声线选择与轻柔垫底 BGM/上传 MP3 入口。
   - **阶段 3（首段样片确认放行流 + 跨段视觉锚点透传）**：
     - `VideoCinemaOptions.java` 新增确定性 `extractPilotStyleAnchor` 与 `composeEffectiveVisualBible`，首段放行时自动提取首段已确认主色、动效材质与用户微调偏好并透传给后续第 2–N 段；
     - `VideoBatchAndExportService.java` 保留默认「先首段样片后全片」门禁，同时新增可选 `skipSampleGate: true` 一键跳过样片放行；
     - 前端 `VideoPage.vue` / `VideoStagePane.vue` 新增「跳过样片直接全片」快捷入口、首段样片验收引导条与「已锁定首段锚点」展示，并拆出 `useVideoStyleImport.js` 严守 600 行红线。

## 验证证据（全部 ¥0）
- `node scripts/arch-check.mjs --strict`：**PASS**（0 越界、0 行数超标回涨、0 Flyway/安全告警）。
- `veriloop check --fast`：**PASS**（0 error，5 常规规模/跨层 warning）。
- `npm --prefix render-worker-node test`：**8 / 8 PASS**（含 9:16 竖屏 + `cinematic_serif` + 烟雾/粒子/共享主角实测渲染）。
- `backend-java` `.\mvnw.cmd test`：**172 / 172 PASS**（含阶段 1/2/3 新增单测）。
- `agent-python` `uv run pytest -q`：**116 / 116 PASS**（含阶段 1/2 新增真实 FFmpeg 配音对齐与混音单测）。
- `npm --prefix frontend run build`：**PASS**（`754ms`，0 告警）。

## 未验证项与待确认事项
- **未实测**：尚未重启本地 `:8002` / `:8001` / `:8080` 服务进行真实浏览器端实录与连网 `edge-tts` 人声试听，也未消耗真实付费 LLM/VLM 额度跑 9:16 + 16:9 实片对比。
- **架构文档留待确认**：遵循红线未静默修改 `.veriloop/` 受保护文件；待实测验收后可用 `/evolve` 更新 `ADR-0001` 与 `cross-layer-contracts.md`（记录 `narrated` 旁白回归）。

## 下一步
1. 重启本地三服务（`:8002` / `:8001` / `:8080`），用浏览器实测 1 条 `9:16`（`AI 配音旁白 + 电影宋体`）与 1 条 `16:9` 实片验收画质、配音对齐与首段放行体验；
2. 验收满意后按你的授权决定：在 `exp/video-cinema-v2` 提交并合回 `main`，或保留实验分支继续调优。
