import hashlib
from collections import defaultdict
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from importlib.metadata import version
from time import monotonic
from uuid import UUID

from ortools.sat.python import cp_model
from pydantic import BaseModel, ValidationError

from schedora.academics.policy_contract import NegotiablePayload
from schedora.academics.schedule_contract import (
    Candidate,
    ComponentInput,
    Facility,
    Finding,
    HardRule,
    LockInput,
    NegotiableFinding,
    Obligation,
    Placement,
    Policy,
    ResourceRule,
    Snapshot,
    WorkloadRule,
)
from schedora.academics.schedule_validator import (
    Visit,
    available,
    contact_seconds,
    instructor_checks,
    room_checks,
    validate,
    workload_checks,
)
from schedora.academics.solver_contract import Outcome, SolverConfig, SolveResult

DAY = timedelta(days=1)
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
ORTOOLS_VERSION = version("ortools")
POLICY_TYPES: dict[str, type[BaseModel]] = {
    "constraints": HardRule,
    "academic_constraints": HardRule,
    "workload": WorkloadRule,
    "resource_intervals": ResourceRule,
    "negotiable_conflicts": NegotiablePayload,
}


class CompileFailure(Exception):
    def __init__(self, outcome: Outcome, reason: str) -> None:
        super().__init__(reason)
        self.outcome, self.reason = outcome, reason


def micros(instant: datetime) -> int:
    delta = instant - EPOCH
    return ((delta.days * 86400 + delta.seconds) * 1000000) + delta.microseconds


def candidate_starts(
    obligation: Obligation,
    lock: LockInput | None,
    step: timedelta,
    check: Callable[[], None],
) -> Iterator[datetime]:
    if lock is not None and lock.lock_time:
        yield lock.placement.starts_at
        return
    duration = obligation.ends_at - obligation.starts_at
    yield obligation.starts_at
    for window in obligation.windows:
        point = window.starts_at
        while point < obligation.starts_before and point + duration <= window.ends_at:
            check()
            if point != obligation.starts_at:
                yield point
            point += step


@dataclass(frozen=True)
class Choice:
    visit: Visit
    selected: cp_model.IntVar
    negotiable: bool = False


@dataclass(frozen=True)
class TimeChoice:
    visit: Visit
    selected: cp_model.IntVar

    @property
    def starts_at(self) -> datetime:
        return self.visit.placement.starts_at

    @property
    def ends_at(self) -> datetime:
        return self.visit.placement.ends_at


