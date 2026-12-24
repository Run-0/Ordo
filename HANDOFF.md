# Ordo v2 交接卡（HANDOFF）

> 更新日期：2026-12-24 | 分支：`main`（未 push） | 基线提交：`b256939`（V4 检查点，已本地提交）

## 当前状态
- **已提交（`b256939`，本地未 push）**：后台运行胶囊误跳 AI 诊断修复、Motion Graphics V4、CJK 字体回退 / 盒内自适应 / `TEXT_OVERLAP` 坐标 / 布局硬伤修复解锁。
- **工作区未提交（待用户审阅体验）**：
  1. **视频引擎 V5（HTML + CSS + SVG 双引擎）+ 托管字幕层 + 720p 预览 / 1080p 导出 + 大白话质检清单**。
  2. **视频体验 V6（按段自动配版 + 7 套 HTML Design Token 风格卡 + 音频二合一 + 极简文案清理）**：Flyway `V13`。
  3. **视频画法解耦升级（彻底打破“空心卡片”感）**：Flyway `V14`
     - 将「画面画法（`visualMode`）」与「配色皮肤（7 套风格）」彻底解耦，内置 **4 种非卡片画法**（`simulation_stage` 动态仿真舞台 / `whiteboard_sketch` 手绘白板笔迹 / `kinetic_typo` 全屏大字快剪 / `editorial_infographic` 无框信息图）+ 默认 `auto` AI 按段自动混搭；
     - `motion_runtime.js` 内置零依赖画法原语：`OrdoMotion.camera`、`drawStroke`、`highlightSweep`、`sketchLine`、`sketchRect`、`sketchCircle`、`sketchArrow`；
     - `html_runner.mjs` 新增「空心大卡片（`LAZY_CARD_LAYOUT`）」与「缺图形主体（`MISSING_VISUAL_STAGE`）」软质检告警（`passed` 保持 `true` 绝不自动多扣费，前端诊断栏标为「构图建议」供用户一键修复）；
     - 7 套内置风格与编译器彻底“去卡片化”，前端新建页用 5 选 1「画面画法」替换「表达倾向」，并在第一步规划卡片支持逐段一键切换画法。

## 本次重点改动文件（未提交）
- `render-worker-node/core/motion_runtime.js`、`html_runner.mjs`、`tests/render_worker.test.mjs`：新增手绘/运镜/逐笔原语与空心卡片软质检及实机回归测试。
- `backend-java/src/main/resources/db/migration/V13__video_html_styles_v6.sql`、`V14__video_noncard_styles.sql`：扩充至 7 套 HTML Design Token 主题并彻底去除“引导画卡片”文案。
- `agent-python/app/video/styles/builtins.py`、`style_compiler.py`、`__init__.py`、`renderer_client.py`、`router.py`。
- `agent-python/app/video/workflows/storyboard_graph.py`、`scene_code_graph.py`、`scene_templates.py`：4 种非卡片画法导演提示词、单段 `visualMode` 规划与确定性非卡片模板。
- `backend-java/src/main/java/com/ordo/modules/video/VideoService.java`：复用 `factBundle.visualMode` 与 `video_scenes.draw_mode` 贯通项目级与单段级画法（零新增表列）。
- `frontend/src/pages/VideoPage.vue`：新建页「画面画法」5 选 1 轻标签、可视化 7 套风格卡、合并单一「背景声音」控件、Step 1 逐段画法切换、诊断栏接入 `l1.warnings` 构图建议与全页极简文案清理。

## 验证证据（全部 ¥0）
- `frontend npm run build`：**PASS**（3.32s）。
- `backend-java .\mvnw.cmd test -Dtest=VideoServiceTest`：**PASS**（BUILD SUCCESS）。
- `agent-python uv run pytest -q tests/test_video_engine.py -k "layout_fix or auto_content or style_compiler or motion_graphics or concepts or storyboard"`：**8/8 PASS**（48.18s）。
- `render-worker-node node --test --test-name-pattern="HTML|V3" tests/render_worker.test.mjs`：**3/3 PASS**（实机验证 4 个空心大卡片触发 `LAZY_CARD_LAYOUT` 软告警且 `passed=true`，以及 `whiteboard_sketch` 全部新原语 `0` 告警通过）。
- 本地三服务实跑 + Flyway `V14` 迁移：**PASS**（schema 升至 `v14`，`:8080` `/api/health` 报告 `pg/redis/python` 全 `up`，`:8001` / `:8002` 均监听中）。
- 无头 Edge UI 烟测（`smoke_video_v6_ui.mjs`，1440×900 + 390×844）：**`VIDEO_V6_UI_SMOKE_ALL_PASSED`**（5 个画面画法标签、8 张风格色卡、默认仅画面音效、零黑话、桌面与 390px 均 `0` 溢出、`ERRORS: []`）。

## 未验证项（如实标明）
- 尚未消耗真实 BYOK 模型额度，用新提示词和「幽灵堵车」等选题实跑一次真实模型生成，验证真实 LLM 输出的非卡片动态仿真 / 手绘白板画面效果。
- 未重跑 `backend-java` 全量 136 项、`agent-python` 全量测试及 Docker 容器构建（本机无 `docker` CLI）。

## 当前运行中的本地守护进程
- `backend-java`（含最新 `frontend/dist` 与 Flyway `V14`）：`http://127.0.0.1:8080`
- `agent-python`：`http://127.0.0.1:8001`
- `render-worker-node`：`http://127.0.0.1:8002`
- WSL2 Docker：`ordo-v2-postgres` (`:5432`) / `ordo-v2-redis` (`:6379`)

## 下一步
1. 刷新 `http://127.0.0.1:8080/#video`：新建页即可体验「画面画法（AI 自动混搭 / 动态仿真 / 手绘白板 / 大字快剪 / 无框信息图）」与「7 套去卡片化配色皮肤」解耦组合；已有那条「幽灵堵车」项目如果重新生成单段（或点「一键按清单修复」），AI 也会按新规则改画无框动态舞台。
2. 体验满意后，安排专场架构瘦身：将 `VideoPage.vue` 拆为 4–5 个子组件、拆分 `VideoService.java` 并冻结隔离旧版 9:16 `lib.js`。
3. 未获用户当次明确授权前，不执行 `git commit` 或 `git push`。
