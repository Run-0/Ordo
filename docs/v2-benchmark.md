# Ordo v2 工程压测、并发隔离与评测报告

> 本报告所有数据均来自本机实测（WSL2 Ubuntu Docker 运行真实 PostgreSQL 16 + pgvector 与 Redis 7，Windows 本机运行 Spring Boot 3.4.3 + FastAPI + ONNX `BAAI/bge-small-zh-v1.5`），AI 接口使用仓库内置的零费用本地模拟服务 `evaluation/mock_llm_server.py`，**¥0 外部 API 费用且任何环境可一键复现**。

---

## 1. 测试环境与口径说明

| 项目 | 实测配置 |
| :--- | :--- |
| **Java 业务与网关服务** | Spring Boot 3.4.3 / JDK 17.0.14 / MyBatis-Plus 3.5.10.1 / Redisson 3.45.0 (`-Xms256m -Xmx512m`) |
| **Python 智能体与 RAG 服务** | Python 3.12 / FastAPI / LangGraph / `fastembed` (`BAAI/bge-small-zh-v1.5`, 512 维 CPU ONNX) / `edge-tts` |
| **数据库与缓存** | PostgreSQL 16 (`pgvector/pgvector:pg16`, GIN + HNSW 索引) + Redis 7 (`redis:7-alpine`, AOF) |
| **上游大模型口径** | 本地 `evaluation/mock_llm_server.py`（严格区分：PG/Redis/ONNX/Java 网关耗时为**真实系统耗时**；LLM 推理耗时为模拟可控延迟，不代表公网模型推理速度） |
| **复现脚本** | `evaluation/run_v2_benchmark.py`、`evaluation/ui-check.mjs`、`agent-python/eval/run_evidence_gate_eval.py` |

---

## 2. 核心压测结果汇总

### 2.1 同用户高并发分布式锁（Redisson）

* **场景**：单用户同时发起 **12 路并发** `POST /api/items/{id}/review`（开启 `aiVerify: true`，上游持锁 350ms），验证互斥防重与锁释放。
* **实测结果**（Run `1797499270`）：

| 指标 | 实测值 | 预期 / 结论 |
| :--- | :---: | :--- |
| 并发请求总数 | `12` | — |
| 成功放行（HTTP `200`） | **`1`** | 精确互斥，仅 1 路进入模型调用 |
| 分布式锁快速拒绝（HTTP `409`） | **`11`** | 0 异常、0 重复计费 |
| 409 拒绝延迟（P50 / P95 / Max） | **`150.45 ms` / `152.79 ms` / `152.90 ms`** | 毫秒级快速失败，不阻塞后端线程池 |
| 完成后再次请求（锁释放验证） | **HTTP `200`** | `finally` 块可靠释放锁 |
| 数据库计费流水 `ai_usage_logs` 条数 | **`2`**（突发 1 + 后续验证 1） | 严格一致，无幽灵扣费 |

---

### 2.2 多租户并发隔离与 Redis Lua 原子防刷预算

* **场景**：**6 个独立租户并发**各自连续发起 **5 次** AI 核查请求（共 30 次），每租户每日防刷限额设为 `¥0.06`（单次计费 `¥0.03`），验证 Redis Lua 原子 `preDeduct` / `settle` 与多租户数据隔离。
* **实测结果**：

| 指标 | 实测值 | 结论 |
| :--- | :---: | :--- |
| 并发租户数 × 每租户请求数 | `6 × 5 = 30` | — |
| 预算内放行总数（HTTP `200`） | **`12`**（每租户精确 `2` 次 = `¥0.0600`） | 精准贴线 |
| 触顶拦截总数（HTTP `400/429`） | **`18`**（每租户精确拦截 `3` 次） | 预算触顶即停 |
| 预算超扣次数（`spent > limit`） | **`0`** | **零超扣** |
| Redis 结算额与 PG `ai_usage_logs` 偏差 | **`0`** | 账本 100% 一致 |
| 跨租户资料/状态串读次数 | **`0`** | 严格按 `user_id` 隔离 |

---

### 2.3 中文双路混合检索延迟（PG 16 GIN BM25 + pgvector HNSW + RRF）

* **场景**：向 PostgreSQL 16 写入并索引 30 篇中文知识库文档（Small-to-Big 父子切分 + `jieba` 分词 GIN `tsvector` + 512 维 `BAAI/bge-small-zh-v1.5` ONNX HNSW 向量索引），预热 5 次后连续执行 **50 次混合检索**（`POST /internal/rag/search`, `topK=6`）。
* **实测结果**（端到端包含：本地 CPU ONNX 查询向量化 + PG 双路召回 SQL + Python RRF 融合与父块回溯）：

| 指标 | 实测值 |
| :--- | :---: |
| 索引规模 | 30 篇文档 / 30 父块 / 30 子块（`BAAI/bge-small-zh-v1.5`, 512d） |
| 每次检索平均 BM25 候选 / 向量候选 | `10.2` / `20.0` |
| 每次检索平均返回融合命中数 | `6.0` / `6` |
| **Min 延迟** | **`63.62 ms`** |
| **P50 中位延迟** | **`69.56 ms`** |
| **Mean 平均延迟** | **`70.70 ms`** |
| **P95 延迟** | **`77.80 ms`** |
| **P99 延迟** | **`78.93 ms`** |

