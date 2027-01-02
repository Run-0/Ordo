# Ordo v2 — 面向一人公司的多租户 AI 运营智能体工作台

**Ordo v2** 是一套面向独立创作者 / 一人公司的内容运营 AI 工作台，采用 **Vue 3 + Spring Boot 3.4 (JDK 17) + FastAPI / LangGraph (Python 3.12) + Node 22 无头渲染服务 + PostgreSQL 16 (pgvector) + Redis 7 (Redisson)** 三服务解耦架构。

系统围绕**「定位与规则 → 知识库沉淀 → 选题策划 → 有依据流式起草与 Open Canvas 局部微调 → 人工门禁审核 → 发布与电影感代码视频制作 → 数据复盘与 AI 诊断」**构建完整闭环，在工程上重点解决了多租户隔离、AI 费用防刷零超扣、检索防幻觉受控停止（Evidence Gate）、跨服务流式透传与声明式 HTML+CDP 视频渲染等生产级问题。

---

## 1. 系统架构

```mermaid
flowchart LR
    User["浏览器 · Vue 3 + Naive UI<br/>8 大工作台页面 / Open Canvas / 视频工坊"]
    Caddy["Caddy 2<br/>HTTPS + SSE 零缓冲反代<br/>(flush_interval -1)"]

    subgraph JavaSvc["backend-java · Spring Boot 3.4.3 (JDK 17, :8080)"]
        Auth["多租户认证<br/>JWT + 滑块拼图 + 邮箱 OTP"]
        Guard["Redis 护栏与密钥<br/>Redisson 分布式锁 / Lua 原子预算<br/>AES-256-GCM + HKDF / SSRF 防护"]
        Biz["核心业务与 5 态状态机<br/>MyBatis-Plus 乐观锁<br/>工作区 / 文档导入 / 视频项目编排"]
        GW["异步 SSE 透传网关<br/>WebClient + SseEmitter + TraceId"]
    end

    subgraph PySvc["agent-python · FastAPI + LangGraph (Python 3.12, :8001)"]
        RAG["中文双路混合检索<br/>Small-to-Big 父子块 + jieba<br/>PG GIN BM25 + pgvector HNSW + RRF"]
        Gate["Evidence Gate 证据评估<br/>强 / 弱 / 无分级 + HTTP 422 早停"]
        Graphs["LangGraph 状态图与视频编排<br/>Plan / Draft(SSE) / Refine(SSE)<br/>Review / Diagnose / Storyboard / SceneCode"]
        Audio["音频与语音引擎<br/>edge-tts 词级对齐 + NumPy DSP 配乐/拟音"]
    end

    subgraph RenderSvc["render-worker-node · Node 22 (:8002, render_internal)"]
        CDP["原生 WebSocket CDP + Chromium<br/>HTML+CSS+SVG 渲染 / DOM 质检<br/>6 帧拼图 / FFmpeg 编码"]
    end

    PG[("PostgreSQL 16<br/>+ pgvector HNSW<br/>+ GIN 全文索引")]
    Redis[("Redis 7<br/>限流 / 分布式锁 / 原子预算")]
    LLM["OpenAI 兼容大模型 API<br/>(BYOK 用户自带密钥)"]

    User --> Caddy --> JavaSvc
    JavaSvc --> PG
    JavaSvc --> Redis
    GW -- "内网 HTTP/SSE + X-Internal-Token + X-Trace-Id" --> PySvc
    PySvc -- "内网 render_internal + X-Internal-Token" --> RenderSvc
    PySvc --> PG
    Graphs --> LLM
```

---

## 2. 三服务职责与核心工程亮点

