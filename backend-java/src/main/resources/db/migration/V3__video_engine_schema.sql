-- Ordo V2 Video Generation Engine Schema (Canvas 2D + Native Skia)
-- Strictly follows multi-tenant user_id isolation; written exclusively by backend-java.

CREATE TABLE IF NOT EXISTS video_styles (
    id VARCHAR(64) PRIMARY KEY,
    user_id BIGINT REFERENCES users(id) ON DELETE CASCADE,
    slug VARCHAR(80) NOT NULL,
    name VARCHAR(80) NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    visibility VARCHAR(16) NOT NULL CHECK (visibility IN ('system', 'private')),
    source_type VARCHAR(24) NOT NULL CHECK (source_type IN ('builtin', 'imported_md', 'forked')),
    raw_input TEXT NOT NULL DEFAULT '',
    compiled_style_markdown TEXT NOT NULL,
    adapt_notes_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    meta_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_video_styles_system_slug
    ON video_styles(slug) WHERE user_id IS NULL;
CREATE INDEX IF NOT EXISTS idx_video_styles_user_updated
    ON video_styles(user_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS video_projects (
    id VARCHAR(64) PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    item_id VARCHAR(64),
    title VARCHAR(160) NOT NULL DEFAULT '',
    topic TEXT NOT NULL DEFAULT '',
    reference_text TEXT NOT NULL DEFAULT '',
    knowledge_mode VARCHAR(16) NOT NULL CHECK (knowledge_mode IN ('NONE', 'KB')),
    style_id VARCHAR(64) NOT NULL REFERENCES video_styles(id),
    audio_mode VARCHAR(16) NOT NULL DEFAULT 'beat_sync' CHECK (audio_mode IN ('beat_sync', 'narrated')),
    burn_subtitles BOOLEAN NOT NULL DEFAULT TRUE,
    target_fps INT NOT NULL DEFAULT 60 CHECK (target_fps IN (30, 60, 120)),
    aspect_ratio VARCHAR(16) NOT NULL DEFAULT '9:16' CHECK (aspect_ratio IN ('9:16', '16:9')),
    tts_provider VARCHAR(32) NOT NULL DEFAULT 'edge-tts',
    voice_id VARCHAR(64) NOT NULL DEFAULT 'zh-CN-XiaoxiaoNeural',
    bgm_id VARCHAR(64) NOT NULL DEFAULT 'pulse-minimal-120',
    bgm_bpm INT NOT NULL DEFAULT 120,
    bgm_beat_offset_ms INT NOT NULL DEFAULT 0,
    status VARCHAR(32) NOT NULL DEFAULT 'DRAFT',
    fact_bundle_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    output_video_url TEXT NOT NULL DEFAULT '',
    output_srt_url TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_video_projects_user_updated
    ON video_projects(user_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS video_scenes (
    id VARCHAR(64) PRIMARY KEY,
    project_id VARCHAR(64) NOT NULL REFERENCES video_projects(id) ON DELETE CASCADE,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    scene_order INT NOT NULL,
    source_type VARCHAR(24) NOT NULL DEFAULT 'code' CHECK (source_type IN ('code', 'uploaded_media', 'ai_video')),
    badge VARCHAR(32) NOT NULL DEFAULT '',
    keyword VARCHAR(64) NOT NULL DEFAULT '',
    narration TEXT NOT NULL DEFAULT '',
    visual_intent TEXT NOT NULL DEFAULT '',
    transition_hint VARCHAR(120) NOT NULL DEFAULT '',
    citation VARCHAR(120) NOT NULL DEFAULT '',
    fact_verification_tag VARCHAR(64) NOT NULL DEFAULT '',
    evidence_ids_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    beat_count INT NOT NULL DEFAULT 8,
    beats_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    audio_url TEXT NOT NULL DEFAULT '',
    audio_duration_ms INT NOT NULL DEFAULT 4000,
    audio_words_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    code_content TEXT NOT NULL DEFAULT '',
    code_version INT NOT NULL DEFAULT 0,
    sfx_events_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    qc_report_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    preview_frames_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    preview_clip_url TEXT NOT NULL DEFAULT '',
    rendered_clip_url TEXT NOT NULL DEFAULT '',
    rendered_fps INT NOT NULL DEFAULT 0,
    status VARCHAR(24) NOT NULL DEFAULT 'DRAFT'
        CHECK (status IN ('DRAFT', 'TIMING_READY', 'CODE_READY', 'QC_WARN', 'QC_FAILED', 'RENDERED')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_video_scenes_project_order
    ON video_scenes(project_id, scene_order ASC);
CREATE INDEX IF NOT EXISTS idx_video_scenes_user
    ON video_scenes(user_id, project_id);

CREATE TABLE IF NOT EXISTS video_render_jobs (
    id VARCHAR(64) PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    project_id VARCHAR(64) REFERENCES video_projects(id) ON DELETE CASCADE,
    scene_id VARCHAR(64) REFERENCES video_scenes(id) ON DELETE CASCADE,
    job_type VARCHAR(24) NOT NULL CHECK (job_type IN ('STYLE_PREVIEW', 'SCENE_CODE', 'SCENE_RENDER', 'FINAL_MUX')),
    fps INT NOT NULL DEFAULT 60 CHECK (fps IN (30, 60, 120)),
    status VARCHAR(24) NOT NULL DEFAULT 'QUEUED' CHECK (status IN ('QUEUED', 'RUNNING', 'DONE', 'FAILED')),
    progress INT NOT NULL DEFAULT 0,
    error_message TEXT NOT NULL DEFAULT '',
    result_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_video_render_jobs_user_created
    ON video_render_jobs(user_id, created_at DESC);

-- Seed Phase 1 built-in 3 original styles (system-wide, user_id IS NULL)
INSERT INTO video_styles (id, user_id, slug, name, description, visibility, source_type, raw_input, compiled_style_markdown, adapt_notes_json, meta_json)
VALUES
(
    'style_builtin_swiss',
    NULL,
    'ordo-swiss-cinema',
    '暗调电影感瑞士风',
    '多段深色石板蓝渐变 + 微颗粒 + 瑞士网格对齐 + 利落拍点切镜，适合科技、商业与硬核原理拆解。',
    'system',
    'builtin',
    '',
    E'# Ordo Style Spec: 暗调电影感瑞士风 (ordo-swiss-cinema)\n\n## 1. 材质与空间层次\n- 纯 Canvas 2D 三层纵深 + 暗角与胶片颗粒。\n## 2. 配色逻辑\n- 背景 #0B1221 -> #162238 -> #090E1A，主字 #F8FAFC，唯一强调色 #F59E0B。\n## 3. 字体与排印\n- Noto Sans SC 800 + JetBrains Mono，强制使用 lib.drawWrappedText() 与 lib.safeRect()。\n## 4. 运动与踩点质感\n- lib.spring + lib.beatPulse + 首尾 0.18s 幕内转场。\n## 5. 听觉气质\n- 默认 pulse-minimal-120 (120 BPM)。\n## 6. 反同质化禁止项\n- 禁止纯黑死底、彩虹渐变、手写 texts()。',
    '[]'::jsonb,
    '{"bgStops":["#0B1221","#162238","#090E1A"],"surface":"rgba(30, 41, 59, 0.84)","surfaceBorder":"rgba(148, 163, 184, 0.24)","textPrimary":"#F8FAFC","textSecondary":"#CBD5E1","accent":"#F59E0B","gridColor":"rgba(148, 163, 184, 0.08)","vignetteStrength":0.38,"grainOpacity":0.045,"defaultBgmId":"pulse-minimal-120","defaultBpm":120}'::jsonb
),
(
    'style_builtin_paper',
    NULL,
    'ordo-paper-explainer',
    '暖白纸感科普风',
    '暖米白纸感底色 + 手绘折线与荧光笔标注 + 舒缓翻页节奏，适合人文、历史与认知拆解。',
    'system',
    'builtin',
    '',
    E'# Ordo Style Spec: 暖白纸感科普风 (ordo-paper-explainer)\n\n## 1. 材质与空间层次\n- 暖米白纸张底色 + 点阵网格 + 细微纸感颗粒。\n## 2. 配色逻辑\n- 背景 #FBF8F1 -> #F4EDE0 -> #EFE6D5，深墨黑主字 #1C1917，朱砂红强调色 #DC2626。\n## 3. 字体与排印\n- Noto Serif SC / Noto Sans SC 800 + JetBrains Mono，严格遵守 lib.safeRect()。\n## 4. 运动与踩点质感\n- lib.easeOutQuart + 舒缓翻页幕内转场。\n## 5. 听觉气质\n- 默认 warm-study-96 (96 BPM)。\n## 6. 反同质化禁止项\n- 禁止纯白死底、高饱和霓虹、手写 texts()。',
    '[]'::jsonb,
    '{"bgStops":["#FBF8F1","#F4EDE0","#EFE6D5"],"surface":"rgba(255, 253, 248, 0.92)","surfaceBorder":"rgba(28, 25, 23, 0.14)","textPrimary":"#1C1917","textSecondary":"#57534E","accent":"#DC2626","gridColor":"rgba(120, 113, 108, 0.10)","vignetteStrength":0.14,"grainOpacity":0.035,"defaultBgmId":"warm-study-96","defaultBpm":96}'::jsonb
),
(
    'style_builtin_data',
    NULL,
    'ordo-data-brief',
    '高对比数据简报风',
    '哑光石墨灰模块化卡片 + 等宽数字滚动与坐标图表动效，适合复盘、评测与趋势分析。',
    'system',
    'builtin',
    '',
    E'# Ordo Style Spec: 高对比数据简报风 (ordo-data-brief)\n\n## 1. 材质与空间层次\n- 哑光石墨灰渐变 + 精准刻度线 + 模块化数据仪表盘卡片。\n## 2. 配色逻辑\n- 背景 #111318 -> #181C24 -> #0E1015，主字 #F3F4F6，电光薄荷绿强调色 #10B981。\n## 3. 字体与排印\n- JetBrains Mono 大数字 + Noto Sans SC 标题，强制 lib.drawWrappedText()。\n## 4. 运动与踩点质感\n- lib.easeOutExpo + 利落拍点柱高弹跳。\n## 5. 听觉气质\n- 默认 data-drive-128 (128 BPM)。\n## 6. 反同质化禁止项\n- 禁止纯黑死底、多色彩虹图表、手写 texts()。',
    '[]'::jsonb,
    '{"bgStops":["#111318","#181C24","#0E1015"],"surface":"rgba(28, 33, 44, 0.88)","surfaceBorder":"rgba(16, 185, 129, 0.28)","textPrimary":"#F3F4F6","textSecondary":"#9CA3AF","accent":"#10B981","gridColor":"rgba(255, 255, 255, 0.06)","vignetteStrength":0.34,"grainOpacity":0.04,"defaultBgmId":"data-drive-128","defaultBpm":128}'::jsonb
)
ON CONFLICT (id) DO NOTHING;
