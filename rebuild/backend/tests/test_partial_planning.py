from decimal import Decimal
from fractions import Fraction

from test_schedule_validator import baseline, instant

from schedora.academics.cp_scheduler import solve
from schedora.academics.partial_planning import account_for_partial_plan
from schedora.academics.schedule_contract import Candidate, LockInput, Period
from schedora.academics.schedule_validator import contact_seconds, validate
from schedora.academics.solver_contract import Outcome, SolverConfig


def test_partial_solver_maximizes_minutes_and_keeps_term_obligations() -> None:
    snapshot, _ = baseline()
    short, long = snapshot.obligations
    first, second = snapshot.components
    workload = snapshot.policies[0]
    common = {
        "starts_at": instant(9),
        "starts_before": instant(10),
        "windows": (Period(starts_at=instant(9), ends_at=instant(11)),),
    }
    snapshot = snapshot.model_copy(
        update={
            "obligations": (
                short.model_copy(update={**common, "ends_at": instant(10)}),
                long.model_copy(update={**common, "ends_at": instant(11)}),
            ),
            "components": (
                first,
                second.model_copy(
                    update={
                        "course_id": first.course_id,
                        "required_minutes": 120,
                        "instructors": (
                            second.instructors[0].model_copy(update={"credits": Decimal(2)}),
                        ),
                    }
                ),
            ),
            "policies": (
                workload.model_copy(update={"payload": {**workload.payload, "max_credits": "3"}}),
                snapshot.policies[1],
            ),
        }
    )
    config = SolverConfig(grid_minutes=60)
    assert solve(snapshot, config).outcome is Outcome.PROVEN_INFEASIBLE
    result = solve(snapshot, config.model_copy(update={"partial": True}))
    assert result.outcome is Outcome.OPTIMAL
    assert result.objective_values == result.objective_bounds == {"placed_minutes": 120}
    report = account_for_partial_plan(snapshot, result)
    assert report is not None
    assert result.validation and result.validation.valid and not result.validation.complete
    assert report.remaining_minutes == 60
    assert [row.occurrence_id for row in report.placements] == [long.id]
    assert [row.occurrence_id for row in report.unplaced] == [short.id]
    assert report.unplaced[0].reason == "not_selected"
    assert report.by_course[0].required_minutes == 180
    assert report.by_course[0].remaining_minutes == 60
    assert [row.remaining_minutes for row in report.by_component] == [60, 0]
    assert sum(contact_seconds(row) for row in report.placements) / 60 == Fraction(120)


def test_empty_domain_is_reported_but_bad_input_has_no_partial_plan() -> None:
    base, candidate = baseline()
    config = SolverConfig(partial=True)
    no_rooms = base.model_copy(update={"spaces": ()})
    result = solve(no_rooms, config)
    report = account_for_partial_plan(no_rooms, result)
    assert report is not None
    assert not report.placements and report.remaining_minutes == 120
    assert {row.reason for row in report.unplaced} == {"no_eligible_placement"}
    missing_policy = base.model_copy(update={"policies": base.policies[:1]})
    bad = solve(missing_policy, config)
    assert bad.outcome is Outcome.MISSING_POLICY
    assert account_for_partial_plan(missing_policy, bad) is None
    locked = no_rooms.model_copy(
        update={
            "locks": (
                LockInput(
                    id=base.university_id,
                    revision_id=base.semester_id,
                    placement=candidate.placements[0],
                    lock_time=True,
                    lock_room=True,
                ),
            )
        }
    )
    assert solve(locked, config).outcome is Outcome.PROVEN_INFEASIBLE
    forged = result.model_copy(update={"placements": candidate.placements})
    forged.validation = validate(no_rooms, Candidate(placements=forged.placements))
    assert account_for_partial_plan(no_rooms, forged) is None
