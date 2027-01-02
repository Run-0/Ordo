# 变更边界、防越界与反“打补丁”执行规范（按需查阅）

本文档为根目录 [AGENTS.md](../AGENTS.md) 的补充细则，与 [git-and-deps.md](git-and-deps.md) 配套使用，在**修 Bug、新增功能、修改或重构既有代码、变更接口或表结构前**必须阅读。

> **核心原则（借鉴 Google Engineering Practices & Evolutionary Architecture Fitness Functions）**：
> 文档管「怎么做、什么不能越界」，脚本 [scripts/arch-check.mjs](../scripts/arch-check.mjs) 与 `.veriloop/` 规则库管「机器自动拦截」。不靠人工记忆防漂移，每次改动完成后都必须通过机械门禁与分层验证。

---

## 1. 三级红绿灯改动边界（何时直接做，何时必须停下来问）

| 级别 | 典型场景 | 执行规则 |
| :--- | :--- | :--- |
| **绿灯（可直接改）** | 单域内局部 Bug 修复（不改对外 API 契约与表结构）、补充单元测试/回归测试、文案精简、内部私有方法整理、文档事实纠偏 | 按第 2 节对应 SOP 推进，跑完影响面验证与文档同步后如实汇报即可 |
| **黄灯（先给简版方案再动）** | 新增用户可见功能、跨栈新增接口/字段（Java + Python + 前端）、新建或拆分领域模块、调整核心 Prompt 结构或状态流转逻辑 | 动手前先用 3–5 句话说清：**改动范围、受影响文件、是否破坏旧数据/旧接口、验收标准**，确认后再写代码 |
| **红灯（必须获明确确认才允许动）** | 删除或破坏性修改既有对外 API/字段、修改数据库表结构（Flyway）、触碰安全/计费/权限/发布门禁护栏、修改受保护门禁文件（`scripts/arch-check.mjs` / `.veriloop/**`）、顺手重构与当前任务无关的老代码、升降级主依赖、发起真实付费模型调用、`git commit` / `git push` / 部署 | **绝对禁止先斩后奏**；必须先讲清风险、取舍与回退方式，收到用户当次明确同意后再执行 |

### 严禁“顺手越界”（Scope Creep 红线）
- 修 A 功能的 Bug 时，**禁止顺手重写或格式化无关的 B 模块**；发现无关历史瑕疵仅在汇报末尾附带提示，由用户决定是否另开任务处理。
- 发现既有文档、测试或规则与本次改动冲突时，**禁止私自改松规则或删测试来迁就代码**。

---

## 2. 四大变更场景标准作业流程（SOP）

### 2.1 修复 Bug（反打补丁流程）
1. **先复现再动手**：先定位根因文件与调用链，优先补一个能稳定复现该 Bug 的零费用单元测试（或最小复现步骤）。
2. **同类 Bug 二次重构红线**：检查同类问题（如模型协议兼容、JSON 截断、前端多状态串味、布局越界）是否已经修过一次。**第二次出现禁止继续叠 `if/else` 或往长 Prompt 里堆“严禁…”禁令**，必须改结构（抽协议适配器、收口唯一真相源、补确定性校验器）。
3. **禁止造假全绿**：严禁通过删除断言、吞掉异常、或在测试里新增 `@Disabled` / `@pytest.mark.skip` / `test.skip` 来让测试通过（`arch-check.mjs` 与 `veriloop` 会硬阻断）。
4. **验证回归**：不仅要跑新补的用例，还必须跑通所属模块的完整免费测试套件，确认没有改坏相邻功能。

### 2.2 新增功能（防膨胀与边界对齐流程）
1. **先查复用再造新**：按 [git-and-deps.md](git-and-deps.md) 顺序优先复用本仓库现有能力与标准库，不造第二套并发锁、预算账本、加密器或 HTTP 客户端。
2. **严守 600 行棘轮**：
   - 新建源码及 CSS 文件必须控制在 `≤600` 行；
   - 严禁把新功能硬塞进既有 `>600` 行的老文件（如 `WorkspaceRepository.java`、`MetricsImporterService.java`、`VideoRepository.java`、`chunker.py`、`PlanningPage.vue`）；需要扩展其能力时，先拆出独立的协作者/composable/子组件，再由原文件薄调用。
3. **契约先行**：新增后端接口或字段须在服务端强制白名单校验并做好 `user_id` 多租户隔离；前端交互须补齐防连点、失败保输入与友好中文报错。
4. **同步闭环**：按第 6 节对照表同步更新相关文档、`architecture.yaml` / `_index.yaml` 及 [HANDOFF.md](../HANDOFF.md)。

### 2.3 修改或重构既有旧代码（向后兼容铁律）
1. **先摸清所有调用方**：动任何既有类、函数、导出符号、响应式字段前，必须先全库搜索其全部调用方与测试文件。
2. **薄门面 + 向后兼容原则**：
   - 拆分大文件时，原入口文件保留为**薄门面（Facade）**，保持原有公开方法签名、构造器重载、导出名或返回值字段 100% 兼容，做到“拆内部、零改动消费方与单测”。
   - 确需废弃旧字段或接口时，须走“黄灯/红灯”确认，并保留兼容过渡或同步清理全栈引用。
