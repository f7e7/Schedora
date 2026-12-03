from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Index, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from schedora.persistence.models.base import RecordedAt, TenantRow, tenant_fk, tenant_key


class ConflictReport(RecordedAt, TenantRow):
    __tablename__ = "conflict_reports"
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
        tenant_key("semester_id", "id"),
        CheckConstraint(
            "outcome IN ('proven_conflict','inconclusive','invalid_data')", name="outcome"
        ),
        Index("ix_conflict_reports_input", "tenant_id", "semester_id", "input_snapshot_id"),
    )

    semester_id: Mapped[UUID]
    input_snapshot_id: Mapped[UUID]
    solver_run_id: Mapped[UUID | None]
    outcome: Mapped[str] = mapped_column(String(20))
    diagnostic_version: Mapped[str] = mapped_column(String(80))
    explanation: Mapped[str] = mapped_column(Text)


class ConflictEvidence(TenantRow):
    __tablename__ = "conflict_evidence"
    __table_args__ = (
        tenant_fk("conflict_reports", "semester_id", "report_id", target=("semester_id", "id")),
        tenant_fk(
            "teaching_occurrences", "semester_id", "occurrence_id", target=("semester_id", "id")
        ),
        tenant_fk("scheduling_constraints", "constraint_id"),
        tenant_fk("professors", "professor_id"),
        tenant_fk("spaces", "space_id"),
        tenant_key("semester_id", "report_id", "sequence"),
        CheckConstraint("sequence > 0", name="sequence"),
    )

    semester_id: Mapped[UUID]
    report_id: Mapped[UUID]
    occurrence_id: Mapped[UUID | None]
    constraint_id: Mapped[UUID | None]
    professor_id: Mapped[UUID | None]
    space_id: Mapped[UUID | None]
    sequence: Mapped[int]
    evidence_code: Mapped[str] = mapped_column(String(80))
    explanation: Mapped[str] = mapped_column(Text)


class ValidationReport(RecordedAt, TenantRow):
    __tablename__ = "validation_reports"
    __table_args__ = (
        tenant_fk(
            "schedule_versions", "semester_id", "schedule_version_id", target=("semester_id", "id")
        ),
        tenant_key("semester_id", "id"),
        tenant_key("semester_id", "schedule_version_id", "id", "passed"),
        CheckConstraint(
            "violation_count >= 0 AND (NOT passed OR violation_count = 0)", name="violations"
        ),
        Index("ix_validation_reports_schedule", "tenant_id", "semester_id", "schedule_version_id"),
    )

    semester_id: Mapped[UUID]
    schedule_version_id: Mapped[UUID]
    validator_version: Mapped[str] = mapped_column(String(80))
    passed: Mapped[bool]
    violation_count: Mapped[int]


class ValidationFinding(TenantRow):
    __tablename__ = "validation_findings"
    __table_args__ = (
        tenant_fk("validation_reports", "semester_id", "report_id", target=("semester_id", "id")),
        tenant_fk(
            "teaching_occurrences", "semester_id", "occurrence_id", target=("semester_id", "id")
        ),
        tenant_key("semester_id", "report_id", "sequence"),
        CheckConstraint("sequence > 0 AND severity IN ('error','warning')", name="severity"),
    )

    semester_id: Mapped[UUID]
    report_id: Mapped[UUID]
    occurrence_id: Mapped[UUID | None]
    sequence: Mapped[int]
    severity: Mapped[str] = mapped_column(String(8))
    code: Mapped[str] = mapped_column(String(64))
    explanation: Mapped[str] = mapped_column(Text)


