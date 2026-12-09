from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from pydantic import ValidationError
from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.orm import Session

from schedora.academics.diagnosis import Diagnosis, EvidenceMismatch, diagnose
from schedora.academics.match_score import calculate
from schedora.academics.partial_planning import account_for_partial_plan
from schedora.academics.schedule_contract import Candidate, Placement, Snapshot
from schedora.academics.schedule_models import ScheduleLock, ScheduleRevision, SemesterSnapshot
from schedora.academics.schedule_validator import validate
from schedora.academics.solver_contract import (
    Outcome,
    PartialSolveRequest,
    SolverConfig,
    SolveRequest,
    SolveResult,
)
from schedora.academics.solver_models import (
    SchedulingAlternative,
    SchedulingAttempt,
    SchedulingEvent,
    SchedulingJob,
)
from schedora.academics.validation import InputError
from schedora.identity.access import UNIVERSITY_SCOPE, Access
from schedora.identity.auth import Principal
from schedora.identity.models import Account
from schedora.identity.policy import Permission
from schedora.metrics import RECOVERY

LEASE_SECONDS = 15


@dataclass(frozen=True)
class Claim:
    tenant: UUID
    job_id: UUID
    attempt_id: UUID
    snapshot: Snapshot
    snapshot_digest: str
    configuration: SolverConfig


def now(session: Session) -> datetime:
    instant = session.scalar(select(func.clock_timestamp()))
    assert isinstance(instant, datetime)
    return instant


