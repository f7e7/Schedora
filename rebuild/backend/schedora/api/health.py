from typing import Literal

from fastapi import APIRouter, Response
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError

from schedora.database import Database
from schedora.metrics import DB_READY


class Liveness(BaseModel):
    status: Literal["ok"] = "ok"


class Readiness(BaseModel):
    status: Literal["ready", "degraded"]
    database: Literal["ready", "unavailable", "migration_required"]


def health_router(database: Database, expected_revision: str) -> APIRouter:
    router = APIRouter(prefix="/health", tags=["health"])

    @router.get("/live")
    def live() -> Liveness:
        return Liveness()

    @router.get("/ready", responses={503: {"model": Readiness}})
    def ready(response: Response) -> Readiness:
        try:
            revision = database.migration_revision()
        except SQLAlchemyError:
            DB_READY.set(0)
            response.status_code = 503
            return Readiness(status="degraded", database="unavailable")
        if revision != expected_revision:
            DB_READY.set(0)
            response.status_code = 503
            return Readiness(status="degraded", database="migration_required")
        DB_READY.set(1)
        return Readiness(status="ready", database="ready")

    return router
