# Ordo v2 会话交接卡

> 更新时间：2026-12-24 ｜ 分支：`main`（已完成后台任务误跳修复 + 信息动效视频底座升级 + 实测 6 项渲染/修复 bug 根治）

## 1. 当前状态
- 本地全套服务在线：`render-worker-node`（`:8002`，最新 CJK 回退/自适应容器/重叠坐标）、`agent-python`（`:8001`，最新防套娃与布局修复放权提示词）、`backend-java`（`:8080`，加载最新 `frontend/dist`）、PG/Redis（WSL2 Docker）。
- 已完成 3 项主任务（零 Flyway 迁移、零新增第三方依赖、严守全部护栏红线）：
  1. **视频后台任务「回到查看」误跳 AI 诊断修复**：`AiConcurrencyLockService` 增加 `page` + `jobId`/`projectId`/`sceneId`（未知任务返回 `""`）；新增 `GET /api/video/jobs/active` 与幂等取消钩子；联动全局悬浮条、刷新恢复与定向定位。
  2. **信息动效视频 V4 第一阶段（排版 + 图表 + 动效）**：`lib.js` 新增 11 个 16:9 确定性组件；`agent-python` 升级 3 套风格与 `contentTrack` 提示词/样板；`backend-java` 持久化 `fact_bundle_json` 且默认跳过自动 2×2 道具库生成；`VideoPage.vue` 增加 3 选 1 模板卡片。
  3. **真实场景 `vsc_5be359698f71` 暴露的 6 项 bug 修复**：
     - **中文豆腐块**：`fonts.mjs` 的 `mono` 追加 `"Noto Sans SC"`；`ctx_proxy.js` 新增 `ensureCjkFontFallback` 在 `ctx.font` 赋值时自动兜底中文字体。
     - **组件越界与自重叠**：`lib.js` 为 `drawBigMetric`（3 档，`<130` 左右排布）、`drawCostBreakdownBar`（3 档，`<115` 内部单行图例且 `<255` 隐藏脚注）、`drawKpiCompareCards` 等加严格宽高收束与脚注隐藏逻辑。
     - **重叠坐标与修复放权**：`readcheck.js` 的 `TEXT_OVERLAP` 输出 `boxes` 坐标；`scene_code_graph.py` 增补防卡片套娃/推荐高度/`lib.font(...,'sans')` 规范，并在检测到重叠/越界/字幕带/裁切缺陷时放开整段布局重排权限（常规微调仍锁定局部修改）。

## 2. 本轮改动文件
- `render-worker-node/{core/fonts.mjs,core/ctx_proxy.js,core/lib.js,core/readcheck.js,tests/render_worker.test.mjs}`
- `agent-python/{app/video/workflows/scene_code_graph.py,tests/test_video_engine.py}`
- 前序任务改动保留：`backend-java/.../{AiConcurrencyLockService,AiWorkflowService,AiStreamingService,VideoController,VideoRepository,VideoService}.java`、`agent-python/app/video/{router.py,styles/builtins.py,workflows/storyboard_graph.py,workflows/scene_templates.py}`、`frontend/src/{App.vue,composables/useWorkbench.js,pages/DiagnosePage.vue,pages/VideoPage.vue}`。

## 3. 验证证据（全程 ¥0 本地/模拟测试）
- `render-worker-node`：`npm test` → **15/15 PASS**（含 CJK 兜底、`h=150` 瀑布条 + `h=96` 大数字紧凑收束与重叠坐标回归）。
- `agent-python`：`test_video_engine.py` + `test_llm_client.py` 前序 **30/30 PASS**；新增 `test_layout_fix_instruction_unlocks_reposition_and_normal_edit_stays_locked` 修正 `chat_stream` mock 后定向复跑 **1/1 PASS**（1.49s，尚未合并重跑全量 31 例）。
- 真实场景 `vsc_5be359698f71`（DB v2 代码 4,319 字符，原采样 `[1.93, 6.1, 10.1, 12.75, 16.6, 19.0]`）¥0 Skia 复测：
  - 修复前（DB 旧报告）：`passed: false`，`TEXT_OVERLAP`（`t=10.10s` `¥0.5`/`毛利率`），`MODERATE_TEXT_CONTRAST`（`2.71:1`），均帧 `9.3ms`。
  - 修复后（新版 worker）：`passed: true`，`issues: []`，`warnings: []`，均帧 `10.9ms`；子代理 6 帧复核确认 0 豆腐块、0 文字重叠、组件未溢出。
- 前序已通过：`backend-java` 全量 `134/134 PASS`、`VideoServiceTest PASS`、`frontend npm run build PASS`、无头 Edge CDP 验证 `verify_pill.mjs` 与 `verify_video_v4_ui.mjs` 均通过。

## 4. 未验证项与下一步
- 未验证：更新提示词后的**真实 BYOK 模型**重新生成或「一键按清单修复」实测；`agent-python` 31 例合并全量复跑；`evaluation/ui-check.mjs` 完整 SMTP 注册流程。
- 遗留说明：旧 v2 代码自身保留外层套娃 `drawGlassCard`（徽章压边）、虚线框贴近瀑布条顶边、`h=96` 卡片内 `+6.4元/杯` 偏小贴底，需在重新生成时由新提示词消除。
- 下一步：用户可在 `vsc_5be359698f71` 点「0-Token 重渲预览」免费刷新，或授权后测试新版真实模型生成/按清单修复。
- 备注：`temp/` 为原有未跟踪目录；本次未执行 `git commit` 或 `git push`。
