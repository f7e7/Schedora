from collections import Counter, defaultdict
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Literal, cast
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, JsonValue, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from schedora.academics import calendar as cal
from schedora.academics import catalog as c
from schedora.academics import schedule_models as m
from schedora.academics import teaching as t
from schedora.academics.base import SemesterRecord, TenantRecord, VersionedRecord
from schedora.academics.calendar_service import CalendarService
from schedora.academics.institutional_policies import InstitutionalPolicies
from schedora.academics.policy_contract import Category, NegotiablePayload, PolicyScope
from schedora.academics.recommendation_models import AppliedSectionMerge
from schedora.academics.recurrence import (
    CLOSED_OVERRIDES,
    DAY,
    OPEN_OVERRIDES,
    InvalidWallTime,
    wall_to_utc,
)
from schedora.academics.schedule_contract import (
    ComponentInput,
    DatedCredential,
    DayBoundary,
    Facility,
    FacilityPeriod,
    HardRule,
    Instructor,
    InstructorPeriod,
    LockInput,
    Obligation,
    Period,
    Placement,
    Policy,
    PoolUse,
    ResourceRule,
    Snapshot,
    WorkloadRule,
    instructor_ids,
    resource_allocation,
)
from schedora.academics.schedule_validator import contact_seconds
from schedora.academics.validation import InputError, table_for

POLICY_CONTRACTS: dict[Category, type[BaseModel]] = {
    Category.WORKLOAD: WorkloadRule,
    Category.RESOURCE: ResourceRule,
    Category.CONSTRAINTS: HardRule,
    Category.ACADEMIC: HardRule,
    Category.NEGOTIABLE: NegotiablePayload,
}


