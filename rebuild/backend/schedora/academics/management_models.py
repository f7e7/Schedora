from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Index, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from schedora.database import Base


class AcademicChange(Base):
    __tablename__ = "academic_changes"
    __table_args__ = (Index("ix_academic_changes_tenant_at", "tenant_id", "created_at"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("universities.id", ondelete="RESTRICT"))
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("auth_accounts.id", ondelete="RESTRICT"))
    catalog: Mapped[str] = mapped_column(String(48))
    record_id: Mapped[UUID]
    action: Mapped[str] = mapped_column(String(12))
    record_revision: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class BulkPreview(Base):
    __tablename__ = "academic_bulk_previews"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("universities.id", ondelete="RESTRICT"))
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("auth_accounts.id", ondelete="RESTRICT"))
    digest: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WorkbookReport(Base):
    __tablename__ = "academic_workbook_reports"
    __table_args__ = (
        Index("ix_academic_workbook_reports_owner_expiry", "tenant_id", "actor_id", "expires_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("universities.id", ondelete="RESTRICT"))
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("auth_accounts.id", ondelete="RESTRICT"))
    template: Mapped[str] = mapped_column(String(48))
    issues: Mapped[list[dict[str, object]]] = mapped_column(JSONB)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
