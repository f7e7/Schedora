from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import Field

from schedora.academics.schedule_contract import Contract, Placement, Validation

ENGINE_VERSION = "schedora-cp-sat-feasibility-v1"
OPTIMIZATION_ENGINE_VERSION = "schedora-cp-sat-lexicographic-v1"


class Outcome(StrEnum):
    FEASIBLE = "FEASIBLE"
    OPTIMAL = "OPTIMAL"
    PROVEN_INFEASIBLE = "PROVEN_INFEASIBLE"
    INCONCLUSIVE = "INCONCLUSIVE"
    TIME_LIMIT = "TIME_LIMIT"
    CANCELLED = "CANCELLED"
    WORKER_FAILURE = "WORKER_FAILURE"
    INVALID_INPUT = "INVALID_INPUT"
    MISSING_POLICY = "MISSING_POLICY"


class OptimizationConfig(Contract):
    alternatives: int = Field(default=3, strict=True, ge=2, le=10)
    minimum_difference: int = Field(default=1, strict=True, ge=1, le=100000)
    difference_version: Literal[1] = 1


class SolverConfig(Contract):
    time_limit_seconds: float = Field(default=30, gt=0, le=300, allow_inf_nan=False)
    grid_minutes: int = Field(default=5, strict=True, ge=1, le=120)
    max_candidates: int = Field(default=10000, strict=True, ge=1, le=50000)
    max_attempts: int = Field(default=2, strict=True, ge=1, le=3)
    random_seed: int = Field(default=0, strict=True, ge=0, le=2147483647)
    optimization: OptimizationConfig | None = None

    @property
    def engine_version(self) -> str:
        return OPTIMIZATION_ENGINE_VERSION if self.optimization is not None else ENGINE_VERSION


class SolveRequest(Contract):
    snapshot_id: UUID
    configuration: SolverConfig = Field(default_factory=SolverConfig)


class TierEvidence(Contract):
    name: str
    direction: Literal["min", "max"]
    value: int | None
    bound: int | None
    proven: bool
    native_status: str
    model_digest: str


class Alternative(Contract):
    placements: list[Placement]
    validation: Validation
    objective_values: dict[str, int]
    native_status: str
    model_digest: str


class SolveResult(Contract):
    outcome: Outcome
    termination_reason: str
    native_status: str | None = None
    engine_version: str = ENGINE_VERSION
    solver_version: str | None = None
    snapshot_digest: str
    model_digest: str | None = None
    model_scope: Literal["frozen_recurrence_and_configured_time_grid"] = (
        "frozen_recurrence_and_configured_time_grid"
    )
    configuration: SolverConfig
    objective_values: dict[str, int] = Field(default_factory=dict)
    objective_bounds: dict[str, int] = Field(default_factory=dict)
    proof: Literal["none", "witness", "infeasible_model", "optimal_objective"] = "none"
    candidate_count: int = 0
    empty_obligations: list[UUID] = Field(default_factory=list)
    placements: list[Placement] = Field(default_factory=list)
    validation: Validation | None = None
    solve_seconds: float | None = None
    tiers: list[TierEvidence] = Field(default_factory=list)
    alternatives: list[Alternative] = Field(default_factory=list)
    alternative_shortfall: str | None = None
    metric_bounds: dict[str, int] = Field(default_factory=dict)
