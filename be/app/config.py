"""Application configuration loaded via Pydantic Settings."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Runtime configuration for the Movie Predictor inference backend."""

    model_config = SettingsConfigDict(
        env_file=BACKEND_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    model_dir: Path = Path("models")
    dataset_path: Path = Path("data/movies_clean.csv")
    database_url: str | None = None
    allow_unavailable_models: bool = False
    model_tag: str = "director_history"
    log_level: str = "INFO"
    cors_origins: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def resolve_relative_paths(self) -> "Settings":
        """Resolve relative artifact paths against the backend root directory."""
        if not self.model_dir.is_absolute():
            self.model_dir = (BACKEND_ROOT / self.model_dir).resolve()
        else:
            self.model_dir = self.model_dir.resolve()

        if not self.dataset_path.is_absolute():
            self.dataset_path = (BACKEND_ROOT / self.dataset_path).resolve()
        else:
            self.dataset_path = self.dataset_path.resolve()

        self.log_level = self.log_level.strip().upper() or "INFO"
        self.model_tag = self.model_tag.strip() or "director_history"
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
