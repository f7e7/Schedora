import hashlib
import json
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from pydantic import ConfigDict, Field, JsonValue, TypeAdapter, ValidationError
from sqlalchemy import or_, select
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from schedora.academics import calendar, catalog, teaching
from schedora.academics.base import SemesterRecord
from schedora.academics.group_counts import require
from schedora.academics.institutional_policies import InstitutionalPolicies
from schedora.academics.policy_contract import Category, MergePayload, PolicyScope
from schedora.academics.recommendation_models import (
    AppliedSectionMerge,
    CourseMergeDecision,
    CourseMergeProposal,
)
from schedora.academics.schedule_contract import Contract, Policy
from schedora.academics.schedule_models import ComponentCapability, ScheduleLock
from schedora.academics.validation import InputError
from schedora.identity.access import Access
from schedora.identity.auth import Principal
from schedora.identity.policy import Permission, Role, Scope

JSON = TypeAdapter(dict[str, JsonValue])


class MergePair(Contract):
    source_section_id: UUID
    target_section_id: UUID


class MergeReview(Contract):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    action: Literal["approve", "reject"]
    expected_revision: int = Field(strict=True, ge=1)
    reason: str = Field(min_length=1, max_length=1000)


def rows[T: SemesterRecord](
    session: Session, tenant: UUID, term: UUID, model: type[T], *filters: ColumnElement[bool]
) -> list[T]:
    query = select(model).where(
        model.tenant_id == tenant, model.semester_id == term, model.archived_at.is_(None), *filters
    )
    return list(session.scalars(query.order_by(model.id)))


def merge_mapping(session: Session, tenant: UUID, term: UUID) -> dict[UUID, UUID]:
    return dict(
        session.execute(
            select(AppliedSectionMerge.source_id, AppliedSectionMerge.target_id).where(
                AppliedSectionMerge.tenant_id == tenant, AppliedSectionMerge.semester_id == term
            )
        ).all()
    )


