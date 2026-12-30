# Ordo v2 交接卡（HANDOFF）

> 更新日期：2026-12-30 | 分支：`main`（已完成护栏加固 `1c13644`、零模型直改与质检引导 `1838f08` 及本轮 6 项视频体验打磨提交）

## 当前状态
1. **已提交本地主线（待推送远端）**：
   - `1c13644`：护栏加固与 CI/veriloop 收口；
   - `1838f08`：零模型「文字与布局」无代码直改 + 「一键按清单修复」未收敛引导换「整段重新生成」。
2. **本轮完成 6 项视频工作台体验与日志打磨（已提交）**：
   - **SRT 字幕下载文件名修复**：`VideoController.serveMedia` 将 `.srt` 响应头改为 `application/x-subrip;charset=utf-8`，并对 `.srt` 与 `?download=1` 强制附带 `Content-Disposition: attachment` 及安全文件名扩展名校验；前端 `triggerFileDownload` 自动附带 `download=1&filename=...`，不再被浏览器改成 `f.txt`。
   - **单段耗时操作真实阶段进度（消除卡 `0%`）**：`VideoProgressHub` 缓存最新运行态快照防 SSE 建连读到旧 `0%`；`VideoSceneCodeService` 与 `VideoVlmRefineService` 启动即落库 `RUNNING` 进度并将 `progressJobId` 传给 Python；新增 `agent-python/app/video/progress_reporter.py` 在「写代码 → 无头渲染质检 → 视觉审片 → 30fps 预览编码 → 拼接整片」节点实时回调 `/internal/video/jobs/{jobId}/callback`。
   - **舞台顶栏标题防挤压**：`VideoStagePane.vue` 精简选句后的看图精修按钮文案并加完整 `title` 提示；`video-studio.css` 为标题组保底 `240px` 宽并允许操作区优雅换行。
   - **消除 `ResizeObserver loop` 告警**：`useLiquidNavPill.js` 将 `ResizeObserver` 回调包进 `requestAnimationFrame` 并做好卸载清理。
   - **全片批量生成逐段刷新段落标签**：`useVideoJobRunner.js` 透出 `onProgress` 回调，`useVideoAssetsAndExport.js` 监听 `completedScene` 递增时静默刷新 `scenes`，顶部 `#2–#4` 实时由「待预览」更新为最新状态。
   - **4 项小细节**：① 新建页视觉风格卡允许 2 行折行与 `title` 悬停，「高对比杂志海报」不再截断；② 论点页「视觉演法 / 核心内容」改为自适应多行输入框；③ 「生成与项目设置」弹窗新增「背景声音（仅画面音效/节奏配乐+选曲/纯静音）」与「默认导出帧率（60fps/30fps）」，后端新增 `PUT /api/video/projects/{id}/settings` 持久化并 0-Token 自动重拼整片预览；④ `GlobalExceptionHandler` 单独拦截 `AsyncRequestNotUsableException` / `ClientAbortException` 降级为 `DEBUG`，消除切视频断流 `ERROR` 堆栈。

## 验证证据（全部 ¥0）
- `backend-java` Maven 单测：**164 / 164 PASS**（新增 `VideoStudioPolishTest` 4 项测试）。
- `agent-python` pytest：**102 / 102 PASS**（新增 `test_video_progress_reporter.py` 2 项测试）。
- `frontend`：`npm --prefix frontend run build` **PASS**（`822ms`）。
- 门禁双跑：`node scripts/arch-check.mjs --strict` **PASS**（0 棘轮违例）；`veriloop check --fast` **PASS**（0 error）。
- 本地服务：已重启 `agent-python`（`:8001`）与 `backend-java`（`:8080`），`/api/health` 返回全绿（PG / Redis / Python 均 `up`，`:8002` 渲染服务保持 `up`）。

## 未验证项（如实标明）
- `node evaluation/ui-check.mjs` 在当前本机开启真实 SMTP（`mailMode: "smtp"`）环境下于用户 A 注册发信步超时（`@example.com` 非真实邮箱），未完成该脚本全量回归；尚未触发真实付费模型调用。

## 下一步
- 刷新浏览器 `http://127.0.0.1:8080/` 实测本次 6 项修复（SRT 下载、单段进度推进、顶栏标题、设置弹窗音频/帧率切换、批量生成逐段亮灯与控制台无告警）。
