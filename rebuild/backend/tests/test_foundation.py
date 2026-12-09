import json
import logging
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError
from sqlalchemy.exc import OperationalError

from schedora.app import create_app
from schedora.config import Settings, load_settings
from schedora.database import Database
from schedora.observability import JsonFormatter


@pytest.fixture
def settings() -> Settings:
    return Settings(
        database_url=SecretStr("postgresql+psycopg://test@localhost/foundation"),
        cors_origins=["http://localhost:5174"],
        environment="test",
    )


def test_liveness_and_correlated_problem(settings: Settings) -> None:
    with TestClient(create_app(settings)) as client:
        supplied = str(uuid4())
        live = client.get("/api/v1/health/live", headers={"X-Request-ID": supplied})
        assert live.status_code == 200
        assert live.json() == {"status": "ok"}
        assert live.headers["X-Request-ID"] == supplied
        missing = client.get("/api/v1/missing", headers={"X-Request-ID": "invalid"})
        assert missing.status_code == 404
        assert missing.headers["Content-Type"] == "application/problem+json"
        assert UUID(missing.json()["request_id"]).version == 4
        assert missing.json()["request_id"] == missing.headers["X-Request-ID"]
        method = client.post("/api/v1/health/live")
        assert method.status_code == 405
        assert method.headers["Allow"] == "GET"


def test_metrics_authentication_and_labels(settings: Settings) -> None:
    secret = "synthetic-only-" * 4
    settings.metrics_token = SecretStr(secret)
    with TestClient(create_app(settings)) as client:
        client.get("/api/v1/private-synthetic-identifier")
        assert client.get("/internal/metrics").status_code == 404
        metrics = client.get("/internal/metrics", headers={"Authorization": f"Bearer {secret}"})
    assert metrics.status_code == 200
    assert "schedora_http_request_seconds" in metrics.text
    assert "private-synthetic-identifier" not in metrics.text
    assert secret not in metrics.text


def test_secret_files_reject_ambiguous_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "database-url"
    source.write_text("postgresql+psycopg://test@localhost/foundation\n", encoding="utf-8")
    monkeypatch.delenv("SCHEDORA_DATABASE_URL", raising=False)
    monkeypatch.setenv("SCHEDORA_DATABASE_URL_FILE", str(source))
    assert load_settings().connection_url().database == "foundation"
    monkeypatch.setenv("SCHEDORA_DATABASE_URL", "ambiguous")
    with pytest.raises(ValueError, match="mutually exclusive"):
        load_settings()


@pytest.mark.parametrize(
    ("revision", "status", "database"),
    [
        ("20261209_20", 200, "ready"),
        (None, 503, "migration_required"),
        ("outdated", 503, "migration_required"),
    ],
)
def test_readiness_requires_migration_head(
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    revision: str | None,
    status: int,
    database: str,
) -> None:
    monkeypatch.setattr(Database, "migration_revision", lambda _: revision)
    with TestClient(create_app(settings)) as client:
        result = client.get("/api/v1/health/ready")
    assert result.status_code == status
    assert result.json()["database"] == database


def test_health_and_errors_redact_exception_details(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    def unavailable(_: Database) -> str:
        raise OperationalError(None, None, RuntimeError("sensitive connection information"))

    def unexpected(_: Database) -> str:
        raise RuntimeError("sensitive application information")

    with TestClient(create_app(settings)) as client:
        monkeypatch.setattr(Database, "migration_revision", unavailable)
        degraded = client.get("/api/v1/health/ready")
        assert degraded.status_code == 503
        assert degraded.json() == {"status": "degraded", "database": "unavailable"}
        monkeypatch.setattr(Database, "migration_revision", unexpected)
        failed = client.get("/api/v1/health/ready", headers={"Origin": "http://localhost:5174"})
        assert failed.status_code == 500
        assert failed.json()["code"] == "internal_error"
        assert "sensitive" not in failed.text
        assert failed.headers["access-control-allow-origin"] == "http://localhost:5174"


def test_cors_is_allowlisted(settings: Settings) -> None:
    with TestClient(create_app(settings)) as client:
        request = {"Access-Control-Request-Method": "GET"}
        allowed = client.options(
            "/api/v1/health/ready", headers={**request, "Origin": "http://localhost:5174"}
        )
        denied = client.options(
            "/api/v1/health/ready", headers={**request, "Origin": "https://other.invalid"}
        )
    assert allowed.status_code == 200
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:5174"
    assert denied.status_code == 400
    assert "access-control-allow-origin" not in denied.headers


@pytest.mark.parametrize("origin", ["*", "https://*.example.com", "https://example.com/"])
def test_malformed_origins_are_rejected(settings: Settings, origin: str) -> None:
    with pytest.raises(ValidationError, match="explicit HTTP"):
        Settings(database_url=settings.database_url, cors_origins=[origin])


def test_logging_has_structured_request_fields() -> None:
    request_id = str(uuid4())
    record = logging.getLogger("schedora").makeRecord(
        "schedora",
        logging.INFO,
        "",
        0,
        "request_completed",
        (),
        None,
        extra={"request_id": request_id},
    )
    fields = json.loads(JsonFormatter().format(record))
    assert fields["event"] == "request_completed"
    assert fields["request_id"] == request_id
