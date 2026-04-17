from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Event Management"
    environment: str = "dev"

    database_url: str | None = Field(default=None, validation_alias="DATABASE_URL")

    postgres_host: str = Field(default="localhost", validation_alias="POSTGRES_HOST")
    postgres_port: int = Field(default=5432, validation_alias="POSTGRES_PORT")
    postgres_user: str = Field(default="event_user", validation_alias="POSTGRES_USER")
    postgres_password: str = Field(default="event_pass", validation_alias="POSTGRES_PASSWORD")
    postgres_db: str = Field(default="event_platform", validation_alias="POSTGRES_DB")

    admin_api_key: str = "change-me"

    cors_origins: list[str] = ["http://localhost:4200", "http://127.0.0.1:4200"]

    organizer_username: str = Field(default="organizer", validation_alias="ORGANIZER_USERNAME")
    organizer_password: str = Field(default="organizer", validation_alias="ORGANIZER_PASSWORD")

    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_from: str | None = None
    smtp_use_tls: bool = True

    def model_post_init(self, __context) -> None:
        if not self.database_url:
            self.database_url = (
                f"postgresql+asyncpg://{self.postgres_user}:{self.postgres_password}"
                f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
            )


settings = Settings()
