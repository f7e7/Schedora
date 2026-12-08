from datetime import timedelta
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from schedora.academics.scenario_inputs import (
    ScenarioInputError,
    ScenarioRequest,
    apply_proposals,
    protected_placements,
)
from schedora.academics.scenario_models import ScheduleScenario
from schedora.academics.scenario_repair import repair
from schedora.academics.schedule_contract import Candidate, Placement, Snapshot
from schedora.academics.schedule_models import ScheduleRevision
from schedora.academics.schedule_service import ScheduleService
from schedora.academics.schedule_validator import validate
from schedora.academics.solver_jobs import SolverJobs, now
from schedora.academics.validation import InputError
from schedora.identity.auth import Principal
from schedora.identity.policy import Permission


class Scenarios:
    def __init__(self, service: ScheduleService) -> None:
        self.schedule = service
        self.access = service.access

    @staticmethod
    def _view(row: ScheduleScenario) -> dict[str, object]:
        return {
            "id": row.id,
            "status": "evaluated" if row.evidence is not None else "ready",
            "revision_id": row.revision_id,
            "snapshot_id": row.snapshot_id,
            "prepared_snapshot_id": row.prepared_id,
            "scenario_digest": row.scenario_digest,
            "created_at": row.created_at,
            "expires_at": row.expires_at,
            "actor_id": row.actor_id,
            "proposed_changes": row.spec,
            "evidence": row.evidence,
        }

    def _scope(
        self,
        session: Session,
        principal: Principal,
        tenant: UUID,
        term: UUID,
        key: UUID,
        *,
        write: bool,
    ) -> tuple[ScheduleScenario, ScheduleRevision]:
        self.schedule._authorize(
            session,
            principal,
            tenant,
            Permission.SCHEDULE_WRITE if write else Permission.SCHEDULE_READ,
        )
        row = session.get(ScheduleScenario, key)
        if (
            row is None
            or row.tenant_id != tenant
            or row.semester_id != term
            or row.expires_at <= now(session)
        ):
            raise InputError(404, "not_found")
        override = Permission.MEMBERS if write else Permission.AUDIT
        if row.actor_id != principal.account_id:
            self.schedule._authorize(session, principal, tenant, override)
        revision = self.schedule._revision(session, tenant, term, row.revision_id)
        self.schedule._authorize_job_revision(session, principal, tenant, revision, override)
        return row, revision

    def _check_current_locks(
        self, session: Session, tenant: UUID, term: UUID, snapshot: Snapshot
    ) -> None:
        if not SolverJobs._active_locks_match(session, tenant, term, snapshot):
            raise InputError(409, "scenario_locks_stale")

    def create(
        self,
        principal: Principal,
        tenant: UUID,
        term: UUID,
        revision_id: UUID,
        command: ScenarioRequest,
    ) -> dict[str, object]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            self.access._with_university_lock(session, tenant)
            self.schedule._authorize(session, principal, tenant, Permission.SCHEDULE_WRITE)
            revision = self.schedule._revision(session, tenant, term, revision_id)
            self.schedule._authorize_job_revision(
                session, principal, tenant, revision, Permission.MEMBERS
            )
            stored = self.schedule._snapshot(session, tenant, term, revision.snapshot_id)
            prepared = self.schedule._snapshot(
                session, tenant, term, command.prepared_snapshot_id or stored.id
            )
            base, hypothetical = (
                Snapshot.model_validate(stored.payload),
                Snapshot.model_validate(prepared.payload),
            )
            if base.digest() != stored.digest or hypothetical.digest() != prepared.digest:
                raise InputError(409, "snapshot_digest_mismatch")
            self._check_current_locks(session, tenant, term, base)
            previous = [Placement.model_validate(item) for item in revision.placements]
            original_validation = validate(base, Candidate(placements=previous))
            if not (
                original_validation.valid
                and original_validation.complete
                and original_validation.within_negotiable_budget
            ):
                raise InputError(409, "scenario_requires_valid_complete_base")
            timestamp = now(session)
            try:
                scenario = apply_proposals(base, hypothetical, command, timestamp)
                protected_placements(base, scenario, previous, timestamp)
            except ScenarioInputError as error:
                raise InputError(422, str(error)) from error
            row = ScheduleScenario(
                tenant_id=tenant,
                semester_id=term,
                revision_id=revision.id,
                snapshot_id=stored.id,
                prepared_id=prepared.id,
                actor_id=principal.account_id,
                created_at=timestamp,
                expires_at=timestamp + timedelta(hours=command.retention_hours),
                spec=command.model_dump(mode="json"),
                scenario_input=scenario.model_dump(mode="json"),
                scenario_digest=scenario.digest(),
                evidence=None,
            )
            session.add(row)
            session.flush()
            return self._view(row)

    def inspect(
        self, principal: Principal, tenant: UUID, term: UUID, key: UUID
    ) -> dict[str, object]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            row, _ = self._scope(session, principal, tenant, term, key, write=False)
            return {**self._view(row), "scenario_input": row.scenario_input}

    def evaluate(
        self, principal: Principal, tenant: UUID, term: UUID, key: UUID
    ) -> dict[str, object]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            row, revision = self._scope(session, principal, tenant, term, key, write=True)
            if row.evidence is not None:
                return self._view(row)
            stored = self.schedule._snapshot(session, tenant, term, row.snapshot_id)
            base = Snapshot.model_validate(stored.payload)
            scenario = Snapshot.model_validate(row.scenario_input)
            if base.digest() != stored.digest or scenario.digest() != row.scenario_digest:
                raise InputError(409, "scenario_evidence_mismatch")
            base_id, revision_id, cutoff = stored.id, revision.id, now(session)
            request = ScenarioRequest.model_validate(row.spec)
            placements = [Placement.model_validate(item) for item in revision.placements]
            self._check_current_locks(session, tenant, term, base)

        result = repair(base, scenario, placements, request, cutoff, base_id, revision_id, key)
        with self.access.db.tenant_transaction(tenant) as session:
            self.access._with_university_lock(session, tenant)
            row, _ = self._scope(session, principal, tenant, term, key, write=True)
            if row.evidence is None:
                self._check_current_locks(session, tenant, term, base)
                if result.outcome == "verified":
                    recorded_at = now(session)
                    try:
                        elapsed = protected_placements(base, scenario, placements, recorded_at)
                    except ScenarioInputError as error:
                        raise InputError(409, "scenario_elapsed_cutoff_changed") from error
                    proposed = result.comparison["proposed"]
                    assert isinstance(proposed, list)
                    by_occurrence = {
                        placement.occurrence_id: placement
                        for placement in map(Placement.model_validate, proposed)
                    }
                    if any(
                        by_occurrence.get(key) != place for key, place in elapsed.items()
                    ) or any(
                        place.starts_at <= recorded_at and key not in elapsed
                        for key, place in by_occurrence.items()
                    ):
                        raise InputError(409, "scenario_elapsed_cutoff_changed")
                row.evidence = result.model_dump(mode="json")
                session.flush()
            return self._view(row)

    def cleanup(self, principal: Principal, tenant: UUID, term: UUID) -> dict[str, int]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            self.access._with_university_lock(session, tenant)
            self.schedule._authorize(session, principal, tenant, Permission.MEMBERS)
            expired = (
                select(ScheduleScenario.id)
                .where(
                    ScheduleScenario.tenant_id == tenant,
                    ScheduleScenario.semester_id == term,
                    ScheduleScenario.expires_at <= now(session),
                )
                .order_by(ScheduleScenario.expires_at)
                .limit(100)
            )
            removed = list(
                session.scalars(
                    delete(ScheduleScenario)
                    .where(
                        ScheduleScenario.tenant_id == tenant,
                        ScheduleScenario.id.in_(expired),
                    )
                    .returning(ScheduleScenario.id)
                )
            )
            return {"deleted": len(removed)}
