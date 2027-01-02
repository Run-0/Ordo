# Ordo v2 交接卡（HANDOFF）

> 更新日期：2027-01-02 | 当前分支：`main`（全仓架构治理计划 `docs/remediation-plan.md` 进度：**Phase 5 / 6 已完成**）

## 当前状态
1. **已完成 Phase 1（`8fef161`）**：修复 Docker `BACKEND_BASE_URL` 与 Python `enomem`/`enospc` 暗伤，清理桶 A 全部 10 项死代码/死 CSS/无用依赖。
2. **已完成 Phase 2（`6dbebc5`）**：抽取统一 `AiUsageSupport.java`，4 个 Java 真痛点服务压至 `≤600` 行，收敛 `TtsController` 至 `TtsService`。
3. **已完成 Phase 3（`9a3ce17`）**：拆分 `agent-python/app/video/router.py`（708 行 → 444 行），迁完 6 个单测并退役旧视频门面，重命名渲染客户端为 `HtmlRenderClient`，修剪 `evidence_gate.py` 冗余导出。
4. **已完成 Phase 4（`d79f2db`）**：拆分 `SettingsEmbeddingPane.vue` 与 `DiagnosePage.vue`，统一 `ai-connection.js` HTTP 通道，新建 `useConnectionProviders.js` / `usePlanningAndPlaybook.js`，归位 `AuthPage.vue`（+ `auth-page.css`）与视频样式（`.vrs-*` 归位并收紧作用域），清理 `useWorkbench.js` 格式化重导出。
5. **已完成 Phase 5（全量文档刷新 + 防漂移硬门禁升级 + `.veriloop/` 修复升级）**：
   - **全量文档防腐烂刷新**：精简 `AGENTS.md` 至 **3,844 B / 720 汉字 / 37 行**（`≤4 KB` 且 `≤1,200` 汉字），纠正真实表名 `user_providers` 并新增“改动必同步文档与规则”红线；同步更新 `README.md`（三服务架构图、6 服务 2C4G 预算、最新目录树与四栈验证命令）、`docs/change-guardrails.md`（补齐分档字节/Token 单源事实表与第 6 节代码改动→文档/规则同步对照表）、`docs/dev-and-test.md`（修正 `VideoRenderOrchestrator` 委派、代码历史保留 8 版与四栈模块/测试表）、`docs/roadmap.md`（消除 10 vs 19 镜头配方矛盾与历史口径标注）、`docs/v2-benchmark.md`、`docs/git-and-deps.md` 与 `agent-python/app/video/audio/assets/README.md`（补 `bgm_{mood}.wav` 约定）。
   - **升级 `scripts/arch-check.mjs` + 新增 `scripts/arch-doc-checks.mjs`**：补齐 `user_providers` 表名防护、6 项幽灵旧名回流硬拦截、文档与规则死路径扫描、`AGENTS.md` 4 KB / 100 行体积红线、Docker Compose 必需环境变量对账、新增 Flyway 迁移文档联动硬阻断，以及精准 `[DOC-SYNC]` 同步提示。
   - **修复并升级 `.veriloop/`**：`.veriloop/patterns/python.yaml` 修正真实表名并从 `PIT-0006` 晋升 2 条零误报规则（禁无界 `.aread()`/`.aiter_lines()`、禁 `security.py` 外同步 `socket.getaddrinfo()`）；`.veriloop/arch/architecture.yaml` 补齐 `.css` 棘轮、全量模块定义并解耦视频契约组；`.veriloop/profile.yaml` 移除死路径 `CODEOWNERS`；`.veriloop/rules/_index.yaml`、`cross-layer-contracts.md`（新增第 8 条跨栈视频目录契约）、`arch/overview.md`、`PIT-0002` 全量对齐；拆出 `ADR-0002-cinema-v2-audio-first-narrated.md`（`status: accepted`）。
6. **健康指标**：273 个源文件，12 个 >600 行（初始 20 个，全部 6 个高改频真痛点清零）；`AGENTS.md` 3,844 B；文档/规则 0 死路径、0 幽灵旧名。

## 验证证据（全部 ¥0）
- **防漂移门禁干跑演练**：临时向 `docs/git-and-deps.md` 注入死路径、坏链接与 2 项幽灵旧名 → `node scripts/arch-check.mjs --strict` 精准拦截全部 4 项（exit 1）；还原后立即 PASS（exit 0）。
- `node scripts/arch-check.mjs --strict` → **PASS**（0 error，含全部新增文档/规则/Docker 校验）
- `veriloop rules-check` → **PASS**（0 error，0 config warning）
- `veriloop check --fast` → 提交含 `[guardrail-update]` 后实测通过（详见本次提交汇报）。
- 未实测项：Phase 5 仅改动文档与门禁规则，未重跑 Java / Python / Node / Frontend 测试构建（将于 Phase 6 全栈终验统一执行）；未执行 `git push`。

## 下一步
- 执行 **Phase 6（全栈终验、归档计划文档与交接沉淀）**：依次串行跑通四栈免费测试与构建（`mvnw test` / `pytest` / `run_evidence_gate_eval.py` / `render-worker-node` test / `frontend` build）与双门禁终验；删除临时 `docs/remediation-plan.md`，在 `docs/roadmap.md` 追加治理里程碑并刷新 `HANDOFF.md`；提醒用户可按需手工清理本地 `.local/` 缓存目录。
