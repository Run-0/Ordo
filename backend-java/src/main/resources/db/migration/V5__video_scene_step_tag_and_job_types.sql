-- Ordo V2 Video Engine V5: persist scene step_tag & allow GENERATE_ALL async job type

ALTER TABLE video_scenes
    ADD COLUMN IF NOT EXISTS step_tag VARCHAR(40) NOT NULL DEFAULT '';

ALTER TABLE video_render_jobs
    DROP CONSTRAINT IF EXISTS video_render_jobs_job_type_check;

ALTER TABLE video_render_jobs
    ADD CONSTRAINT video_render_jobs_job_type_check
    CHECK (job_type IN ('STYLE_PREVIEW', 'SCENE_CODE', 'GENERATE_ALL', 'SCENE_RENDER', 'FINAL_MUX'));
