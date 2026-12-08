from decimal import Decimal
from uuid import UUID

from schedora.academics.schedule_contract import Contract, Validation

METRIC_NAMES = (
    "instructor_preferences",
    "student_compactness",
    "student_group_compactness",
    "session_gaps",
    "working_day_balance",
    "instructor_attendance_days",
)


class ScoreMetric(Contract):
    name: str
    raw: int | None
    upper_bound: int | None
    applicable: bool
    normalized: Decimal | None
    weight: int
    direction: str
    exclusion_reason: str | None = None


class MatchScore(Contract):
    overall: Decimal | None
    metrics: list[ScoreMetric]
    configuration_version: str = "equal-soft-weights-v1"
    normalization_method: str = "linear_zero_to_snapshot_bound_v1"
    algorithm_version: str = "schedora-match-score-v1"
    snapshot_id: UUID
    revision_id: UUID
    native_status: str
    solver_version: str | None
    validator_version: int
    snapshot_digest: str
    hard_valid: bool
    complete: bool
    within_negotiable_budget: bool
    unresolved_negotiable_conflicts: int
    acceptable: bool


def calculate(
    values: dict[str, int],
    bounds: dict[str, int],
    snapshot: UUID,
    revision: UUID,
    native_status: str,
    solver_version: str | None,
    validation: Validation,
) -> MatchScore:
    metrics = []
    normalized: list[Decimal] = []
    for metric in METRIC_NAMES:
        raw = values.get(metric)
        upper = bounds.get(metric)
        usable = raw is not None and upper is not None and upper > 0
        score = None
        if usable:
            assert raw is not None and upper is not None
            value = max(Decimal(0), min(Decimal(1), Decimal(raw) / Decimal(upper)))
            score = value if metric == "instructor_preferences" else 1 - value
            normalized.append(score)
        metrics.append(
            ScoreMetric(
                name=metric,
                raw=raw,
                upper_bound=upper,
                applicable=usable,
                normalized=score,
                weight=1,
                direction="max" if metric == "instructor_preferences" else "min",
                exclusion_reason=None
                if usable
                else "missing_metric"
                if raw is None or upper is None
                else "no_applicable_domain",
            )
        )
    return MatchScore(
        overall=100 * sum(normalized, Decimal(0)) / len(normalized) if normalized else None,
        metrics=metrics,
        snapshot_id=snapshot,
        revision_id=revision,
        native_status=native_status,
        solver_version=solver_version,
        validator_version=validation.validator_version,
        snapshot_digest=validation.snapshot_digest,
        hard_valid=validation.valid,
        complete=validation.complete,
        within_negotiable_budget=validation.within_negotiable_budget,
        unresolved_negotiable_conflicts=len(validation.negotiable_conflicts),
        acceptable=validation.valid and validation.complete and validation.within_negotiable_budget,
    )
