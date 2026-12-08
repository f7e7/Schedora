from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import CheckConstraint, Index, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from schedora.academics.base import TenantRecord, VersionedRecord, tenant_key, tenant_link


class University(VersionedRecord):
    __tablename__ = "universities"
    __table_args__ = (UniqueConstraint("code"),)

    code: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(160))


class Campus(TenantRecord):
    __tablename__ = "campuses"
    __table_args__ = (
        tenant_key("id"),
        tenant_key("code"),
    )

    code: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(160))
    timezone: Mapped[str] = mapped_column(String(64))


class Faculty(TenantRecord):
    __tablename__ = "faculties"
    __table_args__ = (
        tenant_key("id"),
        tenant_key("code"),
    )

    code: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(160))


class Department(TenantRecord):
    __tablename__ = "departments"
    __table_args__ = (
        tenant_key("id"),
        tenant_link("faculties", "faculty_id"),
        tenant_key("faculty_id", "code"),
    )

    faculty_id: Mapped[UUID]
    code: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(160))


class EducationalGroup(TenantRecord):
    __tablename__ = "educational_groups"
    __table_args__ = (
        tenant_key("id"),
        tenant_link("departments", "department_id"),
        tenant_key("department_id", "code"),
        tenant_key("department_id", "id"),
    )

    department_id: Mapped[UUID]
    code: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(160))


class DegreeLevel(TenantRecord):
    __tablename__ = "degree_levels"
    __table_args__ = (
        tenant_key("id"),
        tenant_key("code"),
    )

    code: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(120))


class AcademicProgram(TenantRecord):
    __tablename__ = "academic_programs"
    __table_args__ = (
        tenant_key("id"),
        tenant_link("departments", "department_id"),
        tenant_link(
            "educational_groups",
            "department_id",
            "educational_group_id",
            target=("department_id", "id"),
        ),
        tenant_link("degree_levels", "degree_level_id"),
        tenant_key("department_id", "code"),
    )

    department_id: Mapped[UUID]
    educational_group_id: Mapped[UUID | None]
    degree_level_id: Mapped[UUID]
    code: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(160))


class AcademicYear(TenantRecord):
    __tablename__ = "academic_years"
    __table_args__ = (
        tenant_key("id"),
        tenant_key("code"),
        CheckConstraint("starts_on <= ends_on", name="year_dates"),
    )

    code: Mapped[str] = mapped_column(String(32))
    starts_on: Mapped[date]
    ends_on: Mapped[date]


class Semester(TenantRecord):
    __tablename__ = "semesters"
    __table_args__ = (
        tenant_key("id"),
        tenant_link("academic_years", "academic_year_id"),
        tenant_key("academic_year_id", "code"),
        CheckConstraint("starts_on <= ends_on", name="semester_dates"),
    )

    academic_year_id: Mapped[UUID]
    code: Mapped[str] = mapped_column(String(32))
    starts_on: Mapped[date]
    ends_on: Mapped[date]


class CurriculumVersion(TenantRecord):
    __tablename__ = "curriculum_versions"
    __table_args__ = (
        tenant_key("id"),
        tenant_link("academic_programs", "program_id"),
        tenant_key("program_id", "sequence"),
        tenant_key("program_id", "id"),
        CheckConstraint("sequence > 0", name="curriculum_sequence"),
    )

    program_id: Mapped[UUID]
    sequence: Mapped[int]
    effective_on: Mapped[date]
    title: Mapped[str] = mapped_column(String(160))


class AdmissionCohort(TenantRecord):
    __tablename__ = "admission_cohorts"
    __table_args__ = (
        tenant_key("id"),
        tenant_link(
            "curriculum_versions",
            "program_id",
            "curriculum_version_id",
            target=("program_id", "id"),
        ),
        tenant_link("academic_years", "entry_year_id"),
        tenant_key("program_id", "entry_year_id", "code"),
        tenant_key("program_id", "id"),
    )

    program_id: Mapped[UUID]
    curriculum_version_id: Mapped[UUID]
    entry_year_id: Mapped[UUID]
    code: Mapped[str] = mapped_column(String(32))


class Course(TenantRecord):
    __tablename__ = "courses"
    __table_args__ = (
        tenant_key("id"),
        tenant_link("departments", "department_id"),
        tenant_key("department_id", "code"),
        CheckConstraint(
            "academic_credits >= 0 AND academic_credits <> 'NaN'", name="academic_credits"
        ),
    )

    department_id: Mapped[UUID]
    code: Mapped[str] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(String(160))
    academic_credits: Mapped[Decimal] = mapped_column(Numeric(7, 2))


