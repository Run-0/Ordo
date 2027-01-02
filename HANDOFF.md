# Ordo v2 交接卡（HANDOFF）

> 更新日期：2027-01-02 | 当前分支：`main`（全仓架构治理计划 `docs/remediation-plan.md` 进度：**Phase 1 / 6 已完成**；Phase 5 受保护门禁修改已获用户预先授权）

## 当前状态
1. **已完成 Phase 1（隐藏实伤修复 + 桶 A 死代码/死 CSS/无用依赖清理）**：
   - **Docker 与跨栈暗伤修复**：
     - `deploy/docker-compose.yml` 与 `deploy/docker-compose.prod.yml` 为 `agent-python` 补齐 `BACKEND_BASE_URL: http://backend-java:8080`；`backend-java` 增加可选 `ADMIN_EMAIL` 透传；更新 `deploy/.env.example` `INTERNAL_TOKEN` 说明。
     - `agent-python/app/video/renderer_client.py` 补齐 `enomem`/`enospc` 基础设施错误识别，与 `render-worker-node/server.mjs` 对齐。
   - **桶 A 全部 10 项清理完成**：
     - 删除 `temp/ordo-video-v2-plan (3).md`、`frontend/src/components/NotificationBridge.vue`、`agent-python/app/video/cli.py`、`backend-java/src/main/resources/db/migration/.gitkeep`。
     - 移除 `backend-java/pom.xml` 零使用的 `spring-boot-starter-validation`、Python 零调用接口 `GET /internal/video/voices`、`evidence_gate.py` 8 个未用私有导入、`scene_templates.py` 5 个无外部调用私有重导出、`renderer_client.py`/`scene_code_graph.py`/`scene_vlm_audit.py` 遗留 Skia 死参数，以及 `render-worker-node/server.mjs` 不可达非 HTML 超时分支。
     - 清理前端 `theme.js` 死导出 `iosThemeOverrides`、`useWorkbench.js` 过时注释、视频 CSS 中 **29 个废弃 V1 类名**（-190 行）与 `ios-theme.css` 3 个死类（-39 行）。
2. **计划文档与授权状态**：
   - 六阶段治理蓝图位于 `docs/remediation-plan.md`（Phase 6 收官时归档删除，长期规则沉淀入 `docs/change-guardrails.md` 与 `docs/roadmap.md`）。
   - 用户已授权每阶段验证通过后自动本地 `git commit`（不自动 `git push`），并预先授权 Phase 5 修改 `scripts/arch-check.mjs` 与 `.veriloop/**`。

## 验证证据（全部 ¥0）
- `backend-java`：`.\mvnw.cmd test` → **179/179 PASS**（0 跳过）
- `agent-python`：`uv run pytest -q` → **119/119 PASS**（180.16s，0 跳过）
- `render-worker-node`：`npm --prefix render-worker-node test` → **11/11 PASS**
- `frontend`：`npm --prefix frontend run build` → **PASS**（915ms）
- `node scripts/arch-check.mjs --strict` → **PASS**
- `veriloop check --fast` → **PASS（exit_code=0，0 error）**
- 未实测项：Windows 宿主未安装 `docker` CLI，未执行 `docker compose config`（仅以 PyYAML 自定义 `!reset` 标签通过了两个 Compose 文件的 YAML 语法解析）；未发起真实付费 LLM 调用；未运行写库型 `evaluation/ui-check.mjs`。

## 下一步
- 执行 **Phase 2（Java 后端瘦身与 AI/视频用量记账统一）**：抽共享 `AiUsageSupport`（同时将 `AiStreamingService.java` 与 `AiWorkflowService.java` 压至 ≤600 行并统一 `VideoExecutionSupport.java` 记账），拆分 `VideoExecutionSupport.java`（825 行）与 `VideoPlanningService.java`（711 行），收敛 `TtsController.java` 至 `TtsService`。
