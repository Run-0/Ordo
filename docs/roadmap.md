# Ordo v2 演进路线、架构取舍与开源引用清单

本文档记录 Ordo v2 的已达成基线、关键工程选型取舍、开源组件与思路引用清单，以及下一阶段质量打磨与实证研究方向（精简维护，不堆砌过时流水账）。

---

## 1. 当前已完成基线（v2.0 核心双服务闭环）

已完成从单机原型向生产级多租户双服务架构的 10 步重构（提交 `06604a6` → `b4b1210`）：

- **安全与多租户底座**：PostgreSQL 16 Schema（15 表 + Flyway `V1`）+ 滑块拼图 + 邮箱 OTP + JWT/HttpOnly Refresh + Redis 限流 + HKDF/AES-256-GCM BYOK 加密 + SSRF 防护。
- **并发与费用护栏**：Redisson 单用户互斥锁 + Redis Lua 北京时间零点原子预算（毫单位 `preDeduct`/`settle`）+ `12000B / 1600 tokens / 0 自动重试` 硬护栏。
- **核心内容闭环**：8 大 Vue 3 页面完全兼容、5 态确定性状态机与 MyBatis-Plus 乐观锁、10 版历史快照、导入导出迁移、本地分镜与 WebAV 视频剪辑。
- **中文混合 RAG + Evidence Gate**：`jieba` 预分词 + PG GIN BM25 + 本地零费用 `fastembed` (`BAAI/bge-small-zh-v1.5`, 512d) + pgvector HNSW + RRF + 父子块回溯 + 强/弱/无证据门禁（422 早停）+ 跨服务异步建索引、读时兜底与 `SELECT ... FOR UPDATE` 防并发冲突。
- **LangGraph 编排与流式透传**：Plan / Review / Diagnose / 流式 Draft / 流式 Refine (Open Canvas) + Java `WebClient`/`SseEmitter` 零缓冲网关 + `edge-tts` 语音合成。
- **工程验证与部署模板**：Java `95/95` + Python `43/43` + 8 页无头浏览器回归（含 390px）+ 16 任务盲测集 `100%` + 并发/检索/SSE 压测报告（见 [v2-benchmark.md](v2-benchmark.md)）+ 本地/2C4G 生产 Docker Compose & Caddy 模板。

---

## 2. 关键架构取舍记录（问题 → 方案 → 选择 → 代价）

