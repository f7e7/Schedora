import secrets
from collections.abc import Iterator

from fastapi import APIRouter, HTTPException, Request, Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)
from prometheus_client.core import GaugeMetricFamily
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from schedora.database import Database

API_REGISTRY = CollectorRegistry()
WORKER_REGISTRY = CollectorRegistry()
REQUEST = Histogram(
    "schedora_http_request_seconds",
    "HTTP duration by route template and status class",
    ["method", "route", "status_class"],
    registry=API_REGISTRY,
)
DB_READY = Gauge(
    "schedora_database_ready", "Database is reachable and at migration head", registry=API_REGISTRY
)
STORAGE = Counter(
    "schedora_storage_failures",
    "Storage and dispatch failures by adapter",
    ["adapter"],
    registry=API_REGISTRY,
)
WORKER_REGISTRY.register(STORAGE)
SOLVER = Histogram(
    "schedora_solver_seconds", "Solver attempt wall duration", ["outcome"], registry=WORKER_REGISTRY
)
RECOVERY = Counter(
    "schedora_worker_recoveries",
    "Worker lease recoveries and poll retries",
    ["reason"],
    registry=WORKER_REGISTRY,
)
DELIVERY = Counter(
    "schedora_notification_attempts",
    "Notification dispatch outcomes",
    ["status"],
    registry=WORKER_REGISTRY,
)

OUTCOMES = {
    "OPTIMAL",
    "FEASIBLE",
    "PROVEN_INFEASIBLE",
    "INCONCLUSIVE",
    "TIME_LIMIT",
    "CANCELLED",
    "WORKER_FAILURE",
    "INVALID_INPUT",
    "MISSING_POLICY",
    "lost_lease",
}


class DatabaseSignals:
    def __init__(self, database: Database) -> None:
        self.database = database

    def collect(self) -> Iterator[GaugeMetricFamily]:
        healthy = GaugeMetricFamily(
            "schedora_database_scrape_up", "Database metrics query succeeded"
        )
        jobs = GaugeMetricFamily("schedora_jobs", "Persisted scheduling jobs", labels=["state"])
        notifications = GaugeMetricFamily(
            "schedora_notifications", "Persisted notifications", labels=["state"]
        )
        try:
            with self.database.engine.connect() as connection:
                rows = connection.execute(text("SELECT * FROM public.ops_metrics()")).all()
        except SQLAlchemyError:
            healthy.add_metric([], 0)
        else:
            healthy.add_metric([], 1)
            for category, state, total in rows:
                if category == "job" and state in {"queued", "running", "finished"}:
                    jobs.add_metric([state], total)
                supported = {"pending", "delivered", "failed", "excluded"}
                if category == "notification" and state in supported:
                    notifications.add_metric([state], total)
        yield healthy
        yield jobs
        yield notifications


def metrics_router(database: Database, token: str) -> APIRouter:
    router = APIRouter(include_in_schema=False)
    registry = CollectorRegistry()
    registry.register(DatabaseSignals(database))

    @router.get("/internal/metrics")
    def metrics(request: Request) -> Response:
        credential = request.headers.get("authorization", "")
        if not secrets.compare_digest(credential.encode(), f"Bearer {token}".encode()):
            raise HTTPException(404)
        return Response(
            generate_latest(API_REGISTRY) + generate_latest(registry),
            media_type=CONTENT_TYPE_LATEST,
        )

    return router
