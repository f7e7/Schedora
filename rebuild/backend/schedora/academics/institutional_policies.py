from collections import Counter
from dataclasses import dataclass
from datetime import UTC, date, datetime
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from schedora.academics.base import TenantRecord
from schedora.academics.catalog import AcademicProgram, Department, Faculty, Semester
from schedora.academics.policy_contract import (
    Action,
    Category,
    DecisionCommand,
    PolicyDraft,
    PolicyScope,
)
from schedora.academics.policy_models import PolicyDecision, PolicyVersion
from schedora.identity.access import Access
from schedora.identity.auth import IdentityError, Principal
from schedora.identity.models import Account, Membership
from schedora.identity.policy import Permission, Scope


@dataclass(frozen=True)
class Target:
    scope: Scope
    program_id: UUID | None
    semester_id: UUID | None

    def covers(self, other: "Target") -> bool:
        return (
            self.scope.covers(other.scope)
            and self.program_id in {None, other.program_id}
            and self.semester_id in {None, other.semester_id}
        )

    def overlaps(self, other: "Target") -> bool:
        return all(
            left is None or right is None or left == right
            for left, right in (
                (self.scope.faculty_id, other.scope.faculty_id),
                (self.scope.department_id, other.scope.department_id),
                (self.program_id, other.program_id),
                (self.semester_id, other.semester_id),
            )
        )


@dataclass(frozen=True)
class EffectiveVersion:
    version: PolicyVersion
    activation: PolicyDecision
    ends_before: date

    def reference(self) -> dict[str, object]:
        row = self.version
        return {
            "id": row.id,
            "series_id": row.series_id,
            "version": row.version,
            "activation_id": self.activation.id,
            "category": row.category,
            "scope": scope_of(row).model_dump(),
            "priority": row.priority,
            "starts_on": row.starts_on,
            "ends_before": self.ends_before,
            "source": row.source,
            "payload": row.payload,
        }


def scope_of(row: PolicyVersion) -> PolicyScope:
    return PolicyScope(
        faculty_id=row.faculty_id,
        department_id=row.department_id,
        program_id=row.program_id,
        semester_id=row.semester_id,
    )


class PolicyConflict(IdentityError):
    def __init__(self, candidates: list[EffectiveVersion]) -> None:
        super().__init__(409, "policy_precedence_conflict")
        self.candidates = candidates


def stored[Record: TenantRecord](
    session: Session, tenant: UUID, model: type[Record], key: UUID, *, historical: bool
) -> Record:
    row = session.get(model, key)
    if row is None or row.tenant_id != tenant or (row.archived_at is not None and not historical):
        raise IdentityError(404, "not_found")
    return row


def target(
    session: Session,
    tenant: UUID,
    selectors: PolicyScope,
    on: date | None = None,
    *,
    historical: bool = False,
) -> Target:
    faculty_id, department_id = selectors.faculty_id, selectors.department_id
    if selectors.program_id:
        program = stored(
            session, tenant, AcademicProgram, selectors.program_id, historical=historical
        )
        department_id = program.department_id
    if department_id:
        department = stored(session, tenant, Department, department_id, historical=historical)
        faculty_id = department.faculty_id
    if faculty_id:
        stored(session, tenant, Faculty, faculty_id, historical=historical)
    if selectors.semester_id:
        term = stored(session, tenant, Semester, selectors.semester_id, historical=historical)
        if on is not None and not term.starts_on <= on <= term.ends_on:
            raise IdentityError(422, "policy_outside_semester")
    return Target(
        Scope(faculty_id=faculty_id, department_id=department_id),
        selectors.program_id,
        selectors.semester_id,
    )


