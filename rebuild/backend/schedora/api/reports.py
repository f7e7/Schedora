from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from pydantic import JsonValue

from schedora.academics.report_exports import TYPES, Format, render
from schedora.academics.report_projection import Kind, ScheduleKind
from schedora.academics.reports import Reports
from schedora.academics.schedule_contract import Contract
from schedora.academics.schedule_service import ScheduleService
from schedora.academics.validation import InputError
from schedora.identity.auth import Principal


class Export(Contract):
    kind: Kind
    format: Format
    revision_id: UUID
    target_id: UUID | None = None


def report_router(
    service: ScheduleService, current: Callable[..., Principal], write: Callable[..., Principal]
) -> APIRouter:
    router = APIRouter(prefix="/reports", tags=["published reports"])
    reports = Reports(service)

    @router.get("/versions")
    def versions(
        university_id: UUID,
        semester_id: UUID,
        kind: Kind,
        response: Response,
        principal: Annotated[Principal, Depends(current)],
    ) -> list[dict[str, JsonValue]]:
        response.headers["Cache-Control"] = "private, no-store"
        return reports.versions(principal, university_id, semester_id, kind)

    @router.get("")
    def detail(
        university_id: UUID,
        semester_id: UUID,
        revision_id: UUID,
        kind: Kind,
        response: Response,
        principal: Annotated[Principal, Depends(current)],
        target_id: UUID | None = None,
    ) -> dict[str, JsonValue]:
        response.headers["Cache-Control"] = "private, no-store"
        report, _ = reports.report(
            principal, university_id, semester_id, revision_id, kind, target=target_id
        )
        return report.data()

    @router.post("/exports")
    def export(
        university_id: UUID,
        semester_id: UUID,
        command: Export,
        principal: Annotated[Principal, Depends(write)],
    ) -> Response:
        calendar = command.format == "ics"
        if calendar and command.kind not in ScheduleKind:
            raise InputError(422, "report_calendar_kind")
        report, changes = reports.report(
            principal,
            university_id,
            semester_id,
            command.revision_id,
            command.kind,
            target=command.target_id,
            export=True,
            calendar=calendar,
        )
        filename = f"schedora-{command.kind}-{command.revision_id}.{command.format}"
        return Response(
            render(report, command.format, university_id, changes),
            media_type=TYPES[command.format],
            headers={
                "Cache-Control": "private, no-store",
                "Content-Disposition": f'attachment; filename="{filename}"',
            },
        )

    return router
