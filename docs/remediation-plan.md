# Ordo v2 全仓架构治理与防漂移分阶段执行计划

> **计划基线**：分支 `main` | HEAD `cc2772f`（阶段 2C 已提交，工作区干净）| 制定日期：2027-01-02
> **文档生命周期**：本文件为跨会话执行追踪文档，**在 Phase 6 收官时归档删除**，长期制度沉淀入 [change-guardrails.md](change-guardrails.md) 与 [roadmap.md](roadmap.md)，不长期堆砌零散计划文档。

---

## 1. 治理目标与明确边界

### 本次要彻底解决的范围（6 个阶段全覆盖）
1. **隐藏实伤（生产/安全/逻辑漂移）**：
   - Docker Compose 漏给 `agent-python` 配置 `BACKEND_BASE_URL=http://backend-java:8080`；
   - 安全门禁与文档把真实凭据表 `user_providers` 误写成不存在的 `user_ai_credentials`；
   - Python 渲染客户端漏识别 `enomem` / `enospc` 基础设施故障；
   - Java AI 与视频三处用量记账逻辑分裂及 ~140 行重复代码。
2. **桶 A 全部死代码、死样式、无用依赖与临时文件**（10 项全清）。
3. **6 处高改频“真痛点”大文件拆分**（均压至 `≤600` 行且消除核心重复逻辑）。
4. **可退役的兼容壳子与历史命名债**：
   - `VideoService.java`（迁移 6 个单测脱离该壳子后退役）；
   - `useWorkbench.js` 格式化重导出（11 个消费方直指 `workbenchFormatters.js`）；
   - 残留“Skia / Canvas 2D”类名与界面进度文案清理；
   - `TtsController.java` 缓存与服务边界收敛。
5. **前端结构与样式漂移**：`utils/ai-connection.js` 复用统一 HTTP 通道、16 个非视频页高频重复 `/api/*` 收口至领域 composable、`.vrs-*` 样式归位与作用域收紧、`PlanningPage.vue` 统一国际化 `wb.statusLabel()`、`useStudioDraftActions.js` 与 `AuthPage.vue` 目录归位。
6. **全量过时文档刷新 + 长效“改代码必同步文档和规则”防漂移机制**：
   - 零依赖升级 [scripts/arch-check.mjs](../scripts/arch-check.mjs)（确定性事实错误 ERROR 硬阻断 + 变更路径映射精准联动提示）；
   - 修复并升级 `.veriloop/` 规则库（消除误报、补齐 CSS 棘轮与真实表名校验）；
   - 固化 `AGENTS.md`（压缩回 `≤1,200 汉字` 且 `≤4 KB`）与 `docs/change-guardrails.md` 同步制度；
   - 附带一份给 `veriloop` 插件本身的实测改进建议清单（见第 5 节）。

### 明确保留、不在本轮硬拆的范围
- **5 个合理大文件**（高内聚单责，维持 600 行棘轮冻结即可）：`agent-python/app/rag/chunker.py`、`WorkspaceRepository.java`、`VideoRepository.java`、`AuthPage.vue`、`WorkspaceValidation.java`。
- **8 个中等关注大文件**（维持棘轮冻结，留待后续需求触碰时顺手拆）：`ios-theme.css`、`MetricsImporterService.java`、`plan_graph.py`、`diagnose_graph.py`、`motion_runtime.js`、`PlanningPage.vue`、`draft_graph.py`、`EmbeddingService.java`。
- **活跃架构门面与历史数据兼容**：`ItemService.java`、`evidence_gate.py` 核心流程、`scene_templates.py` 调度分发、`PROP_LIBRARY` / `PROP_SYNC_SCENES` 历史任务展示标签。
- **论文与评测资产**：`evaluation/*` 全部 5 个文件（`thesis-benchmark-cases.json`、`fixtures/content-cases.json`、`mock_llm_server.py`、`run_v2_benchmark.py`、`ui-check.mjs`）。

---

## 2. 执行与 Git 提交规则（跨会话通用）

