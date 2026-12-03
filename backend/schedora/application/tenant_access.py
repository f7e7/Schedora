from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from schedora.application.identity import (
    IdentityError,
    IdentityService,
    Principal,
    RecoveryDelivery,
    digest,
    new_token,
    normalized_email,
    now_utc,
)
from schedora.config import Settings
from schedora.domains.identity.access import (
    TENANT_SCOPE,
    Access,
    Grant,
    Permission,
    Role,
    Scope,
    valid_scope,
)
from schedora.persistence.database import Database
from schedora.persistence.models.academic import Campus, Department, Faculty, Student, University
from schedora.persistence.models.identity import (
    Account,
    IdentityAudit,
    Invitation,
    Membership,
    RoleGrant,
    TenantPrivacy,
)
from schedora.persistence.models.staff import Professor


@dataclass(frozen=True)
class Privacy:
    file_retention_days: int = 90
    audit_retention_days: int = 365
    allow_exports: bool = False


@dataclass(frozen=True)
class InvitationRequest:
    address: str
    role: Role
    scope: Scope
    professor_id: UUID | None = None
    student_id: UUID | None = None


def audit(session: Session, tenant_id: UUID, actor: UUID, action: str, target: UUID | None) -> None:
    session.add(
        IdentityAudit(
            tenant_id=tenant_id,
            actor_id=actor,
            action=action,
            target_id=target,
        )
    )


