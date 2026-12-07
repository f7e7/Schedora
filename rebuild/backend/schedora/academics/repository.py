from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from schedora.academics.base import TenantRecord


class AcademicRecordNotFound(LookupError):
    pass


class AcademicRepository:
    def __init__(self, session: Session, tenant_id: UUID) -> None:
        self.session = session
        self.tenant_id = tenant_id

    def require[Record: TenantRecord](
        self, model: type[Record], record_id: UUID, *, lock: bool = False
    ) -> Record:
        statement = select(model).where(
            model.id == record_id,
            model.tenant_id == self.tenant_id,
            model.archived_at.is_(None),
        )
        if lock:
            statement = statement.with_for_update()
        record = self.session.scalar(statement)
        if record is None:
            raise AcademicRecordNotFound(model.__tablename__)
        return record

    def add[Record: TenantRecord](self, record: Record) -> Record:
        if record.tenant_id != self.tenant_id:
            raise ValueError("record belongs to a different university")
        self.session.add(record)
        self.session.flush()
        return record
