from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID

import pytest
from pydantic import JsonValue

from schedora.academics.schedule_contract import (
    Candidate,
    ComponentInput,
    DatedCredential,
    DayBoundary,
    Facility,
    FacilityPeriod,
    Instructor,
    InstructorPeriod,
    LockInput,
    Obligation,
    Period,
    Placement,
    Policy,
    PoolUse,
    Snapshot,
)
from schedora.academics.schedule_validator import validate

DAY = date(2026, 9, 7)


def uid(value: int) -> UUID:
    return UUID(int=value)


def instant(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 9, 7, hour, minute, tzinfo=UTC)


def rule(key: int, category: str, payload: dict[str, JsonValue]) -> Policy:
    return Policy(
        id=uid(key),
        activation_id=uid(key + 100),
        category=category,
        version=1,
        starts_on=DAY,
        ends_before=DAY + timedelta(days=1),
        priority=1,
        source="Synthetic rule",
        scope={},
        payload=payload,
    )


def baseline() -> tuple[Snapshot, Candidate]:
    policy = rule(
        1,
        "workload",
        {
            "schema_version": 1,
            "max_credits": "2",
            "mode": "contact_minutes",
            "minutes_per_credit": "60",
        },
    )
    facility = rule(
        2, "resource_intervals", {"schema_version": 1, "setup_minutes": 0, "travel": []}
    )
    credential = DatedCredential(id=uid(95), starts_on=DAY, ends_on=DAY)
    windows = (Period(starts_at=instant(8), ends_at=instant(18)),)
    rooms = (
        Facility(
            id=uid(50), campus_id=uid(30), capacity=2, kind="laboratory", capabilities=("bench",)
        ),
        Facility(id=uid(51), campus_id=uid(30), capacity=1, kind="classroom"),
    )
    components = tuple(
        ComponentInput(
            id=uid(key),
            course_id=uid(key + 10),
            campus_id=uid(30),
            kind="laboratory",
            required_minutes=60,
            students=(uid(40), uid(41)),
            populations=(uid(45),),
            instructors=(
                Instructor(
                    id=uid(80),
                    assignment_id=uid(key + 20),
                    credits=Decimal("1"),
                    employment=credential,
                    qualifications=(credential,),
                ),
            ),
            capabilities=("bench",),
            resources=(PoolUse(id=uid(70), quantity=1),),
        )
        for key in (10, 11)
    )
    obligations = tuple(
        Obligation(
            id=uid(1000 + hour),
            component_id=component.id,
            calendar_id=uid(99),
            academic_date=DAY,
            starts_at=instant(hour),
            ends_at=instant(hour + 1),
            starts_before=instant(18),
            windows=windows,
            policy_ids=(policy.id, facility.id),
        )
        for hour, component in zip((9, 10), components, strict=True)
    )
    candidate = Candidate(
        placements=[
            Placement(
                occurrence_id=item.id,
                space_id=rooms[0].id,
                starts_at=item.starts_at,
                ends_at=item.ends_at,
            )
            for item in obligations
        ]
    )
    return Snapshot(
        university_id=uid(100),
        semester_id=uid(101),
        starts_on=DAY,
        ends_on=DAY,
        records={},
        components=components,
        obligations=obligations,
        spaces=rooms,
        resources=(Facility(id=uid(70), campus_id=uid(30), capacity=1),),
        instructor_windows={},
        policies=(policy, facility),
    ), candidate


def test_adjacency_exact_capacity_exact_contact_and_complete_coverage() -> None:
    snapshot, candidate = baseline()
    result = validate(snapshot, candidate)
    assert result.valid and result.complete and result.within_negotiable_budget
    assert result.hard_violations == result.omissions == result.negotiable_conflicts == []
    replay = Snapshot.model_validate_json(snapshot.model_dump_json())
    assert replay.digest() == snapshot.digest()
    assert validate(replay, candidate) == result
    partial = validate(snapshot, Candidate(placements=candidate.placements[:1], feasible=True))
    assert partial.valid and not partial.complete
    assert {item.code for item in partial.omissions} == {"missing_occurrence", "component_contact"}


