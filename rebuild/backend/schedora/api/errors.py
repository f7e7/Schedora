from collections.abc import Mapping

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException


def problem(
    request: Request,
    status: int,
    code: str,
    *,
    headers: Mapping[str, str] | None = None,
    fields: list[dict[str, object]] | None = None,
) -> JSONResponse:
    payload: dict[str, object] = {
        "type": "about:blank",
        "title": code.replace("_", " "),
        "status": status,
        "code": code,
        "request_id": request.state.request_id,
    }
    if fields is not None:
        payload["fields"] = fields
    return JSONResponse(
        payload, status_code=status, headers=headers, media_type="application/problem+json"
    )


async def http_problem(request: Request, error: HTTPException) -> JSONResponse:
    codes = {404: "not_found", 405: "method_not_allowed"}
    return problem(
        request,
        error.status_code,
        codes.get(error.status_code, "http_error"),
        headers=error.headers,
    )


async def validation_problem(request: Request, error: RequestValidationError) -> JSONResponse:
    fields = [{"location": item["loc"], "code": item["type"]} for item in error.errors()]
    return problem(request, 422, "validation_error", fields=fields)