class Recommendation(RecordedAt, TenantRow):
    __tablename__ = "recommendations"
    __table_args__ = (
        tenant_fk(
            "conflict_reports", "semester_id", "conflict_report_id", target=("semester_id", "id")
        ),
        tenant_fk(
            "schedule_versions", "semester_id", "witness_version_id", target=("semester_id", "id")
        ),
        tenant_fk(
            "validation_reports",
            "semester_id",
            "witness_version_id",
            "validation_report_id",
            "validation_passed",
            target=("semester_id", "schedule_version_id", "id", "passed"),
        ),
        tenant_key("semester_id", "id"),
        tenant_key("semester_id", "conflict_report_id", "rank"),
        CheckConstraint("rank > 0 AND cost >= 0 AND cost <> 'NaN'", name="ranking"),
        CheckConstraint(
            "(status = 'unverified' AND num_nonnulls(witness_version_id, validation_report_id, "
            "validation_passed) = 0) OR "
            "(status IN ('verified','proven_minimum') AND witness_version_id IS NOT NULL AND "
            "validation_report_id IS NOT NULL AND validation_passed IS TRUE)",
            name="verification",
        ),
        CheckConstraint("status <> 'proven_minimum' OR proof_summary IS NOT NULL", name="proof"),
    )

    semester_id: Mapped[UUID]
    conflict_report_id: Mapped[UUID]
    witness_version_id: Mapped[UUID | None]
    validation_report_id: Mapped[UUID | None]
    validation_passed: Mapped[bool | None]
    status: Mapped[str] = mapped_column(String(16))
    rank: Mapped[int]
    cost: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    proof_summary: Mapped[str | None] = mapped_column(Text)


class ProposedModification(TenantRow):
    __tablename__ = "proposed_modifications"
    __table_args__ = (
        tenant_fk(
            "recommendations", "semester_id", "recommendation_id", target=("semester_id", "id")
        ),
        tenant_fk(
            "teaching_occurrences", "semester_id", "occurrence_id", target=("semester_id", "id")
        ),
        tenant_fk("professors", "replacement_professor_id"),
        tenant_fk("spaces", "replacement_space_id"),
        tenant_fk("spaces", "availability_space_id"),
        tenant_fk("policy_versions", "proposed_policy_version_id"),
        tenant_key("semester_id", "recommendation_id", "sequence"),
        CheckConstraint("sequence > 0", name="sequence"),
        CheckConstraint(
            """(
                (kind = 'move' AND occurrence_id IS NOT NULL AND
                  num_nonnulls(proposed_start, replacement_space_id) >= 1 AND
                  num_nonnulls(replacement_professor_id, availability_space_id, availability_end,
                               proposed_policy_version_id) = 0)
                OR (kind = 'change_instructor' AND occurrence_id IS NOT NULL AND
                  replacement_professor_id IS NOT NULL AND
                  num_nonnulls(proposed_start, replacement_space_id, availability_space_id,
                               availability_end, proposed_policy_version_id) = 0)
                OR (kind = 'extend_availability' AND availability_space_id IS NOT NULL AND
                  proposed_start IS NOT NULL AND availability_end IS NOT NULL AND
                  proposed_start < availability_end AND
                  num_nonnulls(occurrence_id, replacement_space_id, replacement_professor_id,
                               proposed_policy_version_id) = 0)
                OR (kind = 'policy_revision' AND proposed_policy_version_id IS NOT NULL AND
                  num_nonnulls(occurrence_id, replacement_space_id, replacement_professor_id,
                               proposed_start, availability_space_id, availability_end) = 0)
            )""",
            name="change_shape",
        ),
    )

    semester_id: Mapped[UUID]
    recommendation_id: Mapped[UUID]
    sequence: Mapped[int]
    kind: Mapped[str] = mapped_column(String(24))
    occurrence_id: Mapped[UUID | None]
    replacement_professor_id: Mapped[UUID | None]
    replacement_space_id: Mapped[UUID | None]
    availability_space_id: Mapped[UUID | None]
    proposed_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    availability_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    proposed_policy_version_id: Mapped[UUID | None]


