from datetime import datetime
from uuid import UUID, uuid4

from pydantic import JsonValue
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from schedora.academics.base import SemesterRecord, TenantRecord, tenant_key, tenant_link
from schedora.database import Base


class InstructorWindow(SemesterRecord):
    __tablename__ = "instructor_windows"
    __table_args__ = (
        tenant_link("semesters", "semester_id"),
        tenant_link("professors", "professor_id"),
        CheckConstraint("starts_at < ends_at", name="interval"),
        CheckConstraint("kind IN ('preferred', 'unavailable')", name="kind"),
        Index("ix_instructor_windows_lookup", "tenant_id", "semester_id", "professor_id"),
    )
    professor_id: Mapped[UUID]
    kind: Mapped[str] = mapped_column(String(16))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SpaceCapability(TenantRecord):
    __tablename__ = "space_capabilities"
    __table_args__ = (
        tenant_link("teaching_spaces", "space_id"),
        tenant_key("space_id", "capability"),
    )
    space_id: Mapped[UUID]
    capability: Mapped[str] = mapped_column(String(64))


class ComponentCapability(SemesterRecord):
    __tablename__ = "component_capabilities"
    __table_args__ = (
        tenant_link(
            "session_components", "semester_id", "component_id", target=("semester_id", "id")
        ),
        tenant_key("semester_id", "component_id", "capability"),
    )
    component_id: Mapped[UUID]
    capability: Mapped[str] = mapped_column(String(64))


class FacilityWindow(SemesterRecord):
    __tablename__ = "facility_windows"
    __table_args__ = (
        tenant_link("semesters", "semester_id"),
        tenant_link("teaching_spaces", "space_id"),
        tenant_link("shared_resources", "resource_id"),
        CheckConstraint("num_nonnulls(space_id, resource_id) = 1", name="subject"),
        CheckConstraint("starts_at < ends_at", name="interval"),
        CheckConstraint("kind IN ('available', 'closed')", name="kind"),
        Index("ix_facility_windows_lookup", "tenant_id", "semester_id"),
    )
    space_id: Mapped[UUID | None]
    resource_id: Mapped[UUID | None]
    kind: Mapped[str] = mapped_column(String(16))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SemesterSnapshot(Base):
    __tablename__ = "semester_snapshots"
    __table_args__ = (
        tenant_key("semester_id", "id"),
        tenant_key("semester_id", "digest"),
        tenant_link("semesters", "semester_id"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("universities.id", ondelete="RESTRICT"))
    semester_id: Mapped[UUID]
    digest: Mapped[str] = mapped_column(String(64))
    schema_version: Mapped[int]
    payload: Mapped[dict[str, JsonValue]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("auth_accounts.id", ondelete="RESTRICT"))


class ScheduleRevision(Base):
    __tablename__ = "schedule_revisions"
    __table_args__ = (
        tenant_key("semester_id", "id"),
        tenant_link(
            "semester_snapshots", "semester_id", "snapshot_id", target=("semester_id", "id")
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("universities.id", ondelete="RESTRICT"))
    semester_id: Mapped[UUID]
    snapshot_id: Mapped[UUID]
    placements: Mapped[list[JsonValue]] = mapped_column(JSONB)
    validation: Mapped[dict[str, JsonValue]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("auth_accounts.id", ondelete="RESTRICT"))


class ScheduleLock(SemesterRecord):
    __tablename__ = "schedule_locks"
    __table_args__ = (
        tenant_link(
            "schedule_revisions",
            "semester_id",
            "schedule_revision_id",
            target=("semester_id", "id"),
        ),
        tenant_link(
            "teaching_occurrences", "semester_id", "occurrence_id", target=("semester_id", "id")
        ),
        CheckConstraint("lock_time OR lock_room", name="locked_fields"),
        Index(
            "uq_schedule_locks_active_occurrence",
            "tenant_id",
            "semester_id",
            "occurrence_id",
            unique=True,
            postgresql_where=text("archived_at IS NULL"),
        ),
    )
    schedule_revision_id: Mapped[UUID]
    occurrence_id: Mapped[UUID]
    lock_time: Mapped[bool]
    lock_room: Mapped[bool]