class Capture:
    def __init__(self, session: Session, tenant: UUID, term: c.Semester) -> None:
        self.session = session
        self.tenant = tenant
        self.term = term
        self.records: dict[str, list[dict[str, JsonValue]]] = {}
        self.policies: dict[UUID, Policy] = {}
        self.policy_cache: dict[tuple[UUID, UUID | None, date], tuple[UUID, ...]] = {}

    def record(self, row: VersionedRecord) -> None:
        table = table_for(type(row))
        omitted = {"code", "display_name"} if isinstance(row, (c.Student, c.Professor)) else set()
        if isinstance(row, m.ScheduleLock) and row.owner_id is None:
            omitted = {
                "owner_id",
                "reason",
                "updated_at",
                "lock_occurrence",
                "lock_instructor",
                "lock_resources",
            }
        data = {
            field.name: getattr(row, field.name)
            for field in table.columns
            if field.name not in omitted and field.name != "archived_at"
        }
        self.records.setdefault(table.name, []).append(
            jsonable_encoder(
                data,
                custom_encoder={
                    Decimal: str,
                    datetime: lambda value: value.astimezone(UTC).isoformat(),
                },
            )
        )

    def rows[Record: TenantRecord](
        self, model: type[Record], *criteria: ColumnElement[bool]
    ) -> list[Record]:
        query = select(model).where(
            model.tenant_id == self.tenant, model.archived_at.is_(None), *criteria
        )
        if issubclass(model, SemesterRecord):
            query = query.where(model.semester_id == self.term.id)
        rows = list(self.session.scalars(query.order_by(model.id)))
        self.records.setdefault(table_for(model).name, [])
        for row in rows:
            self.record(row)
        return rows

    def inputs(self, calendar_service: CalendarService) -> Snapshot:
        university = self.session.get(c.University, self.tenant)
        assert university is not None
        self.record(university)
        self.record(self.term)
        years = {row.id: row for row in self.rows(c.AcademicYear)}
        year = years.get(self.term.academic_year_id)
        if (
            year is None
            or not year.starts_on <= self.term.starts_on <= self.term.ends_on <= year.ends_on
        ):
            raise InputError(422, "snapshot_term_dates")
        for model in (
            c.Campus,
            c.Faculty,
            c.Department,
            c.EducationalGroup,
            c.DegreeLevel,
            c.CurriculumVersion,
            c.CurriculumCourse,
            c.CourseRelationship,
            c.Course,
            c.Professor,
            c.EmploymentType,
            t.ProgramGroupCount,
        ):
            self.rows(model)
        self.programs = {row.id: row for row in self.rows(c.AcademicProgram)}
        offerings = {row.id: row for row in self.rows(t.Offering)}
        sections = {row.id: row for row in self.rows(t.Section)}
        merges = dict(
            self.session.execute(
                select(AppliedSectionMerge.source_id, AppliedSectionMerge.target_id)
                .where(
                    AppliedSectionMerge.tenant_id == self.tenant,
                    AppliedSectionMerge.semester_id == self.term.id,
                )
                .order_by(AppliedSectionMerge.source_id)
            ).all()
        )
        all_components = self.rows(t.SessionComponent)
        merged_components = {row.id for row in all_components if row.section_id in merges}
        component_rows = [row for row in all_components if row.id not in merged_components]
        if merges:
            if not (merges.keys() | set(merges.values())) <= sections.keys():
                raise InputError(422, "snapshot_merge_section_missing")
            self.records["applied_section_merges"] = [
                {"source_section_id": str(source), "target_section_id": str(target)}
                for source, target in merges.items()
            ]
            merged_offerings = {sections[key].offering_id for key in merges}
            sections = {key: row for key, row in sections.items() if key not in merges}
            active_offerings = {section.offering_id for section in sections.values()}
            offerings = {
                key: row
                for key, row in offerings.items()
                if key not in merged_offerings or key in active_offerings
            }
        incomplete = (offerings.keys() - {row.offering_id for row in sections.values()}) | (
            sections.keys() - {row.section_id for row in component_rows}
        )
        if incomplete:
            raise InputError(422, "snapshot_incomplete_teaching_hierarchy", str(min(incomplete)))
        student_programs = self._students()
        audiences = self._audiences()
        enrolled: dict[UUID, set[UUID]] = defaultdict(set)
        for enrollment in self.rows(t.Enrollment):
            section_id = merges.get(enrollment.section_id, enrollment.section_id)
            enrolled[section_id].add(enrollment.student_id)
        assignments = self._instructors()
        resources: dict[UUID, list[PoolUse]] = defaultdict(list)
        for resource in self.rows(t.ComponentResource):
            resources[resource.component_id].append(
                PoolUse(id=resource.resource_id, quantity=resource.quantity)
            )
        needs: dict[UUID, list[str]] = defaultdict(list)
        for capability in self.rows(m.ComponentCapability):
            needs[capability.component_id].append(capability.capability)
        components: dict[UUID, ComponentInput] = {}
        scopes: dict[UUID, tuple[UUID, set[UUID]]] = {}
        for row in component_rows:
            section = sections.get(row.section_id)
            offering = offerings.get(section.offering_id) if section else None
            if section is None or offering is None or not assignments.get(row.id):
                raise InputError(422, "snapshot_component_incomplete", str(row.id))
            attendance = enrolled[section.id]
            people, tokens, programs = audiences.get(row.id, (set(), set(), set()))
            if tokens and not people <= attendance:
                raise InputError(422, "snapshot_audience_enrollment_mismatch", str(row.id))
            attendees = attendance & people if tokens else attendance
            if not attendees <= student_programs.keys():
                raise InputError(422, "snapshot_student_reference", str(row.id))
            if section.capacity is not None and len(attendees) > section.capacity:
                raise InputError(422, "snapshot_section_capacity", str(section.id))
            programs = programs | {student_programs[key] for key in attendees}
            if not programs <= self.programs.keys():
                raise InputError(422, "snapshot_program_reference", str(row.id))
            scopes[row.id] = (offering.department_id, programs)
            instructors = tuple(
                self._assignment(row, offering, item) for item in assignments[row.id]
            )
            components[row.id] = ComponentInput(
                id=row.id,
                course_id=offering.course_id,
                campus_id=offering.campus_id,
                kind=cast(
                    Literal["theory", "practical", "laboratory", "workshop", "hybrid"], row.kind
                ),
                required_minutes=row.required_contact_minutes,
                students=tuple(sorted(attendees)),
                populations=tuple(sorted(tokens)),
                instructors=instructors,
                capabilities=tuple(sorted(needs[row.id])),
                resources=tuple(resources[row.id]),
            )
        if not components:
            raise InputError(422, "snapshot_no_components")
        spaces, pools = self._facilities()
        pool_ids = {row.id for row in pools}
        if any(use.id not in pool_ids for item in components.values() for use in item.resources):
            raise InputError(422, "snapshot_resource_reference")
        windows: dict[UUID, list[InstructorPeriod]] = defaultdict(list)
        professors = {row.id for component in components.values() for row in component.instructors}
        for entry in self.rows(m.InstructorWindow, m.InstructorWindow.professor_id.in_(professors)):
            windows[entry.professor_id].append(
                InstructorPeriod.model_validate(entry, from_attributes=True)
            )
        dated = self._occurrences(calendar_service, components, scopes, windows, merged_components)
        locks, revisions = self._locks({item.id for item in dated})
        return Snapshot(
            university_id=self.tenant,
            semester_id=self.term.id,
            starts_on=self.term.starts_on,
            ends_on=self.term.ends_on,
            records=self.records,
            components=tuple(components.values()),
            obligations=dated,
            spaces=spaces,
            resources=pools,
            instructor_windows={key: tuple(value) for key, value in windows.items()},
            policies=tuple(self.policies[key] for key in sorted(self.policies)),
            locks=locks,
            revisions=revisions,
        )

    def _students(self) -> dict[UUID, UUID]:
        cohorts = {row.id: row.program_id for row in self.rows(c.AdmissionCohort)}
        return {
            row.id: cohorts[row.admission_cohort_id]
            for row in self.rows(c.Student)
            if row.admission_cohort_id in cohorts
        }

    def _audiences(self) -> dict[UUID, tuple[set[UUID], set[UUID], set[UUID]]]:
        groups = {row.id: row.program_id for row in self.rows(t.StudentGroup)}
        subgroups: dict[UUID, set[UUID]] = defaultdict(set)
        for subgroup in self.rows(t.StudentSubgroup):
            subgroups[subgroup.student_group_id].add(subgroup.id)
        group_people: dict[UUID, set[UUID]] = defaultdict(set)
        for membership in self.rows(t.GroupMembership):
            group_people[membership.student_group_id].add(membership.student_id)
        subgroup_people: dict[UUID, set[UUID]] = defaultdict(set)
        for subgroup_membership in self.rows(t.SubgroupMembership):
            subgroup_people[subgroup_membership.subgroup_id].add(subgroup_membership.student_id)
        output: dict[UUID, tuple[set[UUID], set[UUID], set[UUID]]] = {}
        for row in self.rows(t.ComponentAudience):
            people, tokens, programs = output.setdefault(row.component_id, (set(), set(), set()))
            programs.add(groups[row.student_group_id])
            if row.subgroup_id:
                people.update(subgroup_people[row.subgroup_id])
                tokens.add(row.subgroup_id)
            else:
                people.update(group_people[row.student_group_id])
                tokens.add(row.student_group_id)
                tokens.update(subgroups[row.student_group_id])
        return output

    def _instructors(self) -> dict[UUID, list[t.TeachingAssignment]]:
        self.employments = {row.id: row for row in self.rows(c.ProfessorEmployment)}
        self.qualifications: dict[tuple[UUID, UUID, str], list[DatedCredential]] = defaultdict(list)
        for row in self.rows(c.ProfessorQualification):
            self.qualifications[row.professor_id, row.course_id, row.component_kind].append(
                DatedCredential(id=row.id, starts_on=row.valid_from, ends_on=row.valid_until)
            )
        self.allocations = {
            row.assignment_id: row.credits for row in self.rows(t.WorkloadAllocation)
        }
        output: dict[UUID, list[t.TeachingAssignment]] = defaultdict(list)
        for assignment in self.rows(t.TeachingAssignment):
            output[assignment.component_id].append(assignment)
        return output

    def _assignment(
        self, component: t.SessionComponent, offering: t.Offering, assignment: t.TeachingAssignment
    ) -> Instructor:
        employment = self.employments.get(assignment.employment_id)
        credits = self.allocations.get(assignment.id)
        if employment is None or credits is None:
            raise InputError(422, "snapshot_assignment_incomplete", str(assignment.id))
        return Instructor(
            id=assignment.professor_id,
            assignment_id=assignment.id,
            credits=credits,
            employment=DatedCredential(
                id=employment.id, starts_on=employment.starts_on, ends_on=employment.ends_on
            ),
            qualifications=tuple(
                self.qualifications[assignment.professor_id, offering.course_id, component.kind]
            ),
        )

    def _facilities(self) -> tuple[tuple[Facility, ...], tuple[Facility, ...]]:
        periods: dict[UUID, list[FacilityPeriod]] = defaultdict(list)
        for row in self.rows(m.FacilityWindow):
            key = row.space_id or row.resource_id
            assert key is not None
            periods[key].append(FacilityPeriod.model_validate(row, from_attributes=True))
        capabilities: dict[UUID, list[str]] = defaultdict(list)
        for cap in self.rows(m.SpaceCapability):
            capabilities[cap.space_id].append(cap.capability)
        spaces = tuple(
            Facility(
                id=row.id,
                campus_id=row.campus_id,
                kind=row.kind,
                capacity=row.capacity,
                capabilities=tuple(sorted(capabilities[row.id])),
                windows=tuple(periods[row.id]),
            )
            for row in self.rows(c.TeachingSpace)
        )
        pools = tuple(
            Facility(
                id=row.id,
                campus_id=row.campus_id,
                capacity=row.quantity,
                windows=tuple(periods[row.id]),
            )
            for row in self.rows(c.SharedResource)
        )
        return spaces, pools

    def _policy_ids(self, department: UUID, program: UUID | None, on: date) -> tuple[UUID, ...]:
        cache_key = (department, program, on)
        if cache_key in self.policy_cache:
            return self.policy_cache[cache_key]
        selectors = (
            PolicyScope(program_id=program, semester_id=self.term.id)
            if program
            else (PolicyScope(department_id=department, semester_id=self.term.id))
        )
        chosen = []
        for category in Category:
            if category is Category.PUBLICATION:
                # This policy governs activation and is resolved on the publication date.
                continue
            selected = InstitutionalPolicies.resolve_in_transaction(
                self.session, self.tenant, selectors, category, on
            )["selected"]
            if selected is None:
                if category in {Category.WORKLOAD, Category.RESOURCE}:
                    raise InputError(
                        422, f"snapshot_missing_{category.value}_policy", str(department)
                    )
                continue
            policy = Policy.model_validate(selected)
            if category in POLICY_CONTRACTS:
                try:
                    POLICY_CONTRACTS[category].model_validate(policy.payload)
                except ValidationError as error:
                    raise InputError(
                        422, "snapshot_invalid_policy_payload", str(policy.id)
                    ) from error
            self.policies[policy.id] = policy
            chosen.append(policy.id)
        self.policy_cache[cache_key] = tuple(chosen)
        return self.policy_cache[cache_key]

    def _occurrences(
        self,
        service: CalendarService,
        components: dict[UUID, ComponentInput],
        scopes: dict[UUID, tuple[UUID, set[UUID]]],
        windows: dict[UUID, list[InstructorPeriod]],
        merged_components: set[UUID],
    ) -> tuple[Obligation, ...]:
        calendars = {row.id: row for row in self.rows(cal.AcademicCalendar)}
        days = {
            (row.calendar_id, row.academic_date): row.kind for row in self.rows(cal.CalendarDay)
        }
        working: dict[UUID, set[int]] = defaultdict(set)
        for working_day in self.rows(cal.CalendarWorkingDay):
            working[working_day.calendar_id].add(working_day.weekday)
        weeks: dict[UUID, list[cal.AcademicWeek]] = defaultdict(list)
        for week in self.rows(cal.AcademicWeek):
            weeks[week.calendar_id].append(week)
        slots = {row.id: row for row in self.rows(cal.CalendarTimeSlot)}
        recurring = {row.id: row for row in self.rows(cal.RecurringSession)}
        exceptions = {
            (row.recurring_session_id, row.source_date): row.action
            for row in self.rows(cal.SessionException)
        }
        self.rows(cal.RecurringSessionWeek)
        actual = self.rows(cal.TeachingOccurrence)
        sources: dict[tuple[UUID, UUID, date, datetime, datetime], date] = {}
        for calendar_id in calendars:
            plan = service._plan(self.session, self.tenant, calendar_id, check_placements=False)
            if plan.expansion.problems:
                raise InputError(422, "snapshot_invalid_calendar", str(calendar_id))
            materialized = [
                (o.recurring_session_id, o.academic_date, o.starts_at, o.ends_at)
                for o in actual
                if o.calendar_id == calendar_id and o.recurring_session_id is not None
            ]
            expected = [
                (o.session_id, o.academic_date, o.starts_at, o.ends_at)
                for o in plan.expansion.occurrences
            ]
            if Counter(materialized) != Counter(expected):
                raise InputError(422, "snapshot_calendar_not_materialized", str(calendar_id))
            for entry in plan.expansion.occurrences:
                sources[
                    calendar_id,
                    entry.session_id,
                    entry.academic_date,
                    entry.starts_at,
                    entry.ends_at,
                ] = entry.source_date

        def is_open(calendar_id: UUID, day: date) -> bool:
            if not self.term.starts_on <= day <= self.term.ends_on:
                return False
            kind = days.get((calendar_id, day))
            if kind in CLOSED_OVERRIDES:
                return False
            return kind in OPEN_OVERRIDES or (
                day.isoweekday() in working[calendar_id]
                and any(
                    w.is_teaching and w.starts_on <= day <= w.ends_on for w in weeks[calendar_id]
                )
            )

        obligations = []
        totals: Counter[UUID] = Counter()
        for row in actual:
            if row.component_id in merged_components:
                continue
            component = components.get(row.component_id)
            calendar = calendars.get(row.calendar_id)
            if component is None or calendar is None or calendar.campus_id != component.campus_id:
                raise InputError(422, "snapshot_occurrence_reference", str(row.id))
            on = row.academic_date
            zone = ZoneInfo(calendar.timezone)
            last_on = (row.ends_at - timedelta(microseconds=1)).astimezone(zone).date()
            if (
                row.starts_at.astimezone(zone).date() != on
                or last_on < on
                or any(
                    not is_open(calendar.id, on + offset * DAY)
                    for offset in range((last_on - on).days + 1)
                )
            ):
                raise InputError(422, "snapshot_occurrence_calendar", str(row.id))
            cutoff = local_boundary(on + DAY, zone)
            starts, ends = local_boundary(on, zone), local_boundary(last_on + DAY, zone)
            rule = recurring.get(row.recurring_session_id) if row.recurring_session_id else None
            replacement = False
            if rule is not None:
                source = sources[calendar.id, rule.id, on, row.starts_at, row.ends_at]
                if row.source_date is not None and row.source_date != source:
                    raise InputError(422, "snapshot_occurrence_source_date", str(row.id))
                replacement = exceptions.get((rule.id, source)) == "reschedule"
            if rule and rule.time_slot_id and not replacement:
                slot = slots[rule.time_slot_id]
                try:
                    fold = row.starts_at.astimezone(zone).fold
                    starts = wall_to_utc(on, slot.local_start, zone, fold)
                    ends = wall_to_utc(on, slot.local_end, zone, fold)
                except InvalidWallTime as error:
                    raise InputError(422, "snapshot_slot_time", str(slot.id)) from error
            if not starts <= row.starts_at < row.ends_at <= ends:
                raise InputError(422, "snapshot_occurrence_window", str(row.id))
            department, programs = scopes[row.component_id]
            policy_scopes = {
                self._policy_ids(department, program, on) for program in sorted(programs)
            }
            if not programs or any(
                self.programs[program].department_id != department for program in programs
            ):
                policy_scopes.add(self._policy_ids(department, None, on))
            ids = {policy_id for scope in policy_scopes for policy_id in scope}
            period = Period(starts_at=starts, ends_at=ends)
            if any(
                window.kind == "unavailable" and window.overlaps(period)
                for instructor in component.instructors
                for window in windows.get(instructor.id, ())
            ):
                if not all(
                    any(
                        self.policies[key].category
                        in {Category.CONSTRAINTS.value, Category.ACADEMIC.value}
                        and HardRule.model_validate(
                            self.policies[key].payload
                        ).instructor_unavailability
                        for key in scope
                    )
                    for scope in policy_scopes
                ):
                    raise InputError(422, "snapshot_missing_unavailability_policy", str(row.id))
            obligation = Obligation(
                id=row.id,
                component_id=row.component_id,
                calendar_id=calendar.id,
                academic_date=on,
                starts_at=row.starts_at,
                ends_at=row.ends_at,
                starts_before=cutoff,
                windows=(period,),
                policy_ids=tuple(sorted(ids)),
                policy_scopes=tuple(sorted(policy_scopes)),
                later_days=tuple(
                    DayBoundary(
                        day=on + DAY * offset, starts_at=local_boundary(on + DAY * offset, zone)
                    )
                    for offset in range(1, (last_on - on).days + 1)
                ),
            )
            seconds = contact_seconds(obligation)
            if seconds.denominator != 1 or seconds % 60:
                raise InputError(422, "snapshot_nonminute_contact", str(row.id))
            totals[row.component_id] += int(seconds / 60)
            obligations.append(obligation)
        for key, component in components.items():
            if totals[key] != component.required_minutes:
                raise InputError(422, "snapshot_contact_incomplete", str(key))
        return tuple(obligations)

    def _locks(self, occurrences: set[UUID]) -> tuple[tuple[LockInput, ...], tuple[UUID, ...]]:
        saved = self.rows(m.ScheduleLock)
        revisions = list(
            self.session.scalars(
                select(m.ScheduleRevision)
                .where(
                    m.ScheduleRevision.tenant_id == self.tenant,
                    m.ScheduleRevision.semester_id == self.term.id,
                    m.ScheduleRevision.id.in_(row.schedule_revision_id for row in saved),
                )
                .order_by(m.ScheduleRevision.id)
            )
        )
        anchors = {row.id: row for row in revisions}
        locks = []
        inputs: dict[UUID, Snapshot] = {}
        for row in saved:
            if row.occurrence_id not in occurrences or row.schedule_revision_id not in anchors:
                raise InputError(422, "snapshot_lock_missing_occurrence", str(row.id))
            anchor = anchors[row.schedule_revision_id]
            placement = next(
                (
                    p
                    for raw in anchor.placements
                    if (p := Placement.model_validate(raw)).occurrence_id == row.occurrence_id
                ),
                None,
            )
            if placement is None:
                raise InputError(422, "snapshot_lock_missing_placement", str(row.id))
            component = None
            if row.lock_instructor or row.lock_resources:
                if anchor.snapshot_id not in inputs:
                    stored = self.session.get(m.SemesterSnapshot, anchor.snapshot_id)
                    if (
                        stored is None
                        or stored.tenant_id != self.tenant
                        or stored.semester_id != self.term.id
                    ):
                        raise InputError(422, "snapshot_lock_anchor_missing", str(row.id))
                    inputs[anchor.snapshot_id] = Snapshot.model_validate(stored.payload)
                original = inputs[anchor.snapshot_id]
                obligation = next(
                    (entry for entry in original.obligations if entry.id == row.occurrence_id), None
                )
                component = next(
                    (
                        entry
                        for entry in original.components
                        if obligation and entry.id == obligation.component_id
                    ),
                    None,
                )
                if component is None:
                    raise InputError(422, "snapshot_lock_anchor_missing", str(row.id))
            locks.append(
                LockInput(
                    id=row.id,
                    revision_id=anchor.id,
                    placement=placement,
                    lock_time=row.lock_time,
                    lock_room=row.lock_room,
                    lock_occurrence=row.lock_occurrence,
                    instructor_ids=instructor_ids(component)
                    if row.lock_instructor and component
                    else None,
                    resources=resource_allocation(component)
                    if row.lock_resources and component
                    else None,
                )
            )
        # Unrelated validation attempts do not change the digest of the scheduling inputs.
        return tuple(locks), tuple(sorted({lock.revision_id for lock in locks}))


def local_boundary(day: date, zone: ZoneInfo) -> datetime:
    start = datetime.combine(day, time.min)
    for minute in range(1440):
        wall = start + timedelta(minutes=minute)
        try:
            return wall_to_utc(day, wall.time(), zone, 0)
        except InvalidWallTime:
            continue
    raise InputError(422, "snapshot_local_day_does_not_exist", day.isoformat())
