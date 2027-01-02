# Ordo v2 交接卡（HANDOFF）

> 更新日期：2027-01-02 | 当前分支：`main`（HEAD `ddf011f`，领先 `origin/main` 4 个本地提交；工作区含阶段 2 第一批重构改动，未提交）

## 当前状态
1. **阶段 1（P0 + P1）已完成并拆为 4 个本地提交（未推送远程）**：
   - `7997420` `fix(llm): strengthen cross-provider temperature guardrails`（4 文件）
   - `84b1979` `feat(audio): add 15 stereo DSP BGM tracks, 9 voices and acyclic synth core`（19 文件）
   - `d5474e2` `feat(video): add 18 luxury styles, 19 shot recipes and unified async settings`（31 文件）
   - `ddf011f` `chore(arch): add catalog parity, CSS ratchet and sync docs [guardrail-update]`（10 文件）
2. **阶段 2 第一批（Batch 2A — 后端与 RAG 零千行重构，未提交）已完成并全量验证**：
   - **拆分 `agent-python/app/rag/evidence_gate.py`**（1,339 行 → **520 行**薄门面 + 3 个无环子模块，全部 ≤ 600 行）：
     - `agent-python/app/rag/evidence_text.py`（302 行）：阈值常量、分词/焦点信号、来源通道隔离、三档评级与中文原因生成
     - `agent-python/app/rag/evidence_chunking.py`（256 行）：父块切片、BM25 打分与子块切分
     - `agent-python/app/rag/evidence_packing.py`（373 行）：结构化摘录、素材遴选、片段检索、上下文打包与 PG 混合命中合并
     - `agent-python/app/rag/evidence_gate.py`（520 行）：重导出全部公开符号、保留 `build_evidence_pack` / `evaluate_evidence_gate` / `build_evidence_pack_from_db` 及单元测试 `patch` 钩子，100% 向后兼容
   - **拆分 `backend-java/src/main/java/com/ordo/modules/item/service/ItemService.java`**（1,070 行 → **174 行** `@Service` 门面 + 4 个包内协作者，全部 ≤ 600 行）：
     - `ItemServiceSupport.java`（243 行）：租户查询条件、乐观锁更新、去重版版本快照工具、JSON 读写与 `sourcesFingerprint`
     - `ItemLocalReviewChecker.java`（153 行）：本地确定性审核规则检查
     - `ItemPlanningAndDraftDelegate.java`（509 行）：选题规划、手动编辑、AI 起草/微调防脏写落盘、绑定资料变更、版本恢复与删除
     - `ItemReviewAndPublishDelegate.java`（241 行）：审核门禁、人工确认、发布二次防御校验、发布标题别名、数据复盘快照与归档
     - 保留原 3 参构造器、`@Transactional` 代理边界与全部公开签名，清除 5 处冗余 `@SuppressWarnings("unchecked")`

## 验证证据（全部 ¥0）
- `agent-python`：`uv run pytest -q` → **119/119 PASS**（155.4s，0 跳过）；`uv run python eval/run_evidence_gate_eval.py` → **PASS**（本机关卡 7/8，论文集基准一致）
- `backend-java`：`.\mvnw.cmd test` → **179/179 PASS**（52.0s，0 失败、0 跳过）
- `node scripts/arch-check.mjs --strict` → **PASS**（242 文件，超 600 行文件从 28 降至 **26**；0 棘轮/越界/目录漂移；Java/Python 后端已无超千行代码文件）
- `veriloop check --fast` → **PASS（exit_code=0，0 error）**，`gate-1-architecture` 0 error / 0 warning，`gate-5-rules` 0 error / 0 warning
- 未实测项：未执行真实付费 LLM 调用；未动前端页面，未运行无头浏览器 `evaluation/ui-check.mjs`（将在阶段 2B/2C 动前端后执行）。

## 下一步
1. 待用户确认是否先将阶段 2A 改动做一次本地提交（如 `refactor(rag,item): split evidence_gate and ItemService under 600 lines`，不推送）；
2. **阶段 2 第二批（Batch 2B — 前端核心工作台）**：拆分 `frontend/src/composables/useWorkbench.js`（1,555 行）、`frontend/src/pages/StudioPage.vue`（1,572 行）、`frontend/src/pages/SourcesPage.vue`（1,067 行）至全部 ≤ 600 行；
3. **阶段 2 第三批（Batch 2C — 视频模板与重复样式）**：拆分 `agent-python/app/video/workflows/scene_templates.py`（997 行），合并去重 `video-studio.css`（1,532 行）+ `video-studio-v2.css`（1,101 行），并跑无头浏览器 `node evaluation/ui-check.mjs` 回归。
