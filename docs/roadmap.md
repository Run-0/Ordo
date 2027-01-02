# Ordo v2 演进路线、架构取舍与开源引用清单

本文档记录 Ordo v2 的已达成基线、关键工程选型取舍、开源组件与思路引用清单，以及下一阶段质量打磨与实证研究方向（精简维护，不堆砌过时流水账）。

---

## 1. 历史基线快照（v2.0 初始双服务闭环）

v2.0 初始阶段完成了从单机原型向生产级多租户双服务架构的 10 步重构（提交 `06604a6` → `b4b1210`，此后已持续演进至三服务架构与 Flyway `V1..V19`）：

- **安全与多租户底座**：PostgreSQL 16 Schema（15 表 + Flyway `V1`）+ 滑块拼图 + 邮箱 OTP + JWT/HttpOnly Refresh + Redis 限流 + HKDF/AES-256-GCM BYOK 加密 + SSRF 防护。
- **并发与费用护栏**：Redisson 单用户互斥锁 + Redis Lua 北京时间零点原子预算（毫单位 `preDeduct`/`settle`）+ `12000B / 1600 tokens / 0 自动重试` 硬护栏。
- **核心内容闭环**：8 大 Vue 3 页面完全兼容、5 态确定性状态机与 MyBatis-Plus 乐观锁、10 版历史快照、导入导出迁移与服务端代码驱动视频制作引擎。
- **中文混合 RAG + Evidence Gate**：`jieba` 预分词 + PG GIN BM25 + 本地零费用 `fastembed` (`BAAI/bge-small-zh-v1.5`, 512d) + pgvector HNSW + RRF + 父子块回溯 + 强/弱/无证据门禁（422 早停）+ 跨服务异步建索引、读时兜底与 `SELECT ... FOR UPDATE` 防并发冲突。
- **LangGraph 编排与流式透传**：Plan / Review / Diagnose / 流式 Draft / 流式 Refine (Open Canvas) + Java `WebClient`/`SseEmitter` 零缓冲网关 + `edge-tts` 语音合成。
- **工程验证与部署模板（v2.0 初始快照）**：当时通过 Java `95/95` + Python `43/43` + 8 页无头浏览器回归（含 390px）+ 16 任务盲测集 `100%` + 并发/检索/SSE 压测报告（见 [v2-benchmark.md](v2-benchmark.md)）+ 本地/2C4G 生产 Docker Compose & Caddy 模板（现已演进为四栈测试与双门禁体系）。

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
| **2C4G 轻量云部署方案** | 需同时控制服务器成本与 SSE 实时体验 | `docker-compose.prod.yml` 对 6 服务严格限额（5 个常驻服务合计 `2624m`，按需突发渲染的 `render-worker-node` 限额 `1024m + 256m shm`），Caddy 配 `flush_interval -1` 零缓冲透传 HTTPS/SSE | 单机单 Worker 适合个人与小团队并发；高并发视频渲染建议 4C8G，未来可独立水平扩展无状态层 |
| **原生 Skia 服务端视频引擎（历史 V3 · 已被 V5/V6 HTML+CDP 取代）** | V2 9:16 3–4 秒硬切与模板卡片导致 PPT 感；重型 Chromium 方案内存高、易闪帧 | 历史阶段曾收口至 Canvas 2D + `@napi-rs/canvas` 直推 FFmpeg 管道，并引入 16:9 连续长段、两阶段导演流、6 帧拼图 VLM 审片与首段样片门禁（当时单段代码生成临时放宽至 `6144` tokens；现行版本已演进为 `video_*` 不传 `max_tokens` 上限，由每日预算、单用户并发锁与 0 自动重试兜底） | 该 Canvas 2D 管线已在后续 V5/V6 中整体升级为声明式 HTML+CSS+SVG+CDP 管线 |
| **V5/V6 声明式 HTML+CSS+SVG 渲染管线与三阶段减重重构（A/B/C）** | Canvas 2D 需手算像素坐标易重叠；双引擎、历史道具库/9:16 分支及巨石单文件导致构建沉重与维护困难 | **阶段 A（`6739837`）**：收口为单轨无头浏览器引擎（Node 22 原生 WebSocket CDP + `motion_runtime.js` + `html_runner.mjs`），帧差检测与 6 帧/锚点拼图全迁至浏览器离屏 `<canvas>`，`render-worker-node` 生产 npm 依赖清零、`Dockerfile` 零 `npm install`；解除 `agent-python` 硬 `depends_on`；移除 `@webav/av-cliper`、旧道具库与 `LocalStoryboardService`；V6 完成非卡片画法与主题解耦（Flyway `V13`/`V14`）。**阶段 B（`9945ee7`）**：`App.vue` 懒加载 `VideoPage`（非视频页零下载），`VideoPage.vue` 拆出 `useVideoStudio.js` + 模块化视频样式（现已拆为 `styles/video-*.css`）+ 子组件。**阶段 C（`9945ee7`）**：原视频巨石服务拆为 `VideoAssetService` / `VideoPlanningService` / `VideoRenderOrchestrator` / `VideoExecutionSupport` 4 个无环职责类（当时保留的旧过渡门面已在后续全仓治理中退役，控制器与测试均直连各领域服务） | 无头 Chromium 需禁用 `backdrop-filter` 并坚持受控并发渲染（2C4G 覆写限额 `1024m`）；旧版 Canvas 2D 历史片段明确提示点「整段重新生成」升级；本地 Windows 无系统 `ffmpeg` 时由 `devDependencies` 中的 `ffmpeg-static` 动态兜底 |
| **Remotion `<Sequence>` 启发式分句隔离与后端硬锁微调** | 同一大段内多句字幕混写于单一 `registerScene(t)` 中，微调前句易造成后续分句被连带改乱、元素未退场残留叠影，或触发布局告警被迫整文件重写 | 借鉴 Remotion `<Sequence>` 思想（零新增依赖），在 `motion_runtime.js` 新增 `registerBackdrop` / `registerCue` / `registerSequence`：每句独立 `<section data-ordo-cue="i">` 容器 + 从 `0` 起算的局部时间 `localT` + 离场自动 `display:none` 与内部 `<style>.disabled = true` 物理防残留；新增 `cue_blocks.py` 实现服务端硬锁拼装——手动微调与「AI 看图精修」勾选分句时，服务端锁死持久底轨与未选分句（仅发目标分句块给 AI、白名单滤除越界输出、自动 IIFE 包装防重名、回拼后字节级断言零变更，VLM 审片自动重截选中分句 6 帧专属图）；已生成旧片段保守兼容并收紧补丁防整文件重写 | 勾选分句时持久底轨一并硬锁定，需修改贯穿全段的背景或连续主体时不勾选单句直接微调；历史旧片段点一次「整段重新生成」即可升级至新版分句隔离结构 |
| **章节驱动弹性时长与 1–10 段大纲联动** | 前端写死 `sceneCount: 3` 且后端截断最多 5 段，导致所有视频时长被迫锁定在约 1 分钟，无法灵活做 30 秒快剪或 2–3 分钟深度讲解 | 借鉴 `TheoremExplainAgent` / `Code2Video` 的章节驱动分段思路，保留每段 `15–22s` 黄金连贯节奏（保障单段代码质量、渲染稳定性与首段样片门禁控本），提供 5 档目标时长（`自动 / 30秒 / 1分钟 / 2分钟 / 3分钟`，默认「自动」按选题复杂度与素材字数在 2–6 段弹性决定），通过 `factBundle.targetDurationSec` 持久化（零 Flyway 表迁移）；大纲页支持切档重规划、1–10 段自由增删并实时展示预估总时长，进入分镜严格按大纲卡片数量生成 | 2–3 分钟（6–10 段）长片总渲染耗时与模型调用次数随段数线性增长，继续由首段样片门禁、单用户并发锁与每日预算护栏统一兜底 |
| **镜头配方卡库（初期 10 张 → 现已扩充至 19 张）与失效「节拍时长」清理** | 原仅 4 种粗颗粒度画法描述偏笼统，AI 易退化为多列空心文字卡片；分镜剧本栏残留旧版「节拍时长」下拉框（选项 4–16 拍与现代 16s=32 拍失配且保存被字幕时长覆盖无效），预览阶段缺少单段换画法入口 | 借鉴 `Vincentwei1021/video-shotcraft` 的 Shot Recipe Cards 思路（零新依赖、零表迁移），新增 `shot_recipes.py` 作为镜头配方卡唯一真相源（初期引入 10 张，随后结合高定刊物/电影运镜扩充至 **19 张**）：策划只发精简配方目录，单段写代码只注入选中的 1 张配方卡结构/动效/避坑细则；新建页保持清爽选择并默认由 AI 混搭，创意方案页与分镜剧本栏提供分组配方选择并持久化至现有 `video_scenes.draw_mode`；彻底删除前端失效「节拍时长」控件 | 离线 ¥0 兜底模板采用参数化隔离块实现以控体积；数据库旧列 `beat_count` 继续由后端按真实时长自动回写以保持向后兼容 |
| **无头浏览器 Profile 瘦身、临时目录迁出 C 盘与 Windows 进程树回收** | Windows 下旧版优先选 `msedge.exe` 且缺少离线瘦身启动参数，Edge 每次冷启拉起 `entity_extraction_service`/ONNX 与 `crashpad-handler` 往 `C:\Users\...\AppData\Local\Temp` 写入 `0.6–0.79 GB` 临时目录；超时熔断仅 `child.kill('SIGKILL')` 未清子树导致孤儿浏览器锁文件永久残留，累计泄漏 40GB+ | Windows 改为优先 `chrome.exe`、`msedge.exe` 兜底，统一注入 12+ 项离线瘦身 flags（禁用组件更新/后台联网/ONNX 实体抽取/崩溃上报/磁盘缓存，实测单次冷启 `276ms`、临时目录体积 `4.22 MB` 降幅 >150×，对比常驻浏览器实例省去 2C4G 空闲常驻内存并保持严格单任务进程隔离）；`server.mjs`/`html_runner.mjs`/`renderer_client.py`/`ui-check.mjs` 统一迁至 `VIDEO_TMP_DIR/browser_tmp`（及 `TEMP/TMP` 隔离），Windows 超时与退出统一 `taskkill /F /T /PID` 清理整棵进程树并重试删目录（失败打印 warning 不再吞错）；`server.mjs` 增加启动及每 5 分钟异步兜底清扫超龄（>10 分钟）孤儿目录 | 仍维持单任务短生命周期进程隔离模型，每次任务冷启开销仅 ~0.28s，换取零空闲内存常驻与任务结束后零孤儿浏览器进程 |
| **全栈深度审计加固与 Flyway V15（静音入库/硬锁防逃逸/渲染并发与容器对齐）** | 跨栈深度排查暴露出 `audio_mode='silent'` 缺数据库 CHECK 放通导致 500、分句硬锁可被注入越界脚本/样式绕过、暗色白板模板背景变白、`useLlm=false` 带 VLM 跳过预算锁、无声导出覆盖主成片、切风格与改分镜状态不同步、渲染服务缺少并发限流与 stderr 死锁防护、三容器 UID 不一致及 `agent-python` 缺 `ffmpeg` 等 25+ 项隐蔽缺陷 | 新增 Flyway `V15__video_audio_mode_silent.sql` 放通 `'silent'`；渲染层补齐并发信号量（默认 2）、POSIX 进程组清理、`tini` 僵尸回收、CDP `file://` 越界拦截、JS 异常硬失败、stderr 限长防死锁与 `ui-check` 计时器泄漏修复；Python 层加固 `cue_blocks.py` 防嵌套/越界脚本/样式注入、`scene_templates.py` 防 `</script>` 注入与暗色白板双层背景、`bgm_catalog.py` 4 小节无缝循环将 180s BGM 内存从 ~288MB 压至 ~10MB、音效白名单防路径穿越；Java 层补齐 VLM 费用护栏、`DRAFT` 场景自动重绘、无声导出落盘独立 `output_silent.mp4` 不覆写主成片、切风格自动标记脏场景并在全片预览 0-Token 刷新；Docker 三镜像统一 UID/GID `1000:1000` 并预装 `ffmpeg` + Caddy 视频 SSE 零缓冲 `900s` | `MAX_CONCURRENT_JOBS=2` 限制单机峰值并发，高并发场景后续按需水平扩展渲染节点；本机无 `docker` CLI，容器构建待实际容器环境验收 |
| **反“打补丁”工程护栏与分期模块化重构（Phase 1 & Phase 2/2b 里程碑）** | 高频迭代后 `client.py`、`SettingsAiPane.vue`、`ConnectionService.java` 及 5 个视频巨石文件出现单文件膨胀与补丁堆积风险 | 建立 600 行单文件棘轮红线、同类 Bug 二次重构制度与零依赖体检脚本 `scripts/arch-check.mjs`；**Phase 1**（`3001084`）按 LiteLLM / Vercel AI SDK / Cherry Studio 适配器模式拆解 `app/llm/`、`SettingsAiPane` 子组件与 `ConnectionService` 协作者；**Phase 2/2b** 将 `scene_code_graph.py`、`storyboard_graph.py`、`useVideoStudio.js`、`html_runner.mjs`、`VideoRenderOrchestrator.java` 全部拆分为高内聚子模块并保持对外门面 100% 兼容（该阶段快照将全库超标文件由 34 个降至 26 个，后续全仓治理进一步压降至 12 个） | 拆解期保持对外 API、数据库与单测 100% 向后兼容；暂保留视频单次代码生成链路，待真实模型验证防膨胀效果后再决定是否升级两步链式生成 |
| **电影质感视频引擎 V2 升级（已合入 `main`：9:16 + ¥0 VFX + 音频优先配音 + 首段锚点）** | 旧版锁定 16:9 横屏、字幕胶囊质感偏工具化、缺少低成本烟雾/粒子/光晕氛围原语，且停用旁白后无法直接产出“配音+垫底 BGM+逐字电影字幕”成片，首段验收后也未自动固化配色与用户微调偏好到后续段落 | 坚持零新增生产依赖的 HTML+SVG+Canvas+无头浏览器+FFmpeg 自研引擎（零 Flyway 迁移，沿用 `fact_bundle_json` 与 V15 `narrated` CHECK），分三阶段合入主干：① `motion_vfx_primitives.js` 本地程序化噪声/烟雾/粒子/柔光/景深与默认 `cinematic_serif` 无框宋体逐字淡入 + 16:9/9:16 双画幅全链路；② `narration_align.py` 以 `edge-tts` `WordBoundary` 反推字幕时轴与段落时长，并在 `mux.py` 实现人声+自动压低 0.15 BGM/底噪混音（同时保留静音+SRT 双轨导出）；③ 首段样片放行时提取 `pilotStyleAnchor` 透传至第 2–N 段，并提供可选 `skipSampleGate` 跳过样片一键全片 | 联网 `edge-tts` 依赖微软在线语音服务，离线或超时自动降级回默认时轴并告警 |
| **全仓健康治理与防漂移门禁升级（6 阶段收官：`8fef161` → Phase 6）** | 多轮演进后出现 Docker 回调地址漂移、死代码/死依赖残留、6 个高改频大文件膨胀、旧过渡门面与 Skia 命名残留、文档/规则库过时及跨层误报等问题 | 连续 6 阶段系统治理：① 修复 Docker `BACKEND_BASE_URL` 与 `enomem`/`enospc` 归类并清理 10 项死代码/CSS/依赖；② Java 抽取 `AiUsageSupport` / `VideoJobRuntime` / `VideoMediaSigner` / `VideoConceptAndStoryboardService` / `TtsService`；③ Python 拆出 `schemas.py` / `media_helpers.py`、退役旧视频过渡门面并统一为 `HtmlRenderClient`；④ 前端拆解 `SettingsEmbeddingPane` / `DiagnosePage`、收口重复 API 与视频样式作用域、归位 `pages/AuthPage.vue`；全仓 `>600` 行文件由 20 个降至 **12 个**（高改频痛点清零）；⑤ 全量同步 8 份核心文档（`AGENTS.md` 压至 `3,844 B`），升级 `scripts/arch-check.mjs` + `scripts/arch-doc-checks.mjs` 防漂移硬门禁并重构 `.veriloop/` DAG 边界、契约组与 `PIT-0006` 规则晋升 | 12 个低改频长文件继续受 600 行棘轮只减不增保护，不盲目硬拆；后续改动按 `docs/change-guardrails.md` 第 6 节同步文档并通过双门禁验收 |

