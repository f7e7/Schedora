from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from fractions import Fraction
from uuid import UUID

from pydantic import JsonValue

from schedora.academics.policy_contract import NegotiablePayload
from schedora.academics.schedule_contract import (
    Candidate,
    ComponentInput,
    Facility,
    Finding,
    HardRule,
    NegotiableFinding,
    Obligation,
    Period,
    Placement,
    Policy,
    ResourceRule,
    Snapshot,
    Validation,
    WorkloadRule,
    lock_input_changes,
)

MESSAGES = {
    "unknown_occurrence": "جلسه در ورودی ثبت‌شده وجود ندارد.",
    "duplicate_occurrence": "برای یک جلسه بیش از یک جایگاه ثبت شده است.",
    "missing_occurrence": "جایگاه جلسهٔ الزامی تعیین نشده است.",
    "contact_duration": "مدت جلسه با دقایق تماس آموزشی مصوب برابر نیست.",
    "component_contact": "جمع دقایق تدریس مؤلفه با تعهد آموزشی آن برابر نیست.",
    "calendar_window": "جلسه خارج از روز یا بازهٔ مجاز تقویم قرار گرفته است.",
    "unknown_space": "فضای آموزشی در ورودی ثبت‌شده وجود ندارد.",
    "room_campus": "فضای آموزشی در پردیس مجاز این درس قرار ندارد.",
    "room_capacity": "ظرفیت فضای آموزشی برای شرکت‌کنندگان کافی نیست.",
    "room_capability": "نوع یا امکانات فضای آموزشی با نیاز جلسه سازگار نیست.",
    "facility_window": "فضا یا منبع در بازهٔ رزرو در دسترس نیست.",
    "policy_forbidden_room": "سیاست مصوب استفاده از این فضا را مجاز نمی‌داند.",
    "qualification": "صلاحیت یا حکم انتصاب مدرس در تاریخ تدریس معتبر نیست.",
    "instructor_unavailability": "جلسه با بازهٔ عدم دسترسی مدرس تداخل دارد.",
    "availability_policy_missing": "نحوهٔ اعمال عدم دسترسی مدرس در سیاست مصوب روشن نیست.",
    "instructor_collision": "جلسه‌ها برای یک مدرس هم‌پوشانی دارند.",
    "student_collision": "جلسه‌ها برای یک دانشجو هم‌پوشانی دارند.",
    "group_collision": "جلسه‌ها برای یک گروه یا زیرگروه هم‌پوشانی دارند.",
    "room_collision": "رزروهای یک فضا، با احتساب زمان آماده‌سازی، هم‌پوشانی دارند.",
    "resource_capacity": "تقاضای هم‌زمان از ظرفیت منبع مشترک بیشتر است.",
    "resource_campus": "منبع مشترک در پردیس مجاز این جلسه نیست.",
    "travel_missing": "زمان جابه‌جایی برای این مسیر مصوب نشده است.",
    "travel_interval": "فاصلهٔ جلسه‌ها برای جابه‌جایی میان پردیس‌ها کافی نیست.",
    "workload_limit": "بار تدریس از سقف مصوب بیشتر است.",
    "workload_conversion": "اعتبار تخصیص‌یافته با تبدیل مصوب سازگار نیست.",
    "lock_time": "زمان قفل‌شده تغییر کرده است.",
    "lock_occurrence": "جلسهٔ قفل‌شده حذف شده است.",
    "lock_instructor": "مدرس قفل‌شده تغییر کرده یا جلسه حذف شده است.",
    "lock_resources": "تخصیص منابع قفل‌شده تغییر کرده یا جلسه حذف شده است.",
    "lock_room": "فضای آموزشی قفل‌شده تغییر کرده است.",
}
HARD_POLICY_CATEGORIES = {"constraints", "academic_constraints"}


def finding(
    code: str,
    occurrences: tuple[UUID, ...] = (),
    sources: tuple[UUID, ...] = (),
    **details: JsonValue,
) -> Finding:
    return Finding(
        code=code,
        occurrence_ids=occurrences,
        source_ids=sources,
        details=details,
        explanation_fa=MESSAGES[code],
    )


@dataclass(frozen=True)
class Visit:
    placement: Placement
    obligation: Obligation
    component: ComponentInput
    policies: tuple[Policy, ...]
    buffers: tuple[tuple[Policy, ResourceRule], ...]

    @property
    def id(self) -> UUID:
        return self.obligation.id

    def reservation(self) -> Period:
        minutes = max((rule.setup_minutes for _, rule in self.buffers), default=0)
        return Period(
            starts_at=self.placement.starts_at - timedelta(minutes=minutes),
            ends_at=self.placement.ends_at,
        )


