from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(ROOT_DIR / ".env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Application
    app_name: str = "Scent Scrapper API"
    app_version: str = "0.1.0"
    app_env: Literal["development", "staging", "production", "test"] = "development"
    app_debug: bool = True
    app_host: str = "0.0.0.0"
    app_port: int = 8000
    log_level: str = "INFO"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Database
    database_url: str = (
        "postgresql+asyncpg://scent:scent_dev_password@localhost:5432/scent_scrapper"
    )

    # RabbitMQ
    rabbitmq_url: str = "amqp://scent:scent_dev_password@localhost:5672/"

    # Notifications - Email
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_use_tls: bool = False
    smtp_from: str = "alerts@scent-scrapper.local"
    alert_email_to: str = "user@scent-scrapper.local"

    # Notifications - ntfy
    ntfy_base_url: str = "https://ntfy.sh"
    ntfy_topic: str = "scent-scrapper-dev-alerts"
    ntfy_token: str = ""
    alert_cooldown_hours: int = 24
    scheduler_interval_minutes: int = Field(default=360, ge=1)

    # Scraping
    scraper_default_timeout_seconds: int = Field(default=15, ge=1)
    scraper_live_cache_ttl_seconds: int = Field(default=900, ge=0)
    scraper_user_agent: str = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    )
    mercadolivre_access_token: str = ""

    # Recommendations
    embedding_model_name: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    embedding_dimensions: int = 384
    fastembed_cache_path: str = str(ROOT_DIR / "data" / "cache" / "fastembed")

    # Static Frontend Bundle (SPA)
    frontend_dist_dir: str = str(ROOT_DIR / "frontend" / "dist")

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
