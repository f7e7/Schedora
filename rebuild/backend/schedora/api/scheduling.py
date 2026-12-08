from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Response

from schedora.academics.corrections import CorrectionRequest
from schedora.academics.course_merges import CourseMerges, MergePair, MergeReview
from schedora.academics.diagnosis import Diagnosis
from schedora.academics.scenario_inputs import ScenarioRequest
from schedora.academics.scenarios import Scenarios
from schedora.academics.schedule_contract import (
    Candidate,
    DraftEditCommand,
    InstructorReplacement,
    LockCommand,
)
from schedora.academics.schedule_service import ScheduleService
from schedora.academics.solver_contract import PartialSolveRequest, SolveRequest
from schedora.academics.solver_jobs import SolverJobs
from schedora.api.governance import governance_router
from schedora.api.publication import publication_router
from schedora.api.reports import report_router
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
    jobs = SolverJobs(service.access)
    merges = CourseMerges(service.access)
    scenarios = Scenarios(service)

    @router.post("/revisions/{key}/scenarios", status_code=201)
    def create_scenario(
        university_id: UUID,
        semester_id: UUID,
        key: UUID,
        body: ScenarioRequest,
        principal: Annotated[Principal, Depends(write)],
    ) -> dict[str, object]:
        return scenarios.create(principal, university_id, semester_id, key, body)

    @router.post("/scenarios/cleanup")
    def cleanup_scenarios(
        university_id: UUID,
        semester_id: UUID,
        principal: Annotated[Principal, Depends(write)],
    ) -> dict[str, int]:
        return scenarios.cleanup(principal, university_id, semester_id)

    @router.get("/scenarios/{key}")
    def inspect_scenario(
        university_id: UUID,
        semester_id: UUID,
        key: UUID,
        response: Response,
        principal: Annotated[Principal, Depends(current)],
    ) -> dict[str, object]:
        response.headers["Cache-Control"] = "no-store"
        return scenarios.inspect(principal, university_id, semester_id, key)

    @router.post("/scenarios/{key}/repair")
    def repair_scenario(
        university_id: UUID,
        semester_id: UUID,
        key: UUID,
        response: Response,
        principal: Annotated[Principal, Depends(write)],
    ) -> dict[str, object]:
        response.headers["Cache-Control"] = "no-store"
        return scenarios.evaluate(principal, university_id, semester_id, key)

    @router.post("/revisions/{key}/corrections", status_code=201)
    def corrections(
        university_id: UUID,
        semester_id: UUID,
        key: UUID,
        body: CorrectionRequest,
        principal: Annotated[Principal, Depends(write)],
    ) -> dict[str, object]:
        return service.recommend(principal, university_id, semester_id, key, body)

    @router.get("/corrections/{key}")
    def correction_evidence(
        university_id: UUID,
        semester_id: UUID,
        key: UUID,
        principal: Annotated[Principal, Depends(current)],
    ) -> dict[str, object]:
        return service.recommendation(principal, university_id, semester_id, key)

    @router.post("/course-merges", status_code=201)
    def propose_merge(
        university_id: UUID,
        semester_id: UUID,
        body: MergePair,
        principal: Annotated[Principal, Depends(write)],
    ) -> dict[str, object]:
        return merges.propose(principal, university_id, semester_id, body)

    @router.get("/course-merges/candidates")
    def merge_candidates(
        university_id: UUID,
        semester_id: UUID,
        source_section_id: UUID,
        principal: Annotated[Principal, Depends(current)],
    ) -> dict[str, object]:
        return merges.candidates(principal, university_id, semester_id, source_section_id)

    @router.get("/course-merges/{key}")
    def inspect_merge(
        university_id: UUID,
        semester_id: UUID,
        key: UUID,
        principal: Annotated[Principal, Depends(current)],
    ) -> dict[str, object]:
        return merges.review(principal, university_id, semester_id, key)

    @router.post("/course-merges/{key}/decisions")
    def decide_merge(
        university_id: UUID,
        semester_id: UUID,
        key: UUID,
        body: MergeReview,
        principal: Annotated[Principal, Depends(write)],
    ) -> dict[str, object]:
        return merges.review(principal, university_id, semester_id, key, body)

    @router.post("/jobs", status_code=202)
    def enqueue(
        university_id: UUID,
        semester_id: UUID,
        body: SolveRequest,
        response: Response,
        principal: Annotated[Principal, Depends(write)],
        idempotency_key: Annotated[str, Header(pattern=r"^[a-zA-Z0-9._:-]{1,80}$")],
    ) -> dict[str, object]:
        job = jobs.submit(principal, university_id, semester_id, body, idempotency_key)
        response.headers["Location"] = (
            f"/api/v1/universities/{university_id}/semesters/{semester_id}/scheduling/jobs/{job['id']}"
        )
        return job

    @router.post("/partial-plans", status_code=202)
    def enqueue_partial(
        university_id: UUID,
        semester_id: UUID,
        body: PartialSolveRequest,
        response: Response,
        principal: Annotated[Principal, Depends(write)],
        idempotency_key: Annotated[str, Header(pattern=r"^[a-zA-Z0-9._:-]{1,80}$")],
    ) -> dict[str, object]:
        job = jobs.submit(principal, university_id, semester_id, body, idempotency_key)
        response.headers["Location"] = (
            f"/api/v1/universities/{university_id}/semesters/{semester_id}/scheduling/jobs/{job['id']}"
        )
        return job

    @router.get("/jobs/{key}")
    def inspect_job(
        university_id: UUID,
        semester_id: UUID,
        key: UUID,
        principal: Annotated[Principal, Depends(current)],
    ) -> dict[str, object]:
        return jobs.inspect(principal, university_id, semester_id, key)

    @router.post("/jobs/{key}/diagnosis")
    def diagnose_job(
        university_id: UUID,
        semester_id: UUID,
        key: UUID,
        response: Response,
        principal: Annotated[Principal, Depends(write)],
    ) -> Diagnosis:
        response.headers["Cache-Control"] = "no-store"
        return jobs.diagnosis(principal, university_id, semester_id, key)

    @router.post("/jobs/{key}/cancel")
    def cancel_job(
        university_id: UUID,
        semester_id: UUID,
        key: UUID,
        principal: Annotated[Principal, Depends(write)],
    ) -> dict[str, object]:
        return jobs.inspect(principal, university_id, semester_id, key, cancel=True)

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

    @router.get("/revisions/{key}/draft")
    def draft(
        university_id: UUID,
        semester_id: UUID,
        key: UUID,
        principal: Annotated[Principal, Depends(current)],
    ) -> dict[str, object]:
        return service.draft(principal, university_id, semester_id, key)

    @router.post("/revisions/{key}/draft/preview")
    def preview_edit(
        university_id: UUID,
        semester_id: UUID,
        key: UUID,
        body: DraftEditCommand,
        principal: Annotated[Principal, Depends(write)],
    ) -> dict[str, object]:
        return service.edit(principal, university_id, semester_id, key, body, save=False)

    @router.post("/revisions/{key}/draft")
    def save_edit(
        university_id: UUID,
        semester_id: UUID,
        key: UUID,
        body: DraftEditCommand,
        principal: Annotated[Principal, Depends(write)],
    ) -> dict[str, object]:
        return service.edit(principal, university_id, semester_id, key, body, save=True)

    @router.post("/locks", status_code=201)
    def lock(
        university_id: UUID,
        semester_id: UUID,
        body: LockCommand,
        principal: Annotated[Principal, Depends(write)],
    ) -> dict[str, object]:
        return dict(service.lock(principal, university_id, semester_id, body))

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

    router.include_router(governance_router(service, current, write))
    router.include_router(publication_router(service, current, write))
    router.include_router(report_router(service, current, write))
    return router