def available(facility: Facility, period: Period) -> bool:
    if any(w.kind == "closed" and w.overlaps(period) for w in facility.windows):
        return False
    openings = sorted(
        (w for w in facility.windows if w.kind == "available"), key=lambda w: w.starts_at
    )
    if not openings:
        return True
    covered = period.starts_at
    for window in openings:
        if window.starts_at > covered:
            break
        covered = max(covered, window.ends_at)
        if covered >= period.ends_at:
            return True
    return False


def contact_seconds(period: Period) -> Fraction:
    delta = period.ends_at - period.starts_at
    return Fraction(delta.days * 86400 + delta.seconds) + Fraction(delta.microseconds, 1000000)


def room_checks(visit: Visit, spaces: dict[UUID, Facility], hard: list[Finding]) -> None:
    room_id = visit.placement.space_id
    occupants = len(visit.component.students)
    room = spaces.get(room_id)
    if room is None:
        hard.append(finding("unknown_space", (visit.id,), (room_id,)))
        return
    if room.campus_id != visit.component.campus_id:
        hard.append(finding("room_campus", (visit.id,), (room_id, visit.component.campus_id)))
    if room.capacity < occupants:
        hard.append(
            finding(
                "room_capacity", (visit.id,), (room_id,), required=occupants, capacity=room.capacity
            )
        )
    mandatory_kind = visit.component.kind in {"laboratory", "workshop"}
    missing = sorted(set(visit.component.capabilities) - set(room.capabilities))
    if missing or (mandatory_kind and visit.component.kind != room.kind):
        hard.append(
            finding(
                "room_capability",
                (visit.id,),
                (room_id, visit.component.id),
                missing=[*missing],
                component_kind=visit.component.kind,
                room_kind=room.kind,
            )
        )
    if not available(room, visit.reservation()):
        hard.append(finding("facility_window", (visit.id,), (room_id,)))
    for policy in visit.policies:
        if (
            policy.category in HARD_POLICY_CATEGORIES
            and room_id in HardRule.model_validate(policy.payload).forbidden_space_ids
        ):
            hard.append(finding("policy_forbidden_room", (visit.id,), (room_id, policy.id)))


def instructor_checks(
    visit: Visit,
    snap: Snapshot,
    hard: list[Finding],
    negotiated: list[NegotiableFinding],
    budgets: dict[UUID, int],
) -> None:
    rules = [
        (p, HardRule.model_validate(p.payload))
        for p in visit.policies
        if p.category in HARD_POLICY_CATEGORIES
    ]
    modes = {r.instructor_unavailability for _, r in rules} - {None}
    eligibility = [
        (p, NegotiablePayload.model_validate(p.payload))
        for p in visit.policies
        if p.category == "negotiable_conflicts"
    ]
    approval_ids = {
        policy.id
        for policy, rule in eligibility
        if "instructor_unavailability" in rule.eligible_constraints
    }
    scopes = visit.obligation.policy_scopes or (visit.obligation.policy_ids,)
    approved_everywhere = all(approval_ids.intersection(scope) for scope in scopes)
    for instructor in visit.component.instructors:
        on = visit.obligation.academic_date
        dates = (
            on,
            *(
                boundary.day
                for boundary in visit.obligation.later_days
                if visit.placement.ends_at > boundary.starts_at
            ),
        )
        if not all(
            instructor.employment.covers(day)
            and any(q.covers(day) for q in instructor.qualifications)
            for day in dates
        ):
            hard.append(
                finding(
                    "qualification",
                    (visit.id,),
                    (
                        instructor.assignment_id,
                        instructor.employment.id,
                        *(q.id for q in instructor.qualifications),
                    ),
                    teaching_dates=[day.isoformat() for day in dates],
                )
            )
        overlaps = [
            w.model_dump(mode="json")
            for w in snap.instructor_windows.get(instructor.id, ())
            if w.kind == "unavailable" and w.overlaps(visit.placement)
        ]
        if not overlaps:
            continue
        if not modes:
            hard.append(
                finding(
                    "availability_policy_missing",
                    (visit.id,),
                    (instructor.assignment_id,),
                    unavailable_windows=[*overlaps],
                )
            )
        elif (
            "hard" in modes
            or not approved_everywhere
            or any(
                "instructor_unavailability" not in p.eligible_constraints for _, p in eligibility
            )
        ):
            hard.append(
                finding(
                    "instructor_unavailability",
                    (visit.id,),
                    (
                        instructor.assignment_id,
                        *(p.id for p, _ in rules),
                        *(p.id for p, _ in eligibility),
                    ),
                    unavailable_windows=[*overlaps],
                )
            )
        else:
            for policy, rule in eligibility:
                budgets[policy.id] = rule.budget
                issue = finding(
                    "instructor_unavailability",
                    (visit.id,),
                    (instructor.assignment_id, policy.id),
                    unavailable_windows=[*overlaps],
                )
                negotiated.append(
                    NegotiableFinding(
                        **issue.model_dump(),
                        course_id=visit.component.course_id,
                        policy_id=policy.id,
                    )
                )


