from datetime import date, datetime, time
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from schedora.academics.base import SemesterRecord, tenant_key, tenant_link


class AcademicCalendar(SemesterRecord):
    __tablename__ = "academic_calendars"
    __table_args__ = (
        tenant_key("id"),
        tenant_key("semester_id", "id"),
        tenant_link("semesters", "semester_id"),
        tenant_link("campuses", "campus_id"),
        tenant_key("semester_id", "campus_id", "sequence"),
        CheckConstraint("sequence > 0", name="calendar_sequence"),
    )

    campus_id: Mapped[UUID]
    sequence: Mapped[int]
    timezone: Mapped[str] = mapped_column(String(64))


class AcademicWeek(SemesterRecord):
    __tablename__ = "academic_weeks"
    __table_args__ = (
        tenant_key("id"),
        tenant_key("semester_id", "id"),
        tenant_link(
            "academic_calendars", "semester_id", "calendar_id", target=("semester_id", "id")
        ),
        tenant_key("semester_id", "calendar_id", "number"),
        tenant_key("semester_id", "calendar_id", "id"),
        CheckConstraint("starts_on <= ends_on", name="week_dates"),
        CheckConstraint("number > 0", name="week_number"),
        CheckConstraint("parity IN ('odd', 'even')", name="week_parity"),
    )

    calendar_id: Mapped[UUID]
    number: Mapped[int]
    starts_on: Mapped[date]
    ends_on: Mapped[date]
    parity: Mapped[str] = mapped_column(String(12))


class CalendarDay(SemesterRecord):
    __tablename__ = "calendar_days"
    __table_args__ = (
        tenant_key("id"),
        tenant_key("semester_id", "id"),
        tenant_link(
            "academic_weeks",
            "semester_id",
            "calendar_id",
            "academic_week_id",
            target=("semester_id", "calendar_id", "id"),
        ),
        tenant_key("semester_id", "calendar_id", "academic_date"),
        CheckConstraint(
            "kind IN ('instruction', 'makeup', 'holiday', 'closure')", name="calendar_day_kind"
        ),
    )

    calendar_id: Mapped[UUID]
    academic_week_id: Mapped[UUID]
    academic_date: Mapped[date]
    kind: Mapped[str] = mapped_column(String(20))


class RecurringSession(SemesterRecord):
    __tablename__ = "recurring_sessions"
    __table_args__ = (
        tenant_key("id"),
        tenant_key("semester_id", "id"),
        tenant_link(
            "academic_calendars", "semester_id", "calendar_id", target=("semester_id", "id")
        ),
        tenant_link(
            "session_components", "semester_id", "component_id", target=("semester_id", "id")
        ),
        tenant_key("semester_id", "component_id", "code"),
        tenant_key("semester_id", "calendar_id", "component_id", "id"),
        CheckConstraint("pattern IN ('weekly', 'odd', 'even', 'custom')", name="session_pattern"),
        CheckConstraint("weekday BETWEEN 1 AND 7", name="iso_weekday"),
        CheckConstraint("planned_minutes > 0", name="session_minutes"),
    )

    calendar_id: Mapped[UUID]
    component_id: Mapped[UUID]
    code: Mapped[str] = mapped_column(String(32))
    pattern: Mapped[str] = mapped_column(String(20))
    weekday: Mapped[int]
    local_start: Mapped[time]
    planned_minutes: Mapped[int]


class RecurringSessionWeek(SemesterRecord):
    __tablename__ = "recurring_session_weeks"
    __table_args__ = (
        tenant_key("id"),
        tenant_key("semester_id", "id"),
        tenant_link(
            "recurring_sessions",
            "semester_id",
            "calendar_id",
            "component_id",
            "recurring_session_id",
            target=("semester_id", "calendar_id", "component_id", "id"),
        ),
        tenant_link(
            "academic_weeks",
            "semester_id",
            "calendar_id",
            "academic_week_id",
            target=("semester_id", "calendar_id", "id"),
        ),
        tenant_key("semester_id", "recurring_session_id", "academic_week_id"),
    )

    calendar_id: Mapped[UUID]
    component_id: Mapped[UUID]
    recurring_session_id: Mapped[UUID]
    academic_week_id: Mapped[UUID]


class TeachingOccurrence(SemesterRecord):
    __tablename__ = "teaching_occurrences"
    __table_args__ = (
        tenant_key("id"),
        tenant_key("semester_id", "id"),
        tenant_link(
            "calendar_days",
            "semester_id",
            "calendar_id",
            "academic_date",
            target=("semester_id", "calendar_id", "academic_date"),
        ),
        tenant_link(
            "session_components", "semester_id", "component_id", target=("semester_id", "id")
        ),
        tenant_link(
            "recurring_sessions",
            "semester_id",
            "calendar_id",
            "component_id",
            "recurring_session_id",
            target=("semester_id", "calendar_id", "component_id", "id"),
        ),
        tenant_key("semester_id", "component_id", "starts_at"),
        Index(
            "ix_teaching_occurrences_semester_id_academic_date",
            "tenant_id",
            "semester_id",
            "academic_date",
        ),
        CheckConstraint("ends_at > starts_at", name="occurrence_interval"),
    )

    calendar_id: Mapped[UUID]
    component_id: Mapped[UUID]
    recurring_session_id: Mapped[UUID | None]
    academic_date: Mapped[date]
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
