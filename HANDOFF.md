# Ordo v2 交接卡（HANDOFF）

> 更新日期：2026-12-30 | 分支：`main`（本地 3 个提交待推送远端：`1c13644`、`1838f08`、`8c3c6c3`；工作区含两轮未提交修复，共 8 项，均已通过全栈测试与门禁）

## 当前状态
1. **已提交本地主线（待推送 `origin/main`）**：
   - `1c13644`：护栏加固与 CI/veriloop 收口；
   - `1838f08`：零模型「文字与布局」无代码直改 + 「一键按清单修复」未收敛引导换「整段重新生成」；
   - `8c3c6c3`：6 项视频工作台体验与日志打磨（SRT 文件名、单段真实阶段进度、顶栏防挤压、ResizeObserver 防抖、全片逐段刷新、设置弹窗音频/帧率等）。
2. **本轮未提交改动（共 8 项，均已验测）**：
   - **【阻断级】修复「关联知识库」跨层枚举不一致**：`VideoRepository.countKnowledgeSources`、`indexer.py`、`hybrid_search.py`、`factory.py` 统一支持 `kind IN ('user', 'knowledge')` 并排除 `builtin` / `published`。
   - **【中】视频 KB 模式接入 Evidence Gate 分层门禁**：`factory.py` + `rag_kb_provider.py` + `storyboard_graph.py` 接入 `evidence_gate.py` 相关性与词项覆盖率评分及零词项向量下限（`0.72`）；完全未命中（`grade=none`）返回 `422` 阻断，前端提供一键「改用独立创作并重新规划」与「去知识库补充资料」恢复按钮；弱命中（`grade=weak`）放行并在页顶展示黄色提示条。
   - **【中】加固共享临时目录边界校验**：`render-worker-node/server.mjs` 导出并加固 `assertSafePath`（规范化 Windows 盘符大小写与 `realpath`、严格 `..` 路径段判断、拒收打印排查日志），`agent-python/app/video/storage.py` 统一返回 `.resolve()` 路径。
   - **【中/低】修复 VLM 看图精修两处瑕疵**：① `scene_code_patch.py` + `scene_code_generator.py` 对 HTML 可见文本中的非 ASCII `\uXXXX`（跳过 `<script>`/`<style>` 及 ASCII 元字符）自动安全解码；② `_INTERVAL_RE` 强制要求至少一端带 `s`/`秒` 单位，避免帧号/字号/数学区间把 6 帧采样吸到前 `~7s`，且 `scene_code_graph.py` 归档阶段对局部聚焦/陈旧短窗口强制按整段 `durationSec` 重采 6 帧。
   - **【低】前端双处展示知识库引用来源徽章 + 3 项小细节**：`VideoConceptsView.vue` 与 `VideoPage.vue` 顶部展示去重后的「引用自：资料标题」徽章（悬停显示论据摘要）；`main.js` 精准静默浏览器原生 `ResizeObserver loop` 良性提示；`video-studio.css` 修正 `:deep(.n-input)`；`VideoCreateView.vue` 修复「关联知识库」开关外侧文字点击切换。

## 验证证据（全部 ¥0）
- `backend-java` Maven 单测：**165 / 165 PASS**（本轮未修改 Java 业务文件）。
- `agent-python` pytest：**110 / 110 PASS**（`test_video_kb_retrieval.py` 含 8 项跨层、Evidence Gate 拦截、`\uXXXX` 解码与全段 6 帧采样单测）。
- `render-worker-node`：`npm --prefix render-worker-node test` → **7 / 7 PASS**（新增 `assertSafePath` 回归单测）。
- `frontend`：`npm --prefix frontend run build` → **PASS**（`1.09s`，0 CSS 告警）。
- 门禁双跑：`node scripts/arch-check.mjs --strict` **PASS**；`veriloop check --fast` **PASS**（0 error）。
- 本地服务：重启 `render-worker-node`（`:8002`）、`agent-python`（`:8001`）与 `backend-java`（`:8080`），`/api/health` 与 `/internal/health` 全绿。

## 未验证项（如实标明）
- 尚未触发真实付费模型调用；待用户在浏览器实测「南极帝企鹅未命中 422 拦截 + 一键切独立创作」「引用自：考研积分 #15 徽章」「VLM 精修无 `\uXXXX` 且 6 帧覆盖整段」。

## 下一步
- 刷新 `http://127.0.0.1:8080/` 实测本轮 4 项修复；确认无误后按授权提交并推送 `main`。