- **按阶段推进**：一次只执行 1 个阶段，不跨阶段混改；每阶段完成后勾选下方进度并更新根目录 [HANDOFF.md](../HANDOFF.md)。
- **自动本地提交（不自动推送）**：按用户已确认策略，**每执行完 1 个阶段且全部对应验证通过后，自动做 1 个语义清晰的本地 `git commit`**；全程**严禁自动 `git push`**。
- **受保护门禁文件授权**：**Phase 5** 会修改 `scripts/arch-check.mjs` 与 `.veriloop/**` 受保护策略文件（**已于 2027-01-02 获用户明确预先授权**），提交信息须携带 `[guardrail-update]` 标签。
- **零费用原则**：所有阶段验证一律使用本地免费测试（Java/Python/Node 单测、前端构建、门禁脚本），不发起真实付费模型调用。

---

## 3. 六阶段执行路线图

### [x] Phase 1：隐藏实伤修复 + 桶 A 死代码/死 CSS/无用依赖清理
**目标**：优先消除运行态暗伤与全仓高确定性积灰，建立干净的整改起点。

- **改动清单**：
  1. **Docker 回调修复**：在 `deploy/docker-compose.yml` 与 `deploy/docker-compose.prod.yml` 为 `agent-python` 增加 `BACKEND_BASE_URL: http://backend-java:8080`；按需透传 `ADMIN_EMAIL` 等可选变量；补充 `deploy/.env.example` 中 `INTERNAL_TOKEN` 对 `render-worker-node` 的说明。
  2. **跨栈错误判定对齐**：在 `agent-python/app/video/renderer_client.py` 的 `_looks_like_infra_message` 补齐 `enomem`、`enospc`（与 `render-worker-node/server.mjs` 对齐）。
  3. **清理桶 A 全部 10 项死代码/冗余文件**：
     - 删除 `temp/ordo-video-v2-plan (3).md`（本地未跟踪旧草稿，如已不在则跳过）；
     - 删除 `frontend/src/components/NotificationBridge.vue` 并清理 `useWorkbench.js` 过时注释；
     - 删除 `frontend/src/theme.js` 未使用的 `iosThemeOverrides`；
     - 清理 `video-shell.css`、`video-modals-drawer.css`、`video-stage.css`、`video-inspector.css` 中已核实的 **29 个废弃 V1 类名**（~170 行），以及 `ios-theme.css` 中 `.check-item`/`.report-split`/`.metrics-grid` 3 个死类；
     - 移除 `backend-java/pom.xml` 中零使用的 `spring-boot-starter-validation`；
     - 删除 `agent-python/app/video/router.py` 零调用的 `GET /internal/video/voices`；
     - 删除无引用的旧脚本 `agent-python/app/video/cli.py`；
     - 清理 `agent-python/app/rag/evidence_gate.py` 的 8 个未用私有导入与 `agent-python/app/video/workflows/scene_templates.py` 的 5 个无外部调用私有重导出；
     - 清理 `agent-python/app/video/renderer_client.py` 3 个无用 Skia 参数（及 `scene_code_graph.py`、`scene_vlm_audit.py` 透传）与 `render-worker-node/server.mjs` 不可达的非 HTML 超时分支；
     - 删除 `backend-java/src/main/resources/db/migration/.gitkeep`。
- **验收标准**：
  - `cd backend-java && .\mvnw.cmd test` 全绿；
  - `cd agent-python && uv run pytest -q` 全绿；
  - `npm --prefix render-worker-node test` 全绿；
  - `npm --prefix frontend run build` 通过；
  - `node scripts/arch-check.mjs --strict` 与 `veriloop check --fast` 0 error。
- **通过后自动本地提交**：`fix(cleanup): fix Docker callback/infra drift and remove dead code & CSS`

---

### [x] Phase 2：后端 Java 真痛点拆分与 AI/视频用量记账统一
**目标**：消除 Java 高改频痛点与 140 行重复记账逻辑，将 4 个 Java 痛点服务全部压至 `≤600` 行。

