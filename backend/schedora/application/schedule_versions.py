from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import cast
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from schedora.application.jobs import TenantContext
from schedora.application.snapshot_service import canonical_value
from schedora.domains.academic.rules import AcademicConflict, AcademicError
from schedora.persistence.academic_repository import AcademicRepository
from schedora.persistence.database import Database
from schedora.persistence.models.academic import Semester
from schedora.persistence.models.resources import Space
from schedora.persistence.models.scheduling import (
    InputSnapshot,
    ScheduleAssignment,
    ScheduleVersion,
    TeachingOccurrence,
)


@dataclass(frozen=True)
class Placement:
    occurrence_id: UUID
    starts_at: datetime
    ends_at: datetime
    space_id: UUID | None


class ScheduleVersions:
    def __init__(self, database: Database) -> None:
        self.database = database

    def create_draft(
        self, tenant: TenantContext, snapshot_id: UUID, kind: str, *, parent_id: UUID | None = None
    ) -> UUID:
        if kind not in {"complete", "partial", "scenario"}:
            raise AcademicError("invalid version kind")
        tenant_id = tenant.tenant_id
        with self.database.tenant_transaction(tenant_id) as session:
            repo = AcademicRepository(session, tenant_id)
            repo.university()
            snapshot = repo.require(InputSnapshot, snapshot_id)
            semester = repo.require(Semester, snapshot.semester_id, lock=True)
            if parent_id is not None:
                parent = repo.require(ScheduleVersion, parent_id)
                if parent.semester_id != semester.id:
                    raise AcademicError("parent belongs to a different semester")
            latest = session.scalar(
                select(func.max(ScheduleVersion.revision)).where(
                    ScheduleVersion.tenant_id == tenant_id,
                    ScheduleVersion.semester_id == semester.id,
                )
            )
            return repo.add(
                ScheduleVersion(
                    tenant_id=tenant_id,
                    semester_id=semester.id,
                    input_snapshot_id=snapshot_id,
                    revision=(latest or 0) + 1,
                    parent_id=parent_id,
                    kind=kind,
                    created_by=tenant.actor_id,
                )
            ).id

    def add_placement(
        self, tenant: TenantContext, version_id: UUID, placement: Placement, expected_version: int
    ) -> UUID:
        tenant_id = tenant.tenant_id
        with self.database.tenant_transaction(tenant_id) as session:
            repo = AcademicRepository(session, tenant_id)
            version = repo.require(ScheduleVersion, version_id, lock=True)
            self._editable(version, expected_version)
            occurrence = repo.require(TeachingOccurrence, placement.occurrence_id)
            if occurrence.semester_id != version.semester_id:
                raise AcademicError("occurrence belongs to a different semester")
            snapshot = repo.require(InputSnapshot, version.input_snapshot_id)
            dated = self._snapshot_record(snapshot, "teaching_occurrences", occurrence.id)
            calendar = self._snapshot_record(
                snapshot, "instructional_calendars", occurrence.calendar_id
            )
            if (
                dated["component_id"] != str(occurrence.component_id)
                or dated["calendar_id"] != str(occurrence.calendar_id)
                or dated["academic_date"] != canonical_value(occurrence.academic_date)
                or dated["contact_minutes"] != occurrence.contact_minutes
            ):
                raise AcademicConflict("occurrence changed since this version's snapshot")
            if placement.space_id is not None:
                repo.require(Space, placement.space_id)
                self._snapshot_record(snapshot, "spaces", placement.space_id)
            if placement.starts_at.utcoffset() is None or placement.ends_at.utcoffset() is None:
                raise AcademicError("placements require timezone-aware timestamps")
            starts_at = placement.starts_at.astimezone(UTC)
            ends_at = placement.ends_at.astimezone(UTC)
            if (
                starts_at.astimezone(ZoneInfo(str(calendar["timezone"]))).date()
                != occurrence.academic_date
            ):
                raise AcademicError("placement must start on the occurrence's academic date")
            if ends_at - starts_at != timedelta(minutes=occurrence.contact_minutes):
                raise AcademicError("placement must preserve occurrence contact minutes")
            # Changes to children advance the revision token held by the editor.
            version.row_version += 1
            return repo.add(
                ScheduleAssignment(
                    tenant_id=tenant_id,
                    semester_id=version.semester_id,
                    schedule_version_id=version_id,
                    component_id=occurrence.component_id,
                    occurrence_id=occurrence.id,
                    space_id=placement.space_id,
                    starts_at=starts_at,
                    ends_at=ends_at,
                )
            ).id

    def seal(self, tenant: TenantContext, version_id: UUID, expected_version: int) -> None:
        with self.database.tenant_transaction(tenant.tenant_id) as session:
            repo = AcademicRepository(session, tenant.tenant_id)
            version = repo.require(ScheduleVersion, version_id, lock=True)
            self._editable(version, expected_version)
            version.sealed_at = datetime.now(UTC)

    @staticmethod
    def _snapshot_record(snapshot: InputSnapshot, table: str, record_id: UUID) -> dict[str, object]:
        tables = cast(dict[str, list[dict[str, object]]], snapshot.payload["tables"])
        for row in tables[table]:
            if row["id"] == str(record_id) and row["archived_at"] is None:
                return row
        raise AcademicError("record is unavailable in this version's snapshot")

    @staticmethod
    def _editable(version: ScheduleVersion, expected_version: int) -> None:
        if version.sealed_at is not None:
            raise AcademicConflict("schedule version is sealed")
        if version.row_version != expected_version:
            raise AcademicConflict("schedule version changed")