class TenantAccess:
    def __init__(self, database: Database, identity: IdentityService, settings: Settings) -> None:
        self.db = database
        self.identity = identity
        self.settings = settings

    def check_mode(self, tenant_id: UUID) -> None:
        if (
            self.settings.deployment_mode == "on_premise"
            and self.settings.on_premise_tenant_id != tenant_id
        ):
            raise IdentityError(404, "not_found")

    def create_university(self, principal: Principal, code: str, name: str, timezone: str) -> UUID:
        if not principal.platform_admin:
            raise IdentityError(403, "forbidden")
        tenant_id = (
            self.settings.on_premise_tenant_id
            if (self.settings.deployment_mode == "on_premise")
            else uuid4()
        )
        assert tenant_id is not None
        with self.db.tenant_transaction(tenant_id) as session:
            # One id in on-premise mode, and a globally unique code in either mode.
            if session.get(University, tenant_id) is not None:
                raise IdentityError(409, "university_exists")
            session.add(University(id=tenant_id, code=code, name=name, timezone=timezone))
            session.flush()
            audit(session, tenant_id, principal.account_id, "university.created", tenant_id)
        return tenant_id

    def own_tenants(self, principal: Principal) -> list[UUID]:
        with self.db.transaction() as session:
            session.execute(
                text("SELECT set_config('schedora.account_id', :actor, true)"),
                {"actor": str(principal.account_id)},
            )
            statement = select(Membership.tenant_id).where(
                Membership.account_id == principal.account_id,
                Membership.disabled_at.is_(None),
                select(RoleGrant.id)
                .where(
                    RoleGrant.tenant_id == Membership.tenant_id,
                    RoleGrant.membership_id == Membership.id,
                    RoleGrant.revoked_at.is_(None),
                )
                .exists(),
            )
            if self.settings.deployment_mode == "on_premise":
                statement = statement.where(
                    Membership.tenant_id == self.settings.on_premise_tenant_id
                )
            return list(session.scalars(statement.order_by(Membership.tenant_id)))

    def access(self, session: Session, principal: Principal, tenant_id: UUID) -> Access:
        return self._account_access(session, principal.account_id, tenant_id)

    def _account_access(self, session: Session, account_id: UUID, tenant_id: UUID) -> Access:
        self.check_mode(tenant_id)
        self._active_university(session, tenant_id)
        member = self._member(session, tenant_id, account_id)
        if member is None or member.disabled_at is not None:
            raise IdentityError(404, "not_found")
        rows = session.scalars(
            select(RoleGrant).where(
                RoleGrant.tenant_id == tenant_id,
                RoleGrant.membership_id == member.id,
                RoleGrant.revoked_at.is_(None),
            )
        ).all()
        if not rows:
            raise IdentityError(404, "not_found")
        grants = tuple(
            Grant(Role(row.role), Scope(row.campus_id, row.faculty_id, row.department_id))
            for row in rows
        )
        professor_id = member.professor_id
        student_id = member.student_id
        if professor_id is not None and any(grant.role == Role.PROFESSOR for grant in grants):
            professor = session.get(Professor, (tenant_id, professor_id))
            if professor is None or professor.archived_at is not None:
                professor_id = None
        if student_id is not None and any(grant.role == Role.STUDENT for grant in grants):
            student = session.get(Student, (tenant_id, student_id))
            if student is None or student.archived_at is not None:
                student_id = None
        return Access(tenant_id, account_id, grants, professor_id, student_id)

    def invite(
        self,
        principal: Principal,
        tenant_id: UUID,
        request: InvitationRequest,
    ) -> RecoveryDelivery:
        self.check_mode(tenant_id)
        with self.db.tenant_transaction(tenant_id) as session:
            self._lock_grants(session, tenant_id)
            self._manage(
                session, principal.account_id, principal.platform_admin, tenant_id, request.role
            )
            self._validate_scope(session, tenant_id, request.role, request.scope)
            self._validate_personal(session, tenant_id, request)
            secret = f"{tenant_id}.{new_token()}"
            invitation = Invitation(
                tenant_id=tenant_id,
                email=normalized_email(request.address),
                role=request.role,
                campus_id=request.scope.campus_id,
                faculty_id=request.scope.faculty_id,
                department_id=request.scope.department_id,
                professor_id=request.professor_id,
                student_id=request.student_id,
                granted_by=principal.account_id,
                token_digest=digest(secret),
                expires_at=now_utc() + timedelta(seconds=self.settings.invitation_lifetime_seconds),
            )
            session.add(invitation)
            session.flush()
            audit(session, tenant_id, principal.account_id, "invitation.created", invitation.id)
            return RecoveryDelivery(invitation.email, secret)

    def accept(self, token: str, password: str | None) -> UUID:
        try:
            prefix, _ = token.split(".", 1)
            tenant_id = UUID(prefix)
        except ValueError:
            raise IdentityError(400, "invalid_or_expired_token") from None
        self.check_mode(tenant_id)
        with self.db.tenant_transaction(tenant_id) as session:
            invitation = session.scalar(
                select(Invitation)
                .where(
                    Invitation.tenant_id == tenant_id,
                    Invitation.token_digest == digest(token),
                    Invitation.used_at.is_(None),
                    Invitation.expires_at > now_utc(),
                )
                .with_for_update()
            )
            if invitation is None:
                raise IdentityError(400, "invalid_or_expired_token")
            self._lock_grants(session, tenant_id)
            grantor = session.get(Account, invitation.granted_by)
            role = Role(invitation.role)
            if grantor is None or not grantor.active:
                raise IdentityError(400, "invalid_or_expired_token")
            try:
                self._manage(session, grantor.id, grantor.platform_admin, tenant_id, role)
            except IdentityError:
                raise IdentityError(400, "invalid_or_expired_token") from None
            scope = Scope(invitation.campus_id, invitation.faculty_id, invitation.department_id)
            self._validate_scope(session, tenant_id, role, scope)
            account = self._accept_account(session, invitation.email, password)
            member = self._member(session, tenant_id, account.id, lock=True)
            if member is None:
                member = Membership(tenant_id=tenant_id, account_id=account.id)
                session.add(member)
                session.flush()
            if member.disabled_at is not None:
                raise IdentityError(403, "membership_disabled")
            self._link_personal(session, tenant_id, member, invitation)
            self._add_grant(session, member, invitation.granted_by, role, scope)
            invitation.used_at = now_utc()
            audit(session, tenant_id, account.id, "invitation.accepted", invitation.id)
            return tenant_id

    def grant(
        self,
        principal: Principal,
        tenant_id: UUID,
        account_id: UUID,
        role: Role,
        scope: Scope,
    ) -> UUID:
        self.check_mode(tenant_id)
        with self.db.tenant_transaction(tenant_id) as session:
            self._lock_grants(session, tenant_id)
            self._manage(session, principal.account_id, principal.platform_admin, tenant_id, role)
            self._validate_scope(session, tenant_id, role, scope)
            member = self._member(session, tenant_id, account_id, lock=True)
            if member is None or member.disabled_at is not None:
                raise IdentityError(404, "not_found")
            if role == Role.PROFESSOR and member.professor_id is None:
                raise IdentityError(409, "personal_link_required")
            if role == Role.STUDENT and member.student_id is None:
                raise IdentityError(409, "personal_link_required")
            grant = self._add_grant(session, member, principal.account_id, role, scope)
            audit(session, tenant_id, principal.account_id, "grant.assigned", grant.id)
            return grant.id

    def revoke(self, principal: Principal, tenant_id: UUID, grant_id: UUID) -> None:
        self.check_mode(tenant_id)
        with self.db.tenant_transaction(tenant_id) as session:
            self._lock_grants(session, tenant_id)
            self._active_university(session, tenant_id)
            stmt = select(RoleGrant).where(
                RoleGrant.tenant_id == tenant_id, RoleGrant.id == grant_id
            )
            if principal.platform_admin:
                stmt = stmt.where(RoleGrant.role == Role.UNIVERSITY_ADMIN)
            else:
                self.require(self.access(session, principal, tenant_id), Permission.MEMBERS)
            grant = session.scalar(stmt.with_for_update())
            if grant is None:
                raise IdentityError(404, "not_found")
            self._manage(
                session, principal.account_id, principal.platform_admin, tenant_id, Role(grant.role)
            )
            if grant.revoked_at is None:
                grant.revoked_at = now_utc()
                audit(session, tenant_id, principal.account_id, "grant.revoked", grant.id)

    def active_grants(
        self,
        principal: Principal,
        tenant_id: UUID,
        *,
        offset: int,
    ) -> list[dict[str, UUID | str | None]]:
        self.check_mode(tenant_id)
        with self.db.tenant_transaction(tenant_id) as session:
            self._active_university(session, tenant_id)
            stmt = (
                select(RoleGrant, Membership)
                .join(
                    Membership,
                    (
                        (Membership.tenant_id == RoleGrant.tenant_id)
                        & (Membership.id == RoleGrant.membership_id)
                    ),
                )
                .where(
                    RoleGrant.tenant_id == tenant_id,
                    RoleGrant.revoked_at.is_(None),
                    Membership.disabled_at.is_(None),
                )
            )
            if principal.platform_admin:
                stmt = stmt.where(RoleGrant.role == Role.UNIVERSITY_ADMIN)
            else:
                self.require(self.access(session, principal, tenant_id), Permission.MEMBERS)
            return [
                {
                    "id": grant.id,
                    "account_id": member.account_id,
                    "role": grant.role,
                    "campus_id": grant.campus_id,
                    "faculty_id": grant.faculty_id,
                    "department_id": grant.department_id,
                }
                for grant, member in session.execute(
                    stmt.order_by(RoleGrant.id).limit(100).offset(offset)
                )
            ]

    def read_privacy(self, principal: Principal, tenant_id: UUID) -> Privacy:
        self.check_mode(tenant_id)
        with self.db.tenant_transaction(tenant_id) as session:
            self.require(self.access(session, principal, tenant_id), Permission.PRIVACY)
            return self.privacy(session, tenant_id)

    def update_privacy(self, principal: Principal, tenant_id: UUID, settings: Privacy) -> None:
        self.check_mode(tenant_id)
        with self.db.tenant_transaction(tenant_id) as session:
            self._lock_grants(session, tenant_id)
            self.require(self.access(session, principal, tenant_id), Permission.PRIVACY)
            current = session.get(TenantPrivacy, (tenant_id, tenant_id))
            if current is None:
                current = TenantPrivacy(tenant_id=tenant_id, id=tenant_id)
                session.add(current)
            current.file_retention_days = settings.file_retention_days
            current.audit_retention_days = settings.audit_retention_days
            current.allow_exports = settings.allow_exports
            audit(session, tenant_id, principal.account_id, "privacy.updated", tenant_id)

    @staticmethod
    def privacy(session: Session, tenant_id: UUID) -> Privacy:
        current = session.get(TenantPrivacy, (tenant_id, tenant_id))
        if current is None:
            return Privacy()
        return Privacy(
            current.file_retention_days, current.audit_retention_days, current.allow_exports
        )

    @staticmethod
    def require(access: Access, permission: Permission, scope: Scope = TENANT_SCOPE) -> None:
        if not access.allows(permission, scope):
            raise IdentityError(403, "forbidden")

    @staticmethod
    def _active_university(session: Session, tenant_id: UUID) -> None:
        row = session.get(University, tenant_id)
        if row is None or row.archived_at is not None:
            raise IdentityError(404, "not_found")

    @staticmethod
    def _lock_grants(session: Session, tenant_id: UUID) -> None:
        session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:tenant, 4))"),
            {"tenant": str(tenant_id)},
        )

    def _manage(
        self,
        session: Session,
        account_id: UUID,
        platform_admin: bool,
        tenant_id: UUID,
        role: Role,
    ) -> None:
        self._active_university(session, tenant_id)
        if role == Role.PLATFORM_ADMIN:
            raise IdentityError(403, "forbidden")
        if role == Role.UNIVERSITY_ADMIN:
            if platform_admin:
                return
            raise IdentityError(403, "forbidden")
        self.require(self._account_access(session, account_id, tenant_id), Permission.MEMBERS)

    @staticmethod
    def _member(
        session: Session,
        tenant_id: UUID,
        account_id: UUID,
        *,
        lock: bool = False,
    ) -> Membership | None:
        stmt = select(Membership).where(
            Membership.tenant_id == tenant_id,
            Membership.account_id == account_id,
        )
        return session.scalar(stmt.with_for_update() if lock else stmt)

    @staticmethod
    def _validate_scope(session: Session, tenant_id: UUID, role: Role, scope: Scope) -> None:
        if not valid_scope(role, scope):
            raise IdentityError(422, "invalid_role_scope")
        for model, record_id in (
            (Campus, scope.campus_id),
            (Faculty, scope.faculty_id),
            (Department, scope.department_id),
        ):
            if record_id is not None:
                row = session.get(model, (tenant_id, record_id))
                if row is None or row.archived_at is not None:
                    raise IdentityError(404, "not_found")

    @staticmethod
    def _validate_personal(session: Session, tenant_id: UUID, request: InvitationRequest) -> None:
        if (request.role == Role.PROFESSOR) != (request.professor_id is not None) or (
            request.role == Role.STUDENT
        ) != (request.student_id is not None):
            raise IdentityError(422, "personal_link_required")
        for model, record_id in ((Professor, request.professor_id), (Student, request.student_id)):
            if record_id is not None:
                row = session.get(model, (tenant_id, record_id))
                if row is None or row.archived_at is not None:
                    raise IdentityError(404, "not_found")

    def _accept_account(self, session: Session, email: str, password: str | None) -> Account:
        self.identity.lock_email(session, email)
        account = session.scalar(select(Account).where(Account.email == email))
        if account is not None:
            if not account.active:
                raise IdentityError(403, "account_disabled")
            return account
        if password is None:
            raise IdentityError(422, "password_required")
        account = Account(email=email, password_hash=self.identity.hash_new_password(password))
        session.add(account)
        session.flush()
        return account

    @staticmethod
    def _link_personal(
        session: Session,
        tenant_id: UUID,
        member: Membership,
        invitation: Invitation,
    ) -> None:
        if invitation.professor_id is not None:
            professor = session.get(Professor, (tenant_id, invitation.professor_id))
            if professor is None or professor.archived_at is not None:
                raise IdentityError(404, "not_found")
            if member.professor_id not in {None, invitation.professor_id}:
                raise IdentityError(409, "personal_link_conflict")
            member.professor_id = invitation.professor_id
        if invitation.student_id is not None:
            student = session.get(Student, (tenant_id, invitation.student_id))
            if student is None or student.archived_at is not None:
                raise IdentityError(404, "not_found")
            if member.student_id not in {None, invitation.student_id}:
                raise IdentityError(409, "personal_link_conflict")
            member.student_id = invitation.student_id

    @staticmethod
    def _add_grant(
        session: Session,
        member: Membership,
        actor_id: UUID,
        role: Role,
        scope: Scope,
    ) -> RoleGrant:
        row = session.scalar(
            select(RoleGrant).where(
                RoleGrant.tenant_id == member.tenant_id,
                RoleGrant.membership_id == member.id,
                RoleGrant.role == role,
                RoleGrant.campus_id == scope.campus_id,
                RoleGrant.faculty_id == scope.faculty_id,
                RoleGrant.department_id == scope.department_id,
                RoleGrant.revoked_at.is_(None),
            )
        )
        if row is None:
            row = RoleGrant(
                tenant_id=member.tenant_id,
                membership_id=member.id,
                granted_by=actor_id,
                role=role,
                campus_id=scope.campus_id,
                faculty_id=scope.faculty_id,
                department_id=scope.department_id,
            )
            session.add(row)
            session.flush()
        return row
