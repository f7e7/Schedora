from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from pytest import MonkeyPatch
from redis.exceptions import ConnectionError
from sqlalchemy.exc import OperationalError

from schedora.api.app import create_app
from schedora.config import Settings
from schedora.persistence.database import Database


def test_liveness_and_correlated_problem(settings: Settings) -> None:
    with TestClient(create_app(settings)) as client:
        response = client.get("/api/v1/health/live", headers={"X-Request-ID": "untrusted"})
        assert response.json() == {"status": "ok"}
        UUID(response.headers["X-Request-ID"])

        request_id = str(uuid4())
        response = client.get("/api/v1/missing", headers={"X-Request-ID": request_id})
        assert response.status_code == 404
        assert response.headers["Content-Type"] == "application/problem+json"
        assert response.json()["request_id"] == request_id
        assert response.json()["code"] == "not_found"
        assert response.headers["X-Request-ID"] == request_id

        metrics = client.get("/metrics").text
        assert 'route="/api/v1/health/live",status="200"' in metrics
        assert "/api/v1/missing" not in metrics


def test_readiness_distinguishes_dependency_failures(
    settings: Settings, monkeypatch: MonkeyPatch
) -> None:
    monkeypatch.setattr(Database, "ping", lambda _: None)
    with TestClient(create_app(settings, redis_ping=lambda: True)) as client:
        response = client.get("/api/v1/health/ready")
        assert response.status_code == 200
        assert response.json() == {"status": "ready", "checks": {"postgres": "up", "redis": "up"}}

    def unavailable() -> object:
        raise ConnectionError("internal information")

    def postgres_unavailable(_: Database) -> None:
        raise OperationalError("SELECT 1", {}, Exception("internal information"))

    monkeypatch.setattr(Database, "ping", postgres_unavailable)
    with TestClient(create_app(settings, redis_ping=unavailable)) as client:
        response = client.get("/api/v1/health/ready")
        assert response.status_code == 503
        assert response.json() == {
            "status": "degraded",
            "checks": {"postgres": "down", "redis": "down"},
        }
        assert "internal information" not in response.text


def test_validation_and_unexpected_errors_are_redacted(settings: Settings) -> None:
    app = create_app(settings)

    @app.get("/internal-test/{number}")
    def testing_route(number: int) -> None:
        raise RuntimeError(f"Sensitive internal context: {number}")

    with TestClient(app) as client:
        invalid = client.get("/internal-test/private-submitted-value")
        assert invalid.status_code == 422
        assert invalid.json()["errors"] == [{"field": "path.number", "code": "int_parsing"}]
        assert "private-submitted-value" not in invalid.text
        failure = client.get("/internal-test/1")
        assert failure.status_code == 500
        assert failure.json()["code"] == "internal_error"
        assert "Sensitive internal context" not in failure.text
