from collections import Counter
from typing import Literal, Self
from uuid import UUID

from pydantic import ConfigDict, Field, model_validator

from schedora.academics.schedule_contract import (
    Candidate,
    Contract,
    Placement,
    Snapshot,
    Validation,
)
from schedora.academics.schedule_validator import validate
from schedora.academics.validation import InputError


class Reasoned(Contract):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class RoundRequest(Contract):
    job_id: UUID


class SelectionRequest(Reasoned):
    alternative_id: UUID
    revision_id: UUID
    expected_version: int = Field(strict=True, ge=0)
    reason: str | None = Field(default=None, min_length=1, max_length=1000)


class SubmissionRequest(Contract):
    composite_id: UUID
    revision_id: UUID


class PresidentCommand(Reasoned):
    revision_id: UUID
    action: Literal["approve", "reject", "request_revision"]
    reason: str | None = Field(default=None, min_length=1, max_length=1000)

    @model_validator(mode="after")
    def reason_required(self) -> Self:
        if self.action != "approve" and self.reason is None:
            raise ValueError("reason required")
        return self


class Coverage(Contract):
    missing_departments: list[UUID]
    missing_occurrences: list[UUID]
    duplicate_occurrences: list[UUID]


class Assembly(Contract):
    placements: list[Placement]
    coverage: Coverage
    validation: Validation

    @property
    def eligible(self) -> bool:
        return (
            not any(
                (
                    self.coverage.missing_departments,
                    self.coverage.missing_occurrences,
                    self.coverage.duplicate_occurrences,
                )
            )
            and self.validation.valid
            and self.validation.complete
            and self.validation.within_negotiable_budget
        )


def ownership(snapshot: Snapshot) -> dict[UUID, UUID]:
    records = snapshot.records
    try:
        by_component = {
            str(row["id"]): str(row["section_id"]) for row in records["session_components"]
        }
        by_section = {str(row["id"]): str(row["offering_id"]) for row in records["sections"]}
        by_offering = {
            str(row["id"]): UUID(str(row["department_id"])) for row in records["offerings"]
        }
        mapped = {
            item.id: by_offering[by_section[by_component[str(item.component_id)]]]
            for item in snapshot.obligations
        }
    except (KeyError, ValueError) as error:
        raise InputError(409, "governance_ownership_incomplete") from error
    if not mapped or len(mapped) != len(snapshot.obligations):
        raise InputError(409, "governance_ownership_incomplete")
    return mapped


def assemble(
    snapshot: Snapshot,
    owners: dict[UUID, UUID],
    selections: dict[UUID, list[Placement]],
) -> Assembly:
    placements = [
        placement
        for dept, option in sorted(selections.items())
        for placement in option
        if owners.get(placement.occurrence_id) == dept
    ]
    counts = Counter(placement.occurrence_id for placement in placements)
    return Assembly(
        placements=placements,
        coverage=Coverage(
            missing_departments=sorted(set(owners.values()) - selections.keys()),
            missing_occurrences=sorted(owners.keys() - counts.keys()),
            duplicate_occurrences=sorted(key for key, count in counts.items() if count > 1),
        ),
        validation=validate(snapshot, Candidate(placements=placements)),
    )
