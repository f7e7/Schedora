from datetime import timedelta

import pytest
from test_schedule_validator import baseline, instant, rule, uid

from schedora.academics.cp_scheduler import solve
from schedora.academics.diagnosis import EvidenceMismatch, diagnose
from schedora.academics.schedule_contract import InstructorPeriod
from schedora.academics.solver_contract import OptimizationConfig, Outcome, SolverConfig


@pytest.mark.parametrize("optimized", [False, True])
def test_exact_replay_and_multiple_independent_conflicting_sets(optimized: bool) -> None:
    snapshot, _ = baseline()
    components = tuple(
        component.model_copy(
            update={
                "instructors": (component.instructors[0].model_copy(update={"qualifications": ()}),)
            }
        )
        for component in snapshot.components
    )
    workload = snapshot.policies[0]
    snapshot = snapshot.model_copy(
        update={
            "components": components,
            "policies": (
                workload.model_copy(update={"payload": {**workload.payload, "max_credits": "1"}}),
                snapshot.policies[1],
            ),
        }
    )
    config = SolverConfig(grid_minutes=60, optimization=OptimizationConfig() if optimized else None)
    result = solve(snapshot, config)
    assert result.outcome is Outcome.PROVEN_INFEASIBLE
    report = diagnose(snapshot, result, uid(510), uid(511), uid(512))
    assert report.status == "proven"
    assert report.probes[0].model_digest == result.model_digest
    assert report.attempt_id == uid(511)
    assert report.policy_versions[workload.id] == workload.version
    items = {item.constraint_id: item for item in report.items}
    assert items["additional_conflict_set"].classification == "proven_conflicting_evidence"
    assert items["workload_limit"].classification == "verified_contributing_constraint"
    with pytest.raises(EvidenceMismatch, match="model_digest"):
        diagnose(
            snapshot, result.model_copy(update={"model_digest": "0" * 64}), uid(1), uid(2), uid(3)
        )
    with pytest.raises(EvidenceMismatch, match="snapshot_digest"):
        diagnose(
            snapshot,
            result.model_copy(update={"snapshot_digest": "0" * 64}),
            uid(1),
            uid(2),
            uid(3),
        )


def test_budget_probe_requires_distinct_courses_and_preserves_input() -> None:
    snapshot, _ = baseline()
    hard = rule(3, "constraints", {"schema_version": 1, "instructor_unavailability": "negotiable"})
    eligibility = rule(
        4,
        "negotiable_conflicts",
        {"budget": 1, "eligible_constraints": ["instructor_unavailability"]},
    )
    snapshot = snapshot.model_copy(
        update={
            "obligations": tuple(
                o.model_copy(update={"policy_ids": (*o.policy_ids, hard.id, eligibility.id)})
                for o in snapshot.obligations
            ),
            "policies": (*snapshot.policies, hard, eligibility),
            "instructor_windows": {
                uid(80): (
                    InstructorPeriod(kind="unavailable", starts_at=instant(8), ends_at=instant(18)),
                )
            },
        }
    )
    original = snapshot.digest()
    result = solve(snapshot, SolverConfig(grid_minutes=60))
    assert result.outcome is Outcome.PROVEN_INFEASIBLE
    report = diagnose(snapshot, result, uid(1), uid(2), uid(3))
    budget = next(item for item in report.items if item.constraint_id == "negotiable_budget")
    assert budget.classification == "verified_contributing_constraint"
    assert {eligibility.id, *(c.course_id for c in snapshot.components)} <= set(budget.source_ids)
    assert report.policy_budgets[eligibility.id] == 1
    assert snapshot.digest() == original


@pytest.mark.parametrize("failure", ["missing", "conflicting", "contact_minutes"])
def test_input_errors_have_frozen_source_refs(failure: str) -> None:
    snapshot, _ = baseline()
    first = snapshot.obligations[0]
    component = snapshot.components[0]
    if failure == "missing":
        snapshot = snapshot.model_copy(
            update={
                "obligations": (
                    first.model_copy(update={"policy_ids": (snapshot.policies[1].id,)}),
                    snapshot.obligations[1],
                )
            }
        )
    elif failure == "conflicting":
        duplicate = snapshot.policies[0].model_copy(update={"id": uid(444)})
        snapshot = snapshot.model_copy(
            update={
                "policies": (*snapshot.policies, duplicate),
                "obligations": (
                    first.model_copy(update={"policy_ids": (*first.policy_ids, duplicate.id)}),
                    snapshot.obligations[1],
                ),
            }
        )
    else:
        snapshot = snapshot.model_copy(
            update={
                "components": (
                    component.model_copy(update={"required_minutes": 61}),
                    snapshot.components[1],
                ),
            }
        )
    result = solve(snapshot, SolverConfig())
    report = diagnose(snapshot, result, uid(1), uid(2), uid(3))
    assert report.status == "input_error"
    assert report.items[0].classification == "missing_or_inconsistent_input"
    assert (component.id if failure == "contact_minutes" else first.id) in report.items[
        0
    ].source_ids
    assert report.original_proof == "none"
    assert not report.probes


def test_timeout_and_interrupted_diagnosis_are_distinct() -> None:
    snapshot, _ = baseline()
    result = solve(snapshot, SolverConfig(time_limit_seconds=0.000000001))
    assert result.outcome is Outcome.TIME_LIMIT
    unproved = diagnose(snapshot, result, uid(1), uid(2), uid(3))
    assert unproved.status == "not_proven"
    assert not unproved.probes
    snapshot = snapshot.model_copy(update={"spaces": ()})
    proof = solve(snapshot, SolverConfig())
    assert proof.outcome is Outcome.PROVEN_INFEASIBLE
    interrupted = diagnose(snapshot, proof, uid(1), uid(2), uid(3), cancelled=lambda: True)
    assert interrupted.status == "interrupted"
    assert interrupted.items[0].classification == "resource_limited_or_interrupted"
    assert not interrupted.probes


def test_calendar_window_sources_and_required_coverage() -> None:
    snapshot, _ = baseline()
    # The original start is outside the frozen windows and the configured grid
    # supplies no other start before the occurrence's deadline.
    first = snapshot.obligations[0]
    snapshot = snapshot.model_copy(
        update={
            "obligations": (
                first.model_copy(
                    update={
                        "starts_at": instant(7),
                        "ends_at": instant(8),
                        "starts_before": instant(8) - timedelta(minutes=1),
                    }
                ),
                snapshot.obligations[1],
            )
        }
    )
    result = solve(snapshot, SolverConfig(grid_minutes=60))
    report = diagnose(snapshot, result, uid(1), uid(2), uid(3))
    assert report.status == "proven"
    core = next(x for x in report.items if x.constraint_id == "remaining_constraint_groups")
    assert {first.calendar_id, first.id} <= set(core.source_ids)