def test_fake_solver_success_with_every_collision_and_pool_overbooking() -> None:
    snapshot, candidate = baseline()
    first, second = candidate.placements
    result = validate(
        snapshot,
        Candidate(
            feasible=True,
            placements=[
                first,
                second.model_copy(update={"starts_at": first.starts_at, "ends_at": first.ends_at}),
            ],
        ),
    )
    assert not result.valid and result.complete
    assert {v.code for v in result.hard_violations} == {
        "instructor_collision",
        "student_collision",
        "group_collision",
        "room_collision",
        "resource_capacity",
    }
    assert all(
        v.occurrence_ids and v.source_ids and v.explanation_fa for v in result.hard_violations
    )


@pytest.mark.parametrize("cut", [timedelta(minutes=1), timedelta(microseconds=1)])
def test_shortened_contact_fails_even_by_one_microsecond(cut: timedelta) -> None:
    snapshot, candidate = baseline()
    first, second = candidate.placements
    result = validate(
        snapshot,
        Candidate(placements=[first.model_copy(update={"ends_at": first.ends_at - cut}), second]),
    )
    assert not result.valid and not result.complete
    assert "contact_duration" in {i.code for i in result.hard_violations}


def test_room_features_closures_calendar_and_locks() -> None:
    snapshot, candidate = baseline()
    first, second = candidate.placements
    closed = FacilityPeriod(kind="closed", starts_at=instant(10), ends_at=instant(11))
    opening = FacilityPeriod(kind="available", starts_at=instant(9), ends_at=instant(10))
    pool = snapshot.resources[0].model_copy(update={"windows": (opening, closed)})
    locked = LockInput(
        id=uid(200), revision_id=uid(201), placement=first, lock_time=True, lock_room=True
    )
    hard = rule(3, "constraints", {"schema_version": 1, "forbidden_space_ids": [str(uid(51))]})
    snapshot = snapshot.model_copy(
        update={
            "locks": (locked,),
            "resources": (pool,),
            "policies": (*snapshot.policies, hard),
            "obligations": (
                snapshot.obligations[0].model_copy(
                    update={"policy_ids": (*snapshot.obligations[0].policy_ids, hard.id)}
                ),
                snapshot.obligations[1],
            ),
        }
    )
    result = validate(
        snapshot,
        Candidate(
            placements=[
                first.model_copy(
                    update={"space_id": uid(51), "starts_at": instant(7), "ends_at": instant(8)}
                ),
                second,
            ]
        ),
    )
    assert {v.code for v in result.hard_violations} == {
        "calendar_window",
        "room_capacity",
        "room_capability",
        "policy_forbidden_room",
        "facility_window",
        "lock_time",
        "lock_room",
    }
    assert sum(v.code == "facility_window" for v in result.hard_violations) == 2


def test_expired_qualification_and_two_approved_workload_limit_versions() -> None:
    snapshot, candidate = baseline()
    component, second = snapshot.components
    expired = (
        component.instructors[0]
        .qualifications[0]
        .model_copy(update={"ends_on": DAY - timedelta(days=1)})
    )
    invalid_instructor = component.instructors[0].model_copy(update={"qualifications": (expired,)})
    strict = rule(4, "workload", {"schema_version": 1, "max_credits": "1", "mode": "allocated"})
    snapshot = snapshot.model_copy(
        update={
            "components": (
                component.model_copy(update={"instructors": (invalid_instructor,)}),
                second,
            ),
            "policies": (strict, snapshot.policies[1]),
            "obligations": tuple(
                o.model_copy(update={"policy_ids": (strict.id, snapshot.policies[1].id)})
                for o in snapshot.obligations
            ),
        }
    )
    result = validate(snapshot, candidate)
    assert {v.code for v in result.hard_violations} == {"qualification", "workload_limit"}
    assert any(strict.id in v.source_ids for v in result.hard_violations)
    assert "workload_conversion" not in {v.code for v in result.hard_violations}


