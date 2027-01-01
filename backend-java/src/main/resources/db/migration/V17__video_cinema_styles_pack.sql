-- Ordo V2 Video Engine V17: Cinema Style Pack (7 new built-in styles + category/atmosphere metadata for existing 7)

UPDATE video_styles
SET meta_json = meta_json || '{"category":"tech"}'::jsonb,
    updated_at = NOW()
WHERE id IN ('style_builtin_swiss', 'style_builtin_data', 'style_builtin_apple') AND user_id IS NULL;

UPDATE video_styles
SET meta_json = meta_json || '{"category":"paper"}'::jsonb,
    updated_at = NOW()
WHERE id = 'style_builtin_paper' AND user_id IS NULL;

UPDATE video_styles
SET meta_json = meta_json || '{"category":"creative"}'::jsonb,
    updated_at = NOW()
WHERE id IN ('style_builtin_editorial', 'style_builtin_mint') AND user_id IS NULL;

UPDATE video_styles
SET meta_json = meta_json || '{"category":"cinema","atmosphere":{"enabled":true,"vignette":true,"filmGrain":true,"glow":false,"halftone":false,"vignetteOpacity":0.48,"grainOpacity":0.13}}'::jsonb,
    updated_at = NOW()
WHERE id = 'style_builtin_film' AND user_id IS NULL;

