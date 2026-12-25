-- Ordo Video Engine V6 hotfix: allow 'silent' in video_projects.audio_mode CHECK constraint
ALTER TABLE video_projects
    DROP CONSTRAINT IF EXISTS video_projects_audio_mode_check;

ALTER TABLE video_projects
    ADD CONSTRAINT video_projects_audio_mode_check
    CHECK (audio_mode IN ('cinema_sfx', 'beat_sync', 'narrated', 'silent'));
