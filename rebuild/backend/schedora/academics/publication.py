from datetime import UTC, datetime
from uuid import UUID

from pydantic import Field, JsonValue, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from schedora.academics.governance import Governance
from schedora.academics.governance_contract import Reasoned
from schedora.academics.governance_models import PresidentialDecision
from schedora.academics.institutional_policies import InstitutionalPolicies, PolicyConflict
from schedora.academics.policy_contract import Category, PolicyScope, PublicationPayload
from schedora.academics.publication_amendments import PLACEMENTS, active, amendment_for, changes
from schedora.academics.publication_models import Amendment, Publication
from schedora.academics.publication_outbox import audience, enqueue
from schedora.academics.schedule_contract import Candidate, Contract, Policy, Snapshot
from schedora.academics.schedule_models import ScheduleRevision
from schedora.academics.schedule_service import ScheduleService
from schedora.academics.schedule_validator import validate
from schedora.academics.solver_jobs import now
from schedora.academics.validation import InputError
from schedora.identity.access import UNIVERSITY_SCOPE
from schedora.identity.auth import Principal
from schedora.identity.policy import Permission


class Activation(Contract):
    submission_id: UUID
    revision_id: UUID
    expected_active_id: UUID | None


class AmendmentRequest(Reasoned):
    composite_id: UUID
    revision_id: UUID
    expected_active_id: UUID
    reason: str = Field(min_length=1, max_length=1000)


def publication_view(row: Publication) -> dict[str, object]:
    return {
        "id": row.id,
        "previous_id": row.previous_id,
        "revision_id": row.revision_id,
        "submission_id": row.submission_id,
        "decision_id": row.decision_id,
        "actor_id": row.actor_id,
        "created_at": row.created_at,
        "validation": row.validation,
        "policy": row.policy_evidence,
    }


