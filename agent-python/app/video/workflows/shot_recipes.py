from __future__ import annotations

from typing import Any

# Single Source of Truth for Ordo Video Shot Recipe Cards (inspired by video-shotcraft).
# Zero external dependencies: every recipe compiles purely to HTML + SVG + Canvas + OrdoMotion.
SHOT_RECIPES: tuple[dict[str, Any], ...] = (
    {
        "id": "simulation_stage",
        "name": "动态物理仿真",
        "group": "动态演示",
        "requires_visual_stage": True,
        "best_for": "物理/交通/生物/粒子流/系统波浪等随时间演进的动态过程",
        "concept_summary": "全屏无边框 <svg>/<canvas> 跑真实随时间演进的物体、车流、粒子、波形或因果动画 + 镜头推拉；适合自然现象、物理/交通/技术机理。",
        "anatomy": (
            "用全屏无边框内联 `<svg viewBox=\"0 0 1920 920\">` 或 `<canvas>` 构建真实随时间 `t` 运动的实验场"
            "（如俯视公路 15 辆等距小车依次亮红刹车灯并向后传播冲击波、粒子流撞击瓶颈、波形/弹簧振荡）。"
        ),
        "motion": (
            "连续状态演化放进 `OrdoMotion.registerBackdrop`，配合 `OrdoMotion.camera('#world', { zoom, x, y })` 先特写诱因再拉远看全局；"
            "每个分句块只叠放 1–2 个极简浮动标注或实时读数，随 `localT` 精准出现与清场。"
        ),
        "anti_patterns": "严禁画任何带边框的 3–4 列文字卡片盒子；严禁整段静止不动或堆砌说明文字。",
    },
    {
        "id": "architecture_flow",
        "name": "系统拓扑与数据流",
        "group": "动态演示",
        "requires_visual_stage": True,
        "best_for": "软件架构、AI 编排流水线、网络协议、商业供应链与因果闭环",
        "concept_summary": "全屏分层拓扑节点 + 发光数据包沿路径流转 + 瓶颈/状态高亮；适合技术架构、商业链路与工作流拆解。",
        "anatomy": (
            "用全屏内联 `<svg viewBox=\"0 0 1920 920\">` 绘制 3–5 个清晰分层/拓扑节点与平滑曲线连线，"
            "用多个发光圆点/脉冲沿路径持续移动表示请求、资金或信息流转，并在关键节点标注吞吐/耗时指标。"
        ),
        "motion": (
            "底轨持续驱动数据包沿 SVG 路径流转；各分句通过 `OrdoMotion.camera` 聚焦当前讲解的节点或边，"
            "按 `localT` 触发高亮脉冲、流量积压变红（`var(--danger)`）或扩容分流恢复畅通（`var(--ok)`）。"
        ),
        "anti_patterns": "严禁退化成 3–4 个互不连通的静态文字方框；连线与数据流向必须真实运动且清晰可读。",
    },
    {
        "id": "geometry_proof",
        "name": "几何与坐标推演",
        "group": "动态演示",
        "requires_visual_stage": True,
        "best_for": "数学/算法直觉、经济学供需曲线、向量/矩阵变换、边际效应与几何拆解",
        "concept_summary": "3Blue1Brown 式坐标系网格、函数曲线形变、向量伸缩与面积阴影推演；适合底层原理与定量直觉。",
        "anatomy": (
            "用全屏内联 `<svg viewBox=\"0 0 1920 920\">` 构建精准坐标轴、刻度网格、函数曲线、可伸缩向量箭头"
            "或可拆分平移的几何面积块，配简洁数学符号/变量标签与动态参数读数。"
        ),
        "motion": (
            "坐标系网格、坐标轴、渐变 defs 与连续演进的函数曲线/面积填充统一只写 1 份放进 `OrdoMotion.registerBackdrop`（网格与刻度用 JS 循环生成），"
            "随全局时间 `t` 用 `OrdoMotion.drawStroke` 与插值平滑推进斜率、拐点、切线或面积变化；"
            "各分句块只放本句的轻量高亮引线、节点徽章或关键读数（`OrdoMotion.spring` 弹出），严禁把整张坐标系 SVG 在各分句里复制多遍。"
        ),
        "anti_patterns": "严禁只放静态公式文字或大段文字框；严禁在多个 `@ordo-cue` 里重复复制整张坐标系 SVG 或手写几十行静态网格 `<line>`；每一个概念转折必须由坐标/图形的几何形变直接呈现。",
    },
    {
        "id": "editorial_infographic",
        "name": "数据图表信息图",
        "group": "数据与推演",
        "requires_visual_stage": True,
        "best_for": "成本账本、营收拆解、占比瀑布条、榜单排行与历史趋势折线",
        "concept_summary": "Vox/经济学人式无框紧凑信息图：瀑布占比条、双折线、动态柱图占舞台 65%+，细引线直接标注图形。",
        "anatomy": (
            "主视觉图表（瀑布拆解条、双折线趋势图、横向排行柱或面积占比图）必须占满舞台 65%+ 核心区，"
            "用极细引线和 `var(--font-mono)` 大号数字直接指向图形节点或拐点。"
        ),
        "motion": (
            "主图表画布与坐标骨架放进 `OrdoMotion.registerBackdrop`（重复刻度/柱条用 JS 循环生成），数字用 `OrdoMotion.countTo` 滚动落定，柱体/瀑布段按时间分阶段错峰伸展；"
            "各分句块只叠加当前讲解项的轻量高亮脉冲与极简结论引线，严禁把整张图表 SVG 在每个分句里复制多遍。"
        ),
        "anti_patterns": "严禁画 3–4 个高度占满屏、顶部两行字中间一大片空白的「空心文字大卡片」。",
    },
    {
        "id": "strategy_matrix",
        "name": "策略象限与轨迹跃迁",
        "group": "数据与推演",
        "requires_visual_stage": True,
        "best_for": "定位取舍、旧策略 vs 新范式跃迁、博弈象限、高杠杆解与麦肯锡式分析",
        "concept_summary": "麦肯锡/哈佛商业评论级 2×2 精密坐标象限，核心标的点沿贝塞尔弧线跃迁并留下渐隐残影与实时读数。",
        "anatomy": (
            "用全屏无边框 `<svg viewBox=\"0 0 1920 920\">` 绘制 1px 发丝十字坐标轴与四象限极简角标，"
            "放置起点低效区坐标点与终点高杠杆区目标点，以细虚线/光轨连接跃迁路径并标注关键差值倍数。"
        ),
        "motion": (
            "坐标骨架与参考虚线放进 `OrdoMotion.registerBackdrop`，主节点随全局时间 `t` 沿平滑贝塞尔曲线从旧象限跃迁至高价值象限并留下 3–5 枚渐隐轨迹残影；"
            "各分句块仅叠放当前转折点的精简数据引线与象限定位角标。"
        ),
        "anti_patterns": "严禁退化成两列纯文字盒子或土味 VS 圆标；必须体现精密坐标系与连续位移轨迹。",
    },
    {
        "id": "precision_blueprint",
        "name": "精密工业剖面蓝图",
        "group": "数据与推演",
        "requires_visual_stage": True,
        "best_for": "硬核产品拆骨、瑞士钟表式精密结构、建筑剖面、芯片/机械内部机理与公差解析",
        "concept_summary": "CAD / 建筑剖面图风格：精密同心几何线框、尺寸双箭头标注（dimension lines）、剖面斜线与微距缩放检视。",
        "anatomy": (
            "用全屏 `<svg viewBox=\"0 0 1920 920\">` 构建精密同心圆/正交剖面结构线框，配 `0.8px–1px` 尺寸标注双箭头、十字准星、角度刻度与等宽工程编号。"
        ),
        "motion": (
            "主结构线框放进 `OrdoMotion.registerBackdrop` 并随 `t` 逐层描边装配（`drawStroke`）或缓慢旋转啮合，"
            "配合 `OrdoMotion.camera` 对关键构件做微距局部缩放检视，分句块仅叠放对应构件的工程引线标注。"
        ),
        "anti_patterns": "严禁画粗糙简笔画或大圆角彩色块；线条必须锐利、对称、具备真实工业图纸秩序感。",
    },
    {
        "id": "radial_data_sculpt",
        "name": "数据雕塑与声波谱",
        "group": "数据与推演",
        "requires_visual_stage": True,
        "best_for": "宏观指标占比、能量/信号频谱、心理情绪波动、周期共振与现代艺术感数据表达",
        "concept_summary": "Bloomberg / 现代艺术展风格：同心弧形仪表环、多相干涉正弦声波或热力点阵矩阵随节奏律动。",
        "anatomy": (
            "用全屏 `<canvas>` 或 `<svg viewBox=\"0 0 1920 920\">` 居中构建 3–6 层同心细弧线进度环或平滑多相干涉波形，"
            "中心放置极大留白的核心大数字（`var(--font-mono)`）与单一主题强调色高光弧段。"
        ),
        "motion": (
            "波形相位与弧线伸缩放进 `OrdoMotion.registerBackdrop` 随 `t` 持续呼吸演化，数字通过 `OrdoMotion.countTo` 平滑落定；"
            "各分句仅点亮对应波段/弧环并浮现极简读数标签。"
        ),
        "anti_patterns": "严禁使用彩虹渐变色环或杂乱的仪表盘小卡片；全屏保持单一强调色与 40%+ 留白。",
    },
    {
        "id": "timeline_journey",
        "name": "时间长河与路线演进",
        "group": "叙事与纪实",
        "requires_visual_stage": True,
        "best_for": "历史演进、技术代际变迁、事件复盘、成长路线图与里程碑因果链",
        "concept_summary": "纪录片式横向时间轴/空间路线推进，配合镜头沿节点平移聚焦与时代刻度切换；适合历史与复盘。",
        "anatomy": (
            "用宽幅内联 `<svg viewBox=\"0 0 1920 920\">` 铺设横向主时间轴/折线里程碑轨道与年代刻度，"
            "每个关键节点带图标/徽章、年份大号等宽数字与极简事件标签，重要转折点向上下展开视觉呼出线。"
        ),
        "motion": (
            "横向主时间轴与节点轨道只写 1 份放进 `OrdoMotion.registerBackdrop`，时间游标沿主轨平滑前进并点亮已过路径（`drawStroke`），配合 `OrdoMotion.camera` 沿时间轴横向轻缓跟拍；"
            "各分句块只叠放当前里程碑的轻量放大标牌或因果提示，严禁把整条时间轴 SVG 复制到每个分句。"
        ),
        "anti_patterns": "严禁把时间轴硬塞成 4 列竖长文字卡片；必须体现连续流动的时间方向感与节点递进。",
    },
    {
        "id": "archival_dossier",
        "name": "档案卷宗推镜",
        "group": "叙事与纪实",
        "requires_visual_stage": True,
        "best_for": "深度调查、商业史复盘、一手文献/报告拆解、真凭实据揭秘与纪实解说",
        "concept_summary": "Vox / Johnny Harris 招牌纪录片镜头：微斜透视的一手档案页慢推 + 荧光笔扫画重点 + 圆形红圈锁定证据。",
        "anatomy": (
            "舞台呈现一张干净的微斜透视刊物/档案文书底页（零圆角、1px 边框、顶部编号/日期栏 + 精炼摘录行），"
            "核心证据词句上方叠加可扫画高亮带与极细圆形焦点圈注。"
        ),
        "motion": (
            "档案底页放进 `OrdoMotion.registerBackdrop` 随 `t` 做极慢电影推镜（`zoom 1.0→1.07`），"
            "在关键分句用 `OrdoMotion.highlightSweep` 扫亮核心证据句并以 `drawStroke` 画出圆圈/引线批注。"
        ),
        "anti_patterns": "严禁堆满密密麻麻看不清的长段落；摘录正文保持大字号精简 3–4 行，留出清晰视觉焦点。",
    },
    {
        "id": "spatial_map_trace",
        "name": "等高线与轨迹推演",
        "group": "叙事与纪实",
        "requires_visual_stage": True,
        "best_for": "地缘商业扩张、历史迁徙路线、供应链地理格局、战略版图与空间演化叙事",
        "concept_summary": "Johnny Harris 纪录片地图美学：极简地形等高线（drawContourLines）+ 动态虚线光轨描边 + 盖章式地标刻度。",
        "anatomy": (
            "底层用全屏 `<canvas>` 调用 `OrdoMotion.drawContourLines` 绘制精细地理等高线与经纬十字刻度，"
            "上层 `<svg>` 绘制 2–4 个关键坐标节点与平滑弧形虚线轨迹，配等宽经纬坐标与简洁地标名。"
        ),
        "motion": (
            "等高线底图缓慢呼吸流动，主路径在 `OrdoMotion.registerBackdrop` 中用 `drawStroke` 从起点向终点依次推进点亮；"
            "各分句在对应节点处弹出脉冲扩散环与极简盖章式标签。"
        ),
        "anti_patterns": "严禁画五颜六色的卡通地图或粗糙手绘涂鸦；全屏坚持单色克制等高线 + 单一高亮轨迹线。",
    },
    {
        "id": "editorial_spread",
        "name": "刊物跨页网格",
        "group": "刊物与排印",
        "requires_visual_stage": False,
        "best_for": "深度评论、核心论点对比、商业刊物专题、杂志风概念拆解与高雅综述",
        "concept_summary": "Monocle / Ink Press 杂志跨页：零圆角 1px 发丝线不对称网格、巨型衬线序号（01/02）、权威主标与单色重点。",
        "anatomy": (
            "整个舞台以 `1px` 发丝水平/垂直线划分为不对称刊物双栏（左窄序号与微标签、右宽权威主标题与 1 个核心几何焦距块），"
            "所有元素零圆角（`border-radius: 0`），保留 45%+ 纯粹留白。"
        ),
        "motion": (
            "1px 网格线随 `t` 平滑伸展定格，巨型序号与标题以克制遮罩滑入或柔焦显现，关键短语以单一主题强调色点亮。"
        ),
        "anti_patterns": "严禁做成厚重圆角卡片或塞满小字的多列表格；每屏文字克制精炼，全靠网格比例与留白立住奢感。",
    },
    {
        "id": "cinematic_chapter",
        "name": "电影宽幕定场卡",
        "group": "刊物与排印",
        "requires_visual_stage": False,
        "best_for": "影片开篇定调、大章节转场、核心反转揭幕、高定品牌宣言与片尾余韵收束",
        "concept_summary": "Remocn / A24 电影定场卡：左上栏目标（Eyebrow）+ 右上时间码编号 + 遮罩对向切入巨型标题与上下宽幕呼吸留白。",
        "anatomy": (
            "顶部左右分别置放极简等宽微标签（章节名 + `CH.01 / 00:00` 时间码），中央为极宽字距的巨型对齐标题与 1px 短横线，"
            "背景叠加克制微光或极淡散景光斑，严禁堆砌多余装饰。"
        ),
        "motion": (
            "主副标题沿中轴线以干净的 `overflow: hidden` 遮罩上下对向切入落定（`easeOutExpo`），微标签与细横线轻柔淡入，节奏沉稳有力。"
        ),
        "anti_patterns": "严禁加花哨粒子爆炸、荧光描边或廉价旋转特效；宁少勿多，追求 A24/Apple 电影片头克制感。",
    },
    {
        "id": "kinetic_typo",
        "name": "全屏大字快剪",
        "group": "刊物与排印",
        "requires_visual_stage": False,
        "best_for": "黄金开篇钩子、反常识宣言、震撼大数字揭晓、观点金句收尾",
        "concept_summary": "Apple 发布会式巨型动态排版画布（88–148px 粗体、超大对比数字、反色色块揭示、利落切幕）。",
        "anatomy": (
            "整个 1920×920 舞台即巨型排版海报：主标题/核心数字 88–156px 粗体居中或黄金分割构图，"
            "搭配极简几何标线、反色高亮色块、角标序号与大面积呼吸留白。"
        ),
        "motion": (
            "随每句字幕时间点利落切幕：缩放撞击（`easeOutBack`/`spring`）、横向错位滑入、关键词荧光反色揭示或超大数字跳变，"
            "节奏干净脆爽，不拖泥带水。"
        ),
        "anti_patterns": "严禁套外框卡片盒子；严禁在一屏堆超过 20 个小字破坏巨型排版冲击力。",
    },
    {
        "id": "quote_spotlight",
        "name": "金句聚光引语",
        "group": "刊物与排印",
        "requires_visual_stage": False,
        "best_for": "开篇定调金句、名人名言、书籍原句摘录、思想反转宣言与情绪收尾",
        "concept_summary": "舞台聚光灯下的巨型引语排印：装饰引号、柔和径向光束、细分割线与出处落款，营造书页/剧院级仪式感。",
        "anatomy": (
            "舞台中央布置大号装饰性引号或细竖线，核心引语以 56–84px 衬线/粗体分 2–3 行错落排布，"
            "下方配细短横线与作者/出处小字落款，背景叠加柔和聚光径向光晕与微尘。"
        ),
        "motion": (
            "聚光灯随 `t` 轻微呼吸移动，引语逐行/逐短语柔焦浮现（`OrdoMotion.easeOutCubic`），"
            "关键核心词在重音时刻被主题强调色（`var(--accent)`）点亮。"
        ),
        "anti_patterns": "严禁套用圆角方框卡片把金句关进盒子里；严禁单屏堆超过 35 字破坏呼吸感。",
    },
    {
        "id": "poetic_atmosphere",
        "name": "情绪意境微景",
        "group": "情绪与光影",
        "requires_visual_stage": True,
        "best_for": "情感共鸣、深夜独白、人生哲思、治愈系晚安文案与氛围感短片",
        "concept_summary": "全屏电影氛围光影：缓慢飘升的白烟丝带、微光浮尘粒子、水波/剪影意象与大留白诗意标题；严禁任何图表或卡片框。",
        "anatomy": (
            "用全屏 `<canvas>` 或无框 `<svg>` 构建单一纯粹的意象舞台（如缓慢上升并渐散的白烟 `OrdoMotion.drawSmokeRibbon`、"
            "漂浮微光粒子 `createParticleField`、雨丝波纹、远山剪影或暖光灯影），四周留出 60%+ 呼吸暗调/留白空间。"
        ),
        "motion": (
            "持续流动的烟雾、粒子与径向微光放进 `OrdoMotion.registerBackdrop`，配合极克制的缓推镜头与虚实拉焦（`OrdoMotion.focusBlur`）；"
            "每个分句只在中上部以大留白衬线短词轻量浮现，严禁堆叠信息标签或统计数字。"
        ),
        "anti_patterns": "严禁出现任何图表、进度条、列表卡片、科技网格或拥挤小字；画面必须克制、安静、有余韵。",
    },
    {
        "id": "optical_light_field",
        "name": "光学景深与光场",
        "group": "情绪与光影",
        "requires_visual_stage": True,
        "best_for": "高定片头、意识流转场、抽象哲思、科技发布光影序幕与情绪高潮定格",
        "concept_summary": "借鉴 video-shotcraft 光场切幕：Canvas 丁达尔光束（drawLightBeam）+ 焦外散景光斑（drawBokehField）+ 虚实拉焦排印。",
        "anatomy": (
            "用全屏 `<canvas>` 叠加斜向丁达尔光束与多层柔和焦外散景光斑，中央极简排布 1 组高对比大字与极细光学标尺刻度，全屏保持 55%+ 留白。"
        ),
        "motion": (
            "丁达尔光束与散景光斑在 `OrdoMotion.registerBackdrop` 中随 `t` 缓慢漂移呼吸；"
            "各分句通过 `OrdoMotion.focusBlur` 完成由虚入实的电影镜头拉焦切换。"
        ),
        "anti_patterns": "严禁做成高饱和迪厅光效或杂乱炫光；光场必须柔和、低饱和、单色克制。",
    },
    {
        "id": "code_terminal",
        "name": "代码与终端演示",
        "group": "软件与实操",
        "requires_visual_stage": False,
        "best_for": "编程/AI 工具教学、Prompt/配置对比、API 调用演示、命令行与报错排障",
        "concept_summary": "极简代码编辑器/终端窗口：逐行敲击高亮、Diff 增删对比、执行输出卡片弹出；适合技术实操与 AI 教程。",
        "anatomy": (
            "舞台中央呈现高质感无冗余 chrome 的代码编辑器或终端面板（宽度占舞台 75–85%），使用 `var(--font-mono)` 等宽字体，"
            "展示 5–10 行核心代码/命令/Prompt，支持行号、红绿 Diff 对比条与下方实时输出终端栏。"
        ),
        "motion": (
            "随 `localT` 逐行滑入/打字机揭示（按字符截断，禁止 CSS 动画），高亮聚焦当前讲解代码行并柔化其余行，"
            "执行瞬间弹出绿色成功指标（如耗时/Token 降幅）或清晰报错定位标记。"
        ),
        "anti_patterns": "严禁塞进密密麻麻 30 行看不清的小字代码；每屏最多 6–10 行精炼核心语句，字号 >= 26px。",
    },
    {
        "id": "ui_mockup",
        "name": "产品界面微演示",
        "group": "软件与实操",
        "requires_visual_stage": False,
        "best_for": "产品评测、AI 应用操作演示、工作流实操、对话框/搜索框/仪表盘交互演示",
        "concept_summary": "模拟手机/网页/对话框精简界面 + 矢量光标移动点击与实时状态反馈；适合工具教学与功能演示。",
        "anatomy": (
            "在舞台中央绘制干净的极简产品窗口骨架（如浏览器/聊天对话流/手机框/操作工作台，只画核心交互区不画杂乱假按钮），"
            "配一枚高对比度矢量指针光标与浮动操作提示标签。"
        ),
        "motion": (
            "矢量光标随 `localT` 按缓动轨迹平滑移向目标按钮/输入框，触发点击波纹（SVG 圆环扩散）与界面状态切换"
            "（如输入文字显现、结果列表展开、状态徽章从处理中变为完成），可叠加局部微放大运镜。"
        ),
        "anti_patterns": "严禁做成静态表单截图；必须有明确的光标交互/点击反馈与前后状态变化。",
    },
    {
        "id": "anatomy_exploded",
        "name": "层次拆解透视",
        "group": "动态演示",
        "requires_visual_stage": True,
        "best_for": "产品内部结构剖析、AI/软件分层栈、商业模式拆骨、概念多层嵌套原理",
        "concept_summary": "等距分层爆炸透视图：3–5 层几何薄片沿纵轴平稳拉开间距，细引线直指核心层并逐层高亮拆解。",
        "anatomy": (
            "用全屏 `<svg viewBox=\"0 0 1920 920\">` 绘制 3–5 层等距菱形/平行四边形透视薄片（自下而上堆叠），"
            "每层带清晰图标或结构纹路，右侧用极细水平引线连接简洁层名与核心作用短语。"
        ),
        "motion": (
            "先以紧凑叠合态入场，随后沿 Y 轴平稳「爆炸拉开」露出各层内部结构；"
            "各分句依次将当前讲解层高亮上浮并柔化其余层，展示层间数据或能量垂直穿透路径。"
        ),
        "anti_patterns": "严禁画成平面堆叠的横条表格或空心文字块；必须体现清晰的等距立体透视与层间拉开动效。",
    },
)

