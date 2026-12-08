import hashlib
from collections import defaultdict
from collections.abc import Callable
from time import monotonic
from typing import Literal
from uuid import UUID

from ortools.sat.python import cp_model
from pydantic import Field, ValidationError

from schedora.academics.cp_scheduler import ORTOOLS_VERSION, CompileFailure, SemesterModel
from schedora.academics.lexicographic import metrics
from schedora.academics.policy_contract import NegotiablePayload
from schedora.academics.schedule_contract import Contract, Snapshot
from schedora.academics.solver_contract import Outcome, SolveResult

TITLES = {
    "qualification": "صلاحیت و اعتبار استخدام مدرس در تاریخ تدریس",
    "instructor_unavailability": "بازه‌های عدم دسترسی مدرس و سیاست اعمال آن‌ها",
    "workload_limit": "سقف بار تدریس",
    "workload_conversion": "تبدیل دقایق تماس به اعتبار بار تدریس",
    "required_occurrence": "پوشش تمام جلسات و دقایق تماس الزامی",
    "student_collision": "هم‌پوشانی جلسات دانشجو",
    "group_collision": "هم‌پوشانی جلسات گروه دانشجویی",
    "instructor_collision": "هم‌پوشانی جلسات مدرس",
    "room_collision": "هم‌پوشانی رزرو اتاق",
    "room_capacity": "ظرفیت اتاق",
    "room_capability": "نوع و امکانات اتاق",
    "room_campus": "پردیس اتاق",
    "facility_window": "بازه دسترسی اتاق و زمان آماده‌سازی",
    "resource_availability": "پردیس و دسترسی منابع مشترک",
    "pool_capacity": "ظرفیت هم‌زمان منابع مشترک",
    "calendar_window": "بازه مجاز تقویم",
    "calendar_domain": "تاریخ‌ها و شبکه زمانی ثابت تقویم",
    "campus_travel": "زمان جابه‌جایی بین پردیس‌ها",
    "policy_forbidden_room": "ممنوعیت اتاق بر اساس سیاست مصوب",
    "negotiable_budget": "سقف تعداد درس‌های متمایز در تعارض قابل‌مذاکره",
    "lock": "قفل زمان یا اتاق",
}

Classification = Literal[
    "proven_conflicting_evidence",
    "verified_contributing_constraint",
    "inconclusive_hypothesis",
    "missing_or_inconsistent_input",
    "resource_limited_or_interrupted",
]


class Probe(Contract):
    omitted: list[str]
    model_digest: str
    native_status: str


class DiagnosticItem(Contract):
    classification: Classification
    constraint_id: str
    source_ids: list[UUID] = Field(default_factory=list)
    probe_index: int | None = None
    explanation_fa: str


class Diagnosis(Contract):
    version: Literal[1] = 1
    job_id: UUID
    attempt_id: UUID
    snapshot_id: UUID
    snapshot_digest: str
    model_digest: str | None
    engine_version: str
    solver_version: str | None
    original_outcome: Outcome
    original_reason: str
    original_native_status: str | None
    original_proof: str
    model_scope: str
    policy_versions: dict[UUID, int]
    grid_minutes: int
    absolute_budget_maximum: Literal[5] = 5
    policy_budgets: dict[UUID, int]
    status: Literal["proven", "interrupted", "input_error", "not_proven"]
    items: list[DiagnosticItem] = Field(default_factory=list)
    probes: list[Probe] = Field(default_factory=list)
    next_investigation_fa: str


class EvidenceMismatch(ValueError):
    pass


