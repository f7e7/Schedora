import hashlib
import json
from datetime import UTC, date, datetime, time
from decimal import Decimal
from typing import cast
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from schedora.application.jobs import TenantContext
from schedora.domains.academic.rules import AcademicConflict, AcademicError
from schedora.persistence.academic_repository import AcademicRepository
from schedora.persistence.database import Base, Database
from schedora.persistence.models.academic import Semester
from schedora.persistence.models.evidence import AuditEvent
from schedora.persistence.models.policies import SolverConfiguration
from schedora.persistence.models.scheduling import AssignmentLock, InputSnapshot

SNAPSHOT_SCHEMA_VERSION = 1

# Only referenced solver configuration and locked assignments are brought in from these tables.
CATALOG_INPUTS = (
    "universities",
    "campuses",
    "faculties",
    "departments",
    "degree_levels",
    "academic_programs",
    "curricula",
    "curriculum_courses",
    "elective_groups",
    "academic_years",
    "entry_cohorts",
    "students",
    "courses",
    "course_requirements",
    "course_equivalencies",
    "professors",
    "employment_types",
    "professor_employments",
    "professor_qualifications",
    "workload_policies",
    "campus_locations",
    "spaces",
    "equipment_types",
    "space_equipment",
    "accessibility_features",
    "space_accessibility",
    "shared_resources",
    "resource_departments",
    "institutional_policies",
    "policy_versions",
    "scheduling_constraints",
    "constraint_parameters",
)
SEMESTER_INPUTS = (
    "instructional_calendars",
    "instructional_weeks",
    "instructional_days",
    "student_groups",
    "student_subgroups",
    "group_members",
    "subgroup_members",
    "offerings",
    "offering_departments",
    "offering_cross_lists",
    "sections",
    "session_components",
    "section_enrollments",
    "component_audiences",
    "space_availability",
    "resource_availability",
    "component_resources",
    "component_equipment",
    "component_accessibility",
    "teaching_preferences",
    "professor_availability",
    "external_commitments",
    "component_instructors",
    "teaching_credit_allocations",
    "recurrence_patterns",
    "recurrence_weeks",
    "recurrence_candidates",
    "component_recurrences",
    "teaching_occurrences",
    "fixed_assignments",
    "assignment_locks",
)
EXCLUDE_FIELDS = {
    "students": {"student_number"},
    "professors": {"display_name", "employee_code"},
    "policy_versions": {"provenance"},
}


def canonical_value(value: object) -> str | int | bool | None:
    if value is None or isinstance(value, (str, int, bool)):
        return value
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat()
    if isinstance(value, (date, time)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, UUID):
        return str(value)
    raise TypeError(f"unsupported snapshot value {type(value).__name__}")


def snapshot_digest(payload: dict[str, object]) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode()).hexdigest()


