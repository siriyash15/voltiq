"""Application configuration loaded from environment variables."""

from functools import lru_cache

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    environment: str = Field(default="development")
    log_level: str = Field(default="INFO")
    firebase_project_id: str = Field(default="voltiq-local")
    firebase_auth_emulator_host: str | None = Field(default="localhost:9099")
    firestore_emulator_host: str | None = Field(default="localhost:8080")
    firebase_service_account_json: str | None = Field(default=None)
    cors_origins: str = Field(default="http://localhost:5173,http://127.0.0.1:5173")
    gemini_api_key: str | None = Field(default=None)
    gemini_model: str = Field(default="gemini-2.5-flash")

    @model_validator(mode="after")
    def _clear_default_emulators_in_production(self) -> "Settings":
        if self.environment.strip().lower() == "production":
            if self.firebase_auth_emulator_host == "localhost:9099":
                self.firebase_auth_emulator_host = None
            if self.firestore_emulator_host == "localhost:8080":
                self.firestore_emulator_host = None
        if self.firebase_auth_emulator_host == "":
            self.firebase_auth_emulator_host = None
        if self.firestore_emulator_host == "":
            self.firestore_emulator_host = None
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
