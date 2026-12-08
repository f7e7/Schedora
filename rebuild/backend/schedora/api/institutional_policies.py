from collections.abc import Callable
from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import Field

from schedora.academics.institutional_policies import InstitutionalPolicies
from schedora.academics.policy_contract import (
    Action,
    Category,
    DecisionCommand,
    PolicyDraft,
    PolicyScope,
)
from schedora.identity.auth import Principal


class Listing(PolicyScope):
    offset: int = Field(default=0, ge=0, le=10000)
    limit: int = Field(default=25, ge=1, le=100)


class Resolution(PolicyScope):
    category: Category
    on: date


def policy_router(
    policies: InstitutionalPolicies,
    current: Callable[..., Principal],
    write: Callable[..., Principal],
) -> APIRouter:
    router = APIRouter(
        prefix="/universities/{university_id}/policies", tags=["institutional policies"]
    )

    @router.post("", status_code=201)
    def create(
        university_id: UUID, body: PolicyDraft, principal: Annotated[Principal, Depends(write)]
    ) -> dict[str, object]:
        return policies.create(principal, university_id, body)

    @router.get("")
    def list_versions(
        university_id: UUID,
        principal: Annotated[Principal, Depends(current)],
        query: Annotated[Listing, Query()],
    ) -> list[dict[str, object]]:
        scope = PolicyScope.model_validate(query.model_dump(exclude={"offset", "limit"}))
        return policies.list_versions(principal, university_id, scope, query.offset, query.limit)

    @router.get("/resolve")
    def resolve(
        university_id: UUID,
        principal: Annotated[Principal, Depends(current)],
        query: Annotated[Resolution, Query()],
    ) -> dict[str, object]:
        scope = PolicyScope.model_validate(query.model_dump(exclude={"category", "on"}))
        return policies.resolve(principal, university_id, scope, query.category, query.on)

    @router.get("/{policy_id}")
    def detail(
        university_id: UUID, policy_id: UUID, principal: Annotated[Principal, Depends(current)]
    ) -> dict[str, object]:
        return policies.get(principal, university_id, policy_id)

    @router.post("/{policy_id}/decisions/{action}")
    def decide(
        university_id: UUID,
        policy_id: UUID,
        action: Action,
        body: DecisionCommand,
        principal: Annotated[Principal, Depends(write)],
    ) -> dict[str, object]:
        return policies.decide(principal, university_id, policy_id, action, body)

    return router
