from datetime import datetime
from uuid import UUID

from pydantic import JsonValue, TypeAdapter
from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from schedora.academics.publication_models import Amendment, Publication
from schedora.academics.schedule_contract import Placement, Snapshot
from schedora.academics.validation import InputError

PLACEMENTS = TypeAdapter(list[Placement])


def active(session: Session, tenant: UUID, term: UUID) -> Publication | None:
    successor = aliased(Publication)
    return session.scalar(
        select(Publication).where(
            Publication.tenant_id == tenant,
            Publication.semester_id == term,
            ~select(successor.id)
            .where(
                successor.tenant_id == tenant,
                successor.semester_id == term,
                successor.previous_id == Publication.id,
            )
            .exists(),
        )
    )


def amendment_for(session: Session, tenant: UUID, term: UUID, revision: UUID) -> Amendment | None:
    return session.scalar(
        select(Amendment).where(
            Amendment.tenant_id == tenant,
            Amendment.semester_id == term,
            Amendment.revision_id == revision,
        )
    )


def changes(
    before: Snapshot,
    old: list[Placement],
    after: Snapshot,
    new: list[Placement],
    cutoff: datetime,
) -> list[JsonValue]:
    def facts(snapshot: Snapshot, placements: list[Placement]) -> dict[UUID, dict[str, JsonValue]]:
        components = {component.id: component for component in snapshot.components}
        obligations = {obligation.id: obligation for obligation in snapshot.obligations}
        return {
            item.occurrence_id: {
                "placement": item.model_dump(mode="json"),
                "component": components[obligations[item.occurrence_id].component_id].model_dump(
                    mode="json"
                ),
                "calendar_id": str(obligations[item.occurrence_id].calendar_id),
                "academic_date": obligations[item.occurrence_id].academic_date.isoformat(),
            }
            for item in placements
        }

    left = facts(before, old)
    right = facts(after, new)
    started = {item.occurrence_id for item in [*old, *new] if item.starts_at <= cutoff}
    result: list[JsonValue] = []
    for key in sorted(left.keys() | right.keys()):
        if left.get(key) == right.get(key):
            continue
        if key in started:
            raise InputError(409, "publication_elapsed_change")
        # Detailed personal facts are used for comparison only.
        prior = left.get(key)
        proposed = right.get(key)
        result.append(
            {
                "occurrence_id": str(key),
                "before": prior["placement"] if prior else None,
                "after": proposed["placement"] if proposed else None,
                "academic_facts_changed": prior is not None
                and proposed is not None
                and prior["component"] != proposed["component"],
            }
        )
    return result