class CourseMerges:
    def __init__(self, access: Access) -> None:
        self.access = access

    def _department_manager(
        self, session: Session, tenant: UUID, account: UUID, department: UUID
    ) -> bool:
        member = self.access._member(session, tenant, account)
        return member is not None and any(
            grant.role == Role.DEPARTMENT_MANAGER.value and grant.department_id == department
            for grant in self.access._grants(session, member)
        )

    def _authorize(
        self, session: Session, tenant: UUID, principal: Principal, department: UUID
    ) -> Scope:
        scope = Scope(
            department_id=department,
            faculty_id=require(session, tenant, catalog.Department, department).faculty_id,
        )
        if not (
            self._department_manager(session, tenant, principal.account_id, department)
            or self.access._allowed(
                session, tenant, principal.account_id, Permission.POLICY_APPROVE, scope
            )
            or self.access._allowed(
                session, tenant, principal.account_id, Permission.SCHEDULE_READ, scope
            )
        ):
            raise InputError(404, "not_found")
        return scope

    def _inspect(
        self, session: Session, principal: Principal, tenant: UUID, term: UUID, pair: MergePair
    ) -> tuple[UUID, dict[str, JsonValue], str]:
        source = require(session, tenant, teaching.Section, pair.source_section_id)
        target = require(session, tenant, teaching.Section, pair.target_section_id)
        left = require(session, tenant, teaching.Offering, source.offering_id)
        right = require(session, tenant, teaching.Offering, target.offering_id)
        self._authorize(session, tenant, principal, left.department_id)
        self._authorize(session, tenant, principal, right.department_id)
        if source.semester_id != term or target.semester_id != term or source.id == target.id:
            raise InputError(404, "not_found")
        if left.department_id != right.department_id:
            raise InputError(409, "cross_department_merge_governance_unresolved")
        if left.campus_id != right.campus_id:
            raise InputError(422, "merge_campus_mismatch")

        semester = require(session, tenant, catalog.Semester, term)
        resolved = InstitutionalPolicies.resolve_in_transaction(
            session,
            tenant,
            PolicyScope(department_id=left.department_id, semester_id=term),
            Category.MERGE,
            datetime.now(UTC).date(),
        )
        selected = resolved["selected"]
        if selected is None:
            raise InputError(409, "merge_policy_unresolved")
        policy = Policy.model_validate(selected)
        try:
            criteria = MergePayload.model_validate(policy.payload)
        except ValidationError as error:
            raise InputError(409, "merge_policy_payload_unresolved") from error

        mapping = merge_mapping(session, tenant, term)
        if {source.id, target.id} & (mapping.keys() | set(mapping.values())):
            raise InputError(409, "merge_section_already_linked")

        sections = {source.id, target.id}
        enrollments = rows(
            session, tenant, term, teaching.Enrollment, teaching.Enrollment.section_id.in_(sections)
        )
        left_people = {row.student_id for row in enrollments if row.section_id == source.id}
        right_people = {row.student_id for row in enrollments if row.section_id == target.id}
        people = left_people | right_people
        if len(left_people) > criteria.maximum_source_enrollment:
            raise InputError(422, "merge_enrollment_above_threshold")
        if target.capacity is None or len(people) > target.capacity:
            raise InputError(422, "merge_capacity_unverified")

        cohorts = {
            require(session, tenant, catalog.Student, student).admission_cohort_id
            for student in people
        }
        cohort_rows = [require(session, tenant, catalog.AdmissionCohort, key) for key in cohorts]
        curricula = {row.curriculum_version_id for row in cohort_rows}
        for program in sorted({row.program_id for row in cohort_rows}):
            scope = PolicyScope(program_id=program, semester_id=term)
            program_policy = InstitutionalPolicies.resolve_in_transaction(
                session, tenant, scope, Category.MERGE, datetime.now(UTC).date()
            )["selected"]
            if program_policy is None or Policy.model_validate(program_policy).id != policy.id:
                raise InputError(409, "merge_program_policy_reconciliation_required")
        equivalencies = []
        if left.course_id != right.course_id:
            if not criteria.allow_equivalent_courses or not curricula:
                raise InputError(422, "merge_equivalency_required")
            equivalencies = list(
                session.scalars(
                    select(catalog.CourseRelationship)
                    .where(
                        catalog.CourseRelationship.tenant_id == tenant,
                        catalog.CourseRelationship.archived_at.is_(None),
                        catalog.CourseRelationship.kind == "equivalency",
                        or_(
                            (catalog.CourseRelationship.course_id == left.course_id)
                            & (catalog.CourseRelationship.related_course_id == right.course_id),
                            (catalog.CourseRelationship.course_id == right.course_id)
                            & (catalog.CourseRelationship.related_course_id == left.course_id),
                        ),
                        catalog.CourseRelationship.curriculum_version_id.in_(curricula),
                    )
                    .order_by(catalog.CourseRelationship.id)
                )
            )
            if {r.curriculum_version_id for r in equivalencies} != curricula:
                raise InputError(422, "merge_equivalency_required")

        components = rows(
            session,
            tenant,
            term,
            teaching.SessionComponent,
            teaching.SessionComponent.section_id.in_(sections),
        )
        component_ids = {row.id for row in components}
        if not components or {
            (row.code, row.kind, row.required_contact_minutes)
            for row in components
            if row.section_id == source.id
        } != {
            (row.code, row.kind, row.required_contact_minutes)
            for row in components
            if row.section_id == target.id
        }:
            raise InputError(422, "merge_contact_obligation_mismatch")
        if rows(
            session,
            tenant,
            term,
            teaching.ComponentAudience,
            teaching.ComponentAudience.component_id.in_(component_ids),
        ):
            raise InputError(422, "merge_audience_reconciliation_required")

        allocations = rows(
            session,
            tenant,
            term,
            teaching.ComponentResource,
            teaching.ComponentResource.component_id.in_(component_ids),
        )
        capabilities = rows(
            session,
            tenant,
            term,
            ComponentCapability,
            ComponentCapability.component_id.in_(component_ids),
        )
        assignments = rows(
            session,
            tenant,
            term,
            teaching.TeachingAssignment,
            teaching.TeachingAssignment.component_id.in_(component_ids),
        )
        source_components = {c.id for c in components if c.section_id == source.id}
        target_components = component_ids - source_components
        if not target_components <= {a.component_id for a in assignments}:
            raise InputError(422, "merge_target_assignment_missing")
        by_code = {c.id: c.code for c in components}
        resource_requirements = {
            (row.component_id, (by_code[row.component_id], str(row.resource_id), str(row.quantity)))
            for row in allocations
        } | {
            (row.component_id, (by_code[row.component_id], row.capability)) for row in capabilities
        }
        if {
            entry for component, entry in resource_requirements if component in source_components
        } != {
            entry for component, entry in resource_requirements if component in target_components
        }:
            raise InputError(422, "merge_resource_reconciliation_required")

        occurrences = rows(
            session,
            tenant,
            term,
            calendar.TeachingOccurrence,
            calendar.TeachingOccurrence.component_id.in_(component_ids),
        )
        source_occurrences = {r.id for r in occurrences if r.component_id in source_components}
        if any(row.starts_at <= datetime.now(UTC) for row in occurrences):
            raise InputError(409, "merge_teaching_already_started")
        if rows(
            session, tenant, term, ScheduleLock, ScheduleLock.occurrence_id.in_(source_occurrences)
        ):
            raise InputError(409, "merge_occurrence_locked")

        evidence = JSON.validate_python(
            {
                "status": "eligible_pending_approval",
                "policy": policy.model_dump(mode="json"),
                "source_offering_id": str(left.id),
                "source_course_id": str(left.course_id),
                "target_course_id": str(right.course_id),
                "target_offering_id": str(right.id),
                "source_section_id": str(source.id),
                "target_section_id": str(target.id),
                "department_id": str(left.department_id),
                "semester_id": str(semester.id),
                "source_enrollment": len(left_people),
                "target_enrollment": len(right_people),
                "combined_enrollment": len(people),
                "target_capacity": target.capacity,
                "remaining_target_capacity": target.capacity - len(people),
                "contact_minutes_by_component": {
                    c.code: c.required_contact_minutes
                    for c in components
                    if c.section_id == target.id
                },
                "curriculum_ids": sorted(map(str, curricula)),
                "equivalency_ids": [str(row.id) for row in equivalencies],
                "source_instructors": sorted(
                    str(a.professor_id) for a in assignments if a.component_id in source_components
                ),
                "target_instructors": sorted(
                    str(a.professor_id) for a in assignments if a.component_id in target_components
                ),
                "resource_ids": sorted({str(a.resource_id) for a in allocations}),
                "source_occurrence_ids": sorted(map(str, source_occurrences)),
                "risks": ["fresh_snapshot_and_timetable_validation_required"],
                "revisions": {
                    str(row.id): row.revision
                    for row in (
                        semester,
                        source,
                        target,
                        left,
                        right,
                        *enrollments,
                        *equivalencies,
                        *components,
                        *allocations,
                        *capabilities,
                        *assignments,
                        *occurrences,
                    )
                },
            }
        )
        digest = hashlib.sha256(json.dumps(evidence, sort_keys=True).encode()).hexdigest()
        return left.department_id, evidence, digest

    @staticmethod
    def _view(
        proposal: CourseMergeProposal, decisions: list[CourseMergeDecision]
    ) -> dict[str, object]:
        state = "pending"
        if decisions:
            state = {"applied": "applied", "rejected": "rejected"}.get(
                decisions[-1].action, "pending"
            )
        return {
            "id": proposal.id,
            "revision": 1 + len(decisions),
            "status": state,
            "evidence": proposal.evidence,
            "fingerprint": proposal.fingerprint,
            "decisions": [
                {
                    "action": row.action,
                    "actor_id": row.actor_id,
                    "reason": row.reason,
                    "created_at": row.created_at,
                }
                for row in decisions
            ],
        }

    def candidates(
        self, principal: Principal, tenant: UUID, term: UUID, source_id: UUID
    ) -> dict[str, object]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            source = require(session, tenant, teaching.Section, source_id)
            offering = require(session, tenant, teaching.Offering, source.offering_id)
            self._authorize(session, tenant, principal, offering.department_id)
            if source.semester_id != term:
                raise InputError(404, "not_found")
            targets = list(
                session.scalars(
                    select(teaching.Section.id)
                    .join(teaching.Offering, teaching.Offering.id == teaching.Section.offering_id)
                    .where(
                        teaching.Section.tenant_id == tenant,
                        teaching.Section.semester_id == term,
                        teaching.Section.archived_at.is_(None),
                        teaching.Section.id != source.id,
                        teaching.Offering.archived_at.is_(None),
                        teaching.Offering.department_id == offering.department_id,
                        teaching.Offering.campus_id == offering.campus_id,
                    )
                    .order_by(teaching.Section.id)
                    .limit(51)
                )
            )
            eligible = []
            rejected = []
            for target in targets[:50]:
                try:
                    _, evidence, _ = self._inspect(
                        session,
                        principal,
                        tenant,
                        term,
                        MergePair(source_section_id=source_id, target_section_id=target),
                    )
                except InputError as error:
                    rejected.append({"target_section_id": str(target), "code": error.code})
                else:
                    eligible.append(evidence)
            return {"eligible": eligible, "excluded": rejected, "truncated": len(targets) > 50}

    def propose(
        self, principal: Principal, tenant: UUID, term: UUID, pair: MergePair
    ) -> dict[str, object]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            self.access._with_university_lock(session, tenant)
            department, evidence, digest = self._inspect(session, principal, tenant, term, pair)
            item = CourseMergeProposal(
                tenant_id=tenant,
                semester_id=term,
                department_id=department,
                source_id=pair.source_section_id,
                target_id=pair.target_section_id,
                actor_id=principal.account_id,
                created_at=datetime.now(UTC),
                fingerprint=digest,
                evidence=evidence,
            )
            session.add(item)
            session.flush()
            return self._view(item, [])

    def review(
        self,
        principal: Principal,
        tenant: UUID,
        term: UUID,
        key: UUID,
        command: MergeReview | None = None,
    ) -> dict[str, object]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            if command is not None:
                self.access._with_university_lock(session, tenant)
            proposal = session.get(CourseMergeProposal, key)
            if proposal is None or proposal.tenant_id != tenant or proposal.semester_id != term:
                raise InputError(404, "not_found")
            scope = self._authorize(session, tenant, principal, proposal.department_id)
            events = list(
                session.scalars(
                    select(CourseMergeDecision)
                    .where(
                        CourseMergeDecision.tenant_id == tenant,
                        CourseMergeDecision.proposal_id == key,
                    )
                    .order_by(CourseMergeDecision.sequence)
                )
            )
            if command is None:
                return self._view(proposal, events)
            policy = Policy.model_validate(proposal.evidence["policy"])
            approvers = set(MergePayload.model_validate(policy.payload).additional_approver_ids)
            manager = self._department_manager(
                session, tenant, principal.account_id, proposal.department_id
            )
            additional = principal.account_id in approvers and self.access._allowed(
                session, tenant, principal.account_id, Permission.POLICY_APPROVE, scope
            )
            if not (manager or additional):
                raise InputError(404, "not_found")
            if (
                len(events) + 1 != command.expected_revision
                or any(row.action in {"rejected", "applied"} for row in events)
                or any(row.actor_id == principal.account_id for row in events)
            ):
                raise InputError(409, "stale_merge_decision")
            if command.action == "approve":
                try:
                    _, _, fingerprint = self._inspect(
                        session,
                        principal,
                        tenant,
                        term,
                        MergePair(
                            source_section_id=proposal.source_id,
                            target_section_id=proposal.target_id,
                        ),
                    )
                except InputError as error:
                    raise InputError(409, "stale_merge_inputs") from error
                if fingerprint != proposal.fingerprint:
                    raise InputError(409, "stale_merge_inputs")
            action = "rejected"
            if command.action == "approve":
                action = "additional_approved" if additional else "department_approved"
                if action == "department_approved" and any(row.action == action for row in events):
                    raise InputError(409, "duplicate_department_approval")
            event = CourseMergeDecision(
                tenant_id=tenant,
                proposal_id=key,
                actor_id=principal.account_id,
                sequence=len(events) + 1,
                action=action,
                reason=command.reason,
                created_at=datetime.now(UTC),
            )
            session.add(event)
            events.append(event)
            if (
                action != "rejected"
                and any(row.action == "department_approved" for row in events)
                and approvers
                <= {row.actor_id for row in events if row.action == "additional_approved"}
            ):
                for decision in events:
                    if decision.action == "department_approved" and not self._department_manager(
                        session, tenant, decision.actor_id, proposal.department_id
                    ):
                        raise InputError(409, "merge_approval_authority_revoked")
                    if decision.action == "additional_approved" and not self.access._allowed(
                        session, tenant, decision.actor_id, Permission.POLICY_APPROVE, scope
                    ):
                        raise InputError(409, "merge_approval_authority_revoked")
                session.flush()
                self._apply(session, proposal, principal, events)
            session.flush()
            return self._view(proposal, events)

    @staticmethod
    def _apply(
        session: Session,
        proposal: CourseMergeProposal,
        principal: Principal,
        events: list[CourseMergeDecision],
    ) -> None:
        session.add(
            AppliedSectionMerge(
                tenant_id=proposal.tenant_id,
                semester_id=proposal.semester_id,
                source_id=proposal.source_id,
                target_id=proposal.target_id,
                proposal_id=proposal.id,
            )
        )
        event = CourseMergeDecision(
            tenant_id=proposal.tenant_id,
            proposal_id=proposal.id,
            actor_id=principal.account_id,
            sequence=len(events) + 1,
            action="applied",
            reason="approved_section_consolidation",
            created_at=datetime.now(UTC),
        )
        session.add(event)
        events.append(event)
