# Ordo v2 交接卡（HANDOFF）

> 更新日期：2026-12-26 | 分支：`main`（Phase 1 + Phase 2/2b 全部核心模块拆分与防越界治理均已落盘、验证并同步推送 GitHub）

## 当前状态
1. **反“打补丁”与模块化治理（Phase 1 & Phase 2/2b 全部完成）**：
   - **Phase 1（`3001084`）**：模型协议与连接层拆解（`client.py`、`SettingsAiPane.vue`、`ConnectionService.java` 均 `<600` 行）+ 600 行单文件棘轮红线。
   - **Phase 2 & 2b（全部 5 个视频巨石文件拆分，对外接口与单测 100% 零改动兼容）**：
     - Python 单段代码图 [scene_code_graph.py](file:///e:/ordo-v2/agent-python/app/video/workflows/scene_code_graph.py)（1,615 → **500 行**）+ 4 子模块；
     - Python 分镜大纲图 [storyboard_graph.py](file:///e:/ordo-v2/agent-python/app/video/workflows/storyboard_graph.py)（1,735 → **526 行**）+ 5 子模块；
     - 前端视频状态 [useVideoStudio.js](file:///e:/ordo-v2/frontend/src/composables/useVideoStudio.js)（2,578 → **451 行**）+ `video/` 下 6 个领域切片；
     - Node 无头渲染内核 [html_runner.mjs](file:///e:/ordo-v2/render-worker-node/core/html_runner.mjs)（1,596 → **263 行**）+ 4 子模块；
     - Java 视频编排门面 [VideoRenderOrchestrator.java](file:///e:/ordo-v2/backend-java/src/main/java/com/ordo/modules/video/VideoRenderOrchestrator.java)（1,655 → **84 行**）+ 6 个包内协作类。
2. **防越界变更规范与机械门禁**：
   - 新增 [docs/change-guardrails.md](file:///e:/ordo-v2/docs/change-guardrails.md)（三级红绿灯边界、四大变更 SOP、跨层边界矩阵、必跑测试表与 60 秒自检清单），并挂入 [AGENTS.md](file:///e:/ordo-v2/AGENTS.md) 改代码前必读入口。
   - 升级 [scripts/arch-check.mjs](file:///e:/ordo-v2/scripts/arch-check.mjs)（零依赖）：新增跨层边界硬阻断、Flyway 历史迁移防篡改、明文密钥扫描、测试新增 skip 防造假及影响面验证路由。

## 验证证据（全部 ¥0）
- `node scripts/arch-check.mjs --strict`：**PASS**（201 个源码文件，0 违例；全库 `>600` 行超标文件由 34 → **26**；已通过反向越界探针自证）。
- `backend-java .\mvnw.cmd test`：**137/137 PASS**；`agent-python uv run pytest -q`：**91/91 PASS**；`render-worker-node npm test`：**4/4 PASS**；`frontend npm run build`：**PASS**。
- 本地守护进程 `backend-java :8080` 与 `agent-python :8001` 已重启加载全部重构后最新代码并通过健康检查。

## 未验证项（如实标明）
- 尚未重跑无头浏览器回归 `node evaluation/ui-check.mjs`；尚未消耗真实 BYOK 额度实测线上模型。

## 当前运行中的本地守护进程
- `backend-java`：`http://127.0.0.1:8080`（Flyway `v16`）| `agent-python`：`http://127.0.0.1:8001`

## 下一步
- 按需在浏览器打开 `http://127.0.0.1:8080` 体验，或继续后续业务功能迭代（遵循 [docs/change-guardrails.md](file:///e:/ordo-v2/docs/change-guardrails.md)）。
