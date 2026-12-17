from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "dev"
    agent_port: int = 8001
    internal_token: str = "ordo-dev-internal-token-change-me"


settings = Settings()
