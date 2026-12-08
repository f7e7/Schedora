from datetime import datetime
from uuid import UUID, uuid4

from pydantic import JsonValue
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from schedora.academics.base import tenant_key, tenant_link
from schedora.database import Base


class Publication(Base):
    __tablename__ = "schedule_publications"
    __table_args__ = (
        tenant_key("semester_id", "id"),
        tenant_key("semester_id", "previous_id", nulls_not_distinct=True),
        tenant_key("semester_id", "revision_id"),
        tenant_link(
            "schedule_publications", "semester_id", "previous_id", target=("semester_id", "id")
        ),
        tenant_link(
            "presidential_submissions",
            "semester_id",
            "submission_id",
            "revision_id",
            target=("semester_id", "id", "revision_id"),
        ),
        tenant_link(
            "presidential_decisions",
            "semester_id",
            "submission_id",
            "decision_id",
            "decision_action",
            target=("semester_id", "submission_id", "id", "action"),
        ),
        CheckConstraint("decision_action = 'approve'", name="approved"),
        CheckConstraint("previous_id IS NULL OR previous_id <> id", name="not_self"),
        CheckConstraint(
            "(validation->'valid' = 'true'::jsonb "
            "AND validation->'complete' = 'true'::jsonb "
            "AND validation->'within_negotiable_budget' = 'true'::jsonb) IS TRUE",
            name="valid_evidence",
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID]
    semester_id: Mapped[UUID]
    previous_id: Mapped[UUID | None]
    submission_id: Mapped[UUID]
    revision_id: Mapped[UUID]
    decision_id: Mapped[UUID]
    decision_action: Mapped[str] = mapped_column(String(24))
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("auth_accounts.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    policy_evidence: Mapped[dict[str, JsonValue]] = mapped_column(JSONB)
    validation: Mapped[dict[str, JsonValue]] = mapped_column(JSONB)


class Amendment(Base):
    __tablename__ = "publication_amendments"
    __table_args__ = (
        tenant_key("semester_id", "revision_id"),
        tenant_link(
            "schedule_publications", "semester_id", "publication_id", target=("semester_id", "id")
        ),
        tenant_link(
            "schedule_revisions", "semester_id", "revision_id", target=("semester_id", "id")
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID]
    semester_id: Mapped[UUID]
    publication_id: Mapped[UUID]
    revision_id: Mapped[UUID]
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("auth_accounts.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str] = mapped_column(String(1000))
    affected: Mapped[list[JsonValue]] = mapped_column(JSONB)


class Notification(Base):
    __tablename__ = "publication_notifications"
    __table_args__ = (
        tenant_key("publication_id", "membership_id", "channel"),
        tenant_link(
            "schedule_publications", "semester_id", "publication_id", target=("semester_id", "id")
        ),
        tenant_link("identity_memberships", "membership_id"),
        CheckConstraint("channel = 'in_app'", name="channel"),
        CheckConstraint("num_nonnulls(professor_id, student_id) > 0", name="recipient"),
        CheckConstraint("status IN ('pending', 'delivered', 'failed', 'excluded')", name="status"),
        Index("ix_publication_notifications_dispatch", "tenant_id", "status", "available_at"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID]
    semester_id: Mapped[UUID]
    publication_id: Mapped[UUID]
    membership_id: Mapped[UUID]
    channel: Mapped[str] = mapped_column(String(16))
    professor_id: Mapped[UUID | None]
    student_id: Mapped[UUID | None]
    status: Mapped[str] = mapped_column(String(16))
    attempts: Mapped[int]
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failure: Mapped[str | None] = mapped_column(String(64))
