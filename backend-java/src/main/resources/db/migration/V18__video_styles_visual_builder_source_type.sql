-- Ordo Video Engine: allow 'visual_builder' in video_styles.source_type CHECK constraint
ALTER TABLE video_styles
    DROP CONSTRAINT IF EXISTS video_styles_source_type_check;

ALTER TABLE video_styles
    ADD CONSTRAINT video_styles_source_type_check
    CHECK (source_type IN ('builtin', 'imported_md', 'forked', 'visual_builder'));
