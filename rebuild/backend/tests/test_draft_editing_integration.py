import os
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from test_academics_integration import migrated_database as migrated_database
from test_identity_integration import address, client, enroll
from test_identity_integration import environment as environment
from test_policies_integration import Actors
from test_policies_integration import actors as actors
from test_schedule_integration import build_semester, route

from schedora.academics.cp_scheduler import solve
from schedora.academics.schedule_contract import Candidate, Snapshot
from schedora.academics.schedule_models import DraftRevisionEvent, ScheduleLockEvent
from schedora.academics.schedule_validator import validate
from schedora.academics.solver_contract import Outcome, SolverConfig
from schedora.academics.solver_jobs import SolverJobs
from schedora.config import Settings
from schedora.database import Database
from schedora.identity.access import Access
from schedora.identity.auth import Auth

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("SCHEDORA_RUN_ACADEMIC_INTEGRATION") != "1",
        reason="requires an isolated PostgreSQL test server",
    ),
]


def test_atomic_edit_conflicts_live_solver_lock_fencing_and_history(
    actors: Actors,
    environment: tuple[Database, Settings],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    build_semester(actors, monkeypatch)
    base = route(actors)
    captured = actors.owner.post(base + "/snapshots")
    assert captured.status_code == 201, captured.text
    data = captured.json()
    snapshot = Snapshot.model_validate(data["inputs"])
    result = solve(snapshot, SolverConfig(grid_minutes=60))
    assert result.outcome is Outcome.FEASIBLE
    placements = result.placements
    existing = actors.owner.post(
        f"{base}/snapshots/{data['id']}/validate",
        json={"placements": [p.model_dump(mode="json") for p in placements]},
    )
    assert existing.status_code == 201, existing.text
    revision = existing.json()["id"]
    endpoint = f"{base}/revisions/{revision}/draft"

    def replacement() -> tuple[str, str]:
        for index, row in enumerate(placements):
            for room in snapshot.spaces:
                if room.id == row.space_id:
                    continue
                new = row.model_copy(update={"space_id": room.id})
                evidence = validate(
                    snapshot,
                    Candidate(
                        placements=[*placements[:index], new, *placements[index + 1 :]],
                    ),
                )
                if evidence.valid:
                    return str(row.occurrence_id), str(room.id)
        pytest.fail("fixture requires one valid room move")

    occurrence, room = replacement()
    command = {
        "expected_snapshot_digest": data["digest"],
        "reason": "Synthetic room move",
        "changes": [{"occurrence_id": occurrence, "space_id": room}],
    }
    locking = {
        "revision_id": revision,
        "occurrence_id": occurrence,
        "expected_revision": 0,
        "lock_room": True,
        "lock_instructor": True,
        "lock_resources": True,
        "reason": "Synthetic lock",
    }
    assert actors.manager.post(base + "/locks", json=locking).status_code == 404
    assert actors.manager.post(endpoint, json=command).status_code == 404
    lock = actors.owner.post(base + "/locks", json=locking)
    assert lock.status_code == 201, lock.text
    assert lock.json()["revision"] == 1 and lock.json()["owner_id"]
    lock_id = lock.json()["id"]
    assert actors.owner.post(base + "/locks", json=locking).status_code == 409
    stale_job = actors.owner.post(
        base + "/jobs", json={"snapshot_id": data["id"]}, headers={"Idempotency-Key": "old-locks"}
    )
    assert stale_job.status_code == 409 and stale_job.json()["code"] == "snapshot_locks_stale"
    frozen = actors.owner.post(base + "/snapshots")
    assert frozen.status_code == 201, frozen.text
    locked = Snapshot.model_validate(frozen.json()["inputs"])
    assert locked.locks[0].instructor_ids is not None and locked.locks[0].resources is not None
    solved = solve(locked, SolverConfig(grid_minutes=60))
    assert solved.outcome is Outcome.FEASIBLE
    assert (
        next(row for row in solved.placements if str(row.occurrence_id) == occurrence).space_id
        == locked.locks[0].placement.space_id
    )

    blocked = actors.owner.post(endpoint, json=command)
    assert blocked.status_code == 200 and not blocked.json()["created"]
    assert "lock_room" in {row["code"] for row in blocked.json()["validation"]["hard_violations"]}
    running = actors.owner.post(
        base + "/jobs",
        json={"snapshot_id": frozen.json()["id"]},
        headers={"Idempotency-Key": "fenced-by-lock-update"},
    )
    assert running.status_code == 202
    database, settings = environment
    runtime = Database(settings.connection_url())
    try:
        queue = SolverJobs(Access(Auth(runtime, settings, actors.mailbox)))
        claim = queue.claim(actors.tenant, uuid4())
        assert claim is not None and str(claim.job_id) == running.json()["id"]
        with client(settings, actors.mailbox) as another_operator:
            enroll(
                actors.owner,
                another_operator,
                actors.mailbox,
                actors.tenant,
                address(),
                "scheduling_operator",
            )
            rejected = another_operator.post(
                base + "/locks",
                json={
                    **locking,
                    "expected_revision": 1,
                    "expected_lock_id": lock_id,
                    "reason": "Synthetic unauthorized replacement",
                },
            )
            assert rejected.status_code == 404
        changed_lock = actors.owner.post(
            base + "/locks",
            json={
                **locking,
                "expected_revision": 1,
                "expected_lock_id": lock_id,
                "lock_room": False,
                "reason": "Synthetic replacement",
            },
        )
        assert changed_lock.status_code == 201, changed_lock.text
        assert changed_lock.json()["revision"] == 2

        assert queue.finish(claim, solve(claim.snapshot, claim.configuration))
        fenced = actors.owner.get(running.headers["Location"]).json()
        assert fenced["revision_id"] is None
        assert fenced["result"]["termination_reason"] == "snapshot_locks_stale"
    finally:
        runtime.close()

    broken = actors.owner.post(
        endpoint + "/preview",
        json={
            **command,
            "changes": [{"occurrence_id": occurrence, "space_id": str(uuid4())}],
        },
    )
    assert broken.status_code == 200 and not broken.json()["accepted"]
    preview = actors.owner.post(endpoint + "/preview", json=command)
    assert (
        preview.status_code == 200 and preview.json()["accepted"] and not preview.json()["created"]
    )
    with ThreadPoolExecutor(2) as pool:
        outcomes = list(pool.map(lambda _: actors.owner.post(endpoint, json=command), range(2)))
    assert sorted(response.status_code for response in outcomes) == [200, 409]
    saved = next(response.json() for response in outcomes if response.status_code == 200)
    assert saved["created"] and saved["validation"]["valid"]
    next_revision = saved["revision_id"]
    history = actors.owner.get(f"{base}/revisions/{next_revision}/draft").json()["history"]
    assert history[0]["before_revision_id"] == revision and history[0]["changes"]
    assert actors.owner.get(f"{base}/revisions/{revision}").json() == existing.json()
    assert actors.owner.post(endpoint, json=command).status_code == 409

    release = {
        "revision_id": revision,
        "occurrence_id": occurrence,
        "expected_revision": 2,
        "expected_lock_id": lock_id,
        "action": "release",
        "reason": "Synthetic release",
    }
    assert actors.manager.post(base + "/locks", json=release).status_code == 404
    removed = actors.owner.post(base + "/locks", json=release)
    assert removed.status_code == 201 and not removed.json()["active"], removed.text
    database, _ = environment
    with database.tenant_transaction(actors.tenant) as session:
        events = session.scalars(
            select(ScheduleLockEvent).order_by(ScheduleLockEvent.revision)
        ).all()
        assert [(row.revision, row.action) for row in events] == [
            (1, "set"),
            (2, "set"),
            (3, "release"),
        ]
        created = session.scalar(select(DraftRevisionEvent))
        assert created is not None and created.revision_id == UUID(next_revision)
