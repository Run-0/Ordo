# Ordo v2 会话交接卡

> 更新时间：2026-12-23 ｜ 分支：`main`（已完成 FIX-01 ~ FIX-06 稳定性升级）

## 1. 当前状态
- 本地全套服务已重启并在线（`http://127.0.0.1:8080/api/health`、`:8001/health` 与 `:8002/internal/health` 均在线）：
  - WSL2 Docker：`ordo-v2-postgres` (`:5432`，Flyway `v12`)、`ordo-v2-redis` (`:6379`)
  - 渲染服务 `render-worker-node` (`:8002`)
  - AI 编排 `agent-python` (`:8001`)
  - 主后端 `backend-java` (`:8080`，已加载最新 `frontend/dist`)
- 已按 P0 → P1 → P2 完成视频板块稳定性与体验升级（**FIX-01 ~ FIX-06**，零新增第三方依赖）：
  1. **FIX-01（P0）**：`agent-python/app/llm/client.py` 将 `video_prop_library` 纳入 `_resolve_timeout_sec` 180s+ 白名单，防止复杂道具生成超时。
  2. **FIX-02（P0）**：`render-worker-node` 专供 VLM 的 `vlm_anchor_sheet.jpg`（及 `annotate_sheet` 的 `.jpg` 输出）改用 JPEG 85 压缩（~150KB，Base64 `< 400KB`，远低于 1.5MB 拦截线）；`scene_code_graph.py` 自动识别 JPEG/PNG MIME 并用现有 `ffmpeg` 兜底压缩历史 >900KB PNG；VLM 调用异常降级时显式返回 `degraded: True`，前端 `VideoPage.vue` 在舞台标题栏显示橙色「VLM 降级未生效」标签并悬浮展示报错原因。
  3. **FIX-03（P1）**：`readcheck.js` 放宽字幕带硬拦截至 `> 40%`（`> 12%` 记为 `SUBTITLE_BAND_EDGE_BRUSH` warning）、将 `HERO_OFF_CENTER` 降级为 warning、收紧 `HERO_EDGE_CLIPPED` 阈值至 `0.35 / 0.32`，避免非对称/径向光晕构图误杀。
  4. **FIX-04（P1）**：`VideoService.renderProject` 导出补生成代码改为直调 `generateSceneCodeInternal(..., jobId)` 并透传前端选中的 `vlmProviderId` / `vlmModel`，取消导出可立即中断内层代码生成。
  5. **FIX-05（P1）**：`VideoService.runGenerateAllScenesInternal` 在待生成段数 `>= 2` 时，**外层批量持有单用户 Redisson 锁**（守住防刷红线），先单次预生成共享道具库，再在独立 2 线程池内并发生成各段；取消任务可联动取消所有子 future。
  6. **FIX-06（P2）**：`agent-python/app/video/audio/sfx.py` 优先加载 `audio/assets/{kind}.wav` 与 `ambient_{preset}.wav` CC0 实录资产（附 `assets/README.md` 规范），缺失时回退至升级后的电影级声学拟音合成器（带通扫频空气 whoosh、木质/机械击键、温暖钢琴泛音揭晓、粉噪房间底噪、-3dBFS 峰值归一化）。

## 2. 验证证据（全程 ¥0 本地/模拟测试，未消耗真实模型额度）
- `render-worker-node`: `npm test` → **13/13 PASS**（含 JPEG 85 体积校验、非对称径向光晕不硬失败）
- `agent-python`: `uv run pytest tests/test_video_engine.py tests/test_llm_client.py -q` → **29/29 PASS**（含 FIX-01 超时、FIX-02 JPEG/降级标志、FIX-06 资产优先与声学回退）
- `backend-java`: `.\mvnw.cmd test -q -o -Dtest=VideoServiceTest` → **PASS**（含 FIX-04 导出取消中断与 FIX-05 2 并发+外层单次持锁实测）
- 前端构建：`npm run build` → **PASS**（3.52s）
- 无头 Edge CDP 实测 `http://127.0.0.1:8080`：验证 `VLM 降级未生效` 橙色标签与悬浮提示、紧凑诊断条、Step 1 方向/锁定/历史、桌面与 390px 移动零溢出、`consoleErrors: []`。

## 3. 未验证项与下一步
- 未验证：真实 BYOK 模型消耗额度跑通全片 2 并发生成与导出；Docker Compose 生产镜像重建。
- 备注：若本机代理启用了 TUN 虚拟 IP `198.18.x.x`，直连国内大模型域名需配置直连分流以免触发 SSRF 防护。
