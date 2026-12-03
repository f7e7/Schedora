from datetime import datetime
from typing import Annotated, cast
from urllib.parse import quote
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, BackgroundTasks, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, EmailStr, Field, StringConstraints

from schedora.api.identity import PrincipalDependency, limiter_for, mailer_for, tenants_for
from schedora.application.identity import IdentityError
from schedora.application.tenant_access import InvitationRequest, Privacy
from schedora.application.tenant_resources import MAX_FILE_BYTES, ScheduleView, TenantResources
from schedora.domains.identity.access import Role, Scope
from schedora.infrastructure.identity_delivery import deliver

router = APIRouter(prefix="/api/v1", tags=["access"])
tenant_prefix = "/tenants/{tenant_id}"


class UniversityBody(BaseModel):
    code: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field(min_length=1, max_length=200)
    timezone: str = Field(max_length=80)


class GrantBody(BaseModel):
    role: Role
    campus_id: UUID | None = None
    faculty_id: UUID | None = None
    department_id: UUID | None = None

    def organizational_scope(self) -> Scope:
        return Scope(self.campus_id, self.faculty_id, self.department_id)


class InvitationBody(GrantBody):
    email: EmailStr
    professor_id: UUID | None = None
    student_id: UUID | None = None


class AssignGrantBody(GrantBody):
    account_id: UUID


class PrivacyBody(BaseModel):
    file_retention_days: int = Field(ge=1, le=3650)
    audit_retention_days: int = Field(ge=1, le=3650)
    allow_exports: bool


class ProbeBody(BaseModel):
    idempotency_key: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)
    ]


def resources_for(request: Request) -> TenantResources:
    return cast(TenantResources, request.app.state.resources)


@router.post("/platform/universities", status_code=201)
def university(
    request: Request,
    principal: PrincipalDependency,
    body: UniversityBody,
) -> dict[str, UUID]:
    try:
        ZoneInfo(body.timezone)
    except (ValueError, ZoneInfoNotFoundError):
        raise IdentityError(422, "invalid_academic_timezone") from None
    result = tenants_for(request).create_university(principal, body.code, body.name, body.timezone)
    return {"tenant_id": result}


@router.post(tenant_prefix + "/invitations", status_code=202)
def invite(
    request: Request,
    tenant_id: UUID,
    principal: PrincipalDependency,
    body: InvitationBody,
    tasks: BackgroundTasks,
) -> dict[str, str]:
    limiter_for(request).enforce("invite.actor", str(principal.account_id), 20)
    delivery = tenants_for(request).invite(
        principal,
        tenant_id,
        InvitationRequest(
            body.email,
            body.role,
            body.organizational_scope(),
            body.professor_id,
            body.student_id,
        ),
    )
    tasks.add_task(deliver, mailer_for(request), delivery.address, "invitation", delivery.token)
    return {"status": "accepted"}


@router.get(tenant_prefix + "/grants")
def active_grants(
    request: Request,
    tenant_id: UUID,
    principal: PrincipalDependency,
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
) -> list[dict[str, UUID | str | None]]:
    return tenants_for(request).active_grants(principal, tenant_id, offset=offset)


@router.post(tenant_prefix + "/grants", status_code=201)
def grant(
    request: Request,
    tenant_id: UUID,
    principal: PrincipalDependency,
    body: AssignGrantBody,
) -> dict[str, UUID]:
    result = tenants_for(request).grant(
        principal,
        tenant_id,
        body.account_id,
        body.role,
        body.organizational_scope(),
    )
    return {"grant_id": result}


@router.delete(tenant_prefix + "/grants/{grant_id}", status_code=204)
def revoke(
    request: Request, tenant_id: UUID, grant_id: UUID, principal: PrincipalDependency
) -> None:
    tenants_for(request).revoke(principal, tenant_id, grant_id)


@router.get(tenant_prefix + "/privacy")
def privacy(request: Request, tenant_id: UUID, principal: PrincipalDependency) -> Privacy:
    return tenants_for(request).read_privacy(principal, tenant_id)


@router.put(tenant_prefix + "/privacy", status_code=204)
def update_privacy(
    request: Request,
    tenant_id: UUID,
    principal: PrincipalDependency,
    body: PrivacyBody,
) -> None:
    tenants_for(request).update_privacy(
        principal,
        tenant_id,
        Privacy(body.file_retention_days, body.audit_retention_days, body.allow_exports),
    )


