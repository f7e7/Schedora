import json
from datetime import date
from enum import StrEnum
from typing import Annotated, Self
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StringConstraints,
    model_validator,
)


class Category(StrEnum):
    WORKLOAD = "workload"
    CONSTRAINTS = "constraints"
    NEGOTIABLE = "negotiable_conflicts"
    MERGE = "course_merge"
    RESOURCE = "resource_intervals"
    PUBLICATION = "publication"
    ACADEMIC = "academic_constraints"


class PolicyScope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    faculty_id: UUID | None = None
    department_id: UUID | None = None
    program_id: UUID | None = None
    semester_id: UUID | None = None

    @model_validator(mode="after")
    def one_organizational_scope(self) -> Self:
        if (
            sum(item is not None for item in (self.faculty_id, self.department_id, self.program_id))
            > 1
        ):
            raise ValueError("choose one organizational scope")
        return self


RuleKey = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,63}$")]


class NegotiablePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    budget: Annotated[StrictInt, Field(ge=0, le=5)]
    eligible_constraints: list[RuleKey] = Field(max_length=100)

    @model_validator(mode="after")
    def unique_keys(self) -> Self:
        if len(set(self.eligible_constraints)) != len(self.eligible_constraints):
            raise ValueError("duplicate constraint key")
        if self.budget and not self.eligible_constraints:
            raise ValueError("positive budget requires eligible constraints")
        return self


class MergePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    maximum_source_enrollment: Annotated[StrictInt, Field(ge=0)]
    allow_equivalent_courses: bool
    additional_approver_ids: list[UUID] = Field(max_length=5)

    @model_validator(mode="after")
    def unique_approvers(self) -> Self:
        if len(set(self.additional_approver_ids)) != len(self.additional_approver_ids):
            raise ValueError("duplicate approver")
        return self


class PublicationPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    allow_publication: StrictBool
    allow_amendments: StrictBool
    allow_negotiable_conflicts: StrictBool
    notify_affected_students: StrictBool
    notify_affected_instructors: StrictBool


class PolicyDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    scope: PolicyScope
    category: Category
    starts_on: date
    ends_before: date
    priority: int = Field(strict=True, ge=0, le=10000)
    source: str = Field(min_length=1, max_length=500)
    payload: dict[str, object] = Field(min_length=1, max_length=100)
    approver_id: UUID
    previous_id: UUID | None = None

    @model_validator(mode="after")
    def validate_policy(self) -> Self:
        if self.starts_on >= self.ends_before:
            raise ValueError("effective start must precede exclusive end")
        try:
            encoded = json.dumps(self.payload, ensure_ascii=False, allow_nan=False).encode()
        except (ValueError, RecursionError) as error:
            raise ValueError("invalid policy data") from error
        if len(encoded) > 16000:
            raise ValueError("policy data exceeds 16000 bytes")
        if self.category is Category.NEGOTIABLE:
            NegotiablePayload.model_validate(self.payload)
        if self.category is Category.MERGE:
            MergePayload.model_validate(self.payload)
        if self.category is Category.PUBLICATION:
            if any((self.scope.faculty_id, self.scope.department_id, self.scope.program_id)):
                raise ValueError("publication policy must be university-wide or semester-scoped")
            PublicationPayload.model_validate(self.payload)
        return self


class Action(StrEnum):
    SUBMIT = "submit"
    APPROVE = "approve"
    REJECT = "reject"
    ACTIVATE = "activate"
    EXPIRE = "expire"


class DecisionCommand(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    expected_revision: int = Field(strict=True, ge=1)
    reason: str = Field(min_length=1, max_length=1000)
    replaces_id: UUID | None = None
