from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from time import perf_counter
from uuid import UUID, uuid4

from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.exc import IntegrityError
from starlette.exceptions import HTTPException

from schedora.academics.validation import InputError
from schedora.api.errors import http_problem, problem, validation_problem
from schedora.api.health import health_router
from schedora.api.identity import identity_router
from schedora.config import Settings, load_settings
from schedora.database import Database
from schedora.identity.auth import Auth, IdentityError
from schedora.identity.mail import ConfiguredMailer, Mailer
from schedora.metrics import REQUEST, metrics_router
from schedora.observability import configure_logging


def create_app(settings: Settings | None = None, *, mailer: Mailer | None = None) -> FastAPI:
    configuration = settings if settings is not None else load_settings()
    logger = configure_logging(configuration.log_level)
    database = Database(configuration.connection_url())
    alembic = Config()
    alembic.set_main_option("script_location", "schedora:migrations")
    head = ScriptDirectory.from_config(alembic).get_current_head()
    if head is None:
        raise RuntimeError("The application requires one Alembic migration head")

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            if configuration.environment == "production":
                database.require_restricted()
            logger.info("application_started")
            yield
        finally:
            database.close()
            logger.info("application_stopped")

    docs = configuration.environment != "production"
    app = FastAPI(
        title="Schedora",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs" if docs else None,
        redoc_url="/redoc" if docs else None,
        openapi_url="/openapi.json" if docs else None,
    )
    if configuration.metrics_token is not None:
        app.include_router(metrics_router(database, configuration.metrics_token.get_secret_value()))
    app.include_router(health_router(database, head), prefix="/api/v1")
    app.include_router(
        identity_router(Auth(database, configuration, mailer or ConfiguredMailer(configuration))),
        prefix="/api/v1",
    )
    app.exception_handler(HTTPException)(http_problem)
    app.exception_handler(RequestValidationError)(validation_problem)

    @app.middleware("http")
    async def request_context(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        requested = request.headers.get("X-Request-ID", "")
        try:
            request_id = str(UUID(requested)) if len(requested) == 36 else str(uuid4())
        except ValueError:
            request_id = str(uuid4())
        request.state.request_id = request_id
        started = perf_counter()
        try:
            response = await call_next(request)
        except InputError as error:
            fields: list[dict[str, object]] | None = (
                [{"location": ["values", error.field], "code": error.code}] if error.field else None
            )
            response = problem(request, error.status, error.code, fields=fields)
        except IdentityError as error:
            response = problem(request, error.status, error.code)
        except IntegrityError:
            response = problem(request, 409, "conflicting_record")
        except Exception as error:
            logger.error(
                "request_failed",
                extra={"request_id": request_id, "error_type": type(error).__name__},
            )
            response = problem(request, 500, "internal_error")
        response.headers["X-Request-ID"] = request_id
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        route = getattr(request.scope.get("route"), "path", "unmatched")
        elapsed = perf_counter() - started
        method = (
            request.method
            if request.method
            in {
                "GET",
                "POST",
                "PUT",
                "PATCH",
                "DELETE",
                "HEAD",
                "OPTIONS",
            }
            else "OTHER"
        )
        REQUEST.labels(method, route, f"{response.status_code // 100}xx").observe(elapsed)
        logger.info(
            "request_completed",
            extra={
                "request_id": request_id,
                "method": method,
                "route": route,
                "status": response.status_code,
                "duration_ms": round(elapsed * 1000, 2),
            },
        )
        return response

    app.add_middleware(
        CORSMiddleware,
        allow_origins=configuration.cors_origins,
        allow_methods=["GET"],
        allow_headers=["X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )
    return app