class Publications:
    def __init__(self, schedule: ScheduleService) -> None:
        self.schedule = schedule
        self.access = schedule.access
        self.governance = Governance(schedule)

    def _record(
        self, session: Session, tenant: UUID, term: UUID, revision_id: UUID
    ) -> tuple[ScheduleRevision, Snapshot]:
        revision = self.schedule._revision(session, tenant, term, revision_id)
        stored = self.schedule._snapshot(session, tenant, term, revision.snapshot_id)
        snapshot = Snapshot.model_validate(stored.payload)
        if snapshot.digest() != stored.digest:
            raise InputError(409, "governance_snapshot_digest_mismatch")
        return revision, snapshot

    @staticmethod
    def _policy(
        session: Session, tenant: UUID, term: UUID, instant: datetime
    ) -> tuple[Policy, PublicationPayload]:
        try:
            result = InstitutionalPolicies.resolve_in_transaction(
                session,
                tenant,
                PolicyScope(semester_id=term),
                Category.PUBLICATION,
                instant.astimezone(UTC).date(),
            )
        except PolicyConflict as error:
            raise InputError(409, "publication_policy_conflict") from error
        if result["selected"] is None:
            raise InputError(409, "publication_policy_missing")
        try:
            policy = Policy.model_validate(result["selected"])
            return policy, PublicationPayload.model_validate(policy.payload)
        except ValidationError as error:
            raise InputError(409, "publication_policy_invalid") from error

    def _diff(
        self,
        session: Session,
        previous: Publication,
        revision: ScheduleRevision,
        snapshot: Snapshot,
        instant: datetime,
    ) -> tuple[Snapshot, list[JsonValue]]:
        old, before = self._record(
            session, previous.tenant_id, previous.semester_id, previous.revision_id
        )
        return before, changes(
            before,
            PLACEMENTS.validate_python(old.placements),
            snapshot,
            PLACEMENTS.validate_python(revision.placements),
            instant,
        )

    def register(
        self, principal: Principal, tenant: UUID, term: UUID, command: AmendmentRequest
    ) -> dict[str, object]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            self.access._with_university_lock(session, tenant)
            self.schedule._authorize(session, principal, tenant, Permission.SCHEDULE_WRITE)
            previous = active(session, tenant, term)
            if previous is None or previous.id != command.expected_active_id:
                raise InputError(409, "publication_active_stale")
            composite = self.governance._composite(session, tenant, term, command.composite_id)
            self.governance._reviewable(session, composite, command.revision_id)
            instant = now(session)
            _, policy = self._policy(session, tenant, term, instant)
            if not policy.allow_amendments:
                raise InputError(409, "publication_policy_blocks_amendment")
            revision, snapshot = self._record(session, tenant, term, command.revision_id)
            _, affected = self._diff(session, previous, revision, snapshot, instant)
            if not affected:
                raise InputError(409, "publication_no_changes")
            if amendment_for(session, tenant, term, revision.id) is not None:
                raise InputError(409, "publication_amendment_exists")
            item = Amendment(
                tenant_id=tenant,
                semester_id=term,
                publication_id=previous.id,
                revision_id=revision.id,
                actor_id=principal.account_id,
                created_at=instant,
                reason=command.reason,
                affected=affected,
            )
            session.add(item)
            session.flush()
            return {"id": item.id, "revision_id": revision.id, "affected": affected}

    def activate(
        self,
        principal: Principal,
        tenant: UUID,
        term: UUID,
        command: Activation,
        *,
        preview: bool = False,
    ) -> dict[str, object]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            if not preview:
                self.access._with_university_lock(session, tenant)
            self.schedule._authorize(session, principal, tenant, Permission.PUBLISH)
            previous = active(session, tenant, term)
            if (previous.id if previous else None) != command.expected_active_id:
                raise InputError(409, "publication_active_stale")
            proposal = self.governance._submission(session, tenant, term, command.submission_id)
            approval = self.governance._decision(session, proposal)
            if (
                approval is None
                or approval.action != "approve"
                or approval.revision_id != command.revision_id
            ):
                raise InputError(409, "publication_approval_required")
            if previous is not None and previous.revision_id == command.revision_id:
                raise InputError(409, "publication_already_active")
            newest = session.scalar(
                select(PresidentialDecision.id)
                .where(
                    PresidentialDecision.tenant_id == tenant,
                    PresidentialDecision.semester_id == term,
                    PresidentialDecision.action == "approve",
                )
                .order_by(PresidentialDecision.created_at.desc(), PresidentialDecision.id.desc())
                .limit(1)
            )
            if newest != approval.id:
                raise InputError(409, "publication_approval_stale")
            composite = self.governance._composite(session, tenant, term, proposal.composite_id)
            self.governance._reviewable(session, composite, command.revision_id)
            revision, snapshot = self._record(session, tenant, term, command.revision_id)
            candidate = Candidate(placements=PLACEMENTS.validate_python(revision.placements))
            evidence = validate(snapshot, candidate)
            if not (evidence.complete and evidence.valid and evidence.within_negotiable_budget):
                raise InputError(409, "publication_validation_failed")
            instant = now(session)
            reference, policy = self._policy(session, tenant, term, instant)
            if not policy.allow_publication or (
                evidence.negotiable_conflicts and not policy.allow_negotiable_conflicts
            ):
                raise InputError(409, "publication_policy_blocks")
            before, affected = None, None
            amendment = amendment_for(session, tenant, term, revision.id)
            if previous is not None:
                if not policy.allow_amendments:
                    raise InputError(409, "publication_policy_blocks_amendment")
                if amendment is None or amendment.publication_id != previous.id:
                    raise InputError(409, "publication_amendment_required")
                before, affected = self._diff(session, previous, revision, snapshot, instant)
                if affected != amendment.affected or amendment.created_at > proposal.created_at:
                    raise InputError(409, "publication_amendment_stale")
            if preview:
                return {"eligible": True, "validation": evidence.model_dump(mode="json")}
            row = Publication(
                tenant_id=tenant,
                semester_id=term,
                previous_id=previous.id if previous else None,
                submission_id=proposal.id,
                revision_id=revision.id,
                decision_id=approval.id,
                decision_action=approval.action,
                actor_id=principal.account_id,
                created_at=instant,
                policy_evidence=reference.model_dump(mode="json"),
                validation=evidence.model_dump(mode="json"),
            )
            session.add(row)
            session.flush()
            enqueue(session, row, audience(snapshot, policy, before, affected))
            return publication_view(row)

    def history(self, principal: Principal, tenant: UUID, term: UUID) -> dict[str, object]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            if not self.access._allowed(
                session, tenant, principal.account_id, Permission.PUBLISH, UNIVERSITY_SCOPE
            ):
                self.governance._global_read(session, tenant, principal)
            rows = list(
                session.scalars(
                    select(Publication)
                    .where(Publication.tenant_id == tenant, Publication.semester_id == term)
                    .order_by(Publication.created_at.desc(), Publication.id.desc())
                )
            )
            superseded = {row.previous_id for row in rows}
            head = next((row.id for row in rows if row.id not in superseded), None)
            return {
                "active_id": head,
                "history": [
                    {**publication_view(row), "amendment": self._amendment_view(session, row)}
                    for row in rows
                ],
            }

    def detail(
        self, principal: Principal, tenant: UUID, term: UUID, key: UUID
    ) -> dict[str, object]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            if not self.access._allowed(
                session, tenant, principal.account_id, Permission.PUBLISH, UNIVERSITY_SCOPE
            ):
                self.governance._global_read(session, tenant, principal)
            row = session.get(Publication, key)
            if row is None or row.tenant_id != tenant or row.semester_id != term:
                raise InputError(404, "not_found")
            revision = self.schedule._revision(session, tenant, term, row.revision_id)
            return {
                **publication_view(row),
                "snapshot_id": revision.snapshot_id,
                "placements": revision.placements,
                "amendment": self._amendment_view(session, row),
            }

    def approved(self, principal: Principal, tenant: UUID, term: UUID) -> list[dict[str, object]]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            self.schedule._authorize(session, principal, tenant, Permission.PUBLISH)
            rows = session.scalars(
                select(PresidentialDecision)
                .where(
                    PresidentialDecision.tenant_id == tenant,
                    PresidentialDecision.semester_id == term,
                    PresidentialDecision.action == "approve",
                )
                .order_by(PresidentialDecision.created_at.desc(), PresidentialDecision.id.desc())
                .limit(1)
            )
            return [
                {"submission_id": row.submission_id, "revision_id": row.revision_id} for row in rows
            ]

    @staticmethod
    def _amendment_view(session: Session, row: Publication) -> dict[str, object] | None:
        item = amendment_for(session, row.tenant_id, row.semester_id, row.revision_id)
        if item is None:
            return None
        return {
            "id": item.id,
            "reason": item.reason,
            "affected": item.affected,
            "created_at": item.created_at,
            "actor_id": item.actor_id,
        }
