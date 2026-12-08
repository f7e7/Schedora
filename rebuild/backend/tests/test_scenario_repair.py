import pytest
from test_schedule_validator import baseline, instant, rule, uid

from schedora.academics.scenario_inputs import (
    AvailabilityChange,
    CalendarChange,
    FacilityChange,
    InstructorChange,
    ScenarioInputError,
    ScenarioRequest,
    apply_proposals,
    protected_placements,
)
from schedora.academics.scenario_repair import repair
from schedora.academics.schedule_contract import FacilityPeriod, InstructorPeriod, LockInput, Period


def test_pool_closure_expands_scope_when_a_shared_reservation_must_move() -> None:
    base, candidate = baseline()
    first, second = base.obligations
    base = base.model_copy(
        update={
            "obligations": (
                first.model_copy(
                    update={
                        "windows": (Period(starts_at=instant(9), ends_at=instant(11)),),
                        "starts_before": instant(11),
                    }
                ),
                second.model_copy(
                    update={
                        "windows": (Period(starts_at=instant(10), ends_at=instant(12)),),
                        "starts_before": instant(12),
                    }
                ),
            )
        }
    )
    request = ScenarioRequest(
        label="Synthetic pool closure",
        grid_minutes=60,
        closures=(
            FacilityChange(
                facility_id=base.resources[0].id,
                periods=(FacilityPeriod(kind="closed", starts_at=instant(9), ends_at=instant(10)),),
            ),
        ),
    )
    digest = base.digest()
    scenario = apply_proposals(base, base, request, instant(7))
    report = repair(
        base, scenario, candidate.placements, request, instant(7), uid(1), uid(2), uid(3)
    )
    assert base.digest() == digest and scenario.digest() != digest
    assert report.outcome == "verified", report.model_dump()
    assert [attempt.native_status for attempt in report.attempts] == ["INFEASIBLE", "OPTIMAL"]
    assert report.attempts[0].movable_occurrences == [first.id]
    assert set(report.attempts[1].movable_occurrences) == {first.id, second.id}
    assert report.minimum_proven and report.attempts[1].cost == 2
    assert report.comparison["required_minutes_delta"] == 0
    assert report.comparison["resolved_by_repair"]
    assert report.comparison["base_match_score"] is not None
    assert report.comparison["scenario_match_score"] is not None


def test_elapsed_and_locked_placements_are_inviolable() -> None:
    base, candidate = baseline()
    first, second = candidate.placements
    lock = LockInput(
        id=uid(801),
        revision_id=uid(802),
        placement=second,
        lock_time=True,
        lock_room=True,
    )
    base = base.model_copy(update={"locks": (lock,)})
    request = ScenarioRequest(
        label="Local closure",
        grid_minutes=60,
        closures=(
            FacilityChange(
                facility_id=second.space_id,
                periods=(
                    FacilityPeriod(
                        kind="closed", starts_at=second.starts_at, ends_at=second.ends_at
                    ),
                ),
            ),
        ),
    )
    cutoff = instant(9)
    scenario = apply_proposals(base, base, request, cutoff)
    report = repair(base, scenario, candidate.placements, request, cutoff, uid(1), uid(2), uid(3))
    assert report.preserved_elapsed == [first.occurrence_id]
    assert report.outcome == "infeasible"
    assert not report.minimum_proven and report.comparison["proposed"] is None
    removed = scenario.model_copy(update={"obligations": scenario.obligations[1:]})
    with pytest.raises(ScenarioInputError, match="scenario_removed_elapsed_or_locked_occurrence"):
        protected_placements(base, removed, candidate.placements, cutoff)


def test_one_room_change_keeps_elapsed_meeting_and_other_placement_fields() -> None:
    base, candidate = baseline()
    extra = base.spaces[0].model_copy(update={"id": uid(807)})
    base = base.model_copy(update={"spaces": (*base.spaces, extra)})
    first, second = candidate.placements
    request = ScenarioRequest(
        label="Replace booked room",
        grid_minutes=60,
        closures=(
            FacilityChange(
                facility_id=second.space_id,
                periods=(
                    FacilityPeriod(
                        kind="closed", starts_at=second.starts_at, ends_at=second.ends_at
                    ),
                ),
            ),
        ),
    )
    scenario = apply_proposals(base, base, request, instant(9))
    report = repair(
        base, scenario, candidate.placements, request, instant(9), uid(1), uid(2), uid(3)
    )
    assert report.outcome == "verified"
    assert len(report.attempts) == 1
    assert report.comparison["moved_occurrences"] == [str(second.occurrence_id)]
    assert report.preserved_elapsed == [first.occurrence_id]
    assert report.comparison["required_minutes_delta"] == 0


def test_overlay_calendar_section_and_instructor_changes_keep_base_immutable() -> None:
    base, candidate = baseline()
    oldest, donor = base.obligations
    original_teacher = base.components[0].instructors[0]
    instructor = base.components[1].instructors[0].model_copy(update={"id": uid(810)})
    policy = rule(
        3,
        "constraints",
        {
            "schema_version": 1,
            "instructor_unavailability": "hard",
        },
    )
    base = base.model_copy(
        update={
            "components": (
                base.components[0],
                base.components[1].model_copy(
                    update={
                        "course_id": base.components[0].course_id,
                        "instructors": (instructor,),
                    }
                ),
            ),
            "policies": (*base.policies, policy),
            "obligations": tuple(
                row.model_copy(update={"policy_ids": (*row.policy_ids, policy.id)})
                for row in base.obligations
            ),
            "records": {
                "sections": [{"id": str(uid(805))}],
                "session_components": [
                    {"id": str(donor.component_id), "section_id": str(uid(805))}
                ],
            },
        }
    )
    request = ScenarioRequest(
        label="Synthetic overlay",
        calendar=(
            CalendarChange(
                occurrence_id=oldest.id,
                use_approved_window_from=donor.id,
            ),
        ),
        instructors=(
            InstructorChange(
                component_id=oldest.component_id,
                assignment_id=original_teacher.assignment_id,
                replacement_assignment_id=instructor.assignment_id,
            ),
        ),
        availability=(
            AvailabilityChange(
                instructor_id=instructor.id,
                periods=(
                    InstructorPeriod(kind="unavailable", starts_at=instant(9), ends_at=instant(10)),
                ),
            ),
        ),
        exclude_section_ids=(uid(805),),
        grid_minutes=60,
    )
    scenario = apply_proposals(base, base, request, instant(7))
    assert scenario.obligations[0].starts_at == donor.starts_at
    assert scenario.components[0].instructors[0].id == instructor.id
    assert instructor.id in scenario.instructor_windows
    assert len(base.components) == 2 and len(scenario.components) == 1
    assert base.obligations[0].starts_at == oldest.starts_at
    report = repair(
        base, scenario, candidate.placements, request, instant(7), uid(1), uid(2), uid(3)
    )
    assert report.outcome == "verified", report.model_dump()
    assert report.comparison["removed_occurrences"] == [str(donor.id)]
    assert report.comparison["required_minutes_delta"] == -60
