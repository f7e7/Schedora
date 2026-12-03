from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="SCHEDORA_", extra="ignore", hide_input_in_errors=True
    )

    environment: Literal["development", "test", "production"] = "development"
    database_url: SecretStr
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

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: SecretStr) -> SecretStr:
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
