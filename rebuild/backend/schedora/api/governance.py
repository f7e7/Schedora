from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from schedora.academics.governance import Governance
from schedora.academics.governance_contract import (
    PresidentCommand,
    RoundRequest,
    SelectionRequest,
    SubmissionRequest,
)
from schedora.academics.schedule_service import ScheduleService
from schedora.identity.auth import Principal


def governance_router(
    service: ScheduleService, current: Callable[..., Principal], write: Callable[..., Principal]
) -> APIRouter:
    router = APIRouter(
        prefix="/governance",
        tags=["timetable governance"],
    )
    workflow = Governance(service)

    @router.post("/rounds", status_code=201)
    def open_round(
        university_id: UUID,
        semester_id: UUID,
        command: RoundRequest,
        principal: Annotated[Principal, Depends(write)],
    ) -> dict[str, object]:
        return workflow.open_round(principal, university_id, semester_id, command.job_id)

    @router.get("/rounds/{key}")
    def round_detail(
        university_id: UUID,
        semester_id: UUID,
        key: UUID,
        principal: Annotated[Principal, Depends(current)],
    ) -> dict[str, object]:
        return workflow.round_view(principal, university_id, semester_id, key)

    @router.get("/rounds/{key}/departments/{department_id}")
    def department(
        university_id: UUID,
        semester_id: UUID,
        key: UUID,
        department_id: UUID,
        principal: Annotated[Principal, Depends(current)],
    ) -> dict[str, object]:
        return workflow.department(principal, university_id, semester_id, key, department_id)

    @router.post("/rounds/{key}/departments/{department_id}/selections", status_code=201)
    def select_alternative(
        university_id: UUID,
        semester_id: UUID,
        key: UUID,
        department_id: UUID,
        command: SelectionRequest,
        principal: Annotated[Principal, Depends(write)],
    ) -> dict[str, object]:
        return workflow.department(
            principal,
            university_id,
            semester_id,
            key,
            department_id,
            command,
        )

    @router.post("/rounds/{key}/composites", status_code=201)
    def build_composite(
        university_id: UUID,
        semester_id: UUID,
        key: UUID,
        principal: Annotated[Principal, Depends(write)],
    ) -> dict[str, object]:
        return workflow.build(principal, university_id, semester_id, key)

    @router.get("/composites/{key}")
    def composite(
        university_id: UUID,
        semester_id: UUID,
        key: UUID,
        principal: Annotated[Principal, Depends(current)],
    ) -> dict[str, object]:
        return workflow.inspect_composite(principal, university_id, semester_id, key)

    @router.post("/submissions", status_code=201)
    def submit(
        university_id: UUID,
        semester_id: UUID,
        command: SubmissionRequest,
        principal: Annotated[Principal, Depends(write)],
    ) -> dict[str, object]:
        return workflow.submit(principal, university_id, semester_id, command)

    @router.get("/submissions")
    def list_submissions(
        university_id: UUID,
        semester_id: UUID,
        principal: Annotated[Principal, Depends(current)],
    ) -> list[dict[str, object]]:
        return workflow.submissions(principal, university_id, semester_id)

    @router.get("/submissions/{key}")
    def review(
        university_id: UUID,
        semester_id: UUID,
        key: UUID,
        principal: Annotated[Principal, Depends(current)],
    ) -> dict[str, object]:
        return workflow.review(principal, university_id, semester_id, key)

    @router.post("/submissions/{key}/decision", status_code=201)
    def decide(
        university_id: UUID,
        semester_id: UUID,
        key: UUID,
        command: PresidentCommand,
        principal: Annotated[Principal, Depends(write)],
    ) -> dict[str, object]:
        return workflow.review(principal, university_id, semester_id, key, command)

    return router