- **改动清单**：
  1. **提取共享 `AiUsageSupport`**（放在 `modules/ai/service/` 或 `guard/`）：统一 `persistAndSumUsage`、`resolveEmbeddingPayloadSafe`、`extractUsageRecords`、`toNonNegInt`、`toBigDecimal`、`writeJsonSafe`、`currentTraceId`；
     - `AiStreamingService.java`（735 行 → `<600` 行）与 `AiWorkflowService.java`（612 行 → `<500` 行）改调共享类；
     - `VideoExecutionSupport.java` 视频用量记账统一接入，补齐 `ttftMs` 与字符串/`BigDecimal` 金额解析。
  2. **拆分 `VideoExecutionSupport.java`（825 行 → 各文件 `<500` 行）**：按职责拆为异步作业与 SSE 运行时（`VideoJobRuntime`）、HMAC 媒体签名与文件服务（`VideoMediaSigner`），保留精简后的公共执行门面与常量。
  3. **拆分 `VideoPlanningService.java`（711 行 → 各文件 `<500` 行）**：拆分为项目/场景 CRUD 与概念/分镜编排两个清晰协作服务。
  4. **收敛 `TtsController.java`**：将白名单校验、限流、短音频缓存与 Python RPC 收拢至 `TtsService`，统一与 Python 侧缓存策略语义（避免双层不一致缓存）。
- **验收标准**：
  - 上述所有改动 Java 文件均 `≤600` 行，零循环依赖、零破坏外部 API 契约；
  - `cd backend-java && .\mvnw.cmd test` 全绿；
  - `node scripts/arch-check.mjs --strict` 与 `veriloop check --fast` 0 error。
- **通过后自动本地提交**：`refactor(java): unify AI usage helper and split oversized video/AI services`

---

### [x] Phase 3：Python 视频路由拆分 + 可退役兼容壳子与历史 Skia 命名清理
**目标**：给全库改动最频繁的 Python 视频路由瘦身，并干净退役历史兼容壳子与误导性旧命名。

- **改动清单**：
  1. **拆分 `agent-python/app/video/router.py`（714 行 → `~400` 行）**：
     - 将 12 个 Pydantic 请求模型拆入 `agent-python/app/video/schemas.py`；
     - 将重复的混音路径解析（`mux_project` vs `preview_mux_project`）与版本媒体落盘逻辑提取至 `agent-python/app/video/media_helpers.py`。
  2. **退役 `VideoService.java` 兼容壳子**：
     - 将 6 个视频单元测试文件（`VideoAudioPhase2Test`、`VideoCameraRigTest`、`VideoDirectTweakAndQcTrendTest`、`VideoPilotPhase3Test`、`VideoServiceTest`、`VideoStudioPolishTest`）改为直接针对拆分后的真实服务构造与断言（确保 0 用例删除、0 断言削弱）；
     - 确认全库 0 引用后删除 `VideoService.java`。
  3. **清理历史“Skia / Canvas 2D”命名债**：
     - 将 `renderer_client.py` 中的 `SkiaRenderClient` 规范重命名为 `HtmlRenderClient`（同时更新全库引用与测试）；
     - 清理 Java/Python 用户可见进度文案中的旧“Skia / Canvas 2D”字样，统一为准确的 HTML/无头渲染表述。
  4. **清理 `evidence_gate.py` 冗余 `__all__` 空导出**（仅清理确认外部无任何引用的内部符号，保留全部活跃导出与测试依赖）。
- **验收标准**：
  - `cd backend-java && .\mvnw.cmd test` 与 `cd agent-python && uv run pytest -q` 全绿（用例总数不减少）；
  - `node scripts/arch-check.mjs --strict` 与 `veriloop check --fast` 0 error。
- **通过后自动本地提交**：`refactor(video): split python video router, retire VideoService shim and clean legacy Skia naming`

---

### [x] Phase 4：前端真痛点拆分 + 重复 API/样式/目录收口 + 兼容重导出迁移
**目标**：消除前端最后 2 个高痛点大组件，收敛跨页面重复接口调用、孤立 HTTP 通道与分散样式。

