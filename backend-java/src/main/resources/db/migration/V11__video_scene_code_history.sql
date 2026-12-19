ALTER TABLE video_scenes
    ADD COLUMN IF NOT EXISTS code_history_json JSONB NOT NULL DEFAULT '[]'::jsonb;
