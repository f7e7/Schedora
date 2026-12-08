from datetime import datetime
from uuid import UUID, uuid4

from pydantic import JsonValue
from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from schedora.academics.base import tenant_key, tenant_link
from schedora.database import Base


class IntegrationAccount(Base):
    __tablename__ = "integration_accounts"
    __table_args__ = (
        tenant_key("id"),
        tenant_link("departments", "department_id"),
        tenant_link("identity_grants", "owner_grant_id"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID]
    owner_grant_id: Mapped[UUID]
    department_id: Mapped[UUID | None]
    label: Mapped[str] = mapped_column(String(120))
    token_digest: Mapped[str] = mapped_column(String(64), unique=True)
    catalogs: Mapped[list[str]] = mapped_column(JSONB)
    actions: Mapped[list[str]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_by: Mapped[UUID | None] = mapped_column(
        ForeignKey("auth_accounts.id", ondelete="RESTRICT")
    )


class IntegrationOperation(Base):
    __tablename__ = "integration_operations"
    __table_args__ = (
        tenant_key("integration_id", "request_key"),
        tenant_link("integration_accounts", "integration_id"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID]
    integration_id: Mapped[UUID]
    request_key: Mapped[str] = mapped_column(String(96))
    request_digest: Mapped[str] = mapped_column(String(64))
    catalog: Mapped[str] = mapped_column(String(48))
    action: Mapped[str] = mapped_column(String(16))
    record_id: Mapped[UUID | None]
    status: Mapped[int]
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_field: Mapped[str | None] = mapped_column(String(64))
    response: Mapped[dict[str, JsonValue] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
