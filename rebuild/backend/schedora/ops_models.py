from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, String, text
from sqlalchemy.orm import Mapped, mapped_column

from schedora.database import Base


class RetentionRun(Base):
    __tablename__ = "ops_retention_runs"

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))
    resource: Mapped[str] = mapped_column(String(32))
    policy_reference: Mapped[str] = mapped_column(String(120))
    database_actor: Mapped[str] = mapped_column(String(63))
    cutoff: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    executed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    removed: Mapped[int]
