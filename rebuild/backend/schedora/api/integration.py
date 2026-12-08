from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, Response
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from schedora.academics.management import AcademicManagement
from schedora.academics.validation import Command, InputError
from schedora.identity.auth import Principal
from schedora.identity.integration import CredentialIssue, Integrations


def integration_router(
    management: AcademicManagement,
    current: Callable[..., Principal],
    write: Callable[..., Principal],
) -> APIRouter:
    router = APIRouter(prefix="/universities/{university_id}/integrations", tags=["integrations"])
    service = Integrations(management)

    @router.post("/accounts", status_code=201)
    def issue(
        university_id: UUID,
        command: CredentialIssue,
        response: Response,
        principal: Annotated[Principal, Depends(write)],
    ) -> dict[str, object]:
        response.headers["Cache-Control"] = "no-store"
        return service.issue(principal, university_id, command)

    @router.delete("/accounts/{key}", status_code=204)
    def revoke(
        university_id: UUID, key: UUID, principal: Annotated[Principal, Depends(write)]
    ) -> None:
        service.revoke(principal, university_id, key)

    @router.get("/accounts/{key}/operations")
    def audit(
        university_id: UUID,
        key: UUID,
        response: Response,
        principal: Annotated[Principal, Depends(current)],
    ) -> list[dict[str, object]]:
        response.headers["Cache-Control"] = "private, no-store"
        return service.audit(principal, university_id, key)

    @router.post("/commands")
    async def execute(
        university_id: UUID,
        request: Request,
        authorization: Annotated[str, Header(max_length=100)] = "",
        idempotency_key: Annotated[str, Header(pattern=r"^[A-Za-z0-9._-]{8,96}$")] = "",
    ) -> dict[str, object]:
        subject = request.client.host if request.client else "unknown"
        await run_in_threadpool(
            service.access.auth.rate_limit, f"integration-ip:{subject}", 180, 60
        )
        if not authorization.startswith("Bearer "):
            raise InputError(401, "integration_credential_invalid")
        if not idempotency_key:
            raise InputError(422, "integration_key_required", "Idempotency-Key")
        payload = bytearray()
        async for part in request.stream():
            if len(payload) + len(part) > 32768:
                raise InputError(413, "integration_request_too_large")
            payload.extend(part)
        try:
            command = Command.model_validate_json(payload)
        except ValidationError as error:
            raise RequestValidationError(error.errors(include_input=False)) from None
        return await run_in_threadpool(
            service.execute,
            university_id,
            authorization.removeprefix("Bearer "),
            idempotency_key,
            command,
        )

    return router
