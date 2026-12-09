import re
import secrets
from datetime import timedelta
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, JsonValue
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from schedora.academics.catalog import Department
from schedora.academics.management import SCOPED_CATALOGS, AcademicManagement
from schedora.academics.solver_jobs import now
from schedora.academics.validation import CATALOGS, Action, Command, InputError
from schedora.identity.access import UNIVERSITY_SCOPE, unexpired_grant
from schedora.identity.auth import Principal, digest
from schedora.identity.integration_models import IntegrationAccount, IntegrationOperation
from schedora.identity.models import Account, Membership, RoleGrant
from schedora.identity.policy import Permission, Role


class CredentialIssue(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    owner_grant_id: UUID
    department_id: UUID | None = None
    label: str = Field(min_length=1, max_length=120)
    catalogs: set[str] = Field(min_length=1, max_length=32)
    actions: set[Action] = Field(min_length=1, max_length=3)
    lifetime_days: int = Field(strict=True, ge=1, le=90)


class Integrations:
    def __init__(self, management: AcademicManagement) -> None:
        self.management = management
        self.access = management.access

    @staticmethod
    def _owner(
        session: Session, tenant: UUID, grant_id: UUID, department: UUID | None
    ) -> UUID | None:
        query = (
            select(Membership.account_id)
            .join(
                RoleGrant,
                (RoleGrant.membership_id == Membership.id)
                & (RoleGrant.tenant_id == Membership.tenant_id),
            )
            .join(Account, Account.id == Membership.account_id)
            .where(
                Membership.tenant_id == tenant,
                Membership.archived_at.is_(None),
                Account.disabled_at.is_(None),
                RoleGrant.id == grant_id,
                RoleGrant.archived_at.is_(None),
                unexpired_grant(),
            )
        )
        return session.scalar(
            query.where(
                (RoleGrant.role == Role.UNIVERSITY_ADMIN.value)
                | (
                    (RoleGrant.role == Role.DEPARTMENT_MANAGER.value)
                    & (RoleGrant.department_id == department)
                    & RoleGrant.department_id.is_not(None)
                )
            )
        )

    def issue(
        self, principal: Principal, tenant: UUID, command: CredentialIssue
    ) -> dict[str, object]:
        self.access._mode(tenant)
        allowed = SCOPED_CATALOGS if command.department_id else CATALOGS.keys() - {"universities"}
        if not command.catalogs <= allowed:
            raise InputError(422, "integration_catalog_scope", "catalogs")
        with self.access.db.tenant_transaction(tenant) as session:
            self.access._with_university_lock(session, tenant)
            if (
                self._owner(session, tenant, command.owner_grant_id, command.department_id)
                != principal.account_id
            ):
                raise InputError(404, "not_found")
            if command.department_id is not None and not self._department_live(
                session, tenant, command.department_id
            ):
                raise InputError(404, "not_found")
            instant = now(session)
            key = uuid4()
            token = f"{key.hex}.{secrets.token_urlsafe(32)}"
            row = IntegrationAccount(
                id=key,
                tenant_id=tenant,
                owner_grant_id=command.owner_grant_id,
                department_id=command.department_id,
                label=command.label,
                catalogs=sorted(command.catalogs),
                actions=sorted(command.actions),
                token_digest=digest(token),
                created_at=instant,
                expires_at=instant + timedelta(days=command.lifetime_days),
            )
            session.add(row)
            session.flush()
            return {"id": row.id, "token": token, "expires_at": row.expires_at}

    @staticmethod
    def _department_live(session: Session, tenant: UUID, key: UUID) -> bool:
        return (
            session.scalar(
                select(Department.id).where(
                    Department.tenant_id == tenant,
                    Department.id == key,
                    Department.archived_at.is_(None),
                )
            )
            is not None
        )

    def _managed(
        self,
        session: Session,
        principal: Principal,
        tenant: UUID,
        key: UUID,
    ) -> IntegrationAccount:
        row = session.get(IntegrationAccount, key)
        if row is None or row.tenant_id != tenant:
            raise InputError(404, "not_found")
        owner = self._owner(session, tenant, row.owner_grant_id, row.department_id)
        if owner != principal.account_id and not self.access._allowed(
            session, tenant, principal.account_id, Permission.MEMBERS, UNIVERSITY_SCOPE
        ):
            raise InputError(404, "not_found")
        return row

    def revoke(self, principal: Principal, tenant: UUID, key: UUID) -> None:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            self.access._with_university_lock(session, tenant)
            row = self._managed(session, principal, tenant, key)
            if row.revoked_at is None:
                row.revoked_at = now(session)
                row.revoked_by = principal.account_id

    def audit(self, principal: Principal, tenant: UUID, key: UUID) -> list[dict[str, object]]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            self._managed(session, principal, tenant, key)
            rows = session.scalars(
                select(IntegrationOperation)
                .where(
                    IntegrationOperation.tenant_id == tenant,
                    IntegrationOperation.integration_id == key,
                )
                .order_by(IntegrationOperation.created_at.desc(), IntegrationOperation.id.desc())
                .limit(100)
            )
            return [
                {
                    "id": item.id,
                    "catalog": item.catalog,
                    "action": item.action,
                    "record_id": item.record_id,
                    "status": item.status,
                    "code": item.error_code,
                    "field": item.error_field,
                    "created_at": item.created_at,
                }
                for item in rows
            ]

    def execute(
        self, tenant: UUID, token: str, request_key: str, command: Command
    ) -> dict[str, object]:
        self.access._mode(tenant)
        if not re.fullmatch(r"[a-f0-9]{32}\.[A-Za-z0-9_-]{43}", token):
            raise InputError(401, "integration_credential_invalid")
        credential_id = UUID(hex=token.split(".", 1)[0])
        token_digest = digest(token)
        self.access.auth.rate_limit(f"integration:{tenant}:{token_digest}", 60, 60)
        request_digest = self.management._digest([command])
        receipt_error: InputError | None = None
        result: dict[str, object] = {}
        with self.access.db.tenant_transaction(tenant) as session:
            row = session.get(IntegrationAccount, credential_id)
            if (
                row is None
                or row.tenant_id != tenant
                or not secrets.compare_digest(row.token_digest, token_digest)
            ):
                raise InputError(401, "integration_credential_invalid")
            self.access._with_university_lock(session, tenant)
            session.refresh(row)
            instant = now(session)
            if row.revoked_at is not None or row.expires_at <= instant:
                raise InputError(401, "integration_credential_invalid")
            owner = self._owner(session, tenant, row.owner_grant_id, row.department_id)
            if owner is None or (
                row.department_id is not None
                and not self._department_live(session, tenant, row.department_id)
            ):
                raise InputError(401, "integration_credential_invalid")
            if command.catalog not in row.catalogs or command.action not in row.actions:
                raise InputError(404, "not_found")
            previous = session.scalar(
                select(IntegrationOperation).where(
                    IntegrationOperation.tenant_id == tenant,
                    IntegrationOperation.integration_id == row.id,
                    IntegrationOperation.request_key == request_key,
                )
            )
            if previous is not None:
                if previous.request_digest != request_digest:
                    raise InputError(409, "integration_key_reused")
                if previous.error_code:
                    raise InputError(previous.status, previous.error_code, previous.error_field)
                return dict(previous.response or {})
            try:
                with session.begin_nested():
                    account = Principal(owner, False, "", "")
                    record = self.management._apply(
                        session, account, tenant, command, delegated_department=row.department_id
                    )
            except InputError as error:
                receipt_error = error
            except IntegrityError as error:
                receipt_error = self.management._constraint(error)
            except StaleDataError:
                receipt_error = InputError(409, "stale_revision")
            response: dict[str, JsonValue] | None
            if receipt_error:
                response = None
                record_id = command.id
            else:
                record_id = UUID(str(record["id"]))
                response = {"id": str(record_id), "revision": int(str(record["revision"]))}
                result = dict(response)
            session.add(
                IntegrationOperation(
                    tenant_id=tenant,
                    integration_id=row.id,
                    request_key=request_key,
                    request_digest=request_digest,
                    catalog=command.catalog,
                    action=command.action,
                    created_at=instant,
                    record_id=record_id,
                    response=response,
                    status=receipt_error.status if receipt_error else 200,
                    error_code=receipt_error.code if receipt_error else None,
                    error_field=receipt_error.field if receipt_error else None,
                )
            )
        if receipt_error:
            raise receipt_error
        return result
