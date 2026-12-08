from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import JsonValue
from sqlalchemy import select
from sqlalchemy.orm import Session

from schedora.academics.governance_models import PresidentialSubmission
from schedora.academics.publication_amendments import PLACEMENTS, active, amendment_for
from schedora.academics.publication_models import Publication
from schedora.academics.report_projection import PERSONAL, TARGETS, Facts, Kind, Visit
from schedora.academics.scenario_repair import fixed_score
from schedora.academics.schedule_contract import Snapshot, Validation
from schedora.academics.schedule_models import ScheduleRevision
from schedora.academics.schedule_service import ScheduleService
from schedora.academics.solver_contract import SolverConfig
from schedora.academics.solver_models import SchedulingAlternative, SchedulingJob
from schedora.academics.validation import InputError
from schedora.identity.access import UNIVERSITY_SCOPE, grant_scope
from schedora.identity.auth import Principal
from schedora.identity.policy import PERMISSIONS, Permission, Role, Scope

Row = dict[str, JsonValue]


@dataclass(frozen=True)
class Audience:
    scopes: tuple[Scope, ...]
    subject: UUID | None = None

    @property
    def global_read(self) -> bool:
        return UNIVERSITY_SCOPE in self.scopes

    def permits(self, visit: Visit, kind: Kind) -> bool:
        if kind == "student":
            return self.subject in visit.component.students
        if kind == "instructor":
            return any(row.id == self.subject for row in visit.component.instructors)
        return any(scope.covers(visit.scope) for scope in self.scopes)

    def owns(self, scope: Scope | None) -> bool:
        return scope is not None and any(
            Scope(faculty_id=grant.faculty_id, department_id=grant.department_id).covers(scope)
            for grant in self.scopes
        )


@dataclass(frozen=True)
class Report:
    revision_id: UUID
    publication_id: UUID | None
    kind: Kind
    rows: list[Row]
    summary: Row

    def data(self) -> Row:
        return {
            "revision_id": str(self.revision_id),
            "publication_id": str(self.publication_id) if self.publication_id else None,
            "kind": self.kind,
            "rows": list(self.rows),
            "summary": self.summary,
        }


@dataclass(frozen=True)
class CalendarChange:
    row: Row
    sequence: int
    stamp: datetime
    cancelled: bool


