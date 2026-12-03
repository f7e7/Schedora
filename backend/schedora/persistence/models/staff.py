from datetime import date, datetime, time
from decimal import Decimal
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Index, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from schedora.persistence.models.base import EditableRow, tenant_fk, tenant_key
from schedora.persistence.models.resources import TimeWindow
from schedora.persistence.models.teaching import COMPONENT_KINDS


class Professor(EditableRow):
    __tablename__ = "professors"
    __table_args__ = (tenant_fk("departments", "home_department_id"), tenant_key("employee_code"))

    home_department_id: Mapped[UUID]
    employee_code: Mapped[str] = mapped_column(String(48))
    display_name: Mapped[str] = mapped_column(String(160))


class EmploymentType(EditableRow):
    __tablename__ = "employment_types"
    __table_args__ = (tenant_key("code"),)

    code: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(160))


class ProfessorEmployment(EditableRow):
    __tablename__ = "professor_employments"
    __table_args__ = (
        tenant_fk("professors", "professor_id"),
        tenant_fk("employment_types", "employment_type_id"),
        tenant_fk("departments", "department_id"),
        tenant_key("professor_id", "id"),
        tenant_key("professor_id", "department_id", "employment_type_id", "starts_on"),
        CheckConstraint("ends_on IS NULL OR starts_on <= ends_on", name="dates"),
    )

    professor_id: Mapped[UUID]
    department_id: Mapped[UUID]
    employment_type_id: Mapped[UUID]
    starts_on: Mapped[date]
    ends_on: Mapped[date | None]


class ProfessorQualification(EditableRow):
    __tablename__ = "professor_qualifications"
    __table_args__ = (
        tenant_fk("professors", "professor_id"),
        tenant_fk("courses", "course_id"),
        tenant_key("professor_id", "course_id", "component_kind", "valid_from"),
        CheckConstraint(f"component_kind IN ({COMPONENT_KINDS})", name="kind"),
        CheckConstraint("valid_until IS NULL OR valid_from <= valid_until", name="dates"),
    )

    professor_id: Mapped[UUID]
    course_id: Mapped[UUID]
    component_kind: Mapped[str] = mapped_column(String(16))
    valid_from: Mapped[date]
    valid_until: Mapped[date | None]
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    approved_by: Mapped[UUID]


class TeachingPreference(EditableRow):
    __tablename__ = "teaching_preferences"
    __table_args__ = (
        tenant_fk("professors", "professor_id"),
        tenant_fk("semesters", "semester_id"),
        tenant_fk("courses", "course_id"),
        tenant_fk("campuses", "campus_id"),
        CheckConstraint("weekday IS NULL OR weekday BETWEEN 1 AND 7", name="weekday"),
        CheckConstraint(
            "(starts_local IS NULL AND ends_local IS NULL) OR "
            "(weekday IS NOT NULL AND starts_local IS NOT NULL AND ends_local > starts_local "
            "AND ends_local IS NOT NULL)",
            name="window",
        ),
        CheckConstraint("weight <> 0", name="weight"),
        CheckConstraint("num_nonnulls(course_id, campus_id, weekday) > 0", name="target"),
        Index("ix_teaching_preferences_term", "tenant_id", "semester_id", "professor_id"),
    )

    semester_id: Mapped[UUID]
    professor_id: Mapped[UUID]
    course_id: Mapped[UUID | None]
    campus_id: Mapped[UUID | None]
    weekday: Mapped[int | None]
    starts_local: Mapped[time | None]
    ends_local: Mapped[time | None]
    weight: Mapped[int]


class ProfessorAvailability(TimeWindow, EditableRow):
    __tablename__ = "professor_availability"
    __table_args__ = (
        tenant_fk("semesters", "semester_id"),
        tenant_fk("professors", "professor_id"),
        CheckConstraint("starts_at < ends_at", name="interval"),
        Index(
            "ix_professor_availability_term",
            "tenant_id",
            "semester_id",
            "professor_id",
            "starts_at",
        ),
    )

    semester_id: Mapped[UUID]
    professor_id: Mapped[UUID]
    available: Mapped[bool]


class ExternalCommitment(TimeWindow, EditableRow):
    __tablename__ = "external_commitments"
    __table_args__ = (
        tenant_fk("professors", "professor_id"),
        tenant_fk("semesters", "semester_id"),
        CheckConstraint("starts_at < ends_at", name="interval"),
        Index(
            "ix_external_commitments_term", "tenant_id", "semester_id", "professor_id", "starts_at"
        ),
    )

    semester_id: Mapped[UUID]
    professor_id: Mapped[UUID]
    kind: Mapped[str] = mapped_column(String(40))


class WorkloadPolicy(EditableRow):
    __tablename__ = "workload_policies"
    __table_args__ = (
        tenant_fk("employment_types", "employment_type_id"),
        tenant_fk("policy_versions", "policy_version_id"),
        tenant_key("policy_version_id", "employment_type_id", "period"),
        CheckConstraint("period IN ('semester','academic_year')", name="period"),
        CheckConstraint(
            "minimum_credits >= 0 AND minimum_credits <= maximum_credits "
            "AND maximum_credits <> 'NaN'",
            name="credits",
        ),
    )

    policy_version_id: Mapped[UUID]
    employment_type_id: Mapped[UUID]
    period: Mapped[str] = mapped_column(String(16))
    minimum_credits: Mapped[Decimal] = mapped_column(Numeric(9, 3))
    maximum_credits: Mapped[Decimal] = mapped_column(Numeric(9, 3))


class ComponentInstructor(EditableRow):
    __tablename__ = "component_instructors"
    __table_args__ = (
        tenant_fk(
            "session_components", "semester_id", "component_id", target=("semester_id", "id")
        ),
        tenant_fk("professors", "professor_id"),
        tenant_key("semester_id", "component_id", "professor_id"),
        tenant_key("semester_id", "professor_id", "id"),
        CheckConstraint("role IN ('lead','co_teacher')", name="role"),
        CheckConstraint("teaching_share > 0 AND teaching_share <= 1", name="share"),
        Index("ix_component_instructors_professor", "tenant_id", "semester_id", "professor_id"),
    )

    semester_id: Mapped[UUID]
    component_id: Mapped[UUID]
    professor_id: Mapped[UUID]
    role: Mapped[str] = mapped_column(String(12))
    teaching_share: Mapped[Decimal] = mapped_column(Numeric(7, 6))
    approved_by: Mapped[UUID]
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TeachingCreditAllocation(EditableRow):
    __tablename__ = "teaching_credit_allocations"
    __table_args__ = (
        tenant_fk(
            "component_instructors",
            "semester_id",
            "professor_id",
            "instructor_id",
            target=("semester_id", "professor_id", "id"),
        ),
        tenant_fk(
            "professor_employments", "professor_id", "employment_id", target=("professor_id", "id")
        ),
        tenant_fk("workload_policies", "workload_policy_id"),
        tenant_fk("professors", "professor_id"),
        tenant_key("semester_id", "instructor_id", "employment_id", "workload_policy_id"),
        CheckConstraint("workload_credits >= 0 AND workload_credits <> 'NaN'", name="credits"),
    )

    semester_id: Mapped[UUID]
    instructor_id: Mapped[UUID]
    professor_id: Mapped[UUID]
    employment_id: Mapped[UUID]
    workload_policy_id: Mapped[UUID]
    workload_credits: Mapped[Decimal] = mapped_column(Numeric(9, 3))
