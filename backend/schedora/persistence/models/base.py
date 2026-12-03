from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, ForeignKeyConstraint, UniqueConstraint, func, text
from sqlalchemy.orm import Mapped, declared_attr, mapped_column

from schedora.persistence.database import Base


def tenant_key(*columns: str) -> UniqueConstraint:
    return UniqueConstraint("tenant_id", *columns)


def tenant_fk(table: str, *columns: str, target: tuple[str, ...] = ("id",)) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ("tenant_id", *columns),
        (f"{table}.tenant_id", *(f"{table}.{column}" for column in target)),
        ondelete="RESTRICT",
    )


class TenantRow(Base):
    __abstract__ = True

    tenant_id: Mapped[UUID] = mapped_column(
        ForeignKey("universities.id", ondelete="RESTRICT"), primary_key=True
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)


class ArchivedVersion:
    row_version: Mapped[int] = mapped_column(server_default=text("1"))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    @declared_attr.directive
    def __mapper_args__(cls) -> dict[str, object]:
        return {"version_id_col": cls.row_version}


class EditableRow(ArchivedVersion, TenantRow):
    __abstract__ = True


class RecordedAt:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