def collisions(visits: list[Visit], hard: list[Finding]) -> None:
    schedules: dict[tuple[str, UUID], list[Visit]] = defaultdict(list)
    for visit in visits:
        schedules["room", visit.placement.space_id].append(visit)
        for group, ids in (
            ("instructor", tuple(i.id for i in visit.component.instructors)),
            ("student", visit.component.students),
            ("group", visit.component.populations),
        ):
            for key in ids:
                schedules[group, key].append(visit)

    for (kind, key), entries in schedules.items():
        periods = sorted(
            (
                (visit.reservation() if kind == "room" else visit.placement, visit)
                for visit in entries
            ),
            key=lambda item: (item[0].starts_at, item[1].id),
        )
        for index, (left, first) in enumerate(periods):
            for position in range(index + 1, len(periods)):
                right, second = periods[position]
                if right.starts_at >= left.ends_at:
                    break
                if left.overlaps(right):
                    hard.append(finding(f"{kind}_collision", (first.id, second.id), (key,)))
        if kind != "room":
            for (_, first), (_, second) in zip(periods, periods[1:], strict=False):
                travel(first, second, key, hard)


def travel(first: Visit, second: Visit, participant: UUID, hard: list[Finding]) -> None:
    origin, destination = first.component.campus_id, second.component.campus_id
    gap = second.placement.starts_at - first.placement.ends_at
    if origin == destination or not timedelta(0) <= gap < timedelta(days=1):
        return
    matching = [
        (policy.id, route.minutes)
        for policy, rule in (*first.buffers, *second.buffers)
        for route in rule.travel
        if (route.from_campus_id, route.to_campus_id) == (origin, destination)
    ]
    if not matching:
        hard.append(
            finding("travel_missing", (first.id, second.id), (participant, origin, destination))
        )
        return
    minutes = max(value for _, value in matching)
    if gap < timedelta(minutes=minutes):
        hard.append(
            finding(
                "travel_interval",
                (first.id, second.id),
                (participant, *sorted({key for key, _ in matching})),
                required_minutes=minutes,
                available_seconds=gap.total_seconds(),
            )
        )


def pool_checks(visits: list[Visit], pools: dict[UUID, Facility], hard: list[Finding]) -> None:
    events: dict[UUID, list[tuple[datetime, bool, UUID, int]]] = defaultdict(list)
    for visit in visits:
        period = visit.reservation()
        for use in visit.component.resources:
            pool = pools[use.id]
            if pool.campus_id != visit.component.campus_id:
                hard.append(
                    finding("resource_campus", (visit.id,), (pool.id, visit.component.campus_id))
                )
            if not available(pool, period):
                hard.append(finding("facility_window", (visit.id,), (pool.id,)))
            events[pool.id].extend(
                (
                    (period.starts_at, True, visit.id, use.quantity),
                    (period.ends_at, False, visit.id, use.quantity),
                )
            )
    for pool_id, changes in events.items():
        capacity = pools[pool_id].capacity
        active: dict[UUID, int] = {}
        quantity = 0
        for instant, entry, occurrence, units in sorted(changes):
            if entry:
                active[occurrence] = units
                quantity += units
                if quantity > capacity:
                    hard.append(
                        finding(
                            "resource_capacity",
                            tuple(sorted(active)),
                            (pool_id,),
                            capacity=capacity,
                            actual=quantity,
                            at=str(instant),
                        )
                    )
            else:
                quantity -= active.pop(occurrence)


def workload_checks(
    snap: Snapshot,
    components: dict[UUID, ComponentInput],
    policies: dict[UUID, Policy],
    hard: list[Finding],
) -> None:
    allocations: dict[tuple[UUID, UUID], dict[UUID, tuple[ComponentInput, Decimal]]] = {}
    for obligation in snap.obligations:
        component = components[obligation.component_id]
        for rule_id in obligation.policy_ids:
            if policies[rule_id].category != "workload":
                continue
            for instructor in component.instructors:
                allocations.setdefault((instructor.id, rule_id), {})[instructor.assignment_id] = (
                    component,
                    instructor.credits,
                )
    for (professor, rule_id), assignments in sorted(allocations.items()):
        rule = WorkloadRule.model_validate(policies[rule_id].payload)
        total = Fraction()
        for assignment, (component, credits) in assignments.items():
            value = Fraction(credits)
            if rule.minutes_per_credit is not None:
                value = Fraction(component.required_minutes) / Fraction(rule.minutes_per_credit)
                if value != Fraction(credits):
                    hard.append(
                        finding(
                            "workload_conversion",
                            sources=(assignment, rule_id),
                            allocated=str(credits),
                            converted=str(value),
                        )
                    )
            total += value
        if total > Fraction(rule.max_credits):
            hard.append(
                finding(
                    "workload_limit",
                    sources=(professor, rule_id, *sorted(assignments)),
                    credits=str(total),
                    limit=str(rule.max_credits),
                )
            )


