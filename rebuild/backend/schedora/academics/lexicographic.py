import hashlib
import math
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from time import monotonic
from typing import Literal
from uuid import UUID

from ortools.sat.python import cp_model

from schedora.academics.cp_scheduler import Choice, SemesterModel, micros
from schedora.academics.schedule_contract import Candidate
from schedora.academics.schedule_validator import validate
from schedora.academics.solver_contract import Alternative, Outcome, SolveResult, TierEvidence


@dataclass(frozen=True)
class Metric:
    name: str
    direction: Literal["min", "max"]
    expression: cp_model.LinearExpr | int
    normalization_max: int


def overlap(choice: Choice, kind: str, built: SemesterModel) -> int:
    left, right = choice.visit.placement.starts_at, choice.visit.placement.ends_at
    total = 0
    for teacher in choice.visit.component.instructors:
        covered = left
        windows = sorted(
            built.snapshot.instructor_windows.get(teacher.id, ()), key=lambda w: w.starts_at
        )
        for window in windows:
            if window.kind != kind:
                continue
            start, end = max(covered, window.starts_at), min(right, window.ends_at)
            if start < end:
                total += micros(end) - micros(start)
                covered = end
    return total


def linear(values: list[tuple[int, cp_model.IntVar]]) -> cp_model.LinearExpr | int:
    return (
        cp_model.LinearExpr.weighted_sum(
            [flag for _, flag in values], [value for value, _ in values]
        )
        if values
        else 0
    )


def segments(choice: Choice) -> list[tuple[date, int, int]]:
    placement, obligation = choice.visit.placement, choice.visit.obligation
    points = [(obligation.academic_date, placement.starts_at)] + [
        (day.day, day.starts_at)
        for day in obligation.later_days
        if placement.starts_at < day.starts_at < placement.ends_at
    ]
    ends = [point for _, point in points[1:]] + [placement.ends_at]
    return [
        (day, micros(start), micros(end)) for (day, start), end in zip(points, ends, strict=True)
    ]


def metrics(built: SemesterModel) -> list[Metric]:
    model = built.model
    severity, preferences = [], []
    preferences_max: dict[UUID, int] = defaultdict(int)
    # A track is one attendee on a local academic day, including overnight portions.
    tracks: dict[tuple[str, UUID, date], list[tuple[int, int, cp_model.IntVar]]] = defaultdict(list)
    loads: dict[tuple[UUID, date], list[tuple[int, cp_model.IntVar]]] = defaultdict(list)
    for choice in built.choices:
        built.check()
        component = choice.visit.component
        preference = overlap(choice, "preferred", built)
        preferences.append((preference, choice.selected))
        preferences_max[choice.visit.id] = max(preferences_max[choice.visit.id], preference)
        if choice.negotiable:
            severity.append((overlap(choice, "unavailable", built), choice.selected))
        for day, left, right in segments(choice):
            loads[component.campus_id, day].append((right - left, choice.selected))
            for kind, members in (
                ("student", component.students),
                ("group", component.populations),
                ("instructor", tuple(i.id for i in component.instructors)),
            ):
                for member in members:
                    tracks[kind, member, day].append((left, right, choice.selected))

    daily: dict[tuple[str, UUID], list[tuple[cp_model.IntVar, int]]] = defaultdict(list)
    gaps: list[cp_model.LinearExpr] = []
    attendance: list[cp_model.IntVar] = []
    gap_bound = 0
    for (kind, member, _), selections in sorted(tracks.items()):
        built.check()
        base = min(start for start, _, _ in selections)
        horizon = max(end for _, end, _ in selections) - base
        first = model.new_int_var(0, horizon, "day_first")
        last = model.new_int_var(0, horizon, "day_last")
        active = model.new_bool_var("day_active")
        span = model.new_int_var(0, horizon, "day_span")
        model.add_min_equality(
            first, [horizon - (horizon - (start - base)) * flag for start, _, flag in selections]
        )
        model.add_max_equality(last, [(end - base) * flag for _, end, flag in selections])
        model.add_max_equality(active, [flag for _, _, flag in selections])
        model.add(span == last - first).only_enforce_if(active)
        model.add(span == 0).only_enforce_if(~active)
        gaps.append(span - linear([(end - start, flag) for start, end, flag in selections]))
        gap_bound += horizon
        if kind == "instructor":
            attendance.append(active)
        else:
            daily[kind, member].append((span, horizon))

    compact: dict[str, list[cp_model.IntVar]] = defaultdict(list)
    compact_bounds: dict[str, int] = defaultdict(int)
    for (kind, _), entries in sorted(daily.items()):
        built.check()
        upper = max(bound for _, bound in entries)
        maximum = model.new_int_var(0, upper, "attendee_max_day_span")
        model.add_max_equality(maximum, [span for span, _ in entries])
        compact[kind].append(maximum)
        compact_bounds[kind] += upper

    balances, balance_bound = balances_by_campus(built, loads)
    return [
        Metric("distinct_conflicted_courses", "min", sum(built.course_flags), 5),
        Metric("conflict_severity", "min", linear(severity), sum(value for value, _ in severity)),
        Metric("instructor_preferences", "max", linear(preferences), sum(preferences_max.values())),
        Metric("student_compactness", "min", sum(compact["student"]), compact_bounds["student"]),
        Metric("student_group_compactness", "min", sum(compact["group"]), compact_bounds["group"]),
        Metric("session_gaps", "min", sum(gaps), gap_bound),
        Metric("working_day_balance", "min", sum(balances), balance_bound),
        Metric("instructor_attendance_days", "min", sum(attendance), len(attendance)),
    ]


