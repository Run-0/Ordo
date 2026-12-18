-- Ordo V2 Video Engine V4: optional style/bgm (default "none") + user-imported BGM library

ALTER TABLE video_projects
    ALTER COLUMN style_id DROP NOT NULL;

ALTER TABLE video_projects
    ALTER COLUMN bgm_id SET DEFAULT '';

CREATE TABLE IF NOT EXISTS video_bgms (
    id VARCHAR(64) PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name VARCHAR(80) NOT NULL,
    file_path TEXT NOT NULL,
    media_url TEXT NOT NULL DEFAULT '',
    bpm INT NOT NULL DEFAULT 120,
    beat_offset_ms INT NOT NULL DEFAULT 0,
    duration_ms INT NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_video_bgms_user_created
    ON video_bgms(user_id, created_at DESC);