def diagnose(
    snapshot: Snapshot,
    result: SolveResult,
    job_id: UUID,
    attempt_id: UUID,
    snapshot_id: UUID,
    *,
    time_limit: float = 8.0,
    cancelled: Callable[[], bool] = lambda: False,
) -> Diagnosis:
    if result.snapshot_digest != snapshot.digest():
        raise EvidenceMismatch("snapshot_digest")
    report = Diagnosis(
        job_id=job_id,
        attempt_id=attempt_id,
        snapshot_id=snapshot_id,
        snapshot_digest=result.snapshot_digest,
        model_digest=result.model_digest,
        engine_version=result.engine_version,
        solver_version=result.solver_version,
        original_outcome=result.outcome,
        original_reason=result.termination_reason,
        original_native_status=result.native_status,
        original_proof=result.proof,
        model_scope=result.model_scope,
        policy_versions={p.id: p.version for p in snapshot.policies},
        grid_minutes=result.configuration.grid_minutes,
        policy_budgets={},
        status="not_proven",
        next_investigation_fa="وضعیت و شواهد اجرای اصلی را بررسی کنید.",
    )
    deadline = monotonic() + time_limit

    def check() -> None:
        if cancelled() or monotonic() >= deadline:
            raise TimeoutError

    if result.outcome in {Outcome.MISSING_POLICY, Outcome.INVALID_INPUT}:
        try:
            SemesterModel(snapshot, result.configuration, check)._check_input()
        except CompileFailure as error:
            if (error.outcome, error.reason) != (result.outcome, result.termination_reason):
                raise EvidenceMismatch("input_reason") from error
            return input_error(report, error.reason, error.sources)
        except ValidationError:
            if result.termination_reason == "invalid_model_data":
                return input_error(report, result.termination_reason, tuple(report.policy_versions))
        except TimeoutError:
            return interrupted(report)
        return report
    if result.outcome != Outcome.PROVEN_INFEASIBLE:
        return report
    if (
        result.native_status != "INFEASIBLE"
        or result.proof != "infeasible_model"
        or result.engine_version != result.configuration.engine_version
        or result.solver_version != ORTOOLS_VERSION
        or not result.model_digest
    ):
        raise EvidenceMismatch("proof_metadata")

    sources: dict[str, set[UUID]] = defaultdict(set)

    def collect(group: str, keys: tuple[UUID, ...]) -> None:
        sources[group].update(keys)

    def probe(omitted: frozenset[str], *, baseline: bool = False) -> str:
        check()
        built = SemesterModel(snapshot, result.configuration, check)
        built.omit = omitted
        if baseline:
            built.observe = collect
        built.build()
        if result.configuration.optimization is not None:
            # Phase 12 adds metric auxiliaries before solving its feasibility tier.
            if baseline:
                metrics(built)
            built.model.minimize(0)
        digest = hashlib.sha256(str(built.model.proto).encode()).hexdigest()
        if baseline and (
            digest != result.model_digest
            or len(built.choices) != result.candidate_count
            or built.empty != result.empty_obligations
        ):
            raise EvidenceMismatch("model_digest_or_candidates")
        check()
        solver = cp_model.CpSolver()
        solver.parameters.num_search_workers = 1
        solver.parameters.random_seed = result.configuration.random_seed
        solver.parameters.max_time_in_seconds = max(0.000001, deadline - monotonic())
        status = solver.status_name(solver.solve(built.model))
        report.probes.append(
            Probe(omitted=sorted(omitted), model_digest=digest, native_status=status)
        )
        return status

    try:
        baseline_status = probe(frozenset(), baseline=True)
        if baseline_status in {"OPTIMAL", "FEASIBLE", "MODEL_INVALID"}:
            raise EvidenceMismatch("baseline_status")
        if baseline_status != "INFEASIBLE":
            return interrupted(report)
        report.status = "proven"
        report.policy_budgets = {
            policy.id: NegotiablePayload.model_validate(policy.payload).budget
            for policy in snapshot.policies
            if policy.category == "negotiable_conflicts"
        }
        report.next_investigation_fa = (
            "رکوردهای ارجاع‌شده را در نسخه ثابت ورودی بررسی کنید و درستی داده‌ها و مصوبات را بسنجید."
        )
        report.items.append(
            DiagnosticItem(
                classification="proven_conflicting_evidence",
                constraint_id="full_finite_model",
                source_ids=[snapshot_id],
                probe_index=0,
                explanation_fa="حل مجدد مدل ثبت‌شده، ناممکن‌بودن برنامه را اثبات کرد.",
            )
        )
        omitted: frozenset[str] = frozenset()
        proof_index = 0
        # Keeping coverage until last makes independent contradictions easier to isolate.
        groups = sorted(
            sources.keys() - {"calendar_domain", "lock"},
            key=lambda key: (key == "required_occurrence", key),
        )
        for group in groups:
            trial = omitted | {group}
            status = probe(trial)
            index = len(report.probes) - 1
            if status == "INFEASIBLE":
                omitted = trial
                proof_index = index
            elif status in {"OPTIMAL", "FEASIBLE"}:
                report.items.append(
                    DiagnosticItem(
                        classification="verified_contributing_constraint",
                        constraint_id=group,
                        source_ids=sorted(sources[group]),
                        probe_index=index,
                        explanation_fa=(
                            f"{TITLES.get(group, group)}؛ حذف این دسته "
                            "در آزمون ثبت‌شده، مدل تشخیصی را شدنی کرد."
                        ),
                    )
                )
            else:
                report.items.append(
                    DiagnosticItem(
                        classification="inconclusive_hypothesis",
                        constraint_id=group,
                        source_ids=sorted(sources[group]),
                        probe_index=index,
                        explanation_fa=f"{TITLES.get(group, group)}؛ آزمون نتیجه قطعی نداشت.",
                    )
                )
                return interrupted(report)
        report.items.append(
            DiagnosticItem(
                classification="proven_conflicting_evidence",
                constraint_id="remaining_constraint_groups",
                source_ids=sorted(
                    {key for group in sources.keys() - omitted for key in sources[group]}
                ),
                probe_index=proof_index,
                explanation_fa="مدل با دسته‌های باقی‌مانده همچنان ناممکن است.",
            )
        )
        # Look for a second sufficient conflict set without the first set's
        # optional constraint groups. The coverage requirement stays pinned.
        first_specific = frozenset(groups) - omitted - {"required_occurrence"}
        if first_specific and omitted - {"required_occurrence"}:
            status = probe(first_specific)
            index = len(report.probes) - 1
            if status == "INFEASIBLE":
                report.items.append(
                    DiagnosticItem(
                        classification="proven_conflicting_evidence",
                        constraint_id="additional_conflict_set",
                        source_ids=sorted(
                            {
                                key
                                for group in sources.keys() - first_specific
                                for key in sources[group]
                            }
                        ),
                        probe_index=index,
                        explanation_fa="با حذف دسته‌های اختصاصی گروه نخست، مدل ناممکن ماند.",
                    )
                )
            elif status not in {"OPTIMAL", "FEASIBLE"}:
                return interrupted(report)
    except TimeoutError:
        return interrupted(report)
    except (CompileFailure, ValidationError) as error:
        raise EvidenceMismatch("snapshot_replay_failed") from error
    return report


def input_error(report: Diagnosis, reason: str, sources: tuple[UUID, ...]) -> Diagnosis:
    report.status = "input_error"
    report.next_investigation_fa = "ارجاع‌های ورودی و سیاست‌های معتبر در تاریخ جلسه را بررسی کنید."
    report.items.append(
        DiagnosticItem(
            classification="missing_or_inconsistent_input",
            constraint_id=reason,
            source_ids=list(sources) or [report.snapshot_id],
            explanation_fa="بازبینی ورودی ثابت، داده یا سیاست لازم را ناقص یا ناسازگار تشخیص داد.",
        )
    )
    return report


def interrupted(report: Diagnosis) -> Diagnosis:
    report.status = "interrupted"
    report.items.append(
        DiagnosticItem(
            classification="resource_limited_or_interrupted",
            constraint_id="diagnostic_limit",
            explanation_fa="تشخیص متوقف شد و مرحله‌های باقی‌مانده بررسی نشده‌اند.",
        )
    )
    return report
