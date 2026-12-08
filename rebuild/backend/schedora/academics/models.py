"""Register all academic tables with the shared SQLAlchemy metadata."""

from schedora.academics import (
    calendar,
    catalog,
    governance_models,
    publication_models,
    recommendation_models,
    scenario_models,
    schedule_models,
    solver_models,
    teaching,
)
from schedora.database import Base

__all__ = [
    "calendar",
    "catalog",
    "governance_models",
    "publication_models",
    "recommendation_models",
    "scenario_models",
    "schedule_models",
    "solver_models",
    "teaching",
]

metadata = Base.metadata