SHOT_RECIPES_BY_ID: dict[str, dict[str, Any]] = {r["id"]: r for r in SHOT_RECIPES}
CONCRETE_VISUAL_MODES: tuple[str, ...] = tuple(r["id"] for r in SHOT_RECIPES)
VALID_VISUAL_MODES: tuple[str, ...] = ("auto", *CONCRETE_VISUAL_MODES)
STAGE_REQUIRED_VISUAL_MODES: tuple[str, ...] = tuple(
    r["id"] for r in SHOT_RECIPES if r.get("requires_visual_stage")
)


def normalize_visual_mode(val: Any) -> str:
    clean = str(val or "").strip().lower()
    return clean if clean in VALID_VISUAL_MODES else "auto"


def is_concrete_visual_mode(val: Any) -> bool:
    return str(val or "").strip().lower() in SHOT_RECIPES_BY_ID


def build_storyboard_recipe_enum() -> str:
    return " | ".join(f'"{rid}"' for rid in CONCRETE_VISUAL_MODES)


def build_concept_recipe_catalog() -> str:
    lines = [f"{len(SHOT_RECIPES)} 种官方镜头配方卡（visualMode，全部严禁空心文字大卡片）："]
    for idx, r in enumerate(SHOT_RECIPES, start=1):
        lines.append(f"{idx}. `{r['id']}`（{r['group']}·{r['name']}）：{r['concept_summary']}")
    return "\n".join(lines)


def build_scene_recipe_rule(mode: str) -> str:
    clean = str(mode or "").strip().lower()
    recipe = SHOT_RECIPES_BY_ID.get(clean)
    if recipe is None:
        return (
            "【按段自由镜头舞台（严禁空心文字卡片）】\n"
            "- 根据本段 visualStage 优先使用全屏 `<svg>`/`<canvas>` 动态演进、系统拓扑流、手绘逐笔草图、全屏大字快剪、左右对照、代码终端或无框信息图，配合 `OrdoMotion.camera` 运镜。\n"
            "- **绝对禁止**偷懒把 3–4 个步骤塞进 3–4 个并排空心文字大卡片里！"
        )
    return (
        f"【本段镜头配方：{recipe['name']}（{recipe['id']} · {recipe['group']}）】\n"
        f"- 画面结构：{recipe['anatomy']}\n"
        f"- 动效招式：{recipe['motion']}\n"
        f"- 严禁踩坑：{recipe['anti_patterns']}"
    )