@router.get(tenant_prefix + "/courses/{course_id}")
def course(
    request: Request,
    tenant_id: UUID,
    course_id: UUID,
    principal: PrincipalDependency,
) -> dict[str, object]:
    row = resources_for(request).course(principal, tenant_id, course_id)
    return {
        "id": row.id,
        "code": row.code,
        "title": row.title,
        "department_id": row.department_id,
        "credits": str(row.academic_credits),
    }


@router.get(tenant_prefix + "/schedules/{version_id}")
def schedule(
    request: Request,
    tenant_id: UUID,
    version_id: UUID,
    principal: PrincipalDependency,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
) -> ScheduleView:
    return resources_for(request).schedule(
        principal, tenant_id, version_id, limit=limit, offset=offset
    )


@router.get(tenant_prefix + "/reports/{report_id}")
@router.post(tenant_prefix + "/reports/{report_id}/export")
def report(
    request: Request,
    response: Response,
    tenant_id: UUID,
    report_id: UUID,
    principal: PrincipalDependency,
) -> dict[str, object]:
    export = request.method == "POST"
    row = resources_for(request).get_report(principal, tenant_id, report_id, export=export)
    if export:
        response.headers["Content-Disposition"] = f'attachment; filename="report-{row.id}.json"'
    return {
        "id": row.id,
        "schedule_version_id": row.schedule_version_id,
        "passed": row.passed,
        "violation_count": row.violation_count,
    }


@router.post(tenant_prefix + "/jobs/probes", status_code=202)
def probe(
    request: Request,
    tenant_id: UUID,
    principal: PrincipalDependency,
    body: ProbeBody,
) -> dict[str, UUID]:
    result = resources_for(request).probe(principal, tenant_id, body.idempotency_key)
    return {"job_id": result}


@router.get(tenant_prefix + "/jobs/{job_id}")
def job(
    request: Request,
    tenant_id: UUID,
    job_id: UUID,
    principal: PrincipalDependency,
) -> dict[str, object]:
    row = resources_for(request).get_job(principal, tenant_id, job_id)
    return {
        "id": row.id,
        "kind": row.kind,
        "status": row.status,
        "created_at": row.created_at,
        "finished_at": row.finished_at,
    }


@router.delete(tenant_prefix + "/jobs/{job_id}", status_code=204)
def cancel_job(
    request: Request, tenant_id: UUID, job_id: UUID, principal: PrincipalDependency
) -> None:
    resources_for(request).cancel_job(principal, tenant_id, job_id)


@router.post(tenant_prefix + "/files", status_code=201)
async def upload(
    request: Request,
    tenant_id: UUID,
    principal: PrincipalDependency,
    filename: Annotated[
        str,
        Query(
            min_length=1,
            max_length=180,
            pattern=r"^[^/\\\x00-\x1f\x7f]+$",
        ),
    ],
) -> dict[str, UUID]:
    resources = resources_for(request)
    await run_in_threadpool(resources.authorize_upload, principal, tenant_id)
    await run_in_threadpool(
        limiter_for(request).enforce,
        "files.upload",
        str(principal.account_id),
        20,
        tenant_id=tenant_id,
    )
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_FILE_BYTES:
            raise IdentityError(413, "file_size")
        data.extend(chunk)
    file_id = await run_in_threadpool(
        resources.put_file,
        principal,
        tenant_id,
        filename,
        bytes(data),
    )
    return {"file_id": file_id}


@router.get(tenant_prefix + "/files/{file_id}")
def file(
    request: Request, tenant_id: UUID, file_id: UUID, principal: PrincipalDependency
) -> Response:
    filename, data = resources_for(request).read_file(principal, tenant_id, file_id)
    return Response(
        data,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename, safe='')}"},
    )


@router.get(tenant_prefix + "/audit")
def audit_history(
    request: Request, tenant_id: UUID, principal: PrincipalDependency
) -> list[dict[str, UUID | str | datetime | None]]:
    return [
        {
            "id": row.id,
            "actor_id": row.actor_id,
            "action": row.action,
            "target_id": row.target_id,
            "created_at": row.created_at,
        }
        for row in resources_for(request).audit_history(principal, tenant_id)
    ]
