from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from hashlib import sha256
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
from starlette.middleware.sessions import SessionMiddleware

from schedora.api.errors import install_error_handlers, problem
from schedora.api.health import HealthChecks, router
from schedora.api.identity import oidc_client
from schedora.api.identity import router as identity_router
from schedora.api.tenants import router as tenant_router
from schedora.application.identity import IdentityService
from schedora.application.tenant_access import TenantAccess
from schedora.application.tenant_resources import MAX_FILE_BYTES, TenantResources
from schedora.config import Settings
from schedora.infrastructure.identity_delivery import IdentityMailer, MailDelivery
from schedora.infrastructure.identity_limits import IdentityLimiter
from schedora.infrastructure.logging import configure_logging
from schedora.infrastructure.storage import create_storage
from schedora.persistence.database import Database

logger = structlog.get_logger(__name__)


def create_app(
    settings: Settings,
    *,
    redis_ping: Callable[[], object] | None = None,
    mailer: IdentityMailer | None = None,
) -> FastAPI:
    if settings.environment == "production" and (
        not settings.secure_cookies or not settings.identity_key or not settings.smtp_host
    ):
        raise ValueError("the production API requires HTTPS, an identity key and SMTP")
    database = Database(settings, url=settings.api_database_url)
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
            if settings.environment == "production":
                database.assert_runtime_role("schedora_api")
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
    app.state.settings = settings
    app.state.identity = IdentityService(database, settings)
    app.state.tenants = TenantAccess(database, app.state.identity, settings)
    app.state.resources = TenantResources(database, app.state.tenants, create_storage(settings))
    app.state.limiter = IdentityLimiter(redis)
    app.state.mailer = mailer if mailer is not None else MailDelivery(settings)
    app.state.oidc = oidc_client(settings)
    if app.state.oidc is not None:
        assert settings.identity_key is not None
        state_key = sha256(b"oidc.state:" + settings.identity_key.get_secret_value().encode())
        app.add_middleware(
            SessionMiddleware,
            secret_key=state_key.hexdigest(),
            session_cookie="__Host-schedora_oidc" if settings.secure_cookies else "schedora_oidc",
            max_age=300,
            https_only=settings.secure_cookies,
        )
    install_error_handlers(app)
    app.include_router(router)
    app.include_router(identity_router)
    app.include_router(tenant_router)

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
            response: Response
            try:
                size = request.headers.get("content-length")
                path = request.url.path
                protected = path.startswith(
                    ("/api/v1/auth/", "/api/v1/tenants", "/api/v1/platform/")
                )
                if protected and request.headers.get("transfer-encoding"):
                    response = problem(request, 411, "content_length_required")
                elif (
                    protected
                    and size is not None
                    and (
                        not size.isascii()
                        or not size.isdecimal()
                        or len(size) > 10
                        or int(size) > (MAX_FILE_BYTES if path.endswith("/files") else 16384)
                    )
                ):
                    response = problem(request, 413, "request_too_large")
                else:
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
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
            response.headers["Content-Security-Policy"] = (
                "default-src 'none'; frame-ancestors 'none'"
            )
        if settings.environment == "production":
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    if tracer is not None:
        FastAPIInstrumentor.instrument_app(
            app,
            tracer_provider=tracer,
            excluded_urls="/api/v1/auth/.*",
        )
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
