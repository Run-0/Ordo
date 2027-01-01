from __future__ import annotations

from typing import Any

from app.video.styles.builtins_cinema_pack import CINEMA_PACK_STYLES

CORE_BUILTIN_STYLES: tuple[dict[str, Any], ...] = (
    {
        "slug": "ordo-swiss-cinema",
        "name": "深空金融终端",
        "description": "午夜深石板蓝底 + 琥珀金焦点 + 锐利排印，适合仿真实验、商业洞察与发布会质感。",
        "visibility": "system",
        "sourceType": "builtin",
        "compiledStyleMarkdown": """# Ordo Style Spec: 深空金融终端 (ordo-swiss-cinema)

## 1. 材质与空间层次
- 使用 `var(--bg)` → `var(--bg-2)` → `var(--bg-3)` 午夜深石板蓝渐变底 + 极淡参考标尺线 `var(--grid)` + 克制径向微光。
- 配色与材质自由服务于本段画法（全屏动态仿真舞台、手绘白板、大字快剪或无框信息图），不要强行套进方框卡片。

## 2. 配色逻辑
- 背景渐变：`#0B1221` → `#162238` → `#090E1A`
- 主文字与主线条：`#F8FAFC`（`var(--ink)`），次级标注：`#94A3B8`（`var(--muted)`）
- 唯一强调色：信号琥珀金 `#F59E0B`（`var(--accent)`）

## 3. 字体与排印
- 标题使用 `var(--font-sans)` 700–800，数字与刻度使用 `var(--font-mono)` 700；保持大留白与强视觉层级。

## 4. 运动与镜头
- 使用 `OrdoMotion.easeOutQuart` / `OrdoMotion.spring` 与 `OrdoMotion.camera` 平滑推拉，禁止静止超过 1.0 秒。

## 5. 反廉价与反空心卡片禁令
- 严禁画 3–4 个并排空心文字卡片框敷衍画面；禁止纯黑 `#000000` 死底、禁止彩虹渐变、禁止重写 `:root` 变量。""",
        "meta": {
            "category": "tech",
            "bgStops": ["#0B1221", "#162238", "#090E1A"],
            "surface": "rgba(24, 35, 56, 0.88)",
            "surfaceBorder": "rgba(148, 163, 184, 0.22)",
            "textPrimary": "#F8FAFC",
            "textSecondary": "#CBD5E1",
            "accent": "#F59E0B",
            "gridColor": "rgba(148, 163, 184, 0.08)",
            "cardRadius": "16px",
            "tone": "dark",
            "fontTone": "sans",
            "defaultBgmId": "pulse-minimal-120",
            "defaultBpm": 120,
            "motionStyle": "swiss_snap",
        },
    },
    {
        "slug": "ordo-paper-explainer",
        "name": "经济学人暖纸",
        "description": "暖米白纸感底色 + 深墨笔触与排印 + 朱砂红重点标注，极配手绘白板、刊物图解与叙事。",
        "visibility": "system",
        "sourceType": "builtin",
        "compiledStyleMarkdown": """# Ordo Style Spec: 经济学人暖纸 (ordo-paper-explainer)

## 1. 材质与空间层次
- 使用 `var(--bg)` → `var(--bg-2)` → `var(--bg-3)` 暖米白纸感渐变底 + 极浅点阵或纸纹底格 `var(--grid)`。
- 天然契合手绘笔迹、无框杂志信息图、物理示意图与优雅大字，无需用网页卡片边框分隔。

## 2. 配色逻辑
- 背景渐变：`#FBF8F1` → `#F4EDE0` → `#EFE6D5`
- 主文字与墨线：`#1C1917`（深墨黑 `var(--ink)`），次级笔触：`#57534E`（`var(--muted)`）
- 唯一强调色：朱砂红 `#DC2626`（`var(--accent)`）

## 3. 字体与排印
- 标题使用 `var(--font-display)`（衬线刊物感），数据使用 `var(--font-mono)`，严禁浅底用白字。

## 4. 运动与镜头
- 舒缓阻尼 `OrdoMotion.easeOutQuart` + `OrdoMotion.drawStroke` 逐笔书写与 `OrdoMotion.highlightSweep` 荧光笔扫过。

## 5. 反廉价与反空心卡片禁令
- 严禁并排空心文字盒子、禁止刺眼纯白 `#FFFFFF` 死底、禁止霓虹发光、禁止重写 `:root` 变量。""",
        "meta": {
            "category": "paper",
            "bgStops": ["#FBF8F1", "#F4EDE0", "#EFE6D5"],
            "surface": "rgba(255, 253, 248, 0.94)",
            "surfaceBorder": "rgba(28, 25, 23, 0.14)",
            "textPrimary": "#1C1917",
            "textSecondary": "#57534E",
            "accent": "#DC2626",
            "gridColor": "rgba(120, 113, 108, 0.10)",
            "cardRadius": "12px",
            "tone": "light",
            "fontTone": "serif",
            "defaultBgmId": "warm-study-96",
            "defaultBpm": 96,
            "motionStyle": "paper_slide",
        },
    },
    {
        "slug": "ordo-data-brief",
        "name": "工程蓝图暗格",
        "description": "哑光深石墨工程底 + 细密坐标网格 + 薄荷绿动态信号与轨迹，极配物理/系统机制仿真。",
        "visibility": "system",
        "sourceType": "builtin",
        "compiledStyleMarkdown": """# Ordo Style Spec: 工程蓝图暗格 (ordo-data-brief)

## 1. 材质与空间层次
- 使用 `var(--bg)` → `var(--bg-2)` → `var(--bg-3)` 哑光深石墨底 + 精准坐标细格 `var(--grid)`。
- 舞台直接承载全屏 SVG/Canvas 物理模拟、信号脉冲、节点链路与实时轨迹曲线，避免用大块文字卡片占屏。

## 2. 配色逻辑
- 背景渐变：`#111318` → `#181C24` → `#0E1015`
- 主文字与主线条：`#F3F4F6`（`var(--ink)`），次级刻度：`#9CA3AF`（`var(--muted)`）
- 唯一强调色：电光薄荷绿 `#10B981`（`var(--accent)`），异常/冲击可用 `var(--danger)`

## 3. 字体与排印
- 数值、参数与坐标轴使用 `var(--font-mono)` 700；中文标题使用 `var(--font-sans)` 700。

## 4. 运动与镜头
- 利落收敛 `OrdoMotion.easeOutExpo` + `OrdoMotion.camera` 镜头推拉与连续粒子/信号流动。

## 5. 反廉价与反空心卡片禁令
- 严禁 3–4 个并排空心文字卡片替代真正的动态机制演示；禁止纯黑 `#000000` 死底、禁止重写 `:root` 变量。""",
        "meta": {
            "category": "tech",
            "bgStops": ["#111318", "#181C24", "#0E1015"],
            "surface": "rgba(25, 30, 41, 0.90)",
            "surfaceBorder": "rgba(16, 185, 129, 0.28)",
            "textPrimary": "#F3F4F6",
            "textSecondary": "#9CA3AF",
            "accent": "#10B981",
            "gridColor": "rgba(255, 255, 255, 0.06)",
            "cardRadius": "14px",
            "tone": "dark",
            "fontTone": "sans",
            "defaultBgmId": "data-drive-128",
            "defaultBpm": 128,
            "motionStyle": "data_snap",
        },
    },
    {
        "slug": "ordo-apple-light",
        "name": "极简苹果纯白",
        "description": "冷陶瓷浅灰白极净底 + 深炭黑大字与极简矢量 + 科技蓝焦点，类似 Apple 发布会质感。",
        "visibility": "system",
        "sourceType": "builtin",
        "compiledStyleMarkdown": """# Ordo Style Spec: 极简苹果纯白 (ordo-apple-light)

## 1. 材质与空间层次
- 使用 `var(--bg)` → `var(--bg-2)` → `var(--bg-3)` 冷灰白柔和过渡底，大面积呼吸留白、极少装饰线。
- 极配全屏大字快剪、极简几何演示舞台与干净产品图解，画面干净利落不堆砌边框。

## 2. 配色逻辑
- 背景渐变：`#F5F5F7` → `#FFFFFF` → `#ECEEF2`
- 主文字与线条：`#1D1D1F`（深炭黑 `var(--ink)`），次级文字：`#6E6E73`（`var(--muted)`）
- 唯一强调色：科技蓝 `#0071E3`（`var(--accent)`）

## 3. 字体与排印
- 超大号无衬线字重对比 `var(--font-sans)` 700–800 + 紧凑字距，数据使用 `var(--font-mono)`。

## 4. 运动与镜头
- 丝滑物理弹簧 `OrdoMotion.spring` 与克制缩放推镜 `OrdoMotion.camera`，禁止杂乱闪烁。

## 5. 反廉价与反空心卡片禁令
- 严禁空心文字方框堆砌、禁止粗黑边框与杂乱多色、禁止重写 `:root` 变量。""",
        "meta": {
            "category": "tech",
            "bgStops": ["#F5F5F7", "#FFFFFF", "#ECEEF2"],
            "surface": "rgba(255, 255, 255, 0.96)",
            "surfaceBorder": "rgba(29, 29, 31, 0.10)",
            "textPrimary": "#1D1D1F",
            "textSecondary": "#6E6E73",
            "accent": "#0071E3",
            "gridColor": "rgba(29, 29, 31, 0.045)",
            "cardRadius": "22px",
            "tone": "light",
            "fontTone": "sans",
            "defaultBgmId": "pulse-minimal-120",
            "defaultBpm": 120,
            "motionStyle": "apple_glide",
        },
    },
    {
        "slug": "ordo-editorial-poster",
        "name": "高对比杂志海报",
        "description": "炭墨暗底 + 象牙白巨型标题 + 信号橘红强撞色，极配全屏大字快剪与锐利观点。",
        "visibility": "system",
        "sourceType": "builtin",
        "compiledStyleMarkdown": """# Ordo Style Spec: 高对比杂志海报 (ordo-editorial-poster)

## 1. 材质与空间层次
- 使用 `var(--bg)` → `var(--bg-2)` → `var(--bg-3)` 哑光炭墨底，强调瑞士平面几何分割线与极强明暗反差。
- 天然适合全屏大字快剪、巨型数字撞击与无框平面图形揭示，像海报封面一样直给重点。

## 2. 配色逻辑
- 背景渐变：`#141416` → `#1D1D21` → `#0E0E10`
- 主文字与粗线条：`#F5F2EB`（暖象牙白 `var(--ink)`），次级标注：`#A8A29E`（`var(--muted)`）
- 唯一强调色：信号橘红 `#FF4D00`（`var(--accent)`）

## 3. 字体与排印
- 超大标题与细小标注形成强烈比例反差，一屏只打一个视觉爆点。

## 4. 运动与镜头
- 利落切入 `OrdoMotion.easeOutExpo` + 干脆的遮罩揭示与反色强调。

## 5. 反廉价与反空心卡片禁令
- 严禁圆滚滚网页卡片与空心多列仪表盘、禁止发光阴影、禁止重写 `:root` 变量。""",
        "meta": {
            "category": "creative",
            "bgStops": ["#141416", "#1D1D21", "#0E0E10"],
            "surface": "rgba(32, 32, 37, 0.92)",
            "surfaceBorder": "rgba(245, 242, 235, 0.18)",
            "textPrimary": "#F5F2EB",
            "textSecondary": "#A8A29E",
            "accent": "#FF4D00",
            "gridColor": "rgba(245, 242, 235, 0.06)",
            "cardRadius": "8px",
            "tone": "dark",
            "fontTone": "sans",
            "defaultBgmId": "data-drive-128",
            "defaultBpm": 128,
            "motionStyle": "poster_cut",
        },
    },
    {
        "slug": "ordo-warm-film",
        "name": "复古胶片纪实",
        "description": "暖深棕黑暗房底 + 奶油米色排印与手绘线条 + 复古赭金光影，适合故事纪实与历史演进。",
        "visibility": "system",
        "sourceType": "builtin",
        "compiledStyleMarkdown": """# Ordo Style Spec: 复古胶片纪实 (ordo-warm-film)

## 1. 材质与空间层次
- 使用 `var(--bg)` → `var(--bg-2)` → `var(--bg-3)` 暖暗房深棕黑渐变，搭配极克制的胶片画幅标线。
- 极配时间河演进、动态场景模拟、复古手绘草图与纪录片字幕感大字。

## 2. 配色逻辑
- 背景渐变：`#1A1614` → `#26201C` → `#13100E`
- 主文字与线条：`#F4EBDD`（奶油米白 `var(--ink)`），次级文字：`#B8A99A`（`var(--muted)`）
- 唯一强调色：复古赭金 `#D99B52`（`var(--accent)`）

## 3. 字体与排印
- 标题使用 `var(--font-display)` 营造纪录片厚重感，年份与刻度使用 `var(--font-mono)`。

## 4. 运动与镜头
- 沉稳缓慢推镜 `OrdoMotion.camera` 与柔和路径描绘 `OrdoMotion.drawStroke`。

## 5. 反廉价与反空心卡片禁令
- 严禁 SaaS 风格空心卡片网格、禁止荧光霓虹色、禁止重写 `:root` 变量。""",
        "meta": {
            "category": "cinema",
            "bgStops": ["#1A1614", "#26201C", "#13100E"],
            "surface": "rgba(41, 34, 29, 0.88)",
            "surfaceBorder": "rgba(217, 155, 82, 0.24)",
            "textPrimary": "#F4EBDD",
            "textSecondary": "#B8A99A",
            "accent": "#D99B52",
            "gridColor": "rgba(244, 235, 221, 0.055)",
            "cardRadius": "12px",
            "tone": "dark",
            "fontTone": "serif",
            "defaultBgmId": "warm-study-96",
            "defaultBpm": 96,
            "motionStyle": "film_drift",
            "atmosphere": {
                "enabled": True,
                "vignette": True,
                "filmGrain": True,
                "glow": False,
                "halftone": False,
                "vignetteOpacity": 0.48,
                "grainOpacity": 0.13,
            },
        },
    },
    {
        "slug": "ordo-fresh-studio",
        "name": "清爽薄荷浅绿",
        "description": "雾白浅青底色 + 深森林绿字色与清晰笔触 + 翠绿荧光高亮，极配手绘白板与轻盈科普。",
        "visibility": "system",
        "sourceType": "builtin",
        "compiledStyleMarkdown": """# Ordo Style Spec: 清爽薄荷浅绿 (ordo-fresh-studio)

## 1. 材质与空间层次
- 使用 `var(--bg)` → `var(--bg-2)` → `var(--bg-3)` 雾白浅青渐变底 + 细腻点阵底格 `var(--grid)`。
- 极配手绘白板笔记、清晰步骤图示、轻快动态示意与明快大字排版。

## 2. 配色逻辑
- 背景渐变：`#F2F7F5` → `#E7F1ED` → `#DCEAE4`
- 主文字与墨线：`#132A24`（深森林绿 `var(--ink)`），次级标注：`#4B6860`（`var(--muted)`）
- 唯一强调色：翠绿 `#059669`（`var(--accent)`）

## 3. 字体与排印
- 标题清晰饱满 `var(--font-sans)` 700，重点词可用半透明荧光高亮条扫过强调。

## 4. 运动与镜头
- 轻快流畅 `OrdoMotion.easeOutCubic` + `OrdoMotion.drawStroke` 与 `OrdoMotion.highlightSweep`。

## 5. 反廉价与反空心卡片禁令
- 严禁空心多列文字卡片、禁止暗黑厚重块、禁止浅底写白字、禁止重写 `:root` 变量。""",
        "meta": {
            "category": "creative",
            "bgStops": ["#F2F7F5", "#E7F1ED", "#DCEAE4"],
            "surface": "rgba(255, 255, 255, 0.94)",
            "surfaceBorder": "rgba(19, 42, 36, 0.12)",
            "textPrimary": "#132A24",
            "textSecondary": "#4B6860",
            "accent": "#059669",
            "gridColor": "rgba(19, 42, 36, 0.06)",
            "cardRadius": "18px",
            "tone": "light",
            "fontTone": "sans",
            "defaultBgmId": "warm-study-96",
            "defaultBpm": 96,
            "motionStyle": "fresh_pop",
        },
    },
)

