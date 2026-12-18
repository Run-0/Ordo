-- Ordo V2 Video Engine V6: full-film 30fps preview URL, scene shot_type/camera_move, and upgraded cinematic system styles

ALTER TABLE video_projects
    ADD COLUMN IF NOT EXISTS preview_video_url TEXT NOT NULL DEFAULT '';

ALTER TABLE video_scenes
    ADD COLUMN IF NOT EXISTS shot_type VARCHAR(32) NOT NULL DEFAULT '';

ALTER TABLE video_scenes
    ADD COLUMN IF NOT EXISTS camera_move VARCHAR(32) NOT NULL DEFAULT '';

UPDATE video_styles
SET name = '夜曲暗调电影风',
    description = '午夜深石板蓝渐变 + 中心聚光灯 + 确定性胶片颗粒 + 琥珀金焦点，适合硬核原理、科技与商业拆解。',
    updated_at = NOW()
WHERE id = 'style_builtin_swiss' AND user_id IS NULL;

UPDATE video_styles
SET name = '寓言暖纸科普风',
    description = '暖米白纸张底色 + 深墨排印 + 朱砂红重点标注与克制几何隐喻，适合人文、心理、实操与认知拆解。',
    updated_at = NOW()
WHERE id = 'style_builtin_paper' AND user_id IS NULL;

UPDATE video_styles
SET name = '极简工程蓝图风',
    description = '哑光深石墨蓝图网格 + 电光薄荷绿数据动效与等宽刻度标注，适合工程原理、复盘与趋势分析。',
    updated_at = NOW()
WHERE id = 'style_builtin_data' AND user_id IS NULL;
