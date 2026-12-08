from datetime import datetime
from math import ceil
from time import monotonic
from typing import Literal
from uuid import UUID

from ortools.sat.python import cp_model
from pydantic import Field, JsonValue, TypeAdapter, ValidationError

from schedora.academics.cp_scheduler import ORTOOLS_VERSION, CompileFailure, SemesterModel
from schedora.academics.lexicographic import digest_model, metrics, solve_model
from schedora.academics.match_score import MatchScore, calculate
from schedora.academics.scenario_inputs import (
    ScenarioInputError,
    ScenarioRequest,
    protected_placements,
)
from schedora.academics.schedule_contract import Candidate, Contract, Finding, Placement, Snapshot
from schedora.academics.schedule_validator import contact_seconds, validate
from schedora.academics.solver_contract import SolverConfig

JSON = TypeAdapter(dict[str, JsonValue])


class RepairAttempt(Contract):
    scope: Literal["affected", "expanded"]
    movable_occurrences: list[UUID]
    native_status: str
    model_digest: str | None = None
    cost: int | None = None
    lower_bound: int | None = None


class RepairResult(Contract):
    algorithm_version: Literal[1] = 1
    evaluated_at: datetime
    solver_version: str = ORTOOLS_VERSION
    outcome: Literal["verified", "infeasible", "inconclusive", "invalid_input"] = "inconclusive"
    reason: str = "not_started"
    minimum_proven: bool = False
    cost_function: Literal["count_changed_retained_placements"] = (
        "count_changed_retained_placements"
    )
    base_digest: str
    scenario_digest: str
    preserved_elapsed: list[UUID] = Field(default_factory=list)
    attempts: list[RepairAttempt] = Field(default_factory=list)
    comparison: dict[str, JsonValue] = Field(default_factory=dict)


def pinned_model(
    snapshot: Snapshot,
    reference: dict[UUID, Placement],
    config: SolverConfig,
    deadline: float,
) -> SemesterModel:
    def check() -> None:
        if monotonic() >= deadline:
            raise TimeoutError

    built = SemesterModel(snapshot, config, check)
    built.additional_starts = {key: row.starts_at for key, row in reference.items()}
    built.build()
    return built


def run_attempt(
    snapshot: Snapshot,
    baseline: dict[UUID, Placement],
    protected: dict[UUID, Placement],
    mutable: set[UUID],
    rooms: dict[UUID, UUID],
    cutoff: datetime,
    config: SolverConfig,
    deadline: float,
    scope: Literal["affected", "expanded"],
) -> tuple[RepairAttempt, list[Placement] | None]:
    attempt = RepairAttempt(
        scope=scope, movable_occurrences=sorted(mutable), native_status="NOT_RUN"
    )
    try:
        model = pinned_model(snapshot, baseline, config, deadline)
        preserved = []
        for option in model.choices:
            model.check()
            current = option.visit.placement
            key = current.occurrence_id
            previous = baseline.get(key)
            if (
                (key in protected and current != previous)
                or (key not in protected and current.starts_at <= cutoff)
                or (key not in mutable and current != previous)
                or (key in rooms and rooms[key] != current.space_id)
            ):
                model.model.add(option.selected == 0)
            if current == previous:
                preserved.append(option.selected)
        retained = len(baseline.keys() & {row.id for row in snapshot.obligations})
        model.model.minimize(retained - sum(preserved))
        attempt.model_digest = digest_model(model)
        model.check()
        solver, status = solve_model(model, deadline)
    except TimeoutError:
        attempt.native_status = "TIME_LIMIT"
        return attempt, None
    except CompileFailure as error:
        attempt.native_status = error.reason
        return attempt, None
    except (ValidationError, KeyError, ValueError, OverflowError):
        attempt.native_status = "INVALID_MODEL_INPUT"
        return attempt, None
    attempt.native_status = solver.status_name(status)
    if status not in {cp_model.OPTIMAL, cp_model.FEASIBLE}:
        return attempt, None
    witness = [
        choice.visit.placement for choice in model.choices if solver.boolean_value(choice.selected)
    ]
    attempt.cost = sum(
        row.occurrence_id in baseline and row != baseline[row.occurrence_id] for row in witness
    )
    attempt.lower_bound = ceil(solver.best_objective_bound)
    return attempt, witness


