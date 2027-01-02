# 开发、数据与测试验收规范（按需查阅）

本文档为根目录 [AGENTS.md](../AGENTS.md) 的补充细则，在修改业务代码、API、数据库结构、RAG/LangGraph 工作流、模型护栏或执行测试验收前阅读。

## 1. 服务与模块职责边界

- **`backend-java/`（Spring Boot 3.4.3 / JDK 17 · 核心业务与 AI 网关）**
  - `security/` & `modules/auth/`：纯多租户认证、滑块拼图校验、邮箱 OTP、JWT/Cookie 签发与刷新。
  - `guard/` & `common/`：Redis 限流、Redisson 分布式互斥锁、Redis Lua 原子日预算（毫单位、北京时间零点重置）、HKDF-SHA256 + AES-256-GCM 密钥加解密（存于 `user_providers`）、SSRF 防护、TraceId 透传与静态资源映射。
  - `modules/workspace/`、`modules/item/`、`modules/importer/`、`modules/report/`：工作区状态聚合、5 态确定性状态机、MyBatis-Plus `@Version` 乐观锁、发布门禁、文档/指标导入与复盘报告聚合；不直接调用外部大模型 API。
  - `modules/video/`：视频项目全生命周期编排，拆分为无环领域服务——`VideoAssetService`（风格/BGM/素材）、`VideoPlanningService` + `VideoConceptAndStoryboardService`（立项/大纲/概念隐喻/分镜）、`VideoRenderOrchestrator`（薄门面委派 `VideoPreviewAndStyleService` / `VideoSettingsApplyService` / `VideoSceneVersionService` / `VideoSceneCodeService` / `VideoSceneDirectTweakService` / `VideoVlmRefineService` / `VideoBatchAndExportService`，并复用 `VideoSceneHistoryMemory` 静态助手）、`VideoExecutionSupport` + `VideoJobRuntime` + `VideoMediaSigner` + `VideoMediaFileHelper`（锁/预算/任务进度/签名 URL 缓存破坏 `&v=`）。
  - `gateway/` & `modules/ai/`、`modules/tts/`：通过 `X-Internal-Token` + `X-Trace-Id` 调用内网 Python 服务；`modules/ai/` 拆分为 `AiStreamingService`、`AiWorkflowService` 与共享用量结算助手 `AiUsageSupport`；`modules/tts/` 拆分为 `TtsController` 与 `TtsService`（含配音试听缓存），确保锁获取、预算预扣与结算、SSE 零缓冲透传、落库前防脏写校验（`revision`/资料指纹）与异常时可靠释放锁。
- **`agent-python/`（FastAPI / LangGraph / Python 3.12 · 智能体与检索引擎）**
  - `app/rag/`：Small-to-Big 父子块切分（`chunker.py`）、可插拔 Embedding（默认本地 `fastembed` ONNX `bge-small-zh-v1.5` 512d）、`jieba` 预分词 + PG GIN/HNSW 双路召回与 RRF 融合、`evidence_gate.py` 证据门禁（强/弱/无分级与 422 早停，辅助模块 `evidence_text.py` / `evidence_chunking.py` / `evidence_packing.py`）及读时补建索引（`indexer.py`）。
  - `app/llm/`：统一 OpenAI 兼容模型客户端包（`client.py` 薄门面 + `adapters/chat_completions.py` & `adapters/responses_api.py` 协议适配器 + `dialects.py` 思考方言 + `security.py` SSRF Pinning/响应体上限/密钥脱敏 + `types.py` 契约），强制执行分档字节/Token 上限（细表见 [change-guardrails.md](change-guardrails.md)）、SSRF 防护、超时 0 自动重试与用量上报。
  - `app/workflows/`：显式 LangGraph 状态图（`plan` / `review` / `diagnose` / 流式 `draft` / 流式 `refine`）与未闭合 JSON 增量提取；**不直接修改业务主表发布状态**。
  - `app/video/`：视频接口入口拆分为 `router.py`（路由编排）、`schemas.py`（Pydantic 请求体与 LLM 配置解析）、`media_helpers.py`（媒体文件保存、URL 路径解析与混流场景组装）、`renderer_client.py`（`HtmlRenderClient` 无头渲染客户端，区分 `isInfraError`）与 `path_guard.py`；编排层位于 `app/video/workflows/`（`storyboard_graph.py` + `storyboard_concepts/prompts/json/normalize/fallbacks.py`；`scene_code_graph.py` + `scene_code_generator/prompts/patch.py`、`scene_vlm_audit.py`、`cue_blocks.py`、`shot_recipes.py`），风格资产位于 `app/video/styles/`，音频位于 `app/video/audio/`（`narration_align.py`、`mux.py`、`bgm_catalog.py`、`sfx.py` 及 NumPy DSP 合成模块）。
  - `app/tts/`：`edge-tts` 语音列表与合成。
