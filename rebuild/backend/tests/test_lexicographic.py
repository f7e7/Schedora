from datetime import timedelta
from time import monotonic
from unittest.mock import patch

from ortools.sat.python import cp_model
from test_schedule_validator import baseline, instant, uid

from schedora.academics import lexicographic
from schedora.academics.cp_scheduler import SemesterModel, solve
from schedora.academics.match_score import METRIC_NAMES, calculate
from schedora.academics.schedule_contract import Candidate, InstructorPeriod
from schedora.academics.schedule_validator import validate
from schedora.academics.solver_contract import (
    OptimizationConfig,
    Outcome,
    SolverConfig,
    SolveResult,
)


def test_equal_quality_alternatives_and_shortfall_have_real_placement_distance() -> None:
    snapshot, _ = baseline()
    # Same equipment and capacity in a second room permits a meaningful interchangeable placement.
    extra = snapshot.spaces[0].model_copy(update={"id": uid(52)})
    snapshot = snapshot.model_copy(update={"spaces": (snapshot.spaces[0], extra)})
    config = SolverConfig(
        grid_minutes=60,
        optimization=OptimizationConfig(
            alternatives=3,
            minimum_difference=2,
        ),
    )
    result = solve(snapshot, config)
    assert result.outcome is Outcome.OPTIMAL, result.model_dump()
    assert len(result.tiers) == 9
    assert all(t.proven and t.value == t.bound for t in result.tiers)
    assert [t.name for t in result.tiers] == [
        "hard_constraints",
        "distinct_conflicted_courses",
        "conflict_severity",
        *METRIC_NAMES,
    ]
    assert (
        len(result.alternatives) == 3
        or result.alternative_shortfall == "equal_quality_domain_exhausted"
    )
    assert len(result.alternatives) >= 2
    for index, option in enumerate(result.alternatives):
        assert option.validation.valid and option.validation.complete
        assert option.objective_values == result.objective_values
        for other in result.alternatives[:index]:
            peer = {item.occurrence_id: item for item in other.placements}
            assert sum(p != peer[p.occurrence_id] for p in option.placements) >= 2
    exhausted = solve(
        snapshot,
        SolverConfig(
            grid_minutes=60,
            optimization=OptimizationConfig(
                alternatives=3,
                minimum_difference=3,
            ),
        ),
    )
    assert len(exhausted.alternatives) == 1
    assert exhausted.alternative_shortfall == "equal_quality_domain_exhausted"


def test_preference_and_compactness_use_exact_approved_windows() -> None:
    snapshot, _ = baseline()
    snapshot = snapshot.model_copy(
        update={
            "instructor_windows": {
                uid(80): (
                    InstructorPeriod(kind="preferred", starts_at=instant(12), ends_at=instant(14)),
                ),
            }
        }
    )
    result = solve(snapshot, SolverConfig(grid_minutes=60, optimization=OptimizationConfig()))
    assert result.outcome is Outcome.OPTIMAL
    assert result.objective_values["instructor_preferences"] == 2 * 3600 * 1000000
    assert result.objective_values["student_compactness"] == 4 * 3600 * 1000000
    assert result.objective_values["session_gaps"] == 0


def test_each_tier_dominates_all_later_tiers() -> None:
    snapshot, _ = baseline()
    config = SolverConfig(grid_minutes=60, optimization=OptimizationConfig(alternatives=2))
    names = ("distinct_conflicted_courses", "conflict_severity", *METRIC_NAMES)
    for position in range(len(names) - 1):
        engine = SemesterModel(snapshot, config, lambda: None)
        engine.build()
        # Two complete possible objective vectors are exhaustively represented by one Boolean.
        # The lower tier offers a 100-point improvement at a cost of one higher-tier unit.
        pick = engine.model.new_bool_var("fixture_choice")
        objectives = [
            lexicographic.Metric(
                name,
                "min",
                pick if index == position else 100 * (1 - pick) if index > position else 0,
                100,
            )
            for index, name in enumerate(names)
        ]
        evidence = SolveResult(
            outcome=Outcome.INCONCLUSIVE,
            termination_reason="fixture",
            snapshot_digest=snapshot.digest(),
            configuration=config,
        )
        with patch.object(lexicographic, "metrics", return_value=objectives):
            result = lexicographic.optimize(engine, evidence, monotonic() + 10, lambda: False)
        assert result.outcome is Outcome.OPTIMAL
        assert result.objective_values[names[position]] == 0
        assert result.objective_values[names[position + 1]] == 100


def test_unproven_tier_stops_and_keeps_only_validated_incumbent() -> None:
    snapshot, _ = baseline()
    config = SolverConfig(grid_minutes=60, optimization=OptimizationConfig())
    actual = lexicographic.solve_model
    calls = 0

    def stop_after_upper_tiers(
        engine: SemesterModel, deadline: float
    ) -> tuple[cp_model.CpSolver, cp_model.CpSolverStatus]:
        nonlocal calls
        calls += 1
        solver, status = actual(engine, deadline)
        return solver, cp_model.FEASIBLE if calls == 3 else status

    with patch.object(lexicographic, "solve_model", side_effect=stop_after_upper_tiers):
        result = solve(snapshot, config)
    assert calls == 3
    assert result.outcome is Outcome.INCONCLUSIVE
    assert [tier.proven for tier in result.tiers] == [True, True, False]
    assert result.tiers[-1].bound is not None
    assert result.validation and result.validation.valid and len(result.alternatives) == 1
    timeout = solve(snapshot, config.model_copy(update={"time_limit_seconds": 1e-12}))
    assert timeout.outcome is Outcome.TIME_LIMIT and timeout.proof == "none"


def test_score_normalizes_excludes_missing_and_never_approves_invalid() -> None:
    snapshot, candidate = baseline()
    candidate.placements[0] = candidate.placements[0].model_copy(
        update={
            "ends_at": candidate.placements[0].ends_at - timedelta(seconds=1),
        }
    )
    report = validate(snapshot, Candidate(placements=candidate.placements))
    empty = calculate({}, {}, uid(200), uid(201), "UNKNOWN", None, report)
    assert empty.overall is None and not any(m.applicable for m in empty.metrics)
    score = calculate(
        {"instructor_preferences": 12, "session_gaps": 0},
        {"instructor_preferences": 10, "session_gaps": 0},
        uid(200),
        uid(201),
        "OPTIMAL",
        "test",
        report,
    )
    assert score.overall == 100 and not score.acceptable and not score.hard_valid
    assert score.metrics[3].exclusion_reason == "no_applicable_domain"
    midpoint = calculate(
        {"instructor_preferences": 2, "session_gaps": 0},
        {"instructor_preferences": 4, "session_gaps": 6},
        uid(200),
        uid(201),
        "OPTIMAL",
        "test",
        report,
    )
    assert midpoint.overall == 75
