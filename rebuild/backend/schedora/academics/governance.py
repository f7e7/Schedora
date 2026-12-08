from collections import defaultdict
from decimal import Decimal
from uuid import UUID

from pydantic import JsonValue
from sqlalchemy import select
from sqlalchemy.orm import Session

from schedora.academics.catalog import Department
from schedora.academics.governance_contract import (
    PresidentCommand,
    SelectionRequest,
    SubmissionRequest,
    assemble,
    ownership,
)
from schedora.academics.governance_models import (
    DepartmentSelection,
    GovernanceRound,
    PresidentialDecision,
    PresidentialSubmission,
    UniversityComposite,
)
from schedora.academics.publication_amendments import active, amendment_for
from schedora.academics.schedule_contract import Candidate, Placement, Snapshot
from schedora.academics.schedule_models import ScheduleRevision
from schedora.academics.schedule_service import ScheduleService
from schedora.academics.schedule_validator import validate
from schedora.academics.solver_jobs import now
from schedora.academics.solver_models import SchedulingAlternative, SchedulingJob
from schedora.academics.validation import InputError
from schedora.identity.access import UNIVERSITY_SCOPE
from schedora.identity.auth import IdentityError, Principal
from schedora.identity.policy import Permission, Scope


def selection_view(item: DepartmentSelection) -> dict[str, JsonValue]:
    return {
        "id": str(item.id),
        "department_id": str(item.department_id),
        "version": item.version,
        "alternative_id": str(item.alternative_id),
        "revision_id": str(item.revision_id),
        "actor_id": str(item.actor_id),
        "reason": item.reason,
        "created_at": item.created_at.isoformat(),
    }


def composite_view(item: UniversityComposite) -> dict[str, object]:
    return {
        "id": item.id,
        "round_id": item.round_id,
        "revision_id": item.revision_id,
        "eligible": item.revision_id is not None,
        "selection_pins": item.selection_pins,
        "placements": item.placements,
        "coverage": item.coverage,
        "validation": item.validation,
        "actor_id": item.actor_id,
        "created_at": item.created_at,
    }


