from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, Index, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from schedora.persistence.database import Base
from schedora.persistence.models.base import ArchivedVersion, EditableRow, tenant_fk, tenant_key


class University(ArchivedVersion, Base):
    __tablename__ = "universities"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    timezone: Mapped[str] = mapped_column(String(80))


class Campus(EditableRow):
    __tablename__ = "campuses"
    __table_args__ = (tenant_key("code"),)

    code: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(160))
    timezone: Mapped[str] = mapped_column(String(80))


class Faculty(EditableRow):
    __tablename__ = "faculties"
    __table_args__ = (tenant_key("code"),)

    code: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(160))


class Department(EditableRow):
    __tablename__ = "departments"
    __table_args__ = (tenant_fk("faculties", "faculty_id"), tenant_key("faculty_id", "code"))

    faculty_id: Mapped[UUID]
    code: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(160))


class DegreeLevel(EditableRow):
    __tablename__ = "degree_levels"
    __table_args__ = (tenant_key("code"),)

    code: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(120))


class AcademicProgram(EditableRow):
    __tablename__ = "academic_programs"
    __table_args__ = (
        tenant_fk("departments", "department_id"),
        tenant_fk("degree_levels", "degree_level_id"),
        tenant_key("department_id", "code"),
    )

    department_id: Mapped[UUID]
    degree_level_id: Mapped[UUID]
    code: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(160))


class Curriculum(EditableRow):
    __tablename__ = "curricula"
    __table_args__ = (
        tenant_fk("academic_programs", "program_id"),
        tenant_key("program_id", "revision"),
        CheckConstraint("revision > 0", name="positive_revision"),
    )

    program_id: Mapped[UUID]
    revision: Mapped[int]
    title: Mapped[str] = mapped_column(String(160))
    effective_on: Mapped[date]


class AcademicYear(EditableRow):
    __tablename__ = "academic_years"
    __table_args__ = (tenant_key("code"), CheckConstraint("starts_on <= ends_on", name="dates"))

    code: Mapped[str] = mapped_column(String(32))
    starts_on: Mapped[date]
    ends_on: Mapped[date]


class Semester(EditableRow):
    __tablename__ = "semesters"
    __table_args__ = (
        tenant_fk("academic_years", "academic_year_id"),
        tenant_key("academic_year_id", "code"),
        CheckConstraint("starts_on <= ends_on", name="dates"),
    )

    academic_year_id: Mapped[UUID]
    code: Mapped[str] = mapped_column(String(32))
    starts_on: Mapped[date]
    ends_on: Mapped[date]


class EntryCohort(EditableRow):
    __tablename__ = "entry_cohorts"
    __table_args__ = (
        tenant_fk("curricula", "curriculum_id"),
        tenant_fk("academic_years", "entry_year_id"),
        tenant_key("curriculum_id", "entry_year_id", "code"),
    )

    curriculum_id: Mapped[UUID]
    entry_year_id: Mapped[UUID]
    code: Mapped[str] = mapped_column(String(32))


class Course(EditableRow):
    __tablename__ = "courses"
    __table_args__ = (
        tenant_fk("departments", "department_id"),
        tenant_key("department_id", "code"),
        CheckConstraint("academic_credits >= 0 AND academic_credits <> 'NaN'", name="credits"),
    )

    department_id: Mapped[UUID]
    code: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(200))
    academic_credits: Mapped[Decimal] = mapped_column(Numeric(7, 2))


class CourseRequirement(EditableRow):
    __tablename__ = "course_requirements"
    __table_args__ = (
        tenant_fk("courses", "course_id"),
        tenant_fk("courses", "required_course_id"),
        tenant_key("course_id", "required_course_id", "kind"),
        CheckConstraint("course_id <> required_course_id", name="different_courses"),
        CheckConstraint("kind IN ('prerequisite','corequisite')", name="kind"),
    )

    course_id: Mapped[UUID]
    required_course_id: Mapped[UUID]
    kind: Mapped[str] = mapped_column(String(16))


