from __future__ import annotations

from typing import Any

# 8 curated luxury / editorial / cinema visual styles (inspired by Leica, A24, Monocle, Kinfolk, MoMA, BBC).
# Strict monochrome discipline: neutral archival/cinema base + single high-taste accent + 0-Token atmosphere.
LUXURY_PACK_STYLES: tuple[dict[str, Any], ...] = (
    {
        "slug": "ordo-leica-noir",
        "name": "徕卡暗房黑白",
        "description": "银盐暗房深黑灰 + 细腻胶片颗粒暗角 + 徕卡红点极克制点睛，专攻深度人物、思辨与专访。",
        "visibility": "system",
        "sourceType": "builtin",
        "compiledStyleMarkdown": """# Ordo Style Spec: 徕卡暗房黑白 (ordo-leica-noir)

## 1. 材质与空间层次
- 使用 `var(--bg)` → `var(--bg-2)` → `var(--bg-3)` 纯粹银盐黑白暗房渐变，叠加细腻胶片微粒与克制边缘暗角。
- 严守黑白影调秩序与大面积深邃留白，画面如黑白纪实摄影画册，仅在最关键节点使用极小面积的徕卡红点点睛。

## 2. 配色逻辑
- 背景渐变：`#070708` → `#121315` → `#040405`
- 主文字与几何线：`#F2F1EE`（银盐亮白 `var(--ink)`），次级注脚：`#9A9894`（`var(--muted)`）
- 唯一强调色：徕卡红 `#D92B2B`（`var(--accent)`，全屏占比不超过 5%）

## 3. 字体与排印
- 标题采用 `var(--font-display)` 典雅衬线大字，编号与时间码使用 `var(--font-mono)`，优先 `0.5px–1px` 极细发丝分割线。

## 4. 运动与镜头
- 缓慢沉稳推镜 `OrdoMotion.camera` + 光学散景 `OrdoMotion.drawBokehField` + 景深拉焦 `focusBlur`。

## 5. 反廉价与反空心卡片禁令
- 严禁多色渐变、严禁霓虹发光、严禁圆角玻璃卡片盒、严禁重写 `:root` 变量。""",
        "meta": {
            "category": "cinema",
            "bgStops": ["#070708", "#121315", "#040405"],
            "surface": "rgba(18, 19, 21, 0.88)",
            "surfaceBorder": "rgba(242, 241, 238, 0.14)",
            "textPrimary": "#F2F1EE",
            "textSecondary": "#9A9894",
            "accent": "#D92B2B",
            "gridColor": "rgba(242, 241, 238, 0.05)",
            "cardRadius": "0px",
            "tone": "dark",
            "fontTone": "serif",
            "defaultBgmId": "warm-study-96",
            "defaultBpm": 96,
            "motionStyle": "film_drift",
            "subtitleStyle": "cinema_bar",
            "atmosphere": {
                "enabled": True,
                "vignette": True,
                "filmGrain": True,
                "glow": False,
                "halftone": False,
                "vignetteOpacity": 0.66,
                "grainOpacity": 0.16,
            },
        },
    },
    {
        "slug": "ordo-obsidian-gold",
        "name": "黑曜石香槟金",
        "description": "纯黑曜石丝绒底 + 哑光香槟金发丝线与柔光晕 + 典雅衬线，顶层商业、高定品牌与年度复盘首选。",
        "visibility": "system",
        "sourceType": "builtin",
        "compiledStyleMarkdown": """# Ordo Style Spec: 黑曜石香槟金 (ordo-obsidian-gold)

## 1. 材质与空间层次
- 使用 `var(--bg)` → `var(--bg-2)` → `var(--bg-3)` 极深黑曜石丝绒底，叠加极柔和香槟金径向光晕与细密胶片微粒。
- 追求顶奢腕表与旗舰发布会般的克制威严：大留白、`1px` 哑光金发丝标线、精密同心几何与缓慢丁达尔光束。

## 2. 配色逻辑
- 背景渐变：`#070709` → `#131217` → `#040406`
- 主文字与主线条：`#F5EFE6`（象牙暖白 `var(--ink)`），次级注脚：`#A89F91`（`var(--muted)`）
- 唯一强调色：哑光香槟金 `#C9A96E`（`var(--accent)`）

## 3. 字体与排印
- 主标题与大数字使用 `var(--font-display)` 衬线体，字距舒展（`0.08em–0.14em`），元数据采用 `var(--font-mono)` 极细小号字。

## 4. 运动与镜头
- 缓慢仪式感推进 `OrdoMotion.camera` + `OrdoMotion.drawLightBeam` + 精密线条描边 `drawStroke`。

## 5. 反廉价与反空心卡片禁令
- 严禁土豪亮金渐变边框、严禁圆角玻璃卡片阵列、严禁花哨弹跳动画、严禁重写 `:root` 变量。""",
        "meta": {
            "category": "cinema",
            "bgStops": ["#070709", "#131217", "#040406"],
            "surface": "rgba(19, 18, 23, 0.86)",
            "surfaceBorder": "rgba(201, 169, 110, 0.24)",
            "textPrimary": "#F5EFE6",
            "textSecondary": "#A89F91",
            "accent": "#C9A96E",
            "gridColor": "rgba(201, 169, 110, 0.06)",
            "cardRadius": "2px",
            "tone": "dark",
            "fontTone": "serif",
            "defaultBgmId": "warm-study-96",
            "defaultBpm": 96,
            "motionStyle": "film_drift",
            "subtitleStyle": "cinematic_serif",
            "atmosphere": {
                "enabled": True,
                "vignette": True,
                "glow": True,
                "filmGrain": True,
                "halftone": False,
                "glowX": "50%",
                "glowY": "36%",
                "glowOpacity": 0.18,
                "vignetteOpacity": 0.62,
                "grainOpacity": 0.09,
            },
        },
    },
    {
        "slug": "ordo-a24-cinema",
        "name": "A24 电影青橙",
        "description": "A24 艺术电影经典深青暗部 + 暖琥珀高光 + 细腻颗粒与宽幕字幕，文化评论、影评与故事叙事天花板。",
        "visibility": "system",
        "sourceType": "builtin",
        "compiledStyleMarkdown": """# Ordo Style Spec: A24 电影青橙 (ordo-a24-cinema)

## 1. 材质与空间层次
- 使用 `var(--bg)` → `var(--bg-2)` → `var(--bg-3)` 深海青暗影电影底，叠加胶片颗粒、浓郁暗角与暖琥珀柔光。
- 以冷青暗调托起暖琥珀焦点，打造独立艺术电影片头与宽银幕纪录片氛围。

## 2. 配色逻辑
- 背景渐变：`#08141A` → `#10242C` → `#050D12`
- 主文字与光影线：`#F4EFE6`（胶片暖白 `var(--ink)`），次级注脚：`#94AEB6`（`var(--muted)`）
- 唯一强调色：电影暖琥珀 `#E2A45B`（`var(--accent)`）

## 3. 字体与排印
- 标题采用宽松字距衬线 `var(--font-display)`，配宽银幕章节元数据角标（`var(--font-mono)`）。

## 4. 运动与镜头
- 缓慢横向视差与推镜 + `OrdoMotion.drawBokehField` / `drawLightBeam` / `focusBlur` 景深过渡。

## 5. 反廉价与反空心卡片禁令
- 严禁现代 SaaS 仪表盘、严禁大面积亮色填充框、严禁廉价荧光青红撞色、严禁重写 `:root` 变量。""",
        "meta": {
            "category": "cinema",
            "bgStops": ["#08141A", "#10242C", "#050D12"],
            "surface": "rgba(16, 36, 44, 0.84)",
            "surfaceBorder": "rgba(226, 164, 91, 0.24)",
            "textPrimary": "#F4EFE6",
            "textSecondary": "#94AEB6",
            "accent": "#E2A45B",
            "gridColor": "rgba(244, 239, 230, 0.05)",
            "cardRadius": "4px",
            "tone": "dark",
            "fontTone": "serif",
            "defaultBgmId": "warm-study-96",
            "defaultBpm": 96,
            "motionStyle": "film_drift",
            "subtitleStyle": "cinema_bar",
            "atmosphere": {
                "enabled": True,
                "vignette": True,
                "glow": True,
                "filmGrain": True,
                "halftone": False,
                "glowX": "64%",
                "glowY": "34%",
                "glowOpacity": 0.22,
                "vignetteOpacity": 0.62,
                "grainOpacity": 0.14,
            },
        },
    },
    {
        "slug": "ordo-kyoto-zen",
        "name": "京都枯山水禅意",
        "description": "侘寂深炭石材底 + 细腻宣纸微纹 + 枯苔橄榄金大留白，适合东方哲学、心理学与深度疗愈短片。",
        "visibility": "system",
        "sourceType": "builtin",
        "compiledStyleMarkdown": """# Ordo Style Spec: 京都枯山水禅意 (ordo-kyoto-zen)

## 1. 材质与空间层次
- 使用 `var(--bg)` → `var(--bg-2)` → `var(--bg-3)` 温润炭褐石材暗底，叠加极轻微宣纸纤维与柔和边缘暗角。
- 强调安缦/枯山水式的「空与静」：至少 55% 呼吸留白、极细等高线涟漪与温润枯苔金点缀。

## 2. 配色逻辑
- 背景渐变：`#151412` → `#201E1A` → `#0E0D0B`
- 主文字与墨韵线：`#ECE6DA`（和纸暖白 `var(--ink)`），次级注脚：`#A39B8C`（`var(--muted)`）
- 唯一强调色：枯苔橄榄金 `#B4A47C`（`var(--accent)`）

## 3. 字体与排印
- 标题与引语使用 `var(--font-display)` 典雅宋体，字距舒展，节奏从容不迫。

## 4. 运动与镜头
- 极慢缓呼吸运镜 + `OrdoMotion.drawContourLines` / `drawSmokeRibbon` 呈现涟漪与薄雾意境。

## 5. 反廉价与反空心卡片禁令
- 严禁科技网格、严禁高亮霓虹色、严禁圆角文字卡片盒子、严禁重写 `:root` 变量。""",
        "meta": {
            "category": "paper",
            "bgStops": ["#151412", "#201E1A", "#0E0D0B"],
            "surface": "rgba(32, 30, 26, 0.84)",
            "surfaceBorder": "rgba(180, 164, 124, 0.22)",
            "textPrimary": "#ECE6DA",
            "textSecondary": "#A39B8C",
            "accent": "#B4A47C",
            "gridColor": "rgba(236, 230, 218, 0.045)",
            "cardRadius": "2px",
            "tone": "dark",
            "fontTone": "serif",
            "defaultBgmId": "warm-study-96",
            "defaultBpm": 96,
            "motionStyle": "film_drift",
            "subtitleStyle": "cinematic_serif",
            "atmosphere": {
                "enabled": True,
                "paperFiber": True,
                "vignette": True,
                "glow": True,
                "halftone": False,
                "glowOpacity": 0.14,
                "vignetteOpacity": 0.56,
            },
        },
    },
    {
        "slug": "ordo-monocle-press",
        "name": "Monocle 刊物暖灰",
        "description": "借鉴 Monocle / Ink Press：暖新闻纸底 + 零圆角 1px 炭黑发丝网格 + 标志性暖黄高亮，国际商业评论顶配。",
        "visibility": "system",
        "sourceType": "builtin",
        "compiledStyleMarkdown": """# Ordo Style Spec: Monocle 刊物暖灰 (ordo-monocle-press)

## 1. 材质与空间层次
- 使用 `var(--bg)` → `var(--bg-2)` → `var(--bg-3)` 暖白新闻纸底，叠加轻度纸纤维质感与极浅边缘暗角。
- 严格遵循 Monocle 印刷级版式：零圆角（`border-radius: 0`）、`1px` 炭黑发丝分割线、清晰栏位秩序与大留白。

## 2. 配色逻辑
- 背景渐变：`#F3EFE6` → `#EAE4D8` → `#E0D9CA`
- 主文字与发丝线：`#171614`（刊物炭墨 `var(--ink)`），次级注脚：`#5A564E`（`var(--muted)`）
- 唯一强调色：Monocle 刊物黄 `#D9A300`（`var(--accent)`）

## 3. 字体与排印
- 主标题采用权威衬线 `var(--font-display)` 700，微标签与数据编号使用 `var(--font-mono)`，严禁浅底写白字。

## 4. 运动与镜头
- 利落干净的刊物跨页切入、荧光高亮扫过（`highlightSweep`）与平滑镜头跟拍。

## 5. 反廉价与反空心卡片禁令
- 严禁大圆角彩色卡片、严禁厚重投影、严禁多余配色、严禁重写 `:root` 变量。""",
        "meta": {
            "category": "paper",
            "bgStops": ["#F3EFE6", "#EAE4D8", "#E0D9CA"],
            "surface": "rgba(250, 247, 240, 0.94)",
            "surfaceBorder": "rgba(23, 22, 20, 0.22)",
            "textPrimary": "#171614",
            "textSecondary": "#5A564E",
            "accent": "#D9A300",
            "gridColor": "rgba(23, 22, 20, 0.08)",
            "cardRadius": "0px",
            "tone": "light",
            "fontTone": "serif",
            "defaultBgmId": "warm-study-96",
            "defaultBpm": 96,
            "motionStyle": "paper_slide",
            "subtitleStyle": "editorial_mono",
            "atmosphere": {
                "enabled": True,
                "paperFiber": True,
                "vignette": True,
                "glow": False,
                "halftone": False,
                "vignetteOpacity": 0.10,
            },
        },
    },
    {
        "slug": "ordo-morandi-arch",
        "name": "莫兰迪建筑灰",
        "description": "Kinfolk / Wallpaper* 低饱和暖雾石膏灰 + 深炭褐墨字 + 陶土赤褐点缀，不刺眼的高级浅色美学首选。",
        "visibility": "system",
        "sourceType": "builtin",
        "compiledStyleMarkdown": """# Ordo Style Spec: 莫兰迪建筑灰 (ordo-morandi-arch)

## 1. 材质与空间层次
- 使用 `var(--bg)` → `var(--bg-2)` → `var(--bg-3)` 低饱和暖雾石膏灰底，叠加极柔和纸纤维与轻暗角，营造建筑摄影画册质感。
- 画面克制优雅、对比柔和但不失清晰，适合建筑美学、生活方式、设计哲学与人文叙事。

## 2. 配色逻辑
- 背景渐变：`#DFDAD2` → `#D5CFC6` → `#CBC4B9`
- 主文字与线条：`#23201D`（深炭褐 `var(--ink)`），次级注脚：`#625B53`（`var(--muted)`）
- 唯一强调色：陶土赤褐 `#9E5B40`（`var(--accent)`）

## 3. 字体与排印
- 标题采用干练现代无衬线 `var(--font-sans)` 700 与宽松字距，搭配 `1px` 细线与极简几何色块。

## 4. 运动与镜头
- 温润丝滑 `OrdoMotion.easeOutCubic` 推移与微弱景深聚焦，严禁生硬卡点抖动。

## 5. 反廉价与反空心卡片禁令
- 严禁高饱和荧光色、严禁贴纸/手账装饰、严禁浅底写白字、严禁重写 `:root` 变量。""",
        "meta": {
            "category": "creative",
            "bgStops": ["#DFDAD2", "#D5CFC6", "#CBC4B9"],
            "surface": "rgba(244, 241, 236, 0.90)",
            "surfaceBorder": "rgba(35, 32, 29, 0.16)",
            "textPrimary": "#23201D",
            "textSecondary": "#625B53",
            "accent": "#9E5B40",
            "gridColor": "rgba(35, 32, 29, 0.06)",
            "cardRadius": "2px",
            "tone": "light",
            "fontTone": "sans",
            "defaultBgmId": "warm-study-96",
            "defaultBpm": 96,
            "motionStyle": "paper_slide",
            "subtitleStyle": "clean_sans",
            "atmosphere": {
                "enabled": True,
                "paperFiber": True,
                "vignette": True,
                "glow": False,
                "halftone": False,
                "vignetteOpacity": 0.10,
            },
        },
    },
    {
        "slug": "ordo-bauhaus-museum",
        "name": "瑞士包豪斯画册",
        "description": "MoMA 美术馆石膏白底 + 纯黑粗体网格排印 + 经典包豪斯钴蓝几何，极净硬核的工业设计与产品美学。",
        "visibility": "system",
        "sourceType": "builtin",
        "compiledStyleMarkdown": """# Ordo Style Spec: 瑞士包豪斯画册 (ordo-bauhaus-museum)

## 1. 材质与空间层次
- 使用 `var(--bg)` → `var(--bg-2)` → `var(--bg-3)` 美术馆温润石膏白底，不堆砌多余滤镜，纯粹依靠瑞士网格比例、巨型排版与精密几何立住高级感。
- 适合工业设计、产品剖析、硬核方法论、数学原理与国际主义海报感表达。

## 2. 配色逻辑
- 背景渐变：`#EFECE6` → `#E6E3DC` → `#DCD8CF`
- 主文字与粗网格线：`#111111`（纯炭黑 `var(--ink)`），次级注脚：`#525252`（`var(--muted)`）
- 唯一强调色：包豪斯钴蓝 `#1D4ED8`（`var(--accent)`）

## 3. 字体与排印
- 巨型无衬线粗黑体 `var(--font-sans)` 800 + 等宽序号 `var(--font-mono)`，零圆角、锐利对齐。

## 4. 运动与镜头
- 干脆利落的几何位移与遮罩切入（`OrdoMotion.easeOutExpo`），节拍精准干净。

## 5. 反廉价与反空心卡片禁令
- 严禁渐变霓虹、严禁模糊投影、严禁多余装饰图标与圆角空心盒子、严禁重写 `:root` 变量。""",
        "meta": {
            "category": "creative",
            "bgStops": ["#EFECE6", "#E6E3DC", "#DCD8CF"],
            "surface": "rgba(255, 255, 255, 0.92)",
            "surfaceBorder": "rgba(17, 17, 17, 0.18)",
            "textPrimary": "#111111",
            "textSecondary": "#525252",
            "accent": "#1D4ED8",
            "gridColor": "rgba(17, 17, 17, 0.07)",
            "cardRadius": "0px",
            "tone": "light",
            "fontTone": "sans",
            "defaultBgmId": "pulse-minimal-120",
            "defaultBpm": 120,
            "motionStyle": "poster_cut",
            "subtitleStyle": "clean_sans",
            "atmosphere": {
                "enabled": True,
                "vignette": True,
                "glow": False,
                "halftone": False,
                "vignetteOpacity": 0.08,
            },
        },
    },
    {
        "slug": "ordo-abyss-minimal",
        "name": "深海普鲁士蓝",
        "description": "BBC 纪录片深普鲁士蓝夜幕 + 冰川银白排印 + 冷海微光，适合宇宙、脑科学、宏观经济与前沿科技。",
        "visibility": "system",
        "sourceType": "builtin",
        "compiledStyleMarkdown": """# Ordo Style Spec: 深海普鲁士蓝 (ordo-abyss-minimal)

## 1. 材质与空间层次
- 使用 `var(--bg)` → `var(--bg-2)` → `var(--bg-3)` 深邃普鲁士蓝底，叠加冷海径向微光、深暗角与极轻微胶片粒感。
- 营造 BBC / 国家地理纪录片级别的宏大、冷静与理性深邃感。

## 2. 配色逻辑
- 背景渐变：`#05101F` → `#0B1F3A` → `#030A14`
- 主文字与数据线：`#EDF3FA`（冰川银白 `var(--ink)`），次级注脚：`#8BA3C2`（`var(--muted)`）
- 唯一强调色：深海冰蓝 `#5EA8FF`（`var(--accent)`）

## 3. 字体与排印
- 标题采用克制清晰的 `var(--font-sans)` 700，坐标与宏大数据采用 `var(--font-mono)` 700。

## 4. 运动与镜头
- 宏大平稳的推拉运镜 + `OrdoMotion.drawContourLines` / `createParticleField` / `drawLightBeam`。

## 5. 反廉价与反空心卡片禁令
- 严禁廉价赛博紫粉霓虹、严禁扫描线堆砌、严禁并排空心文字卡片、严禁重写 `:root` 变量。""",
        "meta": {
            "category": "tech",
            "bgStops": ["#05101F", "#0B1F3A", "#030A14"],
            "surface": "rgba(11, 31, 58, 0.84)",
            "surfaceBorder": "rgba(94, 168, 255, 0.22)",
            "textPrimary": "#EDF3FA",
            "textSecondary": "#8BA3C2",
            "accent": "#5EA8FF",
            "gridColor": "rgba(237, 243, 250, 0.055)",
            "cardRadius": "4px",
            "tone": "dark",
            "fontTone": "sans",
            "defaultBgmId": "pulse-minimal-120",
            "defaultBpm": 120,
            "motionStyle": "film_drift",
            "subtitleStyle": "cinematic_serif",
            "atmosphere": {
                "enabled": True,
                "vignette": True,
                "glow": True,
                "filmGrain": True,
                "halftone": False,
                "glowX": "52%",
                "glowY": "40%",
                "glowOpacity": 0.20,
                "vignetteOpacity": 0.58,
                "grainOpacity": 0.08,
            },
        },
    },
)