def fixed_score(
    snapshot: Snapshot,
    placements: list[Placement],
    reference_id: UUID,
    revision_id: UUID,
    config: SolverConfig,
) -> MatchScore | None:
    report = validate(snapshot, Candidate(placements=placements))
    if not (report.valid and report.complete and report.within_negotiable_budget):
        return None
    reference = {row.occurrence_id: row for row in placements}
    deadline = monotonic() + 1.5
    try:
        built = pinned_model(snapshot, reference, config, deadline)
        for option in built.choices:
            built.check()
            placement = option.visit.placement
            if placement != reference.get(placement.occurrence_id):
                built.model.add(option.selected == 0)
        tiers = metrics(built)
        built.check()
        solver, status = solve_model(built, deadline)
    except (TimeoutError, CompileFailure, ValidationError, ValueError, OverflowError):
        return None
    if status not in {cp_model.OPTIMAL, cp_model.FEASIBLE}:
        return None
    return calculate(
        {entry.name: solver.value(entry.expression) for entry in tiers},
        {entry.name: entry.normalization_max for entry in tiers},
        reference_id,
        revision_id,
        solver.status_name(status),
        ORTOOLS_VERSION,
        report,
    )


def compare(
    before: Snapshot,
    after: Snapshot,
    original: list[Placement],
    witness: list[Placement] | None,
) -> dict[str, JsonValue]:
    old = {row.occurrence_id: row for row in original}
    new = {row.occurrence_id: row for row in witness or []}
    base_obligations = {row.id: row for row in before.obligations}
    scenario_obligations = {row.id: row for row in after.obligations}
    base_component = {row.id: row for row in before.components}
    scenario_component = {row.id: row for row in after.components}
    comparable = base_obligations.keys() & scenario_obligations.keys()
    changed_inputs = [
        {
            "occurrence_id": str(key),
            "before": base_component[base_obligations[key].component_id].model_dump(
                mode="json",
                include={"instructors", "resources"},
            ),
            "after": scenario_component[scenario_obligations[key].component_id].model_dump(
                mode="json",
                include={"instructors", "resources"},
            ),
        }
        for key in sorted(comparable)
        if base_component[base_obligations[key].component_id]
        != scenario_component[scenario_obligations[key].component_id]
    ]
    base_validation = validate(before, Candidate(placements=original))
    projected = validate(
        after,
        Candidate(
            placements=[old[key] for key in sorted(old.keys() & scenario_obligations.keys())]
        ),
    )
    reviewed = validate(after, Candidate(placements=witness)) if witness is not None else None

    def findings(
        rows: list[Finding],
    ) -> dict[tuple[str, tuple[UUID, ...], tuple[UUID, ...]], Finding]:
        return {(row.code, row.occurrence_ids, row.source_ids): row for row in rows}

    baseline_conflicts = findings(
        [*base_validation.hard_violations, *base_validation.negotiable_conflicts]
    )
    scenario_conflicts = findings([*projected.hard_violations, *projected.negotiable_conflicts])
    repaired_conflicts = (
        findings([*reviewed.hard_violations, *reviewed.negotiable_conflicts]) if reviewed else {}
    )
    minutes_before = sum(row.required_minutes for row in before.components)
    minutes_after = sum(row.required_minutes for row in after.components)
    return JSON.validate_python(
        {
            "original": [row.model_dump(mode="json") for row in original],
            "proposed": [row.model_dump(mode="json") for row in witness]
            if witness is not None
            else None,
            "added_occurrences": sorted(
                map(str, scenario_obligations.keys() - base_obligations.keys())
            ),
            "removed_occurrences": sorted(
                map(str, base_obligations.keys() - scenario_obligations.keys())
            ),
            "moved_occurrences": [
                str(key) for key in sorted(old.keys() & new.keys()) if old[key] != new[key]
            ],
            "changed_rooms": [
                {
                    "occurrence_id": str(key),
                    "before": str(old[key].space_id),
                    "after": str(new[key].space_id),
                }
                for key in sorted(old.keys() & new.keys())
                if old[key].space_id != new[key].space_id
            ],
            "base_placed_minutes": str(sum(contact_seconds(row) for row in original) / 60),
            "scenario_placed_minutes": (
                str(sum(contact_seconds(row) for row in witness) / 60)
                if witness is not None
                else None
            ),
            "changed_instructors_and_resources": changed_inputs,
            "base_required_minutes": minutes_before,
            "scenario_required_minutes": minutes_after,
            "required_minutes_delta": minutes_after - minutes_before,
            "base_validation": base_validation.model_dump(mode="json"),
            "unrepaired_validation": projected.model_dump(mode="json"),
            "validation": reviewed.model_dump(mode="json") if reviewed else None,
            "new_before_repair": [
                scenario_conflicts[key].model_dump(mode="json")
                for key in sorted(scenario_conflicts.keys() - baseline_conflicts.keys())
            ],
            "resolved_by_repair": [
                scenario_conflicts[key].model_dump(mode="json")
                for key in sorted(scenario_conflicts.keys() - repaired_conflicts.keys())
            ]
            if reviewed
            else [],
            "new_after_repair": [
                repaired_conflicts[key].model_dump(mode="json")
                for key in sorted(repaired_conflicts.keys() - baseline_conflicts.keys())
            ]
            if reviewed
            else [],
        }
    )


