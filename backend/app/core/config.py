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
    # Light extraction stages run on a cheaper model; scouting and plan writing stay on `model`.
    fast_model: str = "claude-haiku-5-5"
    fast_stages: str = "parse_intent,refine_decide"
    # Used only for the cost estimate shown in monitoring; set to your model's pricing.
    # Defaults match claude-sonnet-5-5 ($2 / $10 per million tokens); Haiku 5.5 is 0.10 / 0.50.
    price_input_per_mtok: float = 2.0
    price_output_per_mtok: float = 10.0
    # $/MTok (input, output) for models we know; anything else falls back to the two above.
    known_prices: dict[str, tuple[float, float]] = {
        "claude-sonnet-5-5": (2.0, 10.0),
        "claude-haiku-5-5": (0.10, 0.50),
    }
    # Cost guards
    max_destinations: int = 6  # named places compared in one request
    max_llm_calls_per_request: int = 40
    max_concurrent_turns: int = 3
    rate_limit_per_minute: int = 8  # chat requests per client IP; 0 disables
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
