# HANDOFF（精简交接卡 · 每次换新会话只覆盖此文件）

> **新 AI 开工铁律**：先读 [AGENTS.md](AGENTS.md) 与本文件，**禁止上来通读全库**；先定位局部文件再读，需要架构取舍与后续规划再按需查阅 [docs/roadmap.md](docs/roadmap.md)。

---

## 1. 当前基线与已完成成果

- **仓库状态**：`main` 分支（含未提交的本地改动）：在 Steps 0–9 全链路基线之上，已完成**用户级 BYOK 文本向量化模型自由切换**全栈改造（Flyway `V2` + Python + Java + Vue 设置页），以及前期供应商空预置模型列表与液态玻璃样式优化。
- **核心架构**：前端 Vue 3 + Naive UI → `backend-java`（Spring Boot 3.4.3 / JDK 17 / MyBatis-Plus / Flyway `V1`–`V2` / Redisson，`:8080`）→ `agent-python`（FastAPI / LangGraph / Python 3.12 / `jieba` + `fastembed` 默认 `bge-small-zh-v1.5` 512d + 动态 OpenAI 兼容 Embedding / `edge-tts`，`:8001`）+ PostgreSQL 16 (`pgvector`) + Redis 7。
- **本次新增闭环（用户级 BYOK Embedding 切换）**：
  - **数据迁移（`V2__flexible_embedding_vectors.sql`）**：放开 `source_chunks.embedding` 为不定长 `vector`，新增 `source_chunks.embedding_model`/`embedding_dim` 与 `sources.index_error`，为 512/1024/1536 建部分 HNSW 表达式索引，其余维度按 `user_id` 精确检索。
  - **Python 检索与工作流**：`chunker.py` 升级为结构感知弹性父子切片（多级目录树栈、代码/公式/表格拆表补表头/列表/例题解析原子块保护、>2500 字长文自适应弹性窗口 ~850/1150 + 父块句级重叠、超长无分段 TextTiling 词法谷底与中文过渡/指代词断点、零费用面包屑上下文注入）；`draft_graph.py` 新增 11.2KB 字节保底优先保全高分完整父块；`embeddings.py` 支持动态配置、可选自定义 `dimensions` 透传与强校验、SSRF、每批 ≤10 条分片、0 自动重试与用量统计；`hybrid_search.py` 按 `embedding_model + embedding_dim` 严格隔离检索并匹配部分 HNSW 索引。
  - **Java 后端**：新增 `EmbeddingService` 与 `EmbeddingReindexWorker`（独立 Redisson 每用户重建锁，不阻塞起草），支持 `/api/connection/embedding/status`、`/probe`、`/embedding`（支持 `requestedDimension` 64–4096、识别同模型改维度触发二次确认与 `afterCommit` 异步重建）、`/reindex`（支持 `onlyFailed` 与 `forceAll` 全量重建）；嵌入调用记入 `ai_usage_logs`（`embedding_*`）不抢占聊天每日防刷上限。
  - **前端设置页与通知体系**：在设置左侧「AI」分组新增独立一级标签「文本向量化」（`SettingsEmbeddingPane.vue`，从 `SettingsAiPane.vue` 彻底解耦），支持内置免费/外部渠道切换、可搜索可手填的模型下拉框、向量维度下拉（默认自动 / 256 / 512 / 1024 / 1536 / 2048 / 自定义 64–4096）、探活、二次确认弹窗、2s 轮询重建进度、一键全量重建与失败重试、表单草稿防重置保护；全站接入 `<n-notification-provider>` + `NotificationBridge.vue` + `wb.notify()`，将临时提示条与全站 `showToast` 统一升级为右上角自动消失通知弹框。