INSERT INTO video_styles (id, user_id, slug, name, description, visibility, source_type, raw_input, compiled_style_markdown, adapt_notes_json, meta_json)
VALUES
(
    'style_builtin_midnight',
    NULL,
    'ordo-midnight-poem',
    '深夜微光独白',
    '深蓝黑夜幕 + 柔雾暗角与暖月光晕 + 典雅宋体，专为情感共鸣、哲思与晚安独白短片打造。',
    'system',
    'builtin',
    '',
    E'# Ordo Style Spec: 深夜微光独白 (ordo-midnight-poem)\n\n## 1. 材质与空间层次\n- 使用 `var(--bg)` → `var(--bg-2)` → `var(--bg-3)` 深夜蓝黑渐变底，自动叠加胶片暗角、微尘粒子与柔和径向暖光。\n- 舞台保持大面积诗意留白与光影景深，天然契合烟雾飘散、微光星尘、静物剪影与情绪大字，严禁画任何数据卡片盒。\n\n## 2. 配色逻辑\n- 背景渐变：`#070B14` → `#0F172A` → `#050810`\n- 主文字与柔光线条：`#F1EDE4`（暖月白 `var(--ink)`），次级注脚：`#94A3B8`（`var(--muted)`）\n- 唯一强调色：微光琥珀 `#E8B86D`（`var(--accent)`）\n\n## 3. 字体与排印\n- 标题与情绪金句使用 `var(--font-display)`（衬线宋体），字距宽松（`0.08em–0.14em`），避免大段堆字。\n\n## 4. 运动与镜头\n- 缓慢呼吸推拉 `OrdoMotion.camera` + `OrdoMotion.drawSmokeRibbon` / `createParticleField`，节奏克制柔和，禁止急促弹跳。\n\n## 5. 反廉价与反空心卡片禁令\n- 严禁出现 SaaS 仪表盘、数据柱状图、多列空心文字卡片框、高饱和霓虹色或重写 `:root` 变量。',
    '[]'::jsonb,
    '{"category":"cinema","bgStops":["#070B14","#0F172A","#050810"],"surface":"rgba(15, 23, 42, 0.78)","surfaceBorder":"rgba(232, 184, 109, 0.22)","textPrimary":"#F1EDE4","textSecondary":"#94A3B8","accent":"#E8B86D","gridColor":"rgba(241, 237, 228, 0.045)","cardRadius":"14px","tone":"dark","fontTone":"serif","defaultBgmId":"warm-study-96","defaultBpm":96,"motionStyle":"film_drift","subtitleStyle":"cinematic_serif","atmosphere":{"enabled":true,"vignette":true,"glow":true,"filmGrain":true,"halftone":false,"glowOpacity":0.24,"vignetteOpacity":0.62,"grainOpacity":0.12}}'::jsonb
),
(
    'style_builtin_wong',
    NULL,
    'ordo-wong-cinema',
    '王家卫港风胶片',
    '暗翡翠港风暗底 + 胶片颗粒暗角 + 霓虹琥珀暖光，极具电影叙事与都市情绪张力。',
    'system',
    'builtin',
    '',
    E'# Ordo Style Spec: 王家卫港风胶片 (ordo-wong-cinema)\n\n## 1. 材质与空间层次\n- 使用 `var(--bg)` → `var(--bg-2)` → `var(--bg-3)` 暗翡翠胶片渐变底，叠加胶片颗粒、浓郁边缘暗角与暖橙径向光斑。\n- 强调冷绿暗调与暖橙光影的戏剧反差，适合都市故事、情感复盘、电影分格叙事与慢镜头独白。\n\n## 2. 配色逻辑\n- 背景渐变：`#071612` → `#0F2922` → `#06100D`\n- 主文字与光影轮廓：`#F5ECDC`（暖胶片白 `var(--ink)`），次级注脚：`#9FB5AC`（`var(--muted)`）\n- 唯一强调色：港风霓虹橙 `#F97316`（`var(--accent)`）\n\n## 3. 字体与排印\n- 主标题使用 `var(--font-display)` 衬线大字，时间与地点标签使用 `var(--font-mono)`，形成电影片头质感。\n\n## 4. 运动与镜头\n- 缓慢摇移与虚实拉焦（`OrdoMotion.focusBlur` + `OrdoMotion.camera`），画面有余韵与抽帧般的叙事停顿。\n\n## 5. 反廉价与反空心卡片禁令\n- 严禁现代扁平后台卡片、严禁刺眼纯白背景、禁止杂乱多色渐变与重写 `:root` 变量。',
    '[]'::jsonb,
    '{"category":"cinema","bgStops":["#071612","#0F2922","#06100D"],"surface":"rgba(15, 41, 34, 0.84)","surfaceBorder":"rgba(249, 115, 22, 0.28)","textPrimary":"#F5ECDC","textSecondary":"#9FB5AC","accent":"#F97316","gridColor":"rgba(245, 236, 220, 0.05)","cardRadius":"10px","tone":"dark","fontTone":"serif","defaultBgmId":"warm-study-96","defaultBpm":96,"motionStyle":"film_drift","subtitleStyle":"cinema_bar","atmosphere":{"enabled":true,"vignette":true,"glow":true,"filmGrain":true,"halftone":false,"glowX":"62%","glowY":"38%","glowOpacity":0.26,"vignetteOpacity":0.64,"grainOpacity":0.16}}'::jsonb
),
(
    'style_builtin_ink',
    NULL,
    'ordo-ink-wash',
    '水墨宣纸国风',
    '素雅宣纸纤维底 + 浓淡墨韵线条 + 印泥朱红点睛，适合国学、历史、诗词与东方哲思。',
    'system',
    'builtin',
    '',
    E'# Ordo Style Spec: 水墨宣纸国风 (ordo-ink-wash)\n\n## 1. 材质与空间层次\n- 使用 `var(--bg)` → `var(--bg-2)` → `var(--bg-3)` 仿古宣纸暖灰渐变底，叠加细腻纸纤维纹理与极克制的边缘淡暗角。\n- 强调东方构图的「留白计白当黑」，使用水墨山峦剪影、圆印章徽记、毛笔感手绘路径与竖排/疏朗标题。\n\n## 2. 配色逻辑\n- 背景渐变：`#F4F1EA` → `#EAE4D7` → `#E0D8C8`\n- 主文字与墨线：`#1A1918`（徽墨黑 `var(--ink)`），次级淡墨：`#5C5852`（`var(--muted)`）\n- 唯一强调色：印泥朱红 `#B91C1C`（`var(--accent)`）\n\n## 3. 字体与排印\n- 标题与正文核心句使用 `var(--font-display)` 典雅衬线体，配一枚极简朱红方印或细朱砂分割线。\n\n## 4. 运动与镜头\n- 使用 `OrdoMotion.drawStroke` / `sketchLine` 呈现墨迹舒展与画卷缓缓平推，节奏从容清雅。\n\n## 5. 反廉价与反空心卡片禁令\n- 严禁现代圆角科技卡片、禁止霓虹发光、禁止浅底写白字、禁止重写 `:root` 变量。',
    '[]'::jsonb,
    '{"category":"paper","bgStops":["#F4F1EA","#EAE4D7","#E0D8C8"],"surface":"rgba(250, 248, 242, 0.92)","surfaceBorder":"rgba(26, 25, 24, 0.16)","textPrimary":"#1A1918","textSecondary":"#5C5852","accent":"#B91C1C","gridColor":"rgba(92, 88, 82, 0.08)","cardRadius":"6px","tone":"light","fontTone":"serif","defaultBgmId":"warm-study-96","defaultBpm":96,"motionStyle":"paper_slide","subtitleStyle":"cinematic_serif","atmosphere":{"enabled":true,"paperFiber":true,"vignette":true,"glow":false,"halftone":false,"vignetteOpacity":0.16}}'::jsonb
),
(
    'style_builtin_chalk',
    NULL,
    'ordo-chalk-board',
    '黑板粉笔课堂',
    '经典墨绿黑板底 + 粉笔质感白线 + 鹅黄重点圈注，极配数学推演、手绘板书与科普课堂。',
    'system',
    'builtin',
    '',
    E'# Ordo Style Spec: 黑板粉笔课堂 (ordo-chalk-board)\n\n## 1. 材质与空间层次\n- 使用 `var(--bg)` → `var(--bg-2)` → `var(--bg-3)` 哑光墨绿黑板底，叠加细腻粉尘颗粒与柔光暗角。\n- 整个舞台即一块大黑板，适合手绘公式推演、几何坐标系、箭头因果板书与分步草图讲解。\n\n## 2. 配色逻辑\n- 背景渐变：`#152922` → `#1D372E` → `#10201A`\n- 主文字与粉笔线：`#F4F6F1`（粉笔白 `var(--ink)`），次级辅助线：`#A7BEB4`（`var(--muted)`）\n- 唯一强调色：鹅黄粉笔 `#FDE047`（`var(--accent)`）\n\n## 3. 字体与排印\n- 标题与板书关键词使用 `var(--font-sans)` 700，公式与数值刻度使用 `var(--font-mono)` 700，辅以手绘下划线或圆圈圈注。\n\n## 4. 运动与镜头\n- 优先 `OrdoMotion.sketchLine` / `sketchCircle` / `sketchArrow` + `drawStroke` 逐笔书写推演，节奏清晰如名师板书。\n\n## 5. 反廉价与反空心卡片禁令\n- 严禁网页后台圆角卡片网格、禁止霓虹紫红配色、禁止纯黑死底、禁止重写 `:root` 变量。',
    '[]'::jsonb,
    '{"category":"paper","bgStops":["#152922","#1D372E","#10201A"],"surface":"rgba(25, 50, 41, 0.86)","surfaceBorder":"rgba(244, 246, 241, 0.24)","textPrimary":"#F4F6F1","textSecondary":"#A7BEB4","accent":"#FDE047","gridColor":"rgba(244, 246, 241, 0.06)","cardRadius":"10px","tone":"dark","fontTone":"sans","defaultBgmId":"warm-study-96","defaultBpm":96,"motionStyle":"paper_slide","subtitleStyle":"marker_highlight","atmosphere":{"enabled":true,"filmGrain":true,"vignette":true,"glow":false,"halftone":false,"grainOpacity":0.14,"vignetteOpacity":0.44}}'::jsonb
),
(
    'style_builtin_cyber',
    NULL,
    'ordo-cyber-neon',
    '赛博霓虹终端',
    '深靛紫黑底 + CRT 扫描线 + 电光青锐利高光，适合 AI 前沿、极客硬件、游戏与未来科技。',
    'system',
    'builtin',
    '',
    E'# Ordo Style Spec: 赛博霓虹终端 (ordo-cyber-neon)\n\n## 1. 材质与空间层次\n- 使用 `var(--bg)` → `var(--bg-2)` → `var(--bg-3)` 深靛紫黑底，叠加轻度 CRT 扫描线、冷光辉晕与精细几何 HUD 标线。\n- 适合全屏数据脉冲、架构拓扑、代码终端、动态指标与强节奏大字快剪。\n\n## 2. 配色逻辑\n- 背景渐变：`#0B0718` → `#160E2E` → `#070410`\n- 主文字与高亮线：`#F3F0FF`（冰晶白 `var(--ink)`），次级注脚：`#A59EC4`（`var(--muted)`）\n- 唯一强调色：电光青 `#22D3EE`（`var(--accent)`）\n\n## 3. 字体与排印\n- 数值、终端日志与角标使用 `var(--font-mono)` 700，标题使用高对比 `var(--font-sans)` 800。\n\n## 4. 运动与镜头\n- 利落切入 `OrdoMotion.easeOutExpo` + 发光节点脉冲与高能卡点微震，保持未来感而不过度花哨。\n\n## 5. 反廉价与反空心卡片禁令\n- 严禁杂乱彩虹色文字与刺眼大面积荧光块、严禁并排空心文字框、禁止重写 `:root` 变量。',
    '[]'::jsonb,
    '{"category":"tech","bgStops":["#0B0718","#160E2E","#070410"],"surface":"rgba(24, 16, 48, 0.88)","surfaceBorder":"rgba(34, 211, 238, 0.30)","textPrimary":"#F3F0FF","textSecondary":"#A59EC4","accent":"#22D3EE","gridColor":"rgba(34, 211, 238, 0.08)","cardRadius":"10px","tone":"dark","fontTone":"sans","defaultBgmId":"data-drive-128","defaultBpm":128,"motionStyle":"data_snap","subtitleStyle":"editorial_mono","atmosphere":{"enabled":true,"scanlines":true,"glow":true,"vignette":true,"halftone":false,"glowOpacity":0.24,"vignetteOpacity":0.54}}'::jsonb
),
(
    'style_builtin_press',
    NULL,
    'ordo-vintage-press',
    '复古油印报刊',
    '泛黄旧报纤维底 + 印刷网点 + 浓黑粗体排印与钴蓝批注，适合深度调查、商业复盘与纪实。',
    'system',
    'builtin',
    '',
    E'# Ordo Style Spec: 复古油印报刊 (ordo-vintage-press)\n\n## 1. 材质与空间层次\n- 使用 `var(--bg)` → `var(--bg-2)` → `var(--bg-3)` 复古报纸泛黄底，叠加细腻印刷网点与纸纤维纹路。\n- 强调粗黑报头横线、分栏证据标注、档案编号与荧光圈重点，具备 Vox / 深度调查纪录片质感。\n\n## 2. 配色逻辑\n- 背景渐变：`#EFE6D0` → `#E6DABF` → `#DDD0B2`\n- 主文字与铅字黑线：`#181614`（油墨黑 `var(--ink)`），次级注脚：`#5C5549`（`var(--muted)`）\n- 唯一强调色：报刊钴蓝 `#1D4ED8`（`var(--accent)`）\n\n## 3. 字体与排印\n- 标题采用厚重衬线 `var(--font-display)` 700–800，档案日期与数据使用 `var(--font-mono)`，严禁浅底写白字。\n\n## 4. 运动与镜头\n- 干脆的剪报滑入、荧光高亮扫过（`OrdoMotion.highlightSweep`）与沿时间线镜头平移。\n\n## 5. 反廉价与反空心卡片禁令\n- 严禁现代圆润毛玻璃卡片与霓虹渐变、禁止把屏幕塞满密密麻麻小段落、禁止重写 `:root` 变量。',
    '[]'::jsonb,
    '{"category":"paper","bgStops":["#EFE6D0","#E6DABF","#DDD0B2"],"surface":"rgba(247, 240, 224, 0.94)","surfaceBorder":"rgba(24, 22, 20, 0.22)","textPrimary":"#181614","textSecondary":"#5C5549","accent":"#1D4ED8","gridColor":"rgba(24, 22, 20, 0.08)","cardRadius":"4px","tone":"light","fontTone":"serif","defaultBgmId":"warm-study-96","defaultBpm":96,"motionStyle":"poster_cut","subtitleStyle":"editorial_mono","atmosphere":{"enabled":true,"paperFiber":true,"halftone":true,"vignette":true,"glow":false,"dotStep":22,"vignetteOpacity":0.18}}'::jsonb
),
(
    'style_builtin_journal',
    NULL,
    'ordo-cream-journal',
    '奶油暖光手账',
    '奶杏暖黄点阵本底 + 焦糖深棕字 + 暖橘高亮贴纸感，适合小红书干货、生活效率与读书笔记。',
    'system',
    'builtin',
    '',
    E'# Ordo Style Spec: 奶油暖光手账 (ordo-cream-journal)\n\n## 1. 材质与空间层次\n- 使用 `var(--bg)` → `var(--bg-2)` → `var(--bg-3)` 柔和奶杏暖底，叠加手账本细点阵与温柔暖光晕。\n- 天然适合轻快手绘草图、荧光笔划重点、思维导图枝干与高亲和力干货步骤展示。\n\n## 2. 配色逻辑\n- 背景渐变：`#FFF9EE` → `#FDF1DC` → `#F8E6C6`\n- 主文字与墨笔线：`#3B281E`（焦糖深棕 `var(--ink)`），次级注脚：`#7C5E4D`（`var(--muted)`）\n- 唯一强调色：暖橘高亮 `#EA580C`（`var(--accent)`）\n\n## 3. 字体与排印\n- 圆润清晰的无衬线标题 `var(--font-sans)` 700，重点词用半透明暖橘荧光高亮扫过，轻快好读不压抑。\n\n## 4. 运动与镜头\n- 轻盈弹跳 `OrdoMotion.spring` + `OrdoMotion.drawStroke` 与 `OrdoMotion.highlightSweep`，节奏温暖流畅。\n\n## 5. 反廉价与反空心卡片禁令\n- 严禁厚重暗黑科技框、禁止浅底写白字、禁止空洞多列大卡片、禁止重写 `:root` 变量。',
    '[]'::jsonb,
    '{"category":"creative","bgStops":["#FFF9EE","#FDF1DC","#F8E6C6"],"surface":"rgba(255, 253, 247, 0.94)","surfaceBorder":"rgba(59, 40, 30, 0.14)","textPrimary":"#3B281E","textSecondary":"#7C5E4D","accent":"#EA580C","gridColor":"rgba(124, 94, 77, 0.08)","cardRadius":"18px","tone":"light","fontTone":"sans","defaultBgmId":"warm-study-96","defaultBpm":96,"motionStyle":"fresh_pop","subtitleStyle":"marker_highlight","atmosphere":{"enabled":true,"halftone":true,"glow":true,"vignette":false,"dotStep":24,"glowOpacity":0.12}}'::jsonb
)
ON CONFLICT (id) DO NOTHING;