3. **小步可验证**：每拆完一个独立子域即刻跑对应栈单测与双门禁（`arch-check --strict` + `veriloop check --fast`），不在大面积改坏后才统一排错。

### 2.4 变更数据库、跨栈契约与核心护栏
1. **Flyway 不可变铁律**：已落库的 `backend-java/src/main/resources/db/migration/V*.sql` **绝对禁止修改、删除或重命名**（`arch-check.mjs` 与 `veriloop` 硬阻断）；任何表/列/约束变更一律新建递增版本号脚本（如 `V20__xxx.sql`），并保证可安全作用于非空历史库。
2. **四端契约同步检查**：新增或调整请求/响应字段时，按 **数据库迁移 → Java Gateway/DTO → Python Schema/Workflow → Vue 前端消费方** 顺序逐层核对默认值、空值兜底与旧数据兼容。
3. **模型请求分档上限与不可动摇护栏（单源事实表）**：

| 任务类别 | 单次请求体字节上限 | 最大输出 `max_tokens` | 补充硬约束 |
| :--- | :--- | :--- | :--- |
| **常规业务任务**（选题/起草/微调/核查/诊断/RAG 扩词等） | `12,000 B` | `1,600` | Redisson 并发锁 + Redis Lua 北京时间 `00:00` 原子日预算（默认 `¥5/天`，可一键切不限制，计入 `ai_usage_logs`）+ 0 自动重试 + SSRF 防护 + 余额校验 |
| **视频 VLM 视觉审片**（`video_vlm_qc`） | 文本载荷严守 `12,000 B`（仅允许额外携带单张拼图图像） | 不传 `max_tokens` 上限 | VLM 降级 Token 估算须基于文本字节，严禁把 Base64 图字节折算入文本 |
| **视频规划与分镜**（`video_storyboard` / `video_concepts` / `video_style_compile`） | `24,000 B` | 不传 `max_tokens` 上限 | 由每日预算、并发锁、首段样片门禁与 0 自动重试共同保障费用安全 |
| **视频场景代码生成与精修**（`video_scene_code*`） | `64,000 B` | 不传 `max_tokens` 上限 | 永不静默丢弃 `existing_code`；分句硬锁微调须执行回拼字节级零变更校验 |

---

## 3. 服务与模块边界矩阵（禁止跨层越界）

以下边界规则同时受 [scripts/arch-check.mjs](../scripts/arch-check.mjs) 与 `.veriloop/` 机械校验：

| 服务 / 目录 | 允许依赖 | 明确禁止的越界行为 |
| :--- | :--- | :--- |
| **`frontend/src/`** | 仅通过相对路径 `/api/...` 调用 Java 网关 | 禁止直连 `127.0.0.1:8001` / `agent-python`；禁止前端直接 `fetch` 外网模型 API；禁止 `v-html` / `innerHTML`；禁止引入外链 CDN 脚本或在线字体 |
| **`backend-java/.../modules/{workspace,item,importer}/`** | 仓库层、通用工具、本模块服务 | 禁止引入 `org.springframework.data.jpa`；禁止在非网关业务服务里直接发起外部 LLM HTTP 请求 |
| **`backend-java/.../gateway/` & `modules/{ai,video}/`** | 内网 `X-Internal-Token` 调 Python + `guard/` 锁与预算 | 禁止绕过 `AiConcurrencyLockService` 或 `AiDailyBudgetService` 调模型；所有查询/更新必须带 `user_id` |
| **`agent-python/app/llm/adapters/`** | `app/llm/` 内部契约与 `httpx` | 禁止反向导入 `app.workflows` 或 `app.video`；禁止无界 `.aread()`/`.aiter_lines()`（须用 `read_limited_bytes` / `iter_limited_sse_lines`） |
| **`agent-python/app/workflows/` & `app/video/`** | `app/llm/`、`app/rag/`、渲染器客户端 | 禁止修改 `user_providers` 用户凭据表；禁止直接将业务内容置为 `PUBLISHED` 发布状态；禁止在 `security.py` 外直接调用同步 `socket.getaddrinfo()` |
| **`render-worker-node/`** | Node 22 内置 `node:*` 模块与同目录相对路径 | 禁止在 `package.json` 添加生产 `dependencies`；禁止加载外网资源（CDP Fetch 硬拦截）；仅允许 `ffmpeg-static` 作为本地动态兜底 |

---

## 4. 变更影响面 → 必跑验证对照表

改动完代码后，运行 `node scripts/arch-check.mjs --strict` 会自动识别改动目录并打印对应必跑命令与 `[DOC-SYNC]` 同步提示；同时对照下表逐项核实（均采用零费用本地测试）：