BUILTIN_STYLES: tuple[dict[str, Any], ...] = (*CORE_BUILTIN_STYLES, *CINEMA_PACK_STYLES)
BUILTIN_STYLES_BY_SLUG: dict[str, dict[str, Any]] = {s["slug"]: s for s in BUILTIN_STYLES}


def get_builtin_style(slug: str | None) -> dict[str, Any]:
    key = str(slug or "").strip()
    return BUILTIN_STYLES_BY_SLUG.get(key, BUILTIN_STYLES[0])


def recommend_builtin_style_slug(topic: str, hint: str = "") -> str:
    """Heuristically picks the best-fitting built-in visual theme slug for a topic."""
    blob = f"{topic or ''} {hint or ''}".lower()
    if any(k in blob for k in ("深夜", "晚安", "忧郁", "孤独", "治愈", "情感", "相遇", "陪伴", "独白", "失眠", "共鸣")):
        return "ordo-midnight-poem"
    if any(k in blob for k in ("王家卫", "港风", "爱情", "遗憾", "都市", "霓虹", "怀旧", "电影感", "和好")):
        return "ordo-wong-cinema"
    if any(k in blob for k in ("水墨", "国风", "古风", "诗词", "国学", "禅", "东方", "道家", "庄子", "书法")):
        return "ordo-ink-wash"
    if any(k in blob for k in ("数学", "微积分", "线性代数", "几何", "物理", "定理", "推导", "公式", "黑板", "课堂")):
        return "ordo-chalk-board"
    if any(k in blob for k in ("赛博", "黑客", "未来", "科幻", "游戏", "显卡", "算力", "agent", "ai工具")):
        return "ordo-cyber-neon"
    if any(k in blob for k in ("报纸", "调查", "档案", "内幕", "丑闻", "商业史", "崩盘", "危机")):
        return "ordo-vintage-press"
    if any(k in blob for k in ("手账", "小红书", "日常", "清单", "护肤", "旅行", "穿搭", "生活", "温馨")):
        return "ordo-cream-journal"
    if any(k in blob for k in ("iphone", "苹果", "apple", "评测", "数码", "手机", "产品", "设计", "体验", "极简", "saas", "app")):
        return "ordo-apple-light"
    if any(k in blob for k in ("redis", "架构", "算法", "源码", "协议", "数据库", "芯片", "模型原理", "代码", "api", "并发", "tcp", "gpu", "llm")):
        return "ordo-data-brief"
    if any(k in blob for k in ("历史", "故事", "人物", "传记", "十年", "兴衰", "泡沫", "案例", "纪录", "年代", "复盘")):
        return "ordo-warm-film"
    if any(k in blob for k in ("学习", "效率", "习惯", "笔记", "费曼", "健康", "睡眠", "职场", "自律", "方法论", "干货")):
        return "ordo-fresh-studio"
    if any(k in blob for k in ("反常识", "真相", "谎言", "颠覆", "为什么", "误区", "暴论", "本质", "陷阱")):
        return "ordo-editorial-poster"
    if any(k in blob for k in ("心理", "人文", "社会", "经济", "认知", "哲学", "博弈", "行为", "读书")):
        return "ordo-paper-explainer"
    return "ordo-swiss-cinema"