class Governance:
    def __init__(self, schedule: ScheduleService) -> None:
        self.schedule = schedule
        self.access = schedule.access

    def _global_read(self, session: Session, tenant: UUID, principal: Principal) -> None:
        if not any(
            self.access._allowed(
                session, tenant, principal.account_id, permission, UNIVERSITY_SCOPE
            )
            for permission in (Permission.SCHEDULE_READ, Permission.PRESIDENT_REVIEW)
        ):
            raise InputError(404, "not_found")

    def _round(self, session: Session, tenant: UUID, term: UUID, key: UUID) -> GovernanceRound:
        row = session.get(GovernanceRound, key)
        if row is None or row.tenant_id != tenant or row.semester_id != term:
            raise InputError(404, "not_found")
        return row

    def _snapshot(self, session: Session, row: GovernanceRound) -> Snapshot:
        stored = self.schedule._snapshot(session, row.tenant_id, row.semester_id, row.snapshot_id)
        snapshot = Snapshot.model_validate(stored.payload)
        if snapshot.digest() != stored.digest:
            raise InputError(409, "governance_snapshot_digest_mismatch")
        return snapshot

    def _fresh(self, session: Session, row: GovernanceRound, snapshot: Snapshot) -> None:
        try:
            current = self.schedule._current_snapshot(session, row.tenant_id, row.semester_id)
        except (InputError, IdentityError) as error:
            raise InputError(409, "governance_snapshot_stale") from error
        if current.digest() != snapshot.digest():
            raise InputError(409, "governance_snapshot_stale")

    @staticmethod
    def _options(
        session: Session, tenant: UUID, term: UUID, job: UUID
    ) -> list[SchedulingAlternative]:
        return list(
            session.scalars(
                select(SchedulingAlternative)
                .where(
                    SchedulingAlternative.tenant_id == tenant,
                    SchedulingAlternative.semester_id == term,
                    SchedulingAlternative.job_id == job,
                )
                .order_by(SchedulingAlternative.rank)
            )
        )

    def _option_revision(
        self, session: Session, row: GovernanceRound, option: SchedulingAlternative
    ) -> list[Placement]:
        if (option.tenant_id, option.semester_id, option.job_id) != (
            row.tenant_id,
            row.semester_id,
            row.id,
        ):
            raise InputError(409, "governance_alternative_lineage")
        revision = self.schedule._revision(
            session, row.tenant_id, row.semester_id, option.revision_id
        )
        if revision.snapshot_id != row.snapshot_id:
            raise InputError(409, "governance_alternative_lineage")
        return [Placement.model_validate(item) for item in revision.placements]

    def _selections(
        self,
        session: Session,
        row: GovernanceRound,
        department: UUID | None = None,
    ) -> list[DepartmentSelection]:
        query = select(DepartmentSelection).where(
            DepartmentSelection.tenant_id == row.tenant_id,
            DepartmentSelection.semester_id == row.semester_id,
            DepartmentSelection.round_id == row.id,
        )
        if department is not None:
            query = query.where(DepartmentSelection.department_id == department)
        return list(
            session.scalars(
                query.order_by(
                    DepartmentSelection.department_id,
                    DepartmentSelection.version.desc(),
                )
            )
        )

    def _latest(self, session: Session, row: GovernanceRound) -> dict[UUID, DepartmentSelection]:
        latest: dict[UUID, DepartmentSelection] = {}
        for item in self._selections(session, row):
            latest.setdefault(item.department_id, item)
        return latest

    def open_round(
        self, principal: Principal, tenant: UUID, term: UUID, job_id: UUID
    ) -> dict[str, object]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            self.access._with_university_lock(session, tenant)
            self.schedule._authorize(session, principal, tenant, Permission.SCHEDULE_WRITE)
            job = session.get(SchedulingJob, job_id)
            if job is None or job.tenant_id != tenant or job.semester_id != term:
                raise InputError(404, "not_found")
            if job.actor_id != principal.account_id:
                self.schedule._authorize(session, principal, tenant, Permission.MEMBERS)
            existing = session.get(GovernanceRound, job_id)
            if existing is not None:
                return self._round_view(existing, self._snapshot(session, existing))
            options = self._options(session, tenant, term, job_id)
            if (
                job.state != "finished"
                or job.result is None
                or job.configuration.get("partial") is True
                or job.configuration.get("optimization") is None
                or len(options) < 2
            ):
                raise InputError(409, "governance_complete_alternatives_required")
            row = GovernanceRound(
                id=job.id,
                tenant_id=tenant,
                semester_id=term,
                snapshot_id=job.snapshot_id,
                actor_id=principal.account_id,
                created_at=now(session),
            )
            snapshot = self._snapshot(session, row)
            if job.snapshot_digest != snapshot.digest():
                raise InputError(409, "governance_snapshot_digest_mismatch")
            ownership(snapshot)
            self._fresh(session, row, snapshot)
            distinct = set()
            for option in options:
                placements = self._option_revision(session, row, option)
                report = validate(snapshot, Candidate(placements=placements))
                if not (report.valid and report.complete and report.within_negotiable_budget):
                    raise InputError(409, "governance_alternative_invalid")
                fingerprint = tuple(
                    sorted(
                        (p.occurrence_id, p.space_id, p.starts_at, p.ends_at) for p in placements
                    )
                )
                if fingerprint in distinct:
                    raise InputError(409, "governance_duplicate_alternative")
                distinct.add(fingerprint)
            session.add(row)
            session.flush()
            return self._round_view(row, snapshot)

    @staticmethod
    def _round_view(row: GovernanceRound, snapshot: Snapshot) -> dict[str, object]:
        return {
            "id": row.id,
            "snapshot_id": row.snapshot_id,
            "snapshot_digest": snapshot.digest(),
            "required_department_ids": sorted(set(ownership(snapshot).values())),
            "actor_id": row.actor_id,
            "created_at": row.created_at,
        }

    def round_view(
        self, principal: Principal, tenant: UUID, term: UUID, key: UUID
    ) -> dict[str, object]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            self.schedule._authorize(session, principal, tenant, Permission.SCHEDULE_READ)
            row = self._round(session, tenant, term, key)
            snapshot = self._snapshot(session, row)
            return {
                **self._round_view(row, snapshot),
                "current_selections": [
                    selection_view(selection) for selection in self._latest(session, row).values()
                ],
            }

    def department(
        self,
        principal: Principal,
        tenant: UUID,
        term: UUID,
        key: UUID,
        dept: UUID,
        command: SelectionRequest | None = None,
    ) -> dict[str, object]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            if command is not None:
                self.access._with_university_lock(session, tenant)
            department = session.get(Department, dept)
            if (
                department is None
                or department.tenant_id != tenant
                or department.archived_at is not None
            ):
                raise InputError(404, "not_found")
            self.schedule._authorize(
                session,
                principal,
                tenant,
                Permission.DEPARTMENT_SELECT,
                Scope(department_id=dept, faculty_id=department.faculty_id),
            )
            row = self._round(session, tenant, term, key)
            snapshot = self._snapshot(session, row)
            owners = ownership(snapshot)
            local = {occurrence for occurrence, owner in owners.items() if owner == dept}
            if not local:
                raise InputError(404, "not_found")
            history = self._selections(session, row, dept)
            current = history[0] if history else None
            if command is not None:
                if command.expected_version != (current.version if current else 0):
                    raise InputError(409, "stale_department_selection")
                self._fresh(session, row, snapshot)
                option = session.get(SchedulingAlternative, command.alternative_id)
                if (
                    option is None
                    or option.tenant_id != tenant
                    or option.semester_id != term
                    or option.job_id != key
                    or option.revision_id != command.revision_id
                ):
                    raise InputError(404, "not_found")
                current = DepartmentSelection(
                    tenant_id=tenant,
                    semester_id=term,
                    round_id=key,
                    department_id=dept,
                    version=command.expected_version + 1,
                    alternative_id=option.id,
                    revision_id=option.revision_id,
                    actor_id=principal.account_id,
                    reason=command.reason or "",
                    created_at=now(session),
                )
                session.add(current)
                session.flush()
                return {"selection": selection_view(current)}
            workloads: dict[UUID, Decimal] = defaultdict(Decimal)
            owned_components = {
                item.component_id for item in snapshot.obligations if item.id in local
            }
            for component in snapshot.components:
                if component.id in owned_components:
                    for assignment in component.instructors:
                        workloads[assignment.id] += assignment.credits
            alternatives = []
            for option in self._options(session, tenant, term, key):
                placements = self._option_revision(session, row, option)
                report = validate(snapshot, Candidate(placements=placements))
                alternatives.append(
                    {
                        "id": option.id,
                        "revision_id": option.revision_id,
                        "rank": option.rank,
                        "university_match_score": option.score.get("overall"),
                        "evidence": {
                            "native_status": option.evidence.get("native_status"),
                            "model_digest": option.evidence.get("model_digest"),
                            "validator_version": report.validator_version,
                            "snapshot_digest": report.snapshot_digest,
                        },
                        "placements": [
                            item.model_dump(mode="json")
                            for item in placements
                            if item.occurrence_id in local
                        ],
                        "conflicts": [
                            {
                                "code": f.code,
                                "explanation_fa": f.explanation_fa,
                                "occurrence_ids": [
                                    str(item) for item in f.occurrence_ids if item in local
                                ],
                            }
                            for f in (*report.hard_violations, *report.negotiable_conflicts)
                            if local.intersection(f.occurrence_ids)
                        ],
                    }
                )
            return {
                "round_id": key,
                "department_id": dept,
                "snapshot_id": row.snapshot_id,
                "alternatives": alternatives,
                "selection": selection_view(current) if current else None,
                "history": list(map(selection_view, history)),
                "department_workload": [
                    {"instructor_id": str(person), "allocated_credits": str(credits)}
                    for person, credits in sorted(workloads.items())
                ],
            }

    def _build(
        self, session: Session, row: GovernanceRound, snapshot: Snapshot
    ) -> tuple[UniversityComposite, bool]:
        selected = self._latest(session, row)
        choices = {}
        for dept, selection in selected.items():
            option = session.get(SchedulingAlternative, selection.alternative_id)
            if option is None or option.revision_id != selection.revision_id:
                raise InputError(409, "governance_alternative_lineage")
            choices[dept] = self._option_revision(session, row, option)
        outcome = assemble(snapshot, ownership(snapshot), choices)
        return UniversityComposite(
            tenant_id=row.tenant_id,
            semester_id=row.semester_id,
            round_id=row.id,
            selection_pins=[selection_view(item) for item in selected.values()],
            placements=[item.model_dump(mode="json") for item in outcome.placements],
            coverage=outcome.coverage.model_dump(mode="json"),
            validation=outcome.validation.model_dump(mode="json"),
        ), outcome.eligible

    def build(self, principal: Principal, tenant: UUID, term: UUID, key: UUID) -> dict[str, object]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            self.access._with_university_lock(session, tenant)
            self.schedule._authorize(session, principal, tenant, Permission.SCHEDULE_WRITE)
            row = self._round(session, tenant, term, key)
            snapshot = self._snapshot(session, row)
            self._fresh(session, row, snapshot)
            composite, valid = self._build(session, row, snapshot)
            timestamp = now(session)
            composite.actor_id = principal.account_id
            composite.created_at = timestamp
            if valid:
                revision = ScheduleRevision(
                    tenant_id=tenant,
                    semester_id=term,
                    snapshot_id=row.snapshot_id,
                    actor_id=principal.account_id,
                    placements=composite.placements,
                    validation=composite.validation,
                    created_at=timestamp,
                )
                session.add(revision)
                session.flush()
                composite.revision_id = revision.id
            session.add(composite)
            session.flush()
            return composite_view(composite)

    def _composite(
        self, session: Session, tenant: UUID, term: UUID, key: UUID
    ) -> UniversityComposite:
        composite = session.get(UniversityComposite, key)
        if composite is None or composite.tenant_id != tenant or composite.semester_id != term:
            raise InputError(404, "not_found")
        return composite

    def _submission(
        self, session: Session, tenant: UUID, term: UUID, key: UUID
    ) -> PresidentialSubmission:
        proposal = session.get(PresidentialSubmission, key)
        if proposal is None or proposal.tenant_id != tenant or proposal.semester_id != term:
            raise InputError(404, "not_found")
        return proposal

    def _reviewable(
        self, session: Session, composite: UniversityComposite, expected_revision: UUID
    ) -> None:
        if composite.revision_id is None:
            raise InputError(409, "governance_composite_invalid")
        if composite.revision_id != expected_revision:
            raise InputError(409, "governance_wrong_revision")
        row = self._round(session, composite.tenant_id, composite.semester_id, composite.round_id)
        snapshot = self._snapshot(session, row)
        self._fresh(session, row, snapshot)
        rebuilt, valid = self._build(session, row, snapshot)
        if rebuilt.selection_pins != composite.selection_pins:
            raise InputError(409, "governance_selections_stale")
        revision = self.schedule._revision(
            session, composite.tenant_id, composite.semester_id, expected_revision
        )
        if not (
            valid
            and revision.snapshot_id == row.snapshot_id
            and rebuilt.placements == composite.placements == revision.placements
            and rebuilt.validation == composite.validation == revision.validation
        ):
            raise InputError(409, "governance_composite_invalid")

    @staticmethod
    def _amendment_base(session: Session, tenant: UUID, term: UUID, revision: UUID) -> None:
        previous = active(session, tenant, term)
        amendment = amendment_for(session, tenant, term, revision)
        if previous is not None and (amendment is None or amendment.publication_id != previous.id):
            raise InputError(409, "publication_amendment_required")

    def submit(
        self,
        principal: Principal,
        tenant: UUID,
        term: UUID,
        command: SubmissionRequest,
    ) -> dict[str, object]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            self.access._with_university_lock(session, tenant)
            self.schedule._authorize(session, principal, tenant, Permission.SCHEDULE_WRITE)
            composite = self._composite(session, tenant, term, command.composite_id)
            self._reviewable(session, composite, command.revision_id)
            self._amendment_base(session, tenant, term, command.revision_id)
            existing = session.scalar(
                select(PresidentialSubmission.id).where(
                    PresidentialSubmission.tenant_id == tenant,
                    PresidentialSubmission.semester_id == term,
                    PresidentialSubmission.composite_id == composite.id,
                )
            )
            if existing is not None:
                raise InputError(409, "governance_already_submitted")
            waiting = session.scalar(
                select(PresidentialSubmission.id)
                .where(
                    PresidentialSubmission.tenant_id == tenant,
                    PresidentialSubmission.semester_id == term,
                    PresidentialSubmission.round_id == composite.round_id,
                    ~select(PresidentialDecision.id)
                    .where(
                        PresidentialDecision.tenant_id == tenant,
                        PresidentialDecision.submission_id == PresidentialSubmission.id,
                    )
                    .exists(),
                )
                .limit(1)
            )
            if waiting is not None:
                raise InputError(409, "governance_review_pending")
            submitted = PresidentialSubmission(
                tenant_id=tenant,
                semester_id=term,
                round_id=composite.round_id,
                composite_id=composite.id,
                revision_id=command.revision_id,
                actor_id=principal.account_id,
                created_at=now(session),
            )
            session.add(submitted)
            session.flush()
            return {"id": submitted.id, "revision_id": submitted.revision_id, "status": "submitted"}

    @staticmethod
    def _decision(
        session: Session, proposal: PresidentialSubmission
    ) -> PresidentialDecision | None:
        return session.scalar(
            select(PresidentialDecision).where(
                PresidentialDecision.tenant_id == proposal.tenant_id,
                PresidentialDecision.semester_id == proposal.semester_id,
                PresidentialDecision.submission_id == proposal.id,
            )
        )

    @staticmethod
    def _proposal_view(
        proposal: PresidentialSubmission,
        decision: PresidentialDecision | None,
    ) -> dict[str, object]:
        return {
            "id": proposal.id,
            "revision_id": proposal.revision_id,
            "round_id": proposal.round_id,
            "created_at": proposal.created_at,
            "actor_id": proposal.actor_id,
            "status": decision.action if decision else "submitted",
            "decision": {
                "revision_id": decision.revision_id,
                "actor_id": decision.actor_id,
                "reason": decision.reason,
                "action": decision.action,
                "created_at": decision.created_at,
            }
            if decision
            else None,
        }

    def submissions(
        self, principal: Principal, tenant: UUID, term: UUID
    ) -> list[dict[str, object]]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            self._global_read(session, tenant, principal)
            rows = session.execute(
                select(PresidentialSubmission, PresidentialDecision)
                .outerjoin(
                    PresidentialDecision,
                    (PresidentialDecision.tenant_id == PresidentialSubmission.tenant_id)
                    & (PresidentialDecision.submission_id == PresidentialSubmission.id),
                )
                .where(
                    PresidentialSubmission.tenant_id == tenant,
                    PresidentialSubmission.semester_id == term,
                )
                .order_by(PresidentialSubmission.created_at.desc())
                .limit(100)
            )
            return [self._proposal_view(proposal, decision) for proposal, decision in rows]

    def review(
        self,
        principal: Principal,
        tenant: UUID,
        term: UUID,
        key: UUID,
        command: PresidentCommand | None = None,
    ) -> dict[str, object]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            if command is not None:
                self.access._with_university_lock(session, tenant)
                self.schedule._authorize(session, principal, tenant, Permission.PRESIDENT_REVIEW)
            else:
                self._global_read(session, tenant, principal)
            proposal = self._submission(session, tenant, term, key)
            composite = self._composite(session, tenant, term, proposal.composite_id)
            decision = self._decision(session, proposal)
            if command is not None:
                if decision is not None or command.revision_id != proposal.revision_id:
                    raise InputError(409, "governance_decision_stale")
                if command.action == "approve":
                    self._reviewable(session, composite, command.revision_id)
                    self._amendment_base(session, tenant, term, command.revision_id)
                decision = PresidentialDecision(
                    tenant_id=tenant,
                    semester_id=term,
                    submission_id=key,
                    revision_id=proposal.revision_id,
                    actor_id=principal.account_id,
                    action=command.action,
                    reason=command.reason,
                    created_at=now(session),
                )
                session.add(decision)
                session.flush()
            source = self._round(session, tenant, term, proposal.round_id)
            job = session.get(SchedulingJob, source.id)
            amendment = amendment_for(session, tenant, term, proposal.revision_id)
            return {
                **self._proposal_view(proposal, decision),
                "composite": composite_view(composite),
                "amendment": {
                    "publication_id": amendment.publication_id,
                    "reason": amendment.reason,
                    "affected": amendment.affected,
                }
                if amendment
                else None,
                "solver_evidence": job.result if job is not None else None,
                "alternative_evidence": [
                    {
                        "id": option.id,
                        "revision_id": option.revision_id,
                        "evidence": option.evidence,
                        "match_score": option.score,
                    }
                    for option in self._options(session, tenant, term, source.id)
                ],
            }

    def inspect_composite(
        self, principal: Principal, tenant: UUID, term: UUID, key: UUID
    ) -> dict[str, object]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            # The President's grant exposes submitted proposals only.
            self.schedule._authorize(session, principal, tenant, Permission.SCHEDULE_READ)
            return composite_view(self._composite(session, tenant, term, key))
