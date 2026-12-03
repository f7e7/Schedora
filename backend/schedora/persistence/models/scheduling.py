from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Index, Numeric, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from schedora.persistence.models.base import (
    EditableRow,
    RecordedAt,
    TenantRow,
    tenant_fk,
    tenant_key,
)


class RecurrencePattern(EditableRow):
    __tablename__ = "recurrence_patterns"
    __table_args__ = (
        tenant_fk(
            "instructional_calendars", "semester_id", "calendar_id", target=("semester_id", "id")
        ),
        tenant_key("semester_id", "calendar_id", "id"),
        tenant_key("semester_id", "calendar_id", "code"),
        CheckConstraint(
            "kind IN ('every_week','odd_week','even_week','custom','automatic')", name="kind"
        ),
    )

    semester_id: Mapped[UUID]
    calendar_id: Mapped[UUID]
    code: Mapped[str] = mapped_column(String(40))
    kind: Mapped[str] = mapped_column(String(16))


class RecurrenceWeek(EditableRow):
    __tablename__ = "recurrence_weeks"
    __table_args__ = (
        tenant_fk(
            "recurrence_patterns",
            "semester_id",
            "calendar_id",
            "pattern_id",
            target=("semester_id", "calendar_id", "id"),
        ),
        tenant_fk(
            "instructional_weeks",
            "semester_id",
            "calendar_id",
            "week_id",
            target=("semester_id", "calendar_id", "id"),
        ),
        tenant_key("semester_id", "pattern_id", "week_id"),
    )

    semester_id: Mapped[UUID]
    calendar_id: Mapped[UUID]
    pattern_id: Mapped[UUID]
    week_id: Mapped[UUID]


class RecurrenceCandidate(EditableRow):
    __tablename__ = "recurrence_candidates"
    __table_args__ = (
        tenant_fk(
            "recurrence_patterns",
            "semester_id",
            "calendar_id",
            "automatic_pattern_id",
            target=("semester_id", "calendar_id", "id"),
        ),
        tenant_fk(
            "recurrence_patterns",
            "semester_id",
            "calendar_id",
            "candidate_pattern_id",
            target=("semester_id", "calendar_id", "id"),
        ),
        tenant_key("semester_id", "automatic_pattern_id", "candidate_pattern_id"),
        CheckConstraint("automatic_pattern_id <> candidate_pattern_id", name="different_patterns"),
    )

    semester_id: Mapped[UUID]
    calendar_id: Mapped[UUID]
    automatic_pattern_id: Mapped[UUID]
    candidate_pattern_id: Mapped[UUID]


class ComponentRecurrence(EditableRow):
    __tablename__ = "component_recurrences"
    __table_args__ = (
        tenant_fk(
            "session_components", "semester_id", "component_id", target=("semester_id", "id")
        ),
        tenant_fk(
            "recurrence_patterns",
            "semester_id",
            "calendar_id",
            "pattern_id",
            target=("semester_id", "calendar_id", "id"),
        ),
        tenant_key("semester_id", "component_id"),
        tenant_key("semester_id", "calendar_id", "component_id"),
    )

    semester_id: Mapped[UUID]
    calendar_id: Mapped[UUID]
    component_id: Mapped[UUID]
    pattern_id: Mapped[UUID]


class TeachingOccurrence(EditableRow):
    __tablename__ = "teaching_occurrences"
    __table_args__ = (
        tenant_fk(
            "component_recurrences",
            "semester_id",
            "calendar_id",
            "component_id",
            target=("semester_id", "calendar_id", "component_id"),
        ),
        tenant_fk(
            "instructional_days",
            "semester_id",
            "calendar_id",
            "academic_date",
            target=("semester_id", "calendar_id", "academic_date"),
        ),
        tenant_key("semester_id", "id"),
        tenant_key("semester_id", "component_id", "id"),
        tenant_key("semester_id", "component_id", "sequence"),
        CheckConstraint("sequence > 0 AND contact_minutes > 0", name="sequence_and_minutes"),
        Index("ix_teaching_occurrence_date", "tenant_id", "semester_id", "academic_date"),
    )

    semester_id: Mapped[UUID]
    calendar_id: Mapped[UUID]
    component_id: Mapped[UUID]
    academic_date: Mapped[date]
    sequence: Mapped[int]
    contact_minutes: Mapped[int]


