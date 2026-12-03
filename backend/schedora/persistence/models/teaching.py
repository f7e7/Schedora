from datetime import date
from uuid import UUID

from sqlalchemy import CheckConstraint, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from schedora.persistence.models.base import EditableRow, tenant_fk, tenant_key

COMPONENT_KINDS = "'theoretical','practical','laboratory','workshop','hybrid'"


class InstructionalCalendar(EditableRow):
    __tablename__ = "instructional_calendars"
    __table_args__ = (
        tenant_fk("semesters", "semester_id"),
        tenant_fk("campuses", "campus_id"),
        tenant_key("semester_id", "id"),
        tenant_key("semester_id", "campus_id"),
    )

    semester_id: Mapped[UUID]
    campus_id: Mapped[UUID]
    timezone: Mapped[str] = mapped_column(String(80))


class InstructionalWeek(EditableRow):
    __tablename__ = "instructional_weeks"
    __table_args__ = (
        tenant_fk(
            "instructional_calendars", "semester_id", "calendar_id", target=("semester_id", "id")
        ),
        tenant_key("semester_id", "calendar_id", "id"),
        tenant_key("semester_id", "calendar_id", "week_number"),
        CheckConstraint("week_number > 0 AND parity IN ('odd','even')", name="week"),
        CheckConstraint("starts_on <= ends_on", name="dates"),
    )

    semester_id: Mapped[UUID]
    calendar_id: Mapped[UUID]
    week_number: Mapped[int]
    parity: Mapped[str] = mapped_column(String(8))
    starts_on: Mapped[date]
    ends_on: Mapped[date]


class InstructionalDay(EditableRow):
    __tablename__ = "instructional_days"
    __table_args__ = (
        tenant_fk(
            "instructional_weeks",
            "semester_id",
            "calendar_id",
            "week_id",
            target=("semester_id", "calendar_id", "id"),
        ),
        tenant_fk(
            "instructional_days",
            "semester_id",
            "calendar_id",
            "makeup_for_date",
            target=("semester_id", "calendar_id", "academic_date"),
        ),
        tenant_key("semester_id", "calendar_id", "academic_date"),
        CheckConstraint("kind IN ('instructional','holiday','closure','makeup')", name="kind"),
        CheckConstraint(
            "makeup_for_date IS NULL OR (kind = 'makeup' AND makeup_for_date <> academic_date)",
            name="makeup",
        ),
    )

    semester_id: Mapped[UUID]
    calendar_id: Mapped[UUID]
    week_id: Mapped[UUID]
    academic_date: Mapped[date]
    kind: Mapped[str] = mapped_column(String(16))
    makeup_for_date: Mapped[date | None]


class Offering(EditableRow):
    __tablename__ = "offerings"
    __table_args__ = (
        tenant_fk("semesters", "semester_id"),
        tenant_fk("departments", "department_id"),
        tenant_fk("courses", "course_id"),
        tenant_key("semester_id", "id"),
        tenant_key("semester_id", "department_id", "code"),
        Index("ix_offerings_course", "tenant_id", "semester_id", "course_id"),
    )

    semester_id: Mapped[UUID]
    department_id: Mapped[UUID]
    course_id: Mapped[UUID]
    code: Mapped[str] = mapped_column(String(40))


class OfferingDepartment(EditableRow):
    __tablename__ = "offering_departments"
    __table_args__ = (
        tenant_fk("offerings", "semester_id", "offering_id", target=("semester_id", "id")),
        tenant_fk("departments", "department_id"),
        tenant_key("semester_id", "offering_id", "department_id"),
    )

    semester_id: Mapped[UUID]
    offering_id: Mapped[UUID]
    department_id: Mapped[UUID]


class OfferingCrossList(EditableRow):
    __tablename__ = "offering_cross_lists"
    __table_args__ = (
        tenant_fk("offerings", "semester_id", "offering_id", target=("semester_id", "id")),
        tenant_fk("courses", "course_id"),
        tenant_key("semester_id", "offering_id", "course_id"),
    )

    semester_id: Mapped[UUID]
    offering_id: Mapped[UUID]
    course_id: Mapped[UUID]


class Section(EditableRow):
    __tablename__ = "sections"
    __table_args__ = (
        tenant_fk("offerings", "semester_id", "offering_id", target=("semester_id", "id")),
        tenant_fk("campuses", "campus_id"),
        tenant_key("semester_id", "id"),
        tenant_key("semester_id", "offering_id", "code"),
        CheckConstraint("capacity > 0", name="capacity"),
    )

    semester_id: Mapped[UUID]
    offering_id: Mapped[UUID]
    campus_id: Mapped[UUID]
    code: Mapped[str] = mapped_column(String(40))
    capacity: Mapped[int]


class Component(EditableRow):
    __tablename__ = "session_components"
    __table_args__ = (
        tenant_fk("sections", "semester_id", "section_id", target=("semester_id", "id")),
        tenant_key("semester_id", "id"),
        tenant_key("semester_id", "section_id", "id"),
        tenant_key("semester_id", "section_id", "code"),
        CheckConstraint(f"kind IN ({COMPONENT_KINDS})", name="kind"),
        CheckConstraint("modality IN ('onsite','online','hybrid')", name="modality"),
        CheckConstraint("required_contact_minutes > 0", name="contact_minutes"),
    )

    semester_id: Mapped[UUID]
    section_id: Mapped[UUID]
    code: Mapped[str] = mapped_column(String(40))
    kind: Mapped[str] = mapped_column(String(16))
    modality: Mapped[str] = mapped_column(String(16))
    required_contact_minutes: Mapped[int]


class SectionEnrollment(EditableRow):
    __tablename__ = "section_enrollments"
    __table_args__ = (
        tenant_fk("sections", "semester_id", "section_id", target=("semester_id", "id")),
        tenant_fk("students", "student_id"),
        tenant_key("semester_id", "section_id", "student_id"),
        CheckConstraint("status IN ('enrolled','waitlisted','withdrawn')", name="status"),
        Index("ix_section_enrollments_student", "tenant_id", "semester_id", "student_id"),
    )

    semester_id: Mapped[UUID]
    section_id: Mapped[UUID]
    student_id: Mapped[UUID]
    status: Mapped[str] = mapped_column(String(16))


class ComponentAudience(EditableRow):
    __tablename__ = "component_audiences"
    __table_args__ = (
        tenant_fk(
            "session_components", "semester_id", "component_id", target=("semester_id", "id")
        ),
        tenant_fk("student_groups", "semester_id", "group_id", target=("semester_id", "id")),
        tenant_fk(
            "student_subgroups",
            "semester_id",
            "group_id",
            "subgroup_id",
            target=("semester_id", "group_id", "id"),
        ),
        UniqueConstraint(
            "tenant_id",
            "semester_id",
            "component_id",
            "group_id",
            "subgroup_id",
            postgresql_nulls_not_distinct=True,
        ),
    )

    semester_id: Mapped[UUID]
    component_id: Mapped[UUID]
    group_id: Mapped[UUID]
    subgroup_id: Mapped[UUID | None]