def validate(snap: Snapshot, candidate: Candidate) -> Validation:
    hard: list[Finding] = []
    omissions: list[Finding] = []
    negotiated: list[NegotiableFinding] = []
    budgets: dict[UUID, int] = {}
    obligations = {o.id: o for o in snap.obligations}
    components = {c.id: c for c in snap.components}
    spaces = {r.id: r for r in snap.spaces}
    pools = {r.id: r for r in snap.resources}
    policies = {p.id: p for p in snap.policies}
    visits: list[Visit] = []
    placed: dict[UUID, Placement] = {}
    contact: dict[UUID, Fraction] = defaultdict(Fraction)
    for placement in sorted(
        candidate.placements, key=lambda p: (p.occurrence_id, p.starts_at, p.ends_at, p.space_id)
    ):
        occurrence = obligations.get(placement.occurrence_id)
        if occurrence is None:
            hard.append(finding("unknown_occurrence", (placement.occurrence_id,)))
            continue
        if occurrence.id in placed:
            hard.append(finding("duplicate_occurrence", (occurrence.id,)))
            continue
        placed[occurrence.id] = placement
        component = components[occurrence.component_id]
        duration = contact_seconds(placement)
        if duration != contact_seconds(occurrence):
            hard.append(
                finding(
                    "contact_duration",
                    (occurrence.id,),
                    (component.id,),
                    expected_seconds=str(contact_seconds(occurrence)),
                    actual_seconds=str(duration),
                )
            )
        contact[component.id] += duration
        if placement.starts_at >= occurrence.starts_before or not any(
            w.includes(placement) for w in occurrence.windows
        ):
            hard.append(finding("calendar_window", (occurrence.id,), (occurrence.calendar_id,)))
        rules = tuple(policies[key] for key in occurrence.policy_ids)
        visit = Visit(
            placement,
            occurrence,
            component,
            rules,
            tuple(
                (policy, ResourceRule.model_validate(policy.payload))
                for policy in rules
                if policy.category == "resource_intervals"
            ),
        )
        room_checks(visit, spaces, hard)
        instructor_checks(visit, snap, hard, negotiated, budgets)
        visits.append(visit)

    for key in sorted(obligations.keys() - placed.keys()):
        omissions.append(finding("missing_occurrence", (key,), (obligations[key].component_id,)))
    for key, component in sorted(components.items()):
        expected = component.required_minutes * 60
        if contact[key] != expected:
            issue = finding(
                "component_contact",
                sources=(key,),
                expected_seconds=expected,
                actual_seconds=str(contact[key]),
            )
            (omissions if contact[key] < expected else hard).append(issue)
    for lock in snap.locks:
        occurrence_id = lock.placement.occurrence_id
        current = placed.get(occurrence_id)
        if lock.lock_time and (
            current is None
            or (current.starts_at, current.ends_at)
            != (lock.placement.starts_at, lock.placement.ends_at)
        ):
            hard.append(finding("lock_time", (occurrence_id,), (lock.id, lock.revision_id)))
        if lock.lock_room and (current is None or current.space_id != lock.placement.space_id):
            hard.append(finding("lock_room", (occurrence_id,), (lock.id, lock.revision_id)))
        if current is None:
            for field, selected in (
                ("lock_occurrence", lock.lock_occurrence),
                ("lock_instructor", lock.instructor_ids is not None),
                ("lock_resources", lock.resources is not None),
            ):
                if selected:
                    hard.append(finding(field, (occurrence_id,), (lock.id, lock.revision_id)))
        elif occurrence_id in obligations:
            component = components[obligations[occurrence_id].component_id]
            for field in lock_input_changes(lock, component):
                hard.append(finding(field, (occurrence_id,), (lock.id, lock.revision_id)))
    collisions(visits, hard)
    pool_checks(visits, pools, hard)
    workload_checks(snap, components, policies, hard)
    courses = sorted({row.course_id for row in negotiated})
    return Validation(
        snapshot_digest=snap.digest(),
        valid=not hard,
        complete=not omissions,
        within_negotiable_budget=len(courses) <= 5
        and all(
            len({item.course_id for item in negotiated if item.policy_id == key}) <= budget
            for key, budget in budgets.items()
        ),
        hard_violations=hard,
        omissions=omissions,
        negotiable_conflicts=negotiated,
        distinct_courses_in_conflict=courses,
    )
