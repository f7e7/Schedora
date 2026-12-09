import hmac
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, StringConstraints

from schedora.academics.dashboards import Dashboards
from schedora.academics.institutional_policies import InstitutionalPolicies
from schedora.academics.management import AcademicManagement
from schedora.academics.schedule_service import ScheduleService
from schedora.api.academic_management import academic_router
from schedora.api.institutional_policies import policy_router
from schedora.api.integration import integration_router
from schedora.api.scheduling import scheduling_router
from schedora.identity.access import Access, Invite
from schedora.identity.auth import Auth, IdentityError, Principal, csrf_for, digest
from schedora.identity.models import RoleGrant
from schedora.identity.policy import Role, Scope

Email = Annotated[str, StringConstraints(min_length=3, max_length=254)]
Password = Annotated[str, StringConstraints(min_length=1, max_length=256)]
Code = Annotated[str, StringConstraints(min_length=1, max_length=128)]
Otp = Annotated[str, StringConstraints(pattern=r"^[0-9]{6}$")]


class IdentityInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LoginBody(IdentityInput):
    email: Email
    password: Password
    otp: Otp | None = None


class RecoveryBody(IdentityInput):
    email: Email


class ActivationBody(IdentityInput):
    code: Code
    password: Password
    otp: Otp | None = None


class PasswordBody(IdentityInput):
    password: Password


class MfaBody(PasswordBody):
    otp: Otp


class UniversityBody(IdentityInput):
    code: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]


class InvitationBody(IdentityInput):
    email: Email
    role: Role
    campus_id: UUID | None = None
    faculty_id: UUID | None = None
    department_id: UUID | None = None
    professor_id: UUID | None = None
    student_id: UUID | None = None
    grant_expires_at: datetime | None = None


def grant_payload(grant: RoleGrant) -> dict[str, object]:
    return {
        "id": grant.id,
        "membership_id": grant.membership_id,
        "role": grant.role,
        "campus_id": grant.campus_id,
        "faculty_id": grant.faculty_id,
        "department_id": grant.department_id,
        "expires_at": grant.expires_at,
    }


