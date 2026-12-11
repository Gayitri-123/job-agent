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
    storage_backend: str = "auto"         # auto (disk + DB backup) | disk | db
    redact_pii_for_ai: bool = True        # strip direct identifiers before sending to cloud AI providers
    cors_origins: str = "http://localhost:3010,http://127.0.0.1:3010"
    run_worker: bool = True
    worker_poll_seconds: float = 1.0

    # Outgoing email for the job agent.
    #   outbox   – nothing is sent; emails are stored and shown on the Agent page (default, safe for testing)
    #   smtp     – sent through SMTP_* (the agency's own mailbox, e.g. Microsoft 365 or Google Workspace)
    mail_mode: str = "outbox"
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_starttls: bool = True
    mail_from: str | None = None          # e.g. "Job Agent Recruitment <applications@agency.co.uk>"
    # If set, every email goes to this address instead of the real recipient (for testing with real SMTP).
    # Redirected applications are never marked Applied.
    mail_redirect_to: str | None = None
    liveness_check: bool = True           # check a posting is still open before applying (network; never blocks on errors)
    liveness_timeout: float = 6.0
    run_agent_scheduler: bool = True      # daily agent run inside the API process

    # Authorised job feeds (optional)
    reed_api_key: str | None = None
    adzuna_app_id: str | None = None
    adzuna_app_key: str | None = None
    jooble_api_key: str | None = None
    careerjet_affid: str | None = None
    careerjet_user_ip: str = "81.2.69.142"
    greenhouse_board_api_key: str | None = None

    # Optional first-boot bootstrap for fresh production deployments
    seed_demo_on_startup: bool = False
    purge_demo_data: bool = True
    enable_demo_feed: bool = False
    allow_demo_in_production: bool = False
    allow_registration: bool = True
    bootstrap_admin_email: str | None = None
    bootstrap_admin_password: str | None = None
    bootstrap_force_password_reset: bool = False
    bootstrap_admin_name: str = "AIMU Global Admin"
    bootstrap_agency_name: str | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
