from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from cryptography.fernet import Fernet
from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="SCHEDORA_", env_ignore_empty=True, extra="ignore", hide_input_in_errors=True
    )

    environment: Literal["development", "test", "production"] = "development"
    database_url: SecretStr
    api_database_url: SecretStr | None = None
    worker_database_url: SecretStr | None = None
    redis_url: SecretStr
    default_academic_timezone: str = "UTC"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    otlp_traces_endpoint: str | None = None

    storage_driver: Literal["local", "s3"] = "local"
    storage_directory: Path = Path("var/objects")
    s3_bucket: str | None = None
    s3_endpoint_url: str | None = None
    s3_region: str = "us-east-1"

    job_soft_limit_seconds: int = Field(default=30, ge=1, le=3600)
    job_hard_limit_seconds: int = Field(default=40, ge=2, le=3600)
    job_dispatch_interval_seconds: int = Field(default=3, ge=1, le=60)
    job_redispatch_seconds: int = Field(default=20, ge=2, le=600)
    job_dispatch_batch_size: int = Field(default=25, ge=1, le=100)
    worker_concurrency: int = Field(default=2, ge=1, le=32)

    deployment_mode: Literal["saas", "on_premise"] = "saas"
    on_premise_tenant_id: UUID | None = None
    auth_origin: str = "http://127.0.0.1:5173"
    identity_key: SecretStr | None = None
    session_lifetime_seconds: int = Field(default=43200, ge=60, le=86400)
    session_idle_seconds: int = Field(default=1800, ge=30, le=86400)
    invitation_lifetime_seconds: int = Field(default=172800, ge=300, le=604800)
    reset_lifetime_seconds: int = Field(default=1800, ge=60, le=3600)
    mail_directory: Path = Path("var/mail")
    smtp_host: str | None = None
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_sender: str | None = None
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    oidc_issuer: str | None = None
    oidc_client_id: str | None = None
    oidc_client_secret: SecretStr | None = None

    @field_validator("database_url", "api_database_url", "worker_database_url")
    @classmethod
    def validate_database_url(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return None
        try:
            driver = make_url(value.get_secret_value()).drivername
        except (ArgumentError, ValueError):
            raise ValueError("use a postgresql+psycopg URL") from None
        if driver != "postgresql+psycopg":
            raise ValueError("use a postgresql+psycopg URL")
        return value

    @field_validator("redis_url")
    @classmethod
    def validate_redis_url(cls, value: SecretStr) -> SecretStr:
        url = urlsplit(value.get_secret_value())
        if url.scheme not in {"redis", "rediss"} or not url.hostname:
            raise ValueError("use a redis or rediss URL with a host")
        return value

    @field_validator("default_academic_timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ValueError, ZoneInfoNotFoundError) as error:
            raise ValueError("use an IANA time zone name") from error
        return value

    @model_validator(mode="after")
    def validate_limits(self) -> "Settings":
        if self.job_soft_limit_seconds >= self.job_hard_limit_seconds:
            raise ValueError("job soft limit must be less than the hard limit")
        if self.job_dispatch_interval_seconds >= self.job_redispatch_seconds:
            raise ValueError("job dispatch interval must be less than the redispatch window")
        if self.storage_driver == "s3" and not self.s3_bucket:
            raise ValueError("S3 storage requires a bucket")
        return self

    @model_validator(mode="after")
    def validate_identity(self) -> "Settings":
        origin = urlsplit(self.auth_origin)
        if (
            origin.scheme not in {"https", "http"}
            or not origin.hostname
            or origin.username is not None
            or origin.path
            or origin.query
            or origin.fragment
        ):
            raise ValueError("use an exact browser origin without a path")
        if origin.scheme == "http" and origin.hostname not in {"localhost", "127.0.0.1", "::1"}:
            raise ValueError("HTTP authentication is available only on loopback")
        if self.session_idle_seconds > self.session_lifetime_seconds:
            raise ValueError("session idle limit must not exceed the absolute lifetime")
        if self.deployment_mode == "on_premise" and self.on_premise_tenant_id is None:
            raise ValueError("on-premise mode requires the configured university UUID")
        if self.identity_key is not None:
            try:
                Fernet(self.identity_key.get_secret_value().encode())
            except ValueError:
                raise ValueError("identity key must be a Fernet key") from None
        if self.smtp_host and not self.smtp_sender:
            raise ValueError("SMTP requires a sender address")
        if bool(self.smtp_username) != bool(self.smtp_password):
            raise ValueError("configure SMTP username and password together")
        if any((self.oidc_issuer, self.oidc_client_id, self.oidc_client_secret)):
            issuer = urlsplit(self.oidc_issuer or "")
            if (
                issuer.scheme != "https"
                or not issuer.hostname
                or issuer.username is not None
                or issuer.query
                or issuer.fragment
                or not self.oidc_client_id
                or not self.oidc_client_secret
                or not self.identity_key
            ):
                raise ValueError(
                    "OIDC requires an HTTPS issuer, client credentials and identity key"
                )
        return self

    @property
    def secure_cookies(self) -> bool:
        return self.auth_origin.startswith("https://")