def balances_by_campus(
    built: SemesterModel,
    loads: dict[tuple[UUID, date], list[tuple[int, cp_model.IntVar]]],
) -> tuple[list[cp_model.LinearExpr], int]:
    model = built.model
    for key in working_days(built):
        loads.setdefault(key, [])
    by_campus: dict[UUID, list[tuple[cp_model.LinearExpr | int, int]]] = defaultdict(list)
    for (campus, _), values in sorted(loads.items()):
        built.check()
        by_campus[campus].append((linear(values), sum(value for value, _ in values)))
    balances = []
    bound = 0
    for days in by_campus.values():
        if len(days) < 2:
            continue
        maximum = max(upper for _, upper in days)
        low = model.new_int_var(0, maximum, "campus_min_daily_load")
        high = model.new_int_var(0, maximum, "campus_max_daily_load")
        model.add_min_equality(low, [value for value, _ in days])
        model.add_max_equality(high, [value for value, _ in days])
        balances.append(high - low)
        bound += maximum
    return balances, bound


def working_days(built: SemesterModel) -> set[tuple[UUID, date]]:
    source = built.snapshot.records
    calendars = {
        str(row["id"]): UUID(str(row["campus_id"])) for row in source.get("academic_calendars", ())
    }
    weekdays: dict[str, set[int]] = defaultdict(set)
    for row in source.get("calendar_working_days", ()):
        weekdays[str(row["calendar_id"])].add(int(str(row["weekday"])))
    eligible: set[tuple[str, date]] = set()
    for week in source.get("academic_weeks", ()):
        if not week["is_teaching"]:
            continue
        key = str(week["calendar_id"])
        start = date.fromisoformat(str(week["starts_on"]))
        end = date.fromisoformat(str(week["ends_on"]))
        for offset in range((end - start).days + 1):
            built.check()
            day = start + timedelta(days=offset)
            if day.isoweekday() in weekdays[key]:
                eligible.add((key, day))
    for row in source.get("calendar_days", ()):
        item = str(row["calendar_id"]), date.fromisoformat(str(row["academic_date"]))
        if row["kind"] in {"instruction", "makeup"}:
            eligible.add(item)
        elif row["kind"] in {"holiday", "closure"}:
            eligible.discard(item)
    return {(calendars[key], day) for key, day in eligible if key in calendars}


def solve_model(
    built: SemesterModel, deadline: float
) -> tuple[cp_model.CpSolver, cp_model.CpSolverStatus]:
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = built.config.random_seed
    solver.parameters.max_time_in_seconds = max(0.000001, deadline - monotonic())
    return solver, solver.solve(built.model)


def digest_model(built: SemesterModel) -> str:
    return hashlib.sha256(str(built.model.proto).encode()).hexdigest()


def read_alternative(
    built: SemesterModel,
    solver: cp_model.CpSolver,
    status: str,
    digest: str,
    tiers: list[Metric],
) -> Alternative | None:
    placements = [
        option.visit.placement for option in built.choices if solver.boolean_value(option.selected)
    ]
    report = validate(built.snapshot, Candidate(placements=placements))
    if not (report.valid and report.complete and report.within_negotiable_budget):
        return None
    return Alternative(
        placements=placements,
        validation=report,
        native_status=status,
        model_digest=digest,
        objective_values={tier.name: solver.value(tier.expression) for tier in tiers},
    )