| 本次改动的目录 | 必须执行的验证命令 |
| :--- | :--- |
| 任意源码 / 迁移 / 配置 / 文档 | `node scripts/arch-check.mjs --strict` 与 `veriloop check --fast` |
| `backend-java/` | `cd backend-java && .\mvnw.cmd test`（Windows 需 JDK 17，不与 `pytest` 并发） |
| `agent-python/` | `cd agent-python && uv run pytest -q`（改 RAG/门禁时加跑 `uv run python eval/run_evidence_gate_eval.py`） |
| `render-worker-node/` | `npm --prefix render-worker-node test` |
| `frontend/` | `npm --prefix frontend run build`；页面结构/交互有变动时叠加无头浏览器回归 `node evaluation/ui-check.mjs` |
| `docs/`（纯文档） | `node scripts/arch-check.mjs --strict`（校验死路径、幽灵旧名回流与 `AGENTS.md` 体积红线） |

---

## 5. 收尾 / 提交前 60 秒自检清单

1. **边界核查**：本次改动是否严格限定在用户确认的范围内，没有“顺手大改”无关旧代码？
2. **双门禁核查**：`node scripts/arch-check.mjs --strict` 与 `veriloop check --fast` 是否均 **PASS**（0 棘轮违例、0 跨层越界、0 历史迁移篡改、0 死路径/幽灵旧名、0 新增测试跳过、0 敏感文件/密钥泄漏）？
3. **测试核查**：受影响栈的免费测试是否全部通过？是否有新增回归测试覆盖本次修复或功能？
4. **文档与规则同步核查**：是否按第 6 节对照表同步了受影响的 `docs/*.md`、`.veriloop/**` 与 `HANDOFF.md`？
5. **如实汇报**：是否清楚区分了「已实测通过」「未实测项（如线上真实模型/未重启的本地守护进程/未跑的页面 E2E）」？涉及 `git commit` / `git push` 是否已获当次明确授权？

---

## 6. 代码改动 → 文档与约束规则同步对照表（长效防漂移机制）

### 6.1 改动类型与同步矩阵

| 改动类型 | 必须同步核对/更新的文件 | 机器自动校验方式 |
| :--- | :--- | :--- |
| **新增/修改 Flyway 迁移（`V*.sql`）** | `docs/dev-and-test.md`、`.veriloop/rules/cross-layer-contracts.md`（若涉表结构/枚举） | `arch-check` 不可变拦截 + 迁移文档联动阻断 |
| **新增/删除/重命名/拆分模块或文件** | `docs/dev-and-test.md`、`.veriloop/arch/architecture.yaml`、`.veriloop/rules/_index.yaml` | `arch-check` 死路径 **ERROR 阻断** + `[DOC-SYNC]` 提示 |
| **修改跨栈目录资产（风格/配方/BGM/音色/字幕）** | Python + Java + Flyway SQL + Frontend + `.veriloop/rules/cross-layer-contracts.md` | `arch-check` 跨栈资产全量对账 **ERROR 阻断** |
| **修改环境变量、端口或容器编排（`deploy/`、`config.py`、`application.yml`）** | `deploy/docker-compose*.yml`、`deploy/.env.example`、`docs/git-and-deps.md` | `arch-check` Docker 必需变量对账 **ERROR 阻断** |
| **增删主依赖（`pom.xml` / `pyproject.toml` / `package.json`）** | `docs/git-and-deps.md`、`docs/roadmap.md`、`.veriloop/arch/overview.md` | `veriloop` 新依赖告警 + `arch-check` `[DOC-SYNC]` 提示 |
| **修改安全/计费/门禁/表名/核心类名** | `AGENTS.md`、`docs/change-guardrails.md`、`scripts/arch-check.mjs`、`.veriloop/patterns/*.yaml` | `arch-check` 幽灵旧名回流 **ERROR 阻断** |
| **修复高频/非平凡 Bug（同类第 2 次或架构级坑）** | 优先抽结构 + 补回归测试 + 视情况 `/evolve` 沉淀坑卡至 `.veriloop/pitfalls/` | `arch-check` 反跳测 + 600 行棘轮 |
| **任意阶段收尾 / 换会话前** | 覆盖更新 `HANDOFF.md`（≤80 行）；大改动额外跑一次 `doc-gardener` 巡检 | `arch-check --strict` + `veriloop check --fast` 双跑 |

### 6.2 防腐烂文档写作铁律
1. **单源事实，不手抄易腐数字**：不在 `README.md` / `AGENTS.md` 中硬写随时变化的单测总数、文件精确行数或长文件列表；需要精确口径时指向自动化脚本或单一文档节点，历史基准数据必须注明日期/版本快照。
2. **地图化入口**：根目录 `AGENTS.md` 只写「启动顺序、核心红线、按需查阅路由表」，严守 `≤1,200 汉字 / ≤4 KB`，细节下沉到 `docs/` 与 `.veriloop/`。
3. **写完代码不等于完工**：任何代码任务在收尾前必须过完「6.1 同步对照表 + `arch-check --strict` + `veriloop check --fast`」，确认 **0 死路径、0 门禁报错** 才算完成。
