-- Ordo V2 Video Engine V14: de-cardify built-in visual styles into pure palette/material/motion specs supporting all 4 non-card visual modes

UPDATE video_styles
SET description = '午夜深石板蓝底 + 琥珀金焦点 + 锐利排印，适合仿真实验、商业洞察与发布会质感。',
    compiled_style_markdown = E'# Ordo Style Spec: 深空金融终端 (ordo-swiss-cinema)\n\n## 1. 材质与空间层次\n- 使用 `var(--bg)` → `var(--bg-2)` → `var(--bg-3)` 午夜深石板蓝渐变底 + 极淡参考标尺线 `var(--grid)` + 克制径向微光。\n- 配色与材质自由服务于本段画法（全屏动态仿真舞台、手绘白板、大字快剪或无框信息图），不要强行套进方框卡片。\n\n## 2. 配色逻辑\n- 背景渐变：`#0B1221` → `#162238` → `#090E1A`\n- 主文字与主线条：`#F8FAFC`（`var(--ink)`），次级标注：`#94A3B8`（`var(--muted)`）\n- 唯一强调色：信号琥珀金 `#F59E0B`（`var(--accent)`）\n\n## 3. 字体与排印\n- 标题使用 `var(--font-sans)` 700–800，数字与刻度使用 `var(--font-mono)` 700；保持大留白与强视觉层级。\n\n## 4. 运动与镜头\n- 使用 `OrdoMotion.easeOutQuart` / `OrdoMotion.spring` 与 `OrdoMotion.camera` 平滑推拉，禁止静止超过 1.0 秒。\n\n## 5. 反廉价与反空心卡片禁令\n- 严禁画 3–4 个并排空心文字卡片框敷衍画面；禁止纯黑 `#000000` 死底、禁止彩虹渐变、禁止重写 `:root` 变量。',
    updated_at = NOW()
WHERE id = 'style_builtin_swiss' AND user_id IS NULL;

UPDATE video_styles
SET description = '暖米白纸感底色 + 深墨笔触与排印 + 朱砂红重点标注，极配手绘白板、刊物图解与叙事。',
    compiled_style_markdown = E'# Ordo Style Spec: 经济学人暖纸 (ordo-paper-explainer)\n\n## 1. 材质与空间层次\n- 使用 `var(--bg)` → `var(--bg-2)` → `var(--bg-3)` 暖米白纸感渐变底 + 极浅点阵或纸纹底格 `var(--grid)`。\n- 天然契合手绘笔迹、无框杂志信息图、物理示意图与优雅大字，无需用网页卡片边框分隔。\n\n## 2. 配色逻辑\n- 背景渐变：`#FBF8F1` → `#F4EDE0` → `#EFE6D5`\n- 主文字与墨线：`#1C1917`（深墨黑 `var(--ink)`），次级笔触：`#57534E`（`var(--muted)`）\n- 唯一强调色：朱砂红 `#DC2626`（`var(--accent)`）\n\n## 3. 字体与排印\n- 标题使用 `var(--font-display)`（衬线刊物感），数据使用 `var(--font-mono)`，严禁浅底用白字。\n\n## 4. 运动与镜头\n- 舒缓阻尼 `OrdoMotion.easeOutQuart` + `OrdoMotion.drawStroke` 逐笔书写与 `OrdoMotion.highlightSweep` 荧光笔扫过。\n\n## 5. 反廉价与反空心卡片禁令\n- 严禁并排空心文字盒子、禁止刺眼纯白 `#FFFFFF` 死底、禁止霓虹发光、禁止重写 `:root` 变量。',
    updated_at = NOW()
WHERE id = 'style_builtin_paper' AND user_id IS NULL;