class CourseRelationship(TenantRecord):
    __tablename__ = "course_relationships"
    __table_args__ = (
        tenant_key("id"),
        tenant_link("courses", "course_id"),
        tenant_link("courses", "related_course_id"),
        tenant_link("curriculum_versions", "curriculum_version_id"),
        tenant_link(
            "curriculum_courses",
            "curriculum_version_id",
            "course_id",
            target=("curriculum_version_id", "course_id"),
        ),
        tenant_key(
            "course_id",
            "related_course_id",
            "kind",
            "curriculum_version_id",
            nulls_not_distinct=True,
        ),
        Index("ix_course_relationships_related_course_id", "tenant_id", "related_course_id"),
        CheckConstraint(
            "kind IN ('prerequisite', 'corequisite', 'equivalency')",
            name="course_relationship_kind",
        ),
        CheckConstraint("course_id <> related_course_id", name="distinct_courses"),
    )

    course_id: Mapped[UUID]
    related_course_id: Mapped[UUID]
    kind: Mapped[str] = mapped_column(String(20))
    curriculum_version_id: Mapped[UUID | None]


class CurriculumCourse(TenantRecord):
    __tablename__ = "curriculum_courses"
    __table_args__ = (
        tenant_key("id"),
        tenant_link("curriculum_versions", "curriculum_version_id"),
        tenant_link("courses", "course_id"),
        tenant_key("curriculum_version_id", "course_id"),
        CheckConstraint("requirement_kind IN ('required', 'elective')", name="requirement_kind"),
    )

    curriculum_version_id: Mapped[UUID]
    course_id: Mapped[UUID]
    requirement_kind: Mapped[str] = mapped_column(String(20))


class Student(TenantRecord):
    __tablename__ = "students"
    __table_args__ = (
        tenant_key("id"),
        tenant_link("admission_cohorts", "admission_cohort_id"),
        tenant_key("code"),
        Index("ix_students_admission_cohort_id", "tenant_id", "admission_cohort_id"),
    )

    admission_cohort_id: Mapped[UUID]
    code: Mapped[str] = mapped_column(String(48))
    display_name: Mapped[str] = mapped_column(String(160))


class Professor(TenantRecord):
    __tablename__ = "professors"
    __table_args__ = (
        tenant_key("id"),
        tenant_key("code"),
    )

    code: Mapped[str] = mapped_column(String(48))
    display_name: Mapped[str] = mapped_column(String(160))


class EmploymentType(TenantRecord):
    __tablename__ = "employment_types"
    __table_args__ = (
        tenant_key("id"),
        tenant_key("code"),
    )

    code: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(120))


class ProfessorEmployment(TenantRecord):
    __tablename__ = "professor_employments"
    __table_args__ = (
        tenant_key("id"),
        tenant_link("professors", "professor_id"),
        tenant_link("departments", "department_id"),
        tenant_link("employment_types", "employment_type_id"),
        tenant_key("professor_id", "department_id", "employment_type_id", "starts_on"),
        tenant_key("professor_id", "id"),
        CheckConstraint("ends_on IS NULL OR starts_on <= ends_on", name="employment_dates"),
    )

    professor_id: Mapped[UUID]
    department_id: Mapped[UUID]
    employment_type_id: Mapped[UUID]
    starts_on: Mapped[date]
    ends_on: Mapped[date | None]


class ProfessorQualification(TenantRecord):
    __tablename__ = "professor_qualifications"
    __table_args__ = (
        tenant_key("id"),
        tenant_link("professors", "professor_id"),
        tenant_link("courses", "course_id"),
        tenant_key("professor_id", "course_id", "component_kind", "valid_from"),
        CheckConstraint(
            "valid_until IS NULL OR valid_from <= valid_until", name="qualification_dates"
        ),
        CheckConstraint(
            "component_kind IN ('theory', 'practical', 'laboratory', 'workshop', 'hybrid')",
            name="qualification_kind",
        ),
    )

    professor_id: Mapped[UUID]
    course_id: Mapped[UUID]
    component_kind: Mapped[str] = mapped_column(String(20))
    valid_from: Mapped[date]
    valid_until: Mapped[date | None]


class TeachingSpace(TenantRecord):
    __tablename__ = "teaching_spaces"
    __table_args__ = (
        tenant_key("id"),
        tenant_link("campuses", "campus_id"),
        tenant_key("campus_id", "code"),
        CheckConstraint("kind IN ('classroom', 'laboratory', 'workshop')", name="space_kind"),
        CheckConstraint("capacity > 0", name="space_capacity"),
    )

    campus_id: Mapped[UUID]
    code: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(160))
    kind: Mapped[str] = mapped_column(String(20))
    capacity: Mapped[int]


class SharedResource(TenantRecord):
    __tablename__ = "shared_resources"
    __table_args__ = (
        tenant_key("id"),
        tenant_link("campuses", "campus_id"),
        tenant_key("campus_id", "code"),
        CheckConstraint("quantity > 0", name="resource_quantity"),
    )

    campus_id: Mapped[UUID]
    code: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(160))
    quantity: Mapped[int]