class ScenarioSnapshot(RecordedAt, TenantRow):
    __tablename__ = "scenario_snapshots"
    __table_args__ = (
        tenant_fk(
            "input_snapshots", "semester_id", "base_snapshot_id", target=("semester_id", "id")
        ),
        tenant_fk(
            "input_snapshots", "semester_id", "scenario_input_id", target=("semester_id", "id")
        ),
        tenant_fk(
            "schedule_versions",
            "semester_id",
            "base_schedule_id",
            "base_snapshot_id",
            target=("semester_id", "id", "input_snapshot_id"),
        ),
        tenant_key("semester_id", "code", "revision"),
        CheckConstraint("revision > 0", name="revision"),
    )

    semester_id: Mapped[UUID]
    base_snapshot_id: Mapped[UUID]
    scenario_input_id: Mapped[UUID]
    base_schedule_id: Mapped[UUID | None]
    code: Mapped[str] = mapped_column(String(48))
    revision: Mapped[int]
    created_by: Mapped[UUID]


class ScheduleApproval(RecordedAt, TenantRow):
    __tablename__ = "schedule_approvals"
    __table_args__ = (
        tenant_fk(
            "schedule_versions", "semester_id", "schedule_version_id", target=("semester_id", "id")
        ),
        tenant_key("semester_id", "schedule_version_id", "id", "approved"),
        tenant_key("semester_id", "schedule_version_id", "stage", "reviewer_id"),
    )

    semester_id: Mapped[UUID]
    schedule_version_id: Mapped[UUID]
    stage: Mapped[str] = mapped_column(String(48))
    reviewer_id: Mapped[UUID]
    approved: Mapped[bool]
    comment: Mapped[str | None] = mapped_column(Text)


class PublicationRecord(RecordedAt, TenantRow):
    __tablename__ = "publication_records"
    __table_args__ = (
        tenant_fk(
            "validation_reports",
            "semester_id",
            "schedule_version_id",
            "validation_report_id",
            "validation_passed",
            target=("semester_id", "schedule_version_id", "id", "passed"),
        ),
        tenant_fk(
            "schedule_approvals",
            "semester_id",
            "schedule_version_id",
            "approval_id",
            "approval_granted",
            target=("semester_id", "schedule_version_id", "id", "approved"),
        ),
        tenant_fk(
            "publication_records", "semester_id", "supersedes_id", target=("semester_id", "id")
        ),
        tenant_key("semester_id", "id"),
        tenant_key("semester_id", "schedule_version_id"),
        UniqueConstraint(
            "tenant_id",
            "semester_id",
            "supersedes_id",
            postgresql_nulls_not_distinct=True,
        ),
        CheckConstraint("validation_passed AND approval_granted", name="evidence_required"),
        CheckConstraint(
            "supersedes_id IS NULL OR supersedes_id <> id", name="different_publication"
        ),
    )

    semester_id: Mapped[UUID]
    schedule_version_id: Mapped[UUID]
    validation_report_id: Mapped[UUID]
    validation_passed: Mapped[bool]
    approval_id: Mapped[UUID]
    approval_granted: Mapped[bool]
    supersedes_id: Mapped[UUID | None]
    published_by: Mapped[UUID]


class AuditEvent(RecordedAt, TenantRow):
    __tablename__ = "audit_events"
    __table_args__ = (
        tenant_fk("semesters", "semester_id"),
        tenant_fk(
            "schedule_versions", "semester_id", "schedule_version_id", target=("semester_id", "id")
        ),
        tenant_fk(
            "input_snapshots", "semester_id", "input_snapshot_id", target=("semester_id", "id")
        ),
        CheckConstraint(
            "semester_id IS NOT NULL OR num_nonnulls(schedule_version_id, input_snapshot_id) = 0",
            name="term_required",
        ),
        Index("ix_audit_events_term", "tenant_id", "semester_id", "created_at"),
    )

    semester_id: Mapped[UUID | None]
    schedule_version_id: Mapped[UUID | None]
    input_snapshot_id: Mapped[UUID | None]
    actor_id: Mapped[UUID]
    action: Mapped[str] = mapped_column(String(80))
    details: Mapped[dict[str, object] | None] = mapped_column(JSONB)