- **改动清单**：
  1. **拆分 `SettingsEmbeddingPane.vue`（783 行 → `<450` 行）**：抽离 `frontend/src/composables/useEmbeddingSettings.js`（管理 5 个 `/api/connection/embedding/*` 调用、重建索引轮询、表单脏状态与校验），模板瘦身为纯展示与交互绑定。
  2. **拆分 `DiagnosePage.vue`（752 行 → `<450` 行）**：拆出 `DiagnoseResultView.vue` 子组件，并将诊断动作收拢至 composable。
  3. **统一 HTTP 通道与高频重复 `/api/*` 收口**：
     - 重构 `frontend/src/utils/ai-connection.js`，消除手写 `fetch('/api/connection/status')` 与重复 401 刷新逻辑，复用 `useWorkbenchHttp.js` 统一通道；
     - 将 16 个非视频页面/组件中多处重复调用的接口（`/api/connection/provider` 增删、`/api/plan`、`/api/playbook` CRUD、`DELETE /api/items/:id`）收拢到对应业务 composable（如 `useConnectionProviders.js`、`usePlanningAndPlaybook.js`）。
  4. **目录归位与国际化统一**：
     - 将 `components/studio/useStudioDraftActions.js` 归位至 `composables/useStudioDraftActions.js`；
     - 将 `components/AuthPage.vue` 归位至 `pages/AuthPage.vue`（更新 `App.vue` 导入）；
     - `PlanningPage.vue` 移除硬编码中文 `STATUS_META`，统一改用国际化 `wb.statusLabel()`。
  5. **移除 `useWorkbench.js` 格式化兼容重导出**：将 11 个消费方的导入直接改为 `composables/workbench/workbenchFormatters.js`，删除 `useWorkbench.js` 中的兼容重导出块。
  6. **视频样式归位**：将散落在 `video-audio-preview.css` 和 `video-style-studio.css` 的 `.vrs-*` 规则统一归位到 `video-rich-select.css`，修正过时注释，并将 `video-style-studio.css` 中泄漏的全局 `.n-base-select-menu` 规则收紧作用域。
- **验收标准**：
  - `npm --prefix frontend run build` 通过且包体积无异常膨胀；
  - `node scripts/arch-check.mjs --strict` 与 `veriloop check --fast` 0 error；
  - 如本机服务可用，运行 `node evaluation/ui-check.mjs` 做无头页面抽检（若本地库未隔离则明确标注未跑写库 E2E 并说明抽检项）。
- **通过后自动本地提交**：`refactor(frontend): split SettingsEmbeddingPane/DiagnosePage, consolidate APIs, styles and imports`

---

### [ ] Phase 5：全量文档刷新 + 防漂移硬门禁升级（`arch-check.mjs` & `.veriloop/`）
> ⚠️ **开工前须再次确认受保护文件修改授权**：本阶段涉及 `scripts/arch-check.mjs` 与 `.veriloop/**`，提交信息须附 `[guardrail-update]` 标签。

**目标**：让所有文档与当前代码 100% 同步，并建成**机器硬门禁 + 规范流程双保险**，确保未来任何修 Bug、加功能、重构或改旧代码都不会再次漂移。

- **改动清单 A — 全量纠偏并推行“防腐烂文档写法”**：
  - [AGENTS.md](../AGENTS.md)：将 `user_ai_credentials` 改为 `user_providers`；精简为“地图与硬红线”结构（把各任务字节/Token 细表收归 `docs/change-guardrails.md` 并留指针），确保**纯汉字 `≤1,200` 字且 UTF-8 `≤4 KB`**（同时满足 `AGENTS.md` 与 `doc-gardener` 预算）；新增“代码改动必同步文档与规则”红线条款。
  - [README.md](../README.md)：补齐三服务架构图（含 `render-worker-node :8002` 与 HTML+CDP 引擎）、6 服务 2C4G 内存表、真实字节/Token 分档、最新目录树（含 `video`/`report`/`tts` 与 `V1..V19`）、删除容易腐烂的手写具体单测总数（改为给出四栈测试命令，避免每次加单测都过时）。
  - [docs/change-guardrails.md](change-guardrails.md)：修正 `BudgetGuardService` → `AiDailyBudgetService`、`user_ai_credentials` → `user_providers`；更新超标大文件举例与迁移示例（`V20`）；验证表补齐 `veriloop check --fast`；**新增「第 6 节：代码改动 → 文档与约束规则同步对照表」与「防腐烂文档写作铁律」**（详见第 4 节）。
  - [docs/dev-and-test.md](dev-and-test.md)：修正 `VideoRenderOrchestrator` 委派清单（含 `VideoSceneDirectTweakService`，移除静态类误列与已退役的 `VideoService`）、修正代码历史保留上限 `5` → `8` 版、测试表补齐 `render-worker-node` 与双门禁命令、补齐 `app/rag/` 与 `app/video/` 拆分后的模块结构。
  - [docs/roadmap.md](roadmap.md)：解决“10 张 vs 19 张镜头配方”自相矛盾、移除已删 `video-studio.css` 引用、更正 `6144 tokens` / `exp/video-cinema-v2` 实验分支 / 5 服务内存 / 26 个超标文件等过时表述；对历史里程碑统一加注版本快照标签防混淆。
  - [docs/v2-benchmark.md](v2-benchmark.md)：为早期 `95 / 43` 测试数明确加注“v2.0 初始压测快照”并补充 `render-worker-node` 测试说明。
  - [docs/git-and-deps.md](git-and-deps.md)：修正“三栈依赖”标题为“四栈依赖”。
  - [agent-python/app/video/audio/assets/README.md](../agent-python/app/video/audio/assets/README.md)：补充 `bgm_{mood}.wav` 可选 CC0 音乐覆写约定。
