from collections.abc import Callable
from functools import lru_cache
from uuid import UUID

import structlog
from celery import Celery
from celery.exceptions import SoftTimeLimitExceeded

from schedora.application.jobs import JobAddress, JobCancelled, JobContext, JobKind, JobStatus
from schedora.config import Settings
from schedora.infrastructure.logging import configure_logging
from schedora.persistence.database import Database
from schedora.persistence.jobs import JobStore

DISPATCH_TASK = "schedora.dispatch_jobs"
EXECUTE_TASK = "schedora.execute_job"
logger = structlog.get_logger(__name__)


def health_probe(context: JobContext) -> None:
    context.checkpoint()
    logger.info("worker.probe", job_id=str(context.address.job_id))


def create_worker(settings: Settings) -> Celery:
    configure_logging(settings.log_level)
    app = Celery("schedora", broker=settings.redis_url.get_secret_value())
    app.conf.update(
        accept_content=["json"],
        task_serializer="json",
        task_ignore_result=True,
        timezone="UTC",
        enable_utc=True,
        worker_concurrency=settings.worker_concurrency,
        worker_prefetch_multiplier=1,
        broker_connection_retry_on_startup=True,
        worker_hijack_root_logger=False,
        beat_schedule={
            "dispatch-persisted-jobs": {
                "task": DISPATCH_TASK,
                "schedule": settings.job_dispatch_interval_seconds,
                "options": {"expires": settings.job_redispatch_seconds},
            },
        },
    )
    handlers: dict[JobKind, Callable[[JobContext], None]] = {JobKind.HEALTH_PROBE: health_probe}

    @lru_cache(maxsize=1)
    def job_store() -> JobStore:
        # Lazily initialize inside the worker child, after Celery forks.
        database = Database(settings, url=settings.worker_database_url)
        if settings.environment == "production":
            database.assert_runtime_role("schedora_worker")
        return JobStore(database)

    def dispatch() -> None:
        store = job_store()
        tenant_id = (
            settings.on_premise_tenant_id if settings.deployment_mode == "on_premise" else None
        )
        store.expire_running(tenant_id=tenant_id)
        for address in store.reserve_dispatch(
            settings.job_dispatch_batch_size, settings.job_redispatch_seconds, tenant_id=tenant_id
        ):
            app.send_task(
                EXECUTE_TASK,
                args=[str(address.tenant_id), str(address.job_id)],
                soft_time_limit=settings.job_soft_limit_seconds,
                time_limit=settings.job_hard_limit_seconds,
                expires=settings.job_redispatch_seconds,
                retry=False,
            )

    def execute(tenant_id: str, job_id: str) -> None:
        address = JobAddress(UUID(tenant_id), UUID(job_id))
        if (
            settings.on_premise_tenant_id != address.tenant_id
            and settings.deployment_mode == "on_premise"
        ):
            return
        store = job_store()
        claim = store.claim(address, settings.job_hard_limit_seconds)
        if claim is None:
            return
        tenant, kind = claim

        def checkpoint() -> None:
            if store.status(address) != JobStatus.RUNNING:
                raise JobCancelled

        with structlog.contextvars.bound_contextvars(tenant_id=tenant_id, job_id=job_id):
            try:
                handlers[kind](JobContext(address, tenant, checkpoint))
            except JobCancelled:
                return
            except SoftTimeLimitExceeded:
                store.finish(address, "time_limit")
            except Exception as error:
                logger.error("worker.job_failed", error_type=type(error).__name__)
                store.finish(address, "handler_failed")
            else:
                store.finish(address)

    app.task(name=DISPATCH_TASK, soft_time_limit=10, time_limit=15)(dispatch)
    app.task(name=EXECUTE_TASK, acks_late=True)(execute)
    return app


def worker_from_environment() -> Celery:
    return create_worker(Settings())  # type: ignore[call-arg]
