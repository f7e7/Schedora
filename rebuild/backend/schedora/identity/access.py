import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from schedora.academics.catalog import (
    Campus,
    Course,
    Department,
    Faculty,
    Professor,
    Student,
    University,
)
from schedora.identity.auth import (
    Auth,
    IdentityError,
    Principal,
    digest,
    hash_password,
    normalize_email,
    verified,
)
from schedora.identity.models import Account, IdentityAudit, Invitation, Membership, RoleGrant
from schedora.identity.policy import PERMISSIONS, Permission, Role, Scope

UNIVERSITY_SCOPE = Scope()


@dataclass(frozen=True)
class Invite:
    email: str
    role: Role
    scope: Scope
    professor_id: UUID | None = None
    student_id: UUID | None = None
    grant_expires_at: datetime | None = None


def unexpired_grant() -> ColumnElement[bool]:
    return or_(RoleGrant.expires_at.is_(None), RoleGrant.expires_at > func.now())


def grant_scope(grant: RoleGrant | Invitation) -> Scope:
    return Scope(grant.campus_id, grant.faculty_id, grant.department_id)


class Access:
    def __init__(self, auth: Auth) -> None:
        self.auth = auth
        self.db = auth.db

    def _mode(self, tenant: UUID) -> None:
        if self.auth.settings.university_id not in {None, tenant}:
            raise IdentityError(404, "not_found")

    @staticmethod
    def _member(session: Session, tenant: UUID, account: UUID) -> Membership | None:
        return session.scalar(
            select(Membership)
            .join(University, University.id == Membership.tenant_id)
            .where(
                Membership.tenant_id == tenant,
                Membership.account_id == account,
                Membership.archived_at.is_(None),
                University.archived_at.is_(None),
            )
        )

    @staticmethod
    def _grants(session: Session, member: Membership) -> list[RoleGrant]:
        return list(
            session.scalars(
                select(RoleGrant).where(
                    RoleGrant.tenant_id == member.tenant_id,
                    RoleGrant.membership_id == member.id,
                    RoleGrant.archived_at.is_(None),
                    unexpired_grant(),
                    or_(
                        RoleGrant.campus_id.is_(None),
                        select(Campus.id)
                        .where(
                            Campus.id == RoleGrant.campus_id,
                            Campus.tenant_id == member.tenant_id,
                            Campus.archived_at.is_(None),
                        )
                        .exists(),
                    ),
                    or_(
                        RoleGrant.faculty_id.is_(None),
                        select(Faculty.id)
                        .where(
                            Faculty.id == RoleGrant.faculty_id,
                            Faculty.tenant_id == member.tenant_id,
                            Faculty.archived_at.is_(None),
                        )
                        .exists(),
                    ),
                    or_(
                        RoleGrant.department_id.is_(None),
                        select(Department.id)
                        .where(
                            Department.id == RoleGrant.department_id,
                            Department.tenant_id == member.tenant_id,
                            Department.archived_at.is_(None),
                        )
                        .exists(),
                    ),
                )
            )
        )

    def _allowed(
        self,
        session: Session,
        tenant: UUID,
        actor: UUID,
        permission: Permission,
        scope: Scope,
    ) -> bool:
        member = self._member(session, tenant, actor)
        if member is None:
            return False
        return any(
            permission in PERMISSIONS[Role(grant.role)] and grant_scope(grant).covers(scope)
            for grant in self._grants(session, member)
        )

    def authorize(
        self,
        principal: Principal,
        tenant: UUID,
        permission: Permission,
        scope: Scope = UNIVERSITY_SCOPE,
    ) -> None:
        """Worker and resource callers must pass scope loaded from the stored target."""
        self._mode(tenant)
        with self.db.tenant_transaction(tenant) as session:
            if not self._allowed(session, tenant, principal.account_id, permission, scope):
                raise IdentityError(404, "not_found")

    def provision(self, principal: Principal, code: str, name: str) -> UUID:
        if not principal.platform_admin:
            raise IdentityError(403, "forbidden")
        tenant = self.auth.settings.university_id or uuid4()
        with self.db.tenant_transaction(tenant) as session:
            if session.get(University, tenant):
                raise IdentityError(409, "university_exists")
            session.add(University(id=tenant, code=code, name=name))
            session.flush()
            self._audit(session, tenant, principal.account_id, "university_created", tenant)
        return tenant

    def invite(self, principal: Principal, tenant: UUID, request: Invite) -> None:
        self._mode(tenant)
        email = normalize_email(request.email)
        scope, role = request.scope, request.role
        if (
            not scope.accepts(role)
            or (request.professor_id is not None) != (role is Role.PROFESSOR)
            or (request.student_id is not None) != (role is Role.STUDENT)
        ):
            raise IdentityError(422, "invalid_grant_scope")
        token = secrets.token_urlsafe(32)
        if request.grant_expires_at is not None and (
            request.grant_expires_at.tzinfo is None or request.grant_expires_at <= datetime.now(UTC)
        ):
            raise IdentityError(422, "invalid_grant_expiry")
        with self.db.tenant_transaction(tenant) as session:
            self._with_university_lock(session, tenant)
            self._require_manager(session, tenant, principal.account_id, role)
            self._invalidate_invitations(session, tenant, email, role, scope)
            for model, record_id in (
                (Campus, scope.campus_id),
                (Faculty, scope.faculty_id),
                (Department, scope.department_id),
                (Professor, request.professor_id),
                (Student, request.student_id),
            ):
                if record_id is not None:
                    resource = session.get(model, record_id)
                    if resource is None or resource.tenant_id != tenant or resource.archived_at:
                        raise IdentityError(404, "not_found")
            invitation = Invitation(
                tenant_id=tenant,
                inviter_id=principal.account_id,
                token_hash=digest(token),
                email=email,
                expires_at=datetime.now(UTC) + timedelta(days=2),
                grant_expires_at=request.grant_expires_at,
                role=role.value,
                campus_id=scope.campus_id,
                faculty_id=scope.faculty_id,
                department_id=scope.department_id,
                professor_id=request.professor_id,
                student_id=request.student_id,
            )
            session.add(invitation)
            session.flush()
            self._audit(session, tenant, principal.account_id, "invitation_created", invitation.id)
        try:
            self.auth.mailer.send(email, "invitation", f"{tenant}.{token}")
        except (OSError, RuntimeError) as error:
            raise IdentityError(503, "identity_delivery_unavailable") from error

    def activate(self, code: str, password: str, otp: str | None, client: str) -> None:
        self.auth.rate_limit(f"activate:ip:{client}", 30, 300)
        try:
            tenant_text, token = code.split(".", 1)
            tenant = UUID(tenant_text)
        except ValueError as error:
            raise IdentityError(400, "invalid_code") from error
        self._mode(tenant)
        with self.db.tenant_transaction(tenant) as session:
            self._with_university_lock(session, tenant)
            invite = session.scalar(
                select(Invitation)
                .where(
                    Invitation.tenant_id == tenant,
                    Invitation.token_hash == digest(token),
                    Invitation.archived_at.is_(None),
                )
                .with_for_update()
            )
            now = datetime.now(UTC)
            if invite is None or invite.used_at or invite.expires_at <= now:
                raise IdentityError(400, "invalid_code")
            if invite.grant_expires_at is not None and invite.grant_expires_at <= now:
                raise IdentityError(400, "invalid_code")
            self._require_manager(session, tenant, invite.inviter_id, Role(invite.role))
            account = session.scalar(
                select(Account)
                .where(
                    Account.email == invite.email,
                )
                .with_for_update()
            )
            if account is None:
                account = Account(email=invite.email, password_hash=hash_password(password))
                session.add(account)
                session.flush()
            elif account.disabled_at or not verified(account.password_hash, password):
                raise IdentityError(401, "invalid_credentials")
            elif account.mfa_secret is not None:
                self.auth._validate_mfa(account, otp, account.mfa_secret)
            member = self._member(session, tenant, account.id)
            if member is None:
                member = Membership(tenant_id=tenant, account_id=account.id)
                session.add(member)
                session.flush()
            self._attach_member(member, invite)
            grant = session.scalar(
                select(RoleGrant).where(
                    RoleGrant.tenant_id == tenant,
                    RoleGrant.membership_id == member.id,
                    RoleGrant.role == invite.role,
                    RoleGrant.campus_id == invite.campus_id,
                    RoleGrant.faculty_id == invite.faculty_id,
                    RoleGrant.department_id == invite.department_id,
                )
            )
            if grant is None:
                grant = RoleGrant(
                    tenant_id=tenant,
                    membership_id=member.id,
                    role=invite.role,
                    campus_id=invite.campus_id,
                    faculty_id=invite.faculty_id,
                    department_id=invite.department_id,
                    expires_at=invite.grant_expires_at,
                )
                session.add(grant)
            else:
                grant.archived_at = None
                grant.expires_at = invite.grant_expires_at
            invite.used_at = now
            session.flush()
            self._audit(session, tenant, account.id, "grant_accepted", grant.id)

    def grants(self, principal: Principal, tenant: UUID) -> list[RoleGrant]:
        self._mode(tenant)
        with self.db.tenant_transaction(tenant) as session:
            member = self._member(session, tenant, principal.account_id)
            if member is None:
                raise IdentityError(404, "not_found")
            grants = self._grants(session, member)
            session.expunge_all()
            return grants

    def managed_grants(self, principal: Principal, tenant: UUID) -> list[RoleGrant]:
        self._mode(tenant)
        with self.db.tenant_transaction(tenant) as session:
            is_admin = self._allowed(
                session, tenant, principal.account_id, Permission.MEMBERS, Scope()
            )
            if not is_admin and not principal.platform_admin:
                raise IdentityError(404, "not_found")
            statement = select(RoleGrant).where(
                RoleGrant.tenant_id == tenant, RoleGrant.archived_at.is_(None)
            )
            if not is_admin:
                statement = statement.where(RoleGrant.role == Role.UNIVERSITY_ADMIN.value)
            elif not principal.platform_admin:
                statement = statement.where(RoleGrant.role != Role.UNIVERSITY_ADMIN.value)
            grants = list(session.scalars(statement.order_by(RoleGrant.id).limit(100)))
            session.expunge_all()
            return grants

    def revoke(self, principal: Principal, tenant: UUID, grant_id: UUID) -> None:
        self._mode(tenant)
        with self.db.tenant_transaction(tenant) as session:
            self._with_university_lock(session, tenant)
            grant = session.scalar(
                select(RoleGrant).where(
                    RoleGrant.tenant_id == tenant,
                    RoleGrant.id == grant_id,
                    RoleGrant.archived_at.is_(None),
                )
            )
            if grant is None:
                raise IdentityError(404, "not_found")
            self._require_manager(session, tenant, principal.account_id, Role(grant.role))
            grant.archived_at = datetime.now(UTC)
            member = session.get(Membership, grant.membership_id)
            account = session.get(Account, member.account_id) if member is not None else None
            if account is not None:
                self._invalidate_invitations(
                    session, tenant, account.email, Role(grant.role), grant_scope(grant)
                )
            self._audit(session, tenant, principal.account_id, "grant_revoked", grant.id)

    def course(self, principal: Principal, tenant: UUID, course_id: UUID) -> dict[str, object]:
        self._mode(tenant)
        with self.db.tenant_transaction(tenant) as session:
            result = session.execute(
                select(Course, Department)
                .join(
                    Department,
                    (Department.id == Course.department_id) & (Department.tenant_id == tenant),
                )
                .where(
                    Course.tenant_id == tenant,
                    Course.id == course_id,
                    Course.archived_at.is_(None),
                    Department.archived_at.is_(None),
                )
            ).first()
            if result is None:
                raise IdentityError(404, "not_found")
            course, dept = result
            if not self._allowed(
                session,
                tenant,
                principal.account_id,
                Permission.CATALOG,
                Scope(faculty_id=dept.faculty_id, department_id=dept.id),
            ):
                raise IdentityError(404, "not_found")
            return {"id": course.id, "title": course.title, "code": course.code}

    def personal(self, principal: Principal, tenant: UUID, role: Role) -> dict[str, object]:
        self._mode(tenant)
        with self.db.tenant_transaction(tenant) as session:
            member = self._member(session, tenant, principal.account_id)
            if member is None or not any(
                g.role == role.value for g in self._grants(session, member)
            ):
                raise IdentityError(404, "not_found")
            personal = (
                session.get(Student, member.student_id)
                if role is Role.STUDENT and member.student_id
                else session.get(Professor, member.professor_id)
                if role is Role.PROFESSOR and member.professor_id
                else None
            )
            if personal is None or personal.tenant_id != tenant or personal.archived_at:
                raise IdentityError(404, "not_found")
            return {"id": personal.id, "code": personal.code, "display_name": personal.display_name}

    def audit(self, principal: Principal, tenant: UUID) -> list[dict[str, object]]:
        self._mode(tenant)
        with self.db.tenant_transaction(tenant) as session:
            if not self._allowed(session, tenant, principal.account_id, Permission.AUDIT, Scope()):
                raise IdentityError(404, "not_found")
            rows = session.scalars(
                select(IdentityAudit)
                .where(
                    IdentityAudit.tenant_id == tenant,
                )
                .order_by(IdentityAudit.created_at.desc(), IdentityAudit.id)
                .limit(100)
            )
            return [
                {"action": row.action, "subject_id": row.subject_id, "created_at": row.created_at}
                for row in rows
            ]

    def _require_manager(
        self, session: Session, tenant: UUID, actor_id: UUID, target: Role
    ) -> None:
        actor = session.get(Account, actor_id)
        if actor is not None and actor.disabled_at is None:
            if actor.platform_admin and target is Role.UNIVERSITY_ADMIN:
                return
            if target not in {Role.UNIVERSITY_ADMIN, Role.PLATFORM_ADMIN} and self._allowed(
                session, tenant, actor_id, Permission.MEMBERS, Scope()
            ):
                return
        raise IdentityError(403, "forbidden")

    @staticmethod
    def _invalidate_invitations(
        session: Session, tenant: UUID, email: str, role: Role, scope: Scope
    ) -> None:
        session.execute(
            update(Invitation)
            .where(
                Invitation.tenant_id == tenant,
                Invitation.email == email,
                Invitation.role == role.value,
                Invitation.campus_id == scope.campus_id,
                Invitation.faculty_id == scope.faculty_id,
                Invitation.department_id == scope.department_id,
                Invitation.used_at.is_(None),
            )
            .values(used_at=datetime.now(UTC), revision=Invitation.revision + 1)
        )

    @staticmethod
    def _with_university_lock(session: Session, tenant: UUID) -> None:
        university = session.get(University, tenant, with_for_update=True)
        if university is None or university.archived_at:
            raise IdentityError(404, "not_found")

    @staticmethod
    def _attach_member(member: Membership, invite: Invitation) -> None:
        if invite.professor_id:
            if member.professor_id not in {None, invite.professor_id}:
                raise IdentityError(409, "personal_link_conflict")
            member.professor_id = invite.professor_id
        if invite.student_id:
            if member.student_id not in {None, invite.student_id}:
                raise IdentityError(409, "personal_link_conflict")
            member.student_id = invite.student_id

    @staticmethod
    def _audit(session: Session, tenant: UUID, actor: UUID, action: str, subject: UUID) -> None:
        session.add(
            IdentityAudit(
                tenant_id=tenant,
                account_id=actor,
                action=action,
                subject_id=subject,
                created_at=datetime.now(UTC),
            )
        )