---

## 3. 开源依赖与设计借鉴清单（合规与论文留痕）

> 严格区分**实际引入的开源依赖**与**仅做公开资料调研的概念借鉴**；核心多租户业务、状态机、Evidence Gate、预算 Lua 脚本、SSRF/加密护栏与前端页面均为原创实现。

### 3.1 实际引入的核心开源依赖
- **后端 Java (`backend-java/pom.xml`)**：Spring Boot `3.4.3` (Apache-2.0)、MyBatis-Plus `3.5.10.1` (Apache-2.0)、Flyway (Apache-2.0)、Redisson `3.45.0` (Apache-2.0)、JJWT `0.12.6` (Apache-2.0)、PostgreSQL JDBC Driver (BSD-2-Clause)。
- **后端 Python (`agent-python/pyproject.toml`)**：FastAPI (MIT)、LangGraph (MIT)、Pydantic (MIT)、HTTPX (BSD-3-Clause)、psycopg 3 (LGPL-3.0)、jieba (MIT)、fastembed (Apache-2.0，默认模型 `BAAI/bge-small-zh-v1.5` MIT)、edge-tts (LGPL-3.0)、numpy (BSD-3-Clause，程序化多轨配乐 DSP 合成)。
- **前端 (`frontend/package.json`)**：Vue `^3.5.46` (MIT)、Naive UI `^2.45.3` (MIT)、Vite `^8.4.1` (MIT)、`pdfjs-dist@^6.5.438` (Apache-2.0)、`@wxperia/liquid-glass-vue@^1.0.9` (MIT)。
- **基础设施 (`deploy/`)**：PostgreSQL 16 + pgvector (PostgreSQL License)、Redis 7、Caddy 2 (Apache-2.0)。
- **视频无头渲染服务 (`render-worker-node/package.json`)**：**零生产第三方 npm 依赖**（纯 Node 22 原生 WebSocket CDP 驱动系统 Chromium/Edge + FFmpeg）；`devDependencies` 仅保留 `ffmpeg-static@^5.2.0` (GPL-3.0 静态构建包装，仅用于本地 Windows 无系统 `ffmpeg` 时动态开发兜底，Docker 生产镜像使用 Debian 系统 `ffmpeg` 且跳过 `npm install`)。

