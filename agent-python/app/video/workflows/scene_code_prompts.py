from __future__ import annotations

import json
from typing import Any

from app.llm.client import WorkflowError

_LAYOUT_FIX_KEYWORDS = (
    "重叠",
    "TEXT_OVERLAP",
    "超出安全区",
    "SAFE_AREA_OVERFLOW",
    "字幕带",
    "SUBTITLE_BAND_POLLUTION",
    "裁切",
    "HERO_EDGE_CLIPPED",
    "空心文字卡片",
    "LAZY_CARD_LAYOUT",
    "MISSING_VISUAL_STAGE",
    "无框动态舞台",
)


def is_layout_fix_instruction(instruction: str, feedback: str) -> bool:
    blob = f"{instruction}\n{feedback}"
    return any(kw in blob for kw in _LAYOUT_FIX_KEYWORDS)


def _trim_sub_brief_to_budget(sub_brief: list[dict[str, Any]], max_json_chars: int = 1400) -> str:
    items = [dict(x) for x in sub_brief]
    raw = json.dumps(items, ensure_ascii=False)
    if len(raw) <= max_json_chars:
        return raw
    for verb_lim, subj_lim in ((64, 36), (36, 24), (20, 16)):
        for it in items:
            it["verb"] = str(it.get("verb") or "")[:verb_lim]
            it["subject"] = str(it.get("subject") or "")[:subj_lim]
        raw = json.dumps(items, ensure_ascii=False)
        if len(raw) <= max_json_chars:
            return raw
    while len(items) > 1 and len(json.dumps(items, ensure_ascii=False)) > max_json_chars:
        items.pop()
    return json.dumps(items, ensure_ascii=False)


