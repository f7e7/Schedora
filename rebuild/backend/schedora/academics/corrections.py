from math import ceil
from time import monotonic
from typing import Literal
from uuid import UUID

from ortools.sat.python import cp_model
from pydantic import Field, JsonValue

from schedora.academics.cp_scheduler import ORTOOLS_VERSION, CompileFailure, SemesterModel
from schedora.academics.lexicographic import digest_model, solve_model
from schedora.academics.schedule_contract import (
    Candidate,
    Contract,
    Placement,
    Snapshot,
    Validation,
)
from schedora.academics.schedule_validator import validate
from schedora.academics.solver_contract import SolverConfig


class CorrectionRequest(Contract):
    verification_snapshot_id: UUID | None = None
    required_placements: list[Placement] = Field(default_factory=list, max_length=100)
    grid_minutes: int = Field(default=15, strict=True, ge=1, le=120)
    time_limit_seconds: float = Field(default=8, gt=0, le=30, allow_inf_nan=False)


class CorrectionReport(Contract):
    algorithm_version: Literal[1] = 1
    solver_version: str = ORTOOLS_VERSION
    outcome: Literal["verified", "infeasible", "inconclusive", "invalid_input"] = "inconclusive"
    reason: str = "not_started"
    original_digest: str
    verification_digest: str
    scope: CorrectionRequest
    native_status: str | None = None
    model_digest: str | None = None
    cost_function: Literal["count_changed_occurrences"] = "count_changed_occurrences"
    cost: int | None = None
    lower_bound: int | None = None
    minimum_proven: bool = False
    input_changes: list[dict[str, JsonValue]] = Field(default_factory=list)
    placement_changes: list[dict[str, JsonValue]] = Field(default_factory=list)
    placements: list[Placement] = Field(default_factory=list)
    affected_courses: list[UUID] = Field(default_factory=list)
    affected_occurrences: list[UUID] = Field(default_factory=list)
    original_validation: Validation | None = None
    validation: Validation | None = None


def input_changes(before: Snapshot, after: Snapshot) -> list[dict[str, JsonValue]] | None:
    if before.digest() == after.digest():
        return []
    excluded = {"records", "components", "obligations", "policies", "instructor_windows"}
    if before.model_dump(exclude=excluded) != after.model_dump(exclude=excluded):
        return None
    changes: list[dict[str, JsonValue]] = []
    for field, permitted in (
        ("components", {"instructors", "resources"}),
        ("obligations", {"policy_ids", "policy_scopes"}),
    ):
        old = {row.id: row for row in getattr(before, field)}
        new = {row.id: row for row in getattr(after, field)}
        if old.keys() != new.keys():
            return None
        for key in sorted(old):
            left, right = old[key], new[key]
            if left.model_dump(exclude=permitted) != right.model_dump(exclude=permitted):
                return None
            if left != right:
                changes.append(
                    {
                        "record_type": field,
                        "id": str(key),
                        "before": left.model_dump(mode="json", include=permitted),
                        "after": right.model_dump(mode="json", include=permitted),
                    }
                )
    for field in ("policies", "instructor_windows"):
        old_values = before.model_dump(mode="json", include={field})[field]
        new_values = after.model_dump(mode="json", include={field})[field]
        if old_values != new_values:
            changes.append({"record_type": field, "before": old_values, "after": new_values})
    return changes


