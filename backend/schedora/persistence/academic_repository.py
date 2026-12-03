from typing import TypeVar
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from schedora.domains.academic.rules import AcademicError
from schedora.persistence.models.academic import University
from schedora.persistence.models.base import EditableRow, TenantRow

Row = TypeVar("Row", bound=TenantRow)


class AcademicRepository:
    """Scoped persistence within a caller-owned tenant transaction."""

    def __init__(self, session: Session, tenant_id: UUID) -> None:
        self.session = session
        self.tenant_id = tenant_id

    def get(self, model: type[Row], record_id: UUID, *, lock: bool = False) -> Row | None:
        query = select(model).where(model.tenant_id == self.tenant_id, model.id == record_id)
        return self.session.scalar(query.with_for_update() if lock else query)

    def require(self, model: type[Row], record_id: UUID, *, lock: bool = False) -> Row:
        row = self.get(model, record_id, lock=lock)
        if row is None or (isinstance(row, EditableRow) and row.archived_at is not None):
            raise AcademicError(f"{model.__name__} is unavailable in this university")
        return row

    def add(self, row: Row) -> Row:
        if row.tenant_id != self.tenant_id:
            raise AcademicError("record does not belong to this university")
        self.session.add(row)
        self.session.flush()
        return row

    def university(self) -> University:
        university = self.session.scalar(select(University).where(University.id == self.tenant_id))
        if university is None or university.archived_at is not None:
            raise AcademicError("university is unavailable")
        return university
