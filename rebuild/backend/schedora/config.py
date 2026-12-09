import os
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="SCHEDORA_", hide_input_in_errors=True, env_ignore_empty=True
    )

    environment: Literal["development", "test", "production"] = "development"
    database_url: SecretStr
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    cors_origins: list[str] = Field(default_factory=list)
    deployment_mode: Literal["saas", "on_premise"] = "saas"
    university_id: UUID | None = None
    auth_origin: str = "http://127.0.0.1:5174"
    secure_cookies: bool = True
    session_lifetime_seconds: int = Field(default=28800, ge=1)
    session_idle_seconds: int = Field(default=1800, ge=1)
    mfa_key: SecretStr | None = None
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_sender: str | None = None
    smtp_user: str | None = None
    smtp_password: SecretStr | None = None
    mail_directory: Path | None = None
    runtime_database_url: SecretStr | None = None
    process_role: Literal["api", "worker", "migration"] = "api"
    metrics_token: SecretStr | None = None
    worker_metrics_port: int | None = Field(default=None, ge=1024, le=65535)

    @model_validator(mode="after")
    def validate_deployment(self) -> "Settings":
        if (self.deployment_mode == "on_premise") != (self.university_id is not None):
            raise ValueError("configure a university ID only and always in on-premise mode")
        self.validate_origins([self.auth_origin])
        if bool(self.smtp_user) != bool(self.smtp_password) or bool(self.smtp_host) != bool(
            self.smtp_sender
        ):
            raise ValueError("SMTP settings must be complete")
        if self.environment == "production" and (
            not self.auth_origin.startswith("https://")
            or not self.secure_cookies
            or (self.process_role == "api" and not self.smtp_host)
            or self.mail_directory is not None
        ):
            raise ValueError("production requires HTTPS cookies and SMTP")
        if self.environment == "production" and (
            self.connection_url().query.get("sslmode") != "verify-full"
            or not self.connection_url().query.get("sslrootcert")
        ):
            raise ValueError("production PostgreSQL requires sslmode=verify-full and a trusted CA")
        if self.metrics_token and len(self.metrics_token.get_secret_value()) < 32:
            raise ValueError("metrics credentials require at least 32 characters")
        return self

    @field_validator("database_url")
    @classmethod
    def require_postgresql(cls, value: SecretStr) -> SecretStr:
        try:
            url = make_url(value.get_secret_value())
        except ArgumentError:
            raise ValueError("Invalid PostgreSQL connection URL") from None
        if url.drivername != "postgresql+psycopg" or not url.database:
            raise ValueError("Use a postgresql+psycopg URL with a database name")
        return value

    @field_validator("cors_origins")
    @classmethod
    def validate_origins(cls, origins: list[str]) -> list[str]:
        for origin in origins:
            parsed = urlsplit(origin)
            if (
                parsed.scheme not in {"http", "https"}
                or parsed.hostname is None
                or parsed.username is not None
                or "*" in parsed.netloc
                or parsed.path
                or parsed.query
                or parsed.fragment
                or origin != f"{parsed.scheme}://{parsed.netloc}"
            ):
                raise ValueError("CORS origins must be explicit HTTP(S) origins")
            _ = parsed.port
        return origins

    def connection_url(self) -> URL:
        return make_url(self.database_url.get_secret_value())


def load_settings() -> Settings:
    secrets = {}
    fields = ("database_url", "runtime_database_url", "smtp_password", "mfa_key", "metrics_token")
    for field in fields:
        variable = f"SCHEDORA_{field.upper()}"
        path = os.environ.get(f"{variable}_FILE")
        if path:
            if os.environ.get(variable):
                raise ValueError(f"{variable} and its file setting are mutually exclusive")
            try:
                with Path(path).open(encoding="utf-8") as file:
                    value = file.read(4097).rstrip("\r\n")
            except OSError:
                raise ValueError(f"{variable} secret file is unreadable") from None
            if not value or len(value) > 4096 or "\n" in value or "\r" in value:
                raise ValueError(f"{variable} secret file is invalid")
            secrets[field] = value
    return Settings(**secrets)  # type: ignore[arg-type]
