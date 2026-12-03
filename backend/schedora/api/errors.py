from collections.abc import Mapping
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from starlette.exceptions import HTTPException

from schedora.application.identity import IdentityError


def problem(
    request: Request,
    status: int,
    code: str,
    *,
    headers: Mapping[str, str] | None = None,
    errors: list[dict[str, str]] | None = None,
) -> JSONResponse:
    payload: dict[str, object] = {
        "type": "about:blank",
        "title": HTTPStatus(status).phrase,
        "status": status,
        "code": code,
        "request_id": request.state.request_id,
    }
    if errors is not None:
        payload["errors"] = errors
    return JSONResponse(
        payload, status_code=status, headers=headers, media_type="application/problem+json"
    )


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(IdentityError)
    async def identity_error(request: Request, error: IdentityError) -> JSONResponse:
        headers = {"Retry-After": "60"} if error.status == 429 else None
        return problem(request, error.status, error.code, headers=headers)

    @app.exception_handler(IntegrityError)
    async def integrity_error(request: Request, _: IntegrityError) -> JSONResponse:
        return problem(request, 409, "conflicting_record")

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, error: HTTPException) -> JSONResponse:
        codes = {
            401: "unauthenticated",
            403: "forbidden",
            404: "not_found",
            405: "method_not_allowed",
        }
        return problem(
            request,
            error.status_code,
            codes.get(error.status_code, "http_error"),
            headers=error.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, error: RequestValidationError) -> JSONResponse:
        issues = [
            {"field": ".".join(map(str, issue["loc"])), "code": issue["type"]}
            for issue in error.errors()
        ]
        return problem(request, 422, "validation_failed", errors=issues)