class CourseEquivalency(EditableRow):
    __tablename__ = "course_equivalencies"
    __table_args__ = (
        tenant_fk("courses", "course_id"),
        tenant_fk("courses", "equivalent_course_id"),
        tenant_key("course_id", "equivalent_course_id"),
        CheckConstraint("course_id < equivalent_course_id", name="canonical_pair"),
    )

    course_id: Mapped[UUID]
    equivalent_course_id: Mapped[UUID]


class ElectiveGroup(EditableRow):
    __tablename__ = "elective_groups"
    __table_args__ = (
        tenant_fk("curricula", "curriculum_id"),
        tenant_key("curriculum_id", "id"),
        tenant_key("curriculum_id", "code"),
        CheckConstraint(
            "minimum_credits >= 0 AND minimum_credits <> 'NaN'", name="minimum_credits"
        ),
    )

    curriculum_id: Mapped[UUID]
    code: Mapped[str] = mapped_column(String(32))
    minimum_credits: Mapped[Decimal] = mapped_column(Numeric(7, 2))


class CurriculumCourse(EditableRow):
    __tablename__ = "curriculum_courses"
    __table_args__ = (
        tenant_fk("curricula", "curriculum_id"),
        tenant_fk("courses", "course_id"),
        tenant_fk(
            "elective_groups",
            "curriculum_id",
            "elective_group_id",
            target=("curriculum_id", "id"),
        ),
        UniqueConstraint(
            "tenant_id",
            "curriculum_id",
            "course_id",
            "elective_group_id",
            postgresql_nulls_not_distinct=True,
        ),
    )

    curriculum_id: Mapped[UUID]
    course_id: Mapped[UUID]
    elective_group_id: Mapped[UUID | None]


class Student(EditableRow):
    __tablename__ = "students"
    __table_args__ = (tenant_fk("entry_cohorts", "entry_cohort_id"), tenant_key("student_number"))

    entry_cohort_id: Mapped[UUID]
    student_number: Mapped[str] = mapped_column(String(48))


class StudentGroup(EditableRow):
    __tablename__ = "student_groups"
    __table_args__ = (
        tenant_fk("semesters", "semester_id"),
        tenant_fk("entry_cohorts", "entry_cohort_id"),
        tenant_key("semester_id", "id"),
        tenant_key("semester_id", "code"),
    )

    semester_id: Mapped[UUID]
    entry_cohort_id: Mapped[UUID | None]
    code: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(160))


class StudentSubgroup(EditableRow):
    __tablename__ = "student_subgroups"
    __table_args__ = (
        tenant_fk("student_groups", "semester_id", "group_id", target=("semester_id", "id")),
        tenant_key("semester_id", "group_id", "id"),
        tenant_key("semester_id", "group_id", "code"),
    )

    semester_id: Mapped[UUID]
    group_id: Mapped[UUID]
    code: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(160))


class GroupMember(EditableRow):
    __tablename__ = "group_members"
    __table_args__ = (
        tenant_fk("student_groups", "semester_id", "group_id", target=("semester_id", "id")),
        tenant_fk("students", "student_id"),
        tenant_key("semester_id", "group_id", "student_id"),
        Index("ix_group_members_student", "tenant_id", "semester_id", "student_id"),
    )

    semester_id: Mapped[UUID]
    group_id: Mapped[UUID]
    student_id: Mapped[UUID]


class SubgroupMember(EditableRow):
    __tablename__ = "subgroup_members"
    __table_args__ = (
        tenant_fk(
            "student_subgroups",
            "semester_id",
            "group_id",
            "subgroup_id",
            target=("semester_id", "group_id", "id"),
        ),
        tenant_fk(
            "group_members",
            "semester_id",
            "group_id",
            "student_id",
            target=("semester_id", "group_id", "student_id"),
        ),
        tenant_key("semester_id", "subgroup_id", "student_id"),
    )

    semester_id: Mapped[UUID]
    group_id: Mapped[UUID]
    subgroup_id: Mapped[UUID]
    student_id: Mapped[UUID]
