import multiprocessing as mp
import signal
from multiprocessing.connection import Connection
from threading import Event
from time import monotonic
from uuid import uuid4

from prometheus_client import start_http_server
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from schedora.academics.cp_scheduler import solve
from schedora.academics.publication_outbox import dispatch
from schedora.academics.solver_contract import Outcome, SolveResult
from schedora.academics.solver_jobs import Claim, SolverJobs
from schedora.config import load_settings
from schedora.database import Database
from schedora.identity.access import Access
from schedora.identity.auth import Auth
from schedora.identity.mail import ConfiguredMailer
from schedora.metrics import OUTCOMES, RECOVERY, SOLVER, WORKER_REGISTRY
from schedora.observability import configure_logging

HEARTBEAT_SECONDS = 2
WATCHDOG_GRACE_SECONDS = 2


def failed(claim: Claim, outcome: Outcome, reason: str) -> SolveResult:
    return SolveResult(
        outcome=outcome,
        termination_reason=reason,
        snapshot_digest=claim.snapshot_digest,
        configuration=claim.configuration,
        engine_version=claim.configuration.engine_version,
    )


def child(claim: Claim, transmit: Connection) -> None:
    with transmit:
        try:
            if claim.snapshot.digest() != claim.snapshot_digest:
                result = failed(claim, Outcome.INVALID_INPUT, "snapshot_digest_mismatch")
            else:
                result = solve(claim.snapshot, claim.configuration)
        except Exception:
            result = failed(claim, Outcome.WORKER_FAILURE, "solver_process_failed")
        transmit.send_bytes(result.model_dump_json().encode("utf-8"))


def execute(jobs: SolverJobs, claim: Claim, stop: Event) -> None:
    context = mp.get_context("spawn")
    receive, transmit = context.Pipe(duplex=False)
    process = context.Process(target=child, args=(claim, transmit), daemon=True)
    deadline = monotonic() + claim.configuration.time_limit_seconds + WATCHDOG_GRACE_SECONDS
    next_heartbeat = monotonic()
    started = next_heartbeat

    def persist(result: SolveResult) -> None:
        outcome = result.outcome.value if jobs.finish(claim, result) else "lost_lease"
        SOLVER.labels(outcome if outcome in OUTCOMES else "WORKER_FAILURE").observe(
            monotonic() - started
        )

    try:
        try:
            process.start()
        except (OSError, RuntimeError):
            persist(failed(claim, Outcome.WORKER_FAILURE, "solver_process_start_failed"))
            return
        transmit.close()
        while True:
            if stop.is_set():
                persist(failed(claim, Outcome.WORKER_FAILURE, "worker_shutdown"))
                return
            clock = monotonic()
            if clock >= next_heartbeat:
                if not jobs.renew(claim):
                    SOLVER.labels("lost_lease").observe(monotonic() - started)
                    return
                next_heartbeat = monotonic() + HEARTBEAT_SECONDS
            ready = receive.poll(min(0.2, max(0, deadline - monotonic())))
            if monotonic() >= deadline:
                persist(failed(claim, Outcome.TIME_LIMIT, "worker_wall_time_limit"))
                return
            if ready:
                try:
                    result = SolveResult.model_validate_json(receive.recv_bytes())
                except (EOFError, OSError, ValidationError):
                    result = failed(claim, Outcome.WORKER_FAILURE, "solver_process_no_result")
                persist(result)
                return
            if not process.is_alive():
                persist(failed(claim, Outcome.WORKER_FAILURE, "solver_process_crashed"))
                return
    finally:
        receive.close()
        transmit.close()
        if process.pid is not None:
            if process.is_alive():
                process.kill()
            process.join(timeout=2)
        process.close()


def main() -> None:
    settings = load_settings()
    logger = configure_logging(settings.log_level)
    db = Database(settings.connection_url())
    if settings.environment == "production":
        db.require_restricted()
    access = Access(Auth(db, settings, ConfiguredMailer(settings)))
    jobs = SolverJobs(access)
    stopped = Event()

    def stop(_signal: int, _frame: object) -> None:
        stopped.set()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    worker = uuid4()
    if settings.worker_metrics_port is not None:
        start_http_server(port=settings.worker_metrics_port, registry=WORKER_REGISTRY)
    logger.info("solver_worker_started")
    try:
        while not stopped.is_set():
            running = False
            try:
                for tenant in jobs.tenants():
                    if stopped.is_set():
                        break
                    dispatch(access, tenant)
                    claim = jobs.claim(tenant, worker)
                    if claim is not None:
                        running = True
                        execute(jobs, claim, stopped)
            except SQLAlchemyError as error:
                RECOVERY.labels("database_retry").inc()
                logger.warning(
                    "solver_worker_database_retry", extra={"error_type": type(error).__name__}
                )
                stopped.wait(2)
                continue
            if not running:
                stopped.wait(1)
    finally:
        db.close()
        logger.info("solver_worker_stopped")


if __name__ == "__main__":
    main()