- **`frontend/`（Vue 3 + Vite + Naive UI）**
  - 8 大工作台页面（含 `pages/AuthPage.vue` + `pages/auth-page.css` 认证页及按需懒加载的 `pages/VideoPage.vue`），纯本地 `pdfjs-dist`，零外部 CDN；
  - 状态与接口收口于 `composables/`：`useWorkbench.js` 组合 `composables/workbench/`（`useWorkbenchHttp.js`、`useWorkbenchAiTasks.js`、`useWorkbenchAuthAndBackup.js`、`useWorkbenchNavigation.js`、`workbenchFormatters.js`）、`useVideoStudio.js` 组合 `composables/video/` 领域切片，以及独立领域 composables（`useConnectionProviders.js`、`usePlanningAndPlaybook.js`、`useEmbeddingSettings.js`、`useDiagnoseActions.js`、`useStudioDraftActions.js`）。所有权限、预算、状态机与门禁规则必须在服务端强制执行，前端限制只做体验优化。
- **`render-worker-node/`（Node 22 原生 WebSocket CDP 无头渲染服务）**
  - `server.mjs` + `core/html_runner.mjs` 薄编排入口与向后兼容门面，组合 `html_cdp_browser.mjs`（CDP 生命周期/进程树清理/POSIX 安全临时目录）、`html_scene_doc.mjs`（离线安全校验/CSS 语法检查/文档包装）、`html_dom_qc.mjs`（DOM 排版与字幕带质检）及 `html_media_capture.mjs`（FFmpeg 管道编码/静帧差分/6 帧与 VLM 锚点拼图）。
- **`evaluation/` & `deploy/`**
  - 无头浏览器回归（`ui-check.mjs`）、并发/检索/SSE 压测（`run_v2_benchmark.py`）、零费用假模型服务（`mock_llm_server.py`）与双环境容器编排。

## 2. 代码、接口与错误处理约定

- **代码风格**：Java 遵循 Spring Boot 分层与标准 4 空格缩进；Python 遵循 PEP 8 与 Pydantic 类型校验；前端遵循 Vue 3 Composition API 与 2 空格缩进；清晰英文标识符、中文面向用户提示；注释写清原因与约束，不逐句翻译代码。
- **修复与变更纪律**：修 Bug 先补可复现测试，不靠删测试、跳过断言或吞异常造全绿；修改接口字段或错误码时同步更新 Java/Python/前端消费方与测试。
- **反“打补丁”与模块化棘轮红线**：
  - **单文件行数上限（600 行棘轮）**：新建业务源码及 CSS 文件须控制在 `≤600` 行；既有超过 `600` 行的老文件执行只减不增原则，向其追加新能力前须先抽离独立子模块。
  - **同类 Bug 二次重构红线**：同一模块或同类问题（如模型协议兼容、Prompt 输出跑偏、前端多状态串味）第二次出现时，禁止继续追加 `if/else` 分支或往长提示词里堆砌“严禁…”禁令，必须先定位结构根因（拆适配器、抽状态机/校验器或补离线回归集）。
  - **提交前双门禁体检**：改动源码或文档后必须双跑 `node scripts/arch-check.mjs --strict` 与 `veriloop check --fast`（零费用、秒级），核查棘轮行数、跨层边界、跨栈目录一致、文档死路径与敏感文件误暂存。
- **服务端白名单校验**：所有请求体、模型结构化输出 JSON、外部 URL 与文件上传均在服务端严格校验；绝不将用户输入或模型输出直接拼入 SQL、文件路径、Shell 命令或未校验的外网请求。
- **报错必须可解释**：面向用户的错误提示须尽量说清「是否已保存、原稿是否安全保留、是否产生模型费用、下一步怎么处理」；服务端日志带 `traceId` 但绝不打印 API Key、密码、Cookie、邮箱验证码或大段私有正文。
- **跨服务并发与防脏写**：
  - 同一资料并发建索引须在 PG 写事务内保留 `SELECT 1 FROM sources WHERE user_id = %s AND id = %s FOR UPDATE`，且耗时的向量推理必须在锁事务之外执行；
  - 流式生成/微调在落库前必须校验原稿 `revision` 与资料指纹，若期间用户已改稿则安全拒绝覆盖并保留用户新稿；客户端断连或超时须在 `finally`/回调中可靠释放 Redisson 锁。
