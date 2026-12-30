from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "dev"
    agent_port: int = 8001
    backend_base_url: str = "http://127.0.0.1:8080"
    internal_token: str = "ordo-dev-internal-token-change-me"

    # PostgreSQL 16 + pgvector
    database_url: str = "postgresql://ordo:ordo_dev_pass@127.0.0.1:5432/ordo_v2"
    db_pool_min_size: int = 1
    db_pool_max_size: int = 10

    # Pluggable EmbeddingProvider: local_fastembed | openai_compatible | disabled
    embedding_provider: str = "local_fastembed"
    embedding_model: str = "BAAI/bge-small-zh-v1.5"
    embedding_dim: int = 512
    embedding_cache_dir: str = ""
    embedding_api_base_url: str = ""
    embedding_api_key: str = ""
    embedding_timeout_sec: float = 15.0

    # RAG chunking & RRF parameters
    rag_parent_size: int = 620
    rag_child_size: int = 240
    rag_child_overlap: int = 50
    rag_rrf_k: int = 60

    # LLM & TTS guardrails
    allow_local_http: bool = False
    llm_timeout_sec: float = 65.0
    llm_reasoner_timeout_sec: float = 120.0
    tts_timeout_sec: float = 15.0


settings = Settings()
