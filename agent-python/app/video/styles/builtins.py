from __future__ import annotations

from typing import Any

BUILTIN_STYLES: tuple[dict[str, Any], ...] = (
    {
        "slug": "ordo-swiss-cinema",
        "name": "夜曲暗调电影风",
        "description": "午夜深石板蓝渐变 + 中心聚光灯 + 确定性胶片颗粒 + 琥珀金焦点，适合硬核原理、科技与商业拆解。",
        "visibility": "system",
        "sourceType": "builtin",
        "compiledStyleMarkdown": """# Ordo Style Spec: 夜曲暗调电影风 (ordo-swiss-cinema)

## 1. 材质与空间层次
- 午夜深石板蓝渐变天光 `lib.drawGradientSky()` + 极克制几何参考线 + 柔和径向光晕 `lib.drawRadialGlow()` + 胶片颗粒 `lib.drawFilmGrain()` 与暗角 `lib.drawVignette()`。
- 主体图形占画幅 40%–65%，严格落在纵向 0%–78% 纯净视觉舞台；禁止堆砌灰卡片与小碎片。

## 2. 配色逻辑
- 背景渐变：`#0B1221` → `#162238` → `#090E1A`
- 主文字色：`#F8FAFC`（`style.ink`，对比度 ≥ 7:1），次级标注：`#94A3B8`（`style.muted`）
- 唯一强调色：信号琥珀金 `#F59E0B`（`style.accent`，用于核心轨迹与视觉焦点）

## 3. 字体与排印
- 字幕：`Noto Sans SC` 600（单行 38–45px，严格锁定 80%–95% 底部带）；开篇提问留白使用 `Noto Serif SC`
- 通过 `lib.drawCinemaSubtitle()` 输出电影级无卡片浮动字幕，避免自画标签压住道具

## 4. 运动与踩点质感
- 连续推拉运镜 `lib.withCamera()`（0.25x–4.0x）+ 轨迹显影 `lib.drawPathProgress()` + 确定性随机 `lib.mulberry32()`，禁止画面静止超过 1.0 秒
- 段首尾统一由渲染器施加 `0.35s` 柔和淡入淡出（场景代码勿重复调用淡入淡出）

## 5. 听觉气质
- 适配 110–128 BPM 极简脉冲或低频氛围配乐
- 拟音映射：文字落点 `tick`、切镜入场 `whoosh`、结论定格 `thump`

## 6. 反同质化禁止项
- 禁止每幕千篇一律灰卡片、禁止纯黑 `#000000` 死底、禁止彩虹渐变与廉价霓虹发光、禁止粒子随机连线、禁止手写 `texts()`""",
        "meta": {
            "bgStops": ["#0B1221", "#162238", "#090E1A"],
            "surface": "rgba(30, 41, 59, 0.84)",
            "surfaceBorder": "rgba(148, 163, 184, 0.24)",
            "textPrimary": "#F8FAFC",
            "textSecondary": "#CBD5E1",
            "accent": "#F59E0B",
            "gridColor": "rgba(148, 163, 184, 0.08)",
            "vignetteStrength": 0.38,
            "grainOpacity": 0.045,
            "defaultBgmId": "pulse-minimal-120",
            "defaultBpm": 120,
            "motionStyle": "swiss_snap",
        },
    },
    {
        "slug": "ordo-paper-explainer",
        "name": "寓言暖纸科普风",
        "description": "暖米白纸张底色 + 深墨排印 + 朱砂红重点标注与克制几何隐喻，适合人文、心理、实操与认知拆解。",
        "visibility": "system",
        "sourceType": "builtin",
        "compiledStyleMarkdown": """# Ordo Style Spec: 寓言暖纸科普风 (ordo-paper-explainer)

## 1. 材质与空间层次
- 暖米白纸张底色渐变 + 极浅编辑网格 + 细微纸感颗粒 `lib.drawFilmGrain()` 与克制暖色暗角。
- 中段采用大比例矢量隐喻、清晰轮廓线、折线轨迹与角度标注（占屏 55%–70%），严禁堆砌沉重灰框卡片。

## 2. 配色逻辑
- 背景渐变：`#FBF8F1` → `#F4EDE0` → `#EFE6D5`
- 主文字色：`#1C1917`（深墨黑，对比度 ≥ 10:1），次级文字：`#57534E`
- 唯一强调色：朱砂红 `#DC2626`（仅用于重点强调、轨迹与关键标记）

## 3. 字体与排印
- 字幕：`Noto Sans SC` 600（单行 38–45px，严格锁定 80%–95% 底部带）；开篇提问留白使用 `Noto Serif SC`
- 所有文字与描边使用 `style.ink` / `style.muted` / `style.accent`，绝不在暖纸浅底画白字

## 4. 运动与踩点质感
- 舒缓阻尼 `easeOutQuart` + 连续推拉运镜 `lib.withCamera()` + 路径显影 `lib.drawPathProgress()`，禁止画面静止超过 1.0 秒
- 段首尾统一由渲染器施加柔和淡入淡出（场景代码勿重复施加黑闪）

## 5. 听觉气质
- 适配 90–108 BPM 舒缓原声或钢琴节拍
- 拟音映射：标注划出 `tick`、翻页切镜 `whoosh`、重点定格 `chime`

## 6. 反同质化禁止项
- 禁止每幕套用同一套灰框卡片、禁止浅底画白字、禁止刺眼纯白 `#FFFFFF` 死底、禁止手写 `texts()`""",
        "meta": {
            "bgStops": ["#FBF8F1", "#F4EDE0", "#EFE6D5"],
            "surface": "rgba(255, 253, 248, 0.92)",
            "surfaceBorder": "rgba(28, 25, 23, 0.14)",
            "textPrimary": "#1C1917",
            "textSecondary": "#57534E",
            "accent": "#DC2626",
            "gridColor": "rgba(120, 113, 108, 0.10)",
            "vignetteStrength": 0.14,
            "grainOpacity": 0.035,
            "defaultBgmId": "warm-study-96",
            "defaultBpm": 96,
            "motionStyle": "paper_slide",
        },
    },
    {
        "slug": "ordo-data-brief",
        "name": "极简工程蓝图风",
        "description": "哑光深石墨蓝图网格 + 电光薄荷绿数据动效与等宽刻度标注，适合工程原理、复盘与趋势分析。",
        "visibility": "system",
        "sourceType": "builtin",
        "compiledStyleMarkdown": """# Ordo Style Spec: 极简工程蓝图风 (ordo-data-brief)

## 1. 材质与空间层次
- 哑光深石墨蓝图渐变背景 `lib.drawGradientSky()` + 精准刻度参考网格 + 柔和光晕 `lib.drawRadialGlow()` + 克制颗粒与暗角。
- 主视觉以大比例具象结构剖面、折线显影与物理模拟轨迹为主（占画幅宽 40%–65%），拒绝廉价堆叠文本框。

## 2. 配色逻辑
- 背景渐变：`#111318` → `#181C24` → `#0E1015`
- 主文字色：`#F3F4F6`（`style.ink`），次级说明：`#9CA3AF`（`style.muted`）
- 唯一强调色：电光薄荷绿 `#10B981`（`style.accent`）

## 3. 字体与排印
- 少量刻度数字使用 `JetBrains Mono` 700；底部电影字幕使用 `lib.drawCinemaSubtitle()` 严格锁定 80%–95% 底部带

## 4. 运动与踩点质感
- 利落指数收敛 `easeOutExpo` + 连续摄像机推拉 `lib.withCamera()` + 轨迹显影 `lib.drawPathProgress()`，禁止画面静止超过 1.0 秒
- 段首尾统一由渲染器施加 `0.35s` 柔和淡入淡出

## 5. 听觉气质
- 适配 120–132 BPM 精准电子脉冲节拍
- 拟音映射：数字跳动 `tick`、数据切换 `whoosh`、结论落锤 `thump`

## 6. 反同质化禁止项
- 禁止纯黑 `#000000` 死底、禁止花哨多色彩虹图表、禁止每幕重复灰框、禁止手写 `texts()`""",
        "meta": {
            "bgStops": ["#111318", "#181C24", "#0E1015"],
            "surface": "rgba(28, 33, 44, 0.88)",
            "surfaceBorder": "rgba(16, 185, 129, 0.28)",
            "textPrimary": "#F3F4F6",
            "textSecondary": "#9CA3AF",
            "accent": "#10B981",
            "gridColor": "rgba(255, 255, 255, 0.06)",
            "vignetteStrength": 0.34,
            "grainOpacity": 0.04,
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