UPDATE video_styles
SET description = '哑光深石墨工程底 + 细密坐标网格 + 薄荷绿动态信号与轨迹，极配物理/系统机制仿真。',
    compiled_style_markdown = E'# Ordo Style Spec: 工程蓝图暗格 (ordo-data-brief)\n\n## 1. 材质与空间层次\n- 使用 `var(--bg)` → `var(--bg-2)` → `var(--bg-3)` 哑光深石墨底 + 精准坐标细格 `var(--grid)`。\n- 舞台直接承载全屏 SVG/Canvas 物理模拟、信号脉冲、节点链路与实时轨迹曲线，避免用大块文字卡片占屏。\n\n## 2. 配色逻辑\n- 背景渐变：`#111318` → `#181C24` → `#0E1015`\n- 主文字与主线条：`#F3F4F6`（`var(--ink)`），次级刻度：`#9CA3AF`（`var(--muted)`）\n- 唯一强调色：电光薄荷绿 `#10B981`（`var(--accent)`），异常/冲击可用 `var(--danger)`\n\n## 3. 字体与排印\n- 数值、参数与坐标轴使用 `var(--font-mono)` 700；中文标题使用 `var(--font-sans)` 700。\n\n## 4. 运动与镜头\n- 利落收敛 `OrdoMotion.easeOutExpo` + `OrdoMotion.camera` 镜头推拉与连续粒子/信号流动。\n\n## 5. 反廉价与反空心卡片禁令\n- 严禁 3–4 个并排空心文字卡片替代真正的动态机制演示；禁止纯黑 `#000000` 死底、禁止重写 `:root` 变量。',
    updated_at = NOW()
WHERE id = 'style_builtin_data' AND user_id IS NULL;

UPDATE video_styles
SET description = '冷陶瓷浅灰白极净底 + 深炭黑大字与极简矢量 + 科技蓝焦点，类似 Apple 发布会质感。',
    compiled_style_markdown = E'# Ordo Style Spec: 极简苹果纯白 (ordo-apple-light)\n\n## 1. 材质与空间层次\n- 使用 `var(--bg)` → `var(--bg-2)` → `var(--bg-3)` 冷灰白柔和过渡底，大面积呼吸留白、极少装饰线。\n- 极配全屏大字快剪、极简几何演示舞台与干净产品图解，画面干净利落不堆砌边框。\n\n## 2. 配色逻辑\n- 背景渐变：`#F5F5F7` → `#FFFFFF` → `#ECEEF2`\n- 主文字与线条：`#1D1D1F`（深炭黑 `var(--ink)`），次级文字：`#6E6E73`（`var(--muted)`）\n- 唯一强调色：科技蓝 `#0071E3`（`var(--accent)`）\n\n## 3. 字体与排印\n- 超大号无衬线字重对比 `var(--font-sans)` 700–800 + 紧凑字距，数据使用 `var(--font-mono)`。\n\n## 4. 运动与镜头\n- 丝滑物理弹簧 `OrdoMotion.spring` 与克制缩放推镜 `OrdoMotion.camera`，禁止杂乱闪烁。\n\n## 5. 反廉价与反空心卡片禁令\n- 严禁空心文字方框堆砌、禁止粗黑边框与杂乱多色、禁止重写 `:root` 变量。',
    updated_at = NOW()
WHERE id = 'style_builtin_apple' AND user_id IS NULL;

UPDATE video_styles
SET description = '炭墨暗底 + 象牙白巨型标题 + 信号橘红强撞色，极配全屏大字快剪与锐利观点。',
    compiled_style_markdown = E'# Ordo Style Spec: 高对比杂志海报 (ordo-editorial-poster)\n\n## 1. 材质与空间层次\n- 使用 `var(--bg)` → `var(--bg-2)` → `var(--bg-3)` 哑光炭墨底，强调瑞士平面几何分割线与极强明暗反差。\n- 天然适合全屏大字快剪、巨型数字撞击与无框平面图形揭示，像海报封面一样直给重点。\n\n## 2. 配色逻辑\n- 背景渐变：`#141416` → `#1D1D21` → `#0E0E10`\n- 主文字与粗线条：`#F5F2EB`（暖象牙白 `var(--ink)`），次级标注：`#A8A29E`（`var(--muted)`）\n- 唯一强调色：信号橘红 `#FF4D00`（`var(--accent)`）\n\n## 3. 字体与排印\n- 超大标题与细小标注形成强烈比例反差，一屏只打一个视觉爆点。\n\n## 4. 运动与镜头\n- 利落切入 `OrdoMotion.easeOutExpo` + 干脆的遮罩揭示与反色强调。\n\n## 5. 反廉价与反空心卡片禁令\n- 严禁圆滚滚网页卡片与空心多列仪表盘、禁止发光阴影、禁止重写 `:root` 变量。',
    updated_at = NOW()
