-- Ordo V2 Video Engine V13: upgrade built-in styles to HTML+CSS+SVG Design Tokens and expand to 7 curated themes

UPDATE video_styles
SET name = '深空金融终端',
    description = '午夜深石板蓝渐变底 + 磨砂卡片 + 琥珀金重点，适合商业数据、财经与发布会质感。',
    compiled_style_markdown = E'# Ordo Style Spec: 深空金融终端 (ordo-swiss-cinema)\n\n## 1. 材质与空间层次\n- 使用 `var(--bg)` → `var(--bg-2)` → `var(--bg-3)` 午夜深石板蓝渐变底 + 极细终端网格 `var(--grid)` + 柔和局部径向光晕。\n- 卡片使用 `var(--surface)` 与 `1px solid var(--border)`、`border-radius: var(--radius)`，严格留在舞台安全区内。\n\n## 2. 配色逻辑\n- 背景渐变：`#0B1221` → `#162238` → `#090E1A`\n- 主文字色：`#F8FAFC`（`var(--ink)`），次级标注：`#94A3B8`（`var(--muted)`）\n- 唯一强调色：信号琥珀金 `#F59E0B`（`var(--accent)`）\n\n## 3. 字体与排印\n- 大数字与刻度使用 `var(--font-mono)` 700–800；标题与正文使用 `var(--font-sans)` 600–800。\n- 留白呼吸感优先，单屏聚焦 1 个主视觉模块。\n\n## 4. 运动与节奏\n- 使用 `OrdoMotion.easeOutQuart` / `OrdoMotion.spring` 驱动大数字滚动、进度条展开与平滑入场，禁止静止超过 1.0 秒。\n\n## 5. 反廉价禁止项\n- 禁止手绘人物/人脸、禁止纯黑 `#000000` 死底、禁止彩虹渐变与刺眼霓虹发光、禁止重写 `:root` 主题变量。',
    meta_json = '{"bgStops":["#0B1221","#162238","#090E1A"],"surface":"rgba(24, 35, 56, 0.88)","surfaceBorder":"rgba(148, 163, 184, 0.22)","textPrimary":"#F8FAFC","textSecondary":"#CBD5E1","accent":"#F59E0B","gridColor":"rgba(148, 163, 184, 0.08)","cardRadius":"16px","tone":"dark","fontTone":"sans","defaultBgmId":"pulse-minimal-120","defaultBpm":120,"motionStyle":"swiss_snap"}'::jsonb,
    updated_at = NOW()
WHERE id = 'style_builtin_swiss' AND user_id IS NULL;

UPDATE video_styles
SET name = '经济学人暖纸',
    description = '暖米白纸感底色 + 深墨排印 + 朱砂红核心指标高亮，清爽克制的刊物拆解质感。',
    compiled_style_markdown = E'# Ordo Style Spec: 经济学人暖纸 (ordo-paper-explainer)\n\n## 1. 材质与空间层次\n- 使用 `var(--bg)` → `var(--bg-2)` → `var(--bg-3)` 暖米白纸感渐变底 + 极浅编辑网格 `var(--grid)`。\n- 信息卡片使用 `var(--surface)` 浅象牙纸感底与克制细边 `var(--border)`、`border-radius: var(--radius)`。\n\n## 2. 配色逻辑\n- 背景渐变：`#FBF8F1` → `#F4EDE0` → `#EFE6D5`\n- 主文字色：`#1C1917`（深墨黑 `var(--ink)`），次级文字：`#57534E`（`var(--muted)`）\n- 唯一强调色：朱砂红 `#DC2626`（`var(--accent)`）\n\n## 3. 字体与排印\n- 标题优先使用 `var(--font-display)`（衬线刊物感），数字与刻度使用 `var(--font-mono)`，正文使用 `var(--font-sans)`。\n- 严禁在浅底写死浅色或白色正文，确保高对比阅读。\n\n## 4. 运动与节奏\n- 舒缓阻尼 `OrdoMotion.easeOutQuart` + 曲线平滑显影 + 列表顺序展开，禁止静止超过 1.0 秒。\n\n## 5. 反廉价禁止项\n- 禁止刺眼纯白 `#FFFFFF` 死底、禁止浅底画白字、禁止霓虹渐变、禁止重写 `:root` 主题变量。',
    meta_json = '{"bgStops":["#FBF8F1","#F4EDE0","#EFE6D5"],"surface":"rgba(255, 253, 248, 0.94)","surfaceBorder":"rgba(28, 25, 23, 0.14)","textPrimary":"#1C1917","textSecondary":"#57534E","accent":"#DC2626","gridColor":"rgba(120, 113, 108, 0.10)","cardRadius":"12px","tone":"light","fontTone":"serif","defaultBgmId":"warm-study-96","defaultBpm":96,"motionStyle":"paper_slide"}'::jsonb,
    updated_at = NOW()