def minutes(visit: Visit) -> int:
    return int((visit.placement.ends_at - visit.placement.starts_at).total_seconds() // 60)


def workload(visits: list[Visit], subject: UUID | None) -> list[Row]:
    credits: dict[UUID, dict[UUID, Decimal]] = defaultdict(dict)
    contact: Counter[UUID] = Counter()
    for visit in visits:
        for teacher in visit.component.instructors:
            if subject is not None and subject != teacher.id:
                continue
            contact[teacher.id] += minutes(visit)
            credits[teacher.id][teacher.assignment_id] = teacher.credits
    return [
        {
            "instructor_id": str(key),
            "contact_minutes": contact[key],
            "allocated_credits": str(sum(credits[key].values(), Decimal(0))),
        }
        for key in sorted(credits)
    ]


def coverage(visits: list[Visit], facts: Facts, audience: Audience) -> list[Row]:
    expected: dict[tuple[str, UUID], dict[UUID, int]] = defaultdict(dict)
    placed: Counter[tuple[str, UUID]] = Counter()
    for visit in visits:
        dimensions = [("course", visit.component.course_id)] + [
            ("group", group)
            for group in visit.group_ids
            if audience.owns(facts.academic_scope("student_groups", group))
        ]
        for key in dimensions:
            expected[key][visit.component.id] = visit.component.required_minutes
            placed[key] += minutes(visit)
    return [
        {
            "dimension": key[0],
            "id": str(key[1]),
            "required_minutes": sum(expected[key].values()),
            "placed_minutes": placed[key],
        }
        for key in sorted(expected)
    ]


class Reports:
    def __init__(self, service: ScheduleService) -> None:
        self.service = service
        self.access = service.access

    def audience(
        self, session: Session, principal: Principal, tenant: UUID, kind: Kind, export: bool
    ) -> Audience:
        member = self.access._member(session, tenant, principal.account_id)
        if member is None:
            raise InputError(404, "not_found")
        grants = self.access._grants(session, member)
        if kind in PERSONAL:
            role = Role.STUDENT if kind == "student" else Role.PROFESSOR
            subject = member.student_id if kind == "student" else member.professor_id
            if subject is None or not any(g.role == role.value for g in grants):
                raise InputError(404, "not_found")
            return Audience((), subject)
        permission = Permission.REPORT_EXPORT if export else Permission.REPORT_READ
        scopes = tuple(
            grant_scope(grant) for grant in grants if permission in PERMISSIONS[Role(grant.role)]
        )
        if not scopes or (kind == "history" and UNIVERSITY_SCOPE not in scopes):
            raise InputError(404, "not_found")
        return Audience(scopes)

    def versions(self, principal: Principal, tenant: UUID, term: UUID, kind: Kind) -> list[Row]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            audience = self.audience(session, principal, tenant, kind, False)
            current = active(session, tenant, term)
            if not current:
                return []
            versions = (current,) if kind in PERSONAL else self.lineage(session, current)
            output: list[Row] = []
            for row in versions:
                if not audience.global_read and kind not in PERSONAL:
                    _, _, _, _, visits = self.projection(
                        session,
                        tenant,
                        term,
                        row.revision_id,
                        audience,
                        kind,
                        None,
                    )
                    if not visits:
                        continue
                output.append(
                    {
                        "revision_id": str(row.revision_id),
                        "publication_id": str(row.id),
                        "active": row.id == current.id,
                        "published_at": row.created_at.isoformat(),
                    }
                )
            return output

    @staticmethod
    def lineage(session: Session, row: Publication) -> list[Publication]:
        result = [row]
        previous_id = row.previous_id
        while previous_id is not None:
            previous = session.get(Publication, previous_id)
            if previous is None:
                raise InputError(409, "report_publication_lineage")
            result.append(previous)
            previous_id = previous.previous_id
        return result

    def projection(
        self,
        session: Session,
        tenant: UUID,
        term: UUID,
        revision_id: UUID,
        audience: Audience,
        kind: Kind,
        target: UUID | None,
    ) -> tuple[ScheduleRevision, Snapshot, Facts, list[Visit], list[Visit]]:
        revision = self.service._revision(session, tenant, term, revision_id)
        stored = self.service._snapshot(session, tenant, term, revision.snapshot_id)
        snapshot = Snapshot.model_validate(stored.payload)
        if snapshot.digest() != stored.digest:
            raise InputError(409, "report_snapshot_digest")
        facts = Facts(snapshot)
        placements = sorted(
            PLACEMENTS.validate_python(revision.placements),
            key=lambda item: (item.starts_at, item.occurrence_id),
        )
        visits = [facts.visit(item) for item in placements]
        if target and kind in {"group", "program"}:
            table = "student_groups" if kind == "group" else "academic_programs"
            if not audience.owns(facts.academic_scope(table, target)):
                raise InputError(404, "not_found")
        visible = [visit for visit in visits if audience.permits(visit, kind)]
        if kind in {"group", "program"}:
            is_group = kind == "group"
            table = "student_groups" if is_group else "academic_programs"
            visible = [
                visit
                for visit in visible
                if any(
                    audience.owns(facts.academic_scope(table, key))
                    for key in (visit.group_ids if is_group else visit.program_ids)
                )
            ]
        return (
            revision,
            snapshot,
            facts,
            visits,
            [visit for visit in visible if visit.matches(kind, target)],
        )

    @staticmethod
    def calendar_history(
        chain: list[tuple[Publication, list[Visit]]],
    ) -> list[CalendarChange]:
        versions: dict[str, CalendarChange] = {}
        visible_last: dict[str, Row] = {}
        for sequence, (publication, visits) in enumerate(reversed(chain), 1):
            current = {str(visit.placement.occurrence_id): visit.row() for visit in visits}
            for identifier in visible_last.keys() - current.keys():
                versions[identifier] = CalendarChange(
                    visible_last[identifier], sequence, publication.created_at, True
                )
            for identifier, row in current.items():
                versions[identifier] = CalendarChange(row, sequence, publication.created_at, False)
            visible_last = current
        return sorted(versions.values(), key=lambda event: str(event.row["occurrence_id"]))

    def report(
        self,
        principal: Principal,
        tenant: UUID,
        term: UUID,
        revision_id: UUID,
        kind: Kind,
        *,
        target: UUID | None = None,
        export: bool = False,
        calendar: bool = False,
    ) -> tuple[Report, list[CalendarChange]]:
        self.access._mode(tenant)
        if target is not None and kind not in TARGETS:
            raise InputError(422, "report_target_not_permitted", "target_id")
        with self.access.db.tenant_transaction(tenant) as session:
            audience = self.audience(session, principal, tenant, kind, export)
            published = session.scalar(
                select(Publication).where(
                    Publication.tenant_id == tenant,
                    Publication.semester_id == term,
                    Publication.revision_id == revision_id,
                )
            )
            if kind in PERSONAL:
                current = active(session, tenant, term)
                if current is None or current.revision_id != revision_id:
                    raise InputError(404, "not_found")
            if published is None:
                raise InputError(404, "not_found")
            revision, snapshot, facts, _, visits = self.projection(
                session,
                tenant,
                term,
                revision_id,
                audience,
                kind,
                target,
            )
            target_scope = (
                facts.academic_scope(
                    "student_groups" if kind == "group" else "academic_programs", target
                )
                if target and kind in {"group", "program"}
                else None
            )
            permitted_empty = target_scope is not None and any(
                scope.covers(target_scope) for scope in audience.scopes
            )
            if (
                not visits
                and kind not in PERSONAL
                and not permitted_empty
                and (target or not audience.global_read)
            ):
                raise InputError(404, "not_found")
            validation = Validation.model_validate(published.validation)
            summary: Row = {
                "visible_meetings": len(visits),
                "visible_contact_minutes": sum(map(minutes, visits)),
            }
            rows = [visit.row() for visit in visits]
            if kind in {"group", "program"}:
                is_group = kind == "group"
                table = "student_groups" if is_group else "academic_programs"
                for row, visit in zip(rows, visits, strict=True):
                    ids = visit.group_ids if is_group else visit.program_ids
                    row["academic_groups" if is_group else "academic_programs"] = [
                        {"id": str(key), "name": facts.get(table, key).get("name")}
                        for key in sorted(ids)
                        if (target is None or key == target)
                        and audience.owns(facts.academic_scope(table, key))
                    ]
            if kind == "instructor":
                summary["workload"] = list(workload(visits, audience.subject))
            if kind == "workload":
                rows = workload(visits, None)
            if kind == "coverage":
                rows = coverage(visits, facts, audience)
            if kind in {"room", "resource"}:
                rows, counts = utilization(visits, facts, kind, target)
                summary["utilization"] = list(counts)
            if kind in {"quality", "evidence"}:
                rows, quality = self.quality(
                    session, published, revision, snapshot, validation, visits, audience, kind
                )
                summary.update(quality)
            if kind == "history":
                rows = []
                for publication in self.lineage(session, published):
                    amendment = amendment_for(session, tenant, term, publication.revision_id)
                    rows.append(
                        {
                            "publication_id": str(publication.id),
                            "revision_id": str(publication.revision_id),
                            "published_at": publication.created_at.isoformat(),
                            "reason": amendment.reason if amendment else None,
                            "affected_occurrences": len(amendment.affected) if amendment else 0,
                        }
                    )
            changes: list[CalendarChange] = []
            if calendar:
                chain = [(published, visits)]
                for earlier_publication in self.lineage(session, published)[1:]:
                    try:
                        _, _, _, _, earlier = self.projection(
                            session,
                            tenant,
                            term,
                            earlier_publication.revision_id,
                            audience,
                            kind,
                            target,
                        )
                    except InputError as error:
                        if error.status != 404:
                            raise
                        earlier = []
                    chain.append((earlier_publication, earlier))
                changes = self.calendar_history(chain)
            return Report(revision_id, published.id, kind, rows, summary), changes

    @staticmethod
    def quality(
        session: Session,
        publication: Publication,
        revision: ScheduleRevision,
        snapshot: Snapshot,
        validation: Validation,
        visits: list[Visit],
        audience: Audience,
        kind: Kind,
    ) -> tuple[list[Row], Row]:
        ids = {visit.placement.occurrence_id for visit in visits}
        hard: list[Row] = []
        negotiable: list[Row] = []
        for source, target in (
            (validation.hard_violations, hard),
            (validation.negotiable_conflicts, negotiable),
        ):
            for finding in source:
                if audience.global_read or (
                    finding.occurrence_ids and set(finding.occurrence_ids) <= ids
                ):
                    target.append(
                        {
                            "code": finding.code,
                            "occurrences": list(map(str, finding.occurrence_ids)),
                        }
                    )
        summary: Row = {
            "hard_valid": validation.valid if audience.global_read else None,
            "complete": validation.complete if audience.global_read else None,
            "within_negotiable_budget": validation.within_negotiable_budget
            if audience.global_read
            else None,
            "visible_hard_violations": len(hard),
            "visible_negotiable_conflicts": len(negotiable),
            "match_score": None,
            "score_status": "scope_limited",
            "validator_version": validation.validator_version,
        }
        if audience.global_read:
            summary["snapshot_digest"] = validation.snapshot_digest
            submitted = session.get(PresidentialSubmission, publication.submission_id)
            job = session.get(SchedulingJob, submitted.round_id) if submitted else None
            alternative = session.scalar(
                select(SchedulingAlternative)
                .where(
                    SchedulingAlternative.tenant_id == publication.tenant_id,
                    SchedulingAlternative.semester_id == publication.semester_id,
                    SchedulingAlternative.revision_id == revision.id,
                )
                .limit(1)
            )
            summary["score_status"] = "unavailable"
            if alternative and alternative.score:
                summary["match_score"] = alternative.score
                summary["score_status"] = "stored_exact_revision"
            elif job and kind == "quality":
                score = fixed_score(
                    snapshot,
                    [item.placement for item in visits],
                    revision.snapshot_id,
                    revision.id,
                    SolverConfig.model_validate(job.configuration),
                )
                if score is not None:
                    summary["match_score"] = score.model_dump(mode="json")
                    summary["score_status"] = "evaluated_exact_revision"
            if job and job.result:
                summary["source_job_id"] = str(job.id)
                summary["source_job_outcome"] = job.result.get("outcome")
                summary["source_solver_version"] = job.result.get("solver_version")
        return [*hard, *negotiable], summary


def utilization(
    visits: list[Visit],
    facts: Facts,
    kind: Kind,
    target: UUID | None,
) -> tuple[list[Row], list[Row]]:
    rows: list[Row] = []
    allocated: Counter[UUID] = Counter()
    labels: dict[UUID, tuple[str, int]] = {}
    for visit in visits:
        resources = (
            [(visit.placement.space_id, visit.room, visit.room_capacity, 1)]
            if kind == "room"
            else [
                (
                    use.id,
                    facts.resource_labels[use.id],
                    facts.resource_capacities[use.id],
                    use.quantity,
                )
                for use in visit.component.resources
                if target is None or target == use.id
            ]
        )
        for key, label, capacity, quantity in resources:
            rows.append(
                {**visit.row(), "facility_id": str(key), "facility": label, "units": quantity}
            )
            allocated[key] += quantity * minutes(visit)
            labels[key] = (label, capacity)
    return rows, [
        {
            "facility_id": str(key),
            "facility": labels[key][0],
            "capacity": labels[key][1],
            "allocated_unit_minutes": allocated[key],
        }
        for key in sorted(allocated)
    ]
