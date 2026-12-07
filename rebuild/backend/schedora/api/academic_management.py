from collections.abc import Callable
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from schedora.academics.excel import MAX_WORKBOOK_BYTES, workbook_commands
from schedora.academics.management import MAX_BATCH, AcademicManagement
from schedora.academics.validation import Command, InputError
from schedora.identity.auth import Principal


class Values(BaseModel):
    model_config = ConfigDict(extra="forbid")
    values: dict[str, Any] = Field(max_length=24)


class Edit(Values):
    revision: int = Field(ge=1)


class Batch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    commands: list[Command] = Field(min_length=1, max_length=MAX_BATCH)


class Confirmation(Batch):
    preview_id: UUID


def academic_router(
    management: AcademicManagement,
    current: Callable[..., Principal],
    write: Callable[..., Principal],
) -> APIRouter:
    router = APIRouter(prefix="/universities/{university_id}/admin", tags=["academic management"])

    @router.get("/catalogs")
    def catalogs(
        university_id: UUID, principal: Annotated[Principal, Depends(current)]
    ) -> list[dict[str, object]]:
        return management.catalogs(principal, university_id)

    @router.get("/history")
    def history(
        university_id: UUID, principal: Annotated[Principal, Depends(current)]
    ) -> list[dict[str, object]]:
        return management.history(principal, university_id)

    @router.post("/bulk/preview")
    def preview(
        university_id: UUID,
        body: Batch,
        principal: Annotated[Principal, Depends(write)],
    ) -> dict[str, object]:
        return management.preview(principal, university_id, body.commands)

    @router.post("/bulk/excel/{catalog}")
    async def excel(
        university_id: UUID,
        catalog: str,
        request: Request,
        principal: Annotated[Principal, Depends(write)],
    ) -> dict[str, object]:
        # Authorize before decompressing untrusted workbook contents.
        allowed = await run_in_threadpool(management.catalogs, principal, university_id)
        if not any(item["key"] == catalog and not item["read_only"] for item in allowed):
            raise InputError(404, "not_found")
        content = bytearray()
        async for chunk in request.stream():
            if len(content) + len(chunk) > MAX_WORKBOOK_BYTES:
                raise InputError(413, "workbook_size")
            content.extend(chunk)
        commands = await run_in_threadpool(workbook_commands, bytes(content), catalog)
        result = await run_in_threadpool(management.preview, principal, university_id, commands)
        if result["status"] == "ready":
            result["commands"] = [command.model_dump(mode="json") for command in commands]
        return result

    @router.post("/bulk/confirm")
    def confirm(
        university_id: UUID,
        body: Confirmation,
        principal: Annotated[Principal, Depends(write)],
    ) -> dict[str, object]:
        return management.confirm(principal, university_id, body.preview_id, body.commands)

    @router.get("/catalogs/{catalog}")
    def records(
        university_id: UUID,
        catalog: str,
        principal: Annotated[Principal, Depends(current)],
        offset: Annotated[int, Query(ge=0)] = 0,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> list[dict[str, object]]:
        return management.records(principal, university_id, catalog, offset, limit)

    @router.get("/catalogs/{catalog}/{record_id}")
    def record(
        university_id: UUID,
        catalog: str,
        record_id: UUID,
        principal: Annotated[Principal, Depends(current)],
    ) -> dict[str, object]:
        return management.records(principal, university_id, catalog, 0, 1, record_id)[0]

    @router.post("/catalogs/{catalog}", status_code=201)
    def create(
        university_id: UUID,
        catalog: str,
        body: Values,
        principal: Annotated[Principal, Depends(write)],
    ) -> dict[str, object]:
        return management.write(
            principal, university_id, Command(catalog=catalog, action="create", values=body.values)
        )

    @router.patch("/catalogs/{catalog}/{record_id}")
    def edit(
        university_id: UUID,
        catalog: str,
        record_id: UUID,
        body: Edit,
        principal: Annotated[Principal, Depends(write)],
    ) -> dict[str, object]:
        return management.write(
            principal,
            university_id,
            Command(
                catalog=catalog,
                action="update",
                id=record_id,
                revision=body.revision,
                values=body.values,
            ),
        )

    @router.delete("/catalogs/{catalog}/{record_id}", status_code=204)
    def archive(
        university_id: UUID,
        catalog: str,
        record_id: UUID,
        revision: Annotated[int, Query(ge=1)],
        principal: Annotated[Principal, Depends(write)],
    ) -> None:
        management.write(
            principal,
            university_id,
            Command(
                catalog=catalog,
                action="archive",
                id=record_id,
                revision=revision,
            ),
        )

    return router