> **压测捕获并修复的并发竞态**：在 30 篇文档密集写入压测中，捕获到 Java `@Async @TransactionalEventListener(AFTER_COMMIT)` 异步建索引与同步补建索引并发操作同一 `source_id` 时触发 `source_chunks_pkey` 主键冲突。已在 `agent-python/app/rag/indexer.py` 写入事务内增加行级锁 `SELECT 1 FROM sources WHERE user_id = %s AND id = %s FOR UPDATE`，实现并发建索引 100% 串行化与幂等重建（ONNX 推理保留在锁外执行，避免长事务持锁）。

---

### 2.4 Java SSE 流式网关首字转发开销（TTFT）

* **场景**：对比 Python 直连 `/internal/workflows/draft-stream` 与经由 Java 网关 `POST /api/items/{id}/ai-draft`（含 JWT 鉴权 + Redisson 锁 + Redis Lua 预扣 + PG 工作区快照读取 + `WebClient` -> `SseEmitter` 零缓冲转发）的首字到达时间（8 轮实测）：

| 指标 | 实测值 |
| :--- | :---: |
| Python 直连 SSE TTFT (P50) | `112.28 ms` |
| Java 网关端到端 SSE TTFT (P50 / P95) | `205.42 ms` / `246.16 ms` |
| **Java 网关全链路附加开销 (P50)** | **`93.14 ms`**（含鉴权、锁、预扣与快照读取） |

---

## 3. 16 任务独立盲测集（Evidence Gate 防幻觉受控停止）

复刻并接入 PostgreSQL 16 + 双路混合检索实测（`uv run python eval/run_evidence_gate_eval.py --live-pg`）：

| 评测维度 | 旧规则（仅关键词） | Ordo v2（混合检索 + Evidence Gate） |
| :--- | :---: | :---: |
| 有效放行率（有依据不误拦） | `12/12 (100.0%)` | **`12/12 (100.0%)`** |
| 缺料提前拦截率（无依据/弱依据早停） | `1/4 (25.0%)` | **`4/4 (100.0%)`** |
| **16 任务盲测总体准确率** | `13/16 (81.2%)` | **`16/16 (100.0%)`** |

---

## 4. v2.0 初始压测快照与四栈自动化验证矩阵

> 下表中的 `95 / 43` 为 **v2.0 初始压测基线快照**；随着后续视频引擎、动态 Embedding 与安全加固迭代，各栈用例规模持续增长，最新实测总数请直接运行对应命令查看。

| 验证项 | 命令 / 入口 | 实测结果（v2.0 初始快照 / 现行入口） |
| :--- | :--- | :--- |
| **Java 单元测试 + MockMvc** | `cd backend-java && .\mvnw.cmd test` | v2.0 初始快照 **95 / 95 通过**（现行以实时输出为准） |
| **Python 单元测试（RAG / Gate / LLM / LangGraph / Video / TTS）** | `cd agent-python && uv run pytest -q` | v2.0 初始快照 **43 / 43 通过**（现行以实时输出为准） |
| **Node 无头渲染服务单测** | `npm --prefix render-worker-node test` | 后续新增独立服务套件（以实时输出为准） |
| **8 页无头浏览器端到端回归** | `TARGET_BASE_URL=http://127.0.0.1:8080 node evaluation/ui-check.mjs` | **9/9 核心流程 + 390px 移动端 7 页零溢出 + 0 控制台报错** |
| **双环境 Docker Compose 校验** | `docker compose config`（开发 & 2C4G 生产模板） | **DEV & PROD 均通过** |
| **架构与规则双门禁** | `node scripts/arch-check.mjs --strict` & `veriloop check --fast` | 0 ERROR 阻断 |

---

## 5. 一键复现步骤（¥0 费用）

```bash
# 1. 启动 PostgreSQL 16 + Redis 7（WSL2 / Linux）
cd deploy && docker compose up -d postgres redis

# 2. 分别启动模拟模型(:18080)、FastAPI(:8001)、Spring Boot(:8080)
cd agent-python && uv run python ../evaluation/mock_llm_server.py 18080
cd agent-python && ALLOW_LOCAL_HTTP=true uv run uvicorn app.main:app --host 127.0.0.1 --port 8001
cd backend-java && ./mvnw spring-boot:run -Dspring-boot.run.arguments="--ordo.guard.allow-local-http=true"

# 3. 运行 8 页真实浏览器回归
TARGET_BASE_URL=http://127.0.0.1:8080 MOCK_LLM_BASE_URL=http://127.0.0.1:18080 node evaluation/ui-check.mjs

# 4. 运行并发锁、原子预算、混合检索与 SSE 压测
cd agent-python && uv run python ../evaluation/run_v2_benchmark.py

# 5. 运行 16 任务独立盲测集（实时连接 PG 16）
cd agent-python && uv run python eval/run_evidence_gate_eval.py --live-pg
```
