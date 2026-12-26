-- Add explicit API protocol selection per provider (OpenAI Chat Completions vs OpenAI Responses API)

ALTER TABLE user_providers
    ADD COLUMN IF NOT EXISTS api_protocol VARCHAR(32) NOT NULL DEFAULT 'openai_chat';

ALTER TABLE user_providers
    DROP CONSTRAINT IF EXISTS user_providers_api_protocol_check;

UPDATE user_providers
    SET api_protocol = 'openai_chat'
    WHERE api_protocol NOT IN ('openai_chat', 'openai_responses');

ALTER TABLE user_providers
    ADD CONSTRAINT user_providers_api_protocol_check
    CHECK (api_protocol IN ('openai_chat', 'openai_responses'));
