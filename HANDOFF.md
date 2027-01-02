# Ordo v2 交接卡（HANDOFF）

> 更新日期：2027-01-02 | 当前分支：`main`（本地领先 `origin/main`，未推送）| 状态：**全仓 6 阶段健康治理与防漂移门禁升级已全部收官**

## 当前状态与已落地改动
1. **Phase 1（`8fef161`）**：修复 Docker `agent-python` 缺 `BACKEND_BASE_URL` 与 Python `enomem`/`enospc` 归类暗伤，清理 10 项死文件/死 CSS/无用依赖。
2. **Phase 2（`6dbebc5`）**：Java 抽取 `AiUsageSupport`、`VideoJobRuntime`、`VideoMediaSigner`、`VideoConceptAndStoryboardService`、`TtsService`，4 个高改频超大服务全部压至 `≤600` 行。
3. **Phase 3（`9a3ce17`）**：Python 拆分 `app/video/router.py`（708 → 444 行，抽出 `schemas.py` / `media_helpers.py`），6 个视频单测直连领域服务并退役旧视频门面，渲染客户端统一为 `HtmlRenderClient`，修剪 `evidence_gate.py` 冗余导出。
4. **Phase 4（`d79f2db`）**：前端拆分 `SettingsEmbeddingPane.vue` 与 `DiagnosePage.vue`，收口 `ai-connection.js` / `useConnectionProviders.js` / `usePlanningAndPlaybook.js`，归位 `pages/AuthPage.vue`（+ `auth-page.css`）与视频 `.vrs-*` 样式作用域，清理 `useWorkbench.js` 格式化重导出。
5. **Phase 5（`3d65aab` / `340ef74` / `416e0b1`）**：全量同步 8 份核心文档（`AGENTS.md` 压至 **3,844 B / 720 汉字 / 37 行**，`docs/change-guardrails.md` 新增第 6 节代码改动→文档/规则同步矩阵）；升级 `scripts/arch-check.mjs` + `scripts/arch-doc-checks.mjs`（表名护栏、幽灵旧名回流拦截、死路径扫描、`AGENTS.md` 体积红线、Docker 环境变量对账、新增迁移文档联动与 `[DOC-SYNC]` 提示）；升级 `.veriloop/`（DAG 分层、`.css` 棘轮、解耦 4 组契约、`PIT-0006` 2 条零误报规则晋升、`ADR-0002` 拆分）。
6. **Phase 6（本阶段收官）**：完成四栈全量免费终验与双门禁终验；归档删除临时计划文档，在 `docs/roadmap.md` 沉淀治理里程碑并刷新本交接卡。

## 当前仓库健康指标
- **源文件体量**：`273` 个源码文件，仅 `12` 个低改频历史文件 `>600` 行（初始 20 个，全部 6 个高改频真痛点已 100% 清零，剩余 12 个受棘轮保护只减不增）。
- **文档与规则健康**：`AGENTS.md` `3,844 B`（`≤4 KB`），文档与 `.veriloop/` **0 死路径、0 幽灵旧名、0 循环模块依赖**。

## 全栈终验实测证据（全部 `¥0` 本地验证）
- `backend-java`：`cd backend-java && .\mvnw.cmd test` → **182 / 182 PASS**（0 失败 / 0 报错 / 0 跳过，1m15s）
- `agent-python`：`cd agent-python && uv run pytest -q` → **119 / 119 PASS**（231.73s）
- `Evidence Gate`：`cd agent-python && uv run python eval/run_evidence_gate_eval.py` → **16 / 16 (100.0%)**（12/12 放行，4/4 缺料早停）
- `render-worker-node`：`npm --prefix render-worker-node test` → **11 / 11 PASS**（58.6s）
- `frontend`：`npm --prefix frontend run build` → **PASS**（2777 modules，2.33s）
- **双门禁**：`node scripts/arch-check.mjs --strict` **PASS（0 error）**；`veriloop check --fast --base HEAD` **PASS（0 error, 0 warn）**；`veriloop check --fast` **PASS（0 error）**。

## 未实测项与待办提醒
- **未实测项**：本机未安装 `docker` CLI，未在容器环境实跑 `docker compose up -d --build` 与 `docker compose config`；未启动在线本地服务跑写库型 `evaluation/ui-check.mjs`；未发起真实付费大模型冒烟；所有本地提交均未 `git push`。
- **本地缓存提醒**：未入库的 `.local/` 运行目录当前含 `1,824` 个临时媒体/缓存文件（约 `1,262.4 MB`），未擅自删除，可按需手工清理。

## 下一步建议
1. 如确认满意本地全部提交，可由你授权执行 `git push` 同步远程 `origin/main`（推送后 `veriloop` 基线即自动切换至最新无误报策略）。
2. 在具备 Docker 的环境（WSL2 / 云服务器）实跑 `deploy/docker-compose*.yml` 健康检查；如需验证真实模型端到端质量，再单独授权小规模冒烟。
