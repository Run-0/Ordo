-- Allow users to configure per-provider thinking-control protocol instead of hardcoding vendor hosts

ALTER TABLE user_providers
    ADD COLUMN IF NOT EXISTS thinking_mode VARCHAR(32) NOT NULL DEFAULT 'default';

ALTER TABLE user_providers
    DROP CONSTRAINT IF EXISTS user_providers_thinking_mode_check;

ALTER TABLE user_providers
    ADD CONSTRAINT user_providers_thinking_mode_check
    CHECK (thinking_mode IN ('default', 'off_enable_thinking', 'off_thinking_disabled', 'off_reasoning_effort'));

-- Preserve prior default behavior for built-in presets while leaving custom providers on 'default'
UPDATE user_providers
    SET thinking_mode = 'off_thinking_disabled'
    WHERE id IN ('DeepSeek', 'MiMo') AND thinking_mode = 'default';

UPDATE user_providers
    SET thinking_mode = 'off_enable_thinking'
    WHERE id = 'Qwen' AND thinking_mode = 'default';
