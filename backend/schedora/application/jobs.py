from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol
from uuid import UUID


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class JobKind(StrEnum):
    HEALTH_PROBE = "health_probe"


@dataclass(frozen=True)
class TenantContext:
    """Trusted scope supplied by an authorized caller or a stored job."""

    tenant_id: UUID
    actor_id: UUID


@dataclass(frozen=True)
class JobAddress:
    tenant_id: UUID
    job_id: UUID


@dataclass(frozen=True)
class JobContext:
    address: JobAddress
    tenant: TenantContext
    checkpoint: Callable[[], None]


class JobCancelled(Exception):
    pass


class JobCommands(Protocol):
    def submit(self, tenant: TenantContext, kind: JobKind, idempotency_key: str) -> JobAddress: ...

    def status(self, address: JobAddress) -> JobStatus | None: ...

    def cancel(self, address: JobAddress) -> bool: ...
