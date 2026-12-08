import hashlib
import json
from datetime import UTC, date
from decimal import Decimal
from typing import Literal, Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, JsonValue, model_validator


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Period(Contract):
    starts_at: AwareDatetime
    ends_at: AwareDatetime

    @model_validator(mode="after")
    def ordered(self) -> Self:
        self.starts_at = self.starts_at.astimezone(UTC)
        self.ends_at = self.ends_at.astimezone(UTC)
        if self.starts_at >= self.ends_at:
            raise ValueError("the interval must be nonempty")
        return self

    def includes(self, other: "Period") -> bool:
        return self.starts_at <= other.starts_at and other.ends_at <= self.ends_at

    def overlaps(self, other: "Period") -> bool:
        return self.starts_at < other.ends_at and other.starts_at < self.ends_at


class InstructorPeriod(Period):
    kind: Literal["preferred", "unavailable"]


class InstructorReplacement(Contract):
    expected_digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    windows: list[InstructorPeriod] = Field(max_length=1000)


class FacilityPeriod(Period):
    kind: Literal["available", "closed"]


class Facility(Contract):
    id: UUID
    campus_id: UUID
    capacity: int
    kind: str | None = None
    capabilities: tuple[str, ...] = ()
    windows: tuple[FacilityPeriod, ...] = ()


class PoolUse(Contract):
    id: UUID
    quantity: int


class WorkloadRule(Contract):
    schema_version: Literal[1]
    max_credits: Decimal = Field(ge=0, allow_inf_nan=False)
    mode: Literal["allocated", "contact_minutes"]
    minutes_per_credit: Decimal | None = Field(default=None, gt=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def valid_conversion(self) -> Self:
        if (self.minutes_per_credit is not None) != (self.mode == "contact_minutes"):
            raise ValueError("contact conversion requires exactly one approved ratio")
        return self


class HardRule(Contract):
    schema_version: Literal[1]
    instructor_unavailability: Literal["hard", "negotiable"] | None = None
    forbidden_space_ids: tuple[UUID, ...] = ()


class TravelRule(Contract):
    from_campus_id: UUID
    to_campus_id: UUID
    minutes: int = Field(strict=True, ge=0, le=1440)


class ResourceRule(Contract):
    schema_version: Literal[1]
    setup_minutes: int = Field(strict=True, ge=0, le=1440)
    travel: tuple[TravelRule, ...]

    @model_validator(mode="after")
    def unique_routes(self) -> Self:
        if len({(route.from_campus_id, route.to_campus_id) for route in self.travel}) != len(
            self.travel
        ):
            raise ValueError("duplicate travel route")
        return self


class Policy(Contract):
    model_config = ConfigDict(extra="ignore")
    id: UUID
    activation_id: UUID
    category: str
    version: int
    starts_on: date
    ends_before: date
    priority: int
    source: str
    scope: dict[str, UUID | None]
    payload: dict[str, JsonValue]


class DatedCredential(Contract):
    id: UUID
    starts_on: date
    ends_on: date | None

    def covers(self, date_: date) -> bool:
        return self.starts_on <= date_ and (self.ends_on is None or date_ <= self.ends_on)


class Instructor(Contract):
    id: UUID
    assignment_id: UUID
    employment: DatedCredential
    qualifications: tuple[DatedCredential, ...]
    credits: Decimal


class ComponentInput(Contract):
    id: UUID
    course_id: UUID
    kind: Literal["theory", "practical", "laboratory", "workshop", "hybrid"]
    campus_id: UUID
    required_minutes: int
    students: tuple[UUID, ...]
    populations: tuple[UUID, ...]
    instructors: tuple[Instructor, ...]
    capabilities: tuple[str, ...]
    resources: tuple[PoolUse, ...]


class DayBoundary(Contract):
    day: date
    starts_at: AwareDatetime


class Obligation(Period):
    id: UUID
    component_id: UUID
    calendar_id: UUID
    academic_date: date
    windows: tuple[Period, ...]
    starts_before: AwareDatetime
    policy_ids: tuple[UUID, ...]
    later_days: tuple[DayBoundary, ...] = ()
    policy_scopes: tuple[tuple[UUID, ...], ...] = ()


class Placement(Period):
    occurrence_id: UUID
    space_id: UUID


class Candidate(Contract):
    placements: list[Placement] = Field(max_length=100000)
    feasible: bool | None = None  # External metadata with no effect on validation.


class LockInput(Contract):
    id: UUID
    revision_id: UUID
    placement: Placement
    lock_time: bool
    lock_room: bool


class LockCommand(Contract):
    revision_id: UUID
    occurrence_id: UUID
    lock_time: bool
    lock_room: bool

    @model_validator(mode="after")
    def locks_fields(self) -> Self:
        if not (self.lock_time or self.lock_room):
            raise ValueError("select at least one field to lock")
        return self


class Snapshot(Contract):
    schema_version: Literal[1] = 1
    university_id: UUID
    semester_id: UUID
    starts_on: date
    ends_on: date
    records: dict[str, list[dict[str, JsonValue]]]
    components: tuple[ComponentInput, ...]
    obligations: tuple[Obligation, ...]
    spaces: tuple[Facility, ...]
    resources: tuple[Facility, ...]
    instructor_windows: dict[UUID, tuple[InstructorPeriod, ...]]
    policies: tuple[Policy, ...]
    locks: tuple[LockInput, ...] = ()
    revisions: tuple[UUID, ...] = ()

    def digest(self) -> str:
        data = json.dumps(
            self.model_dump(mode="json"),
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
        return hashlib.sha256(data).hexdigest()


class Finding(Contract):
    code: str
    occurrence_ids: tuple[UUID, ...] = ()
    source_ids: tuple[UUID, ...] = ()
    details: dict[str, JsonValue] = Field(default_factory=dict)
    explanation_fa: str


class NegotiableFinding(Finding):
    course_id: UUID
    policy_id: UUID


class Validation(Contract):
    validator_version: Literal[1] = 1
    snapshot_digest: str
    valid: bool
    complete: bool
    within_negotiable_budget: bool
    hard_violations: list[Finding]
    omissions: list[Finding]
    negotiable_conflicts: list[NegotiableFinding]
    distinct_courses_in_conflict: list[UUID]
