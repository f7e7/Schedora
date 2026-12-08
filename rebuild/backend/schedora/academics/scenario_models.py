from datetime import datetime
from uuid import UUID, uuid4

from pydantic import JsonValue
from sqlalchemy import DateTime, ForeignKey, Index, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from schedora.academics.base import tenant_link
from schedora.database import Base


class ScheduleScenario(Base):
    __tablename__ = "schedule_scenarios"
    __table_args__ = (
        tenant_link(
            "schedule_revisions", "semester_id", "revision_id", target=("semester_id", "id")
        ),
        tenant_link(
            "semester_snapshots", "semester_id", "snapshot_id", target=("semester_id", "id")
        ),
        tenant_link(
            "semester_snapshots", "semester_id", "prepared_id", target=("semester_id", "id")
        ),
        Index("ix_schedule_scenarios_expiry", "tenant_id", "semester_id", "expires_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("universities.id", ondelete="RESTRICT"))
    semester_id: Mapped[UUID]
    revision_id: Mapped[UUID]
    snapshot_id: Mapped[UUID]
    prepared_id: Mapped[UUID]
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("auth_accounts.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    spec: Mapped[dict[str, JsonValue]] = mapped_column(JSONB)
    scenario_input: Mapped[dict[str, JsonValue]] = mapped_column(JSONB)
    scenario_digest: Mapped[str] = mapped_column(String(64))
    evidence: Mapped[dict[str, JsonValue] | None] = mapped_column(JSONB(none_as_null=True))