- **本次实测验证证据（全部 `¥0` 真实模型花费）**：
  - Python `uv run pytest -q`：**52/52 PASS**（含 9 项新增：动态嵌入/自定义维度/分片/SSRF/探活/HNSW 隔离 + 多级目录树/表格补表头/例题配对/TextTiling 断点/长文自适应弹性窗口）；
  - Evidence Gate 盲测集 `uv run python eval/run_evidence_gate_eval.py --live-pg`：**16/16 (100.0%)**（实库 PostgreSQL 16.16 + Flyway `V2` 迁移已实跑通过）；
  - Java `.\mvnw.cmd test`：**111/111 PASS**（含 6 项新增 `EmbeddingServiceTest` 与 2 项既有 `ConnectionServiceTest`）；
  - 前端 `npm run build`：**PASS**（`✓ built in 1.82s`）；全栈 `/api/health` 返回 `status: "up"`（PG/Redis/Python 全绿）。
- **明确未验证项**：
  - 尚未运行无头浏览器 `node evaluation/ui-check.mjs` 对新增向量化设置区块做自动化界面回归（注意需 `MAIL_MODE=console`）；
  - 尚未在容器内执行 `docker compose up -d --build` 实跑，尚未经授权实测真实外部商业嵌入 API。

---

## 2. 核心目录与关键入口

- **Java 后端**：`backend-java/src/main/java/com/ordo/`
  - `modules/connection/`（`PresetProviders`, `ConnectionController`, `ConnectionService`, `ConnectionRepository`, `EmbeddingService`, `EmbeddingReindexWorker`）
  - `gateway/`（`PythonRagClient`, `PythonWorkflowClient`, `SourceIndexEventListener`）
  - `modules/ai/`（`AiStreamingService`, `AiWorkflowService`）
  - 数据库迁移：`V1__init_schema.sql`、`V2__flexible_embedding_vectors.sql`
- **Python 智能体**：`agent-python/app/rag/`（`embeddings.py`, `indexer.py`, `hybrid_search.py`, `evidence_gate.py`, `router.py`）与 `agent-python/app/workflows/`（`router.py`, `draft_graph.py`, `plan_graph.py`, `diagnose_graph.py`）
- **前端工程**：`frontend/src/components/`（`SettingsModal.vue`、`settings/SettingsAiPane.vue`、`settings/SettingsEmbeddingPane.vue`）

---

## 3. 绝对不能违反的反向约束与高频踩坑

1. **绝不跳过人工发布门禁**：原创内容须 `approved` 且无 `blocker` 才可标记 `published`；编辑/微调/换资料/恢复版本必须使旧审核失效。
2. **绝不破坏多租户与账本原子性**：所有 SQL 必须带 `user_id`；聊天预算只走 Redis Lua 原子 `preDeduct`/`settle`，嵌入日志（`embedding_*`）记入 `ai_usage_logs` 但不扣减聊天日上限；不删 `12000B / 1600 tokens / 0 自动重试` 护栏。
3. **向量空间隔离与并发**：检索必带 `c.embedding_model = %s AND c.embedding_dim = %s`；512/1024/1536 维须匹配 `(c.embedding::vector(N))` 以命中部分 HNSW 索引；`index_source` 写事务保留 `SELECT ... FOR UPDATE` 且向量计算在锁外执行；批量重建须在事务 `afterCommit` 后启动并使用独立重建锁。
4. **UI 与 Git 红线**：`<n-modal>` 内层根元素不加 `v-if`；纯本地零 CDN；`.env` 与真实密钥严禁输出或入库；未经用户明确授权禁止 `git commit` / `git push`。

---

## 4. 下一步待办

1. **联调与实库验收**：启动本地 PG/Redis + Python + Java 验证 Flyway `V2` 真实迁移、实库混合检索（`--live-pg`）以及 `SettingsEmbeddingSection` 无头浏览器回归（含 390px 窄屏）。
2. **容器全栈实跑与真实模型冒烟**：按需跑 `docker compose up -d --build`，并在用户授权下用真实外部嵌入 API（如通义/硅基/Ollama）与真实聊天模型做端到端冒烟验证。
