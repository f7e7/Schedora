import hashlib
from datetime import UTC, datetime, time, timedelta
from uuid import UUID

from pydantic import JsonValue
from sqlalchemy import select
from sqlalchemy.orm import Session

from schedora.academics import schedule_models as m
from schedora.academics.calendar_service import CalendarService
from schedora.academics.catalog import Department, Professor, Semester
from schedora.academics.corrections import CorrectionRequest, input_changes, recommend
from schedora.academics.group_counts import require
from schedora.academics.management_models import AcademicChange
from schedora.academics.recommendation_models import CorrectionEvidence
from schedora.academics.schedule_contract import (
    Candidate,
    DraftEditCommand,
    InstructorPeriod,
    InstructorReplacement,
    LockCommand,
    Placement,
    Snapshot,
    instructor_ids,
    resource_allocation,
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
            return self._view(self._store_snapshot(session, tenant, term, principal, snapshot))

    @staticmethod
    def _store_snapshot(
        session: Session, tenant: UUID, term: UUID, principal: Principal, snapshot: Snapshot
    ) -> m.SemesterSnapshot:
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
        return row

    def _current_snapshot(self, session: Session, tenant: UUID, term: UUID) -> Snapshot:
        return Capture(session, tenant, require(session, tenant, Semester, term)).inputs(
            CalendarService(self.access)
        )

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
        if revision.actor_id == principal.account_id:
            return
        edited = session.scalar(
            select(m.DraftRevisionEvent.id).where(
                m.DraftRevisionEvent.tenant_id == tenant,
                m.DraftRevisionEvent.revision_id == revision.id,
            )
        )
        if linked_job is not None or edited is not None:
            self._authorize(session, principal, tenant, oversight)

    @staticmethod
    def _lock_view(row: m.ScheduleLock) -> dict[str, JsonValue]:
        return {
            "id": str(row.id),
            "occurrence_id": str(row.occurrence_id),
            "revision_id": str(row.schedule_revision_id),
            "revision": row.revision,
            "owner_id": str(row.owner_id) if row.owner_id else None,
            "reason": row.reason,
            "updated_at": row.updated_at.isoformat() if row.updated_at else None,
            "lock_time": row.lock_time,
            "lock_room": row.lock_room,
            "lock_occurrence": row.lock_occurrence,
            "lock_instructor": row.lock_instructor,
            "lock_resources": row.lock_resources,
            "active": row.archived_at is None,
        }

    def lock(
        self, principal: Principal, tenant: UUID, term: UUID, body: LockCommand
    ) -> dict[str, JsonValue]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            self.access._with_university_lock(session, tenant)
            self._authorize(session, principal, tenant, Permission.SCHEDULE_WRITE)
            revision = self._revision(session, tenant, term, body.revision_id)
            self._authorize_job_revision(session, principal, tenant, revision, Permission.MEMBERS)
            row = session.scalar(
                select(m.ScheduleLock).where(
                    m.ScheduleLock.tenant_id == tenant,
                    m.ScheduleLock.semester_id == term,
                    m.ScheduleLock.occurrence_id == body.occurrence_id,
                    m.ScheduleLock.archived_at.is_(None),
                )
            )
            if row is not None and row.owner_id != principal.account_id:
                self._authorize(session, principal, tenant, Permission.MEMBERS)
            if (row.revision if row else 0) != (body.expected_revision or 0) or (
                row.id if row else None
            ) != body.expected_lock_id:
                raise InputError(409, "stale_lock_revision")
            previous = self._lock_view(row) if row else None
            timestamp = datetime.now(UTC)
            reason = body.reason or "legacy_api_request"
            if body.action == "release":
                if row is None or row.schedule_revision_id != revision.id:
                    raise InputError(409, "stale_lock_revision")
                row.archived_at = timestamp
            else:
                self._check_lock_anchor(session, tenant, term, revision, body)
                if row is None:
                    row = m.ScheduleLock(
                        tenant_id=tenant,
                        semester_id=term,
                        occurrence_id=body.occurrence_id,
                        owner_id=principal.account_id,
                    )
                    session.add(row)
                row.schedule_revision_id = revision.id
                row.lock_time, row.lock_room = body.lock_time, body.lock_room
                row.lock_occurrence = body.lock_occurrence
                row.lock_instructor, row.lock_resources = body.lock_instructor, body.lock_resources
            row.reason, row.updated_at = reason, timestamp
            if row.owner_id is None:
                row.owner_id = principal.account_id
            session.flush()
            after = self._lock_view(row)
            session.add(
                m.ScheduleLockEvent(
                    tenant_id=tenant,
                    semester_id=term,
                    lock_id=row.id,
                    anchor_id=revision.id,
                    actor_id=principal.account_id,
                    revision=row.revision,
                    action=body.action,
                    reason=reason,
                    fields={"before": previous, "after": after},
                    created_at=timestamp,
                )
            )
            session.flush()
            return after

    def _check_lock_anchor(
        self,
        session: Session,
        tenant: UUID,
        term: UUID,
        revision: m.ScheduleRevision,
        body: LockCommand,
    ) -> None:
        self._require_edit_head(session, tenant, term, revision.id)
        current = self._current_snapshot(session, tenant, term)
        anchor = self._snapshot(session, tenant, term, revision.snapshot_id)
        original = Snapshot.model_validate(anchor.payload)
        placements = [Placement.model_validate(p) for p in revision.placements]
        if body.occurrence_id not in {p.occurrence_id for p in placements}:
            raise InputError(404, "not_found")
        previous_component = next(
            (
                entry.component_id
                for entry in original.obligations
                if entry.id == body.occurrence_id
            ),
            None,
        )
        active_component = next(
            (entry.component_id for entry in current.obligations if entry.id == body.occurrence_id),
            None,
        )
        before = next(
            (entry for entry in original.components if entry.id == previous_component), None
        )
        after = next((entry for entry in current.components if entry.id == active_component), None)
        if (
            before is None
            or after is None
            or before.id != after.id
            or (body.lock_instructor and instructor_ids(before) != instructor_ids(after))
            or (body.lock_resources and resource_allocation(before) != resource_allocation(after))
        ):
            raise InputError(409, "lock_snapshot_stale")
        # A replacement is explicit and versioned, so validate against every other lock.
        remaining = tuple(
            lock for lock in current.locks if lock.placement.occurrence_id != body.occurrence_id
        )
        report = validate(
            current.model_copy(update={"locks": remaining}), Candidate(placements=placements)
        )
        if not (report.valid and report.complete and report.within_negotiable_budget):
            raise InputError(409, "invalid_lock_source")

    @staticmethod
    def _require_edit_head(session: Session, tenant: UUID, term: UUID, parent: UUID) -> None:
        successor = session.scalar(
            select(m.DraftRevisionEvent.id).where(
                m.DraftRevisionEvent.tenant_id == tenant,
                m.DraftRevisionEvent.semester_id == term,
                m.DraftRevisionEvent.parent_id == parent,
            )
        )
        if successor is not None:
            raise InputError(409, "stale_draft_revision")

    def draft(self, principal: Principal, tenant: UUID, term: UUID, key: UUID) -> dict[str, object]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            self._authorize(session, principal, tenant, Permission.SCHEDULE_READ)
            revision = self._revision(session, tenant, term, key)
            self._authorize_job_revision(session, principal, tenant, revision, Permission.AUDIT)
            source = self._snapshot(session, tenant, term, revision.snapshot_id)
            locks = session.scalars(
                select(m.ScheduleLock)
                .where(
                    m.ScheduleLock.tenant_id == tenant,
                    m.ScheduleLock.semester_id == term,
                    m.ScheduleLock.archived_at.is_(None),
                )
                .order_by(m.ScheduleLock.occurrence_id)
            )
            event = m.DraftRevisionEvent
            ancestors = (
                select(event.id, event.parent_id)
                .where(
                    event.tenant_id == tenant, event.semester_id == term, event.revision_id == key
                )
                .cte(recursive=True)
            )
            ancestors = ancestors.union(
                select(event.id, event.parent_id)
                .join(ancestors, event.revision_id == ancestors.c.parent_id)
                .where(event.tenant_id == tenant, event.semester_id == term)
            )
            events = list(
                session.scalars(
                    select(event)
                    .where(
                        event.tenant_id == tenant,
                        event.semester_id == term,
                        (event.parent_id == key) | event.id.in_(select(ancestors.c.id)),
                    )
                    .order_by(event.created_at)
                )
            )
            return {
                **self._revision_view(revision),
                "snapshot_digest": source.digest,
                "locks": [self._lock_view(row) for row in locks],
                "history": [
                    {
                        "before_revision_id": row.parent_id,
                        "after_revision_id": row.revision_id,
                        "actor_id": row.actor_id,
                        "reason": row.reason,
                        "changes": row.changes,
                        "created_at": row.created_at,
                    }
                    for row in events
                ],
            }

    def edit(
        self,
        principal: Principal,
        tenant: UUID,
        term: UUID,
        parent_id: UUID,
        command: DraftEditCommand,
        *,
        save: bool,
    ) -> dict[str, object]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            self.access._with_university_lock(session, tenant)
            self._authorize(session, principal, tenant, Permission.SCHEDULE_WRITE)
            parent = self._revision(session, tenant, term, parent_id)
            self._authorize_job_revision(session, principal, tenant, parent, Permission.MEMBERS)
            self._require_edit_head(session, tenant, term, parent_id)
            anchor = self._snapshot(session, tenant, term, parent.snapshot_id)
            if command.expected_snapshot_digest != anchor.digest:
                raise InputError(409, "stale_draft_snapshot")
            before = Snapshot.model_validate(anchor.payload)
            after = self._current_snapshot(session, tenant, term)
            if command.verification_snapshot_id is not None:
                supplied = self._snapshot(session, tenant, term, command.verification_snapshot_id)
                if supplied.digest != after.digest():
                    raise InputError(409, "stale_verification_snapshot")
            # Permit pins to change independently of the academic input compatibility check.
            scope = ("locks", "revisions")
            before_inputs = before.model_copy(update={field: () for field in scope})
            after_inputs = after.model_copy(update={field: () for field in scope})
            changes: list[JsonValue] = []
            input_delta = input_changes(before_inputs, after_inputs)
            if input_delta is None:
                raise InputError(409, "draft_obligations_changed")
            if input_delta and command.verification_snapshot_id is None:
                raise InputError(409, "explicit_verification_snapshot_required")
            changes.extend(input_delta)
            previous = [Placement.model_validate(p) for p in parent.placements]
            placements = {p.occurrence_id: p for p in previous}
            occurrences = {row.id: row for row in after.obligations}
            if len(placements) != len(previous) or placements.keys() != occurrences.keys():
                raise InputError(409, "draft_requires_complete_placement_set")
            if len({item.occurrence_id for item in command.changes}) != len(command.changes):
                raise InputError(422, "duplicate_placement_edit")
            for edit in command.changes:
                original = placements.get(edit.occurrence_id)
                if original is None:
                    raise InputError(422, "unknown_placement_edit")
                occurrence = occurrences[edit.occurrence_id]
                start = edit.starts_at or original.starts_at
                modified = Placement(
                    occurrence_id=edit.occurrence_id,
                    space_id=edit.space_id or original.space_id,
                    starts_at=start,
                    ends_at=start + (occurrence.ends_at - occurrence.starts_at),
                )
                if modified != original:
                    placements[edit.occurrence_id] = modified
                    changes.append(
                        {
                            "occurrence_id": str(edit.occurrence_id),
                            "before": original.model_dump(mode="json"),
                            "after": modified.model_dump(mode="json"),
                        }
                    )
            candidate = Candidate(placements=list(placements.values()))
            validation = validate(after, candidate)
            acceptable = (
                validation.valid and validation.complete and validation.within_negotiable_budget
            )
            response = {
                "accepted": acceptable,
                "created": False,
                "parent_id": parent_id,
                "changes": changes,
                "validation": validation.model_dump(mode="json"),
                "placements": [item.model_dump(mode="json") for item in candidate.placements],
            }
            if not (save and acceptable and changes):
                return response
            target = self._store_snapshot(session, tenant, term, principal, after)
            revision = m.ScheduleRevision(
                tenant_id=tenant,
                semester_id=term,
                snapshot_id=target.id,
                actor_id=principal.account_id,
                placements=response["placements"],
                validation=validation.model_dump(mode="json"),
                created_at=datetime.now(UTC),
            )
            session.add(revision)
            session.flush()
            session.add(
                m.DraftRevisionEvent(
                    tenant_id=tenant,
                    semester_id=term,
                    parent_id=parent_id,
                    revision_id=revision.id,
                    actor_id=principal.account_id,
                    reason=command.reason,
                    changes=changes,
                    created_at=revision.created_at,
                )
            )
            session.flush()
            return {
                **response,
                "created": True,
                "revision_id": revision.id,
                "snapshot_id": target.id,
            }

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
