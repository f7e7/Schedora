"""Register the academic persistence model for Alembic and repositories."""

from schedora.persistence.models import (
    academic,
    evidence,
    identity,
    policies,
    resources,
    scheduling,
    staff,
    teaching,
)

__all__ = [
    "academic",
    "evidence",
    "identity",
    "policies",
    "resources",
    "scheduling",
    "staff",
    "teaching",
]