| 决策主题 | 面临的问题 | 最终选择与理由 | 代价与退回路径 |
| :--- | :--- | :--- | :--- |
| **Java + Python 双服务解耦** | 单一语言同时承载多租户交易状态机与 RAG/LangGraph 生态割裂 | **Spring Boot 3.4** 管状态机/鉴权/锁/结算；**FastAPI + LangGraph** 管 RAG/工作流/TTS，内网 Token 通信 | 增加跨服务通信与联调复杂度；通过 `X-Trace-Id`、统一异常映射与 Docker Compose 收口 |
| **ORM 选型：MyBatis-Plus + JdbcTemplate** | 需要精细掌控 PostgreSQL JSONB、复合主键与自定义 SQL | 选用 **MyBatis-Plus 3.5.10.1 + JdbcTemplate**，不引入 Spring Data JPA | 需显式维护 SQL 与 `PostgresJsonbTypeHandler`，换来零隐式 N+1 与可控执行计划 |
| **中文混合检索零定制镜像** | 官方 PG 镜像不含中文分词插件，自编镜像维护重 | 坚持标准 `pgvector/pgvector:pg16`：Python `jieba` 预分词写 `tsv`（GIN）+ `vector(512)`（HNSW）+ Python RRF 融合 | 分词逻辑在应用层执行；若日后换全文引擎，只需替换 `indexer.py` 与 `hybrid_search.py` |
| **默认本地 ONNX Embedding** | 调外部 Embedding API 产生额外费用与网络抖动 | 默认本地 `fastembed` (`BAAI/bge-small-zh-v1.5`, 512d)，支持通过配置切换 OpenAI 兼容或纯 BM25 (`disabled`) | `agent-python` 需常驻约 ~400-768MB 内存；低配环境可一键降级为 `disabled` |
| **用户级 BYOK 动态 Embedding** | 用户希望将默认 512d 本地模型切换为自有外部/Ollama 嵌入 API，且模型维度各异、向量空间不可混用 | Flyway `V2` 放开 `source_chunks.embedding` 为不定长 `vector` + 512/1024/1536 部分 HNSW 表达式索引；Java 独立解耦配置与按次解密透传，前置 `/embeddings` 探活自动探测维度，二次确认后独立互斥锁后台异步重建，重建期 BM25 兜底，账本单列 `embedding_*` 不抢占聊天每日防刷上限 | 外部 API 建索引与检索存在网络抖动与少量费用；通过 0 自动重试、单批 ≤10 条分片、检索降级 BM25 及一键切回内置模型兜底 |
| **结构感知弹性父子切片** | 长文档按固定 620/240 字硬切会腰斩表格/代码/例题并丢失多级目录语境，纯全篇语义切分成本高且块长失控 | 升级 `chunker.py` 为多级标题树栈 + 原子块保护（代码/公式/表格拆表补表头/列表/例题解析对）+ 按文档长度自适应弹性窗口（>2500 字自动放宽至 ~850/1150）+ 零费用面包屑上下文向量化 + 超长无分段 TextTiling 词法谷底与过渡/指代词断点 + `draft_graph.py` 11.2KB 优雅保底裁剪 | 不额外消耗 LLM 摘要或句级嵌入费用；后续若需极限精排可再独立扩展可选 Rerank 模块 |
| **跨服务索引一致性** | Java 写库与 Python 建索引异步解耦，存在延迟与并发覆写风险 | `AFTER_COMMIT` 异步触发 + Python 读时同步兜底（`ensure_sources_indexed`）+ PG 行锁 `SELECT ... FOR UPDATE` + 外键级联删除 | 首次未索引资料查询略有补建耗时；无需引入 Kafka/MQ 等额外重型中间件 |
| **2C4G 轻量云部署方案** | 需同时控制服务器成本与 SSE 实时体验 | `docker-compose.prod.yml` 对 5 服务严格限额（总计 ~2.6GB），Caddy 配 `flush_interval -1` 零缓冲透传 HTTPS/SSE | 单机单 Worker 适合个人与小团队并发；未来扩容可独立水平扩展 Java/Python 无状态层 |
| **原生 Skia 服务端视频引擎（Canvas 2D · V3 16:9 纯无旁白电影升级）** | V2 9:16 3–4 秒硬切与模板卡片导致 PPT 感；重型 Chromium 方案内存高、易闪帧 | 收口至纯 Canvas 2D（`core/lib.js`）+ Node `@napi-rs/canvas` 原生 Skia 直推 FFmpeg `rawvideo` 管道（Docker `internal:true` 沙箱）；V3 升级为主推 **1920×1080（16:9）连续长段（14–26s 撑 3–6 句底部电影字幕）**、两阶段导演流（先找日常具象物再写逐句动作分镜）、放开 `video_scene_code*` 至 `6144` tokens（150–350 行从零手绘）、双套 6 帧 3×2 拼图 + 可选 BYOK VLM 无字幕盲测 4 问、30 秒首段样片门禁、`cinema_sfx` 事件拟音 + `-28dBFS` 环境底噪，每段首尾统一 `0.35s` 黑场淡入淡出继续保持 `<1s -c:v copy` 无损瞬拼与 0ms SRT 漂移，同时向后兼容历史 9:16 项目与 `narrated`/`beat_sync` | 单段 6144 tokens 仅限视频代码生成白名单，由首段 30 秒样片门禁与日预算严格控本；本地无系统 FFmpeg 时由 `ffmpeg-static` 兜底 |
| **V5/V6 声明式 HTML+CSS+SVG 渲染管线与三阶段减重重构（A/B/C）** | Canvas 2D 需手算像素坐标易重叠；双引擎（Canvas 2D + HTML）、历史道具库/9:16/配音分支及前端 5,170 行 / Java 2,934 行巨石单文件导致构建沉重与维护困难 | **阶段 A（`6739837`）**：收口为单轨 16:9 无头浏览器引擎（Node 22 原生 WebSocket CDP + `motion_runtime.js` + `html_runner.mjs`），帧差检测与 6 帧/锚点拼图全迁至浏览器离屏 `<canvas>`，`render-worker-node` 生产 npm 依赖清零、`Dockerfile` 零 `npm install`；解除 `agent-python` 硬 `depends_on`；移除 `@webav/av-cliper`、道具库、`LocalStoryboardService` 与 9:16/`narrated` 分支；V6 完成 4 种非卡片画法与 7 套去卡片化主题解耦（Flyway `V13`/`V14`）。**阶段 B**：`App.vue` 懒加载 `VideoPage`（非视频页零下载），`VideoPage.vue` 缩为 291 行薄壳并拆出 `useVideoStudio.js` + `video-studio.css` + 5 个子组件。**阶段 C**：`VideoService.java` 缩为 225 行薄门面，拆为 `VideoAssetService` / `VideoPlanningService` / `VideoRenderOrchestrator` / `VideoExecutionSupport` 4 个无环职责类，`VideoController` 直连各域且接口与护栏 100% 不变 | 无头 Chromium 需禁用 `backdrop-filter` 并坚持单任务串行渲染（2C4G 覆写限额 `1024m`）；旧版 Canvas 2D 历史片段明确提示点「整段重新生成」升级；本地 Windows 无系统 `ffmpeg` 时由 `devDependencies` 中的 `ffmpeg-static` 动态兜底 |

