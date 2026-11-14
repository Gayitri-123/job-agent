from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Job Agent – Agency Edition"
    environment: str = "development"  # set to "production" to enforce secure configuration
    # SQLite for zero-setup local dev; set to postgresql+psycopg://... in production.
    database_url: str = "sqlite:///./jobagent.db"
    secret_key: str = "dev-only-secret-change-me"
    # Fernet key for field-level encryption of sensitive candidate data.
    # If unset, one is derived from secret_key (dev only).
    encryption_key: str | None = None
    access_token_minutes: int = 720

    # AI provider. With no key, a deterministic local engine is used.
    openai_api_key: str | None = None
    openai_model: str = "gpt-4o-mini"
    # Any OpenAI-compatible endpoint: OpenRouter (https://openrouter.ai/api/v1) or Ollama (http://localhost:11434/v1).
    openai_base_url: str | None = None
    # USD per 1M tokens (input, output) for cost tracking; override per deployment.
    openai_price_in: float = 0.15
    openai_price_out: float = 0.60

    storage_dir: str = "./storage"
    cors_origins: str = "http://localhost:3010,http://127.0.0.1:3010"
    run_worker: bool = True
    worker_poll_seconds: float = 1.0

    # Authorised job feeds (optional)
    reed_api_key: str | None = None
    adzuna_app_id: str | None = None
    adzuna_app_key: str | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
