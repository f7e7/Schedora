import hashlib
import json
from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi.encoders import jsonable_encoder
from sqlalchemy import Select, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError
from sqlalchemy.sql.elements import ColumnElement

from schedora.academics import catalog as c
from schedora.academics import teaching as t
from schedora.academics.base import TenantRecord, VersionedRecord
from schedora.academics.calendar import (
    AcademicCalendar,
    AcademicWeek,
    CalendarDay,
    RecurringSession,
    SessionException,
    TeachingOccurrence,
)
from schedora.academics.management_models import AcademicChange, BulkPreview
from schedora.academics.repository import AcademicRecordNotFound, AcademicRepository
from schedora.academics.service import AcademicService
from schedora.academics.validation import (
    CATALOGS,
    Command,
    InputError,
    fields_for,
    model_for,
    normalized_values,
    table_for,
)
from schedora.database import Base
from schedora.identity.access import Access
from schedora.identity.auth import Principal
from schedora.identity.policy import Permission, Role, Scope

MAX_BATCH = 100
SCOPED_CATALOGS = {
    "student_groups",
    "student_subgroups",
    "teaching_assignments",
}


class AcademicManagement:
    def __init__(self, access: Access) -> None:
        self.access = access
        self.db = access.db

    def catalogs(self, principal: Principal, tenant: UUID) -> list[dict[str, object]]:
        with self.db.tenant_transaction(tenant) as session:
            access = self._departments(session, principal, tenant)
            items = [
                {
                    "key": key,
                    "title": title,
                    "fields": fields_for(model),
                    "read_only": key == "universities" and not principal.platform_admin,
                }
                for key, (model, title) in CATALOGS.items()
                if access is None
                or (
                    (access and key in SCOPED_CATALOGS)
                    or (principal.platform_admin and key == "universities")
                )
            ]
            if not items:
                raise InputError(404, "not_found")
            return items

    def records(
        self,
        principal: Principal,
        tenant: UUID,
        key: str,
        offset: int,
        limit: int,
        record_id: UUID | None = None,
    ) -> list[dict[str, object]]:
        model = model_for(key)
        with self.db.tenant_transaction(tenant) as session:
            departments = self._departments(session, principal, tenant)
            clauses = [model.archived_at.is_(None), self._tenant_filter(model, tenant)]
            if record_id is not None:
                clauses.append(model.id == record_id)
            if departments is not None and not (key == "universities" and principal.platform_admin):
                if not departments or key not in SCOPED_CATALOGS:
                    raise InputError(404, "not_found")
                clauses.append(self._within_departments(key, tenant, departments))
            found = session.scalars(
                select(model).where(*clauses).order_by(model.id).offset(offset).limit(limit)
            )
            results = [self._show(row) for row in found]
            if record_id is not None and not results:
                raise InputError(404, "not_found")
            return results

    def write(self, principal: Principal, tenant: UUID, command: Command) -> dict[str, object]:
        if command.catalog == "universities" and command.action == "create":
            model = model_for(command.catalog)
            values = normalized_values(model, command.values, create=True)
            try:
                institution = self.access.provision(principal, values["code"], values["name"])
            except IntegrityError as error:
                raise self._constraint(error) from None
            return {"id": institution, "revision": 1, **values}
        try:
            with self.db.tenant_transaction(tenant) as session:
                self.access._mode(tenant)
                self.access._with_university_lock(session, tenant)
                return self._apply(session, principal, tenant, command)
        except IntegrityError as error:
            raise self._constraint(error) from None
        except StaleDataError:
            raise InputError(409, "stale_revision") from None

    def preview(
        self, principal: Principal, tenant: UUID, commands: list[Command]
    ) -> dict[str, object]:
        self._batch_size(commands)
        return self.preview_rows(principal, tenant, list(enumerate(commands, start=1)), [])

    def preview_rows(
        self,
        principal: Principal,
        tenant: UUID,
        rows: list[tuple[int, Command]],
        parsing_issues: list[dict[str, object]],
    ) -> dict[str, object]:
        if not rows and not parsing_issues:
            raise InputError(422, "invalid_batch_size")
        if len(rows) + len(parsing_issues) > MAX_BATCH:
            raise InputError(422, "invalid_batch_size")
        commands = [command for _, command in rows]
        self.access._mode(tenant)
        with self.db.tenant_transaction(tenant) as session:
            self.access._with_university_lock(session, tenant)
            departments = self._departments(session, principal, tenant)
            if departments == [] and not principal.platform_admin:
                raise InputError(404, "not_found")
            issues = list(parsing_issues)
            trial = session.begin_nested()
            try:
                for index, command in rows:
                    try:
                        with session.begin_nested():
                            self._apply_bulk(session, principal, tenant, command)
                    except (InputError, IntegrityError, StaleDataError) as error:
                        issues.append(self._row_issue(index, error))
            finally:
                trial.rollback()
            if issues:
                return {"status": "invalid", "applied": 0, "issues": issues}
            ticket = BulkPreview(
                tenant_id=tenant,
                actor_id=principal.account_id,
                digest=self._digest(commands),
                expires_at=datetime.now(UTC) + timedelta(minutes=15),
            )
            session.add(ticket)
            session.flush()
            return {
                "status": "ready",
                "applied": 0,
                "count": len(commands),
                "preview_id": ticket.id,
            }

    def can_export(self, principal: Principal, tenant: UUID) -> bool:
        self.access._mode(tenant)
        with self.db.tenant_transaction(tenant) as session:
            return self.access._allowed(
                session, tenant, principal.account_id, Permission.EXPORT, Scope()
            )

    def export_records(
        self,
        principal: Principal,
        tenant: UUID,
        key: str,
        filters: dict[str, object],
        limit: int,
    ) -> list[dict[str, object]]:
        model = model_for(key)
        self.access._mode(tenant)
        with self.db.tenant_transaction(tenant) as session:
            if not self.access._allowed(
                session, tenant, principal.account_id, Permission.EXPORT, Scope()
            ):
                raise InputError(404, "not_found")
            columns = table_for(model).c
            values = normalized_values(model, filters, create=False)
            conditions = [columns[name] == value for name, value in values.items()]
            records = session.scalars(
                select(model)
                .where(model.archived_at.is_(None), self._tenant_filter(model, tenant), *conditions)
                .order_by(model.id)
                .limit(limit + 1)
            ).all()
            if len(records) > limit:
                raise InputError(422, "export_too_large")
            return [self._show(row) for row in records]

    def confirm(
        self, principal: Principal, tenant: UUID, preview_id: UUID, commands: list[Command]
    ) -> dict[str, object]:
        self._batch_size(commands)
        self.access._mode(tenant)
        index = 0
        try:
            with self.db.tenant_transaction(tenant) as session:
                self.access._with_university_lock(session, tenant)
                preview = session.scalar(
                    select(BulkPreview)
                    .where(
                        BulkPreview.tenant_id == tenant,
                        BulkPreview.id == preview_id,
                        BulkPreview.actor_id == principal.account_id,
                    )
                    .with_for_update()
                )
                if preview is None:
                    raise InputError(404, "not_found")
                now = datetime.now(UTC)
                if preview.consumed_at is not None:
                    raise InputError(409, "preview_consumed")
                if preview.expires_at <= now or preview.digest != self._digest(commands):
                    raise InputError(409, "preview_changed")
                for row_index, command in enumerate(commands, start=1):
                    index = row_index
                    self._apply_bulk(session, principal, tenant, command)
                preview.consumed_at = now
            return {"status": "committed", "applied": len(commands)}
        except (InputError, IntegrityError, StaleDataError) as error:
            if not index:
                raise
            return {
                "status": "rolled_back",
                "applied": 0,
                "issues": [self._row_issue(index, error)],
            }

    def history(self, principal: Principal, tenant: UUID) -> list[dict[str, object]]:
        with self.db.tenant_transaction(tenant) as session:
            if self._departments(session, principal, tenant) is not None:
                raise InputError(404, "not_found")
            rows = session.scalars(
                select(AcademicChange)
                .where(AcademicChange.tenant_id == tenant)
                .order_by(AcademicChange.created_at.desc(), AcademicChange.id)
                .limit(100)
            )
            return [
                {
                    "id": row.id,
                    "actor_id": row.actor_id,
                    "catalog": row.catalog,
                    "action": row.action,
                    "record_id": row.record_id,
                    "revision": row.record_revision,
                    "created_at": row.created_at,
                }
                for row in rows
            ]

    def _apply_bulk(
        self, session: Session, principal: Principal, tenant: UUID, command: Command
    ) -> dict[str, object]:
        if command.catalog == "universities":
            raise InputError(422, "university_requires_single_operation")
        return self._apply(session, principal, tenant, command)

    def _apply(
        self,
        session: Session,
        principal: Principal,
        tenant: UUID,
        command: Command,
        *,
        delegated_department: UUID | None = None,
    ) -> dict[str, object]:
        model = model_for(command.catalog)
        departments = self._departments(session, principal, tenant)
        if delegated_department is not None:
            if departments is not None and delegated_department not in departments:
                raise InputError(404, "not_found")
            departments = [delegated_department]
        scoped = departments is not None
        if model is c.University:
            if not principal.platform_admin:
                raise InputError(403, "forbidden")
            scoped = False
        elif scoped and (command.catalog not in SCOPED_CATALOGS or not departments):
            raise InputError(404, "not_found")

        create = command.action == "create"
        values = normalized_values(model, command.values, create=create)
        record = None
        previous_professor: UUID | None = None
        if not create:
            filters = [
                model.id == command.id,
                model.archived_at.is_(None),
                self._tenant_filter(model, tenant),
            ]
            if scoped and departments:
                filters.append(self._within_departments(command.catalog, tenant, departments))
            record = session.scalar(select(model).where(*filters).with_for_update())
            if record is None:
                raise InputError(404, "not_found")
            if record.revision != command.revision:
                raise InputError(409, "stale_revision")
            if isinstance(record, (c.ProfessorQualification, c.ProfessorEmployment)):
                previous_professor = record.professor_id
        if command.action == "archive":
            assert record is not None
            self._protect_curriculum(session, tenant, record)
            self._ensure_no_dependents(session, record, tenant)
            record.archived_at = datetime.now(UTC)
        else:
            if record is None:
                record = model(id=uuid4(), **values)
                if isinstance(record, TenantRecord):
                    record.tenant_id = tenant
                session.add(record)
            else:
                self._protect_curriculum(session, tenant, record)
                for key, value in values.items():
                    if key == "semester_id" and value != getattr(record, key):
                        raise InputError(422, "immutable_field", key)
                    if isinstance(record, AcademicCalendar) and key in {"campus_id", "timezone"}:
                        if value != getattr(record, key):
                            with session.no_autoflush:
                                dated = session.scalar(
                                    select(TeachingOccurrence.id)
                                    .where(
                                        TeachingOccurrence.tenant_id == tenant,
                                        TeachingOccurrence.calendar_id == record.id,
                                    )
                                    .limit(1)
                                )
                            if dated is not None:
                                raise InputError(409, "calendar_has_occurrences", key)
                    if (
                        isinstance(record, t.TeachingAssignment)
                        and key in {"component_id", "professor_id", "employment_id"}
                        and value != getattr(record, key)
                    ):
                        with session.no_autoflush:
                            allocation = session.scalar(
                                select(t.WorkloadAllocation.id)
                                .where(
                                    t.WorkloadAllocation.tenant_id == tenant,
                                    t.WorkloadAllocation.assignment_id == record.id,
                                    t.WorkloadAllocation.archived_at.is_(None),
                                )
                                .limit(1)
                            )
                        if allocation is not None:
                            raise InputError(409, "active_dependents", key)
                    if (
                        isinstance(record, c.AdmissionCohort)
                        and key in {"program_id", "curriculum_version_id", "entry_year_id"}
                        and value != getattr(record, key)
                    ):
                        raise InputError(422, "immutable_field", key)
                    setattr(record, key, value)
            # Validate proposed references before flushing the target row.
            with session.no_autoflush:
                if scoped and departments:
                    field_name, allowed = self._department_targets(
                        command.catalog, tenant, departments
                    )
                    target = allowed.selected_columns[0]
                    if session.scalar(allowed.where(target == getattr(record, field_name))) is None:
                        raise InputError(404, "not_found")
                self._references(session, record)
                self._rules(session, tenant, record, creating=create)
        session.flush()
        self._check_assignment_impact(session, tenant, record, previous_professor)
        session.add(
            AcademicChange(
                tenant_id=tenant,
                actor_id=principal.account_id,
                catalog=command.catalog,
                record_id=record.id,
                action=command.action,
                record_revision=record.revision,
                created_at=datetime.now(UTC),
            )
        )
        session.flush()
        return self._show(record)

    def _departments(
        self, session: Session, principal: Principal, tenant: UUID
    ) -> list[UUID] | None:
        self.access._mode(tenant)
        member = self.access._member(session, tenant, principal.account_id)
        grants = self.access._grants(session, member) if member is not None else []
        if any(grant.role == Role.UNIVERSITY_ADMIN.value for grant in grants):
            return None
        return [
            grant.department_id
            for grant in grants
            if grant.role == Role.DEPARTMENT_MANAGER.value and grant.department_id is not None
        ]

    @classmethod
    def _within_departments(
        cls,
        key: str,
        tenant: UUID,
        departments: list[UUID],
    ) -> ColumnElement[bool]:
        field, allowed = cls._department_targets(key, tenant, departments)
        return table_for(model_for(key)).c[field].in_(allowed)

    @staticmethod
    def _department_targets(
        key: str,
        tenant: UUID,
        departments: list[UUID],
    ) -> tuple[str, Select[UUID]]:
        if key == "teaching_assignments":
            components = (
                select(t.SessionComponent.id)
                .join(t.Section, t.Section.id == t.SessionComponent.section_id)
                .join(t.Offering, t.Offering.id == t.Section.offering_id)
                .where(
                    t.Offering.tenant_id == tenant,
                    t.Offering.department_id.in_(departments),
                )
            )
            return "component_id", components
        programs = select(c.AcademicProgram.id).where(
            c.AcademicProgram.tenant_id == tenant,
            c.AcademicProgram.department_id.in_(departments),
        )
        if key == "student_groups":
            return "program_id", programs
        groups = select(t.StudentGroup.id).where(
            t.StudentGroup.tenant_id == tenant, t.StudentGroup.program_id.in_(programs)
        )
        return "student_group_id", groups

    @staticmethod
    def _tenant_filter(model: type[VersionedRecord], tenant: UUID) -> ColumnElement[bool]:
        return model.tenant_id == tenant if issubclass(model, TenantRecord) else model.id == tenant

    @staticmethod
    def _references(session: Session, record: VersionedRecord) -> None:
        for constraint in table_for(type(record)).foreign_key_constraints:
            target = constraint.referred_table
            matches = [
                (element, getattr(record, element.parent.key)) for element in constraint.elements
            ]
            if any(value is None for _, value in matches):
                continue
            clauses = [element.column == value for element, value in matches]
            if "archived_at" in target.c:
                clauses.append(target.c.archived_at.is_(None))
            if session.scalar(select(target.c.id).where(*clauses).limit(1)) is None:
                raise InputError(422, "invalid_reference", matches[-1][0].parent.key)

    @staticmethod
    def _ensure_no_dependents(session: Session, record: VersionedRecord, tenant: UUID) -> None:
        if isinstance(record, c.University):
            return  # Institutional archive disables the entire scope and retains its history.
        table = table_for(type(record))
        for child in Base.metadata.tables.values():
            if "archived_at" not in child.c or "tenant_id" not in child.c:
                continue
            for constraint in child.foreign_key_constraints:
                if constraint.referred_table is not table:
                    continue
                conditions = [
                    element.parent == getattr(record, element.column.key)
                    for element in constraint.elements
                ]
                if isinstance(record, RecurringSession) and child.name == "teaching_occurrences":
                    conditions.append(child.c.source_date.is_(None))
                if (
                    session.scalar(
                        select(child.c.id)
                        .where(
                            child.c.tenant_id == tenant, child.c.archived_at.is_(None), *conditions
                        )
                        .limit(1)
                    )
                    is not None
                ):
                    raise InputError(409, "active_dependents")

    @staticmethod
    def _protect_curriculum(session: Session, tenant: UUID, record: VersionedRecord) -> None:
        if isinstance(record, (c.CurriculumVersion, c.CurriculumCourse, c.CourseRelationship)):
            version = (
                record.id
                if isinstance(record, c.CurriculumVersion)
                else record.curriculum_version_id
            )
            if version is not None and (
                session.scalar(
                    select(c.AdmissionCohort.id)
                    .where(
                        c.AdmissionCohort.tenant_id == tenant,
                        c.AdmissionCohort.curriculum_version_id == version,
                    )
                    .limit(1)
                )
                is not None
            ):
                raise InputError(409, "pinned_curriculum")

    def _rules(
        self, session: Session, tenant: UUID, record: VersionedRecord, *, creating: bool
    ) -> None:
        if isinstance(record, (c.Campus, AcademicCalendar)):
            try:
                ZoneInfo(record.timezone)
            except (ZoneInfoNotFoundError, ValueError):
                raise InputError(422, "invalid_timezone", "timezone") from None
        if isinstance(record, CalendarDay) and record.kind == "derived":
            raise InputError(422, "reserved_calendar_day_kind", "kind")
        if isinstance(record, (AcademicWeek, CalendarDay, RecurringSession, SessionException)):
            term = session.get(c.Semester, record.semester_id)
            if term is None:
                raise InputError(422, "invalid_reference", "semester_id")
            dates: tuple[object, ...]
            if isinstance(record, AcademicWeek):
                dates = (record.starts_on, record.ends_on)
                if (record.ends_on - record.starts_on).days > 6:
                    raise InputError(422, "invalid_teaching_week", "ends_on")
            elif isinstance(record, CalendarDay):
                dates = (record.academic_date,)
            elif isinstance(record, RecurringSession):
                dates = (record.specific_date,)
            else:
                dates = (record.source_date, record.replacement_date)
            if any(
                isinstance(day, date) and not term.starts_on <= day <= term.ends_on for day in dates
            ):
                raise InputError(422, "calendar_date_outside_term")
        if isinstance(record, (c.CurriculumCourse, c.CourseRelationship)):
            self._protect_curriculum(session, tenant, record)
        if isinstance(record, c.CourseRelationship):
            if record.course_id == record.related_course_id:
                raise InputError(422, "self_course_relationship", "related_course_id")
            if (
                record.curriculum_version_id is not None
                and session.scalar(
                    select(c.CurriculumCourse.id).where(
                        c.CurriculumCourse.tenant_id == tenant,
                        c.CurriculumCourse.curriculum_version_id == record.curriculum_version_id,
                        c.CurriculumCourse.course_id == record.course_id,
                        c.CurriculumCourse.archived_at.is_(None),
                    )
                )
                is None
            ):
                raise InputError(422, "relationship_course_outside_curriculum", "course_id")
        if isinstance(record, c.AdmissionCohort):
            version = session.get(c.CurriculumVersion, record.curriculum_version_id)
            entry = session.get(c.AcademicYear, record.entry_year_id)
            if version is None or entry is None or version.effective_on > entry.ends_on:
                raise InputError(422, "curriculum_after_entry_year", "curriculum_version_id")
        if isinstance(record, c.Semester):
            year = session.get(c.AcademicYear, record.academic_year_id)
            if (
                year is None
                or not year.starts_on <= record.starts_on <= record.ends_on <= year.ends_on
            ):
                raise InputError(422, "semester_outside_year", "starts_on")
            outside_term = session.scalar(
                select(TeachingOccurrence.id)
                .where(
                    TeachingOccurrence.tenant_id == tenant,
                    TeachingOccurrence.semester_id == record.id,
                    (TeachingOccurrence.academic_date < record.starts_on)
                    | (TeachingOccurrence.academic_date > record.ends_on),
                )
                .limit(1)
            )
            if outside_term is not None:
                raise InputError(422, "occurrence_outside_term", "starts_on")
        if isinstance(record, c.AcademicYear) and not creating:
            outside = session.scalar(
                select(c.Semester.id)
                .where(
                    c.Semester.tenant_id == tenant,
                    c.Semester.academic_year_id == record.id,
                    (c.Semester.starts_on < record.starts_on)
                    | (c.Semester.ends_on > record.ends_on),
                )
                .limit(1)
            )
            if outside is not None:
                raise InputError(422, "semester_outside_year", "starts_on")

    @staticmethod
    def _check_assignment_impact(
        session: Session, tenant: UUID, record: VersionedRecord, previous_professor: UUID | None
    ) -> None:
        clause: ColumnElement[bool]
        if isinstance(record, t.TeachingAssignment):
            clause = t.TeachingAssignment.id == record.id
        elif isinstance(record, (c.ProfessorQualification, c.ProfessorEmployment)):
            professors = {record.professor_id, previous_professor or record.professor_id}
            clause = t.TeachingAssignment.professor_id.in_(professors)
        elif isinstance(record, t.SessionComponent):
            clause = t.TeachingAssignment.component_id == record.id
        elif isinstance(record, t.Section):
            clause = t.SessionComponent.section_id == record.id
        elif isinstance(record, t.Offering):
            clause = t.Section.offering_id == record.id
        elif isinstance(record, c.Semester):
            clause = t.TeachingAssignment.semester_id == record.id
        else:
            return
        repo = AcademicRepository(session, tenant)
        assignments = session.scalars(
            select(t.TeachingAssignment)
            .join(t.SessionComponent, t.SessionComponent.id == t.TeachingAssignment.component_id)
            .join(t.Section, t.Section.id == t.SessionComponent.section_id)
            .where(
                t.TeachingAssignment.tenant_id == tenant,
                t.TeachingAssignment.archived_at.is_(None),
                clause,
            )
        ).all()
        for assignment in assignments:
            try:
                AcademicService.validate_assignment(
                    repo, assignment.component_id, assignment.professor_id, assignment.employment_id
                )
            except (ValueError, AcademicRecordNotFound):
                raise InputError(422, "unqualified_assignment") from None

    @staticmethod
    def _show(record: VersionedRecord) -> dict[str, object]:
        return {key: getattr(record, key) for key in ("id", "revision", *fields_for(type(record)))}

    @staticmethod
    def _constraint(error: IntegrityError) -> InputError:
        sqlstate = getattr(error.orig, "sqlstate", None)
        if sqlstate == "23505":
            return InputError(409, "duplicate_record")
        if sqlstate == "23503":
            return InputError(422, "invalid_reference")
        if sqlstate == "23514":
            return InputError(422, "constraint_violation")
        raise error

    @classmethod
    def _row_issue(
        cls, index: int, error: InputError | IntegrityError | StaleDataError
    ) -> dict[str, object]:
        if isinstance(error, IntegrityError):
            error = cls._constraint(error)
        if isinstance(error, StaleDataError):
            error = InputError(409, "stale_revision")
        return {"row": index, "code": error.code, "field": error.field}

    @staticmethod
    def _batch_size(commands: list[Command]) -> None:
        if not 1 <= len(commands) <= MAX_BATCH:
            raise InputError(422, "invalid_batch_size")

    @staticmethod
    def _digest(commands: list[Command]) -> str:
        canonical = json.dumps(jsonable_encoder(commands), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).hexdigest()
