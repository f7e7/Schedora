from test_schedule_validator import baseline, uid

from schedora.academics.cp_scheduler import solve
from schedora.academics.schedule_contract import (
    Candidate,
    LockInput,
    instructor_ids,
    resource_allocation,
)
from schedora.academics.schedule_validator import validate
from schedora.academics.solver_contract import Outcome, SolverConfig


def test_occurrence_instructor_and_resource_locks_apply_in_solver_and_validator() -> None:
    base, candidate = baseline()
    component = base.components[0]
    placement = candidate.placements[0]
    lock = LockInput(
        id=uid(990),
        revision_id=uid(991),
        placement=placement,
        lock_time=False,
        lock_room=False,
        lock_occurrence=True,
        instructor_ids=instructor_ids(component),
        resources=resource_allocation(component),
    )
    frozen = base.model_copy(update={"locks": (lock,)})
    assert solve(frozen, SolverConfig(grid_minutes=60)).outcome is Outcome.FEASIBLE
    omitted = validate(frozen, Candidate(placements=candidate.placements[1:]))
    assert {"lock_occurrence", "lock_instructor", "lock_resources"} <= {
        row.code for row in omitted.hard_violations
    }
    resource = component.resources[0].model_copy(update={"quantity": 2})
    substitute = component.instructors[0].model_copy(update={"id": uid(998)})
    changed = component.model_copy(update={"instructors": (substitute,), "resources": (resource,)})
    incompatible = frozen.model_copy(update={"components": (changed, base.components[1])})
    report = validate(incompatible, candidate)
    assert {"lock_instructor", "lock_resources"} <= {row.code for row in report.hard_violations}
    assert solve(incompatible, SolverConfig(partial=True)).outcome is Outcome.PROVEN_INFEASIBLE


def test_legacy_time_room_lock_snapshot_serialization_preserves_known_fields() -> None:
    _, candidate = baseline()
    payload = {
        "id": str(uid(990)),
        "revision_id": str(uid(991)),
        "placement": candidate.placements[0].model_dump(mode="json"),
        "lock_time": True,
        "lock_room": True,
    }
    assert LockInput.model_validate(payload).model_dump(mode="json") == payload
