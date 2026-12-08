from collections import Counter
from uuid import UUID

from schedora.academics.schedule_contract import Snapshot
from schedora.academics.schedule_validator import contact_seconds
from schedora.academics.solver_contract import (
    Outcome,
    PartialPlan,
    RemainingMinutes,
    SolveResult,
    UnplacedOccurrence,
)


def account_for_partial_plan(snapshot: Snapshot, result: SolveResult) -> PartialPlan | None:
    report = result.validation
    if (
        not result.configuration.partial
        or report is None
        or not report.valid
        or not report.within_negotiable_budget
        or report.snapshot_digest != result.snapshot_digest
        or result.native_status not in {"OPTIMAL", "FEASIBLE"}
        or result.outcome not in {Outcome.OPTIMAL, Outcome.FEASIBLE, Outcome.TIME_LIMIT}
        or (result.outcome == Outcome.OPTIMAL) != (result.native_status == "OPTIMAL")
        or result.proof != ("optimal_objective" if result.outcome == Outcome.OPTIMAL else "witness")
    ):
        return None

    components = {component.id: component for component in snapshot.components}
    placed_ids = {row.occurrence_id for row in result.placements}
    empty = set(result.empty_obligations)
    missing = {row.id for row in snapshot.obligations} - placed_ids
    if not empty <= missing or result.empty_domain_constraints.keys() != empty:
        return None

    placed: Counter[UUID] = Counter()
    required: Counter[UUID] = Counter()
    unplaced: list[UnplacedOccurrence] = []
    for obligation in sorted(snapshot.obligations, key=lambda row: row.id):
        duration = contact_seconds(obligation) / 60
        if duration.denominator != 1 or duration <= 0 or obligation.component_id not in components:
            return None
        minutes = int(duration)
        required[obligation.component_id] += minutes
        if obligation.id in placed_ids:
            placed[obligation.component_id] += minutes
            continue
        no_candidate = obligation.id in empty
        unplaced.append(
            UnplacedOccurrence(
                occurrence_id=obligation.id,
                component_id=obligation.component_id,
                course_id=components[obligation.component_id].course_id,
                required_minutes=minutes,
                policy_ids=obligation.policy_ids,
                reason="no_eligible_placement" if no_candidate else "not_selected",
                constraint_ids=result.empty_domain_constraints.get(obligation.id, ()),
                explanation_fa=(
                    "در شبکه زمانی و اتاق‌های این اجرا هیچ جایگذاری مجازی یافت نشد."
                    if no_candidate
                    else "این جلسه در جواب ثبت‌شده قرار نگرفت؛ علت یکتا اثبات نشده است."
                ),
            )
        )
    covered = placed.total()
    if (
        required != Counter({row.id: row.required_minutes for row in components.values()})
        or result.objective_values.get("placed_minutes") != covered
        or result.objective_bounds.get("placed_minutes", -1) < covered
        or (
            result.outcome == Outcome.OPTIMAL
            and result.objective_bounds.get("placed_minutes") != covered
        )
    ):
        return None

    by_component: list[RemainingMinutes] = []
    course_required: Counter[UUID] = Counter()
    course_placed: Counter[UUID] = Counter()
    for key, component in sorted(components.items()):
        by_component.append(
            RemainingMinutes(
                record_id=key,
                required_minutes=required[key],
                placed_minutes=placed[key],
                remaining_minutes=required[key] - placed[key],
            )
        )
        course_required[component.course_id] += required[key]
        course_placed[component.course_id] += placed[key]
    return PartialPlan(
        placements=sorted(result.placements, key=lambda row: (row.starts_at, row.occurrence_id)),
        unplaced=unplaced,
        by_component=by_component,
        by_course=[
            RemainingMinutes(
                record_id=key,
                required_minutes=minutes,
                placed_minutes=course_placed[key],
                remaining_minutes=minutes - course_placed[key],
            )
            for key, minutes in sorted(course_required.items())
        ],
        remaining_minutes=required.total() - covered,
        policy_versions={row.id: row.version for row in snapshot.policies},
    )
