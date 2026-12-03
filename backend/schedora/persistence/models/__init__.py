"""Register the academic persistence model for Alembic and repositories."""

from schedora.persistence.models import (
    academic,
    evidence,
    policies,
    resources,
    scheduling,
    staff,
    teaching,
)

__all__ = ["academic", "evidence", "policies", "resources", "scheduling", "staff", "teaching"]