def test_approved_unavailability_classification_and_distinct_course_budget() -> None:
    snapshot, candidate = baseline()
    preference = InstructorPeriod(kind="preferred", starts_at=instant(8), ends_at=instant(9))
    unavailable = InstructorPeriod(kind="unavailable", starts_at=instant(9), ends_at=instant(11))
    policy = rule(
        3, "constraints", {"schema_version": 1, "instructor_unavailability": "negotiable"}
    )
    eligibility = rule(
        4,
        "negotiable_conflicts",
        {"budget": 1, "eligible_constraints": ["instructor_unavailability"]},
    )
    snapshot = snapshot.model_copy(
        update={
            "policies": (*snapshot.policies, policy, eligibility),
            "instructor_windows": {uid(80): (preference, unavailable)},
            "obligations": tuple(
                o.model_copy(update={"policy_ids": (*o.policy_ids, policy.id, eligibility.id)})
                for o in snapshot.obligations
            ),
        }
    )
    report = validate(snapshot, candidate)
    assert report.valid and report.complete and not report.within_negotiable_budget
    assert len(report.negotiable_conflicts) == len(report.distinct_courses_in_conflict) == 2
    shared_course = snapshot.components[1].model_copy(
        update={"course_id": snapshot.components[0].course_id}
    )
    unique = validate(
        snapshot.model_copy(update={"components": (snapshot.components[0], shared_course)}),
        candidate,
    )
    assert unique.within_negotiable_budget and len(unique.distinct_courses_in_conflict) == 1
    hard = policy.model_copy(
        update={"payload": {"schema_version": 1, "instructor_unavailability": "hard"}}
    )
    report = validate(
        snapshot.model_copy(update={"policies": (*snapshot.policies[:2], hard, eligibility)}),
        candidate,
    )
    assert not report.valid and not report.negotiable_conflicts


def test_setup_and_approved_directed_travel_boundaries() -> None:
    snapshot, candidate = baseline()
    rule_with_setup = rule(
        2, "resource_intervals", {"schema_version": 1, "setup_minutes": 15, "travel": []}
    )
    report = validate(
        snapshot.model_copy(update={"policies": (snapshot.policies[0], rule_with_setup)}), candidate
    )
    assert {v.code for v in report.hard_violations} == {"room_collision", "resource_capacity"}

    first, second = snapshot.components
    second = second.model_copy(update={"campus_id": uid(31), "resources": ()})
    room = snapshot.spaces[0].model_copy(update={"id": uid(52), "campus_id": uid(31)})
    travel = rule(
        2,
        "resource_intervals",
        {
            "schema_version": 1,
            "setup_minutes": 0,
            "travel": [
                {"from_campus_id": str(uid(30)), "to_campus_id": str(uid(31)), "minutes": 10}
            ],
        },
    )
    snapshot = snapshot.model_copy(
        update={
            "components": (first, second),
            "spaces": (*snapshot.spaces, room),
            "policies": (snapshot.policies[0], travel),
        }
    )
    changed = Candidate(
        placements=[
            candidate.placements[0],
            candidate.placements[1].model_copy(update={"space_id": room.id}),
        ]
    )
    assert {v.code for v in validate(snapshot, changed).hard_violations} == {"travel_interval"}
    no_route = travel.model_copy(
        update={"payload": {"schema_version": 1, "setup_minutes": 0, "travel": []}}
    )
    assert {
        v.code
        for v in validate(
            snapshot.model_copy(update={"policies": (snapshot.policies[0], no_route)}), changed
        ).hard_violations
    } == {"travel_missing"}
    changed.placements[1] = changed.placements[1].model_copy(
        update={"starts_at": instant(10, 10), "ends_at": instant(11, 10)}
    )
    assert validate(snapshot, changed).valid


def test_qualification_checks_every_occupied_academic_date() -> None:
    snapshot, candidate = baseline()
    initial, _ = snapshot.obligations
    boundary = instant(18)
    starts = boundary - timedelta(minutes=30)
    ends = boundary + timedelta(minutes=30)
    extended = initial.model_copy(
        update={
            "starts_at": starts,
            "ends_at": ends,
            "windows": (Period(starts_at=starts, ends_at=ends),),
            "later_days": (DayBoundary(day=DAY + timedelta(days=1), starts_at=boundary),),
        }
    )
    moved = candidate.placements[0].model_copy(update={"starts_at": starts, "ends_at": ends})
    result = validate(
        snapshot.model_copy(update={"obligations": (extended, snapshot.obligations[1])}),
        Candidate(placements=[moved, candidate.placements[1]]),
    )
    assert {v.code for v in result.hard_violations} == {"qualification"}
    assert result.hard_violations[0].details["teaching_dates"] == [
        str(DAY),
        str(DAY + timedelta(days=1)),
    ]
