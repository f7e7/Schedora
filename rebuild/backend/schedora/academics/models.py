"""Register all academic tables with the shared SQLAlchemy metadata."""

from schedora.academics import calendar, catalog, teaching
from schedora.database import Base

__all__ = ["calendar", "catalog", "teaching"]

metadata = Base.metadata
