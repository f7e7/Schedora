from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, ForeignKeyConstraint, UniqueConstraint
from sqlalchemy.orm import Mapped, declared_attr, mapped_column

from schedora.database import Base


class VersionedRecord(Base):
    __abstract__ = True

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    revision: Mapped[int] = mapped_column(default=1, server_default="1")
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    @declared_attr.directive
    def __mapper_args__(cls) -> dict[str, object]:
        return {"version_id_col": cls.revision}


class TenantRecord(VersionedRecord):
    __abstract__ = True

    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("universities.id", ondelete="RESTRICT"))


class SemesterRecord(TenantRecord):
    __abstract__ = True

    semester_id: Mapped[UUID]


def tenant_key(*columns: str, nulls_not_distinct: bool = False) -> UniqueConstraint:
    if nulls_not_distinct:
        return UniqueConstraint("tenant_id", *columns, postgresql_nulls_not_distinct=True)
    return UniqueConstraint("tenant_id", *columns)


def tenant_link(
    table: str, *columns: str, target: tuple[str, ...] = ("id",)
) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ("tenant_id", *columns),
        (f"{table}.tenant_id", *(f"{table}.{column}" for column in target)),
        ondelete="RESTRICT",
    )