def identity_router(auth: Auth) -> APIRouter:
    router = APIRouter(tags=["identity"])
    access = Access(auth)
    dashboards = Dashboards(access)
    secure = auth.settings.secure_cookies
    cookie = "__Host-schedora" if secure else "schedora"
    tenant = "/universities/{university_id}"

    def origin(request: Request) -> None:
        if request.headers.get("Origin") != auth.settings.auth_origin:
            raise IdentityError(403, "invalid_origin")

    def current(request: Request) -> Principal:
        return auth.principal(request.cookies.get(cookie))

    def write(request: Request, principal: Annotated[Principal, Depends(current)]) -> Principal:
        origin(request)
        csrf = request.headers.get("X-CSRF-Token", "")
        if not hmac.compare_digest(principal.csrf_hash, digest(csrf)):
            raise IdentityError(403, "invalid_csrf")
        return principal

    def client(request: Request) -> str:
        return request.client.host if request.client else "unknown"

    @router.post("/auth/login")
    def login(body: LoginBody, request: Request, response: Response) -> dict[str, str]:
        origin(request)
        result = auth.login(body.email, body.password, body.otp, client(request))
        response.set_cookie(
            cookie,
            result.token,
            secure=secure,
            httponly=True,
            samesite="lax",
            max_age=auth.settings.session_lifetime_seconds,
        )
        return {"csrf_token": result.csrf}

    @router.get("/auth/session")
    def session(
        request: Request,
        principal: Annotated[Principal, Depends(current)],
    ) -> dict[str, object]:
        return {
            "account_id": principal.account_id,
            "platform_admin": principal.platform_admin,
            "csrf_token": csrf_for(request.cookies[cookie]),
        }

    @router.post("/auth/logout", status_code=204)
    def logout(response: Response, principal: Annotated[Principal, Depends(write)]) -> None:
        auth.logout(principal)
        response.delete_cookie(cookie, secure=secure, httponly=True, samesite="lax")

    @router.post("/auth/password/recovery", status_code=202)
    def recovery(body: RecoveryBody, request: Request, background: BackgroundTasks) -> None:
        origin(request)
        delivery = auth.request_reset(body.email, client(request))
        if delivery is not None:
            background.add_task(auth.send_reset, *delivery)

    @router.post("/auth/password/reset", status_code=204)
    def reset(body: ActivationBody, request: Request) -> None:
        origin(request)
        auth.reset(body.code, body.password, client(request))

    @router.post("/auth/invitations/accept", status_code=204)
    def activate(body: ActivationBody, request: Request) -> None:
        origin(request)
        access.activate(body.code, body.password, body.otp, client(request))

    @router.post("/auth/mfa/enroll")
    def enroll_mfa(
        body: PasswordBody, principal: Annotated[Principal, Depends(write)]
    ) -> dict[str, str]:
        auth.rate_limit(f"mfa:account:{principal.account_id}", 12, 300)
        return {"provisioning_uri": auth.enroll_mfa(principal, body.password)}

    @router.post("/auth/mfa/{action}", status_code=204)
    def change_mfa(
        action: Literal["confirm", "disable"],
        body: MfaBody,
        principal: Annotated[Principal, Depends(write)],
    ) -> None:
        auth.rate_limit(f"mfa:account:{principal.account_id}", 12, 300)
        auth.change_mfa(principal, body.password, body.otp, action == "confirm")

    @router.post("/platform/universities", status_code=201)
    def provision(
        body: UniversityBody, principal: Annotated[Principal, Depends(write)]
    ) -> dict[str, UUID]:
        return {"id": access.provision(principal, body.code, body.name)}

    @router.get("/dashboards")
    def dashboard_index(principal: Annotated[Principal, Depends(current)]) -> dict[str, object]:
        return dashboards.index(principal)

    @router.get(tenant + "/dashboards/{role}")
    def dashboard_view(
        university_id: UUID,
        role: Role,
        principal: Annotated[Principal, Depends(current)],
        semester_id: UUID | None = None,
        faculty_id: UUID | None = None,
        department_id: UUID | None = None,
    ) -> dict[str, object]:
        return dashboards.view(
            principal, university_id, role, semester_id, faculty_id, department_id
        )

    @router.post(tenant + "/invitations", status_code=202)
    def invite(
        university_id: UUID,
        body: InvitationBody,
        principal: Annotated[Principal, Depends(write)],
    ) -> None:
        auth.rate_limit(f"invite:account:{principal.account_id}", 60, 900)
        access.invite(
            principal,
            university_id,
            Invite(
                body.email,
                body.role,
                Scope(body.campus_id, body.faculty_id, body.department_id),
                body.professor_id,
                body.student_id,
                body.grant_expires_at,
            ),
        )

    @router.get(tenant + "/me/grants")
    def grants(
        university_id: UUID, principal: Annotated[Principal, Depends(current)]
    ) -> list[dict[str, object]]:
        return [grant_payload(grant) for grant in access.grants(principal, university_id)]

    @router.get(tenant + "/grants")
    def managed_grants(
        university_id: UUID,
        principal: Annotated[Principal, Depends(current)],
    ) -> list[dict[str, object]]:
        return [grant_payload(grant) for grant in access.managed_grants(principal, university_id)]

    @router.delete(tenant + "/grants/{grant_id}", status_code=204)
    def revoke(
        university_id: UUID,
        grant_id: UUID,
        principal: Annotated[Principal, Depends(write)],
    ) -> None:
        access.revoke(principal, university_id, grant_id)

    @router.get(tenant + "/courses/{course_id}")
    def course(
        university_id: UUID,
        course_id: UUID,
        principal: Annotated[Principal, Depends(current)],
    ) -> dict[str, object]:
        return access.course(principal, university_id, course_id)

    @router.get(tenant + "/me/{role}")
    def personal(
        university_id: UUID,
        role: Literal[Role.STUDENT, Role.PROFESSOR],
        principal: Annotated[Principal, Depends(current)],
    ) -> dict[str, object]:
        return access.personal(principal, university_id, Role(role))

    @router.get(tenant + "/audit")
    def audit(
        university_id: UUID, principal: Annotated[Principal, Depends(current)]
    ) -> list[dict[str, object]]:
        return access.audit(principal, university_id)

    management = AcademicManagement(access)
    router.include_router(academic_router(management, current, write))
    router.include_router(integration_router(management, current, write))
    router.include_router(policy_router(InstitutionalPolicies(access), current, write))
    router.include_router(scheduling_router(ScheduleService(access), current, write))
    return router