def repair(
    base: Snapshot,
    scenario: Snapshot,
    original: list[Placement],
    command: ScenarioRequest,
    cutoff: datetime,
    base_id: UUID,
    revision_id: UUID,
    scenario_id: UUID,
) -> RepairResult:
    result = RepairResult(
        base_digest=base.digest(), scenario_digest=scenario.digest(), evaluated_at=cutoff
    )
    try:
        protected = protected_placements(base, scenario, original, cutoff)
    except ScenarioInputError as error:
        result.outcome, result.reason = "invalid_input", str(error)
        return result
    result.preserved_elapsed = sorted(protected)
    deadline = monotonic() + command.time_limit_seconds
    config = SolverConfig(grid_minutes=command.grid_minutes)
    baseline = {row.occurrence_id: row for row in original}
    rooms = {change.occurrence_id: change.space_id for change in command.rooms}
    obligations = {row.id: row for row in scenario.obligations}
    affected = set(rooms) | (obligations.keys() - baseline.keys())
    projected = [baseline[key] for key in sorted(baseline.keys() & obligations.keys())]
    initial = validate(scenario, Candidate(placements=projected))
    for violation in (*initial.hard_violations, *initial.negotiable_conflicts):
        affected.update(violation.occurrence_ids)
    witness = None
    all_mutable = obligations.keys() - protected.keys()
    restriction = (affected & obligations.keys()) - protected.keys()
    scopes: list[tuple[Literal["affected", "expanded"], set[UUID]]] = [
        ("affected", set(restriction)),
    ]
    if restriction != all_mutable:
        scopes.append(("expanded", set(all_mutable)))
    for scope, mutable in scopes:
        attempt, witness = run_attempt(
            scenario,
            baseline,
            protected,
            mutable,
            rooms,
            cutoff,
            config,
            deadline,
            scope,
        )
        result.attempts.append(attempt)
        if witness is not None or attempt.native_status != "INFEASIBLE":
            break
    if witness is not None:
        validation = validate(scenario, Candidate(placements=witness))
        actual = {row.occurrence_id: row for row in witness}
        if (
            not (validation.valid and validation.complete and validation.within_negotiable_budget)
            or any(actual.get(key) != row for key, row in protected.items())
            or any(actual[key].space_id != space for key, space in rooms.items())
        ):
            result.outcome, result.reason = "invalid_input", "independent_validation_rejected"
            result.comparison = compare(base, scenario, original, None)
            result.comparison["rejected_validation"] = validation.model_dump(mode="json")
            return result
        result.outcome, result.reason = "verified", "validated_complete_witness"
        last = result.attempts[-1]
        result.minimum_proven = (
            last.native_status == "OPTIMAL"
            and last.cost == last.lower_bound
            and (last.cost == 0 or set(last.movable_occurrences) == all_mutable)
        )
    else:
        status = result.attempts[-1].native_status
        if status == "INFEASIBLE":
            result.outcome, result.reason = "infeasible", "finite_repair_domain_infeasible"
        elif status not in {"UNKNOWN", "TIME_LIMIT", "candidate_limit"}:
            result.outcome, result.reason = "invalid_input", status
        else:
            result.reason = "repair_limit_or_no_witness"
    result.comparison = compare(base, scenario, original, witness)
    original_score = fixed_score(base, original, base_id, revision_id, config)
    scenario_score = (
        fixed_score(scenario, witness, scenario_id, scenario_id, config)
        if witness is not None
        else None
    )
    result.comparison["base_match_score"] = (
        original_score.model_dump(mode="json") if original_score else None
    )
    result.comparison["scenario_match_score"] = (
        scenario_score.model_dump(mode="json") if scenario_score else None
    )
    if (
        original_score is not None
        and original_score.overall is not None
        and scenario_score is not None
        and scenario_score.overall is not None
    ):
        result.comparison["match_score_delta"] = str(
            scenario_score.overall - original_score.overall
        )
    return result
