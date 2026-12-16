from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    app_name: str = "AI Travel Planner"
    anthropic_api_key: str = ""
    model: str = "claude-sonnet-5-5"
    max_output_tokens: int = 6000
    # Used only for the cost estimate shown in monitoring; set to your model's pricing.
    price_input_per_mtok: float = 3.0
    price_output_per_mtok: float = 15.0
    logs_dir: str = str(ROOT_DIR / "logs")
    max_options: int = 4
    candidate_pool: int = 8
    cors_origins: str = "http://localhost:3000"

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings = Settings()
    Path(settings.logs_dir).mkdir(parents=True, exist_ok=True)
    return settings
