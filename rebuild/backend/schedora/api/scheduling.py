from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from schedora.academics.schedule_contract import Candidate, InstructorReplacement, LockCommand
from schedora.academics.schedule_service import ScheduleService
from schedora.identity.auth import Principal


def scheduling_router(
    service: ScheduleService,
    current: Callable[..., Principal],
    write: Callable[..., Principal],
) -> APIRouter:
    router = APIRouter(
        prefix="/universities/{university_id}/semesters/{semester_id}/scheduling",
        tags=["semester scheduling evidence"],
    )

    @router.post("/snapshots", status_code=201)
    def capture(
        university_id: UUID, semester_id: UUID, principal: Annotated[Principal, Depends(write)]
    ) -> dict[str, object]:
        return service.capture(principal, university_id, semester_id)

    @router.get("/snapshots/{key}")
    def snapshot(
        university_id: UUID,
        semester_id: UUID,
        key: UUID,
        principal: Annotated[Principal, Depends(current)],
    ) -> dict[str, object]:
        return service.read(principal, university_id, semester_id, key)

    @router.post("/snapshots/{key}/validate", status_code=201)
    def submit(
        university_id: UUID,
        semester_id: UUID,
        key: UUID,
        body: Candidate,
        principal: Annotated[Principal, Depends(write)],
    ) -> dict[str, object]:
        return service.submit(principal, university_id, semester_id, key, body)

    @router.get("/revisions/{key}")
    def revision(
        university_id: UUID,
        semester_id: UUID,
        key: UUID,
        principal: Annotated[Principal, Depends(current)],
    ) -> dict[str, object]:
        return service.revision(principal, university_id, semester_id, key)

    @router.post("/locks", status_code=201)
    def lock(
        university_id: UUID,
        semester_id: UUID,
        body: LockCommand,
        principal: Annotated[Principal, Depends(write)],
    ) -> dict[str, object]:
        return service.lock(principal, university_id, semester_id, body)

    @router.get("/me/availability")
    def own_windows(
        university_id: UUID, semester_id: UUID, principal: Annotated[Principal, Depends(current)]
    ) -> dict[str, object]:
        return service.own_windows(principal, university_id, semester_id)

    @router.put("/me/availability")
    def replace_windows(
        university_id: UUID,
        semester_id: UUID,
        body: InstructorReplacement,
        principal: Annotated[Principal, Depends(write)],
    ) -> dict[str, object]:
        return service.own_windows(principal, university_id, semester_id, body)

    @router.get("/assignments/{assignment_id}/availability")
    def projection(
        university_id: UUID,
        semester_id: UUID,
        assignment_id: UUID,
        principal: Annotated[Principal, Depends(current)],
    ) -> dict[str, object]:
        return service.assignment_windows(principal, university_id, semester_id, assignment_id)

    return router