- **改动清单 B — 零依赖升级 `scripts/arch-check.mjs`（分级防漂移引擎）**：
  1. **ERROR 硬阻断（确定性事实校验）**：
     - **真实表名防护**：把 `user_ai_credentials` 升级为 `(?:user_providers|user_ai_credentials)`；
     - **禁止已淘汰错误符号回流**：扫描 `AGENTS.md`、`docs/*.md`、`.veriloop/**`，拦截 `user_ai_credentials`、`BudgetGuardService`、`video-studio.css`、`video-studio-v2.css` 等已知幽灵名回流；
     - **文档与规则死路径检查**：解析 `AGENTS.md`、`docs/*.md`、`.veriloop/{arch,rules,profile.yaml}` 中的仓库相对路径与链接，若指向的文件/目录不存在直接报错；
     - **`AGENTS.md` 体积红线**：校验 UTF-8 字节数 `≤ 4,096 B`（且行数 `≤ 100`）；
     - **Docker 跨服务配置对账**：校验 `deploy/docker-compose*.yml` 中 `agent-python` 必含 `BACKEND_BASE_URL`、`RENDER_WORKER_URL`、`INTERNAL_TOKEN` 等核心内网变量；
     - **重大结构变更强制门禁**：若本次改动新增 Flyway `V*.sql` 或删除已被文档引用的文件，却未同步对应文档/规则，在 `--strict` 下直接阻断。
  2. **精准路径映射提示（不误卡死日常小修 Bug）**：
     - 根据本次 `git diff` 命中的路径自动打印 `[DOC-SYNC]` 必核对清单（例如改了路由 → 提示核对 `dev-and-test.md` 与 `cross-layer-contracts.md`；改了依赖 → 提示核对 `git-and-deps.md`；新增/拆分模块 → 提示核对 `architecture.yaml` 与 `_index.yaml`）。
- **改动清单 C — 修复并升级 `.veriloop/` 规则库**：
  - `.veriloop/patterns/python.yaml`：将 `user_ai_credentials` 改为 `(?:user_providers|user_ai_credentials)`；从 `PIT-0006` 晋升 2 条零误报规则（禁止 `app/llm/` 下 `.aread()`/`.aiter_lines()`、禁止 `security.py` 外同步 `socket.getaddrinfo()`）。
  - `.veriloop/arch/architecture.yaml`：补齐 `.css` 棘轮；补充 `python-tts`、`java-ai`、`java-guard`、`java-tts`、`modules/report/**` 模块定义；将 `core-api-db-contracts` 的 `useWorkbench.js` 替换为 `workbench/useWorkbench{Http,AiTasks,AuthAndBackup}.js` 并排除 `V*video*.sql` 重叠；将视频目录契约与 `render-worker-node/server.mjs` 解耦成独立契约组，根治跨层误报。
  - `.veriloop/profile.yaml`：清理不存在的 `.github/CODEOWNERS` 死路径。
  - `.veriloop/rules/_index.yaml`：收窄 `frontend-video-studio` 通配符；补全 `modules/ai/**`、`modules/tts/**`、`app/tts/**` 及视频目录源码作用域。
  - `.veriloop/rules/cross-layer-contracts.md` & `.veriloop/arch/overview.md`：修正缩写路径、更新 `&v=` 消费方路径、新增第 8 条“跨栈视频目录一致契约”、补齐 `jieba`/`edge-tts`/`numpy`/`app/tts/`。
  - `.veriloop/adr/`：将 `ADR-0001` 中的现行 Cinema V2 决策拆出为 `ADR-0002-cinema-v2-audio-first-narrated.md`（`status: accepted`），保持 ADR 生命周期规范。
