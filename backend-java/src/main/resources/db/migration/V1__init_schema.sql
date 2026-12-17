-- Ordo v2 PostgreSQL 16 + pgvector full initial schema
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

INSERT INTO meta (key, value) VALUES ('schema_version', '2')
ON CONFLICT (key) DO NOTHING;

CREATE TABLE IF NOT EXISTS users (
    id BIGSERIAL PRIMARY KEY,
    email VARCHAR(255) NOT NULL UNIQUE,
    display_name VARCHAR(80) NOT NULL DEFAULT '',
    password_hash TEXT NOT NULL DEFAULT '',
    role VARCHAR(32) NOT NULL DEFAULT 'user',
    status VARCHAR(32) NOT NULL DEFAULT 'active',
    token_version INT NOT NULL DEFAULT 1,
    email_verified_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_login_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS user_meta (
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    key VARCHAR(128) NOT NULL,
    value TEXT NOT NULL,
    PRIMARY KEY (user_id, key)
);

CREATE TABLE IF NOT EXISTS refresh_tokens (
    id VARCHAR(64) PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash VARCHAR(128) NOT NULL UNIQUE,
    user_agent VARCHAR(255),
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS user_providers (
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    id VARCHAR(128) NOT NULL,
    name VARCHAR(128) NOT NULL,
    custom BOOLEAN NOT NULL DEFAULT FALSE,
    no_key_needed BOOLEAN NOT NULL DEFAULT FALSE,
    base_url TEXT NOT NULL,
    key_link TEXT NOT NULL DEFAULT '',
    models_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    selected_models_json JSONB,
    encrypted_api_key TEXT,
    key_hint VARCHAR(64) NOT NULL DEFAULT '',
    verified_at TIMESTAMPTZ,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (user_id, id)
);

CREATE TABLE IF NOT EXISTS profiles (
    user_id BIGINT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    audience TEXT NOT NULL,
    positioning TEXT NOT NULL,
    platform TEXT NOT NULL,
    tone TEXT NOT NULL,
    writing_rules TEXT NOT NULL DEFAULT '',
    weekly_hours INT NOT NULL,
    goal TEXT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS sources (
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    id VARCHAR(64) NOT NULL,
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    url TEXT NOT NULL DEFAULT '',
    source_type VARCHAR(64),
    kind VARCHAR(32) NOT NULL DEFAULT 'knowledge',
    index_status VARCHAR(16) NOT NULL DEFAULT 'pending',
    indexed_at TIMESTAMPTZ,
    embedding_model VARCHAR(64),
    embedding_dim INT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (user_id, id)
);

CREATE TABLE IF NOT EXISTS source_chunks (
    id VARCHAR(64) PRIMARY KEY,
    user_id BIGINT NOT NULL,
    source_id VARCHAR(64) NOT NULL,
    parent_id VARCHAR(64),
    chunk_type VARCHAR(16) NOT NULL CHECK (chunk_type IN ('parent', 'child')),
    section_title TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL,
    tsv TSVECTOR,
    embedding vector(512),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    FOREIGN KEY (user_id, source_id) REFERENCES sources(user_id, id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS items (
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    id VARCHAR(64) NOT NULL,
    title TEXT NOT NULL,
    angle TEXT NOT NULL DEFAULT '',
    reason TEXT NOT NULL DEFAULT '',
    estimated_minutes INT NOT NULL DEFAULT 30,
    status VARCHAR(32) NOT NULL DEFAULT 'planned',
    body TEXT NOT NULL DEFAULT '',
    revision INT NOT NULL DEFAULT 1,
    review_json JSONB,
    ai_json JSONB,
    versions_json JSONB,
    published_url TEXT,
    published_at TIMESTAMPTZ,
    published_title TEXT,
    metrics_json JSONB,
    external_record BOOLEAN NOT NULL DEFAULT FALSE,
    note_format VARCHAR(64),
    archived BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (user_id, id)
);

CREATE TABLE IF NOT EXISTS item_sources (
    user_id BIGINT NOT NULL,
    item_id VARCHAR(64) NOT NULL,
    source_id VARCHAR(64) NOT NULL,
    position INT NOT NULL,
    PRIMARY KEY (user_id, item_id, source_id),
    FOREIGN KEY (user_id, item_id) REFERENCES items(user_id, id) ON DELETE CASCADE,
    FOREIGN KEY (user_id, source_id) REFERENCES sources(user_id, id) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS playbooks (
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    id VARCHAR(64) NOT NULL,
    rule TEXT NOT NULL,
    scope VARCHAR(32) NOT NULL DEFAULT 'all',
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    source_label TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (user_id, id)
);

CREATE TABLE IF NOT EXISTS diagnoses (
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    id VARCHAR(64) NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    payload_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (user_id, id)
);

CREATE TABLE IF NOT EXISTS events (
    seq BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    id VARCHAR(64) NOT NULL,
    type VARCHAR(64) NOT NULL,
    message TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (user_id, id)
);

CREATE TABLE IF NOT EXISTS ai_guard_settings (
    user_id BIGINT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    daily_limit_cny NUMERIC(10, 4),
    last_daily_limit_cny NUMERIC(10, 4),
    timezone VARCHAR(64) NOT NULL DEFAULT 'Asia/Shanghai',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS ai_usage_logs (
    seq BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    id VARCHAR(64) NOT NULL,
    day_key VARCHAR(16) NOT NULL,
    provider VARCHAR(128) NOT NULL,
    model VARCHAR(128) NOT NULL,
    status VARCHAR(32) NOT NULL,
    prompt_tokens INT NOT NULL DEFAULT 0,
    completion_tokens INT NOT NULL DEFAULT 0,
    total_tokens INT NOT NULL DEFAULT 0,
    estimated_cny NUMERIC(10, 4) NOT NULL DEFAULT 0,
    error_message TEXT,
    response_shape_json JSONB,
    task_label VARCHAR(128),
    trace_id VARCHAR(64),
    ttft_ms INT,
    latency_ms INT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMPTZ,
    UNIQUE (user_id, id)
);

-- Indexes
CREATE INDEX IF NOT EXISTS idx_refresh_tokens_user ON refresh_tokens(user_id, revoked_at);
CREATE INDEX IF NOT EXISTS idx_sources_user_created ON sources(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_sources_user_index_status ON sources(user_id, index_status);
CREATE INDEX IF NOT EXISTS idx_source_chunks_user_source ON source_chunks(user_id, source_id, chunk_type);
CREATE INDEX IF NOT EXISTS idx_source_chunks_tsv ON source_chunks USING GIN (tsv);
CREATE INDEX IF NOT EXISTS idx_source_chunks_embedding ON source_chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS idx_items_user_status_updated ON items(user_id, status, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_item_sources_user_source ON item_sources(user_id, source_id);
CREATE INDEX IF NOT EXISTS idx_playbooks_user_enabled_updated ON playbooks(user_id, enabled, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_diagnoses_user_created ON diagnoses(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_events_user_seq ON events(user_id, seq DESC);
CREATE INDEX IF NOT EXISTS idx_ai_usage_user_day ON ai_usage_logs(user_id, day_key, status);