class SemesterModel:
    def __init__(self, snapshot: Snapshot, config: SolverConfig, check: Callable[[], None]) -> None:
        self.snapshot, self.config, self.check = snapshot, config, check
        self.model = cp_model.CpModel()
        self.components = {row.id: row for row in snapshot.components}
        self.policies = {row.id: row for row in snapshot.policies}
        self.pools = {row.id: row for row in snapshot.resources}
        self.locks = {row.placement.occurrence_id: row for row in snapshot.locks}
        self.choices: list[Choice] = []
        self.empty: list[UUID] = []
        self.rooms: dict[UUID, list[cp_model.IntervalVar]] = defaultdict(list)
        self.pool_reservations: dict[UUID, list[cp_model.IntervalVar]] = defaultdict(list)
        self.demands: dict[UUID, list[int]] = defaultdict(list)
        self.negotiable: dict[UUID, dict[UUID, list[cp_model.IntVar]]] = defaultdict(
            lambda: defaultdict(list)
        )
        self.course_conflicts: dict[UUID, list[cp_model.IntVar]] = defaultdict(list)
        self.course_flags: list[cp_model.IntVar] = []

    def build(self) -> None:
        self._check_input()
        hard: list[Finding] = []
        workload_checks(self.snapshot, self.components, self.policies, hard)
        if hard:
            self.model.add_bool_or([])
        events: dict[UUID, list[TimeChoice]] = {}
        tracks: dict[tuple[str, UUID], list[UUID]] = defaultdict(list)
        tested = 0
        rooms = sorted(self.snapshot.spaces, key=lambda item: item.id)
        for obligation in sorted(self.snapshot.obligations, key=lambda item: item.id):
            component = self.components[obligation.component_id]
            policies = tuple(self.policies[key] for key in obligation.policy_ids)
            buffers = tuple(
                (policy, ResourceRule.model_validate(policy.payload))
                for policy in policies
                if policy.category == "resource_intervals"
            )
            lock = self.locks.get(obligation.id)
            groups: dict[datetime, list[Choice]] = defaultdict(list)
            for point in sorted(
                set(
                    candidate_starts(
                        obligation,
                        lock,
                        timedelta(minutes=self.config.grid_minutes),
                        self.check,
                    )
                )
            ):
                for room in rooms:
                    self.check()
                    tested += 1
                    if tested > self.config.max_candidates:
                        raise CompileFailure(Outcome.INCONCLUSIVE, "candidate_limit")
                    visit = self._eligible(
                        obligation, component, room, point, lock, policies, buffers
                    )
                    if visit is not None:
                        groups[point].append(visit)
            options = [choice.selected for group in groups.values() for choice in group]
            self.model.add_exactly_one(options)
            if not options:
                self.empty.append(obligation.id)
            events[obligation.id] = []
            for group in groups.values():
                present = self.model.new_bool_var("time")
                self.model.add(sum(choice.selected for choice in group) == present)
                events[obligation.id].append(TimeChoice(group[0].visit, present))
            for kind, members in (
                ("instructor", tuple(i.id for i in component.instructors)),
                ("student", component.students),
                ("group", component.populations),
            ):
                for member in members:
                    tracks[kind, member].append(obligation.id)
        for intervals in self.rooms.values():
            self.model.add_no_overlap(intervals)
        for key, intervals in self.pool_reservations.items():
            self.model.add_cumulative(intervals, self.demands[key], self.pools[key].capacity)
        for track in sorted({tuple(keys) for keys in tracks.values() if len(keys) > 1}):
            self._track([choice for key in track for choice in events[key]])
        self._budgets()

    def _check_input(self) -> None:
        ids = {row.id for row in self.snapshot.obligations}
        if (
            not ids
            or len(ids) != len(self.snapshot.obligations)
            or len(self.components) != len(self.snapshot.components)
            or len(self.locks) != len(self.snapshot.locks)
            or not self.locks.keys() <= ids
        ):
            raise CompileFailure(Outcome.INVALID_INPUT, "invalid_snapshot_coverage")
        minutes: dict[UUID, int] = defaultdict(int)
        for policy in self.policies.values():
            if policy.category in POLICY_TYPES:
                POLICY_TYPES[policy.category].model_validate(policy.payload)
        for obligation in self.snapshot.obligations:
            self.check()
            seconds = contact_seconds(obligation)
            if (
                obligation.component_id not in self.components
                or seconds % 60
                or not obligation.windows
                or not self.snapshot.starts_on <= obligation.academic_date <= self.snapshot.ends_on
            ):
                raise CompileFailure(Outcome.INVALID_INPUT, "invalid_occurrence")
            if any(
                not set(scope) <= set(obligation.policy_ids) for scope in obligation.policy_scopes
            ):
                raise CompileFailure(Outcome.INVALID_INPUT, "invalid_policy_scope")
            minutes[obligation.component_id] += int(seconds / 60)
            for key in obligation.policy_ids:
                selected = self.policies.get(key)
                if (
                    selected is None
                    or not selected.starts_on <= obligation.academic_date < selected.ends_before
                ):
                    raise CompileFailure(
                        Outcome.MISSING_POLICY, "policy_missing_or_outside_effective_dates"
                    )
            categories = {self.policies[key].category for key in obligation.policy_ids}
            if not {"workload", "resource_intervals"} <= categories:
                raise CompileFailure(Outcome.MISSING_POLICY, "required_policy_missing")
            component = self.components[obligation.component_id]
            if any(
                window.kind == "unavailable"
                and any(window.overlaps(period) for period in obligation.windows)
                for teacher in component.instructors
                for window in self.snapshot.instructor_windows.get(teacher.id, ())
            ):
                scopes = obligation.policy_scopes or (obligation.policy_ids,)
                if not all(
                    any(
                        self.policies[key].category in {"constraints", "academic_constraints"}
                        and HardRule.model_validate(
                            self.policies[key].payload
                        ).instructor_unavailability
                        for key in scope
                    )
                    for scope in scopes
                ):
                    raise CompileFailure(Outcome.MISSING_POLICY, "unavailability_policy_missing")
        for component in self.snapshot.components:
            if (
                not component.instructors
                or minutes[component.id] != component.required_minutes
                or component.required_minutes < 1
                or any(req.id not in self.pools or req.quantity < 1 for req in component.resources)
            ):
                raise CompileFailure(Outcome.INVALID_INPUT, "invalid_component_obligation")

    def _eligible(
        self,
        obligation: Obligation,
        component: ComponentInput,
        room: Facility,
        point: datetime,
        lock: LockInput | None,
        policies: tuple[Policy, ...],
        buffers: tuple[tuple[Policy, ResourceRule], ...],
    ) -> Choice | None:
        end = point + (obligation.ends_at - obligation.starts_at)
        if point >= obligation.starts_before or (
            lock is not None
            and (
                (lock.lock_room and room.id != lock.placement.space_id)
                or (lock.lock_time and end != lock.placement.ends_at)
            )
        ):
            return None
        placement = Placement(
            occurrence_id=obligation.id, space_id=room.id, starts_at=point, ends_at=end
        )
        if not any(window.includes(placement) for window in obligation.windows):
            return None
        visit = Visit(placement, obligation, component, policies, buffers)
        hard: list[Finding] = []
        negotiated: list[NegotiableFinding] = []
        room_checks(visit, {room.id: room}, hard)
        instructor_checks(visit, self.snapshot, hard, negotiated, {})
        reservation = visit.reservation()
        if hard or any(
            self.pools[req.id].campus_id != component.campus_id
            or not available(self.pools[req.id], reservation)
            for req in component.resources
        ):
            return None
        flag = self.model.new_bool_var("placement")
        choice = Choice(visit, flag, bool(negotiated))
        self.choices.append(choice)
        interval = self._interval(reservation.starts_at, reservation.ends_at, flag)
        self.rooms[room.id].append(interval)
        for req in component.resources:
            self.pool_reservations[req.id].append(interval)
            self.demands[req.id].append(req.quantity)
        if negotiated:
            self.course_conflicts[component.course_id].append(flag)
            for policy_id in sorted({finding.policy_id for finding in negotiated}):
                self.negotiable[policy_id][component.course_id].append(flag)
        return choice

    def _interval(
        self, start: datetime, end: datetime, flag: cp_model.IntVar
    ) -> cp_model.IntervalVar:
        return self.model.new_optional_fixed_size_interval_var(
            micros(start), micros(end) - micros(start), flag, "reservation"
        )

    def _track(self, choices: list[TimeChoice]) -> None:
        self.check()
        self.model.add_no_overlap(
            [self._interval(item.starts_at, item.ends_at, item.selected) for item in choices]
        )
        if len({item.visit.component.campus_id for item in choices}) <= 1:
            return
        ordered = sorted(choices, key=lambda item: item.starts_at)
        for index, first in enumerate(ordered):
            for end in range(index + 1, len(ordered)):
                self.check()
                second = ordered[end]
                gap = second.starts_at - first.ends_at
                if gap >= DAY:
                    break
                origin = first.visit.component.campus_id
                destination = second.visit.component.campus_id
                if gap < timedelta(0) or origin == destination or first.visit.id == second.visit.id:
                    continue
                required = [
                    route.minutes
                    for _, rule in (*first.visit.buffers, *second.visit.buffers)
                    for route in rule.travel
                    if (route.from_campus_id, route.to_campus_id) == (origin, destination)
                ]
                if required and gap >= timedelta(minutes=max(required)):
                    continue
                between = []
                for item in ordered[index + 1 : end]:
                    self.check()
                    if (
                        item.visit.id not in {first.visit.id, second.visit.id}
                        and first.ends_at <= item.starts_at
                        and item.ends_at <= second.starts_at
                    ):
                        between.append(item.selected)
                self.model.add_bool_or([~first.selected, ~second.selected, *between])

    def _budgets(self) -> None:
        def limit(
            by_course: dict[UUID, list[cp_model.IntVar]], maximum: int
        ) -> list[cp_model.IntVar]:
            flags = []
            for choices in by_course.values():
                self.check()
                used = self.model.new_bool_var("course_in_conflict")
                self.model.add_max_equality(used, choices)
                flags.append(used)
            self.model.add(sum(flags) <= maximum)
            return flags

        self.course_flags = limit(self.course_conflicts, 5)
        for policy, courses in self.negotiable.items():
            limit(courses, NegotiablePayload.model_validate(self.policies[policy].payload).budget)


