from itertools import product

import pytest
from ortools.sat.python import cp_model
from test_schedule_validator import baseline, instant, rule, uid

from schedora.academics import corrections
from schedora.academics.corrections import CorrectionRequest, recommend
from schedora.academics.cp_scheduler import SemesterModel
from schedora.academics.lexicographic import solve_model
from schedora.academics.schedule_contract import Candidate, InstructorPeriod, Period
from schedora.academics.schedule_validator import validate


@pytest.mark.parametrize("both", [False, True])
def test_exact_repair_minimum_matches_enumeration(both: bool) -> None:
    snapshot, candidate = baseline()
    placements = candidate.placements
    if both:
        # Neither baseline time is inside its own domain, but both can be repaired.
        placements = [
            placements[0].model_copy(update={"starts_at": instant(6), "ends_at": instant(7)}),
            placements[1].model_copy(update={"starts_at": instant(7), "ends_at": instant(8)}),
        ]
    else:
        placements = [
            placements[0],
            placements[1].model_copy(update={"space_id": uid(999)}),
        ]
    snapshot = snapshot.model_copy(
        update={
            "obligations": tuple(
                o.model_copy(
                    update={
                        "windows": (Period(starts_at=instant(9), ends_at=instant(11)),),
                        "starts_before": instant(11),
                    }
                )
                for o in snapshot.obligations
            ),
        }
    )
    costs = []
    for times in product((9, 10), repeat=2):
        tried = [
            row.model_copy(
                update={
                    "starts_at": instant(hour),
                    "ends_at": instant(hour + 1),
                    "space_id": snapshot.spaces[0].id,
                }
            )
            for row, hour in zip(placements, times, strict=True)
        ]
        if validate(snapshot, Candidate(placements=tried)).valid:
            costs.append(sum(a != b for a, b in zip(tried, placements, strict=True)))
    report = recommend(snapshot, snapshot, placements, CorrectionRequest(grid_minutes=60))
    assert report.outcome == "verified"
    assert report.validation and report.validation.valid and report.validation.complete
    assert report.minimum_proven and report.cost == report.lower_bound == min(costs)
    assert report.cost == (2 if both else 1)


def test_pinned_invalid_change_and_interrupted_proof(monkeypatch: pytest.MonkeyPatch) -> None:
    snapshot, candidate = baseline()
    impossible = candidate.placements[0].model_copy(update={"space_id": uid(777)})
    rejected = recommend(
        snapshot,
        snapshot,
        candidate.placements,
        CorrectionRequest(required_placements=[impossible]),
    )
    assert rejected.outcome == "invalid_input"
    assert not rejected.minimum_proven and not rejected.placements

    real_solve = solve_model

    def stop_after_witness(*args: object) -> tuple[cp_model.CpSolver, cp_model.CpSolverStatus]:
        built, deadline = args
        assert isinstance(built, SemesterModel) and isinstance(deadline, float)
        solver, status = real_solve(built, deadline)
        assert status == cp_model.OPTIMAL
        return solver, cp_model.FEASIBLE

    monkeypatch.setattr(corrections, "solve_model", stop_after_witness)
    interrupted = recommend(
        snapshot, snapshot, candidate.placements, CorrectionRequest(grid_minutes=60)
    )
    assert interrupted.outcome == "verified"
    assert not interrupted.minimum_proven and interrupted.native_status == "FEASIBLE"
    assert interrupted.validation and interrupted.validation.valid


def test_captured_instructor_bundle_is_verified_under_hard_availability() -> None:
    base, candidate = baseline()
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
            "policies": (*base.policies, policy),
            "obligations": tuple(
                o.model_copy(update={"policy_ids": (*o.policy_ids, policy.id)})
                for o in base.obligations
            ),
            "instructor_windows": {
                uid(80): (
                    InstructorPeriod(kind="unavailable", starts_at=instant(9), ends_at=instant(10)),
                ),
            },
        }
    )
    component = base.components[0]
    substitute = component.instructors[0].model_copy(
        update={"id": uid(123), "assignment_id": uid(124)}
    )
    prepared = base.model_copy(
        update={
            "components": (
                component.model_copy(update={"instructors": (substitute,)}),
                base.components[1],
            )
        }
    )
    report = recommend(base, prepared, candidate.placements, CorrectionRequest(grid_minutes=60))
    assert report.outcome == "verified"
    assert report.original_validation and not report.original_validation.valid
    assert report.validation and report.validation.valid
    assert report.minimum_proven and report.cost == 0
    assert report.affected_courses == [component.course_id]
    assert report.affected_occurrences == [base.obligations[0].id]
