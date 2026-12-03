from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Index, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from schedora.persistence.models.base import (
    EditableRow,
    RecordedAt,
    TenantRow,
    tenant_fk,
    tenant_key,
)


class InstitutionalPolicy(EditableRow):
    __tablename__ = "institutional_policies"
    __table_args__ = (
        tenant_fk("campuses", "campus_id"),
        tenant_fk("faculties", "faculty_id"),
        tenant_fk("departments", "department_id"),
        tenant_fk("academic_programs", "program_id"),
        tenant_key("code"),
        CheckConstraint(
            "num_nonnulls(campus_id, faculty_id, department_id, program_id) <= 1",
            name="single_scope",
        ),
    )

    code: Mapped[str] = mapped_column(String(48))
    title: Mapped[str] = mapped_column(String(160))
    campus_id: Mapped[UUID | None]
    faculty_id: Mapped[UUID | None]
    department_id: Mapped[UUID | None]
    program_id: Mapped[UUID | None]


class PolicyVersion(RecordedAt, TenantRow):
    __tablename__ = "policy_versions"
    __table_args__ = (
        tenant_fk("institutional_policies", "policy_id"),
        tenant_key("policy_id", "revision"),
        CheckConstraint("revision > 0", name="revision"),
        CheckConstraint("effective_until IS NULL OR effective_on <= effective_until", name="dates"),
        CheckConstraint("(approved_at IS NULL) = (approved_by IS NULL)", name="approval_pair"),
    )

    policy_id: Mapped[UUID]
    revision: Mapped[int]
    effective_on: Mapped[date]
    effective_until: Mapped[date | None]
    provenance: Mapped[str] = mapped_column(Text)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_by: Mapped[UUID | None]


class SchedulingConstraint(EditableRow):
    __tablename__ = "scheduling_constraints"
    __table_args__ = (
        tenant_fk("policy_versions", "policy_version_id"),
        tenant_key("policy_version_id", "code"),
        CheckConstraint(
            "(severity = 'hard' AND weight IS NULL) OR "
            "(severity = 'soft' AND weight IS NOT NULL AND weight > 0 AND weight <> 'NaN')",
            name="severity_weight",
        ),
    )

    policy_version_id: Mapped[UUID]
    code: Mapped[str] = mapped_column(String(64))
    rule_key: Mapped[str] = mapped_column(String(80))
    severity: Mapped[str] = mapped_column(String(8))
    weight: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))


class ConstraintParameter(EditableRow):
    __tablename__ = "constraint_parameters"
    __table_args__ = (
        tenant_fk("scheduling_constraints", "constraint_id"),
        tenant_key("constraint_id", "key"),
        CheckConstraint(
            "num_nonnulls(number_value, text_value, boolean_value) = 1 AND "
            "(number_value IS NULL OR number_value <> 'NaN')",
            name="single_value",
        ),
    )

    constraint_id: Mapped[UUID]
    key: Mapped[str] = mapped_column(String(64))
    number_value: Mapped[Decimal | None] = mapped_column(Numeric(16, 6))
    text_value: Mapped[str | None] = mapped_column(Text)
    boolean_value: Mapped[bool | None]


class OptimizationProfile(EditableRow):
    __tablename__ = "optimization_profiles"
    __table_args__ = (
        tenant_key("code", "revision"),
        CheckConstraint("revision > 0", name="revision"),
        CheckConstraint("method IN ('weighted','lexicographic')", name="method"),
    )

    code: Mapped[str] = mapped_column(String(48))
    revision: Mapped[int]
    name: Mapped[str] = mapped_column(String(160))
    method: Mapped[str] = mapped_column(String(16))


class OptimizationObjective(EditableRow):
    __tablename__ = "optimization_objectives"
    __table_args__ = (
        tenant_fk("optimization_profiles", "profile_id"),
        tenant_key("profile_id", "metric_key"),
        CheckConstraint("priority > 0 AND weight > 0 AND weight <> 'NaN'", name="objective"),
        CheckConstraint("direction IN ('minimize','maximize')", name="direction"),
        Index("ix_optimization_objectives_priority", "tenant_id", "profile_id", "priority"),
    )

    profile_id: Mapped[UUID]
    metric_key: Mapped[str] = mapped_column(String(64))
    direction: Mapped[str] = mapped_column(String(8))
    priority: Mapped[int]
    weight: Mapped[Decimal] = mapped_column(Numeric(12, 4))


class SolverConfiguration(EditableRow):
    __tablename__ = "solver_configurations"
    __table_args__ = (
        tenant_fk("optimization_profiles", "profile_id"),
        tenant_key("code", "revision"),
        CheckConstraint(
            "revision > 0 AND time_limit_seconds > 0 AND workers > 0 AND random_seed >= 0",
            name="positive_limits",
        ),
    )

    profile_id: Mapped[UUID]
    code: Mapped[str] = mapped_column(String(48))
    revision: Mapped[int]
    engine: Mapped[str] = mapped_column(String(40))
    time_limit_seconds: Mapped[int]
    workers: Mapped[int]
    random_seed: Mapped[int]
