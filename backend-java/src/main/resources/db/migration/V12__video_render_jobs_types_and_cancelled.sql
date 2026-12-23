-- Ordo V2 Video Engine V12: support PROP_LIBRARY, PROP_SYNC_SCENES, SCENE_VLM_REFINE job types and CANCELLED status

ALTER TABLE video_render_jobs
    ALTER COLUMN job_type TYPE VARCHAR(32);

ALTER TABLE video_render_jobs
    DROP CONSTRAINT IF EXISTS video_render_jobs_job_type_check;

ALTER TABLE video_render_jobs
    ADD CONSTRAINT video_render_jobs_job_type_check
    CHECK (job_type IN (
        'STYLE_PREVIEW',
        'SCENE_CODE',
        'GENERATE_ALL',
        'SCENE_RENDER',
        'FINAL_MUX',
        'PROP_LIBRARY',
        'PROP_SYNC_SCENES',
        'SCENE_VLM_REFINE'
    ));

ALTER TABLE video_render_jobs
    DROP CONSTRAINT IF EXISTS video_render_jobs_status_check;

ALTER TABLE video_render_jobs
    ADD CONSTRAINT video_render_jobs_status_check
    CHECK (status IN ('QUEUED', 'RUNNING', 'DONE', 'FAILED', 'CANCELLED'));