### 3.2 公开思路调研（未复制第三方源码）
- **多租户与 BYOK 审计思路**：参考 Memos（租户隔离与简洁存储契约）、LibreChat / Open WebUI（BYOK 密钥托管与周期用量审计）与 OWASP 认证/加密实践，全部原创实现。
- **工作流与交互参考**：参考 CRAG / RAG（证据分级与早停思想）、Open Canvas（划选局部微调交互）、Ant Design X（思考过程可视化反馈）与公开内容运营工作流分析，均结合本系统业务闭环独立设计实现。
- **用户级嵌入模型切换与重建交互参考**：调研 Dify（切换确认与后台异步迁移进度/失败单篇重试）、Cherry Studio（`/models` 名称特征筛选嵌入候选 + 强前置验证）与 AnythingLLM（独立 Embedder 偏好区块），未复制第三方源码，结合本系统 `sources` 原文持久与 BM25 混合检索能力独立实现。
- **代码驱动知识视频视觉与风格体系参考**：调研 `HeyChengC/vibe-knowledge-film`（夜曲/寓言双母版调性、三层视差舞台、80% 纯净画面与底部极简单行电影字幕）、`lemomo-ai/lemo-opuscar`（`DIRECTOR` 镜头语言与长篇 `STYLE.md` 视觉规范解耦）与 `andyhuo520/vibe-knowledge`（知识溯源与渲染期画面质检），未复制第三方源码，结合本系统服务端原生 Skia（`@napi-rs/canvas`）与多租户安全沙箱完全原创实现。
- **代码视频多轮视觉精修与情景记忆参考**：调研 `showlab/Code2Video`（ICML，Critic 视觉锚点网格辅助 VLM 精确坐标纠偏）、`jwj1342/Paper2Manim`（ManimAgent，EMNLP，正/负双通道情景记忆 $\mathcal{M}^+/\mathcal{M}^-$ 分离用户意图与已验证避坑清单）、`TIGER-AI-Lab/TheoremExplainAgent`（ACL Oral，局部补丁纠错与视觉质检轮次解耦及严重度分级）与 `stackblitz/bolt.new` / `langchain-ai/open-canvas`（默认收起的单行可勾选诊断条与一键续修交互），未复制第三方源码，全部结合 Ordo v2 的 Skia 渲染管线与多租户版本史原创落地实现。
- **V5/V6 声明式 HTML+CSS+SVG 渲染管线、分句序列隔离、镜头配方卡与设计变量体系参考**：借鉴 Remotion（`<Sequence>` 局部时间、到点自动卸载与多层轨道隔离思想）/ Motion Canvas / `heygen-com/hyperframes` / `Vincentwei1021/video-shotcraft`（Shot Recipe Cards 镜头配方卡结构化供给）/ `anymotion-agent/anymotion` 的「确定性时间函数驱动 + 语义设计 Token（Design Tokens）+ Flexbox/Grid 自动排版」以及 `tensorgarden/ai-presentation-design-system` 的「按段内容自适应配版（Content-Aware Layout）」理念；未引入商业授权包或第三方源码，基于 Node 22 原生 WebSocket CDP 与本地 headless Chromium/Edge 完全自建 MIT 零新增 npm 依赖实现。
- **模型协议适配与 AI 工程规范化参考**：借鉴 LiteLLM / Vercel AI SDK / Cherry Studio 的多协议 Adapter Pattern（统一请求/流式契约与 `/chat/completions`、`/responses` 协议翻译解耦），以及 Anthropic *Building Effective Agents* 与 Dify 的「提示词模板与业务编排解耦 + 确定性代码护栏替代口头禁令」原则，全部原创落地于本仓库三栈模块化重构与 `scripts/arch-check.mjs` 棘轮门禁。
- **电影感知识视频 V2 升级思路参考（未复制第三方源码）**：调研 `vibe-motion/remotion-code-motion-explainer`（MIT，跨段共享主角与连续空间规范思路）、`Vincentwei1021/anything2explainer`（PolyForm Noncommercial，仅借鉴「音频优先词级对齐驱动时轴 + 首段样片先验收再批量生成」流程理念，**严守协议零代码复用**）、`Kling-Keye/VibeVideoAgent`（MIT，解耦视觉反馈闭环思路），以及 Motion Canvas `<Camera>` 与 Remotion / `Remocn/remocn`（MIT，物理阻尼弹簧曲线、Ken Burns 缓推、虚实拉焦、节拍微震与柔焦切幕解耦思路），全部基于 Ordo v2 自有渲染管线原创零依赖实现。
- **高定视觉风格与 19 种镜头配方精选参考（纯设计借鉴，零新增依赖）**：借鉴 `Vincentwei1021/video-shotcraft`（Ink Press 纸墨美学与光场切换）、`Remocn`（`remocn.dev`，MIT，宽幕刊物定场卡与遮罩对向切入排印）、`lifeprompt-team/remotion-scenes`（MIT，胶片颗粒/暗角纹理层次）以及 Vox / Johnny Harris / Monocle / A24 的单色克制、1px 发丝网格、档案卷宗推镜与地形等高线轨迹叙事理念，在 Ordo v2 自研 `motion_vfx_primitives.js`（新增 `drawBokehField`、`drawLightBeam`、`drawContourLines`）与 `builtins_luxury_pack.py` / `scene_templates_editorial.py` 中完全原创实现。
- **多轨程序化配乐合成参考（零新增依赖，100% 商用无版权）**：参考开源项目 `lofi-generator`（爵士七/九和弦与 MPC 摇摆鼓组规律）、`TrapGenerator`（半拍 808 低音间距与三连音踩镲滚奏结构）及 `btahir/open-lofi`（CC0-1.0 公共领域音频目录覆写约定），在 `agent-python/app/video/audio/`（`bgm_dsp_core.py` / `bgm_synth_stereo.py` / `bgm_synth_hiphop.py` / `bgm_synth.py`）中基于 NumPy 原创实现 15 首涵盖 Boom Bap / 爵士嘻哈 / Trap / UK Drill / G-Funk / 电影大提琴 / 京都毛毡钢琴 / Vox 刊物拨弦的真立体声多轨 DSP 合成曲库与试听接口。

