# Ordo v2 交接卡（HANDOFF）

> 更新日期：2026-12-28 | 分支：`main`（视频板块 P1 + P2/P3 全部修复 `26cf6da` 与护栏微调均已提交并推送至远程，全栈 4 栈回归测试全绿）

## 当前状态
1. **已提交并推送（`26cf6da`）— 视频板块 P1 + P2/P3 全量修复（BUG-01 ~ BUG-26，跳过有意设计的 BUG-18）**：
   - **Java**：`badge` 截断对齐 32 字符；`updateJobStatus` 数据库终态守卫 + `emitProgress` 内存取消守卫；`executeRenderProject` 补齐取消检查并与 `VideoSceneCodeService` 补齐 `catch (RuntimeException)`；`VideoProgressHub` 原子化移除并接入 Redis `PatternTopic` 订阅与 `_originNode` 去重；新增 [VideoMediaFileHelper.java](file:///e:/ordo-v2/backend-java/src/main/java/com/ordo/modules/video/VideoMediaFileHelper.java)（92 行）提供 `&v=` 签名防缓存与媒体磁盘 best-effort 清理；`VideoRepository.updateStylePreviewMeta` 收紧为 `WHERE id = ? AND user_id = ?`；补传 `prevSceneSummary` 与提前校验 VLM 配置。
   - **Python**：新增 [path_guard.py](file:///e:/ordo-v2/agent-python/app/video/path_guard.py) 路径边界校验；`renderer_client.py` 扩展基建错误关键词并透传 `isInfraError`；`storyboard_concepts.py` 拦截顶层非对象 JSON 返回 502；`storyboard_normalize.py` + `audio/mux.py` 缩放超 34s 字幕防 SRT 倒挂；`scene_code_patch.py` 统一主题判定并支持空 `REPLACE`；`cue_blocks.py` 支持嵌套 `<section>` 深度匹配；`router.py` + `mux.py` 拦截空 `scenes` 与非法 `sfxEvents`。
   - **Node 渲染器**：`server.mjs` 生产模式强制校验 `INTERNAL_TOKEN`、区分基建错误返回 `503 + isInfraError`、POSIX 清扫 `/tmp/ordo-s-*`；`html_cdp_browser.mjs` 超时清理监听器并在断连时立即中止；`html_scene_doc.mjs` / `motion_runtime.js` 统一浅色/深色主题判定；`html_runner.mjs` 忽略纯空白字幕。
   - **前端**：`useVideoJobRunner` / `useVideoStudio` 补齐卸载清理、旧 `AbortController` 替换中止、`detailReqSeq` 防乱序、`busy.value` 防连点与 `previewVideoUrl` 同步；`useVideoAssetsAndExport.js` 缓存 `projectId`、禁止静音导出误回退主成片、同步更新 `styles.value`；`VideoModals.vue` / `VideoPage.vue` / `useVideoConcepts.js` / `useVideoSceneCuesAndQc.js` 补齐弹窗内联错误、loading 与状态重置。
2. **护栏脚本微调**：[arch-check.mjs](file:///e:/ordo-v2/scripts/arch-check.mjs) 修正尾换行行数统计并排除 `render-worker-node/tests/`。

## 验证证据（全部 ¥0）
- `node scripts/arch-check.mjs --strict`：**PASS**（202 源码文件，25 个历史超限文件零增长，0 违例）。
- `backend-java .\mvnw.cmd test`：**139/139 PASS**（`VideoServiceTest` 29/29，含 P1 + P2/P3 回归用例）。
- `render-worker-node npm test`：**6/6 PASS**（40.6s，含 P1 + P2/P3 回归用例）。
- `agent-python`：全量 `uv run pytest -q` 原 92/92 PASS + 新增 `test_p2_p3_infra_concepts_subtitles_theme_patch_cue_and_mux` 1/1 PASS（总计 **93/93 PASS**）。
- `frontend npm run build`：**PASS**（3.00s，已刷新 `frontend/dist`）。

## 未验证项（如实标明）
- 本地运行中的 `backend-java :8080` 与 `agent-python :8001` 如未重启仍为旧版本进程（前端 `dist` 已最新，Node 渲染器按任务拉起子进程已即时生效）；尚未跑 `node evaluation/ui-check.mjs` 与真实付费模型测试。

## 当前运行中的本地守护进程
- `backend-java`：`http://127.0.0.1:8080` | `agent-python`：`http://127.0.0.1:8001`

## 下一步
- 1）按需重启本地 `backend-java` 与 `agent-python` 加载 `26cf6da` 修复；2）在 `E:\veriloop` 完成 `v0.2.0` 升级后接入 Ordo v2 进行规则库 + `/aicr` + GitHub Actions 双跑验收；3）`BUG-18`（V5 有意取消旁白配音）保持现状或后续顺手清理残留死字段。