class FixedAssignment(EditableRow):
    __tablename__ = "fixed_assignments"
    __table_args__ = (
        tenant_fk(
            "teaching_occurrences", "semester_id", "occurrence_id", target=("semester_id", "id")
        ),
        tenant_fk("spaces", "space_id"),
        tenant_key("semester_id", "occurrence_id"),
    )

    semester_id: Mapped[UUID]
    occurrence_id: Mapped[UUID]
    space_id: Mapped[UUID | None]
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    approved_by: Mapped[UUID]


class InputSnapshot(RecordedAt, TenantRow):
    __tablename__ = "input_snapshots"
    __table_args__ = (
        tenant_fk("semesters", "semester_id"),
        tenant_fk("solver_configurations", "configuration_id"),
        tenant_key("semester_id", "id"),
        tenant_key("semester_id", "id", "configuration_id"),
        tenant_key("semester_id", "schema_version", "digest"),
        CheckConstraint("schema_version > 0 AND digest ~ '^[0-9a-f]{64}$'", name="format"),
        CheckConstraint("jsonb_typeof(payload) = 'object'", name="payload_object"),
    )

    semester_id: Mapped[UUID]
    configuration_id: Mapped[UUID]
    created_by: Mapped[UUID]
    schema_version: Mapped[int]
    digest: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict[str, object]] = mapped_column(JSONB)


class SolverRun(RecordedAt, EditableRow):
    __tablename__ = "solver_runs"
    __table_args__ = (
        tenant_fk(
            "input_snapshots",
            "semester_id",
            "input_snapshot_id",
            "configuration_id",
            target=("semester_id", "id", "configuration_id"),
        ),
        tenant_fk("background_jobs", "background_job_id"),
        tenant_key("background_job_id"),
        tenant_key("semester_id", "id", "input_snapshot_id"),
        CheckConstraint(
            "outcome IS NULL OR outcome IN "
            "('optimal','feasible','infeasible','inconclusive','cancelled','failed')",
            name="outcome",
        ),
        CheckConstraint(
            "(objective_value IS NULL OR objective_value <> 'NaN') AND "
            "(best_bound IS NULL OR best_bound <> 'NaN')",
            name="finite_scores",
        ),
        Index("ix_solver_runs_snapshot", "tenant_id", "semester_id", "input_snapshot_id"),
    )

    semester_id: Mapped[UUID]
    input_snapshot_id: Mapped[UUID]
    configuration_id: Mapped[UUID]
    background_job_id: Mapped[UUID]
    engine_version: Mapped[str] = mapped_column(String(80))
    outcome: Mapped[str | None] = mapped_column(String(16))
    termination_reason: Mapped[str | None] = mapped_column(String(80))
    objective_value: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    best_bound: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))