---

## 4. 下一阶段规划（质量优先，后续沉淀论文）

### 阶段 A：工程稳定性与部署实跑（当前优先）
1. **Docker 全栈实跑验收**：在本地容器环境中完整执行 `docker compose up -d --build`，验证首次冷启动、ONNX 模型缓存持久化、Flyway 自动迁移、健康检查与前后端同源访问。
2. **真实模型小规模冒烟（需用户授权）**：用真实模型跑通一轮「导入资料 → 选题 → 流式起草 → 划选微调 → 核查 → 复盘诊断」，核对真实提示词质量、JSON 容错率、流式断连恢复与费用结算精确度。
3. **边界体验与质量打磨**：补齐生产级可观测性细节（日志脱敏核查、关键错误提示打磨、备份导入导出大文件边界测试、端到端交互细节优化）。

### 阶段 B：面向论文的实证评测与素材归档（软件定型后推进）
1. **固定版本的对照实验**：在冻结代码、模型版本与提示词后，基于隔离的盲测任务集开展对照实验（例如：直接生成 vs 资料直拼 vs Ordo v2 混合检索+Evidence Gate+门禁闭环），完整留存原始运行日志、人工核查记录、Token/费用账本与失败案例。
2. **系统设计与性能章节素材**：直接基于本仓库架构图、SQLite→PG/Redis 演进对比、以及 [v2-benchmark.md](v2-benchmark.md) 中的可复现压测脚本与实测数据整理技术章节。
