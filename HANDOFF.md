# Ordo v2 交接卡（HANDOFF）

> 更新日期：2026-12-24 | 分支：`main` | 基线：阶段 A (`6739837`) + 阶段 B/C 视频模块减重重构

## 当前状态
视频模块三阶段减重重构（**阶段 A + 阶段 B + 阶段 C**）已全部完成并通过零成本验收：

1. **阶段 A（`6739837` — 引擎收口与依赖减重）**：
   - 渲染器收口为单轨 16:9 无头浏览器（删除旧 Canvas 2D 模块与 `@napi-rs/canvas`，帧差/拼图迁至浏览器离屏 `<canvas>`，`render-worker-node` 生产 npm 依赖清零、`Dockerfile` 零 `npm install`）。
   - `docker-compose.yml` 解除 `agent-python` 对渲染器的硬 `depends_on`；前端清理未使用的 `@webav/av-cliper`；移除历史道具库、`LocalStoryboardService`、9:16 与视频 `narrated` 分支；全库净减 **-9,056 行**（39 个文件）。
2. **阶段 B（前端瘦身与懒加载）**：
   - `App.vue` 对 `VideoPage` 启用 `defineAsyncComponent` 懒加载 + 首次进入后保活（切页不中断运行中的 SSE）。
   - `VideoPage.vue` 从 **5,170 行 → 291 行**薄壳，拆出逻辑层 `useVideoStudio.js`（2,407 行）、共享 `.vp-*` 样式 `video-studio.css`（1,333 行，并清除独立 CSS 中的 `:deep` 告警）与 5 个专注子组件（`VideoCreateView` / `VideoConceptsView` / `VideoStagePane` / `VideoInspectorPane` / `VideoModals`）。
   - 构建产物体积：首页主包 `index-*.js` 降至 **979.04 kB**（gzip `302.07 kB`），视频页独立拆包 `VideoPage-*.js`（`103.51 kB` / gzip `28.40 kB`）+ `VideoPage-*.css`（`26.92 kB` / gzip `5.04 kB`），访问其他页面零加载。
3. **阶段 C（Java 后端职责拆分）**：
   - `VideoService.java` 从 **2,934 行 → 225 行**薄门面（保留 Spring 注入与单测双构造器），拆为 4 个单向无环职责类：
     - `VideoAssetService.java`（233 行，风格与 BGM）
     - `VideoPlanningService.java`（595 行，项目/概念/分镜/样片放行/脚本编辑）
     - `VideoRenderOrchestrator.java`（1,471 行，代码生成/版本管理/预览换肤/VLM 精修/并发与成片导出）
     - `VideoExecutionSupport.java`（815 行，LLM/VLM 并发锁与日预算护栏、任务追踪取消、SSE、HMAC 多租户媒体签名）
   - `VideoController.java`（342 行）HTTP 契约 100% 不变，直接路由至上述 4 个 Bean；所有红线护栏原样保留。

## 验证证据（全部 ¥0）
- `backend-java .\mvnw.cmd test`：**130/130 PASS**（含 Spring Boot 全上下文加载与 `VideoServiceTest` 全部通过）。
- `frontend npm run build`：**PASS**（`1.25s`，0 CSS 告警，视频模块成功异步拆包）。
- 阶段 A 基线（阶段 B/C 未改动 Python 与 Node 渲染器）：`agent-python pytest` **80/80 PASS**，`render-worker-node npm test` **2/2 PASS**。
- 重启后本地三服务与无头 Edge UI 实跑：`:8080/api/health`（`postgres/redis/pythonAgent` 全 `up`）、`/api/video/{styles,bgm,projects,jobs/active}` 鉴权路由正常返回 `401`、`smoke_video_v6_ui.mjs` 桌面 1440px & 手机 390px 均 `0` 溢出、`ERRORS: []`、**`VIDEO_V6_UI_SMOKE_ALL_PASSED`**、**`PHASE_B_ALL_5_SUBCOMPONENTS_VERIFIED`**。

## 未验证项（如实标明）
- 本机无 `docker` CLI，未实跑 `docker compose build` 验证镜像构建。
- 未消耗真实 BYOK 模型额度跑真实模型端到端成片。

## 当前运行中的本地守护进程
- `backend-java`（Phase C 新代码）：`http://127.0.0.1:8080`
- `agent-python`：`http://127.0.0.1:8001` | `render-worker-node`：`http://127.0.0.1:8002`
- WSL2 Docker：`ordo-v2-postgres` (`:5432`, Flyway `v14`) / `ordo-v2-redis` (`:6379`)

## 下一步
- 按需在具备 Docker 环境的机器上实跑 `docker compose build` 与全栈容器冷启动验证。
- 在用户授权后，使用真实 BYOK 模型做小规模端到端成片实测。
- 本地 `temp/` 仅作个人参考资料，保持未跟踪不入库。