class ScheduleVersion(RecordedAt, EditableRow):
    __tablename__ = "schedule_versions"
    __table_args__ = (
        tenant_fk(
            "input_snapshots", "semester_id", "input_snapshot_id", target=("semester_id", "id")
        ),
        tenant_fk(
            "solver_runs",
            "semester_id",
            "solver_run_id",
            "input_snapshot_id",
            target=("semester_id", "id", "input_snapshot_id"),
        ),
        tenant_fk("schedule_versions", "semester_id", "parent_id", target=("semester_id", "id")),
        tenant_key("semester_id", "id"),
        tenant_key("semester_id", "revision"),
        tenant_key("semester_id", "id", "input_snapshot_id"),
        CheckConstraint("revision > 0 AND (parent_id IS NULL OR parent_id <> id)", name="revision"),
        CheckConstraint("kind IN ('complete','partial','scenario')", name="kind"),
    )

    semester_id: Mapped[UUID]
    input_snapshot_id: Mapped[UUID]
    solver_run_id: Mapped[UUID | None]
    parent_id: Mapped[UUID | None]
    revision: Mapped[int]
    kind: Mapped[str] = mapped_column(String(12))
    created_by: Mapped[UUID]
    sealed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ScheduleAssignment(EditableRow):
    __tablename__ = "schedule_assignments"
    __table_args__ = (
        tenant_fk(
            "schedule_versions", "semester_id", "schedule_version_id", target=("semester_id", "id")
        ),
        tenant_fk(
            "teaching_occurrences",
            "semester_id",
            "component_id",
            "occurrence_id",
            target=("semester_id", "component_id", "id"),
        ),
        tenant_fk("spaces", "space_id"),
        tenant_key("semester_id", "schedule_version_id", "occurrence_id"),
        tenant_key("semester_id", "schedule_version_id", "component_id", "id"),
        tenant_key("semester_id", "occurrence_id", "id"),
        CheckConstraint("starts_at < ends_at", name="interval"),
        Index("ix_schedule_assignments_space", "tenant_id", "semester_id", "space_id", "starts_at"),
    )

    semester_id: Mapped[UUID]
    schedule_version_id: Mapped[UUID]
    component_id: Mapped[UUID]
    occurrence_id: Mapped[UUID]
    space_id: Mapped[UUID | None]
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AssignmentInstructor(EditableRow):
    __tablename__ = "assignment_instructors"
    __table_args__ = (
        tenant_fk(
            "schedule_assignments",
            "semester_id",
            "schedule_version_id",
            "component_id",
            "assignment_id",
            target=("semester_id", "schedule_version_id", "component_id", "id"),
        ),
        tenant_fk(
            "component_instructors",
            "semester_id",
            "component_id",
            "professor_id",
            target=("semester_id", "component_id", "professor_id"),
        ),
        tenant_key("semester_id", "assignment_id", "professor_id"),
    )

    semester_id: Mapped[UUID]
    schedule_version_id: Mapped[UUID]
    component_id: Mapped[UUID]
    assignment_id: Mapped[UUID]
    professor_id: Mapped[UUID]


class AssignmentResource(EditableRow):
    __tablename__ = "assignment_resources"
    __table_args__ = (
        tenant_fk(
            "schedule_assignments",
            "semester_id",
            "schedule_version_id",
            "component_id",
            "assignment_id",
            target=("semester_id", "schedule_version_id", "component_id", "id"),
        ),
        tenant_fk("shared_resources", "resource_id"),
        UniqueConstraint("tenant_id", "semester_id", "assignment_id", "resource_id"),
        CheckConstraint("quantity > 0", name="quantity"),
    )

    semester_id: Mapped[UUID]
    schedule_version_id: Mapped[UUID]
    component_id: Mapped[UUID]
    assignment_id: Mapped[UUID]
    resource_id: Mapped[UUID]
    quantity: Mapped[int]


class AssignmentLock(EditableRow):
    __tablename__ = "assignment_locks"
    __table_args__ = (
        tenant_fk(
            "schedule_assignments",
            "semester_id",
            "occurrence_id",
            "assignment_id",
            target=("semester_id", "occurrence_id", "id"),
        ),
        tenant_key("semester_id", "occurrence_id", "field"),
        CheckConstraint("field IN ('time','space','instructors','resources')", name="field"),
    )

    semester_id: Mapped[UUID]
    occurrence_id: Mapped[UUID]
    assignment_id: Mapped[UUID]
    field: Mapped[str] = mapped_column(String(16))
    locked_by: Mapped[UUID]
