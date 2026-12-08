import hashlib
from datetime import UTC, datetime, time, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from schedora.academics import schedule_models as m
from schedora.academics.calendar_service import CalendarService
from schedora.academics.catalog import Department, Professor, Semester
from schedora.academics.corrections import CorrectionRequest, recommend
from schedora.academics.group_counts import require
from schedora.academics.management_models import AcademicChange
from schedora.academics.recommendation_models import CorrectionEvidence
from schedora.academics.schedule_contract import (
    Candidate,
    InstructorPeriod,
    InstructorReplacement,
    LockCommand,
    Placement,
    Snapshot,
)
from schedora.academics.schedule_validator import validate
from schedora.academics.snapshot_capture import Capture
from schedora.academics.solver_models import SchedulingAlternative, SchedulingJob
from schedora.academics.teaching import Offering, Section, SessionComponent, TeachingAssignment
from schedora.academics.validation import InputError
from schedora.identity.access import UNIVERSITY_SCOPE, Access
from schedora.identity.auth import Principal
from schedora.identity.policy import Permission, Role, Scope


class ScheduleService:
    def __init__(self, access: Access) -> None:
        self.access = access

    def _authorize(
        self,
        session: Session,
        principal: Principal,
        tenant: UUID,
        permission: Permission,
        scope: Scope = UNIVERSITY_SCOPE,
    ) -> None:
        if not self.access._allowed(session, tenant, principal.account_id, permission, scope):
            raise InputError(404, "not_found")

    @staticmethod
    def _snapshot(session: Session, tenant: UUID, term: UUID, key: UUID) -> m.SemesterSnapshot:
        row = session.get(m.SemesterSnapshot, key)
        if row is None or row.tenant_id != tenant or row.semester_id != term:
            raise InputError(404, "not_found")
        return row

    @staticmethod
    def _revision(session: Session, tenant: UUID, term: UUID, key: UUID) -> m.ScheduleRevision:
        row = session.get(m.ScheduleRevision, key)
        if row is None or row.tenant_id != tenant or row.semester_id != term:
            raise InputError(404, "not_found")
        return row

    @staticmethod
    def _view(row: m.SemesterSnapshot) -> dict[str, object]:
        return {
            "id": row.id,
            "digest": row.digest,
            "created_at": row.created_at,
            "inputs": row.payload,
        }

    def capture(self, principal: Principal, tenant: UUID, term: UUID) -> dict[str, object]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            self.access._with_university_lock(session, tenant)
            self._authorize(session, principal, tenant, Permission.SCHEDULE_WRITE)
            semester = require(session, tenant, Semester, term)
            snapshot = Capture(session, tenant, semester).inputs(CalendarService(self.access))
            digest = snapshot.digest()
            row = session.scalar(
                select(m.SemesterSnapshot).where(
                    m.SemesterSnapshot.tenant_id == tenant,
                    m.SemesterSnapshot.semester_id == term,
                    m.SemesterSnapshot.digest == digest,
                )
            )
            if row is None:
                row = m.SemesterSnapshot(
                    tenant_id=tenant,
                    semester_id=term,
                    digest=digest,
                    schema_version=snapshot.schema_version,
                    payload=snapshot.model_dump(mode="json"),
                    created_at=datetime.now(UTC),
                    actor_id=principal.account_id,
                )
                session.add(row)
                session.flush()
            return self._view(row)

    def read(self, principal: Principal, tenant: UUID, term: UUID, key: UUID) -> dict[str, object]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            self._authorize(session, principal, tenant, Permission.SCHEDULE_READ)
            return self._view(self._snapshot(session, tenant, term, key))

    def submit(
        self, principal: Principal, tenant: UUID, term: UUID, key: UUID, body: Candidate
    ) -> dict[str, object]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            self.access._with_university_lock(session, tenant)
            self._authorize(session, principal, tenant, Permission.SCHEDULE_WRITE)
            row = self._snapshot(session, tenant, term, key)
            snapshot = Snapshot.model_validate(row.payload)
            report = validate(snapshot, body)
            if report.snapshot_digest != row.digest:
                raise InputError(409, "snapshot_digest_mismatch")
            revision = m.ScheduleRevision(
                tenant_id=tenant,
                semester_id=term,
                snapshot_id=key,
                actor_id=principal.account_id,
                placements=[item.model_dump(mode="json") for item in body.placements],
                validation=report.model_dump(mode="json"),
                created_at=datetime.now(UTC),
            )
            session.add(revision)
            session.flush()
            return self._revision_view(revision)

    @staticmethod
    def _revision_view(row: m.ScheduleRevision) -> dict[str, object]:
        return {
            "id": row.id,
            "snapshot_id": row.snapshot_id,
            "placements": row.placements,
            "validation": row.validation,
            "created_at": row.created_at,
        }

    def revision(
        self, principal: Principal, tenant: UUID, term: UUID, key: UUID
    ) -> dict[str, object]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            self._authorize(session, principal, tenant, Permission.SCHEDULE_READ)
            revision = self._revision(session, tenant, term, key)
            self._authorize_job_revision(session, principal, tenant, revision, Permission.AUDIT)
            return self._revision_view(revision)

    @staticmethod
    def _correction_view(row: CorrectionEvidence) -> dict[str, object]:
        return {
            "id": row.id,
            "revision_id": row.revision_id,
            "original_snapshot_id": row.original_id,
            "verification_snapshot_id": row.verification_id,
            "evidence": row.evidence,
            "created_at": row.created_at,
        }

    def recommend(
        self, principal: Principal, tenant: UUID, term: UUID, key: UUID, body: CorrectionRequest
    ) -> dict[str, object]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            self._authorize(session, principal, tenant, Permission.SCHEDULE_WRITE)
            revision = self._revision(session, tenant, term, key)
            self._authorize_job_revision(session, principal, tenant, revision, Permission.MEMBERS)
            original = self._snapshot(session, tenant, term, revision.snapshot_id)
            verification = self._snapshot(
                session,
                tenant,
                term,
                body.verification_snapshot_id or original.id,
            )
            before = Snapshot.model_validate(original.payload)
            after = Snapshot.model_validate(verification.payload)
            if before.digest() != original.digest or after.digest() != verification.digest:
                raise InputError(409, "snapshot_digest_mismatch")
            baseline = [Placement.model_validate(item) for item in revision.placements]
            original_id, verification_id = original.id, verification.id

        result = recommend(before, after, baseline, body)
        with self.access.db.tenant_transaction(tenant) as session:
            self.access._with_university_lock(session, tenant)
            self._authorize(session, principal, tenant, Permission.SCHEDULE_WRITE)
            revision = self._revision(session, tenant, term, key)
            self._authorize_job_revision(session, principal, tenant, revision, Permission.MEMBERS)
            record = CorrectionEvidence(
                tenant_id=tenant,
                semester_id=term,
                revision_id=key,
                original_id=original_id,
                verification_id=verification_id,
                actor_id=principal.account_id,
                created_at=datetime.now(UTC),
                evidence=result.model_dump(mode="json"),
            )
            session.add(record)
            session.flush()
            return self._correction_view(record)

    def recommendation(
        self, principal: Principal, tenant: UUID, term: UUID, key: UUID
    ) -> dict[str, object]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            self._authorize(session, principal, tenant, Permission.SCHEDULE_READ)
            result = session.get(CorrectionEvidence, key)
            if result is None or result.tenant_id != tenant or result.semester_id != term:
                raise InputError(404, "not_found")
            revision = self._revision(session, tenant, term, result.revision_id)
            self._authorize_job_revision(session, principal, tenant, revision, Permission.AUDIT)
            if result.actor_id != principal.account_id and not any(
                self.access._allowed(
                    session, tenant, principal.account_id, permission, UNIVERSITY_SCOPE
                )
                for permission in (Permission.MEMBERS, Permission.AUDIT)
            ):
                raise InputError(404, "not_found")
            return self._correction_view(result)

    def _authorize_job_revision(
        self,
        session: Session,
        principal: Principal,
        tenant: UUID,
        revision: m.ScheduleRevision,
        oversight: Permission,
    ) -> None:
        linked_job = session.scalar(
            select(SchedulingJob.id)
            .where(
                SchedulingJob.tenant_id == tenant,
                SchedulingJob.revision_id == revision.id,
            )
            .limit(1)
        )
        if linked_job is None:
            linked_job = session.scalar(
                select(SchedulingAlternative.job_id)
                .where(
                    SchedulingAlternative.tenant_id == tenant,
                    SchedulingAlternative.revision_id == revision.id,
                )
                .limit(1)
            )
        if linked_job is not None and revision.actor_id != principal.account_id:
            self._authorize(session, principal, tenant, oversight)

    def lock(
        self, principal: Principal, tenant: UUID, term: UUID, body: LockCommand
    ) -> dict[str, object]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            self.access._with_university_lock(session, tenant)
            self._authorize(session, principal, tenant, Permission.SCHEDULE_WRITE)
            revision = self._revision(session, tenant, term, body.revision_id)
            self._authorize_job_revision(session, principal, tenant, revision, Permission.MEMBERS)
            if not all(
                revision.validation.get(k) is True
                for k in ("valid", "complete", "within_negotiable_budget")
            ):
                raise InputError(409, "invalid_lock_source")
            if not any(
                Placement.model_validate(p).occurrence_id == body.occurrence_id
                for p in revision.placements
            ):
                raise InputError(404, "not_found")
            current = Capture(session, tenant, require(session, tenant, Semester, term)).inputs(
                CalendarService(self.access)
            )
            anchor = self._snapshot(session, tenant, term, revision.snapshot_id)
            if current.digest() != anchor.digest:
                raise InputError(409, "lock_snapshot_stale")
            row = m.ScheduleLock(
                tenant_id=tenant,
                semester_id=term,
                occurrence_id=body.occurrence_id,
                schedule_revision_id=revision.id,
                lock_time=body.lock_time,
                lock_room=body.lock_room,
            )
            session.add(row)
            session.flush()
            session.add(
                AcademicChange(
                    tenant_id=tenant,
                    actor_id=principal.account_id,
                    catalog="schedule_locks",
                    record_id=row.id,
                    action="create",
                    record_revision=row.revision,
                    created_at=datetime.now(UTC),
                )
            )
            return {"id": row.id, **body.model_dump()}

    @staticmethod
    def _windows(
        session: Session, tenant: UUID, term: UUID, professor: UUID
    ) -> list[m.InstructorWindow]:
        return list(
            session.scalars(
                select(m.InstructorWindow)
                .where(
                    m.InstructorWindow.tenant_id == tenant,
                    m.InstructorWindow.semester_id == term,
                    m.InstructorWindow.professor_id == professor,
                    m.InstructorWindow.archived_at.is_(None),
                )
                .order_by(
                    m.InstructorWindow.kind,
                    m.InstructorWindow.starts_at,
                    m.InstructorWindow.ends_at,
                    m.InstructorWindow.id,
                )
            )
        )

    @staticmethod
    def _instructor_view(rows: list[m.InstructorWindow]) -> dict[str, object]:
        digest = hashlib.sha256("|".join(f"{r.id}:{r.revision}" for r in rows).encode()).hexdigest()
        return {
            "digest": digest,
            "windows": [InstructorPeriod.model_validate(row, from_attributes=True) for row in rows],
        }

    def own_windows(
        self,
        principal: Principal,
        tenant: UUID,
        term: UUID,
        command: InstructorReplacement | None = None,
    ) -> dict[str, object]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            if command is not None:
                self.access._with_university_lock(session, tenant)
            member = self.access._member(session, tenant, principal.account_id)
            if (
                member is None
                or member.professor_id is None
                or not any(
                    grant.role == Role.PROFESSOR.value
                    for grant in self.access._grants(session, member)
                )
            ):
                raise InputError(404, "not_found")
            professor = require(session, tenant, Professor, member.professor_id)
            semester = require(session, tenant, Semester, term)
            rows = self._windows(session, tenant, term, professor.id)
            view = self._instructor_view(rows)
            if command is None:
                return view
            if view["digest"] != command.expected_digest:
                raise InputError(409, "stale_availability")
            lows = datetime.combine(semester.starts_on, time.min, UTC) - timedelta(days=1)
            highs = datetime.combine(semester.ends_on, time.min, UTC) + timedelta(days=2)
            payload = sorted(command.windows, key=lambda w: (w.kind, w.starts_at, w.ends_at))
            if any(w.starts_at < lows or w.ends_at > highs for w in payload):
                raise InputError(422, "availability_outside_semester")
            if len({(w.kind, w.starts_at, w.ends_at) for w in payload}) != len(payload):
                raise InputError(422, "duplicate_availability")
            if view["windows"] == payload:
                return view
            now = datetime.now(UTC)
            for row in rows:
                row.archived_at = now
            for window in payload:
                session.add(
                    m.InstructorWindow(
                        tenant_id=tenant,
                        semester_id=term,
                        professor_id=professor.id,
                        **window.model_dump(),
                    )
                )
            session.add(
                AcademicChange(
                    tenant_id=tenant,
                    actor_id=principal.account_id,
                    catalog="instructor_windows",
                    record_id=professor.id,
                    action="update",
                    record_revision=semester.revision,
                    created_at=now,
                )
            )
            session.flush()
            return self._instructor_view(self._windows(session, tenant, term, professor.id))

    def assignment_windows(
        self, principal: Principal, tenant: UUID, term: UUID, assignment_id: UUID
    ) -> dict[str, object]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            assignment = require(session, tenant, TeachingAssignment, assignment_id)
            if assignment.semester_id != term:
                raise InputError(404, "not_found")
            component = require(session, tenant, SessionComponent, assignment.component_id)
            section = require(session, tenant, Section, component.section_id)
            offering = require(session, tenant, Offering, section.offering_id)
            department = require(session, tenant, Department, offering.department_id)
            scope = Scope(
                campus_id=offering.campus_id,
                faculty_id=department.faculty_id,
                department_id=department.id,
            )
            self._authorize(session, principal, tenant, Permission.SCHEDULE_READ, scope)
            return {
                "assignment_id": assignment.id,
                "windows": [
                    InstructorPeriod.model_validate(row, from_attributes=True)
                    for row in self._windows(session, tenant, term, assignment.professor_id)
                ],
            }
