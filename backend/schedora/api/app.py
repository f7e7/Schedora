from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from time import perf_counter
from uuid import UUID, uuid4

import structlog
from fastapi import FastAPI, Request, Response
from fastapi.routing import APIRoute
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Histogram,
    generate_latest,
)
from redis import Redis
from redis.backoff import NoBackoff
from redis.retry import Retry
from starlette.middleware.base import RequestResponseEndpoint

from schedora.api.errors import install_error_handlers, problem
from schedora.api.health import HealthChecks, router
from schedora.config import Settings
from schedora.infrastructure.logging import configure_logging
from schedora.persistence.database import Database

logger = structlog.get_logger(__name__)


def create_app(settings: Settings, *, redis_ping: Callable[[], object] | None = None) -> FastAPI:
    database = Database(settings)
    redis = Redis.from_url(
        settings.redis_url.get_secret_value(),
        socket_connect_timeout=1,
        socket_timeout=1,
        retry=Retry(NoBackoff(), retries=0),
    )
    configure_logging(settings.log_level)
    tracer = _tracer(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            database.close()
            redis.close()
            if tracer is not None:
                tracer.shutdown()

    app = FastAPI(title="Schedora API", version="0.1.0", lifespan=lifespan)
    app.state.health_checks = HealthChecks(
        database, redis.ping if redis_ping is None else redis_ping
    )
    install_error_handlers(app)
    app.include_router(router)

    registry = CollectorRegistry()
    requests = Counter(
        "schedora_http_requests_total", "HTTP requests", ("route", "status"), registry=registry
    )
    durations = Histogram(
        "schedora_http_duration_seconds", "HTTP request duration", ("route",), registry=registry
    )

    @app.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        return Response(generate_latest(registry), media_type=CONTENT_TYPE_LATEST)

    @app.middleware("http")
    async def observe(request: Request, call_next: RequestResponseEndpoint) -> Response:
        start = perf_counter()
        request_id = _request_id(request.headers.get("X-Request-ID"))
        request.state.request_id = request_id
        with structlog.contextvars.bound_contextvars(request_id=request_id):
            try:
                response = await call_next(request)
            except Exception as error:
                logger.error("http.internal_error", error_type=type(error).__name__)
                response = problem(request, 500, "internal_error")
            route = request.scope.get("route")
            label = route.path if isinstance(route, APIRoute) else "unmatched"
            duration = perf_counter() - start
            if label != "/metrics":
                requests.labels(label, str(response.status_code)).inc()
                durations.labels(label).observe(duration)
                logger.info(
                    "http.request",
                    route=label,
                    method=request.method,
                    status=response.status_code,
                    duration_ms=round(duration * 1000, 2),
                )
        response.headers["X-Request-ID"] = request_id
        return response

    if tracer is not None:
        FastAPIInstrumentor.instrument_app(app, tracer_provider=tracer)
    return app


def _request_id(value: str | None) -> str:
    if value and len(value) == 36:
        try:
            return str(UUID(value))
        except ValueError:
            pass
    return str(uuid4())


def _tracer(settings: Settings) -> TracerProvider | None:
    if not settings.otlp_traces_endpoint:
        return None
    provider = TracerProvider(resource=Resource.create({"service.name": "schedora-api"}))
    exporter = OTLPSpanExporter(endpoint=settings.otlp_traces_endpoint, timeout=3)
    provider.add_span_processor(BatchSpanProcessor(exporter))
    return provider


def app_from_environment() -> FastAPI:
    return create_app(Settings())  # type: ignore[call-arg]