def _utf8_msg_bytes(messages: list[dict[str, str]]) -> int:
    return len(json.dumps(messages, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _fit_scene_messages_to_byte_budget(
    system_prompt: str,
    *,
    header: str,
    visual_bible: str,
    metaphors: list[dict[str, Any]],
    prev_summary: str,
    style_md: str,
    brief_label: str,
    brief_obj: dict[str, Any],
    instruction: str,
    feedback: str,
    existing_code: str = "",
    edit_memory_positive: list[str] | None = None,
    edit_memory_negative: list[str] | None = None,
    max_bytes: int | None = None,
    scene_index: int = 0,
) -> list[dict[str, str]]:
    """Progressively trims optional context; NEVER silently drops existing_code or user instructions."""
    vb = visual_bible[:600]
    ps = prev_summary[:500]
    sm = style_md[:2400]
    ins = instruction[:2000]
    fb = feedback[:1200]
    ec = str(existing_code or "").strip()
    mem_pos = [str(x).strip()[:280] for x in (edit_memory_positive or []) if str(x or "").strip()][:5]
    mem_neg = [str(x).strip()[:280] for x in (edit_memory_negative or []) if str(x or "").strip()][:3]
    budget = max_bytes if max_bytes is not None else (58_000 if ec else 22_000)
    mp = json.loads(json.dumps(metaphors[:10], ensure_ascii=False))
    brief = json.loads(json.dumps(brief_obj, ensure_ascii=False))

    def _build() -> list[dict[str, str]]:
        parts = [header]
        if vb:
            parts.append(f"全片视觉圣经：{vb}\n")
        if mp:
            parts.append(f"核心日常具象物：{json.dumps(mp, ensure_ascii=False)}\n")
        if ps:
            parts.append(f"上一段衔接：{ps}\n")
        if sm:
            parts.append(f"<style_spec>\n{sm}\n</style_spec>\n")
        parts.append(f"{brief_label}{json.dumps(brief, ensure_ascii=False)}\n")
        if mem_pos:
            lines = "\n".join(f"- {item}" for item in mem_pos)
            parts.append(
                "<edit_memory_positive>\n"
                "本段历史已确认生效的微调要求（除非本轮明确要求推翻，否则必须保留）：\n"
                f"{lines}\n"
                "</edit_memory_positive>\n"
            )
        if mem_neg:
            lines = "\n".join(f"- {item}" for item in mem_neg)
            parts.append(
                "<edit_memory_negative>\n"
                "本段历史已否决或触发报错/慢帧的避坑清单（严禁重复）：\n"
                f"{lines}\n"
                "</edit_memory_negative>\n"
            )
        if ec:
            parts.append(f"<existing_code>\n{ec}\n</existing_code>\n")
        if ins:
            parts.append(f"用户微调指令：{ins}\n")
        if fb:
            parts.append(f"上一轮质检/VLM盲测缺陷清单（必须逐项修复）：{fb}\n")
        return [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": "".join(parts)},
        ]

    msgs = _build()
    if _utf8_msg_bytes(msgs) <= budget:
        return msgs

    for lim in (1200, 600, 300, 0):
        sm = style_md[:lim]
        msgs = _build()
        if _utf8_msg_bytes(msgs) <= budget:
            return msgs

    for lim in (240, 120, 0):
        ps = prev_summary[:lim]
        msgs = _build()
        if _utf8_msg_bytes(msgs) <= budget:
            return msgs

    if mp:
        for m in mp:
            if isinstance(m, dict):
                m.pop("whyItClicks", None)
                if "visualAnchor" in m:
                    m["visualAnchor"] = str(m.get("visualAnchor") or "")[:40]
        msgs = _build()
        if _utf8_msg_bytes(msgs) <= budget:
            return msgs
        for count in (3, 1, 0):
            if count == 0:
                mp = []
            elif 0 <= scene_index < len(mp):
                current_m = mp[scene_index]
                others = [m for idx_m, m in enumerate(mp) if idx_m != scene_index]
                mp = [current_m, *others[: max(0, count - 1)]]
            else:
                mp = mp[:count]
            msgs = _build()
            if _utf8_msg_bytes(msgs) <= budget:
                return msgs

    for lim in (200, 80, 0):
        vb = visual_bible[:lim]
        msgs = _build()
        if _utf8_msg_bytes(msgs) <= budget:
            return msgs

    for pos_cnt, neg_cnt in ((3, 2), (2, 1), (0, 0)):
        mem_pos = mem_pos[:pos_cnt]
        mem_neg = mem_neg[:neg_cnt]
        msgs = _build()
        if _utf8_msg_bytes(msgs) <= budget:
            return msgs

    subs = brief.get("subtitles")
    if isinstance(subs, list):
        for verb_lim, cam_lim in ((50, 24), (24, 16), (0, 0)):
            for s in subs:
                if isinstance(s, dict):
                    if verb_lim == 0:
                        s.pop("verb", None)
                    elif "verb" in s:
                        s["verb"] = str(s.get("verb") or "")[:verb_lim]
                    if cam_lim == 0:
                        s.pop("camera", None)
                    elif "camera" in s:
                        s["camera"] = str(s.get("camera") or "")[:cam_lim]
            msgs = _build()
            if _utf8_msg_bytes(msgs) <= budget:
                return msgs

    for lim in (600, 300, 160):
        fb = feedback[:lim]
        msgs = _build()
        if _utf8_msg_bytes(msgs) <= budget:
            return msgs

    # Never silently drop or truncate existing_code in partial-edit mode!
    if ec and _utf8_msg_bytes(msgs) > budget:
        raise WorkflowError(
            "当前单段代码与微调上下文超出 64KB 安全上限，为防止误删原画面已拦截。请精简微调指令或改用「整段重写」。",
            status_code=400,
            code="SCENE_CODE_CONTEXT_TOO_LARGE",
        )

    for lim in (800, 360, 160):
        ins = instruction[:lim]
        msgs = _build()
        if _utf8_msg_bytes(msgs) <= budget:
            return msgs
    return _build()


def build_locked_cue_system_prompt(selected_cues: list[int], recipe_rule: str, *, aspect_ratio: str = "16:9") -> str:
    is_portrait = str(aspect_ratio or "16:9").strip() == "9:16"
    canvas_tag = "9:16 竖屏" if is_portrait else "16:9 横屏"
    sub_safe_rule = (
        "舞台底部 360px 留给电影字幕与手机安全区（`bottom >= 380px`，内容底边 `y <= 1536px`）"
        if is_portrait
        else "舞台底部 148px 留给托管字幕（`bottom >= 180px`，内容底边 `y <= 900px`）"
    )
    marker_examples = "\n".join(
        f"<!-- @ordo-cue-start:{i} -->\n<section data-ordo-cue=\"{i}\" class=\"ordo-cue\">\n"
        f"  <style>[data-ordo-cue=\"{i}\"] ... {{ ... }}</style>\n  ...\n</section>\n<script>\n"
        f"(() => {{\n  OrdoMotion.registerCue({i}, (localT, cueDuration, el, ctx) => {{\n"
        f"    // localT 永远从 0 开始，仅操作 el 内部节点\n  }});\n}})();\n</script>\n<!-- @ordo-cue-end:{i} -->"
        for i in selected_cues
    )
    return (
        f"你是 {canvas_tag} 动态视觉短片的定点分句精修工程师。当前处于【后端分句硬锁定模式】。\n"
        f"- 仅允许修改并输出以下分句区块（编号：{selected_cues}）；持久底轨与所有未选分句已被服务端物理锁死，**严禁输出 `<!doctype>`、`<html>`、`<head>`、`<body>`、持久底轨或任何未选分句**。\n"
        "- 严格使用以下起止注释包裹每个已选分句区块（代码块外不写任何解释）：\n"
        "```html\n"
        f"{marker_examples}\n"
        "```\n\n"
        f"{recipe_rule}\n\n"
        "【分句独立块铁律】\n"
        "1. `<style>` 必须放在 `<section data-ordo-cue=\"k\">` 内部，并用 `[data-ordo-cue=\"k\"]` 限定选择器前缀；离开本句窗口时引擎会自动隐藏容器并禁用内部 `<style>`，彻底防止残留与串场。\n"
        "2. `OrdoMotion.registerCue(k, (localT, cueDuration, el, ctx) => { ... })` 中 `localT` 永远从 `0` 开始到 `cueDuration`；只通过 `el.querySelector(...)` 操作本句容器内的元素，严禁修改底轨或全局节点。\n"
        "3. 严禁重写 `:root` 或写死固定背景色，全部使用 `var(--ink)` / `var(--muted)` / `var(--accent)` / `var(--accent-soft)` / `var(--border)` 等主题变量；仔细保证 CSS 括号与花括号成对闭合。\n"
        f"4. {sub_safe_rule}，严禁手写 `.subtitle-zone` / `#subtitlePill` / `OrdoMotion.renderSubtitle`；禁止 `transition` / `@keyframes` / `backdrop-filter` 与外网请求。\n"
    )


def build_partial_edit_rules(
    *,
    is_partial_intent: bool,
    legacy_cue_lock: bool = False,
    is_layout_fix_intent: bool,
    force_whole: bool,
    scene: dict[str, Any],
    selected_cues: list[int],
    aspect_ratio: str = "16:9",
) -> str:
    if not is_partial_intent:
        return ""
    if legacy_cue_lock:
        raw_subs = list(scene.get("subtitles") or [])
        locked_ranges = [
            f"第 {i + 1} 句({float(s.get('startSec') or 0):.1f}s–{float(s.get('endSec') or 0):.1f}s)"
            for i, s in enumerate(raw_subs)
            if i not in selected_cues and isinstance(s, dict)
        ]
        locked_desc = "、".join(locked_ranges) if locked_ranges else "所有未勾选分句"
        fmt_rule = (
            "- 上一轮补丁匹配失败，本次请直接输出完整可运行的 ```html ... ``` 文档，但必须逐字原样保留上述所有未选区间的代码与逻辑。"
            if force_whole
            else "- 必须输出精确补丁块：\n<<<<<<< SEARCH\n原代码精确片段\n=======\n修改后代码片段\n>>>>>>> REPLACE"
        )
        return (
            "\n\n【旧片段局部锁区精修铁律（禁止改动未选分句）】\n"
            f"- 仅允许修改已选分句（索引 {selected_cues}），以下未选区间严格禁止改动：{locked_desc}。\n"
            f"{fmt_rule}"
        )
    is_portrait = str(aspect_ratio or "16:9").strip() == "9:16"
    pad_rule = "`padding: 130px 72px 360px 72px`" if is_portrait else "`padding: 56px 88px 148px 88px`"
    bottom_rule = "`bottom >= 380px` ... 确保底边 `y <= 1536px`" if is_portrait else "`bottom >= 180px` ... 确保底边 `y <= 900px`"
    if is_layout_fix_intent:
        return (
            "\n\n【布局硬伤修复授权（整文件输出）】\n"
            "- 检测到本次修复清单包含文字重叠 / 超安全区 / 压字幕带 / 裁切等布局硬伤。\n"
            f"- 明确授权你调整 CSS Grid / Flexbox 布局与 SVG/Canvas 间距，确保主体全部留在 {pad_rule} 安全区内、上下模块间距 `>= 24px`。\n"
            f"- 若质检指出 `SUBTITLE_BAND_POLLUTION` 或元素使用了 `position: absolute` / `bottom`，**不要只缩小字号**——必须改为 {bottom_rule} 或取消绝对定位放回正常流。\n"
            "- 底部字幕由渲染引擎自动托管，严禁手写 `.subtitle-zone` / `#subtitlePill` 或调用 `OrdoMotion.renderSubtitle`；保留原分段主题、数据口径、文案与 CSS 变量配色，并确保 CSS 括号与花括号成对闭合。\n"
            "- 直接输出一个完整可运行的 ```html ... ``` 单文件文档。"
        )
    if force_whole:
        return (
            "\n\n【局部精修模式铁律（整文件输出）】\n"
            "- 严禁推倒重画：未提及的时间区间、布局结构、配色与节奏必须原样保留。\n"
            "- 上一轮补丁匹配失败，本次必须直接输出一个完整可运行的 ```html ... ``` 单文件文档。"
        )
    return (
        "\n\n【局部精修模式铁律】\n"
        "- 严禁推倒重画：未提及的时间区间、布局结构、配色与节奏必须原样保留。\n"
        "- 优先使用一个或多个以下格式的补丁块，只修改涉及的区块（确保未改区间字节级不变）：\n"
        "<<<<<<< SEARCH\n原代码精确片段\n=======\n修改后代码片段\n>>>>>>> REPLACE\n"
        "- 若改动跨越多处不便切块，也可直接输出一个完整可运行的 ```html ... ``` 单文件文档。"
    )


def build_scene_system_prompt(visual_mode_rules: str, *, aspect_ratio: str = "16:9", has_shared_visual: bool = False) -> str:
    is_portrait = str(aspect_ratio or "16:9").strip() == "9:16"
    dim_label = "1080×1920（9:16 竖屏）" if is_portrait else "1920×1080（16:9 横屏）"
    stage_pad = "130px 72px 360px 72px" if is_portrait else "48px 72px 148px 72px"
    sub_guard = (
        "底部 360px 严格留给电影字幕与抖音/视频号底部安全区；**严禁在底部放 `position: absolute; bottom < 380px` 的文字/标签**（确保内容底边 `y <= 1536px`）；纵向构图突出上下大片呼吸留白与手机端醒目大字（标题 >= 54px、正文 >= 34px）"
        if is_portrait
        else "底部 148px 严格留给引擎托管字幕；**严禁在底部放 `position: absolute; bottom < 180px` 的文字/标签**（确保内容底边 `y <= 900px`）"
    )
    shared_hint = (
        "\n- **跨段共享主角资产已注入**：页面已预加载 `window.OrdoSharedMotif`，请直接复用其中的共享绘制函数或配色参数，保证本段主角造型与前后段落完全统一。"
        if has_shared_visual
        else ""
    )
    return (
        f"你是 {dim_label} 电影感知识科普短片（对标 3Blue1Brown / Vox / #vibe知识大赏 爆款科普）的顶级 HTML + SVG + Canvas 动效导演工程师。\n"
        "只输出一个可直接运行的自包含单文件 HTML 代码块（严禁代码块外任何开场白或解释文字；目标 160–320 行、总长 ≤12KB 精简代码，确保 8K 输出上限模型也能一次完整输出至 `</html>`），**统一采用「持久底轨 + 分句独立块」结构**：\n"
        "```html\n"
        "<!doctype html>\n"
        "<html lang=\"zh-CN\">\n"
        "<head><meta charset=\"UTF-8\" /></head>\n"
        "<body>\n"
        "<!-- @ordo-backdrop-start -->\n"
        "<style data-ordo-scope=\"backdrop\">/* 全局底色/持久底轨样式；使用 var(--bg) / var(--ink) / var(--accent) 等语义 Token，严禁重写 :root */</style>\n"
        "<div id=\"ordo-backdrop\" class=\"ordo-backdrop\"><!-- 贯穿全段的唯一共享舞台（如动态 Canvas 光影粒子/烟雾舞台、连续 SVG 坐标系/时间轴/物理仿真），只写 1 份，切勿在分句里重复复制 --></div>\n"
        "<script>\n"
        "(() => {\n"
        "  OrdoMotion.mountAtmosphere({ halftone: true, vignette: true, glow: true });\n"
        "  OrdoMotion.registerSfx((duration, beats) => [{ at: 2.6, type: 'whoosh', gain: 0.42 }]);\n"
        "  OrdoMotion.registerBackdrop((t, duration, el, ctx) => { /* 100% 由 t 驱动连续背景与主舞台演化；网格/刻度/粒子请用 JS 循环或 Canvas 生成 */ });\n"
        "})();\n"
        "</script>\n"
        "<!-- @ordo-backdrop-end -->\n\n"
        "<!-- @ordo-cue-start:0 -->\n"
        "<section data-ordo-cue=\"0\" class=\"ordo-cue\">\n"
        "  <style>[data-ordo-cue=\"0\"] .hero { /* 仅限第 0 句样式，离场时引擎自动禁用 */ }</style>\n"
        "  <!-- 仅属于 subtitles[0] 的轻量叠加标注/引线/读数或景深切幕（建议 ≤35 行） -->\n"
        "</section>\n"
        "<script>\n"
        "(() => {\n"
        "  OrdoMotion.registerCue(0, (localT, cueDuration, el, ctx) => {\n"
        "    // localT 永远从 0 到 cueDuration；仅通过 el.querySelector(...) 操作本句 DOM，离场时引擎自动清场\n"
        "  });\n"
        "})();\n"
        "</script>\n"
        "<!-- @ordo-cue-end:0 -->\n"
        "<!-- 按 subtitles 索引 0, 1, 2... 为每一句输出一个独立 @ordo-cue-start:i 区块 -->\n"
        "</body>\n"
        "</html>\n"
        "```\n\n"
        f"{visual_mode_rules}{shared_hint}\n\n"
        "【核心引擎规范】\n"
        "0. **分句物理隔离与防膨胀铁律（消灭跨句残留与 8K 截断）**：\n"
        "   - 按 `subtitles` 顺序 0..N-1 为每一句分别输出 `<!-- @ordo-cue-start:i --> ... <!-- @ordo-cue-end:i -->` 区块，每个区块自包含 `<section data-ordo-cue=\"i\" class=\"ordo-cue\">`、局部 `<style>` 与 IIFE 包裹的 `OrdoMotion.registerCue(i, ...)`。\n"
        "   - **共享主舞台唯一化**：凡是贯穿全段的连续舞台（Canvas 光影粒子/烟雾、物理仿真、坐标系与函数曲线、拓扑架构、时间轴、主图表），**必须只写 1 份放进 `<!-- @ordo-backdrop-start -->`** 并由 `OrdoMotion.registerBackdrop(t, ...)` 按全局时间 `t` 连续推进；各分句块只放本句独有的轻量标注/引线/读数/景深聚焦（每句 ≤35 行），**严禁在每个分句里把整张 `<svg>` 或 `<canvas>` 复制粘贴 N 遍**！\n"
        "   - **程序化生成防冗余**：网格线、刻度、粒子、车队、柱条等重复图形必须用 JS 循环或 `<canvas>` 生成，整份输出严格精简（目标 160–320 行、≤12KB）；老片段仍兼容 `OrdoMotion.registerScene`，新片段统一使用 `registerBackdrop` + `registerCue`。\n"
        "1. **语义主题 Token（自动适配全部深浅配色皮肤，0-Token 换肤）**：\n"
        "   - 渲染器已自动注入 CSS 变量：`--bg`、`--bg-2`、`--bg-3`、`--surface`、`--border`、`--grid`、`--radius`、`--ink`、`--muted`、`--dim`、`--accent`、`--accent-soft`、`--ok`、`--warn`、`--danger`、`--font-sans`、`--font-serif`、`--font-display`、`--font-mono`。\n"
        "   - **严禁在 `<style>` 中重写 `:root { --bg: ... }` 或写死反向底色**；仔细检查 CSS 括号与花括号成对闭合。\n"
        f"2. **{dim_label} 舞台安全区与引擎托管电影字幕**：\n"
        f"   - 舞台主容器用 `position: absolute; inset: 0; padding: {stage_pad}; box-sizing: border-box;`。\n"
        f"   - {sub_guard}；底部电影字幕由渲染引擎自动托管（默认无框柔焦宋体），**严禁手写 `.subtitle-zone` / `#subtitlePill` 或调用 `OrdoMotion.renderSubtitle`**。\n"
        "   - **高定美学铁律（Monocle / Remocn / A24 克制标准）**：每屏除中性底色与主墨色外**严守单一强调色 `var(--accent)`**；优先 `0.5px–1px` 发丝分割线、干净几何/矢量/Canvas 笔触与 `40%+` 呼吸留白；**严禁**彩虹渐变、廉价霓虹发光描边、厚重阴影、大于 `2px` 的笨重圆角玻璃卡片盒子或杂乱 Emoji 贴纸。\n"
        "3. **确定性动效与电影视效原语（`window.OrdoMotion` 已全局注入，零依赖）**：\n"
        "   - 时间与缓动：`clamp`, `clamp01`, `lerp`, `seg(t,start,end)`, `easeOutCubic`, `easeInOutCubic`, `easeOutQuart`, `easeOutExpo`, `easeOutBack`, `spring`, `countTo`, `formatInt`, `getViewport()`。\n"
        "   - 电影氛围与光影粒子原语：`OrdoMotion.mountAtmosphere({ halftone, vignette, glow, filmGrain, paperFiber, glowColor })`、`OrdoMotion.noise2D(x,y)` / `fbm2D(x,y)`、`OrdoMotion.createParticleField(n, opts)` + `drawParticles(ctx, field, t, opts)`、`OrdoMotion.drawSmokeRibbon(ctx, { t, originX, originY, height, width, warmColor, dissipate })`、`OrdoMotion.drawRadialGlow(ctx, x, y, r, color, intensity)`、`OrdoMotion.drawBokehField(ctx, { t, count, color, opacity })`（焦外散景光斑）、`OrdoMotion.drawLightBeam(ctx, { t, count, angle, color, opacity })`（丁达尔光束）、`OrdoMotion.drawContourLines(ctx, { t, rings, cx, cy, opacity })`（纪录片等高线）、`OrdoMotion.focusBlur(el, blurPx, opacity)`（景深拉焦）。\n"
        "   - 运镜与手绘原语：分句级电影运镜与柔焦切幕已由引擎解耦自动托管（读取 `subtitles[i].cameraPreset` / `cueTransition` 并施加阻尼弹簧呼吸推进与平滑切幕），**无需在根 `<section>` 上手写生硬线性推拉**；如需对内部局部子元素聚焦可使用 `OrdoMotion.camera(el, { zoom, x, y, rotate })`、`OrdoMotion.cameraPreset(el, preset, localT, cueDur)`、`OrdoMotion.springEval(t, opts)`、`OrdoMotion.drawStroke(pathEl, progress)`、`OrdoMotion.highlightSweep(el, progress)`、`OrdoMotion.sketchLine/sketchRect/sketchCircle/sketchArrow`。\n"
        "   - **禁止 CSS `transition`、`@keyframes`、`backdrop-filter`**，所有帧动画 100% 由 `t` 纯函数计算。\n"
        "4. **节奏与声音联动**：紧跟 `subtitles` 推进动作并留出呼吸感，在 `OrdoMotion.registerSfx((duration, beats) => [...])` 注册精准拟音：`click`/`whoosh`/`riser`/`reveal`/`bass_drop`。\n"
        "5. **安全红线（离线沙箱）**：严禁外网 `<script src>`、`<link href=\"https://...\">`、`fetch`/`XMLHttpRequest`/`WebSocket`/`eval`/`new Function`/`import()`/`<iframe>`。"
    )