def solve(
    snapshot: Snapshot,
    configuration: SolverConfig,
    cancelled: Callable[[], bool] = lambda: False,
) -> SolveResult:
    start = monotonic()
    deadline = start + configuration.time_limit_seconds
    evidence = SolveResult(
        outcome=Outcome.INCONCLUSIVE,
        termination_reason="not_started",
        snapshot_digest=snapshot.digest(),
        solver_version=ORTOOLS_VERSION,
        configuration=configuration,
        engine_version=configuration.engine_version,
    )

    def check() -> None:
        if cancelled():
            raise CompileFailure(Outcome.CANCELLED, "cancellation_requested")
        if monotonic() >= deadline:
            raise CompileFailure(Outcome.TIME_LIMIT, "wall_time_limit")

    try:
        check()
        built = SemesterModel(snapshot, configuration, check)
        built.build()
        evidence.model_digest = hashlib.sha256(str(built.model.proto).encode()).hexdigest()
        evidence.candidate_count = len(built.choices)
        evidence.empty_obligations = built.empty
        check()
        if configuration.optimization is not None:
            from schedora.academics.lexicographic import optimize

            return optimize(built, evidence, deadline, cancelled)
        solver = cp_model.CpSolver()
        solver.parameters.num_search_workers = 1
        solver.parameters.random_seed = configuration.random_seed
        available_seconds = max(0.000001, deadline - monotonic())
        solver.parameters.max_time_in_seconds = available_seconds
        status = solver.solve(built.model)
    except CompileFailure as error:
        evidence.outcome, evidence.termination_reason = error.outcome, error.reason
        if configuration.optimization is not None:
            evidence.alternative_shortfall = error.reason
        return evidence
    except (ValidationError, KeyError, ValueError, OverflowError):
        evidence.outcome, evidence.termination_reason = Outcome.INVALID_INPUT, "invalid_model_data"
        return evidence

    evidence.native_status = solver.status_name(status)
    evidence.solve_seconds = solver.wall_time
    limit_reached = monotonic() >= deadline or solver.wall_time >= available_seconds * 0.98
    if cancelled():
        evidence.outcome, evidence.termination_reason = Outcome.CANCELLED, "cancellation_requested"
    elif status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        placements = [
            option.visit.placement
            for option in built.choices
            if solver.boolean_value(option.selected)
        ]
        validation = validate(snapshot, Candidate(placements=placements))
        evidence.validation = validation
        if validation.valid and validation.complete and validation.within_negotiable_budget:
            evidence.placements = placements
            evidence.proof = "witness"
            evidence.outcome = (
                Outcome.TIME_LIMIT
                if status == cp_model.FEASIBLE and limit_reached
                else Outcome.FEASIBLE
            )
            evidence.termination_reason = (
                "wall_time_limit" if evidence.outcome == Outcome.TIME_LIMIT else "validated_witness"
            )
        else:
            evidence.outcome, evidence.termination_reason = (
                Outcome.INVALID_INPUT,
                "independent_validation_rejected",
            )
    elif status == cp_model.INFEASIBLE:
        evidence.outcome, evidence.termination_reason = (
            Outcome.PROVEN_INFEASIBLE,
            "model_infeasible",
        )
        evidence.proof = "infeasible_model"
    elif status == cp_model.MODEL_INVALID:
        evidence.outcome, evidence.termination_reason = (
            Outcome.INVALID_INPUT,
            "native_model_invalid",
        )
    elif limit_reached:
        evidence.outcome, evidence.termination_reason = Outcome.TIME_LIMIT, "wall_time_limit"
    else:
        evidence.termination_reason = "unknown_native_status"
    return evidence
