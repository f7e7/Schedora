from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from schedora.academics.publication import Activation, AmendmentRequest, Publications
from schedora.academics.publication_outbox import delivery_status, inbox
from schedora.academics.schedule_service import ScheduleService
from schedora.identity.auth import Principal


def publication_router(
    service: ScheduleService, current: Callable[..., Principal], write: Callable[..., Principal]
) -> APIRouter:
    router = APIRouter(prefix="/publications", tags=["timetable publication"])
    workflow = Publications(service)

    @router.get("")
    def history(
        university_id: UUID,
        semester_id: UUID,
        principal: Annotated[Principal, Depends(current)],
    ) -> dict[str, object]:
        return workflow.history(principal, university_id, semester_id)

    @router.post("/readiness")
    def readiness(
        university_id: UUID,
        semester_id: UUID,
        command: Activation,
        principal: Annotated[Principal, Depends(write)],
    ) -> dict[str, object]:
        return workflow.activate(principal, university_id, semester_id, command, preview=True)

    @router.get("/approved")
    def approved(
        university_id: UUID,
        semester_id: UUID,
        principal: Annotated[Principal, Depends(current)],
    ) -> list[dict[str, object]]:
        return workflow.approved(principal, university_id, semester_id)

    @router.post("", status_code=201)
    def activate(
        university_id: UUID,
        semester_id: UUID,
        command: Activation,
        principal: Annotated[Principal, Depends(write)],
    ) -> dict[str, object]:
        return workflow.activate(principal, university_id, semester_id, command)

    @router.post("/amendments", status_code=201)
    def register(
        university_id: UUID,
        semester_id: UUID,
        command: AmendmentRequest,
        principal: Annotated[Principal, Depends(write)],
    ) -> dict[str, object]:
        return workflow.register(principal, university_id, semester_id, command)

    @router.get("/notification-status")
    def status(
        university_id: UUID,
        semester_id: UUID,
        principal: Annotated[Principal, Depends(current)],
    ) -> dict[str, int]:
        return delivery_status(service.access, principal, university_id, semester_id)

    @router.get("/notifications")
    def notifications(
        university_id: UUID,
        semester_id: UUID,
        principal: Annotated[Principal, Depends(current)],
    ) -> list[dict[str, object]]:
        return inbox(service.access, principal, university_id, semester_id)

    @router.get("/{key}")
    def detail(
        university_id: UUID,
        semester_id: UUID,
        key: UUID,
        principal: Annotated[Principal, Depends(current)],
    ) -> dict[str, object]:
        return workflow.detail(principal, university_id, semester_id, key)

    return router