WHERE id = 'style_builtin_editorial' AND user_id IS NULL;

UPDATE video_styles
SET description = '暖深棕黑暗房底 + 奶油米色排印与手绘线条 + 复古赭金光影，适合故事纪实与历史演进。',
    compiled_style_markdown = E'# Ordo Style Spec: 复古胶片纪实 (ordo-warm-film)\n\n## 1. 材质与空间层次\n- 使用 `var(--bg)` → `var(--bg-2)` → `var(--bg-3)` 暖暗房深棕黑渐变，搭配极克制的胶片画幅标线。\n- 极配时间河演进、动态场景模拟、复古手绘草图与纪录片字幕感大字。\n\n## 2. 配色逻辑\n- 背景渐变：`#1A1614` → `#26201C` → `#13100E`\n- 主文字与线条：`#F4EBDD`（奶油米白 `var(--ink)`），次级文字：`#B8A99A`（`var(--muted)`）\n- 唯一强调色：复古赭金 `#D99B52`（`var(--accent)`）\n\n## 3. 字体与排印\n- 标题使用 `var(--font-display)` 营造纪录片厚重感，年份与刻度使用 `var(--font-mono)`。\n\n## 4. 运动与镜头\n- 沉稳缓慢推镜 `OrdoMotion.camera` 与柔和路径描绘 `OrdoMotion.drawStroke`。\n\n## 5. 反廉价与反空心卡片禁令\n- 严禁 SaaS 风格空心卡片网格、禁止荧光霓虹色、禁止重写 `:root` 变量。',
    updated_at = NOW()
WHERE id = 'style_builtin_film' AND user_id IS NULL;

UPDATE video_styles
SET description = '雾白浅青底色 + 深森林绿字色与清晰笔触 + 翠绿荧光高亮，极配手绘白板与轻盈科普。',
    compiled_style_markdown = E'# Ordo Style Spec: 清爽薄荷浅绿 (ordo-fresh-studio)\n\n## 1. 材质与空间层次\n- 使用 `var(--bg)` → `var(--bg-2)` → `var(--bg-3)` 雾白浅青渐变底 + 细腻点阵底格 `var(--grid)`。\n- 极配手绘白板笔记、清晰步骤图示、轻快动态示意与明快大字排版。\n\n## 2. 配色逻辑\n- 背景渐变：`#F2F7F5` → `#E7F1ED` → `#DCEAE4`\n- 主文字与墨线：`#132A24`（深森林绿 `var(--ink)`），次级标注：`#4B6860`（`var(--muted)`）\n- 唯一强调色：翠绿 `#059669`（`var(--accent)`）\n\n## 3. 字体与排印\n- 标题清晰饱满 `var(--font-sans)` 700，重点词可用半透明荧光高亮条扫过强调。\n\n## 4. 运动与镜头\n- 轻快流畅 `OrdoMotion.easeOutCubic` + `OrdoMotion.drawStroke` 与 `OrdoMotion.highlightSweep`。\n\n## 5. 反廉价与反空心卡片禁令\n- 严禁空心多列文字卡片、禁止暗黑厚重块、禁止浅底写白字、禁止重写 `:root` 变量。',
    updated_at = NOW()
WHERE id = 'style_builtin_mint' AND user_id IS NULL;