| 维度 | 工程设计与落地细节 |
| :--- | :--- |
| **三服务清晰解耦** | **Spring Boot 3.4** 独占多租户鉴权、5 态确定性状态机、MyBatis-Plus 乐观锁、BYOK 密钥加密（`user_providers`）、分布式锁与费用结算；**FastAPI + LangGraph** 专注 RAG 索引检索、Evidence Gate、流式状态图编排、视频分镜/代码生成与音频合成；**Node 22 (`render-worker-node`)** 零生产 npm 依赖，专注无头浏览器 HTML+CSS+SVG 视频渲染与 FFmpeg 编码。 |
| **多租户安全与 BYOK 密钥保护** | JWT 内存态 Access Token + HttpOnly Refresh Token；滑动拼图人机验证（轨迹校验）+ 邮箱 OTP；用户 API Key 通过 **HKDF-SHA256 派生租户子密钥 + AES-256-GCM** 加密存于 `user_providers`；出站调用内置 **SSRF 防护**（fail-closed 异步 DNS + 连接期 IP Pinning，拦截私网/环回/云元数据地址、禁用重定向）。 |
| **Redisson 分布式锁 + Redis Lua 原子防刷** | 单用户 AI 并发请求由 **Redisson 锁**精确互斥（并发冲突毫秒级返回 HTTP `409`）；每日费用上限按北京时间 `00:00` 切分，以「毫（`1/10000` 元）」为单位在 **单条 Redis Lua 脚本**内完成原子预扣（`preDeduct`）与多退少补精确结算（`settle`），杜绝并发超扣。 |
| **中文混合检索 + Evidence Gate (CRAG)** | 基于标准 `pgvector/pgvector:pg16`（无需定制中文镜像）：Python `jieba` 预分词写入 `tsvector` GIN 索引 + 本地零费用 `fastembed` ONNX（`BAAI/bge-small-zh-v1.5`, 512 维，支持用户级动态 BYOK Embedding 或纯 BM25）写入 HNSW 向量索引，双路召回经 RRF 融合与父块回溯进入 **Evidence Gate**——缺料/弱依据提前返回 HTTP `422` 阻断幻觉，并精准计费 422 前的扩词消耗。 |
| **LangGraph 流式生成 + Java SSE 零缓冲透传** | `draft_graph` / `refine_graph` 实现流式未闭合 JSON 字段增量提取与 Open Canvas 划选无损局部替换；Java 网关通过 `WebClient` + `SseEmitter` + 隔离线程池实时透传首字，落库前执行终态防脏写校验（`revision`/资料指纹），客户端断连或超时可靠释放分布式锁。 |
| **电影感代码视频引擎（HTML+CDP+音频优先）** | 支持 16:9 / 9:16 双画幅、19 张镜头配方卡、分句物理隔离与硬锁微调、VLM 视觉审片闭环、`edge-tts` 词级对齐旁白 + 15 首 NumPy DSP 商用无版权配乐 + 静音/SRT 双轨导出；首段样片门禁控本，并由独立内网 `render-worker-node` 进程隔离执行渲染。 |

---

## 3. 核心压测指标与四栈零费用验证入口

以下压测与盲测指标来自 v2.0 核心引擎实测快照，完整口径与一键复现步骤见 [`docs/v2-benchmark.md`](docs/v2-benchmark.md)：

| 评测维度 | 实测结果（v2.0 基准快照） |
| :--- | :--- |
| **16 任务独立盲测集（Evidence Gate · Live PG 16）** | 总体准确率 **`81.2% -> 100.0%`（16/16）**，缺料早停率 **`25.0% -> 100.0%`（4/4）**，有效放行率 **`100.0%`（12/12）** |
| **同用户 12 并发 Redisson 分布式锁** | 精确 **`1` 成功 / `11` 快速 409**（409 拒绝 P95 **`152.79 ms`**），0 重复计费，释放后立即可重入 |
| **6 租户并发 Redis Lua 原子预算与隔离** | 30 次突发请求精确放行 12 次、触顶拦截 18 次，**0 超扣**、**PG 与 Redis 账本 0 偏差**、**0 跨租户泄露** |
| **PG 16 中文双路混合检索延迟（50 次查询）** | 含本地 CPU ONNX 向量化 + GIN/HNSW + RRF：**P50 `69.56 ms`** / **P95 `77.80 ms`** / **P99 `78.93 ms`** |
| **Java SSE 网关代理首字附加开销** | 端到端含鉴权/锁/预扣/快照读：**P50 附加 `93.14 ms`** |

**本地四栈零费用测试与双门禁验证命令**（不硬抄随时增长的单测总数，以命令实时输出为准）：

```bash
cd backend-java && ./mvnw test                       # Windows 使用 .\mvnw.cmd test (JDK 17)
cd agent-python && uv run pytest -q                  # RAG / LLM / LangGraph / 视频引擎测试
cd agent-python && uv run python eval/run_evidence_gate_eval.py
npm --prefix render-worker-node test                 # Node 22 无头渲染服务单测
npm --prefix frontend run build                      # 前端生产构建验证
node scripts/arch-check.mjs --strict                 # 跨层边界 / 棘轮 / 跨栈目录 / 文档防漂移门禁
veriloop check --fast                                # 规则库与静态模式检查
```

---

## 4. 目录结构