class SnapshotService:
    def __init__(self, database: Database) -> None:
        self.database = database

    def capture(self, tenant: TenantContext, semester_id: UUID, configuration_id: UUID) -> UUID:
        # A concurrent identical insert can force PostgreSQL to restart a repeatable-read capture.
        for attempt in range(3):
            try:
                return self._capture(tenant, semester_id, configuration_id)
            except DBAPIError as error:
                if getattr(error.orig, "sqlstate", None) != "40001":
                    raise
                if attempt == 2:
                    raise AcademicConflict(
                        "concurrent snapshot capture, retry the operation"
                    ) from error
        raise AssertionError("unreachable capture retry")

    def get(self, tenant: TenantContext, snapshot_id: UUID) -> InputSnapshot:
        with self.database.tenant_transaction(tenant.tenant_id) as session:
            repo = AcademicRepository(session, tenant.tenant_id)
            row = repo.require(InputSnapshot, snapshot_id)
            if snapshot_digest(row.payload) != row.digest:
                raise AcademicError("snapshot payload does not match its stored digest")
            return row

    def _capture(self, tenant: TenantContext, semester_id: UUID, configuration_id: UUID) -> UUID:
        tenant_id = tenant.tenant_id
        with self.database.tenant_transaction(tenant_id, repeatable_read=True) as session:
            repo = AcademicRepository(session, tenant_id)
            repo.university()
            repo.require(Semester, semester_id)
            configuration = repo.require(SolverConfiguration, configuration_id)
            rows = self._inputs(session, tenant_id, semester_id, configuration)
            payload: dict[str, object] = {
                "schema_version": SNAPSHOT_SCHEMA_VERSION,
                "tenant_id": str(tenant_id),
                "semester_id": str(semester_id),
                "configuration_id": str(configuration_id),
                "tables": rows,
            }
            digest = snapshot_digest(payload)
            snapshot_id = session.scalar(
                insert(InputSnapshot)
                .values(
                    tenant_id=tenant_id,
                    semester_id=semester_id,
                    configuration_id=configuration_id,
                    schema_version=SNAPSHOT_SCHEMA_VERSION,
                    created_by=tenant.actor_id,
                    digest=digest,
                    payload=payload,
                )
                .on_conflict_do_nothing(
                    index_elements=["tenant_id", "semester_id", "schema_version", "digest"]
                )
                .returning(InputSnapshot.id)
            )
            if snapshot_id is None:
                return session.scalars(
                    select(InputSnapshot.id).where(
                        InputSnapshot.tenant_id == tenant_id,
                        InputSnapshot.semester_id == semester_id,
                        InputSnapshot.schema_version == SNAPSHOT_SCHEMA_VERSION,
                        InputSnapshot.digest == digest,
                    )
                ).one()
            repo.add(
                AuditEvent(
                    tenant_id=tenant_id,
                    semester_id=semester_id,
                    input_snapshot_id=snapshot_id,
                    actor_id=tenant.actor_id,
                    action="snapshot.captured",
                    details={"digest": digest},
                )
            )
            return cast(UUID, snapshot_id)

    @staticmethod
    def _inputs(
        session: Session, tenant_id: UUID, semester_id: UUID, configuration: SolverConfiguration
    ) -> dict[str, list[dict[str, str | int | bool | None]]]:
        # A lock pins values from a source assignment, not just its reference.
        locked_assignments = select(AssignmentLock.assignment_id).where(
            AssignmentLock.tenant_id == tenant_id,
            AssignmentLock.semester_id == semester_id,
            AssignmentLock.archived_at.is_(None),
        )
        result: dict[str, list[dict[str, str | int | bool | None]]] = {}
        tables = Base.metadata.tables
        scope = {
            "semesters": tables["semesters"].c.id == semester_id,
            "solver_configurations": tables["solver_configurations"].c.id == configuration.id,
            "optimization_profiles": tables["optimization_profiles"].c.id
            == configuration.profile_id,
            "optimization_objectives": (
                tables["optimization_objectives"].c.profile_id == configuration.profile_id
            ),
            "schedule_assignments": tables["schedule_assignments"].c.id.in_(locked_assignments),
            "assignment_instructors": (
                tables["assignment_instructors"].c.assignment_id.in_(locked_assignments)
            ),
            "assignment_resources": (
                tables["assignment_resources"].c.assignment_id.in_(locked_assignments)
            ),
        }
        for name in (*CATALOG_INPUTS, *SEMESTER_INPUTS, *scope):
            table = tables[name]
            tenant_column = table.c.id if name == "universities" else table.c.tenant_id
            query = select(table).where(tenant_column == tenant_id)
            if name in SEMESTER_INPUTS:
                query = query.where(table.c.semester_id == semester_id)
            if name in scope:
                query = query.where(scope[name])
            excluded = EXCLUDE_FIELDS.get(name, set())
            result[name] = [
                {key: canonical_value(value) for key, value in row.items() if key not in excluded}
                for row in session.execute(query.order_by(table.c.id)).mappings()
            ]
        return result
