"""Application configuration loaded from environment variables."""
from functools import lru_cache
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )

    database_url: str = "sqlite:///./wardrobe.db"
    # Comma-separated list of allowed CORS origins. Accepts both
    # localhost and 127.0.0.1 so the dev server works regardless of
    # which host the user opens it on. Parsed into a list lazily so
    # pydantic-settings 2.6 (no NoDecode) doesn't try to JSON-decode it.
    frontend_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    def get_cors_origins(self) -> list[str]:
        return [s.strip() for s in self.frontend_origins.split(",") if s.strip()]

    session_secret: str = Field(default="dev-only-do-not-use-in-prod")
    session_cookie_name: str = "wardrobe_session"
    csrf_cookie_name: str = "wardrobe_csrf"

    password_reset_ttl: int = 3600


@lru_cache
def get_settings() -> Settings:
    return Settings()