---

## 3. 开源依赖与设计借鉴清单（合规与论文留痕）

> 严格区分**实际引入的开源依赖**与**仅做公开资料调研的概念借鉴**；核心多租户业务、状态机、Evidence Gate、预算 Lua 脚本、SSRF/加密护栏与前端页面均为原创实现。

### 3.1 实际引入的核心开源依赖
- **后端 Java (`backend-java/pom.xml`)**：Spring Boot `3.4.3` (Apache-2.0)、MyBatis-Plus `3.5.10.1` (Apache-2.0)、Flyway (Apache-2.0)、Redisson `3.45.0` (Apache-2.0)、JJWT `0.12.6` (Apache-2.0)、PostgreSQL JDBC Driver (BSD-2-Clause)。
- **后端 Python (`agent-python/pyproject.toml`)**：FastAPI (MIT)、LangGraph (MIT)、Pydantic (MIT)、HTTPX (BSD-3-Clause)、psycopg 3 (LGPL-3.0)、jieba (MIT)、fastembed (Apache-2.0，默认模型 `BAAI/bge-small-zh-v1.5` MIT)、edge-tts (LGPL-3.0)。
- **前端 (`frontend/package.json`)**：Vue `^3.5.46` (MIT)、Naive UI `^2.45.3` (MIT)、Vite `^8.4.1` (MIT)、`pdfjs-dist@^6.5.438` (Apache-2.0)、`@wxperia/liquid-glass-vue@^1.0.9` (MIT)。
- **基础设施 (`deploy/`)**：PostgreSQL 16 + pgvector (PostgreSQL License)、Redis 7、Caddy 2 (Apache-2.0)。
- **视频无头渲染服务 (`render-worker-node/package.json`)**：**零生产第三方 npm 依赖**（纯 Node 22 原生 WebSocket CDP 驱动系统 Chromium/Edge + FFmpeg）；`devDependencies` 仅保留 `ffmpeg-static@^5.2.0` (GPL-3.0 静态构建包装，仅用于本地 Windows 无系统 `ffmpeg` 时动态开发兜底，Docker 生产镜像使用 Debian 系统 `ffmpeg` 且跳过 `npm install`)。

