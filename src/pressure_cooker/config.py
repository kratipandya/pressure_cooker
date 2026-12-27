"""App settings, read from environment variables and the .env file."""

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env", extra="ignore")

    database_path: Path = PROJECT_ROOT / "data" / "db" / "pressure_cooker.db"
    tracker_dir: Path = PROJECT_ROOT / "data" / "raw" / "tracker"
    profile_path: Path = PROJECT_ROOT / "data" / "profile" / "profile.yaml"
    custom_foods_path: Path = PROJECT_ROOT / "data" / "profile" / "custom_foods.yaml"
    ollama_base_url: str = "http://127.0.0.1:11434"
    chat_model: str = "qwen3.5:9b"
    embed_model: str = "nomic-embed-text"
    usda_api_key: SecretStr = SecretStr("")  # SecretStr: never printed or logged


@lru_cache
def get_settings() -> Settings:
    """Load settings once and reuse them."""
    return Settings()