WHERE id = 'style_builtin_paper' AND user_id IS NULL;

UPDATE video_styles
SET name = '工程蓝图暗格',
    description = '哑光深石墨蓝图网格 + 电光薄荷绿数据流与等宽刻度，适合技术架构与系统原理拆解。',
    compiled_style_markdown = E'# Ordo Style Spec: 工程蓝图暗格 (ordo-data-brief)\n\n## 1. 材质与空间层次\n- 使用 `var(--bg)` → `var(--bg-2)` → `var(--bg-3)` 哑光深石墨底 + 精准蓝图网格 `var(--grid)`。\n- 节点与指标卡使用 `var(--surface)` 与薄荷绿微描边 `var(--border)`、`border-radius: var(--radius)`。\n\n## 2. 配色逻辑\n- 背景渐变：`#111318` → `#181C24` → `#0E1015`\n- 主文字色：`#F3F4F6`（`var(--ink)`），次级说明：`#9CA3AF`（`var(--muted)`）\n- 唯一强调色：电光薄荷绿 `#10B981`（`var(--accent)`）\n\n## 3. 字体与排印\n- 数值、状态码与节点参数使用 `var(--font-mono)` 700；中文标题使用 `var(--font-sans)` 700。\n\n## 4. 运动与节奏\n- 利落收敛 `OrdoMotion.easeOutExpo` + SVG 贝塞尔连线数据包脉冲流动，禁止静止超过 1.0 秒。\n\n## 5. 反廉价禁止项\n- 禁止手绘简笔画、禁止纯黑 `#000000` 死底、禁止花哨多色彩虹图表、禁止重写 `:root` 主题变量。',
    meta_json = '{"bgStops":["#111318","#181C24","#0E1015"],"surface":"rgba(25, 30, 41, 0.90)","surfaceBorder":"rgba(16, 185, 129, 0.28)","textPrimary":"#F3F4F6","textSecondary":"#9CA3AF","accent":"#10B981","gridColor":"rgba(255, 255, 255, 0.06)","cardRadius":"14px","tone":"dark","fontTone":"sans","defaultBgmId":"data-drive-128","defaultBpm":128,"motionStyle":"data_snap"}'::jsonb,
    updated_at = NOW()
WHERE id = 'style_builtin_data' AND user_id IS NULL;