- **验收标准**：
  - `node scripts/arch-check.mjs --strict` → **PASS（含全部新增文档/配置校验，0 error）**；
  - `veriloop check --fast` → **PASS（0 error，误报清零）**；
  - 故意制造 1 次临时死路径/错表名干跑验证新门禁能准确拦截，再还原。
- **通过后自动本地提交**：`chore(docs,guardrails): sync all docs, upgrade arch-check anti-drift & fix veriloop rules [guardrail-update]`

---

### [ ] Phase 6：全栈终验、归档本计划文档与交接沉淀
**目标**：端到端确认全仓库处于最佳健康态，清理临时计划文档并更新交接卡。

- **改动清单**：
  1. 跑通全四栈免费测试与构建：`backend-java` (`mvnw test`)、`agent-python` (`pytest` + `eval/run_evidence_gate_eval.py`)、`render-worker-node` (`npm test`)、`frontend` (`npm run build`)。
  2. 跑通双门禁终验：`node scripts/arch-check.mjs --strict` + `veriloop check --fast`（0 error）。
  3. **删除本临时计划文档 `docs/remediation-plan.md`**，在 [docs/roadmap.md](roadmap.md) 追加简明的一段「全仓治理与防漂移门禁升级」阶段总结，并覆盖更新根目录 [HANDOFF.md](../HANDOFF.md)（≤80 行，注明最新健康指标与未实测项）。
  4. 提醒用户可按需手工清理本地未入库的 `.local/` 缓存目录（当前累计 ~1,788 个运行期临时媒体文件），不擅自删用户数据。
- **通过后自动本地提交**：`chore(handoff): finalize health remediation, archive plan and update roadmap/HANDOFF`

---

## 4. 后续长效防漂移机制（将在 Phase 5 固化到 `AGENTS.md` 与 `docs/change-guardrails.md`）

### 4.1 代码改动 → 必同步文档与规则对照表

| 改动类型 | 必须同步核对/更新的文件 | 机器自动校验方式 |
| :--- | :--- | :--- |
| **新增/修改 Flyway 迁移（`V*.sql`）** | `docs/dev-and-test.md`、`.veriloop/rules/cross-layer-contracts.md`（若涉表结构/枚举） | `arch-check` 不可变拦截 + 迁移文档联动阻断 |
| **新增/删除/重命名/拆分模块或文件** | `docs/dev-and-test.md`、`.veriloop/arch/architecture.yaml`、`.veriloop/rules/_index.yaml` | `arch-check` 死路径 **ERROR 阻断** + 模块变动提示 |
| **修改跨栈目录资产（风格/配方/BGM/音色/字幕）** | Python + Java + Flyway SQL + Frontend + `.veriloop/rules/cross-layer-contracts.md` | `arch-check` 跨栈资产全量对账 **ERROR 阻断** |
| **修改环境变量、端口或容器编排（`deploy/`、`config.py`、`application.yml`）** | `deploy/docker-compose*.yml`、`deploy/.env.example`、`docs/git-and-deps.md` | `arch-check` Docker 必需变量对账 **ERROR 阻断** |
| **增删主依赖（`pom.xml` / `pyproject.toml` / `package.json`）** | `docs/git-and-deps.md`、`docs/roadmap.md`、`.veriloop/arch/overview.md` | `veriloop` 新依赖告警 + `arch-check` 同步提示 |
| **修改安全/计费/门禁/表名/核心类名** | `AGENTS.md`、`docs/change-guardrails.md`、`scripts/arch-check.mjs`、`.veriloop/patterns/*.yaml` | `arch-check` 幽灵旧名回流 **ERROR 阻断** |
| **修复高频/非平凡 Bug（同类第 2 次或架构级坑）** | 优先抽结构 + 补回归测试 + 视情况 `/evolve` 沉淀坑卡至 `.veriloop/pitfalls/` | `arch-check` 反跳测 + 600 行棘轮 |
| **任意阶段收尾 / 换会话前** | 覆盖更新 `HANDOFF.md`（≤80 行）；大改动额外跑一次 `doc-gardener` 巡检 | `arch-check` + `veriloop check --fast` 双跑 |