- **前端安全与体验**：禁止对不可信文本使用 `v-html`/`innerHTML`；保留未保存提醒、提交防连点、失败输入保留、桌面与 390px 窄屏适配；`<n-modal>` 内层根元素不加 `v-if`。

## 3. 数据语义与迁移规范

- **Flyway 迁移铁律**：所有表结构或索引变更一律在 `backend-java/src/main/resources/db/migration/` 新增递增版本脚本（现有 `V1..V19`，下一次迁移从 `V20__xxx.sql` 起；`V11__video_scene_code_history.sql` 为 `video_scenes` 新增 `code_history_json`，当前 `VideoSceneHistoryMemory` 最多保留最近 **8** 版完整代码与版本化预览链接快照，支持零消耗回退），禁止修改、删除或重命名已执行的迁移脚本；动已有用户数据时先备份。
- **多租户隔离**：业务表以 `(user_id, id)` 或显式 `user_id` 隔离，禁止出现漏带 `user_id` 的跨租户查询、更新或删除；`source_chunks` 依赖外键 `ON DELETE CASCADE` 随资料级联清理。
- **状态语义（严禁夸大）**：
  - `reviewed` 仅代表执行过检查，不代表没有阻断项；
  - `published` 仅代表用户人工确认已发布（支持免填链接登记），不代表系统向第三方平台自动发帖或核验线上状态。
- **指标口径**：单条内容指标为最新累计快照（重导覆盖旧值，不重复累加）；分母为零标为不可计算，不把相关性写成因果结论。

## 4. 模型、证据门禁与费用护栏细则

- **Evidence Gate 与来源隔离**：严格区分 `knowledge`（知识库资料）与 `published`（已发旧作），起草与新选题依据仅以知识库为事实来源；缺料或弱依据时按约定返回 `422` 提前止损或要求人工确认，且 `422` 前若已发生扩词模型调用必须如实计费。
- **原子预算与审计**：每日防刷软限额按北京时间 `00:00` 切分（默认 `¥5/天`），单次请求先在 Redis Lua 原子 `preDeduct`，结束后按真实 Token 用量 `settle`（多退少补）并写入 `ai_usage_logs`；失败调用记入审计日志且不虚报成功消费；HTTP-200 截断响应（`length`/`content_filter`）保持 `status='failed'` 并按服务商真实计费结算；估算费用与服务商真实账单分开说明。
- **零静默重试与降级**：对收费 LLM 调用失败或超时绝不自动重试，也不把失败静默伪装成模板结果返回成功。

## 5. 分层测试与完成标准

| 本次改动范围 | 最少需要的验证命令与范围 |
| :--- | :--- |
| 任意改动（含仅文档） | `node scripts/arch-check.mjs --strict` 与 `veriloop check --fast`（核查死路径、幽灵旧名、棘轮与跨层边界） |
| `backend-java/` | `cd backend-java && ./mvnw test`（Windows 用 `.\mvnw.cmd test`，JDK 17，不与 `pytest` 并发）+ 新增针对性单测/集成测 |
| `agent-python/` | `cd agent-python && uv run pytest -q`；改 RAG/门禁时加跑 `uv run python eval/run_evidence_gate_eval.py`（有 PG 时加 `--live-pg`） |
| `render-worker-node/` | `npm --prefix render-worker-node test` |
| `frontend/` | `npm --prefix frontend run build` + 页面交互改动时叠加无头浏览器回归 `node evaluation/ui-check.mjs`（含 390px 窄屏与 0 控制台报错检查） |
| 锁 / 预算 / 检索 / SSE / 跨服务 | 跑 `evaluation/run_v2_benchmark.py`（配合 `evaluation/mock_llm_server.py`，`¥0` 成本）核验并发与延迟基线 |
| `deploy/` / 容器配置 | 校验 `docker compose config`（dev 与 prod 双配置）；重大镜像改动需实跑容器健康检查 |

- **测试纪律**：汇报结果须写清实际执行的命令、通过数与明确未测项；不得伪造数据，模拟测试、本地压测与真实模型实测必须分开记录。
- **完成定义**：验收标准有实测证据、既有测试无回归、双门禁 0 报错、异常路径可解释、数据与费用安全、相关文档（含 `HANDOFF.md`）已同步。
