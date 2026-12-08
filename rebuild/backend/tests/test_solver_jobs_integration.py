import os
from concurrent.futures import ThreadPoolExecutor
from multiprocessing.connection import Connection
from threading import Event
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from test_academics_integration import migrated_database as migrated_database
from test_identity_integration import address, client, enroll
from test_identity_integration import environment as environment
from test_policies_integration import Actors
from test_policies_integration import actors as actors
from test_schedule_integration import build_semester, route

from schedora import solver_worker
from schedora.academics.cp_scheduler import solve
from schedora.academics.match_score import calculate
from schedora.academics.schedule_contract import Snapshot, Validation
from schedora.academics.schedule_models import SemesterSnapshot
from schedora.academics.solver_contract import Outcome, SolveResult
from schedora.academics.solver_jobs import Claim, SolverJobs
from schedora.academics.solver_models import SchedulingAttempt, SchedulingJob
from schedora.config import Settings
from schedora.database import Database
from schedora.identity.access import Access
from schedora.identity.auth import Auth
from schedora.solver_worker import execute, failed

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("SCHEDORA_RUN_ACADEMIC_INTEGRATION") != "1",
        reason="requires an isolated PostgreSQL test server",
    ),
]


def test_optimized_alternatives_and_scores_are_reproducible_from_stored_evidence(
    actors: Actors,
    environment: tuple[Database, Settings],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    snapshot = snapshot_id(actors, monkeypatch)
    _, settings = environment
    identifier = enqueue(
        actors,
        "optimized",
        snapshot,
        {
            "grid_minutes": 60,
            "optimization": {"alternatives": 2, "minimum_difference": 1},
        },
    )
    runtime = Database(settings.connection_url())
    try:
        queue = SolverJobs(Access(Auth(runtime, settings, actors.mailbox)))
        claim = queue.claim(actors.tenant, uuid4())
        assert claim is not None
        execute(queue, claim, Event())
        base = route(actors)
        job = actors.owner.get(f"{base}/jobs/{identifier}").json()
        assert job["result"]["outcome"] == "OPTIMAL", job
        assert all(tier["proven"] for tier in job["result"]["tiers"])
        assert len(job["alternatives"]) == 2, job
        assert len({row["revision_id"] for row in job["alternatives"]}) == 2
        for item in job["alternatives"]:
            revision = actors.owner.get(f"{base}/revisions/{item['revision_id']}").json()
            score = calculate(
                item["evidence"]["objective_values"],
                job["result"]["metric_bounds"],
                UUID(snapshot),
                UUID(item["revision_id"]),
                item["evidence"]["native_status"],
                job["result"]["solver_version"],
                Validation.model_validate(revision["validation"]),
            )
            assert score.model_dump(mode="json") == item["match_score"]
            assert score.acceptable and score.overall is not None
    finally:
        runtime.close()


def snapshot_id(actors: Actors, monkeypatch: pytest.MonkeyPatch) -> str:
    build_semester(actors, monkeypatch)
    response = actors.owner.post(route(actors) + "/snapshots")
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def enqueue(
    actors: Actors,
    key: str,
    snapshot: str,
    configuration: dict[str, object] | None = None,
) -> str:
    base = route(actors)
    response = actors.owner.post(
        base + "/jobs",
        headers={"Idempotency-Key": key},
        json={"snapshot_id": snapshot, "configuration": configuration or {"grid_minutes": 60}},
    )
    assert response.status_code == 202, response.text
    identifier = str(response.json()["id"])
    assert response.headers["Location"] == base + "/jobs/" + identifier
    return identifier


def expire(database: Database, tenant: UUID, job: UUID) -> None:
    with database.tenant_transaction(tenant) as session:
        session.execute(
            text("""
            UPDATE scheduling_jobs SET lease_until = clock_timestamp() - interval '1 second'
            WHERE id = :job
        """),
            {"job": job},
        )


def crash_child(_claim: Claim, _transmit: Connection) -> None:
    os._exit(23)


def test_real_worker_full_semester_lease_fencing_idempotency_and_scope(
    actors: Actors,
    environment: tuple[Database, Settings],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    snapshot = snapshot_id(actors, monkeypatch)
    database, settings = environment
    base = route(actors)
    identifier = enqueue(actors, "semester", snapshot)
    assert enqueue(actors, "semester", snapshot) == identifier
    endpoint = f"{base}/jobs/{identifier}"
    conflict = actors.owner.post(
        base + "/jobs",
        headers={"Idempotency-Key": "semester"},
        json={"snapshot_id": snapshot, "configuration": {"grid_minutes": 30}},
    )
    assert conflict.status_code == 409
    assert actors.manager.get(endpoint).status_code == 404

    runtime = Database(settings.connection_url())
    try:
        queue = SolverJobs(Access(Auth(runtime, settings, actors.mailbox)))
        assert actors.tenant in queue.tenants()
        with runtime.sessions.begin() as session:
            assert list(session.scalars(select(SchedulingJob.id))) == []
        with ThreadPoolExecutor(max_workers=2) as pool:
            claimed = [
                claim
                for claim in pool.map(lambda _: queue.claim(actors.tenant, uuid4()), range(2))
                if claim is not None
            ]
        assert len(claimed) == 1
        original = claimed[0]
        assert queue.claim(actors.tenant, uuid4()) is None
        expire(database, actors.tenant, original.job_id)
        assert not queue.renew(original)
        retry = queue.claim(actors.tenant, uuid4())
        assert retry is not None and retry.attempt_id != original.attempt_id
        stale = failed(original, Outcome.TIME_LIMIT, "late_worker")
        assert not queue.finish(original, stale)
        execute(queue, retry, Event())
        finished = actors.owner.get(endpoint).json()
        assert finished["state"] == "finished", finished
        assert finished["result"]["outcome"] == "FEASIBLE", finished
        assert finished["result"]["proof"] == "witness"
        assert finished["result"]["snapshot_digest"] == finished["snapshot_digest"]
        assert finished["attempts"] == 2 and finished["revision_id"]
        assert [event["event"] for event in finished["events"]] == [
            "queued",
            "claimed",
            "lease_expired",
            "claimed",
            "finished",
        ]
        with (
            pytest.raises(DBAPIError, match="immutable"),
            database.tenant_transaction(actors.tenant) as session,
        ):
            session.execute(
                text("UPDATE scheduling_jobs SET attempts = 0 WHERE id = :job"), {"job": identifier}
            )
        revision = f"{base}/revisions/{finished['revision_id']}"
        assert len(actors.owner.get(revision).json()["placements"]) == 6
        with client(settings, actors.mailbox) as other_operator:
            enroll(
                actors.owner,
                other_operator,
                actors.mailbox,
                actors.tenant,
                address(),
                "scheduling_operator",
            )
            assert other_operator.get(endpoint).status_code == 404
            assert other_operator.post(endpoint + "/cancel").status_code == 404
            assert other_operator.get(revision).status_code == 404
        with database.tenant_transaction(actors.tenant) as session:
            attempts = list(
                session.scalars(
                    select(SchedulingAttempt)
                    .where(
                        SchedulingAttempt.job_id == retry.job_id,
                    )
                    .order_by(SchedulingAttempt.sequence)
                )
            )
            assert [attempt.termination_reason for attempt in attempts] == [
                "lease_expired",
                "validated_witness",
            ]
    finally:
        runtime.close()


def test_cancel_crash_exhaustion_and_wall_time_have_separate_evidence(
    actors: Actors,
    environment: tuple[Database, Settings],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    snapshot = snapshot_id(actors, monkeypatch)
    database, settings = environment
    base = route(actors)
    runtime = Database(settings.connection_url())
    try:
        queue = SolverJobs(Access(Auth(runtime, settings, actors.mailbox)))
        cancelled = enqueue(actors, "cancel", snapshot)
        claim = queue.claim(actors.tenant, uuid4())
        assert claim is not None
        cancel = actors.owner.post(f"{base}/jobs/{cancelled}/cancel").json()
        assert cancel["result"]["outcome"] == "CANCELLED" and cancel["cancellation_requested_at"]
        assert not queue.finish(claim, failed(claim, Outcome.WORKER_FAILURE, "stale"))
        assert not queue.renew(claim)

        crashed = enqueue(actors, "crash", snapshot, {"max_attempts": 1})
        active = queue.claim(actors.tenant, uuid4())
        assert active is not None
        expire(database, actors.tenant, active.job_id)
        assert queue.claim(actors.tenant, uuid4()) is None
        result = actors.owner.get(f"{base}/jobs/{crashed}").json()["result"]
        assert result["outcome"] == "WORKER_FAILURE" and result["proof"] == "none"

        timed = enqueue(actors, "deadline", snapshot, {"time_limit_seconds": 1e-12})
        active = queue.claim(actors.tenant, uuid4())
        assert active is not None
        execute(queue, active, Event())
        state = actors.owner.get(f"{base}/jobs/{timed}").json()
        assert state["result"]["outcome"] == "TIME_LIMIT"
        assert state["result"]["proof"] == "none" and state["revision_id"] is None

        forged = enqueue(actors, "forged-witness", snapshot)
        active = queue.claim(actors.tenant, uuid4())
        assert active is not None and active.job_id == UUID(forged)
        assert queue.finish(
            active,
            SolveResult(
                outcome=Outcome.FEASIBLE,
                termination_reason="claimed_success",
                proof="witness",
                configuration=active.configuration,
                snapshot_digest=active.snapshot_digest,
            ),
        )
        state = actors.owner.get(f"{base}/jobs/{forged}").json()
        assert state["result"]["termination_reason"] == "independent_validation_rejected"
        assert state["revision_id"] is None

        vanished = enqueue(actors, "native-child-crash", snapshot, {"max_attempts": 1})
        active = queue.claim(actors.tenant, uuid4())
        assert active is not None
        monkeypatch.setattr(solver_worker, "child", crash_child)
        execute(queue, active, Event())
        state = actors.owner.get(f"{base}/jobs/{vanished}").json()
        assert state["result"]["outcome"] == "WORKER_FAILURE"
        assert state["result"]["termination_reason"] in {
            "solver_process_no_result",
            "solver_process_crashed",
        }
    finally:
        runtime.close()


def test_diagnosis_is_scoped_and_replays_the_finished_attempt(
    actors: Actors,
    environment: tuple[Database, Settings],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured = snapshot_id(actors, monkeypatch)
    database, settings = environment
    with database.tenant_transaction(actors.tenant) as session:
        original = session.get(SemesterSnapshot, UUID(captured))
        assert original is not None
        frozen = Snapshot.model_validate(original.payload).model_copy(update={"spaces": ()})
        variant = SemesterSnapshot(
            tenant_id=original.tenant_id,
            semester_id=original.semester_id,
            digest=frozen.digest(),
            schema_version=frozen.schema_version,
            payload=frozen.model_dump(mode="json"),
            actor_id=original.actor_id,
            created_at=original.created_at,
        )
        session.add(variant)
        session.flush()
        target = str(variant.id)

    identifier = enqueue(actors, "diagnostic", target)
    endpoint = f"{route(actors)}/jobs/{identifier}/diagnosis"
    assert actors.manager.post(endpoint).status_code == 404
    assert actors.owner.post(endpoint).status_code == 409

    runtime = Database(settings.connection_url())
    try:
        queue = SolverJobs(Access(Auth(runtime, settings, actors.mailbox)))
        claim = queue.claim(actors.tenant, uuid4())
        assert claim is not None
        execute(queue, claim, Event())
        response = actors.owner.post(endpoint)
        assert response.status_code == 200, response.text
        assert response.headers["Cache-Control"] == "no-store"
        report = response.json()
        assert report["status"] == "proven"
        assert report["snapshot_id"] == target
        assert report["attempt_id"] == str(claim.attempt_id)
        assert report["probes"][0]["native_status"] == "INFEASIBLE"

        tampered_id = enqueue(actors, "diagnostic-bad-evidence", target)
        tampered = queue.claim(actors.tenant, uuid4())
        assert tampered is not None
        result = solve(tampered.snapshot, tampered.configuration)
        assert result.outcome is Outcome.PROVEN_INFEASIBLE
        result.model_digest = "0" * 64
        assert queue.finish(tampered, result)
        assert actors.owner.post(f"{route(actors)}/jobs/{tampered_id}/diagnosis").status_code == 409
    finally:
        runtime.close()


def test_partial_job_is_opt_in_and_isolated_from_revisions_and_alternatives(
    actors: Actors,
    environment: tuple[Database, Settings],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    snapshot = snapshot_id(actors, monkeypatch)
    database, settings = environment
    base = route(actors)
    complete_id = enqueue(actors, "complete-reference", snapshot)
    payload = {"snapshot_id": snapshot, "configuration": {"grid_minutes": 60}}
    partial_route = base + "/partial-plans"
    assert (
        actors.manager.post(
            partial_route,
            json=payload,
            headers={"Idempotency-Key": "scoped"},
        ).status_code
        == 404
    )
    assert (
        actors.owner.post(
            base + "/jobs",
            json={**payload, "configuration": {"partial": True}},
            headers={"Idempotency-Key": "forged"},
        ).status_code
        == 422
    )
    response = actors.owner.post(
        partial_route,
        json=payload,
        headers={"Idempotency-Key": "partial"},
    )
    assert response.status_code == 202, response.text
    identifier = response.json()["id"]
    job_url = response.headers["Location"]
    assert actors.manager.get(job_url).status_code == 404
    runtime = Database(settings.connection_url())
    try:
        queue = SolverJobs(Access(Auth(runtime, settings, actors.mailbox)))
        complete = queue.claim(actors.tenant, uuid4())
        assert complete is not None and str(complete.job_id) == complete_id
        execute(queue, complete, Event())
        complete_revision = actors.owner.get(base + "/jobs/" + complete_id).json()["revision_id"]
        assert complete_revision is not None
        partial = queue.claim(actors.tenant, uuid4())
        assert partial is not None and partial.configuration.partial
        for sql in (
            "UPDATE scheduling_jobs SET revision_id = :revision WHERE id = :job",
            "UPDATE scheduling_jobs SET configuration = '{}'::jsonb WHERE id = :job",
            """
            INSERT INTO scheduling_alternatives
              (id, tenant_id, semester_id, job_id, revision_id, rank, evidence, score)
            VALUES (gen_random_uuid(), :tenant, :term, :job, :revision, 1, '{}', '{}')
            """,
        ):
            with (
                pytest.raises(DBAPIError) as violation,
                runtime.tenant_transaction(actors.tenant) as tx,
            ):
                tx.execute(
                    text(sql),
                    {
                        "tenant": actors.tenant,
                        "term": partial.snapshot.semester_id,
                        "job": UUID(identifier),
                        "revision": UUID(complete_revision),
                    },
                )
            assert getattr(violation.value.orig, "sqlstate", None) == "23514"
        execute(queue, partial, Event())
        finished = actors.owner.get(job_url).json()
        assert finished["result"]["outcome"] == "OPTIMAL", finished["result"]
        assert finished["mode"] == "partial"
        assert finished["revision_id"] is None and not finished["alternatives"]
        plan = finished["result"]["partial_plan"]
        assert plan["mode"] == "partial" and plan["remaining_minutes"] == 0
        assert plan["placements"] and not plan["unplaced"]
        assert actors.owner.get(base + "/revisions/" + identifier).status_code == 404
        assert actors.owner.post(job_url + "/diagnosis").status_code == 409

        forged_request = actors.owner.post(
            partial_route,
            json=payload,
            headers={"Idempotency-Key": "invalid-placement"},
        )
        assert forged_request.status_code == 202
        forged = queue.claim(actors.tenant, uuid4())
        assert forged is not None
        result = solve(forged.snapshot, forged.configuration)
        assert result.placements
        result.placements[0].space_id = uuid4()
        assert queue.finish(forged, result)
        failed_job = actors.owner.get(forged_request.headers["Location"]).json()
        assert failed_job["result"]["outcome"] == "INVALID_INPUT"
        assert failed_job["result"]["partial_plan"] is None
        assert failed_job["revision_id"] is None
    finally:
        runtime.close()
