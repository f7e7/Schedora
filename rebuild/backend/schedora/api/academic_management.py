from collections.abc import Callable
from datetime import date
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from schedora.academics.calendar_service import CalendarService
from schedora.academics.excel import MAX_WORKBOOK_BYTES, workbook_commands
from schedora.academics.group_counts import CountCommand, GroupCounts
from schedora.academics.interchange import AcademicInterchange
from schedora.academics.management import MAX_BATCH, AcademicManagement
from schedora.academics.rule_service import AcademicRules
from schedora.academics.validation import Command, InputError
from schedora.academics.workbooks import EXCEL_TYPE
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


class ExportFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    filters: dict[str, object] = Field(default_factory=dict, max_length=8)


class GenerationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")


async def workbook_body(request: Request) -> bytes:
    content = bytearray()
    async for chunk in request.stream():
        if len(content) + len(chunk) > MAX_WORKBOOK_BYTES:
            raise InputError(413, "workbook_size")
        content.extend(chunk)
    return bytes(content)


def workbook_download(content: bytes, filename: str) -> Response:
    return Response(
        content,
        media_type=EXCEL_TYPE,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def academic_router(
    management: AcademicManagement,
    current: Callable[..., Principal],
    write: Callable[..., Principal],
) -> APIRouter:
    router = APIRouter(prefix="/universities/{university_id}/admin", tags=["academic management"])
    interchange = AcademicInterchange(management)
    calendars = CalendarService(management.access)
    group_counts = GroupCounts(management)
    rules = AcademicRules(management.access)

    @router.get("/programs/{program_id}/semesters/{semester_id}/group-count")
    def group_count(
        university_id: UUID,
        program_id: UUID,
        semester_id: UUID,
        principal: Annotated[Principal, Depends(current)],
    ) -> dict[str, object]:
        return group_counts.execute(principal, university_id, program_id, semester_id)

    @router.put("/programs/{program_id}/semesters/{semester_id}/group-count")
    def change_group_count(
        university_id: UUID,
        program_id: UUID,
        semester_id: UUID,
        body: CountCommand,
        principal: Annotated[Principal, Depends(write)],
    ) -> dict[str, object]:
        return group_counts.execute(principal, university_id, program_id, semester_id, body)

    @router.get("/programs/{program_id}/semesters/{semester_id}/rule-evaluation")
    def evaluate_rules(
        university_id: UUID,
        program_id: UUID,
        semester_id: UUID,
        cohort_id: UUID,
        on: date,
        principal: Annotated[Principal, Depends(current)],
    ) -> dict[str, object]:
        return rules.inspect(principal, university_id, program_id, semester_id, cohort_id, on)

    @router.get("/calendars/{calendar_id}/occurrences/preview")
    def calendar_preview(
        university_id: UUID,
        calendar_id: UUID,
        principal: Annotated[Principal, Depends(current)],
    ) -> dict[str, object]:
        return calendars.preview(principal, university_id, calendar_id)

    @router.get("/calendars/{calendar_id}/occurrences")
    def calendar_occurrences(
        university_id: UUID,
        calendar_id: UUID,
        principal: Annotated[Principal, Depends(current)],
    ) -> list[dict[str, object]]:
        return calendars.occurrences(principal, university_id, calendar_id)

    @router.post("/calendars/{calendar_id}/occurrences/generate")
    def calendar_generate(
        university_id: UUID,
        calendar_id: UUID,
        request: GenerationRequest,
        principal: Annotated[Principal, Depends(write)],
    ) -> dict[str, object]:
        return calendars.generate(principal, university_id, calendar_id, request.fingerprint)

    @router.get("/excel/templates")
    def excel_templates(
        university_id: UUID,
        principal: Annotated[Principal, Depends(current)],
    ) -> list[dict[str, object]]:
        return interchange.templates(principal, university_id)

    @router.get("/excel/templates/{key}")
    def download_template(
        university_id: UUID,
        key: str,
        principal: Annotated[Principal, Depends(current)],
    ) -> Response:
        return workbook_download(
            interchange.download_template(principal, university_id, key), f"{key}-template.xlsx"
        )

    @router.post("/excel/imports/preview")
    async def preview_import(
        university_id: UUID,
        request: Request,
        principal: Annotated[Principal, Depends(write)],
        template: Annotated[str | None, Query(max_length=48)] = None,
    ) -> dict[str, object]:
        await run_in_threadpool(interchange.authorize_upload, principal, university_id)
        filename = request.headers.get("X-Workbook-Name", "")
        if not filename.casefold().endswith(".xlsx"):
            raise InputError(422, "invalid_workbook_extension")
        content_type = request.headers.get("Content-Type", "").partition(";")[0].strip().lower()
        if content_type not in {"", EXCEL_TYPE, "application/octet-stream"}:
            raise InputError(415, "invalid_workbook_media_type")
        content = await workbook_body(request)
        return await run_in_threadpool(
            interchange.preview, principal, university_id, filename, content, template
        )

    @router.get("/excel/reports/{report_id}")
    def download_report(
        university_id: UUID,
        report_id: UUID,
        principal: Annotated[Principal, Depends(current)],
    ) -> Response:
        return workbook_download(
            interchange.report(principal, university_id, report_id), "schedora-errors.xlsx"
        )

    @router.post("/excel/exports/{key}")
    def export_excel(
        university_id: UUID,
        key: str,
        body: ExportFilters,
        principal: Annotated[Principal, Depends(write)],
    ) -> Response:
        return workbook_download(
            interchange.export(principal, university_id, key, body.filters), f"{key}-export.xlsx"
        )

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
        commands = await run_in_threadpool(workbook_commands, await workbook_body(request), catalog)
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
