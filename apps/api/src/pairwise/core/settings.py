from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LEGACY_DEMO_EMAIL = "reviewer@pairwise.example"
DEMO_WORKSPACE = "Northstar Finance"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PAIRWISE_")

    database_url: str = "postgresql+psycopg://pairwise:pairwise-local@localhost/pairwise"
    redis_url: str = "redis://localhost:6379/0"
    storage: Path = Path(".pairwise/uploads")
    secure_cookie: bool = True
    demo: bool = False
    public_origin: str | None = None
    upload_bytes: int = 20 * 1024 * 1024
    upload_rows: int = 100_000
    retention_days: int = 30
    session_hours: int = 12

    @field_validator("public_origin", mode="before")
    @classmethod
    def blank_origin(cls, value: str | None) -> str | None:
        return value or None


settings = Settings()
