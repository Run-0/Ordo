-- Decouple provider thinking protocol dialect from user-facing thinking mode (default / off / on)

ALTER TABLE user_providers
    ADD COLUMN IF NOT EXISTS thinking_dialect VARCHAR(32) NOT NULL DEFAULT 'none';

-- Migrate legacy V9 combined thinking_mode values into thinking_dialect
UPDATE user_providers
    SET thinking_dialect = 'dashscope'
    WHERE thinking_mode = 'off_enable_thinking' OR id = 'Qwen';

UPDATE user_providers
    SET thinking_dialect = 'deepseek_object'
    WHERE thinking_mode = 'off_thinking_disabled' OR id IN ('DeepSeek', 'MiMo', 'Zhipu', 'Doubao');

UPDATE user_providers
    SET thinking_dialect = 'openai_effort'
    WHERE thinking_mode = 'off_reasoning_effort' OR id = 'OpenAI';

-- Normalize thinking_mode into clean 3-state enum; default to 'default' to prevent cross-model 400s
ALTER TABLE user_providers
    DROP CONSTRAINT IF EXISTS user_providers_thinking_mode_check;

UPDATE user_providers
    SET thinking_mode = 'default'
    WHERE thinking_mode NOT IN ('default', 'off', 'on');

ALTER TABLE user_providers
    ADD CONSTRAINT user_providers_thinking_mode_check
    CHECK (thinking_mode IN ('default', 'off', 'on'));

ALTER TABLE user_providers
    DROP CONSTRAINT IF EXISTS user_providers_thinking_dialect_check;

ALTER TABLE user_providers
    ADD CONSTRAINT user_providers_thinking_dialect_check
    CHECK (thinking_dialect IN ('none', 'dashscope', 'deepseek_object', 'openai_effort'));
