-- Ordo Video Engine V3: 16:9 pure-caption cinema mode, concept metaphors, 30s sample gate & multi-subtitle segments

ALTER TABLE video_projects
    ALTER COLUMN aspect_ratio SET DEFAULT '16:9',
    ALTER COLUMN audio_mode SET DEFAULT 'cinema_sfx';

ALTER TABLE video_projects
    ADD COLUMN IF NOT EXISTS world_preset VARCHAR(32) NOT NULL DEFAULT 'nocturne',
    ADD COLUMN IF NOT EXISTS concept_metaphors_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN IF NOT EXISTS sample_approved BOOLEAN NOT NULL DEFAULT FALSE;

ALTER TABLE video_scenes
    ADD COLUMN IF NOT EXISTS subtitles_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN IF NOT EXISTS draw_mode VARCHAR(32) NOT NULL DEFAULT 'concrete_action',
    ADD COLUMN IF NOT EXISTS sample_times_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN IF NOT EXISTS contact_sheet_url TEXT NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS blind_contact_sheet_url TEXT NOT NULL DEFAULT '';