### 3.2 公开思路调研（未复制第三方源码）
- **多租户与 BYOK 审计思路**：参考 Memos（租户隔离与简洁存储契约）、LibreChat / Open WebUI（BYOK 密钥托管与周期用量审计）与 OWASP 认证/加密实践，全部原创实现。
- **工作流与交互参考**：参考 CRAG / RAG（证据分级与早停思想）、Open Canvas（划选局部微调交互）、Ant Design X（思考过程可视化反馈）与公开内容运营工作流分析，均结合本系统业务闭环独立设计实现。
- **用户级嵌入模型切换与重建交互参考**：调研 Dify（切换确认与后台异步迁移进度/失败单篇重试）、Cherry Studio（`/models` 名称特征筛选嵌入候选 + 强前置验证）与 AnythingLLM（独立 Embedder 偏好区块），未复制第三方源码，结合本系统 `sources` 原文持久与 BM25 混合检索能力独立实现。
- **代码驱动知识视频视觉与风格体系参考**：调研 `HeyChengC/vibe-knowledge-film`（夜曲/寓言双母版调性、三层视差舞台、80% 纯净画面与底部极简单行电影字幕）、`lemomo-ai/lemo-opuscar`（`DIRECTOR` 镜头语言与长篇 `STYLE.md` 视觉规范解耦）与 `andyhuo520/vibe-knowledge`（知识溯源与渲染期画面质检），未复制第三方源码，结合本系统服务端原生 Skia（`@napi-rs/canvas`）与多租户安全沙箱完全原创实现。
- **代码视频多轮视觉精修与情景记忆参考**：调研 `showlab/Code2Video`（ICML，Critic 视觉锚点网格辅助 VLM 精确坐标纠偏）、`jwj1342/Paper2Manim`（ManimAgent，EMNLP，正/负双通道情景记忆 $\mathcal{M}^+/\mathcal{M}^-$ 分离用户意图与已验证避坑清单）、`TIGER-AI-Lab/TheoremExplainAgent`（ACL Oral，局部补丁纠错与视觉质检轮次解耦及严重度分级）与 `stackblitz/bolt.new` / `langchain-ai/open-canvas`（默认收起的单行可勾选诊断条与一键续修交互），未复制第三方源码，全部结合 Ordo v2 的 Skia 渲染管线与多租户版本史原创落地实现。
- **V5/V6 声明式 HTML+CSS+SVG 渲染管线、按段配版与设计变量体系参考**：借鉴 Remotion / Motion Canvas / `heygen-com/hyperframes` / `anymotion-agent/anymotion` 的「确定性时间函数驱动 + 语义设计 Token（Design Tokens）+ Flexbox/Grid 自动排版」以及 `tensorgarden/ai-presentation-design-system` 的「按段内容自适应配版（Content-Aware Layout）」理念；未引入商业授权包或第三方源码，基于 Node 22 原生 WebSocket CDP 与本地 headless Chromium/Edge 完全自建 MIT 零新增 npm 依赖实现。

---

## 4. 下一阶段规划（质量优先，后续沉淀论文）

### 阶段 A：工程稳定性与部署实跑（当前优先）
1. **Docker 全栈实跑验收**：在本地容器环境中完整执行 `docker compose up -d --build`，验证首次冷启动、ONNX 模型缓存持久化、Flyway 自动迁移、健康检查与前后端同源访问。
2. **真实模型小规模冒烟（需用户授权）**：用真实模型跑通一轮「导入资料 → 选题 → 流式起草 → 划选微调 → 核查 → 复盘诊断」，核对真实提示词质量、JSON 容错率、流式断连恢复与费用结算精确度。
3. **边界体验与质量打磨**：补齐生产级可观测性细节（日志脱敏核查、关键错误提示打磨、备份导入导出大文件边界测试、端到端交互细节优化）。

### 阶段 B：面向论文的实证评测与素材归档（软件定型后推进）
1. **固定版本的对照实验**：在冻结代码、模型版本与提示词后，基于隔离的盲测任务集开展对照实验（例如：直接生成 vs 资料直拼 vs Ordo v2 混合检索+Evidence Gate+门禁闭环），完整留存原始运行日志、人工核查记录、Token/费用账本与失败案例。
2. **系统设计与性能章节素材**：直接基于本仓库架构图、SQLite→PG/Redis 演进对比、以及 [v2-benchmark.md](v2-benchmark.md) 中的可复现压测脚本与实测数据整理技术章节。
