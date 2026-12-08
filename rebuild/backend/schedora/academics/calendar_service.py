import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi.encoders import jsonable_encoder
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from schedora.academics.base import SemesterRecord
from schedora.academics.calendar import (
    AcademicCalendar,
    AcademicWeek,
    CalendarDay,
    CalendarTimeSlot,
    CalendarWorkingDay,
    RecurringSession,
    RecurringSessionWeek,
    SessionException,
    TeachingOccurrence,
)
from schedora.academics.catalog import ProfessorEmployment, Semester
from schedora.academics.management_models import AcademicChange
from schedora.academics.recurrence import (
    CalendarRules,
    Expansion,
    Occurrence,
    Override,
    Problem,
    SessionRule,
    Week,
    expand,
)
from schedora.academics.repository import AcademicRecordNotFound, AcademicRepository
from schedora.academics.service import AcademicService
from schedora.academics.teaching import Offering, Section, SessionComponent, TeachingAssignment
from schedora.academics.validation import InputError
from schedora.identity.access import Access
from schedora.identity.auth import Principal
from schedora.identity.policy import Permission, Scope


@dataclass(frozen=True)
class Interval:
    id: UUID
    component_id: UUID
    starts_at: datetime
    ends_at: datetime
    planned: Occurrence | None = None


@dataclass
class Plan:
    semester: Semester
    calendar: AcademicCalendar
    expansion: Expansion
    manual_matches: set[tuple[UUID, date]]
    coverage: list[dict[str, object]]

    def payload(self) -> dict[str, object]:
        return {
            "calendar_id": self.calendar.id,
            "semester_id": self.semester.id,
            "timezone": self.calendar.timezone,
            "starts_on": self.semester.starts_on,
            "ends_on": self.semester.ends_on,
            **asdict(self.expansion),
            "coverage": self.coverage,
            "manual_matches": len(self.manual_matches),
        }

    def fingerprint(self) -> str:
        payload = self.payload()
        payload["manual_matches"] = sorted(self.manual_matches)
        canonical = json.dumps(jsonable_encoder(payload), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).hexdigest()


def overlaps(
    proposed: list[Occurrence],
    existing: list[Interval],
    assigned: dict[UUID, set[UUID]],
) -> list[Problem]:
    candidates = existing + [
        Interval(row.session_id, row.component_id, row.starts_at, row.ends_at, row)
        for row in proposed
    ]
    active: list[Interval] = []
    conflicts: list[Problem] = []
    for candidate in sorted(candidates, key=lambda row: (row.starts_at, row.id)):
        active = [row for row in active if row.ends_at > candidate.starts_at]
        for previous in active:
            target = candidate.planned or previous.planned
            if target is None:
                continue
            other = previous if candidate.planned else candidate
            if candidate.component_id == previous.component_id:
                code = "overlapping_component"
            elif assigned.get(candidate.component_id, set()) & assigned.get(
                previous.component_id, set()
            ):
                code = "overlapping_professor"
            else:
                continue
            conflicts.append(Problem(code, target.session_id, target.source_date, other.id))
        active.append(candidate)
    return conflicts


