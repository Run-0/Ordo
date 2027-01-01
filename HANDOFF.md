# Ordo v2 交接卡（HANDOFF）

> 更新日期：2027-01-01 | 当前分支：`main`（本地含视频风格/画法/字幕/自定义工坊全栈升级，未提交）

## 当前状态
1. **视觉风格库扩充至 14 套 + 本地 6 种氛围纹理（0 Token）**：
   - 新增 7 套内置风格：`深夜微光独白`、`王家卫港风胶片`、`水墨宣纸国风`、`黑板粉笔课堂`、`赛博霓虹终端`、`复古油印报刊`、`奶油暖光手账`（`agent-python/app/video/styles/builtins_cinema_pack.py` + `builtins.py` + Flyway 增量迁移 `backend-java/src/main/resources/db/migration/V17__video_cinema_styles_pack.sql`）。
   - `render-worker-node/core/motion_vfx_primitives.js` 扩展 6 种纯本地零依赖氛围纹理：`vignette`（暗角）、`glow`（微光）、`filmGrain`（胶片颗粒）、`scanlines`（CRT 扫描线）、`halftone`（印刷点阵）、`paperFiber`（宣纸纤维），并更新 `VideoRichSelect.vue` 支持风格分组下拉。
2. **电影字幕扩充至 9 项（0 Token 即时切肤）**：
   - 在 `cinematic_serif`、`clean_sans`、`pill`、`none` 基础上新增 5 款：`cinema_bar`（影院宽幕暗条）、`karaoke_gold`（逐字扫亮）、`viral_pop`（爆款粗体描边）、`marker_highlight`（荧光笔底纹）、`editorial_mono`（胶片打字机），全栈白名单（Node/Java/Python/Vue）同步并自动适配主题色与明暗。
3. **画面画法扩充至 15 种 + 新建页隐藏**：
   - `VideoCreateView.vue` 彻底隐藏「画面画法」（默认全程由 AI 自由导演混搭），单段分镜编辑保留完整 15 种分组切换（新增 `poetic_atmosphere`、`comic_storyboard`、`mindmap_canvas`、`quote_spotlight`、`anatomy_exploded`，配 `scene_templates_cinema.py` 确定性隔离分句模板）。
4. **自定义视觉风格工坊升级（0 Token 可视化 + AI/STYLE.md + 再编辑）**：
   - 新增 `VideoStyleStudioModal.vue`、`video-style-studio.css` 与 `VideoStyleVisualBuilder.java`：支持从 14 套内置风格一键复制当底板、实时画布预览、4 色板取色、明暗与字体切换、6 种氛围纹理开关 0 Token 保存；保留 AI / `STYLE.md` 导入编译，并补齐已有自定义风格的「编辑」按钮。
5. **首轮实测反馈修复**：
   - 新增 Flyway `V18__video_styles_visual_builder_source_type.sql`，放行 `video_styles.source_type` 的 `'visual_builder'` 约束，修复 0 Token 可视化风格保存 500。
   - `VideoPage.vue` 在打开自定义风格弹窗或设置抽屉期间隐藏背后主工作区 `#video-error`，消除报错时重复红条；关闭弹窗 `×` 时同步清空错误态。
   - 强化 `render-worker-node/core/html_scene_doc.mjs` 中 `cinema_bar` 在浅色宣纸风上的暗幕梯度与纯白加粗字体对比度。
   - 为 `VideoInspectorPane.vue` 分镜画法下拉、`VideoRichSelect.vue` 及 `video-style-studio.css` 增加 `overscroll-behavior: contain` 与边界滚轮拦截，消除滚轮穿透。

## 验证证据（全部 ¥0）
- `node scripts/arch-check.mjs --strict`：**PASS**（0 棘轮违例、0 跨层越界）。
- `veriloop check --fast`：**PASS**（`0 error`，`exit_code=0`）。
- `npm --prefix frontend run build`：**PASS**（`1.04s`）。
- `node --test tests/camera_rig.test.mjs`：**3 / 3 PASS**（前序 `render-worker-node` 全套 11/11 PASS）。
- `.\mvnw.cmd test -Dtest=VideoCinemaPhase1Test`：**PASS**（含 `visual_builder` 0-Token 持久化与 V18 契约单测；前序全套 175/175 PASS）。
- 本地 PostgreSQL 实测：`Flyway V18` 已应用，`pg_constraint` 确认 `video_styles_source_type_check` 包含 `'visual_builder'`，`/api/health` 返回 `up`（`postgres` / `redis` / `pythonAgent` 全部在线）。
- 未实测项：未执行真实付费模型调用；修复后的前端弹窗保存、浅色宣纸风字幕观感与滚轮防穿透待用户在 `http://127.0.0.1:8080` 复测。

## 下一步
1. 用户在本机 `http://127.0.0.1:8080` 实测 14 套分组视觉风格、9 款电影字幕、新建页隐藏画法与自定义可视化风格工坊；
2. 确认满意并获授权后再执行 `git commit` / `git push`。
