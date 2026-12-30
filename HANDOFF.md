# Ordo v2 交接卡（HANDOFF）

> 更新日期：2026-12-30 | 分支：`main`（本轮安全护栏改动已提交 `1c13644`，视频零模型直改与质检引导改动随本次提交落本地 `main`，均暂未推送远端）

## 当前状态
1. **已提交前置工作区（`1c13644`）**：`audit-guard-llm` 15 条 P1 + 5 条 P2 护栏修复与 CI/veriloop 规则收口已按 `[guardrail-update]` 规范提交至本地 `main` 分支（未推送）。
2. **新增 0-Token「文字与布局」无代码直改并本地重渲染**：
   - **后端**：新增 `VideoSceneDirectTweakService.java` 与 `POST /api/video/scenes/{sceneId}/direct-tweak`（经 `VideoController` / `VideoRenderOrchestrator` / `VideoService` 接线），不调大模型、不扣每日预算；支持按节点精确替换画面文字/数字（倒序按 `occurrence` 替换防索引漂移、HTML 转义与危险脚本拦截）、全局查找替换（同步覆盖 `<script>` 内字面量与独立数字），以及可逆 `<style id="ordo-user-layout-tweak">` 舞台缩放/上下左右微移（支持整段或按 `[data-ordo-cue="N"]` 分句，不碰底部字幕与原有动画）；调用 Python `preview-only` 时启用 `versioned=true`（`agent-python/app/video/router.py`），自动归档旧版进 `codeHistory` 并支持一键撤销与全片拼接。
   - **前端**：右栏升级为 `AI 微调 | 文字与布局 | 分镜剧本` 三标签页（新增 `VideoDirectTweakTab.vue` 与 `videoDirectTweakUtils.js`，全程不露任何源码）；提供顶部一键查找替换（实时命中数）、按分句分组且随播放进度高亮的画面文字直改卡片、以及 3 项布局滑块（缩放 80%–120%、上下/左右微移 ±120px，支持整段或单句与一键还原）。
3. **新增「一键按清单修复」未收敛智能引导换「整段重新生成」**：
   - **后端**：将 `codeHistory` 元数据构建抽入 `VideoSceneHistoryMemory.buildHistoryMetaEntry`（同步将 `VideoExecutionSupport.java` 净减 23 行），暴露 `qcIssueCount` 与 `isChecklistFix`（零表结构改动，刷新页面不丢状态）；`VideoSceneCodeService` 标记 `isChecklistFix`；扩展 `collectNegativeMemory` 覆盖 `TEXT_OVERLAP`、`SAFE_AREA_OVERFLOW`、`SUBTITLE_BAND_POLLUTION`、`SLOW_FRAME_PERF` 与 VLM 审片缺陷。
   - **前端**：`useVideoSceneCuesAndQc.js` 实时推导连续按清单修复趋势（如 `2 → 3`、`2 → 3 → 3`）；当告警持平/反增或连修 ≥ 2 次未清零时，`VideoStagePane.vue` 质检条自动高亮趋势并将「整段重新生成」（丢弃旧代码 + 自动附带避坑提示）升为主按钮，同时保留「撤回上一版」与「继续按清单修」。

## 验证证据（全部 ¥0）
- `backend-java` Maven 单测：**160 / 160 PASS**（新增 `VideoDirectTweakAndQcTrendTest` 4 项测试，覆盖文字/脚本直改、危险注入拦截、布局注入与重置、版本历史告警计数与避坑记忆）。
- `agent-python` pytest：**100 / 100 PASS**（新增 `preview-only` `versioned=True` 独立版本目录断言）。
- `render-worker-node` 测试：**6 / 6 PASS**（新增真实无头 Chromium 测试，验证 `<style id="ordo-user-layout-tweak">` 上移舞台成功消除 `SUBTITLE_BAND_POLLUTION` 且不影响底部字幕）。
- `frontend`：`npm --prefix frontend run build` **PASS**；`videoDirectTweakUtils.js` 布局解析、匹配计数与趋势判定断言 **PASS**。
- 门禁双跑：`node scripts/arch-check.mjs --strict` **PASS**（0 棘轮违例、0 越界）；`veriloop check --fast` **PASS**（0 error）。

## 未验证项（如实标明）
- 本机 `:8080`（`backend-java`）与 `:8001`（`agent-python`）已重启且 `/api/health` 返回全绿（PG / Redis / Python / `:8002` 渲染服务均 `up`），但尚未对运行中站点执行 `evaluation/ui-check.mjs` 实机浏览器回归，也未触发真实付费模型调用；本地提交尚未 `git push` 至远端。

## 下一步
- 1）在浏览器 `http://127.0.0.1:8080/` 实测视频工作台右栏「文字与布局」直改与质检条连修引导；2）确认无误后按需执行 `git push` 触发远端 CI 验证。
