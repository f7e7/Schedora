from decimal import Decimal
from uuid import UUID

from sqlalchemy import CheckConstraint, Index, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from schedora.academics.base import SemesterRecord, tenant_key, tenant_link


class Offering(SemesterRecord):
    __tablename__ = "offerings"
    __table_args__ = (
        tenant_key("id"),
        tenant_key("semester_id", "id"),
        tenant_link("semesters", "semester_id"),
        tenant_link("courses", "course_id"),
        tenant_link("departments", "department_id"),
        tenant_link("campuses", "campus_id"),
        tenant_key("semester_id", "department_id", "code"),
        Index("ix_offerings_semester_id_course_id", "tenant_id", "semester_id", "course_id"),
    )

    course_id: Mapped[UUID]
    department_id: Mapped[UUID]
    campus_id: Mapped[UUID]
    code: Mapped[str] = mapped_column(String(32))


class Section(SemesterRecord):
    __tablename__ = "sections"
    __table_args__ = (
        tenant_key("id"),
        tenant_key("semester_id", "id"),
        tenant_link("offerings", "semester_id", "offering_id", target=("semester_id", "id")),
        tenant_key("semester_id", "offering_id", "code"),
        CheckConstraint("capacity IS NULL OR capacity > 0", name="section_capacity"),
    )

    offering_id: Mapped[UUID]
    code: Mapped[str] = mapped_column(String(32))
    capacity: Mapped[int | None]


class SessionComponent(SemesterRecord):
    __tablename__ = "session_components"
    __table_args__ = (
        tenant_key("id"),
        tenant_key("semester_id", "id"),
        tenant_link("sections", "semester_id", "section_id", target=("semester_id", "id")),
        tenant_key("semester_id", "section_id", "code"),
        CheckConstraint(
            "kind IN ('theory', 'practical', 'laboratory', 'workshop', 'hybrid')",
            name="component_kind",
        ),
        CheckConstraint("required_contact_minutes > 0", name="required_contact_minutes"),
    )

    section_id: Mapped[UUID]
    code: Mapped[str] = mapped_column(String(32))
    kind: Mapped[str] = mapped_column(String(20))
    required_contact_minutes: Mapped[int]


class Enrollment(SemesterRecord):
    __tablename__ = "enrollments"
    __table_args__ = (
        tenant_key("id"),
        tenant_key("semester_id", "id"),
        tenant_link("sections", "semester_id", "section_id", target=("semester_id", "id")),
        tenant_link("students", "student_id"),
        tenant_key("semester_id", "section_id", "student_id"),
        Index("ix_enrollments_semester_id_student_id", "tenant_id", "semester_id", "student_id"),
    )

    section_id: Mapped[UUID]
    student_id: Mapped[UUID]


class ProgramGroupCount(SemesterRecord):
    __tablename__ = "program_group_counts"
    __table_args__ = (
        tenant_link("semesters", "semester_id"),
        tenant_link("academic_programs", "program_id"),
        tenant_key("semester_id", "program_id"),
        CheckConstraint("desired_count >= 0", name="nonnegative_count"),
    )

    program_id: Mapped[UUID]
    desired_count: Mapped[int]


class StudentGroup(SemesterRecord):
    __tablename__ = "student_groups"
    __table_args__ = (
        tenant_key("id"),
        tenant_key("semester_id", "id"),
        tenant_link("semesters", "semester_id"),
        tenant_link("academic_programs", "program_id"),
        tenant_link(
            "admission_cohorts", "program_id", "admission_cohort_id", target=("program_id", "id")
        ),
        tenant_key("semester_id", "program_id", "code"),
    )

    program_id: Mapped[UUID]
    admission_cohort_id: Mapped[UUID | None]
    code: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(160))


class StudentSubgroup(SemesterRecord):
    __tablename__ = "student_subgroups"
    __table_args__ = (
        tenant_key("id"),
        tenant_key("semester_id", "id"),
        tenant_link(
            "student_groups", "semester_id", "student_group_id", target=("semester_id", "id")
        ),
        tenant_key("semester_id", "student_group_id", "code"),
        tenant_key("semester_id", "student_group_id", "id"),
        CheckConstraint("kind IN ('general', 'practical')", name="subgroup_kind"),
    )

    student_group_id: Mapped[UUID]
    code: Mapped[str] = mapped_column(String(32))
    kind: Mapped[str] = mapped_column(String(20))