INSERT INTO video_styles (id, user_id, slug, name, description, visibility, source_type, raw_input, compiled_style_markdown, adapt_notes_json, meta_json)
VALUES
(
    'style_builtin_apple',
    NULL,
    'ordo-apple-light',
    '极简苹果纯白',
    '冷陶瓷浅灰白底 + 大圆角净白悬浮卡 + 科技蓝强调，适合产品评测、数码与极简干货。',
    'system',
    'builtin',
    '',
    E'# Ordo Style Spec: 极简苹果纯白 (ordo-apple-light)\n\n## 1. 材质与空间层次\n- 使用 `var(--bg)` → `var(--bg-2)` → `var(--bg-3)` 柔和冷灰白过渡底，大面积留白、极少装饰线。\n- 卡片使用纯净浅白 `var(--surface)`、轻细描边 `var(--border)`、大圆角 `var(--radius)`（22px）与克制投影。\n\n## 2. 配色逻辑\n- 背景渐变：`#F5F5F7` → `#FFFFFF` → `#ECEEF2`\n- 主文字色：`#1D1D1F`（深炭黑 `var(--ink)`），次级文字：`#6E6E73`（`var(--muted)`）\n- 唯一强调色：科技蓝 `#0071E3`（`var(--accent)`）\n\n## 3. 字体与排印\n- 超大号无衬线标题 `var(--font-sans)` 700–800 + 紧凑字距，核心指标使用 `var(--font-mono)` 突出对比。\n\n## 4. 运动与节奏\n- 丝滑物理弹簧 `OrdoMotion.spring` 与 `OrdoMotion.easeOutCubic`，克制缩放与位移入场，禁止杂乱闪烁。\n\n## 5. 反廉价禁止项\n- 禁止粗黑边框、禁止高饱和多色混搭、禁止浅底用浅灰白字、禁止重写 `:root` 主题变量。',
    '[]'::jsonb,
    '{"bgStops":["#F5F5F7","#FFFFFF","#ECEEF2"],"surface":"rgba(255, 255, 255, 0.96)","surfaceBorder":"rgba(29, 29, 31, 0.10)","textPrimary":"#1D1D1F","textSecondary":"#6E6E73","accent":"#0071E3","gridColor":"rgba(29, 29, 31, 0.045)","cardRadius":"22px","tone":"light","fontTone":"sans","defaultBgmId":"pulse-minimal-120","defaultBpm":120,"motionStyle":"apple_glide"}'::jsonb
),
(
    'style_builtin_editorial',
    NULL,
    'ordo-editorial-poster',
    '高对比杂志海报',
    '炭墨暗底 + 象牙白巨型标题 + 信号橘红撞色，适合锐利观点、反常识拆解与强记忆点内容。',
    'system',
    'builtin',
    '',
    E'# Ordo Style Spec: 高对比杂志海报 (ordo-editorial-poster)\n\n## 1. 材质与空间层次\n- 使用 `var(--bg)` → `var(--bg-2)` → `var(--bg-3)` 哑光炭墨底，强调瑞士平面几何分割线与极强明暗反差。\n- 卡片使用锐利小圆角 `var(--radius)`（8px）与高辨识描边 `var(--border)`，版面像杂志封面一样干脆。\n\n## 2. 配色逻辑\n- 背景渐变：`#141416` → `#1D1D21` → `#0E0E10`\n- 主文字色：`#F5F2EB`（暖象牙白 `var(--ink)`），次级文字：`#A8A29E`（`var(--muted)`）\n- 唯一强调色：信号橘红 `#FF4D00`（`var(--accent)`）\n\n## 3. 字体与排印\n- 巨型大字与编号徽章制造强视觉冲击，严格控制每屏信息点数量，让重点词一秒入眼。\n\n## 4. 运动与节奏\n- 利落切入 `OrdoMotion.easeOutExpo` + 干脆的色块揭示与横条推进，节奏紧实不拖泥带水。\n\n## 5. 反廉价禁止项\n- 禁止花哨圆滚滚渐变胶囊、禁止廉价发光阴影、禁止字号全屏一样大、禁止重写 `:root` 主题变量。',
    '[]'::jsonb,
    '{"bgStops":["#141416","#1D1D21","#0E0E10"],"surface":"rgba(32, 32, 37, 0.92)","surfaceBorder":"rgba(245, 242, 235, 0.18)","textPrimary":"#F5F2EB","textSecondary":"#A8A29E","accent":"#FF4D00","gridColor":"rgba(245, 242, 235, 0.06)","cardRadius":"8px","tone":"dark","fontTone":"sans","defaultBgmId":"data-drive-128","defaultBpm":128,"motionStyle":"poster_cut"}'::jsonb
),
(
    'style_builtin_film',
    NULL,
    'ordo-warm-film',
    '复古胶片纪实',
    '暖深棕黑暗房底 + 奶油米色排印 + 复古赭金点缀，适合历史故事、人物案例与深度叙事。',
    'system',
    'builtin',
    '',
    E'# Ordo Style Spec: 复古胶片纪实 (ordo-warm-film)\n\n## 1. 材质与空间层次\n- 使用 `var(--bg)` → `var(--bg-2)` → `var(--bg-3)` 暖暗房深棕黑渐变，搭配极克制的胶片画幅标线与细纹边框。\n- 卡片使用暖深褐底 `var(--surface)` 与赭金细线 `var(--border)`、`border-radius: var(--radius)`。\n\n## 2. 配色逻辑\n- 背景渐变：`#1A1614` → `#26201C` → `#13100E`\n- 主文字色：`#F4EBDD`（奶油米白 `var(--ink)`），次级文字：`#B8A99A`（`var(--muted)`）\n- 唯一强调色：复古赭金 `#D99B52`（`var(--accent)`）\n\n## 3. 字体与排印\n- 标题使用 `var(--font-display)` 营造纪录片刊物厚重感，时间年份与数据使用 `var(--font-mono)`。\n\n## 4. 运动与节奏\n- 沉稳缓慢推镜感 `OrdoMotion.easeInOutCubic` 与 `OrdoMotion.easeOutQuart`，时间轴与章节温和浮现。\n\n## 5. 反廉价禁止项\n- 禁止刺眼荧光青/粉霓虹、禁止急促弹跳动画、禁止纯冷灰蓝底、禁止重写 `:root` 主题变量。',
    '[]'::jsonb,
    '{"bgStops":["#1A1614","#26201C","#13100E"],"surface":"rgba(41, 34, 29, 0.88)","surfaceBorder":"rgba(217, 155, 82, 0.24)","textPrimary":"#F4EBDD","textSecondary":"#B8A99A","accent":"#D99B52","gridColor":"rgba(244, 235, 221, 0.055)","cardRadius":"12px","tone":"dark","fontTone":"serif","defaultBgmId":"warm-study-96","defaultBpm":96,"motionStyle":"film_drift"}'::jsonb
),
(
    'style_builtin_mint',
    NULL,
    'ordo-fresh-studio',
    '清爽薄荷浅绿',
    '雾白浅青底色 + 深森林绿字色 + 翠绿高亮，适合效率方法论、学习笔记与轻盈科普。',
    'system',
    'builtin',
    '',
    E'# Ordo Style Spec: 清爽薄荷浅绿 (ordo-fresh-studio)\n\n## 1. 材质与空间层次\n- 使用 `var(--bg)` → `var(--bg-2)` → `var(--bg-3)` 柔和雾白浅青渐变底 + 细腻点阵/细格 `var(--grid)`。\n- 卡片使用干净纯白微透 `var(--surface)` 与清透绿灰描边 `var(--border)`、`border-radius: var(--radius)`。\n\n## 2. 配色逻辑\n- 背景渐变：`#F2F7F5` → `#E7F1ED` → `#DCEAE4`\n- 主文字色：`#132A24`（深森林绿 `var(--ink)`），次级文字：`#4B6860`（`var(--muted)`）\n- 唯一强调色：翠绿 `#059669`（`var(--accent)`）\n\n## 3. 字体与排印\n- 标题清晰饱满 `var(--font-sans)` 700，编号步骤与要点清单层次明快，大留白不拥挤。\n\n## 4. 运动与节奏\n- 轻快流畅 `OrdoMotion.easeOutCubic` 与柔和错峰卡片显现，给人干净利落的阅读体验。\n\n## 5. 反廉价禁止项\n- 禁止暗黑背景块、禁止浅底写白字、禁止脏暗配色、禁止重写 `:root` 主题变量。',
    '[]'::jsonb,
    '{"bgStops":["#F2F7F5","#E7F1ED","#DCEAE4"],"surface":"rgba(255, 255, 255, 0.94)","surfaceBorder":"rgba(19, 42, 36, 0.12)","textPrimary":"#132A24","textSecondary":"#4B6860","accent":"#059669","gridColor":"rgba(19, 42, 36, 0.06)","cardRadius":"18px","tone":"light","fontTone":"sans","defaultBgmId":"warm-study-96","defaultBpm":96,"motionStyle":"fresh_pop"}'::jsonb
)
ON CONFLICT (id) DO NOTHING;
