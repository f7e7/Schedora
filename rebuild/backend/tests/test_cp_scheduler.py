from datetime import timedelta
from itertools import product

from test_schedule_validator import baseline, instant, rule, uid

from schedora.academics.cp_scheduler import solve
from schedora.academics.schedule_contract import Candidate, InstructorPeriod, Period, Placement
from schedora.academics.schedule_validator import validate
from schedora.academics.solver_contract import Outcome, SolverConfig


def test_cp_sat_matches_enumeration_and_rejects_proved_impossible_model() -> None:
    snapshot, _ = baseline()
    config = SolverConfig(grid_minutes=60)
    for end, expected in ((11, Outcome.FEASIBLE), (10, Outcome.PROVEN_INFEASIBLE)):
        starts = range(9, end)
        slots = (Period(starts_at=instant(9), ends_at=instant(end)),)
        restricted = snapshot.model_copy(
            update={
                "obligations": tuple(
                    o.model_copy(
                        update={
                            "windows": slots,
                            "starts_before": instant(end),
                        }
                    )
                    for o in snapshot.obligations
                ),
            }
        )
        possibilities = []
        for hours in product(starts, repeat=2):
            candidate = Candidate(
                placements=[
                    Placement(
                        occurrence_id=o.id,
                        space_id=snapshot.spaces[0].id,
                        starts_at=instant(hour),
                        ends_at=instant(hour + 1),
                    )
                    for o, hour in zip(snapshot.obligations, hours, strict=True)
                ]
            )
            possibilities.append(validate(restricted, candidate).valid)
        solved = solve(restricted, config)
        assert solved.outcome is expected
        assert (solved.proof == "witness") == any(possibilities)
        assert solved.model_digest and solved.snapshot_digest == restricted.digest()
        if any(possibilities):
            assert solved.validation and solved.validation.valid and solved.validation.complete
            assert not solved.objective_values and not solved.objective_bounds
            assert solved.native_status in {"OPTIMAL", "FEASIBLE"}
        else:
            assert solved.native_status == "INFEASIBLE" and solved.proof == "infeasible_model"


def test_negotiable_ceiling_counts_unique_courses_and_cannot_waive_hard_policies() -> None:
    snapshot, _ = baseline()
    workload = rule(1, "workload", {"schema_version": 1, "max_credits": "10", "mode": "allocated"})
    constraint = rule(
        3,
        "constraints",
        {
            "schema_version": 1,
            "instructor_unavailability": "negotiable",
        },
    )
    budget = rule(
        4,
        "negotiable_conflicts",
        {
            "budget": 5,
            "eligible_constraints": ["instructor_unavailability"],
        },
    )
    components, obligations = [], []
    for index in range(6):
        room = snapshot.components[0]
        teacher = room.instructors[0].model_copy(update={"assignment_id": uid(300 + index)})
        component = room.model_copy(
            update={
                "id": uid(100 + index),
                "course_id": uid(200 + index),
                "instructors": (teacher,),
            }
        )
        window = Period(starts_at=instant(9 + index), ends_at=instant(10 + index))
        occurrence = snapshot.obligations[0].model_copy(
            update={
                "id": uid(500 + index),
                "component_id": component.id,
                "starts_at": window.starts_at,
                "ends_at": window.ends_at,
                "windows": (window,),
                "policy_ids": (workload.id, snapshot.policies[1].id, constraint.id, budget.id),
            }
        )
        components.append(component)
        obligations.append(occurrence)
    choices = snapshot.model_copy(
        update={
            "components": tuple(components),
            "obligations": tuple(obligations),
            "policies": (workload, snapshot.policies[1], constraint, budget),
            "instructor_windows": {
                uid(80): (
                    InstructorPeriod(kind="unavailable", starts_at=instant(9), ends_at=instant(15)),
                )
            },
        }
    )
    assert solve(choices, SolverConfig(grid_minutes=60)).outcome is Outcome.PROVEN_INFEASIBLE
    components[-1] = components[-1].model_copy(update={"course_id": components[0].course_id})
    repeated = choices.model_copy(update={"components": tuple(components)})
    solution = solve(repeated, SolverConfig(grid_minutes=60))
    assert solution.outcome is Outcome.FEASIBLE
    assert solution.validation
    assert len(solution.validation.negotiable_conflicts) == 6
    assert len(solution.validation.distinct_courses_in_conflict) == 5

    hard = constraint.model_copy(
        update={
            "payload": {"schema_version": 1, "instructor_unavailability": "hard"},
        }
    )
    blocked = repeated.model_copy(
        update={"policies": (workload, snapshot.policies[1], hard, budget)}
    )
    assert solve(blocked, SolverConfig(grid_minutes=60)).outcome is Outcome.PROVEN_INFEASIBLE


def test_candidate_and_time_limits_cancellation_and_missing_policy_are_never_proof() -> None:
    snapshot, _ = baseline()
    cases = (
        (solve(snapshot, SolverConfig(max_candidates=1)), Outcome.INCONCLUSIVE),
        (solve(snapshot, SolverConfig(time_limit_seconds=1e-12)), Outcome.TIME_LIMIT),
        (solve(snapshot, SolverConfig(), cancelled=lambda: True), Outcome.CANCELLED),
        (
            solve(snapshot.model_copy(update={"policies": snapshot.policies[:1]}), SolverConfig()),
            Outcome.MISSING_POLICY,
        ),
        (
            solve(snapshot.model_copy(update={"obligations": ()}), SolverConfig()),
            Outcome.INVALID_INPUT,
        ),
    )
    for result, expected in cases:
        assert result.outcome is expected
        assert result.proof == "none" and result.placements == []


def test_setup_pool_and_directed_campus_travel_are_modelled() -> None:
    snapshot, _ = baseline()
    facility = rule(
        2,
        "resource_intervals",
        {
            "schema_version": 1,
            "setup_minutes": 10,
            "travel": [
                {"from_campus_id": str(uid(30)), "to_campus_id": str(uid(31)), "minutes": 10},
            ],
        },
    )
    campus_two = snapshot.spaces[0].model_copy(update={"id": uid(52), "campus_id": uid(31)})
    component_two = snapshot.components[1].model_copy(
        update={"campus_id": uid(31), "resources": ()}
    )
    first, second = snapshot.obligations
    first = first.model_copy(
        update={"windows": (Period(starts_at=instant(9), ends_at=instant(10)),)}
    )
    second = second.model_copy(
        update={"windows": (Period(starts_at=instant(10), ends_at=instant(11)),)}
    )
    scoped = snapshot.model_copy(
        update={
            "spaces": (*snapshot.spaces, campus_two),
            "components": (snapshot.components[0], component_two),
            "obligations": (first, second),
            "policies": (snapshot.policies[0], facility),
        }
    )
    assert solve(scoped, SolverConfig(grid_minutes=10)).outcome is Outcome.PROVEN_INFEASIBLE
    expanded = second.model_copy(
        update={
            "windows": (
                Period(
                    starts_at=instant(10),
                    ends_at=instant(11) + timedelta(minutes=10),
                ),
            )
        }
    )
    solution = solve(
        scoped.model_copy(update={"obligations": (first, expanded)}), SolverConfig(grid_minutes=10)
    )
    assert solution.outcome is Outcome.FEASIBLE
    assert solution.placements[1].starts_at == instant(10, 10)