```text
ordo-v2/
├── frontend/                  # Vue 3 + Vite + Naive UI（8 大工作台页面 + 视频工坊 + 本地 pdfjs-dist）
├── render-worker-node/        # Node 22 原生 WebSocket CDP 无头浏览器视频渲染服务（零生产 npm 依赖，:8002）
├── backend-java/              # Spring Boot 3.4.3 + MyBatis-Plus + Flyway + Redisson
│   ├── src/main/java/com/ordo/
│   │   ├── common/            # CryptoService(AES-GCM+HKDF), SsrfGuard, TraceIdFilter, WebStaticConfig
│   │   ├── security/          # JWT, 滑块人机验证, 邮箱 OTP, SecurityConfig
│   │   ├── guard/             # RedisRateLimiter, AiConcurrencyLockService, AiDailyBudgetService(Lua)
│   │   ├── gateway/           # PythonRagClient, PythonWorkflowClient(SSE), PythonVideoClient, AsyncConfig
│   │   └── modules/           # auth, connection, workspace, importer, item, report, ai, tts, video
│   └── src/main/resources/db/migration/   # Flyway 递增迁移脚本 V1..V19（严格只增不改）
├── agent-python/              # FastAPI + LangGraph + fastembed + jieba + edge-tts + numpy
│   ├── app/rag/               # chunker, embeddings, indexer(FOR UPDATE), hybrid_search, evidence_gate/*
│   ├── app/llm/               # AsyncLlmClient + adapters(chat/responses) + dialects + SSRF security
│   ├── app/workflows/         # plan / review / diagnose / draft(SSE) / refine(SSE) LangGraph 状态图
│   ├── app/video/             # router, schemas, media_helpers, renderer_client, workflows/, styles/, audio/, facts/
│   ├── app/tts/               # edge-tts 语音目录与合成服务
│   └── eval/                  # 16 任务盲测集评测脚本（支持 --live-pg）
├── deploy/                    # docker-compose.yml（本地完整栈）+ docker-compose.prod.yml（6 服务 2C4G + Caddy）
├── evaluation/                # ui-check.mjs（无头浏览器回归）+ run_v2_benchmark.py + mock_llm_server.py
├── scripts/arch-check.mjs     # 零依赖架构边界、600 行棘轮、跨栈资产对账与文档防漂移门禁
├── .veriloop/                 # 规则库、架构声明、静态模式规则、坑卡与 ADR
└── docs/                      # 变更护栏、开发测试规范、依赖部署指南、演进路线与压测报告
```

---

## 5. 快速启动

### 方式 A：Docker Compose 一键启动（本地 / WSL2 推荐）

```bash
cd deploy
docker compose up -d --build
# 就绪后浏览器访问：http://127.0.0.1:8080
```

### 方式 B：2C4G 云服务器生产部署（自动 HTTPS + 内存限额 + 关闭 dev 调试端点）

```bash
cd deploy
cp .env.example .env
# 编辑 .env：填写域名 ORDO_DOMAIN、强随机 JWT_SECRET / EMAIL_OTP_SECRET / MASTER_KEY / INTERNAL_TOKEN 与 SMTP 配置
docker compose -f docker-compose.yml -f docker-compose.prod.yml --env-file .env up -d --build
```

> 2C4G 内存预算（6 服务 `mem_limit` 上限合计 `3648m + 256m shm`）：常驻 5 服务 `postgres` 768m（`shared_buffers=256MB`）+ `redis` 192m（`maxmemory 128mb`, `noeviction`）+ `agent-python` 768m（1 worker 常驻 ONNX）+ `backend-java` 768m（`-Xms256m -Xmx512m`）+ `caddy` 128m = **2624m**；外加按需突发渲染的 `render-worker-node` **1024m + 256m shm**（仅在视频渲染期间拉起无头浏览器，高并发视频渲染建议 4C8G）。

### 方式 C：混合本地开发（Docker 仅跑 PG/Redis，本机直跑 Maven + uv + Node + Vite）

```bash
# 1. 启动基础中间件
cd deploy && docker compose up -d postgres redis

# 2. 启动无头视频渲染服务 (:8002，使用视频功能时启动)
cd render-worker-node && node server.mjs

# 3. 启动 Python 智能体服务 (:8001)
cd agent-python && uv sync && uv run uvicorn app.main:app --host 127.0.0.1 --port 8001 --reload

# 4. 构建前端并启动 Spring Boot (:8080)
cd frontend && npm ci && npm run build
cd backend-java && ./mvnw spring-boot:run
```

---

## 6. 安全与护栏红线

* **模型只是建议者，程序负责强制门禁**：模型无权自行发布，任何正文编辑自动使旧审核记录失效，阻断项未清除禁止进入待发布。
* **零静默烧钱设计**：按任务分档强制单次请求字节上限（常规 `12,000 B` / 视频规划与分镜 `24,000 B` / 视频场景代码 `64,000 B`）、非视频接口最大输出 `1,600` tokens（`video_*` 任务不传 `max_tokens` 上限，由每日原子预算 + Redisson 单用户并发锁 + 0 自动重试保障费用安全），细表见 [`docs/change-guardrails.md`](docs/change-guardrails.md)。
* **默认本机安全**：生产模板强制关闭 `/api/auth/dev-captcha`、`/api/auth/dev-inbox` 与 `ALLOW_LOCAL_HTTP`，不向公网暴露 PostgreSQL / Redis / Python / Render Worker 内网端口。
