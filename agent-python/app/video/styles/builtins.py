from __future__ import annotations

from typing import Any

BUILTIN_STYLES: tuple[dict[str, Any], ...] = (
    {
        "slug": "ordo-swiss-cinema",
        "name": "深空金融终端风",
        "description": "午夜深石板蓝底 + 磨砂玻璃数据卡 + 琥珀金大数字与折线焦点，类似 Bloomberg / Apple 发布会，适合商业与数据对比。",
        "visibility": "system",
        "sourceType": "builtin",
        "compiledStyleMarkdown": """# Ordo Style Spec: 深空金融终端风 (ordo-swiss-cinema)

## 1. 材质与空间层次
- 午夜深石板蓝渐变底 `lib.drawGradientSky()` + 细微终端网格 `lib.drawEditorialGrid()` + 柔和光晕 `lib.drawRadialGlow()` + 克制暗角 `lib.drawVignette()`。
- 信息主体采用高质感磨砂玻璃卡片 `lib.drawGlassCard()`、大数字 `lib.drawBigMetric()`、成本瀑布条 `lib.drawCostBreakdownBar()`、双栏对比卡 `lib.drawKpiCompareCards()`、柱状/折线图表，严格控制在纵向 `y: 48..835` 舞台区内。

## 2. 配色逻辑
- 背景渐变：`#0B1221` → `#162238` → `#090E1A`
- 主文字色：`#F8FAFC`（`style.ink`，对比度 ≥ 7:1），次级标注：`#94A3B8`（`style.muted`）
- 唯一强调色：信号琥珀金 `#F59E0B`（`style.accent`，仅用于关键结论、利润项与主趋势线）

## 3. 字体与排印
- 大数字与刻度：`JetBrains Mono` 700–800；标题与要点：`Noto Sans SC` 600–800；底部字幕通过 `lib.drawCinemaSubtitle()` 严格锁定 `y: 864..1026`。
- 留白呼吸感优先：单屏只放 1 个核心信息模块，若无真实财报资料须在右上角调用 `lib.drawSourceBadge(ctx, '行业测算示意', { style })`。

## 4. 运动与踩点质感
- 大数字滚动、瀑布条分段展开、折线轨迹显影、卡片错峰入场，搭配轻柔微推进镜头 `lib.withCamera()`，禁止画面静止超过 1.0 秒。
- 拟音映射：数字落点 `click`、卡片入场 `whoosh`、趋势揭晓 `reveal`、结论定格 `bass_drop`。

## 5. 反廉价禁止项
- 禁止手绘人物/人脸/手掌/粗糙简笔画、禁止纯黑 `#000000` 死底、禁止彩虹渐变与刺眼霓虹发光、禁止把数据文字挤进底部字幕带。""",
        "meta": {
            "bgStops": ["#0B1221", "#162238", "#090E1A"],
            "surface": "rgba(30, 41, 59, 0.84)",
            "surfaceBorder": "rgba(148, 163, 184, 0.24)",
            "textPrimary": "#F8FAFC",
            "textSecondary": "#CBD5E1",
            "accent": "#F59E0B",
            "gridColor": "rgba(148, 163, 184, 0.08)",
            "vignetteStrength": 0.34,
            "grainOpacity": 0.035,
            "defaultBgmId": "pulse-minimal-120",
            "defaultBpm": 120,
            "motionStyle": "swiss_snap",
        },
    },
    {
        "slug": "ordo-paper-explainer",
        "name": "经济学人暖纸杂志风",
        "description": "暖米白纸感底色 + 深墨排印 + 朱砂红核心指标高亮，类似 The Economist / Vox 商业拆解，清爽克制。",
        "visibility": "system",
        "sourceType": "builtin",
        "compiledStyleMarkdown": """# Ordo Style Spec: 经济学人暖纸杂志风 (ordo-paper-explainer)

## 1. 材质与空间层次
- 暖米白纸感渐变底 `lib.drawGradientSky()` + 极浅编辑细格线 `lib.drawEditorialGrid()` + 克制暖色暗角。
- 采用杂志级留白卡片 `lib.drawGlassCard()`、成本拆解条 `lib.drawCostBreakdownBar()`、双栏对比卡 `lib.drawKpiCompareCards()` 与折线/柱状图，严禁在浅底使用白字。

## 2. 配色逻辑
- 背景渐变：`#FBF8F1` → `#F4EDE0` → `#EFE6D5`
- 主文字色：`#1C1917`（深墨黑，对比度 ≥ 10:1），次级文字：`#57534E`
- 唯一强调色：朱砂红 `#DC2626`（用于利润/风险/核心趋势线高亮）

## 3. 字体与排印
- 大数字与刻度：`JetBrains Mono` 700–800；标题与字幕：`Noto Sans SC` 600–800；开篇留白可使用 `Noto Serif SC`。
- 独立创作含测算数字须加注 `lib.drawSourceBadge(ctx, '行业测算示意', { style })`。

## 4. 运动与踩点质感
- 舒缓阻尼 `easeOutQuart` + 曲线平滑显影 + 数字递增滚动，禁止画面静止超过 1.0 秒。
- 拟音映射：数据落点 `click`、翻页入场 `whoosh`、结论揭晓 `reveal`。

## 5. 反廉价禁止项
- 禁止手绘粗糙人物/写实插画、禁止浅底画白字、禁止刺眼纯白 `#FFFFFF` 死底、禁止文字压入底部字幕带。""",
        "meta": {
            "bgStops": ["#FBF8F1", "#F4EDE0", "#EFE6D5"],
            "surface": "rgba(255, 253, 248, 0.94)",
            "surfaceBorder": "rgba(28, 25, 23, 0.14)",
            "textPrimary": "#1C1917",
            "textSecondary": "#57534E",
            "accent": "#DC2626",
            "gridColor": "rgba(120, 113, 108, 0.10)",
            "vignetteStrength": 0.12,
            "grainOpacity": 0.03,
            "defaultBgmId": "warm-study-96",
            "defaultBpm": 96,
            "motionStyle": "paper_slide",
        },
    },
    {
        "slug": "ordo-data-brief",
        "name": "极简工程蓝图风",
        "description": "哑光深石墨网格 + 电光薄荷绿数据流、架构节点与等宽刻度，适合技术原理拆解与趋势分析。",
        "visibility": "system",
        "sourceType": "builtin",
        "compiledStyleMarkdown": """# Ordo Style Spec: 极简工程蓝图风 (ordo-data-brief)

## 1. 材质与空间层次
- 哑光深石墨蓝图渐变底 `lib.drawGradientSky()` + 精准蓝图网格 `lib.drawEditorialGrid()` + 柔和光晕 `lib.drawRadialGlow()`。
- 主体使用 `lib.drawArchFlow()` 架构流、`lib.drawDataBars()`、`lib.drawEditorialChart()` 与 `lib.drawKpiCompareCards()`，清晰克制、结构对齐。

## 2. 配色逻辑
- 背景渐变：`#111318` → `#181C24` → `#0E1015`
- 主文字色：`#F3F4F6`（`style.ink`），次级说明：`#9CA3AF`（`style.muted`）
- 唯一强调色：电光薄荷绿 `#10B981`（`style.accent`）

## 3. 字体与排印
- 数值与节点参数使用 `JetBrains Mono` 700；底部电影字幕使用 `lib.drawCinemaSubtitle()` 严格锁定 `y: 864..1026`。

## 4. 运动与踩点质感
- 利落指数收敛 `easeOutExpo` + 动态数据包流动 + 曲线显影，禁止画面静止超过 1.0 秒。
- 拟音映射：数字跳动 `click`、节点切换 `whoosh`、结论落锤 `bass_drop`。

## 5. 反廉价禁止项
- 禁止手绘人物/廉价简笔画、禁止纯黑 `#000000` 死底、禁止花哨多色彩虹图表。""",
        "meta": {
            "bgStops": ["#111318", "#181C24", "#0E1015"],
            "surface": "rgba(28, 33, 44, 0.88)",
            "surfaceBorder": "rgba(16, 185, 129, 0.28)",
            "textPrimary": "#F3F4F6",
            "textSecondary": "#9CA3AF",
            "accent": "#10B981",
            "gridColor": "rgba(255, 255, 255, 0.06)",
            "vignetteStrength": 0.30,
            "grainOpacity": 0.035,
            "defaultBgmId": "data-drive-128",
            "defaultBpm": 128,
            "motionStyle": "data_snap",
        },
    },
)

BUILTIN_STYLES_BY_SLUG: dict[str, dict[str, Any]] = {s["slug"]: s for s in BUILTIN_STYLES}


def get_builtin_style(slug: str | None) -> dict[str, Any]:
    key = str(slug or "").strip()
    return BUILTIN_STYLES_BY_SLUG.get(key, BUILTIN_STYLES[0])