class InstitutionalPolicies:
    def __init__(self, access: Access) -> None:
        self.access = access

    def _authorize(
        self, session: Session, tenant: UUID, actor: UUID, permission: Permission, scope: Scope
    ) -> Membership:
        account = session.get(Account, actor)
        member = self.access._member(session, tenant, actor)
        if (
            account is None
            or account.disabled_at is not None
            or member is None
            or not self.access._allowed(session, tenant, actor, permission, scope)
        ):
            raise IdentityError(404, "not_found")
        return member

    @staticmethod
    def _version(session: Session, tenant: UUID, policy_id: UUID) -> PolicyVersion:
        row = session.get(PolicyVersion, policy_id)
        if row is None or row.tenant_id != tenant:
            raise IdentityError(404, "not_found")
        return row

    @staticmethod
    def _history(session: Session, row: PolicyVersion) -> list[PolicyDecision]:
        return list(
            session.scalars(
                select(PolicyDecision)
                .where(
                    PolicyDecision.tenant_id == row.tenant_id, PolicyDecision.policy_id == row.id
                )
                .order_by(PolicyDecision.sequence)
            )
        )

    @staticmethod
    def _is_latest(session: Session, row: PolicyVersion) -> bool:
        latest = session.scalar(
            select(PolicyVersion.version)
            .where(
                PolicyVersion.tenant_id == row.tenant_id,
                PolicyVersion.series_id == row.series_id,
            )
            .order_by(PolicyVersion.version.desc())
            .limit(1)
        )
        return latest == row.version

    @staticmethod
    def _record(
        session: Session,
        row: PolicyVersion,
        actor: Membership,
        sequence: int,
        action: str,
        reason: str,
        replacement: PolicyVersion | None = None,
    ) -> None:
        session.add(
            PolicyDecision(
                tenant_id=row.tenant_id,
                policy_id=row.id,
                actor_id=actor.id,
                sequence=sequence,
                action=action,
                reason=reason,
                recorded_at=datetime.now(UTC),
                replacement_id=replacement.id if replacement else None,
                cutoff=replacement.starts_on if replacement else None,
            )
        )

    @staticmethod
    def _view(row: PolicyVersion, history: list[PolicyDecision]) -> dict[str, object]:
        event = history[-1]
        status = {
            "draft": "draft",
            "submit": "submitted",
            "approve": "approved",
            "reject": "rejected",
            "activate": "active",
            "supersede": "superseded",
            "expire": "expired",
        }[event.action]
        if status == "active" and datetime.now(UTC).date() >= row.ends_before:
            status = "expired"
        return {
            "id": row.id,
            "series_id": row.series_id,
            "version": row.version,
            "previous_id": row.previous_id,
            "revision": event.sequence,
            "status": status,
            "owner_id": row.owner_id,
            "approver_id": row.approver_id,
            "category": row.category,
            "scope": scope_of(row).model_dump(),
            "priority": row.priority,
            "starts_on": row.starts_on,
            "ends_before": row.ends_before,
            "source": row.source,
            "payload": row.payload,
            "created_at": row.created_at,
            "history": [
                {
                    "id": d.id,
                    "action": d.action,
                    "actor_id": d.actor_id,
                    "sequence": d.sequence,
                    "reason": d.reason,
                    "recorded_at": d.recorded_at,
                    "replacement_id": d.replacement_id,
                    "cutoff": d.cutoff,
                }
                for d in history
            ],
        }

    def create(self, principal: Principal, tenant: UUID, draft: PolicyDraft) -> dict[str, object]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            self.access._with_university_lock(session, tenant)
            teaching_date = None if draft.category is Category.PUBLICATION else draft.starts_on
            selected = target(session, tenant, draft.scope, teaching_date)
            if draft.scope.semester_id and teaching_date is not None:
                term = session.get(Semester, draft.scope.semester_id)
                assert term is not None
                if draft.ends_before.toordinal() > term.ends_on.toordinal() + 1:
                    raise IdentityError(422, "policy_outside_semester")
            owner = self._authorize(
                session, tenant, principal.account_id, Permission.POLICY_DRAFT, selected.scope
            )
            reviewer = session.get(Membership, draft.approver_id)
            if reviewer is None or reviewer.tenant_id != tenant or reviewer.id == owner.id:
                raise IdentityError(422, "policy_approver_required")
            try:
                self._authorize(
                    session, tenant, reviewer.account_id, Permission.POLICY_APPROVE, selected.scope
                )
            except IdentityError as error:
                raise IdentityError(422, "policy_approver_required") from error

            key = uuid4()
            previous = (
                self._version(session, tenant, draft.previous_id) if draft.previous_id else None
            )
            if previous:
                if scope_of(previous) != draft.scope or previous.category != draft.category:
                    raise IdentityError(422, "policy_series_scope")
                if not self._is_latest(session, previous):
                    raise IdentityError(409, "policy_stale_revision")
            row = PolicyVersion(
                id=key,
                tenant_id=tenant,
                series_id=previous.series_id if previous else key,
                version=previous.version + 1 if previous else 1,
                previous_id=draft.previous_id,
                owner_id=owner.id,
                approver_id=reviewer.id,
                category=draft.category.value,
                **draft.scope.model_dump(),
                starts_on=draft.starts_on,
                ends_before=draft.ends_before,
                priority=draft.priority,
                source=draft.source,
                payload=draft.payload,
                created_at=datetime.now(UTC),
            )
            session.add(row)
            session.flush()
            self._record(session, row, owner, 1, "draft", "draft_created")
            session.flush()
            return self._view(row, self._history(session, row))

    def get(self, principal: Principal, tenant: UUID, policy_id: UUID) -> dict[str, object]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            row = self._version(session, tenant, policy_id)
            selected = target(session, tenant, scope_of(row), historical=True)
            self._authorize(
                session, tenant, principal.account_id, Permission.POLICY_READ, selected.scope
            )
            return self._view(row, self._history(session, row))

    def list_versions(
        self, principal: Principal, tenant: UUID, selectors: PolicyScope, offset: int, limit: int
    ) -> list[dict[str, object]]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            selected = target(session, tenant, selectors)
            self._authorize(
                session, tenant, principal.account_id, Permission.POLICY_READ, selected.scope
            )
            rows = session.scalars(
                select(PolicyVersion)
                .where(
                    PolicyVersion.tenant_id == tenant,
                    PolicyVersion.faculty_id == selectors.faculty_id,
                    PolicyVersion.department_id == selectors.department_id,
                    PolicyVersion.program_id == selectors.program_id,
                    PolicyVersion.semester_id == selectors.semester_id,
                )
                .order_by(PolicyVersion.created_at.desc(), PolicyVersion.id)
                .offset(offset)
                .limit(limit)
            )
            return [self._view(row, self._history(session, row)) for row in rows]

    @staticmethod
    def _candidates(
        session: Session,
        tenant: UUID,
        category: str,
        starts: date,
        ends: date | None = None,
    ) -> list[EffectiveVersion]:
        statement = (
            select(PolicyVersion, PolicyDecision)
            .join(
                PolicyDecision,
                (PolicyDecision.policy_id == PolicyVersion.id)
                & (PolicyDecision.tenant_id == PolicyVersion.tenant_id),
            )
            .where(
                PolicyVersion.tenant_id == tenant,
                PolicyVersion.category == category,
                PolicyVersion.ends_before > starts,
                PolicyDecision.action.in_(("activate", "supersede")),
            )
        )
        statement = statement.where(
            PolicyVersion.starts_on < ends if ends else PolicyVersion.starts_on <= starts
        )
        activated, cutoffs = {}, {}
        for row, event in session.execute(statement):
            if event.action == "activate":
                activated[row.id] = (row, event)
            elif event.cutoff is not None:
                cutoffs[row.id] = event.cutoff
        return [
            EffectiveVersion(row, event, min(row.ends_before, cutoffs.get(row.id, row.ends_before)))
            for row, event in activated.values()
            if cutoffs.get(row.id, row.ends_before) > starts
        ]

    def _activate(
        self,
        session: Session,
        row: PolicyVersion,
        selected: Target,
        actor: Membership,
        replaces_id: UUID | None,
    ) -> None:
        if datetime.now(UTC).date() >= row.ends_before:
            raise IdentityError(409, "policy_expired")
        eligible = self._candidates(
            session, row.tenant_id, row.category, row.starts_on, row.ends_before
        )
        replacement_of = None
        for candidate in eligible:
            old = candidate.version
            same_series = old.series_id == row.series_id
            if old.id == replaces_id:
                if (
                    not same_series
                    or old.starts_on >= row.starts_on
                    or candidate.ends_before != old.ends_before
                ):
                    raise IdentityError(409, "policy_invalid_replacement")
                replacement_of = old
            elif same_series or (
                old.priority == row.priority
                and selected.overlaps(
                    target(session, row.tenant_id, scope_of(old), historical=True)
                )
            ):
                raise IdentityError(409, "policy_precedence_conflict")
        if replaces_id is not None:
            if replacement_of is None:
                raise IdentityError(409, "policy_invalid_replacement")
            history = self._history(session, replacement_of)
            self._record(
                session,
                replacement_of,
                actor,
                len(history) + 1,
                "supersede",
                "replaced_by_approved_version",
                row,
            )

    def decide(
        self,
        principal: Principal,
        tenant: UUID,
        policy_id: UUID,
        action: Action,
        command: DecisionCommand,
    ) -> dict[str, object]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            self.access._with_university_lock(session, tenant)
            row = self._version(session, tenant, policy_id)
            selected = target(session, tenant, scope_of(row))
            permission = (
                Permission.POLICY_DRAFT if action is Action.SUBMIT else Permission.POLICY_APPROVE
            )
            actor = self._authorize(
                session, tenant, principal.account_id, permission, selected.scope
            )
            if actor.id != (row.owner_id if action is Action.SUBMIT else row.approver_id):
                raise IdentityError(403, "policy_actor_not_assigned")
            history = self._history(session, row)
            if history[-1].sequence != command.expected_revision or (
                action is not Action.EXPIRE and not self._is_latest(session, row)
            ):
                raise IdentityError(409, "policy_stale_revision")
            required = {
                Action.SUBMIT: "draft",
                Action.APPROVE: "submit",
                Action.REJECT: "submit",
                Action.ACTIVATE: "approve",
                Action.EXPIRE: "activate",
            }[action]
            if history[-1].action != required:
                raise IdentityError(409, "policy_invalid_transition")
            if command.replaces_id is not None and action is not Action.ACTIVATE:
                raise IdentityError(422, "policy_invalid_replacement")
            if action is Action.ACTIVATE:
                self._activate(session, row, selected, actor, command.replaces_id)
            if action is Action.EXPIRE and datetime.now(UTC).date() < row.ends_before:
                raise IdentityError(409, "policy_still_effective")
            self._record(
                session, row, actor, command.expected_revision + 1, action.value, command.reason
            )
            session.flush()
            return self._view(row, self._history(session, row))

    @classmethod
    def resolve_in_transaction(
        cls, session: Session, tenant: UUID, selectors: PolicyScope, category: Category, on: date
    ) -> dict[str, object]:
        """Resolve in a tenant transaction and pin the returned evidence in future snapshots."""
        teaching_date = None if category is Category.PUBLICATION else on
        selected = target(session, tenant, selectors, teaching_date)
        matches = []
        for candidate in cls._candidates(session, tenant, category.value, on):
            try:
                applicable = target(session, tenant, scope_of(candidate.version))
            except IdentityError:
                # Archived academic scopes cannot apply to a live scheduling target.
                continue
            if applicable.covers(selected):
                matches.append(candidate)
        counts = Counter(item.version.priority for item in matches)
        if any(count > 1 for count in counts.values()):
            raise PolicyConflict(
                sorted(
                    (item for item in matches if counts[item.version.priority] > 1),
                    key=lambda item: (-item.version.priority, item.version.id),
                )
            )
        ranked = sorted(matches, key=lambda item: item.version.priority, reverse=True)
        return {
            "status": "resolved" if ranked else "unresolved",
            "category": category.value,
            "on": on,
            "scope": selectors.model_dump(),
            "rule": "highest_explicit_priority",
            "evaluated_at": datetime.now(UTC),
            "selected": ranked[0].reference() if ranked else None,
            "lower_precedence": [
                {"id": item.version.id, "priority": item.version.priority} for item in ranked[1:]
            ],
        }

    def resolve(
        self,
        principal: Principal,
        tenant: UUID,
        selectors: PolicyScope,
        category: Category,
        on: date,
    ) -> dict[str, object]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            teaching_date = None if category is Category.PUBLICATION else on
            selected = target(session, tenant, selectors, teaching_date)
            self._authorize(
                session, tenant, principal.account_id, Permission.POLICY_READ, selected.scope
            )
            return self.resolve_in_transaction(session, tenant, selectors, category, on)
