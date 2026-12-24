# Ordo v2 交接卡（HANDOFF）

> 更新日期：2026-12-24 | 分支：`main`（未 push） | 基线提交：`9bf9350`（V5/V6 + 非卡片画法，已本地提交）

## 当前状态
- **已本地提交（`9bf9350`，未 push）**：视频 V5/V6 HTML+CSS+SVG 引擎、4 种非卡片画法与 7 套去卡片化 Design Token 主题解耦（Flyway `V13`/`V14`）、空心卡片软质检告警与全页极简文案清理。
- **阶段 A 减重重构已完成并全部通过零成本验收（未提交，待用户审阅后进入阶段 B/C）**：
  1. **渲染器彻底收口为单轨零生产依赖**：删除旧版 Canvas 2D 模块（`lib.js`/`readcheck.js`/`ctx_proxy.js`/`fonts.mjs` 共 ~4,182 行）与 `@napi-rs/canvas`（36.1 MB）；将帧差检测、3×2 拼图与 VLM 红线锚点图迁至无头浏览器离屏 `<canvas>`；`ffmpeg-static` 移至 `devDependencies`（仅本地 Windows 缺系统 `ffmpeg` 时动态兜底），`render-worker-node/Dockerfile` 零 `npm install`。
  2. **解除服务硬绑定 & 清理死依赖**：`deploy/docker-compose.yml` 解除 `agent-python` 对 `render-worker-node` 的硬 `depends_on`；前端移除 0 引用的 `@webav/av-cliper`（清掉 5 个包）。
  3. **清理历史道具库、v1 本地拆镜与 9:16/配音旧分支**：删除 `prop_library_graph.py`、`LocalStoryboardService.java`（含单测），清理 Python / Java / `VideoPage.vue` 中的道具库、9:16 Canvas 2D 与视频 `narrated` 分支（保留独立 `edge-tts` 基础模块），并对历史库中遗留字段做安全兼容归一。
  4. **顺手修复两处隐蔽边界 Bug**：修复确定性模板 `actHook`→`stage` 交叉淡入淡出重叠误报，以及缩短片段时长时旧 `sampleTimes` 全部钳位到同一点触发假静止帧的问题。

## 减重量化指标（对比 `9bf9350`）
- **仓库总净减**：约 **-9,050 行**（38 个文件，视频生产代码 `23,764 → 18,091` 行，降幅 `23.9%`，另删 `LocalStoryboardService` 622 行）。
- **单文件减重**：`VideoPage.vue` `5,558 → 5,170` 行；`VideoService.java` `3,383 → 2,934` 行；`render-worker-node` 生产代码 `~6,100 → 2,037` 行。
- **依赖减重**：`render-worker-node` 生产 npm 依赖 `2 → 0`（Docker 生产镜像减重 ~115 MB，本地 `node_modules` `~116 → 80.1 MB`）；前端删除 `@webav/av-cliper`。

## 验证证据（全部 ¥0）
- `render-worker-node npm test`：**2/2 PASS**（含 720p 预览、VLM 锚点图、`annotate_sheet`、空心卡片告警与旧版 Canvas 2D 拒绝提示）。
- `frontend npm run build`：**PASS**（2.54s，主包 `1,043 KB`）。
- `backend-java .\mvnw.cmd test`：**130/130 PASS**（0 失败，0 错误）。
- `agent-python uv run pytest -q`：**80/80 PASS**（初跑 77 通过 + 修复 3 处后 3/3 全部通过）。
- 本地三服务实跑 + 无头 Edge UI 烟测（`smoke_video_v6_ui.mjs`）：`:8080/api/health`（`postgres/redis/pythonAgent` 全 `up`）、`:8001/internal/health`（`up`）、`:8002/internal/health`（单轨 `html-svg-cdp`），桌面 1440px 与手机 390px 均 `0` 溢出、`ERRORS: []`、**`VIDEO_V6_UI_SMOKE_ALL_PASSED`**。

## 未验证项（如实标明）
- 本机无 `docker` CLI，未实跑 `docker compose build` 验证瘦身后 `render-worker-node/Dockerfile` 镜像构建。
- 未消耗真实 BYOK 模型额度跑真实模型端到端成片。

## 当前运行中的本地守护进程
- `backend-java`：`http://127.0.0.1:8080` | `agent-python`：`http://127.0.0.1:8001` | `render-worker-node`：`http://127.0.0.1:8002`
- WSL2 Docker：`ordo-v2-postgres` (`:5432`, Flyway `v14`) / `ordo-v2-redis` (`:6379`)

## 下一步（按已确认的三阶段蓝图）
1. **阶段 B（前端瘦身与懒加载）**：在 `App.vue` 对 `VideoPage` 做异步懒加载（拆分 1,043 KB 首页主包），并将 `VideoPage.vue` 拆为 5 个子组件（新建页 / 规划卡片 / 左侧舞台 / 右侧微调面板 / 弹窗集合）。
2. **阶段 C（Java 后端拆分）**：将 `VideoService.java`（2,934 行）拆为 3 个职责清晰的 Service（资产/风格与 BGM、规划与分镜、渲染编排与任务追踪），保持接口协议 100% 不变。
3. 未获用户当次明确授权前，不执行 `git commit` 或 `git push`（保留 `temp/` 不入库）。
