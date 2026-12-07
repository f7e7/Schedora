from datetime import date, datetime, time
from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, DateTime, Index, String, text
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
    is_teaching: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))


class CalendarWorkingDay(SemesterRecord):
    __tablename__ = "calendar_working_days"
    __table_args__ = (
        tenant_key("id"),
        tenant_key("semester_id", "id"),
        tenant_link(
            "academic_calendars", "semester_id", "calendar_id", target=("semester_id", "id")
        ),
        tenant_key("semester_id", "calendar_id", "weekday"),
        CheckConstraint("weekday BETWEEN 1 AND 7", name="iso_weekday"),
    )

    calendar_id: Mapped[UUID]
    weekday: Mapped[int]


class CalendarTimeSlot(SemesterRecord):
    __tablename__ = "calendar_time_slots"
    __table_args__ = (
        tenant_key("id"),
        tenant_key("semester_id", "id"),
        tenant_link(
            "academic_calendars", "semester_id", "calendar_id", target=("semester_id", "id")
        ),
        tenant_key("semester_id", "calendar_id", "id"),
        tenant_key("semester_id", "calendar_id", "code"),
        CheckConstraint("local_end > local_start", name="slot_interval"),
    )

    calendar_id: Mapped[UUID]
    code: Mapped[str] = mapped_column(String(32))
    local_start: Mapped[time]
    local_end: Mapped[time]


class CalendarDay(SemesterRecord):
    __tablename__ = "calendar_days"
    __table_args__ = (
        tenant_key("id"),
        tenant_key("semester_id", "id"),
        tenant_link(
            "academic_calendars", "semester_id", "calendar_id", target=("semester_id", "id")
        ),
        tenant_link(
            "academic_weeks",
            "semester_id",
            "calendar_id",
            "academic_week_id",
            target=("semester_id", "calendar_id", "id"),
        ),
        tenant_key("semester_id", "calendar_id", "academic_date"),
        CheckConstraint(
            "kind IN ('instruction', 'makeup', 'holiday', 'closure', 'derived')",
            name="calendar_day_kind",
        ),
    )

    calendar_id: Mapped[UUID]
    academic_week_id: Mapped[UUID | None]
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
        tenant_link(
            "calendar_time_slots",
            "semester_id",
            "calendar_id",
            "time_slot_id",
            target=("semester_id", "calendar_id", "id"),
        ),
        CheckConstraint(
            "pattern IN ('weekly', 'odd', 'even', 'custom', 'once')", name="session_pattern"
        ),
        CheckConstraint("weekday BETWEEN 1 AND 7", name="iso_weekday"),
        CheckConstraint(
            "(pattern = 'once' AND specific_date IS NOT NULL AND weekday IS NULL) OR "
            "(pattern <> 'once' AND specific_date IS NULL AND weekday IS NOT NULL)",
            name="session_date_mode",
        ),
        CheckConstraint("num_nonnulls(local_start, time_slot_id) = 1", name="session_start_mode"),
        CheckConstraint("fold IN (0, 1)", name="session_fold"),
        CheckConstraint("planned_minutes > 0", name="session_minutes"),
    )

    calendar_id: Mapped[UUID]
    component_id: Mapped[UUID]
    code: Mapped[str] = mapped_column(String(32))
    pattern: Mapped[str] = mapped_column(String(20))
    weekday: Mapped[int | None]
    specific_date: Mapped[date | None]
    time_slot_id: Mapped[UUID | None]
    local_start: Mapped[time | None]
    planned_minutes: Mapped[int]
    fold: Mapped[int | None]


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


class SessionException(SemesterRecord):
    __tablename__ = "session_exceptions"
    __table_args__ = (
        tenant_key("id"),
        tenant_key("semester_id", "id"),
        tenant_link(
            "recurring_sessions",
            "semester_id",
            "recurring_session_id",
            target=("semester_id", "id"),
        ),
        tenant_key("semester_id", "recurring_session_id", "source_date"),
        CheckConstraint(
            "(action = 'cancel' AND num_nonnulls(replacement_date, replacement_start, "
            "replacement_minutes, fold) = 0) OR "
            "(action = 'reschedule' AND replacement_date IS NOT NULL "
            "AND replacement_start IS NOT NULL)",
            name="exception_shape",
        ),
        CheckConstraint("replacement_minutes > 0", name="exception_minutes"),
        CheckConstraint("fold IN (0, 1)", name="exception_fold"),
    )

    recurring_session_id: Mapped[UUID]
    source_date: Mapped[date]
    action: Mapped[str] = mapped_column(String(20))
    replacement_date: Mapped[date | None]
    replacement_start: Mapped[time | None]
    replacement_minutes: Mapped[int | None]
    fold: Mapped[int | None]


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
        Index(
            "uq_teaching_occurrence_active_start",
            "tenant_id",
            "semester_id",
            "component_id",
            "starts_at",
            unique=True,
            postgresql_where=text("archived_at IS NULL"),
        ),
        Index(
            "uq_teaching_occurrence_recurring_source",
            "tenant_id",
            "semester_id",
            "recurring_session_id",
            "source_date",
            unique=True,
            postgresql_where=text("source_date IS NOT NULL"),
        ),
        CheckConstraint(
            "source_date IS NULL OR recurring_session_id IS NOT NULL", name="occurrence_source"
        ),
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
    source_date: Mapped[date | None]
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