def optimize(
    built: SemesterModel, evidence: SolveResult, deadline: float, cancelled: Callable[[], bool]
) -> SolveResult:
    config = built.config.optimization
    assert config is not None
    evidence.engine_version = built.config.engine_version
    tiers = metrics(built)
    evidence.metric_bounds = {m.name: m.normalization_max for m in tiers}
    incumbent = None
    for tier in [Metric("hard_constraints", "min", 0, 0), *tiers]:
        if cancelled() or monotonic() >= deadline:
            return interrupt(evidence, incumbent, cancelled(), "wall_time_limit")
        if tier.direction == "min":
            built.model.minimize(tier.expression)
        else:
            built.model.maximize(tier.expression)
        digest = digest_model(built)
        solver, status = solve_model(built, deadline)
        evidence.solve_seconds = (evidence.solve_seconds or 0) + solver.wall_time
        native = solver.status_name(status)
        evidence.native_status = native
        if cancelled():
            return interrupt(evidence, None, True, "cancellation_requested")
        has_result = status in (cp_model.OPTIMAL, cp_model.FEASIBLE)
        value = solver.value(tier.expression) if has_result else None
        proven = status == cp_model.OPTIMAL or (tier.name == "hard_constraints" and has_result)
        bound = value if proven else None
        if not proven and has_result:
            native_bound = solver.best_objective_bound
            bound = math.floor(native_bound) if tier.direction == "min" else math.ceil(native_bound)
        evidence.tiers.append(
            TierEvidence(
                name=tier.name,
                direction=tier.direction,
                value=value,
                bound=bound,
                proven=proven,
                native_status=native,
                model_digest=digest,
            )
        )
        if has_result:
            incumbent = read_alternative(built, solver, native, digest, tiers)
            if incumbent is None:
                evidence.outcome, evidence.termination_reason = (
                    Outcome.INVALID_INPUT,
                    "independent_validation_rejected",
                )
                return evidence
        if not proven:
            if status == cp_model.INFEASIBLE and tier.name == "hard_constraints":
                evidence.outcome, evidence.termination_reason = (
                    Outcome.PROVEN_INFEASIBLE,
                    "model_infeasible",
                )
                evidence.proof, evidence.model_digest = "infeasible_model", digest
                evidence.alternative_shortfall = "infeasible"
                return evidence
            if status in (cp_model.MODEL_INVALID, cp_model.INFEASIBLE):
                evidence.outcome, evidence.termination_reason = (
                    Outcome.INVALID_INPUT,
                    "objective_model_inconsistent",
                )
                return evidence
            reason = "wall_time_limit" if monotonic() >= deadline else "tier_unproven"
            return interrupt(evidence, incumbent, False, reason)
        assert value is not None
        built.model.add(tier.expression == value)
    assert incumbent is not None
    preserve(evidence, incumbent)
    evidence.outcome = Outcome.OPTIMAL
    evidence.proof, evidence.termination_reason = (
        "optimal_objective",
        "lexicographic_optimum_proven",
    )
    built.model.minimize(0)
    while len(evidence.alternatives) < config.alternatives:
        if cancelled():
            return interrupt(evidence, None, True, "cancellation_requested")
        if monotonic() >= deadline:
            evidence.alternative_shortfall = "wall_time_limit"
            break
        previous = {p.occurrence_id: p for p in evidence.alternatives[-1].placements}
        unchanged = [
            choice.selected
            for choice in built.choices
            if choice.visit.placement == previous[choice.visit.id]
        ]
        built.model.add(sum(unchanged) <= len(previous) - config.minimum_difference)
        digest = digest_model(built)
        solver, status = solve_model(built, deadline)
        evidence.solve_seconds = (evidence.solve_seconds or 0) + solver.wall_time
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            evidence.alternative_shortfall = (
                "equal_quality_domain_exhausted"
                if status == cp_model.INFEASIBLE
                else "wall_time_limit"
                if monotonic() >= deadline
                else "alternative_search_unproven"
            )
            break
        alternative = read_alternative(built, solver, solver.status_name(status), digest, tiers)
        if alternative is None:
            evidence.alternative_shortfall = "independent_validation_rejected"
            break
        evidence.alternatives.append(alternative)
    return evidence


def preserve(evidence: SolveResult, incumbent: Alternative) -> None:
    evidence.alternatives = [incumbent]
    evidence.placements, evidence.validation = incumbent.placements, incumbent.validation
    evidence.model_digest = incumbent.model_digest
    evidence.objective_values = incumbent.objective_values
    evidence.objective_bounds = {
        tier.name: tier.bound for tier in evidence.tiers if tier.bound is not None
    }


def interrupt(
    evidence: SolveResult, incumbent: Alternative | None, cancelled: bool, reason: str
) -> SolveResult:
    if cancelled:
        evidence.alternatives, evidence.placements, evidence.validation = [], [], None
        evidence.proof = "none"
        evidence.outcome, evidence.termination_reason = Outcome.CANCELLED, "cancellation_requested"
        return evidence
    evidence.outcome = Outcome.TIME_LIMIT if reason == "wall_time_limit" else Outcome.INCONCLUSIVE
    evidence.termination_reason, evidence.alternative_shortfall = (
        reason,
        "objective_proof_incomplete",
    )
    if incumbent is not None:
        preserve(evidence, incumbent)
        evidence.proof = "witness"
    return evidence