def recommend(
    original: Snapshot, frozen: Snapshot, placements: list[Placement], request: CorrectionRequest
) -> CorrectionReport:
    report = CorrectionReport(
        original_digest=original.digest(),
        verification_digest=frozen.digest(),
        scope=request,
    )
    delta = input_changes(original, frozen)
    report.input_changes = delta or []
    baseline = {p.occurrence_id: p for p in placements}
    required = {p.occurrence_id: p for p in request.required_placements}
    obligations = {o.id: o for o in frozen.obligations}
    if (
        delta is None
        or len(baseline) != len(placements)
        or not baseline.keys() <= obligations.keys()
        or len(required) != len(request.required_placements)
        or not required.keys() <= obligations.keys()
    ):
        report.outcome, report.reason = "invalid_input", "incompatible_scope_or_placement"
        return report
    report.original_validation = validate(original, Candidate(placements=placements))
    deadline = monotonic() + request.time_limit_seconds

    def check() -> None:
        if monotonic() >= deadline:
            raise TimeoutError

    try:
        built = SemesterModel(frozen, SolverConfig(grid_minutes=request.grid_minutes), check)
        built.build()
        preserved = []
        mandated = set()
        for option in built.choices:
            check()
            value = option.visit.placement
            key = value.occurrence_id
            if value == baseline.get(key):
                preserved.append(option.selected)
            if value == required.get(key):
                mandated.add(key)
                built.model.add(option.selected == 1)
        if mandated != required.keys():
            report.outcome, report.reason = "invalid_input", "requested_placement_outside_domain"
            return report
        cost = len(obligations) - sum(preserved)
        built.model.minimize(cost)
        report.model_digest = digest_model(built)
        check()
        solver, status = solve_model(built, deadline)
    except TimeoutError:
        report.reason = "time_limit"
        return report
    except CompileFailure as error:
        report.outcome = "inconclusive" if error.reason == "candidate_limit" else "invalid_input"
        report.reason = error.reason
        return report

    report.native_status = solver.status_name(status)
    if status == cp_model.INFEASIBLE:
        report.outcome, report.reason = "infeasible", "finite_model_infeasible"
        return report
    if status not in {cp_model.OPTIMAL, cp_model.FEASIBLE}:
        report.reason = "no_witness"
        return report
    witness = [
        option.visit.placement for option in built.choices if solver.boolean_value(option.selected)
    ]
    tested = validate(frozen, Candidate(placements=witness))
    report.validation = tested
    if not (tested.valid and tested.complete and tested.within_negotiable_budget):
        report.outcome, report.reason = "invalid_input", "independent_validation_rejected"
        return report
    components = {component.id: component for component in frozen.components}
    for value in witness:
        key = value.occurrence_id
        old_placement = baseline.get(key)
        if old_placement != value:
            report.placement_changes.append(
                {
                    "occurrence_id": str(key),
                    "course_id": str(components[obligations[key].component_id].course_id),
                    "before": old_placement.model_dump(mode="json") if old_placement else None,
                    "after": value.model_dump(mode="json"),
                }
            )
    before_components = {component.id: component for component in original.components}
    before_obligations = {row.id: row for row in original.obligations}
    before_policies = {policy.id: policy for policy in original.policies}
    after_policies = {policy.id: policy for policy in frozen.policies}
    changed_policy_ids = {
        key
        for key in before_policies.keys() | after_policies.keys()
        if before_policies.get(key) != after_policies.get(key)
    }
    changed_windows = {
        key
        for key in original.instructor_windows.keys() | frozen.instructor_windows.keys()
        if original.instructor_windows.get(key) != frozen.instructor_windows.get(key)
    }
    affected = {row.occurrence_id for row in witness if row != baseline.get(row.occurrence_id)} | {
        row.id
        for row in frozen.obligations
        if row != before_obligations[row.id]
        or components[row.component_id] != before_components[row.component_id]
        or changed_policy_ids.intersection(row.policy_ids)
        or any(
            teacher.id in changed_windows for teacher in components[row.component_id].instructors
        )
    }
    report.affected_occurrences = sorted(affected)
    report.affected_courses = sorted(
        {components[obligations[key].component_id].course_id for key in affected}
    )
    report.placements = witness
    report.cost = len(report.placement_changes)
    report.lower_bound = ceil(solver.best_objective_bound)
    report.minimum_proven = status == cp_model.OPTIMAL and report.cost == report.lower_bound
    report.outcome = "verified"
    report.reason = "validated_witness" if report.placement_changes or delta else "already_valid"
    return report
