import os
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy import delete, select
from sqlalchemy.exc import DBAPIError
from test_academics_integration import migrated_database as migrated_database
from test_identity_integration import environment as environment
from test_policies_integration import Actors
from test_policies_integration import actors as actors
from test_schedule_integration import build_semester, route

from schedora.academics.cp_scheduler import solve
from schedora.academics.scenario_models import ScheduleScenario
from schedora.academics.schedule_contract import Snapshot
from schedora.academics.solver_contract import Outcome, SolverConfig
from schedora.config import Settings
from schedora.database import Database

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("SCHEDORA_RUN_ACADEMIC_INTEGRATION") != "1",
        reason="requires an isolated PostgreSQL test server",
    ),
]


def test_scenario_evidence_is_isolated_scoped_and_expires(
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
    saved = actors.owner.post(
        f"{base}/snapshots/{data['id']}/validate",
        json={
            "placements": [row.model_dump(mode="json") for row in result.placements],
        },
    )
    assert saved.status_code == 201, saved.text
    revision = saved.json()["id"]
    create = f"{base}/revisions/{revision}/scenarios"
    payload = {"label": "Synthetic isolated replay", "grid_minutes": 60, "retention_hours": 1}
    assert actors.manager.post(create, json=payload).status_code == 404
    created = actors.owner.post(create, json=payload)
    assert created.status_code == 201, created.text
    row = created.json()
    url = f"{base}/scenarios/{row['id']}"
    assert actors.manager.get(url).status_code == 404
    # Evaluate against stored, complete university data at the same effective cutoff.
    evaluated = actors.owner.post(url + "/repair")
    assert evaluated.status_code == 200, evaluated.text
    evidence = evaluated.json()["evidence"]
    assert evidence["outcome"] == "verified" and evidence["minimum_proven"], evidence
    assert evidence["comparison"]["required_minutes_delta"] == 0
    assert actors.owner.post(url + "/repair").json()["evidence"] == evidence
    assert actors.owner.post(base + "/snapshots").json()["id"] == data["id"]
    assert actors.owner.get(f"{base}/revisions/{revision}").json() == saved.json()

    database, settings = environment
    runtime = Database(settings.connection_url())
    try:
        with pytest.raises(DBAPIError), runtime.tenant_transaction(actors.tenant) as tx:
            tx.execute(delete(ScheduleScenario).where(ScheduleScenario.id == UUID(row["id"])))
        with database.tenant_transaction(actors.tenant) as tx:
            active = tx.get(ScheduleScenario, UUID(row["id"]))
            assert active is not None
            expired = ScheduleScenario(
                tenant_id=active.tenant_id,
                semester_id=active.semester_id,
                revision_id=active.revision_id,
                snapshot_id=active.snapshot_id,
                prepared_id=active.prepared_id,
                actor_id=active.actor_id,
                created_at=datetime.now(UTC) - timedelta(hours=2),
                expires_at=datetime.now(UTC) - timedelta(hours=1),
                spec=active.spec,
                scenario_input=active.scenario_input,
                scenario_digest=active.scenario_digest,
                evidence=active.evidence,
            )
            tx.add(expired)
            tx.flush()
            expired_id = expired.id
        assert actors.owner.get(f"{base}/scenarios/{expired_id}").status_code == 404
        assert actors.manager.post(base + "/scenarios/cleanup").status_code == 404
        assert actors.owner.post(base + "/scenarios/cleanup").json() == {"deleted": 1}
        with database.tenant_transaction(actors.tenant) as tx:
            assert (
                tx.scalar(select(ScheduleScenario).where(ScheduleScenario.id == expired_id)) is None
            )
            assert tx.get(ScheduleScenario, UUID(row["id"])) is not None
    finally:
        runtime.close()
