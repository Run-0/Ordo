# HANDOFF（精简交接卡 · 每次换新会话只覆盖此文件）

> **新 AI 开工铁律**：先读 [AGENTS.md](AGENTS.md) 与本文件，**禁止上来通读全库**；先定位局部文件再读，需要架构取舍与后续规划再按需查阅 [docs/roadmap.md](docs/roadmap.md)。

---

## 1. 当前基线与已完成成果

- **仓库状态**：`main` 分支已包含 Steps 0–9 全链路重构与压测、真实 SMTP 邮箱验证码（含本地 `.env` 自动加载）、液态玻璃语义按钮对比度修复，以及 v2 协作规范文档。
- **核心架构**：纯多租户双服务解耦架构——前端 Vue 3 + Naive UI（8 大工作台页面 + Open Canvas + 本地 PDF 体检 + WebAV 剪辑）→ `backend-java`（Spring Boot 3.4.3 / JDK 17 / MyBatis-Plus 3.5.10.1 / Flyway / Redisson 3.45.0，`:8080`）→ `agent-python`（FastAPI / LangGraph / Python 3.12 / `jieba` + `fastembed` ONNX `bge-small-zh-v1.5` 512d / `edge-tts`，`:8001`）+ PostgreSQL 16 (`pgvector`) + Redis 7。
- **已闭环能力**：
  - 多租户认证（滑块拼图 + 邮箱 OTP，支持 `console` 模拟与 `smtp` 真实 465 SSL 发送，失败自动释放冷却 + 本地 `.env` 自动加载 + JWT 内存态 Access + HttpOnly Refresh + Redis 限流）；
  - BYOK 多供应商托管（HKDF-SHA256 + AES-256-GCM + SSRF 防护 + Redisson 互斥锁 + Redis Lua 北京零点原子预算）；
  - 工作区全业务（Profile / Sources / Playbook / 5 态 Item 乐观锁状态机 / 10 版历史 / Diagnoses / 导入导出 / 本地分镜）；
  - 中文混合 RAG + Evidence Gate（Small-to-Big 父子块 + PG GIN BM25 + pgvector HNSW + RRF + 强/弱/无分级与 422 早停 + 跨服务异步建索引 & 读时兜底 & `SELECT ... FOR UPDATE` 行锁防并发冲突）；
  - LangGraph 5 大工作流（Plan / Review / Diagnose / 流式 Draft / 流式 Refine Open Canvas）+ Java SSE 零缓冲透传网关 + `edge-tts`；
  - 双环境部署配置（`deploy/docker-compose.yml` + 2C4G `deploy/docker-compose.prod.yml` + `deploy/Caddyfile`）。
- **已验证证据（全部 `¥0` 真实模型花费）**：
  - 前端 `npm run build` PASS；Java `./mvnw test` **103/103 PASS**（含 `MailOtpServiceTest` 与 `DotEnvEnvironmentPostProcessorTest`）；Python `uv run pytest -q` **43/43 PASS**；
  - 8 页无头浏览器回归 `node evaluation/ui-check.mjs`（含 390px 移动端）：**9/9 PASS，0 控制台报错**（历史基线，需在 `MAIL_MODE=console` 下跑）；前端液态玻璃 `warning`/`error`/`quaternary` 按钮样式已通过无头 Edge 计算样式实测验证；
  - 16 任务盲测集 `uv run python eval/run_evidence_gate_eval.py --live-pg`：**16/16 (100.0%)**；
  - 并发与性能压测 `evaluation/run_v2_benchmark.py`（详录于 [docs/v2-benchmark.md](docs/v2-benchmark.md)）：同用户 12 并发锁 `1×200 / 11×409`、6 租户 Lua 预算 `0` 超扣 `0` 泄露、PG 混合检索 P50 `69.56 ms` / P95 `77.80 ms`、Java SSE 网关 P50 附加开销 `93.14 ms`；
  - `docker compose config`（dev & prod）语法校验通过。
- **明确未验证项**：尚未在容器内执行完整 `docker compose up -d --build` 镜像构建实跑；尚未在授权下对真实外部大模型做端到端冒烟对比。

---

## 2. 核心目录与关键入口

- **Java 后端**：`backend-java/src/main/java/com/ordo/`
  - `common/`（`CryptoService`, `SsrfGuard`, `PostgresJsonbTypeHandler`, `WebStaticConfig`, `TraceIdFilter`, `DotEnvEnvironmentPostProcessor`）
  - `security/`（JWT、滑块、OTP、`SecurityConfig`）
  - `guard/`（`RedisRateLimiter`, `AiConcurrencyLockService`, `AiDailyBudgetService`）
  - `gateway/`（`PythonRagClient`, `PythonWorkflowClient`, `SourceIndexEventListener`, `AsyncConfig`）
  - `modules/`（`auth`, `connection`, `workspace`, `importer`, `item`, `ai`, `tts`）
  - 数据库迁移：`backend-java/src/main/resources/db/migration/V1__init_schema.sql`
- **Python 智能体**：`agent-python/app/`（`rag/`, `llm/client.py`, `workflows/`, `tts/`）与 `agent-python/eval/run_evidence_gate_eval.py`
- **前端工程**：`frontend/src/`（改动须重跑 `npm run build`）
- **部署与评测**：`deploy/`、`evaluation/ui-check.mjs`、`evaluation/run_v2_benchmark.py`、`evaluation/mock_llm_server.py`、`docs/v2-benchmark.md`

---

## 3. 绝对不能违反的反向约束与高频踩坑

1. **绝不跳过人工发布门禁**：原创内容必须处于 `approved` 且无 `blocker` 才可标记 `published`；编辑/微调/换资料/恢复版本必须使旧审核失效；`groundedness='weak'` 保留人工核实提醒。
2. **绝不破坏多租户与账本原子性**：所有 SQL 必须带 `user_id` 约束；预算只走 Redis Lua 原子 `preDeduct`/`settle`（单位：毫），不绕过锁、不删 `12000B / 1600 tokens / 0 自动重试` 护栏。
3. **接口与协议高频细节**：
   - 健康检查返回 `status: "up"`；新建选题为 `POST /api/plan`；AI 核查为 `POST /api/items/{id}/review` (`{"aiVerify": true}`)；
   - `/api/connection/provider` 严格白名单不含 `"model"` 字段（由 `syncModels: true` 同步）；
   - Spring `SseEmitter` 输出 `event:delta`（无空格），FastAPI 输出 `event: delta`（有空格）；
   - Python 建索引写事务内必须保留 `SELECT 1 FROM sources ... FOR UPDATE` 防并发覆盖冲突，且 ONNX 推理必须在行锁事务外完成。
4. **UI 铁律**：用户一眼能看懂的地方不偷加解释性副标题或括号小字；`<n-modal>` 内层根元素不加 `v-if`；PDF 与液态玻璃坚持纯本地零 CDN。
5. **安全与 Git 红线**：`.env` 与任何真实密钥严禁输出或入库；未经用户明确授权禁止 `git commit` / `git push` 或破坏性 Git 命令。

---

## 4. 下一步待办

1. **容器全栈实跑与质量打磨**：按需在本地 Docker 执行一次完整 `docker compose up -d --build` 验收，排查镜像打包与首次冷启动细节，再进入下一阶段产品体验与质量优化（详见 [docs/roadmap.md](docs/roadmap.md)）。
2. **回归注意**：运行 `evaluation/ui-check.mjs` 前须临时切换为 `MAIL_MODE=console`，避免触发真实 SMTP 发信。
3. **后续论文与实证准备**：待核心体验收敛后，按授权规划真实模型对照实验并归档原始记录。