class SolverJobs:
    def __init__(self, access: Access) -> None:
        self.access = access

    def _allowed(self, session: Session, tenant: UUID, actor: UUID, permission: Permission) -> bool:
        account = session.get(Account, actor)
        return bool(
            account is not None
            and account.disabled_at is None
            and self.access._allowed(session, tenant, actor, permission, UNIVERSITY_SCOPE)
        )

    @staticmethod
    def _find(
        session: Session, tenant: UUID, job_id: UUID, *, lock: bool = False
    ) -> SchedulingJob | None:
        query = select(SchedulingJob).where(
            SchedulingJob.tenant_id == tenant, SchedulingJob.id == job_id
        )
        return session.scalar(query.with_for_update() if lock else query)

    @staticmethod
    def _event(
        session: Session,
        job: SchedulingJob,
        at: datetime,
        event: str,
        *,
        actor: UUID | None = None,
        attempt: UUID | None = None,
        reason: str | None = None,
    ) -> None:
        sequence = (
            session.scalar(
                select(func.max(SchedulingEvent.sequence)).where(
                    SchedulingEvent.tenant_id == job.tenant_id,
                    SchedulingEvent.job_id == job.id,
                )
            )
            or 0
        )
        session.add(
            SchedulingEvent(
                tenant_id=job.tenant_id,
                job_id=job.id,
                actor_id=actor,
                attempt_id=attempt,
                event=event,
                reason=reason,
                recorded_at=at,
                sequence=sequence + 1,
            )
        )

    @staticmethod
    def _view(session: Session, job: SchedulingJob) -> dict[str, object]:
        alternatives = session.scalars(
            select(SchedulingAlternative)
            .where(
                SchedulingAlternative.tenant_id == job.tenant_id,
                SchedulingAlternative.job_id == job.id,
            )
            .order_by(SchedulingAlternative.rank)
        )
        attempts = session.scalars(
            select(SchedulingAttempt)
            .where(
                SchedulingAttempt.tenant_id == job.tenant_id,
                SchedulingAttempt.job_id == job.id,
            )
            .order_by(SchedulingAttempt.sequence)
        )
        events = session.scalars(
            select(SchedulingEvent)
            .where(
                SchedulingEvent.tenant_id == job.tenant_id,
                SchedulingEvent.job_id == job.id,
            )
            .order_by(SchedulingEvent.sequence)
        )
        return {
            "id": job.id,
            "university_id": job.tenant_id,
            "semester_id": job.semester_id,
            "state": job.state,
            "snapshot_id": job.snapshot_id,
            "snapshot_digest": job.snapshot_digest,
            "actor_id": job.actor_id,
            "configuration": job.configuration,
            "mode": "partial" if job.configuration.get("partial") is True else "complete",
            "attempts": job.attempts,
            "created_at": job.created_at,
            "started_at": job.started_at,
            "completed_at": job.completed_at,
            "cancellation_requested_at": job.cancellation_requested_at,
            "lease_until": job.lease_until,
            "result": job.result,
            "revision_id": job.revision_id,
            "alternatives": [
                {
                    "rank": alt.rank,
                    "revision_id": alt.revision_id,
                    "evidence": alt.evidence,
                    "match_score": alt.score,
                }
                for alt in alternatives
            ],
            "attempt_history": [
                {
                    "id": attempt.id,
                    "sequence": attempt.sequence,
                    "worker_id": attempt.worker_id,
                    "started_at": attempt.started_at,
                    "completed_at": attempt.completed_at,
                    "termination_reason": attempt.termination_reason,
                }
                for attempt in attempts
            ],
            "events": [
                {
                    "event": event.event,
                    "reason": event.reason,
                    "recorded_at": event.recorded_at,
                    "attempt_id": event.attempt_id,
                    "actor_id": event.actor_id,
                }
                for event in events
            ],
        }

    @staticmethod
    def _active_locks_match(session: Session, tenant: UUID, term: UUID, snapshot: Snapshot) -> bool:
        live = set(
            session.execute(
                select(ScheduleLock.id, ScheduleLock.revision).where(
                    ScheduleLock.tenant_id == tenant,
                    ScheduleLock.semester_id == term,
                    ScheduleLock.archived_at.is_(None),
                )
            ).all()
        )
        pinned = {
            (str(row["id"]), row["revision"]) for row in snapshot.records.get("schedule_locks", [])
        }
        return pinned == {(str(key), revision) for key, revision in live}

    def submit(
        self,
        principal: Principal,
        tenant: UUID,
        term: UUID,
        body: SolveRequest | PartialSolveRequest,
        idempotency_key: str,
    ) -> dict[str, object]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            self.access._with_university_lock(session, tenant)
            if not self._allowed(session, tenant, principal.account_id, Permission.SCHEDULE_WRITE):
                raise InputError(404, "not_found")
            snapshot = session.get(SemesterSnapshot, body.snapshot_id)
            if snapshot is None or snapshot.tenant_id != tenant or snapshot.semester_id != term:
                raise InputError(404, "not_found")
            config = body.configuration.model_dump(mode="json", exclude_none=True)
            if isinstance(body, PartialSolveRequest):
                config["partial"] = True
            old = session.scalar(
                select(SchedulingJob).where(
                    SchedulingJob.tenant_id == tenant,
                    SchedulingJob.actor_id == principal.account_id,
                    SchedulingJob.idempotency_key == idempotency_key,
                )
            )
            if old is not None:
                if old.snapshot_id != snapshot.id or old.configuration != config:
                    raise InputError(409, "idempotency_key_reused")
                return self._view(session, old)
            if not self._active_locks_match(
                session, tenant, term, Snapshot.model_validate(snapshot.payload)
            ):
                raise InputError(409, "snapshot_locks_stale")
            timestamp = now(session)
            job = SchedulingJob(
                tenant_id=tenant,
                semester_id=term,
                snapshot_id=snapshot.id,
                snapshot_digest=snapshot.digest,
                actor_id=principal.account_id,
                idempotency_key=idempotency_key,
                configuration=config,
                state="queued",
                attempts=0,
                created_at=timestamp,
            )
            session.add(job)
            session.flush()
            self._event(session, job, timestamp, "queued", actor=principal.account_id)
            return self._view(session, job)

    def inspect(
        self, principal: Principal, tenant: UUID, term: UUID, job_id: UUID, *, cancel: bool = False
    ) -> dict[str, object]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            job = self._find(session, tenant, job_id, lock=cancel)
            job = self._authorized_job(session, job, principal, tenant, term, cancel)
            if cancel and job.state != "finished":
                timestamp = now(session)
                job.cancellation_requested_at = timestamp
                self._event(
                    session,
                    job,
                    timestamp,
                    "cancellation_requested",
                    actor=principal.account_id,
                    attempt=job.active_attempt_id,
                )
                self._finish(
                    session,
                    job,
                    timestamp,
                    self._result(job, Outcome.CANCELLED, "cancel_requested"),
                )
            return self._view(session, job)

    def _authorized_job(
        self,
        session: Session,
        job: SchedulingJob | None,
        principal: Principal,
        tenant: UUID,
        term: UUID,
        cancel: bool = False,
    ) -> SchedulingJob:
        allowed = self._allowed(
            session,
            tenant,
            principal.account_id,
            Permission.SCHEDULE_WRITE if cancel else Permission.SCHEDULE_READ,
        )
        manager = self._allowed(session, tenant, principal.account_id, Permission.MEMBERS)
        auditor = not cancel and self._allowed(
            session, tenant, principal.account_id, Permission.AUDIT
        )
        if (
            job is None
            or job.semester_id != term
            or not allowed
            or not (job.actor_id == principal.account_id or manager or auditor)
        ):
            raise InputError(404, "not_found")
        return job

    def diagnosis(self, principal: Principal, tenant: UUID, term: UUID, job_id: UUID) -> Diagnosis:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            job = self._authorized_job(
                session, self._find(session, tenant, job_id), principal, tenant, term
            )
            if job.configuration.get("partial") is True:
                raise InputError(409, "partial_run_has_separate_evidence")
            if job.state != "finished" or job.result is None:
                raise InputError(409, "solver_run_not_finished")
            finished = session.scalar(
                select(SchedulingEvent).where(
                    SchedulingEvent.tenant_id == tenant,
                    SchedulingEvent.job_id == job_id,
                    SchedulingEvent.event == "finished",
                )
            )
            if finished is None or finished.attempt_id is None:
                raise InputError(409, "diagnostic_attempt_unavailable")
            attempt = session.get(SchedulingAttempt, finished.attempt_id)
            stored = session.get(SemesterSnapshot, job.snapshot_id)
            if (
                attempt is None
                or attempt.tenant_id != tenant
                or attempt.job_id != job_id
                or attempt.completed_at is None
                or stored is None
                or stored.tenant_id != tenant
                or stored.semester_id != term
                or stored.digest != job.snapshot_digest
            ):
                raise InputError(409, "diagnostic_evidence_mismatch")
            try:
                snapshot = Snapshot.model_validate(stored.payload)
                result = SolveResult.model_validate(job.result)
                configuration = SolverConfig.model_validate(job.configuration)
            except ValidationError as error:
                raise InputError(409, "diagnostic_evidence_mismatch") from error
            if (
                snapshot.university_id != tenant
                or snapshot.semester_id != term
                or result.snapshot_digest != stored.digest
                or result.configuration != configuration
                or result.termination_reason != attempt.termination_reason
                or finished.reason != result.termination_reason
            ):
                raise InputError(409, "diagnostic_evidence_mismatch")
            snapshot_id, attempt_id = stored.id, attempt.id
        # Release the database connection before running bounded diagnostic subproblems.
        try:
            return diagnose(snapshot, result, job_id, attempt_id, snapshot_id)
        except EvidenceMismatch as error:
            raise InputError(409, "diagnostic_evidence_mismatch") from error

    def tenants(self) -> list[UUID]:
        fixed = self.access.auth.settings.university_id
        if fixed is not None:
            return [fixed]
        with self.access.db.sessions() as session:
            return list(session.scalars(text("SELECT public.solver_tenant_ids()")))

    def claim(self, tenant: UUID, worker: UUID) -> Claim | None:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            timestamp = now(session)
            job = session.scalar(
                select(SchedulingJob)
                .where(
                    SchedulingJob.tenant_id == tenant,
                    or_(
                        SchedulingJob.state == "queued",
                        and_(
                            SchedulingJob.state == "running", SchedulingJob.lease_until <= timestamp
                        ),
                    ),
                )
                .order_by(SchedulingJob.created_at, SchedulingJob.id)
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            if job is None:
                return None
            if job.state == "running":
                RECOVERY.labels("lease_expired").inc()
                self._attempt_done(session, job, timestamp, "lease_expired")
                self._event(
                    session,
                    job,
                    timestamp,
                    "lease_expired",
                    attempt=job.active_attempt_id,
                    reason="lease_expired",
                )
                if job.attempts >= SolverConfig.model_validate(job.configuration).max_attempts:
                    self._finish(
                        session,
                        job,
                        timestamp,
                        self._result(job, Outcome.WORKER_FAILURE, "lease_expired"),
                    )
                    return None
            if not self._allowed(session, tenant, job.actor_id, Permission.SCHEDULE_WRITE):
                self._finish(
                    session,
                    job,
                    timestamp,
                    self._result(job, Outcome.CANCELLED, "authorization_revoked"),
                )
                return None
            stored = session.get(SemesterSnapshot, job.snapshot_id)
            if stored is None or stored.digest != job.snapshot_digest:
                self._finish(
                    session,
                    job,
                    timestamp,
                    self._result(job, Outcome.INVALID_INPUT, "snapshot_digest_mismatch"),
                )
                return None
            try:
                snapshot = Snapshot.model_validate(stored.payload)
            except ValidationError:
                self._finish(
                    session,
                    job,
                    timestamp,
                    self._result(job, Outcome.INVALID_INPUT, "snapshot_schema_invalid"),
                )
                return None
            if not self._active_locks_match(session, tenant, job.semester_id, snapshot):
                self._finish(
                    session,
                    job,
                    timestamp,
                    self._result(job, Outcome.INVALID_INPUT, "snapshot_locks_stale"),
                )
                return None
            attempt = uuid4()
            job.attempts += 1
            job.started_at = job.started_at or timestamp
            job.state = "running"
            job.active_attempt_id, job.lease_until = (
                attempt,
                timestamp + timedelta(seconds=LEASE_SECONDS),
            )
            session.add(
                SchedulingAttempt(
                    id=attempt,
                    tenant_id=tenant,
                    job_id=job.id,
                    sequence=job.attempts,
                    worker_id=worker,
                    started_at=timestamp,
                )
            )
            session.flush()
            self._event(session, job, timestamp, "claimed", attempt=attempt)
            return Claim(
                tenant,
                job.id,
                attempt,
                snapshot,
                job.snapshot_digest,
                SolverConfig.model_validate(job.configuration),
            )

    def _leased(self, session: Session, claim: Claim) -> tuple[SchedulingJob | None, datetime]:
        job = self._find(session, claim.tenant, claim.job_id, lock=True)
        timestamp = now(session)
        if (
            job is None
            or job.state != "running"
            or job.active_attempt_id != claim.attempt_id
            or job.lease_until is None
            or job.lease_until <= timestamp
        ):
            return None, timestamp
        if not self._allowed(session, claim.tenant, job.actor_id, Permission.SCHEDULE_WRITE):
            self._finish(
                session,
                job,
                timestamp,
                self._result(job, Outcome.CANCELLED, "authorization_revoked"),
            )
            return None, timestamp
        return job, timestamp

    def renew(self, claim: Claim) -> bool:
        with self.access.db.tenant_transaction(claim.tenant) as session:
            job, timestamp = self._leased(session, claim)
            if job is None:
                return False
            job.lease_until = timestamp + timedelta(seconds=LEASE_SECONDS)
            return True

    def finish(self, claim: Claim, result: SolveResult) -> bool:
        with self.access.db.tenant_transaction(claim.tenant) as session:
            self.access._with_university_lock(session, claim.tenant)
            job, timestamp = self._leased(session, claim)
            if job is None:
                return False
            if (
                result.snapshot_digest != job.snapshot_digest
                or result.configuration != claim.configuration
            ):
                result = self._result(job, Outcome.INVALID_INPUT, "result_evidence_mismatch")
            if not self._active_locks_match(session, claim.tenant, job.semester_id, claim.snapshot):
                self._finish(
                    session,
                    job,
                    timestamp,
                    self._result(job, Outcome.INVALID_INPUT, "snapshot_locks_stale"),
                )
                return True
            result.partial_plan = None
            if claim.configuration.partial:
                if (
                    result.placements
                    or result.outcome in {Outcome.OPTIMAL, Outcome.FEASIBLE}
                    or (result.outcome == Outcome.TIME_LIMIT and result.native_status == "FEASIBLE")
                ):
                    result.validation = validate(
                        claim.snapshot, Candidate(placements=result.placements)
                    )
                    result.partial_plan = account_for_partial_plan(claim.snapshot, result)
                    timestamp = now(session)
                    if job.lease_until is None or job.lease_until <= timestamp:
                        return False
                    if result.partial_plan is None:
                        result.outcome = Outcome.INVALID_INPUT
                        result.termination_reason = "partial_independent_validation_rejected"
                        result.proof = "none"
            elif result.outcome in {Outcome.FEASIBLE, Outcome.OPTIMAL} or result.placements:
                validated = validate(claim.snapshot, Candidate(placements=result.placements))
                result.validation = validated
                timestamp = now(session)
                if job.lease_until is None or job.lease_until <= timestamp:
                    return False
                if (
                    result.outcome
                    not in {
                        Outcome.FEASIBLE,
                        Outcome.TIME_LIMIT,
                        Outcome.INCONCLUSIVE,
                        Outcome.OPTIMAL,
                    }
                    or (
                        result.outcome == Outcome.OPTIMAL
                        and (
                            result.proof != "optimal_objective"
                            or len(result.tiers) != 9
                            or not all(tier.proven for tier in result.tiers)
                        )
                    )
                    or validated.snapshot_digest != job.snapshot_digest
                    or not (
                        validated.valid
                        and validated.complete
                        and validated.within_negotiable_budget
                    )
                ):
                    result.outcome, result.termination_reason = (
                        Outcome.INVALID_INPUT,
                        "independent_validation_rejected",
                    )
                    result.proof = "none"
                else:
                    revision = ScheduleRevision(
                        tenant_id=job.tenant_id,
                        semester_id=job.semester_id,
                        snapshot_id=job.snapshot_id,
                        actor_id=job.actor_id,
                        placements=[item.model_dump(mode="json") for item in result.placements],
                        validation=validated.model_dump(mode="json"),
                        created_at=timestamp,
                    )
                    session.add(revision)
                    session.flush()
                    job.revision_id = revision.id
                    if claim.configuration.optimization is not None:
                        self._alternatives(session, job, claim, result, revision, timestamp)
                        timestamp = now(session)
                        if job.lease_until is None or job.lease_until <= timestamp:
                            session.rollback()
                            return False
            if (
                result.outcome == Outcome.WORKER_FAILURE
                and job.attempts < claim.configuration.max_attempts
            ):
                self._attempt_done(session, job, timestamp, result.termination_reason)
                self._event(
                    session,
                    job,
                    timestamp,
                    "requeued",
                    attempt=job.active_attempt_id,
                    reason=result.termination_reason,
                )
                job.state, job.active_attempt_id, job.lease_until = "queued", None, None
            else:
                self._finish(session, job, timestamp, result)
            return True

    @staticmethod
    def _alternatives(
        session: Session,
        job: SchedulingJob,
        claim: Claim,
        result: SolveResult,
        primary: ScheduleRevision,
        timestamp: datetime,
    ) -> None:
        config = claim.configuration.optimization
        assert config is not None
        accepted: list[dict[UUID, Placement]] = []
        for rank, alt in enumerate(result.alternatives[: config.alternatives], 1):
            placement = {p.occurrence_id: p for p in alt.placements}
            report = validate(claim.snapshot, Candidate(placements=alt.placements))
            if (
                not (report.valid and report.complete and report.within_negotiable_budget)
                or (rank == 1 and alt.placements != result.placements)
                or alt.objective_values != result.objective_values
                or any(
                    sum(prior[key] != value for key, value in placement.items())
                    < config.minimum_difference
                    for prior in accepted
                )
            ):
                result.alternative_shortfall = "independent_validation_rejected"
                break
            revision = primary
            if rank > 1:
                revision = ScheduleRevision(
                    tenant_id=job.tenant_id,
                    semester_id=job.semester_id,
                    snapshot_id=job.snapshot_id,
                    actor_id=job.actor_id,
                    placements=[p.model_dump(mode="json") for p in alt.placements],
                    validation=report.model_dump(mode="json"),
                    created_at=timestamp,
                )
                session.add(revision)
                session.flush()
            score = calculate(
                alt.objective_values,
                result.metric_bounds,
                job.snapshot_id,
                revision.id,
                alt.native_status,
                result.solver_version,
                report,
            )
            session.add(
                SchedulingAlternative(
                    tenant_id=job.tenant_id,
                    semester_id=job.semester_id,
                    job_id=job.id,
                    revision_id=revision.id,
                    rank=rank,
                    evidence=alt.model_dump(mode="json", exclude={"placements", "validation"}),
                    score=score.model_dump(mode="json"),
                )
            )
            accepted.append(placement)

    @staticmethod
    def _result(job: SchedulingJob, outcome: Outcome, reason: str) -> SolveResult:
        configuration = SolverConfig.model_validate(job.configuration)
        return SolveResult(
            outcome=outcome,
            termination_reason=reason,
            snapshot_digest=job.snapshot_digest,
            configuration=configuration,
            engine_version=configuration.engine_version,
        )

    @staticmethod
    def _attempt_done(
        session: Session, job: SchedulingJob, timestamp: datetime, reason: str
    ) -> None:
        if job.active_attempt_id is not None:
            attempt = session.get(SchedulingAttempt, job.active_attempt_id)
            if attempt is not None and attempt.completed_at is None:
                attempt.completed_at = timestamp
                attempt.termination_reason = reason

    def _finish(
        self, session: Session, job: SchedulingJob, timestamp: datetime, result: SolveResult
    ) -> None:
        self._attempt_done(session, job, timestamp, result.termination_reason)
        self._event(
            session,
            job,
            timestamp,
            "finished",
            attempt=job.active_attempt_id,
            reason=result.termination_reason,
        )
        job.state, job.active_attempt_id, job.lease_until = "finished", None, None
        job.completed_at = timestamp
        job.result = result.model_dump(mode="json", exclude={"placements", "alternatives"})