### 4.2 防腐烂文档写作铁律（借鉴 OpenAI Harness Engineering）
1. **单源事实，不手抄易腐数字**：不在 `README.md` / `AGENTS.md` 中硬写随时变化的单测总数、文件精确行数或长文件列表；需要精确口径时指向自动化脚本或单一文档节点，历史基准数据必须注明日期/版本快照。
2. **地图化入口**：根目录 `AGENTS.md` 只写「启动顺序、核心红线、按需查阅路由表」，严守 `≤1,200 汉字 / ≤4 KB`，细节下沉到 `docs/` 与 `.veriloop/`。
3. **写完代码不等于完工**：任何代码任务在收尾前必须过完「改动→文档/规则对照表 + `arch-check --strict` + `veriloop check --fast`」，确认 **0 死路径、0 门禁报错** 才算完成。

---

## 5. 附录：给 `veriloop` 插件本身的实测改进建议清单

> 基于本次在 `ordo-v2` 真实四栈仓库上的 dogfooding 体验，总结出 `veriloop` 最值得优先补齐的 6 项能力，供你后续迭代自己的插件：

1. **新增确定性自检命令 `veriloop doctor`（防规则自身腐烂）**：
   - 自动扫描 `profile.yaml`、`architecture.yaml`、`_index.yaml`、`patterns/*.yaml` 中所有 `paths` / `watch_globs` / `codeowners_path`：凡是匹配数为 **0 的死路径**（如不存在的 `.github/CODEOWNERS`）或规则正则引用的库表/符号在全库不存在（如 `user_ai_credentials`），直接报红提示规则已失效。
2. **将“文档死路径扫描”下沉为确定性 Gate（不依赖大模型逐次肉眼读）**：
   - 解析 `AGENTS.md`、`docs/**/*.md`、`.veriloop/**/*.md` 中的 Markdown 链接与仓库内反引号路径，毫秒级校验目标文件是否存在；同时校验 `AGENTS.md` UTF-8 字节预算。
3. **升级 Gate 4（`contract_groups`）彻底降噪**：
   - 为每个 contract group 增加 `exclude_globs`（避免 `V*__*.sql` 与 `V*video*.sql` 重叠导致误报）；
   - 区分“路由/Schema/实体变更”与“纯格式化/UI 辅助函数导出变更”，减少无意义的 `cross-layer-drift` 狼来了警告。
4. **改用 AST 级校验替换 Gate 2 的正则 `assertion-weakening` 判定**：
   - 当前基于行 diff 统计断言增删，重命名变量（如 `wb_doc` → `dossier_doc`）或新增测试里的防御性 `assert x is not None`（后紧跟精确 `==` 断言）会被误报为断言削弱；改为按函数体 AST 统计精确断言净变化可大幅降低误报。
5. **在 `_index.yaml` 引入 `sync_docs`（改动 → 文档联动声明）**：
   - 允许规则作者声明“改动某组路径时必须复核/同步哪些文档”，`veriloop check` 即可在终端直接给出精准的文档同步提醒或 `--strict` 拦截。
6. **补齐可选的语言级死代码/死依赖适配器接口**：
   - 为常见栈提供标准插件钩子（前端可挂 `knip`、Python 可挂 `ruff`/`vulture`、Java 可挂 `mvn dependency:analyze`），并在默认 `file_size_ratchet` 模板里将 `.css`/`.scss` 纳入前端样式文件范围。
