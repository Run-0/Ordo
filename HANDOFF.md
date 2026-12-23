# Ordo v2 会话交接卡

> 更新时间：2026-12-23 ｜ 分支：`main`（即将提交并推送至 `origin/main`）

## 1. 当前状态
- 本地全套服务已重启并在线（`http://127.0.0.1:8080/api/health` 与 `:8002/internal/health` 均返回 `ok: true`）：
  - WSL2 Docker：`ordo-v2-postgres` (`:5432`，Flyway `v12`)、`ordo-v2-redis` (`:6379`)
  - 渲染服务 `render-worker-node` (`:8002`)
  - AI 编排 `agent-python` (`:8001`)
  - 主后端 `backend-java` (`:8080`，已加载最新 `frontend/dist`)
- 已完成视频创作与精修全链路打磨：
  1. **紧凑可勾选质检诊断条 + VLM Top-3 严重度分级**：借鉴 `Bolt.new` / `Open Canvas` 与 `Code2Video` / `TheoremExplainAgent`，合并重复的两个大黄框为默认折叠的单行诊断条（显示已自动修复轮数、展开可逐条勾选缺陷、支持「一键按清单修复」跳过重复 VLM 审片与 `POST /api/video/scenes/{id}/dismiss-qc` 零费用忽略告警）；VLM 审片聚焦 Top-3 硬伤，轻微 `warn` 润色建议自动放行。
  2. **Step 1「找具象形象」彻底防重复 + 单卡锁定 + 历史方案互切**：移除硬编码「白瓷碗与双色磁针」范例锚定、强制遵从下拉画风、自动累计历史 `avoidMetaphors`、轮换 4 套创意视角并适度提高重生成温度，支持行内方向输入、单卡锁定保留与最近 5 版非破坏性切回。
  3. **底部随画风柔雾护底 + 质检分级 + 道具短字防误报**：16:9 电影字幕自动叠加随画风底色平滑过渡的柔雾护底；`readcheck.js` 将字幕带侵入分级（`≤ 30%` 温和提示，`> 30%` 硬拦截），并豁免道具内部短数字/符号（如 `0:00`、`+/-`）推镜出画造成的假黄牌。
  4. **多轮精修防膨胀与全站交互升级**：ManimAgent 双通道记忆清洗旧 VLM 长文、Code2Video VLM 视觉锚点网格（仅临时审片图）、TheoremExplainAgent 补丁失败与视觉质检重试解耦、全站停止生成、道具库精绘智能同步、版本线直看视频与删版本、独立 VLM 精修弹窗、大号居中设置弹窗与圆角分段步骤条、Flyway `V12` 任务类型/取消状态约束。

## 2. 验证证据（全程 ¥0 本地/模拟测试，未消耗真实模型额度）
- 前端构建：`npm run build` → **PASS**（1.37s）
- `render-worker-node`: `npm test` → **13/13 PASS**
- `agent-python`: `uv run pytest tests/test_video_engine.py -q` → **20/20 PASS**
- `backend-java`: `.\mvnw.cmd test -q -o -Dtest=VideoServiceTest` → **PASS**（前一轮 `AiGuardServicesTest` 亦 PASS）
- 无头 Edge CDP 实测 `http://127.0.0.1:8080`：验证紧凑诊断条默认折叠、展开清单、零重复黄框、Step 1 方向输入/锁定/历史条、桌面与 390px 移动零溢出、`consoleErrors: []`。

## 3. 未验证项与下一步
- 未验证：真实 BYOK 模型消耗额度跑通多轮精修与概念重生成；Docker Compose 生产镜像重建。
- 下一步：按 `docs/git-and-deps.md` 审查差异，逐文件暂存（排除 `temp/`），提交并推送至 `origin/main`。