class CalendarService:
    def __init__(self, access: Access) -> None:
        self.access = access
        self.db = access.db

    def preview(self, principal: Principal, tenant: UUID, calendar_id: UUID) -> dict[str, object]:
        self.access._mode(tenant)
        with self.db.tenant_transaction(tenant) as session:
            self._authorize(session, principal, tenant)
            plan = self._plan(session, tenant, calendar_id)
            return {**plan.payload(), "fingerprint": plan.fingerprint()}

    def generate(
        self,
        principal: Principal,
        tenant: UUID,
        calendar_id: UUID,
        fingerprint: str,
    ) -> dict[str, object]:
        self.access._mode(tenant)
        with self.db.tenant_transaction(tenant) as session:
            self._authorize(session, principal, tenant)
            plan = self._plan(session, tenant, calendar_id)
            if plan.fingerprint() != fingerprint:
                raise InputError(409, "calendar_preview_changed")
            if plan.expansion.problems:
                raise InputError(409, "calendar_has_conflicts")
            counts = self._materialize(session, tenant, plan)
            if any(counts[key] for key in ("created", "updated", "archived")):
                session.add(
                    AcademicChange(
                        tenant_id=tenant,
                        actor_id=principal.account_id,
                        catalog="academic_calendars",
                        record_id=calendar_id,
                        action="generate",
                        record_revision=plan.calendar.revision,
                        created_at=datetime.now(UTC),
                    )
                )
            return {**counts, "status": "generated", "coverage": plan.coverage}

    def occurrences(
        self, principal: Principal, tenant: UUID, calendar_id: UUID
    ) -> list[dict[str, object]]:
        self.access._mode(tenant)
        with self.db.tenant_transaction(tenant) as session:
            self._authorize(session, principal, tenant)
            calendar = self._calendar(session, tenant, calendar_id)
            rows = self._rows(
                session,
                TeachingOccurrence,
                tenant,
                calendar.semester_id,
                TeachingOccurrence.calendar_id == calendar_id,
            )
            return [
                {
                    "id": row.id,
                    "component_id": row.component_id,
                    "session_id": row.recurring_session_id,
                    "source_date": row.source_date,
                    "academic_date": row.academic_date,
                    "starts_at": row.starts_at,
                    "ends_at": row.ends_at,
                }
                for row in sorted(rows, key=lambda item: (item.starts_at, item.id))
            ]

    def _authorize(self, session: Session, principal: Principal, tenant: UUID) -> None:
        if not self.access._allowed(
            session, tenant, principal.account_id, Permission.MEMBERS, Scope()
        ):
            raise InputError(404, "not_found")
        # Academic changes and grant revocation take this same university lock.
        self.access._with_university_lock(session, tenant)
        if not self.access._allowed(
            session, tenant, principal.account_id, Permission.MEMBERS, Scope()
        ):
            raise InputError(404, "not_found")

    @staticmethod
    def _calendar(session: Session, tenant: UUID, calendar_id: UUID) -> AcademicCalendar:
        try:
            return AcademicRepository(session, tenant).require(AcademicCalendar, calendar_id)
        except AcademicRecordNotFound:
            raise InputError(404, "not_found") from None

    @staticmethod
    def _rows[Record: SemesterRecord](
        session: Session,
        model: type[Record],
        tenant: UUID,
        semester: UUID,
        *clauses: ColumnElement[bool],
    ) -> list[Record]:
        return list(
            session.scalars(
                select(model).where(
                    model.tenant_id == tenant,
                    model.semester_id == semester,
                    model.archived_at.is_(None),
                    *clauses,
                )
            )
        )

    def _plan(
        self, session: Session, tenant: UUID, calendar_id: UUID, *, check_placements: bool = True
    ) -> Plan:
        calendar = self._calendar(session, tenant, calendar_id)
        repo = AcademicRepository(session, tenant)
        term = repo.require(Semester, calendar.semester_id)
        weeks = self._rows(
            session, AcademicWeek, tenant, term.id, AcademicWeek.calendar_id == calendar_id
        )
        days = self._rows(
            session, CalendarDay, tenant, term.id, CalendarDay.calendar_id == calendar_id
        )
        working = self._rows(
            session,
            CalendarWorkingDay,
            tenant,
            term.id,
            CalendarWorkingDay.calendar_id == calendar_id,
        )
        slots = {
            row.id: row
            for row in self._rows(
                session,
                CalendarTimeSlot,
                tenant,
                term.id,
                CalendarTimeSlot.calendar_id == calendar_id,
            )
        }
        selected: dict[UUID, set[UUID]] = {}
        for link in self._rows(
            session,
            RecurringSessionWeek,
            tenant,
            term.id,
            RecurringSessionWeek.calendar_id == calendar_id,
        ):
            selected.setdefault(link.recurring_session_id, set()).add(link.academic_week_id)
        settings = CalendarRules(
            term.starts_on,
            term.ends_on,
            ZoneInfo(calendar.timezone),
            frozenset(row.weekday for row in working),
            tuple(
                Week(row.id, row.starts_on, row.ends_on, row.parity, row.is_teaching)
                for row in weeks
            ),
            {row.academic_date: row.kind for row in days},
        )
        rules, components, problems = self._rules(repo, calendar, slots, selected)
        rule_ids = [rule.id for rule in rules]
        overrides = self._rows(
            session,
            SessionException,
            tenant,
            term.id,
            SessionException.recurring_session_id.in_(rule_ids),
        )
        result = expand(
            settings,
            rules,
            [
                Override(
                    e.recurring_session_id,
                    e.source_date,
                    e.action,
                    e.replacement_date,
                    e.replacement_start,
                    e.replacement_minutes,
                    e.fold,
                )
                for e in overrides
            ],
        )
        result.problems.extend(problems)
        if not check_placements:
            return Plan(term, calendar, result, set(), self._coverage(components, result))
        assigned: dict[UUID, set[UUID]] = {}
        for row in self._rows(session, TeachingAssignment, tenant, term.id):
            assigned.setdefault(row.component_id, set()).add(row.professor_id)
            occurrences = [
                entry for entry in result.occurrences if entry.component_id == row.component_id
            ]
            if occurrences:
                self._check_assignment(repo, calendar, row, occurrences, result)
        current = self._rows(session, TeachingOccurrence, tenant, term.id)
        matches: set[tuple[UUID, date]] = set()
        manual_index = {
            (row.recurring_session_id, row.starts_at, row.ends_at): row.id
            for row in current
            if row.calendar_id == calendar_id and row.source_date is None
        }
        satisfied: set[UUID] = set()
        for entry in result.occurrences:
            old_id = manual_index.get((entry.session_id, entry.starts_at, entry.ends_at))
            if old_id is not None:
                matches.add((entry.session_id, entry.source_date))
                satisfied.add(old_id)
        external = [
            Interval(row.id, row.component_id, row.starts_at, row.ends_at)
            for row in current
            if row.id not in satisfied
            and (row.calendar_id != calendar_id or row.source_date is None)
        ]
        result.problems.extend(overlaps(result.occurrences, external, assigned))
        coverage = self._coverage(components, result)
        return Plan(term, calendar, result, matches, coverage)

    def _rules(
        self,
        repo: AcademicRepository,
        calendar: AcademicCalendar,
        slots: dict[UUID, CalendarTimeSlot],
        selected: dict[UUID, set[UUID]],
    ) -> tuple[list[SessionRule], dict[UUID, SessionComponent], list[Problem]]:
        rules: list[SessionRule] = []
        components: dict[UUID, SessionComponent] = {}
        problems: list[Problem] = []
        for row in sorted(
            self._rows(
                repo.session,
                RecurringSession,
                repo.tenant_id,
                calendar.semester_id,
                RecurringSession.calendar_id == calendar.id,
            ),
            key=lambda entry: entry.id,
        ):
            try:
                component = repo.require(SessionComponent, row.component_id)
                section = repo.require(Section, component.section_id)
                offering = repo.require(Offering, section.offering_id)
            except AcademicRecordNotFound:
                problems.append(Problem("inactive_session_component", row.id))
                continue
            if offering.campus_id != calendar.campus_id:
                problems.append(Problem("calendar_campus_mismatch", row.id))
                continue
            slot = slots.get(row.time_slot_id) if row.time_slot_id else None
            start = slot.local_start if slot else row.local_start
            if start is None:
                problems.append(Problem("missing_session_start", row.id))
                continue
            components[component.id] = component
            rules.append(
                SessionRule(
                    row.id,
                    row.component_id,
                    row.pattern,
                    row.weekday,
                    row.specific_date,
                    start,
                    row.planned_minutes,
                    row.fold,
                    slot.local_end if slot else None,
                    frozenset(selected.get(row.id, set())),
                )
            )
        return rules, components, problems

    @staticmethod
    def _check_assignment(
        repo: AcademicRepository,
        calendar: AcademicCalendar,
        assignment: TeachingAssignment,
        occurrences: list[Occurrence],
        result: Expansion,
    ) -> None:
        zone = ZoneInfo(calendar.timezone)
        try:
            component = repo.require(SessionComponent, assignment.component_id)
            section = repo.require(Section, component.section_id)
            offering = repo.require(Offering, section.offering_id)
            employment = repo.require(ProfessorEmployment, assignment.employment_id)
            AcademicService._require_qualified(
                repo,
                component,
                offering,
                assignment.professor_id,
                employment,
                [
                    (
                        row.academic_date,
                        (row.ends_at - timedelta(microseconds=1)).astimezone(zone).date(),
                    )
                    for row in occurrences
                ],
            )
        except (ValueError, AcademicRecordNotFound):
            first = occurrences[0]
            result.problems.append(
                Problem(
                    "unqualified_occurrence", first.session_id, first.source_date, assignment.id
                )
            )

    @staticmethod
    def _coverage(
        components: dict[UUID, SessionComponent],
        result: Expansion,
    ) -> list[dict[str, object]]:
        minutes: dict[UUID, int] = {}
        for occurrence in result.occurrences:
            minutes[occurrence.component_id] = minutes.get(occurrence.component_id, 0) + int(
                (occurrence.ends_at - occurrence.starts_at).total_seconds() // 60
            )
        return [
            {
                "component_id": key,
                "required_minutes": components[key].required_contact_minutes,
                "recurring_minutes": minutes.get(key, 0),
                "difference_minutes": minutes.get(key, 0)
                - components[key].required_contact_minutes,
            }
            for key in sorted(components)
        ]

    @staticmethod
    def _materialize(session: Session, tenant: UUID, plan: Plan) -> dict[str, int]:
        calendar, term = plan.calendar, plan.semester
        existing = {
            (row.recurring_session_id, row.source_date): row
            for row in session.scalars(
                select(TeachingOccurrence)
                .where(
                    TeachingOccurrence.tenant_id == tenant,
                    TeachingOccurrence.semester_id == term.id,
                    TeachingOccurrence.calendar_id == calendar.id,
                    TeachingOccurrence.source_date.is_not(None),
                )
                .with_for_update()
            )
        }
        desired = {
            (row.session_id, row.source_date): row
            for row in plan.expansion.occurrences
            if (row.session_id, row.source_date) not in plan.manual_matches
        }
        counts = {"created": 0, "updated": 0, "archived": 0, "unchanged": len(plan.manual_matches)}
        now = datetime.now(UTC)
        for key, old in existing.items():
            occurrence = (
                desired.get((key[0], key[1])) if key[0] is not None and key[1] is not None else None
            )
            if old.archived_at is None:
                if occurrence and (old.academic_date, old.starts_at, old.ends_at) == (
                    occurrence.academic_date,
                    occurrence.starts_at,
                    occurrence.ends_at,
                ):
                    counts["unchanged"] += 1
                    assert key[0] is not None and key[1] is not None
                    del desired[(key[0], key[1])]
                else:
                    old.archived_at = now
                    if occurrence is None:
                        counts["archived"] += 1
        session.flush()
        day_keys = set(
            session.scalars(
                select(CalendarDay.academic_date).where(
                    CalendarDay.tenant_id == tenant,
                    CalendarDay.semester_id == term.id,
                    CalendarDay.calendar_id == calendar.id,
                )
            )
        )
        for row in desired.values():
            if row.academic_date not in day_keys:
                session.add(
                    CalendarDay(
                        tenant_id=tenant,
                        semester_id=term.id,
                        calendar_id=calendar.id,
                        academic_week_id=row.week_id,
                        academic_date=row.academic_date,
                        kind="derived",
                    )
                )
                day_keys.add(row.academic_date)
        session.flush()
        for key, row in desired.items():
            previous = existing.get(key)
            if previous is None:
                session.add(
                    TeachingOccurrence(
                        tenant_id=tenant,
                        semester_id=term.id,
                        calendar_id=calendar.id,
                        component_id=row.component_id,
                        recurring_session_id=row.session_id,
                        source_date=row.source_date,
                        academic_date=row.academic_date,
                        starts_at=row.starts_at,
                        ends_at=row.ends_at,
                    )
                )
                counts["created"] += 1
            else:
                previous.academic_date, previous.starts_at, previous.ends_at = (
                    row.academic_date,
                    row.starts_at,
                    row.ends_at,
                )
                previous.component_id = row.component_id
                previous.archived_at = None
                counts["updated"] += 1
        session.flush()
        return counts
