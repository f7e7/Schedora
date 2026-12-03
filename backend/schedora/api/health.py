from collections.abc import Callable
from typing import Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel
from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError

from schedora.persistence.database import Database


class Liveness(BaseModel):
    status: Literal["ok"] = "ok"


class Readiness(BaseModel):
    status: Literal["ready", "degraded"]
    checks: dict[str, Literal["up", "down"]]


class HealthChecks:
    def __init__(self, database: Database, redis_ping: Callable[[], object]) -> None:
        self.database = database
        self.redis_ping = redis_ping

    def readiness(self) -> Readiness:
        checks: dict[str, Literal["up", "down"]] = {"postgres": "up", "redis": "up"}
        try:
            self.database.ping()
        except SQLAlchemyError:
            checks["postgres"] = "down"
        try:
            if not self.redis_ping():
                checks["redis"] = "down"
        except RedisError:
            checks["redis"] = "down"
        return Readiness(status="degraded" if "down" in checks.values() else "ready", checks=checks)


router = APIRouter(prefix="/api/v1", tags=["service"])


@router.get("/health/live")
def live() -> Liveness:
    return Liveness()


@router.get("/health/ready", responses={503: {"model": Readiness}})
def ready(request: Request, response: Response) -> Readiness:
    checks: HealthChecks = request.app.state.health_checks
    report = checks.readiness()
    response.headers["Cache-Control"] = "no-store"
    if report.status == "degraded":
        response.status_code = 503
    return report