class GroupMembership(SemesterRecord):
    __tablename__ = "group_memberships"
    __table_args__ = (
        tenant_key("id"),
        tenant_key("semester_id", "id"),
        tenant_link(
            "student_groups", "semester_id", "student_group_id", target=("semester_id", "id")
        ),
        tenant_link("students", "student_id"),
        tenant_key("semester_id", "student_group_id", "student_id"),
        Index(
            "ix_group_memberships_semester_id_student_id", "tenant_id", "semester_id", "student_id"
        ),
    )

    student_group_id: Mapped[UUID]
    student_id: Mapped[UUID]


class SubgroupMembership(SemesterRecord):
    __tablename__ = "subgroup_memberships"
    __table_args__ = (
        tenant_key("id"),
        tenant_key("semester_id", "id"),
        tenant_link(
            "student_subgroups",
            "semester_id",
            "student_group_id",
            "subgroup_id",
            target=("semester_id", "student_group_id", "id"),
        ),
        tenant_link(
            "group_memberships",
            "semester_id",
            "student_group_id",
            "student_id",
            target=("semester_id", "student_group_id", "student_id"),
        ),
        tenant_key("semester_id", "subgroup_id", "student_id"),
    )

    student_group_id: Mapped[UUID]
    subgroup_id: Mapped[UUID]
    student_id: Mapped[UUID]


class ComponentAudience(SemesterRecord):
    __tablename__ = "component_audiences"
    __table_args__ = (
        tenant_key("id"),
        tenant_key("semester_id", "id"),
        tenant_link(
            "session_components", "semester_id", "component_id", target=("semester_id", "id")
        ),
        tenant_link(
            "student_groups", "semester_id", "student_group_id", target=("semester_id", "id")
        ),
        tenant_link(
            "student_subgroups",
            "semester_id",
            "student_group_id",
            "subgroup_id",
            target=("semester_id", "student_group_id", "id"),
        ),
        tenant_key(
            "semester_id",
            "component_id",
            "student_group_id",
            "subgroup_id",
            nulls_not_distinct=True,
        ),
    )

    component_id: Mapped[UUID]
    student_group_id: Mapped[UUID]
    subgroup_id: Mapped[UUID | None]


class ComponentResource(SemesterRecord):
    __tablename__ = "component_resources"
    __table_args__ = (
        tenant_key("id"),
        tenant_key("semester_id", "id"),
        tenant_link(
            "session_components", "semester_id", "component_id", target=("semester_id", "id")
        ),
        tenant_link("shared_resources", "resource_id"),
        tenant_key("semester_id", "component_id", "resource_id"),
        CheckConstraint("quantity > 0", name="component_quantity"),
    )

    component_id: Mapped[UUID]
    resource_id: Mapped[UUID]
    quantity: Mapped[int]


class TeachingAssignment(SemesterRecord):
    __tablename__ = "teaching_assignments"
    __table_args__ = (
        tenant_key("id"),
        tenant_key("semester_id", "id"),
        tenant_link(
            "session_components", "semester_id", "component_id", target=("semester_id", "id")
        ),
        tenant_link("professors", "professor_id"),
        tenant_link(
            "professor_employments", "professor_id", "employment_id", target=("professor_id", "id")
        ),
        tenant_key("semester_id", "component_id", "professor_id"),
        Index(
            "ix_teaching_assignments_semester_id_professor_id",
            "tenant_id",
            "semester_id",
            "professor_id",
        ),
    )

    component_id: Mapped[UUID]
    professor_id: Mapped[UUID]
    employment_id: Mapped[UUID]


class WorkloadAllocation(SemesterRecord):
    __tablename__ = "workload_allocations"
    __table_args__ = (
        tenant_key("id"),
        tenant_key("semester_id", "id"),
        tenant_link(
            "teaching_assignments", "semester_id", "assignment_id", target=("semester_id", "id")
        ),
        tenant_key("semester_id", "assignment_id"),
        CheckConstraint("credits >= 0 AND credits <> 'NaN'", name="workload_credits"),
    )

    assignment_id: Mapped[UUID]
    credits: Mapped[Decimal] = mapped_column(Numeric(9, 3))
    basis: Mapped[str] = mapped_column(String(160))
