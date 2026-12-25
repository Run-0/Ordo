# Ordo v2 交接卡（HANDOFF）

> 更新日期：2026-12-25 | 分支：`main`（已完成 5 项新改造与全栈 Bug 根治验收并整理提交）

## 当前状态
1. **前期基线（已推送 `origin/main` `9945ee7`）**：视频模块三阶段减重重构（Phase A `6739837` + Phase B/C `9945ee7`）。
2. **工作区完成项 1 — Remotion `<Sequence>` 启发式分句隔离与后端硬锁微调**：`motion_runtime.js` 新增 `registerBackdrop`/`registerCue`/`registerSequence`；新增 `cue_blocks.py` 实现手动微调与 VLM 看图精修字节级锁死底轨与未选分句。
3. **工作区完成项 2 — 5 档目标时长与 1–10 段大纲联动**：`0=自动 / 30 / 60 / 120 / 180s`（存 `factBundle.targetDurationSec`），支持 `1–10` 段与大纲页实时总时长预估及切档提示。
4. **工作区完成项 3 — 10 张「镜头配方卡」库 + 彻底清理失效「节拍时长」**：新增 `shot_recipes.py`（4 分组 × 10 卡），Java 放通并持久化 `draw_mode`，前端删除失效节拍时长并支持单段改画法。
5. **工作区完成项 4 — 无头浏览器 40GB C 盘磁盘泄漏与进程树回收根治**：Windows 优先 `chrome.exe` + 12+ 离线瘦身 flags（单次 `4.22 MB` / `276ms`）、迁出 C 盘至 `VIDEO_TMP_DIR/browser_tmp`、Windows/POSIX 整棵进程树回收与定时超龄清扫。
6. **工作区完成项 5 — 跨栈深度 Bug 审计与 25+ 项根治加固（含 Flyway `V15`）**：
   - **数据库 & Java 后端**：新增 `V15__video_audio_mode_silent.sql` 放通 `'silent'`；补齐 `useLlm=false` 带 VLM 时的锁与预算护栏；编辑分镜转 `DRAFT` 保留旧预览对比，且「生成全部画面」与「导出 MP4」自动重绘 `DRAFT` 场景；无声/无字幕导出落盘独立 `output_silent.mp4` 不覆盖主成片；切换风格同步 `world_preset` 并标记其它已生成段 `previewStyleStale`、全片预览自动 0-Token 刷新；截断超 64 字 `keyword`/`badge` 防 SQL 异常；SSE 超时提至 30 分钟。
   - **Python 视频引擎 & 混音**：加固 `cue_blocks.py` 拦截嵌套标记/越界 `<style>`/脚本劫持；修复 `scene_templates.py` `</script>` 注入与暗色 `whiteboard_sketch` 变白；`bgm_catalog.py` 改为 4 小节无缝循环（180s BGM 内存 ~288MB→~10MB）并加音效名白名单防路径穿越；`video_storyboard` 超时放宽至 180s；保留失败路径 `usage_records`；修正 `Path("")` 空路径误判。
   - **渲染服务 & 容器 & 测试脚本**：`server.mjs` 增加 `MAX_CONCURRENT_JOBS=2` 限流、断连中止、防 EPIPE 崩溃、优雅退出与短前缀 `ordo-j-`；`html_runner.mjs` 限长排空 `stderr` 防死锁、优先暴露 `FATAL:` 报错、拦截越界 `file://`、JS 异常硬失败、时长上限放宽至 180s，并修复 Linux 容器下 Chromium `SingletonSocket` 超过 `AF_UNIX 108B` 上限导致 `SIGABRT` 的生产阻断 Bug；三容器 Dockerfile 统一 UID/GID `1000:1000`、补装 `ffmpeg`/`tini` 并加固 `.dockerignore`；Caddy 放行 `/api/video/jobs/*/stream` 零缓冲 `900s`；修复 `ui-check.mjs` 150s 计时器泄漏并同步 V6 视频页断言。
   - **Vue 前端**：修复多段操作后跳回第 1 段、静音导出不覆盖主成片预览、切时长告警提示、修改分镜后「立即重画本段」横幅、6 帧抽查缩略图改为 16:9、删除项目确认弹窗参数修正。

## 验证证据（全部 ¥0）
- `backend-java .\mvnw.cmd test`：**138/138 PASS**（25 测类，0 失败，含新增全栈审计回归单测）。
- `agent-python pytest`：**85/85 PASS**（83 项核心单测 `55.8s` + 2 项本地无头 Chrome E2E `74.7s`）。
- `render-worker-node npm test`：**4/4 PASS**（`22.1s`，含 JS 异常拒绝、`.ordo-cue` 豁免、POSIX 套接字路径防溢出与进程树超时清理）。
- `frontend npm run build`：**PASS**（`982ms`，0 警告）。
- **WSL Ubuntu Docker 全栈容器实测（Docker 29.4.3 / Compose v5.1.3）**：
  - 开发/生产两套 `docker compose config` 与 `caddy:2-alpine` `caddy validate` 全部通过。
  - 三服务镜像全部完整构建：`ordo-v2-backend-java` (`388MB`)、`ordo-v2-agent-python` (`1.92GB`)、`ordo-v2-render-worker-node` (`1.78GB`)。
  - 容器实测：`backend-java` 含内置前端与 `V15` 迁移；`agent-python` 非 root 导入 `app.main` 与 `ffmpeg 7.1.6` 正常；`render-worker-node` 容器内实跑无头 Chromium 156 + Noto CJK 中文 1080p QC + 1280×720 MP4 渲染通过（`browser_tmp=0`、`/tmp` 零写入、`PID 1 tini` 零僵尸进程）；三容器 `1000:1000` 共享卷读写全部互通。
- 实机联调（加载新代码并自动执行 Flyway `V15` 迁移 `v14→v15`）：
  - `evaluation/ui-check.mjs`（控制台邮件模式验证端口）：**9/9 步 + 390px 移动端 7 页 + 0 控制台报错 PASS**，耗时 **`11.2s`**（彻底消除 150s 退出挂起）。
  - 实机 7 步视频全链路冒烟：**7/7 PASS**；清理验收：`AppData\Local\Temp\ordo-* = 0`、`browser_tmp = 0`、`ui_check_tmp = 0`、孤儿无头浏览器进程 `= 0`。

## 未验证项（如实标明）
- 未消耗真实 BYOK 模型/VLM 额度实跑真实大模型生成。

## 当前运行中的本地守护进程
- `backend-java`：`http://127.0.0.1:8080`（已跑完 Flyway `V15`）| `agent-python`：`http://127.0.0.1:8001` | `render-worker-node`：`http://127.0.0.1:8002`（`maxConcurrency=2`）
- WSL2 Docker（附保活会话）：`ordo-v2-postgres` (`:5432`, Flyway `v15`) / `ordo-v2-redis` (`:6379`)

## 下一步
- 已按规范整理提交上述 5 项改造与全栈加固（保留 `temp/` 不入库）；后续可按需开展真实 BYOK 模型/VLM 实机效果验收或推进下一阶段规划。
