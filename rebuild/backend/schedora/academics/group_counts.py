from datetime import UTC, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from schedora.academics.base import TenantRecord
from schedora.academics.catalog import AcademicProgram, Department, Faculty, Semester
from schedora.academics.management import AcademicManagement
from schedora.academics.management_models import AcademicChange
from schedora.academics.repository import AcademicRecordNotFound, AcademicRepository
from schedora.academics.teaching import ProgramGroupCount, StudentGroup
from schedora.academics.validation import Command, InputError
from schedora.identity.auth import Principal
from schedora.identity.policy import Permission, Role, Scope


class NewGroup(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str
    name: str
    admission_cohort_id: UUID | None = None


class ArchiveGroup(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    revision: int = Field(strict=True, ge=1)


class Reconciliation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    create: list[NewGroup] = Field(default_factory=list, max_length=100)
    archive: list[ArchiveGroup] = Field(default_factory=list, max_length=100)


class CountCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: int = Field(strict=True, ge=0)
    desired_count: int = Field(strict=True, ge=0, le=2147483647)
    reconcile: Reconciliation | None = None


def require[Record: TenantRecord](
    session: Session, tenant: UUID, model: type[Record], key: UUID
) -> Record:
    try:
        return AcademicRepository(session, tenant).require(model, key)
    except AcademicRecordNotFound as error:
        raise InputError(404, "not_found") from error


def program_scope(session: Session, tenant: UUID, program: AcademicProgram) -> Scope:
    department = require(session, tenant, Department, program.department_id)
    require(session, tenant, Faculty, department.faculty_id)
    return Scope(faculty_id=department.faculty_id, department_id=department.id)


def count_state(
    session: Session, tenant: UUID, program: UUID, term: UUID
) -> tuple[ProgramGroupCount | None, list[StudentGroup]]:
    count = session.scalar(
        select(ProgramGroupCount).where(
            ProgramGroupCount.tenant_id == tenant,
            ProgramGroupCount.program_id == program,
            ProgramGroupCount.semester_id == term,
        )
    )
    groups = list(
        session.scalars(
            select(StudentGroup)
            .where(
                StudentGroup.tenant_id == tenant,
                StudentGroup.program_id == program,
                StudentGroup.semester_id == term,
                StudentGroup.archived_at.is_(None),
            )
            .order_by(StudentGroup.id)
        )
    )
    return count, groups


def count_view(count: ProgramGroupCount | None, groups: list[StudentGroup]) -> dict[str, object]:
    return {
        "id": count.id if count else None,
        "revision": count.revision if count else 0,
        "desired_count": count.desired_count if count else None,
        "actual_count": len(groups),
        "status": "unconfigured"
        if count is None
        else ("matched" if count.desired_count == len(groups) else "different"),
        "groups": [
            {"id": group.id, "code": group.code, "revision": group.revision} for group in groups
        ],
    }


class GroupCounts:
    def __init__(self, management: AcademicManagement) -> None:
        self.management = management
        self.access = management.access

    def execute(
        self,
        principal: Principal,
        tenant: UUID,
        program_id: UUID,
        term: UUID,
        command: CountCommand | None = None,
    ) -> dict[str, object]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            if command is not None:
                self.access._with_university_lock(session, tenant)
            program = require(session, tenant, AcademicProgram, program_id)
            scope = program_scope(session, tenant, program)
            if not self.access._allowed(
                session, tenant, principal.account_id, Permission.CATALOG, scope
            ):
                raise InputError(404, "not_found")
            if command is not None:
                member = self.access._member(session, tenant, principal.account_id)
                if member is None or not any(
                    grant.role == Role.DEPARTMENT_MANAGER.value
                    and grant.department_id == program.department_id
                    for grant in self.access._grants(session, member)
                ):
                    raise InputError(404, "not_found")
            require(session, tenant, Semester, term)
            count, groups = count_state(session, tenant, program_id, term)
            if command is None:
                return count_view(count, groups)
            if (count.revision if count else 0) != command.expected_revision:
                raise InputError(409, "stale_revision")
            if command.reconcile is not None:
                self._reconcile(session, principal, tenant, program_id, term, groups, command)
                _, groups = count_state(session, tenant, program_id, term)
            action = "update" if count else "create"
            if count is None:
                count = ProgramGroupCount(
                    tenant_id=tenant,
                    semester_id=term,
                    program_id=program_id,
                    desired_count=command.desired_count,
                )
                session.add(count)
            else:
                count.desired_count = command.desired_count
                count.revision += 1
            session.flush()
            session.add(
                AcademicChange(
                    tenant_id=tenant,
                    actor_id=principal.account_id,
                    catalog="program_group_counts",
                    record_id=count.id,
                    action=action,
                    record_revision=count.revision,
                    created_at=datetime.now(UTC),
                )
            )
            return count_view(count, groups)

    def _reconcile(
        self,
        session: Session,
        principal: Principal,
        tenant: UUID,
        program: UUID,
        term: UUID,
        groups: list[StudentGroup],
        command: CountCommand,
    ) -> None:
        plan = command.reconcile
        assert plan is not None
        known = {group.id for group in groups}
        removals = {item.id for item in plan.archive}
        if not removals <= known:
            raise InputError(404, "not_found")
        if len(removals) != len(plan.archive) or (
            len(groups) - len(removals) + len(plan.create) != command.desired_count
        ):
            raise InputError(422, "group_reconciliation_count")
        for item in plan.archive:
            self.management._apply(
                session,
                principal,
                tenant,
                Command(
                    catalog="student_groups",
                    action="archive",
                    id=item.id,
                    revision=item.revision,
                ),
            )
        for new_group in plan.create:
            values = new_group.model_dump(mode="json", exclude_none=True)
            self.management._apply(
                session,
                principal,
                tenant,
                Command(
                    catalog="student_groups",
                    action="create",
                    values={**values, "semester_id": str(term), "program_id": str(program)},
                ),
            )
