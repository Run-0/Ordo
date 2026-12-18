-- Ordo v2: Flexible per-user embedding dimensions, model isolation, and indexing error tracking.
-- Never modify executed V1__init_schema.sql; all schema evolution belongs in V2+.

ALTER TABLE sources
    ALTER COLUMN embedding_model TYPE VARCHAR(160);

ALTER TABLE sources
    ADD COLUMN IF NOT EXISTS index_error TEXT;

DROP INDEX IF EXISTS idx_source_chunks_embedding;

ALTER TABLE source_chunks
    ALTER COLUMN embedding TYPE vector USING embedding::vector;

ALTER TABLE source_chunks
    ADD COLUMN IF NOT EXISTS embedding_model VARCHAR(160);

ALTER TABLE source_chunks
    ADD COLUMN IF NOT EXISTS embedding_dim INT;

UPDATE source_chunks c
SET embedding_model = COALESCE(NULLIF(s.embedding_model, ''), 'BAAI/bge-small-zh-v1.5'),
    embedding_dim = COALESCE(s.embedding_dim, vector_dims(c.embedding))
FROM sources s
WHERE c.user_id = s.user_id
  AND c.source_id = s.id
  AND c.embedding IS NOT NULL
  AND (c.embedding_model IS NULL OR c.embedding_dim IS NULL);

-- Partial HNSW expression indexes for the three most common dense vector dimensions.
-- Other dimensions (e.g. 768 / 2048 / 3072) automatically use exact cosine scan scoped by user_id.
CREATE INDEX IF NOT EXISTS idx_source_chunks_embedding_512
    ON source_chunks USING hnsw ((embedding::vector(512)) vector_cosine_ops)
    WHERE chunk_type = 'child' AND embedding IS NOT NULL AND embedding_dim = 512;

CREATE INDEX IF NOT EXISTS idx_source_chunks_embedding_1024
    ON source_chunks USING hnsw ((embedding::vector(1024)) vector_cosine_ops)
    WHERE chunk_type = 'child' AND embedding IS NOT NULL AND embedding_dim = 1024;

CREATE INDEX IF NOT EXISTS idx_source_chunks_embedding_1536
    ON source_chunks USING hnsw ((embedding::vector(1536)) vector_cosine_ops)
    WHERE chunk_type = 'child' AND embedding IS NOT NULL AND embedding_dim = 1536;

CREATE INDEX IF NOT EXISTS idx_source_chunks_user_model_dim
    ON source_chunks (user_id, chunk_type, embedding_model, embedding_dim)
    WHERE chunk_type = 'child' AND embedding IS NOT NULL;
