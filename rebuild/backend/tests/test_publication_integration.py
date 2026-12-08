import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, time, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError, SQLAlchemyError
from sqlalchemy.orm import Session
from test_academics_integration import migrated_database as migrated_database
from test_governance_integration import fixture_options, second_department
from test_identity_integration import address, client, enroll
from test_identity_integration import environment as environment
from test_policies_integration import Actors, approve, create, decision, draft
from test_policies_integration import actors as actors
from test_rule_integration import key
from test_schedule_integration import route

from schedora.academics import publication, publication_outbox
from schedora.academics.publication_models import Notification
from schedora.academics.schedule_contract import Candidate, Snapshot, Validation
from schedora.academics.seed import START
from schedora.academics.solver_models import SchedulingAlternative
from schedora.config import Settings
from schedora.database import Database
from schedora.identity.access import Access
from schedora.identity.auth import Auth
from schedora.identity.models import RoleGrant

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("SCHEDORA_RUN_ACADEMIC_INTEGRATION") != "1",
        reason="requires an isolated PostgreSQL test server",
    ),
]


def pick(manager: TestClient, path: str, option: SchedulingAlternative, version: int) -> None:
    response = manager.post(
        path + "/selections",
        json={
            "alternative_id": str(option.id),
            "revision_id": str(option.revision_id),
            "expected_version": version,
        },
    )
    assert response.status_code == 201, response.text


def test_publication_amendment_outbox_and_authorization(
    actors: Actors,
    environment: tuple[Database, Settings],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    department_b, component_a, component_b = second_department(actors, monkeypatch)
    owner = actors.owner
    database, settings = environment
    governance = route(actors) + "/governance"
    url = route(actors) + "/publications"
    captured = owner.post(route(actors) + "/snapshots")
    assert captured.status_code == 201, captured.text
    snapshot = Snapshot.model_validate(captured.json()["inputs"])
    job, options = fixture_options(
        actors, database, UUID(captured.json()["id"]), snapshot, component_a, component_b
    )
    assert owner.post(governance + "/rounds", json={"job_id": str(job)}).status_code == 201
    round_url = f"{governance}/rounds/{job}"
    path_a = f"{round_url}/departments/{key(actors, 'department')}"
    path_b = f"{round_url}/departments/{department_b}"
    cutoff = datetime.combine(START - timedelta(days=1), time.min, tzinfo=UTC)
    monkeypatch.setattr(publication, "now", lambda _session: cutoff)
    with (
        client(settings, actors.mailbox) as manager,
        client(settings, actors.mailbox) as president,
        client(settings, actors.mailbox) as publisher,
        client(settings, actors.mailbox) as student,
        client(settings, actors.mailbox) as instructor,
    ):
        for actor, role, scope in (
            (manager, "department_manager", {"department_id": department_b}),
            (president, "president", {}),
            (publisher, "publisher", {}),
            (student, "student", {"student_id": key(actors, "student")}),
            (instructor, "professor", {"professor_id": key(actors, "professor")}),
        ):
            enroll(owner, actor, actors.mailbox, actors.tenant, address(), role, **scope)

        def assemble() -> dict[str, str]:
            response = owner.post(round_url + "/composites")
            return {
                "composite_id": response.json()["id"],
                "revision_id": response.json()["revision_id"],
            }

        def submit(candidate: dict[str, str]) -> dict[str, str]:
            response = owner.post(governance + "/submissions", json=candidate)
            assert response.status_code == 201, response.text
            return {"submission_id": response.json()["id"], "revision_id": candidate["revision_id"]}

        def approve_revision(proposal: dict[str, str]) -> None:
            response = president.post(
                f"{governance}/submissions/{proposal['submission_id']}/decision",
                json={"revision_id": proposal["revision_id"], "action": "approve"},
            )
            assert response.status_code == 201, response.text

        pick(actors.manager, path_a, options[0], 0)
        incomplete = assemble()
        assert incomplete["revision_id"] is None
        pick(manager, path_b, options[1], 0)
        invalid = assemble()
        assert invalid["revision_id"] is None
        pick(manager, path_b, options[0], 1)
        old = submit(assemble())
        command = {**old, "expected_active_id": None}
        assert owner.post(url, json=command).status_code == 404
        assert president.post(url, json=command).status_code == 404
        assert publisher.post(url, json=command).json()["code"] == "publication_approval_required"
        assert (
            publisher.post(url, json={**command, "submission_id": str(uuid4())}).status_code == 404
        )
        approve_revision(old)
        assert publisher.post(url, json=command).json()["code"] == "publication_policy_missing"
        policy_id = create(
            actors,
            draft(
                actors,
                category="publication",
                scope={"semester_id": key(actors, "semester")},
                starts_on=cutoff.date().isoformat(),
                ends_before=(datetime.now(UTC).date() + timedelta(days=365)).isoformat(),
                payload={
                    "allow_publication": True,
                    "allow_amendments": True,
                    "allow_negotiable_conflicts": False,
                    "notify_affected_students": True,
                    "notify_affected_instructors": True,
                },
            ),
        )
        approve(actors, policy_id)
        assert decision(actors, policy_id, "activate", 3).status_code == 200
        newer = submit(assemble())
        approve_revision(newer)
        assert publisher.post(url, json=command).json()["code"] == "publication_approval_stale"
        command = {**newer, "expected_active_id": None}
        expected = publication.validate
        for invalid_flag in ("valid", "complete"):

            def faulty(
                snapshot: Snapshot, candidate: Candidate, flag: str = invalid_flag
            ) -> Validation:
                return expected(snapshot, candidate).model_copy(update={flag: False})

            with monkeypatch.context() as patch:
                patch.setattr(publication, "validate", faulty)
                assert (
                    publisher.post(url, json=command).json()["code"]
                    == "publication_validation_failed"
                )

        ready = publisher.post(url + "/readiness", json=command)
        assert ready.status_code == 200, ready.text
        with ThreadPoolExecutor(2) as pool:
            responses = list(pool.map(lambda _: publisher.post(url, json=command), range(2)))
        assert sorted(response.status_code for response in responses) == [201, 409]
        original = next(response.json() for response in responses if response.status_code == 201)
        original_detail = publisher.get(f"{url}/{original['id']}").json()
        assert original["policy"]["id"] == policy_id
        assert publisher.get(url + "/notification-status").json() == {"pending": 2}
        assert student.get(url + "/notifications").json() == []
        assert actors.manager.get(url + "/notifications").json() == []
        assert student.get(url + "/notification-status").status_code == 404
        assert student.get(f"{url}/{original['id']}").status_code == 404

        access = Access(Auth(database, settings, actors.mailbox))
        deliver = publication_outbox.deliver

        def error_after_delivery(tx: Session, row: Notification, at: datetime) -> None:
            deliver(tx, row, at)
            raise SQLAlchemyError("synthetic delivery error")

        with monkeypatch.context() as patch:
            patch.setattr(publication_outbox, "deliver", error_after_delivery)
            assert publication_outbox.dispatch(access, actors.tenant) == 2
        assert student.get(url + "/notifications").json() == []
        with database.tenant_transaction(actors.tenant) as tx:
            rows = list(tx.scalars(select(Notification)))
            assert {row.attempts for row in rows} == {1}
            assert {row.failure for row in rows} == {"delivery_storage_failure"}
            tx.execute(update(Notification).values(available_at=cutoff))
            tx.execute(
                update(RoleGrant)
                .where(
                    RoleGrant.membership_id == UUID(actors.membership(instructor)),
                )
                .values(archived_at=datetime.now(UTC))
            )
        with ThreadPoolExecutor(2) as pool:
            assert (
                sum(
                    pool.map(lambda _: publication_outbox.dispatch(access, actors.tenant), range(2))
                )
                == 2
            )
        assert publication_outbox.dispatch(access, actors.tenant) == 0
        assert publisher.get(url + "/notification-status").json() == {"delivered": 1, "excluded": 1}
        notifications = student.get(url + "/notifications").json()
        assert len(notifications) == 1
        assert set(notifications[0]) == {"id", "message_fa", "delivered_at"}
        assert instructor.get(url + "/notifications").json() == []

        pick(actors.manager, path_a, options[1], 1)
        pick(manager, path_b, options[1], 2)
        candidate = assemble()
        assert (
            owner.post(governance + "/submissions", json=candidate).json()["code"]
            == "publication_amendment_required"
        )
        amendment = {
            **candidate,
            "expected_active_id": original["id"],
            "reason": "Synthetic future correction",
        }
        started = max(item.starts_at for item in snapshot.obligations)
        with monkeypatch.context() as patch:
            patch.setattr(publication, "now", lambda _session: started)
            assert (
                owner.post(url + "/amendments", json=amendment).json()["code"]
                == "publication_elapsed_change"
            )
        registered = owner.post(url + "/amendments", json=amendment)
        assert registered.status_code == 201, registered.text
        assert len(registered.json()["affected"]) == 2
        proposed = submit(candidate)
        activation = {**proposed, "expected_active_id": original["id"]}
        assert (
            publisher.post(url, json=activation).json()["code"] == "publication_approval_required"
        )
        approve_revision(proposed)
        with monkeypatch.context() as patch:
            patch.setattr(publication, "now", lambda _session: started)
            assert (
                publisher.post(url, json=activation).json()["code"] == "publication_elapsed_change"
            )
        republished = publisher.post(url, json=activation)
        assert republished.status_code == 201, republished.text
        prior = publisher.get(f"{url}/{original['id']}").json()
        assert prior == original_detail and prior["placements"]
        assert republished.json()["previous_id"] == original["id"]
        history = publisher.get(url).json()
        assert history["active_id"] == republished.json()["id"]
        assert {item["id"] for item in history["history"]} == {
            original["id"],
            republished.json()["id"],
        }
        with monkeypatch.context() as patch:
            patch.setattr(publication_outbox, "deliver", error_after_delivery)
            for _ in range(publication_outbox.MAX_ATTEMPTS):
                with database.tenant_transaction(actors.tenant) as tx:
                    tx.execute(
                        update(Notification)
                        .where(Notification.status == "pending")
                        .values(available_at=cutoff)
                    )
                assert publication_outbox.dispatch(access, actors.tenant) == 1
        assert publisher.get(url + "/notification-status").json() == {
            "delivered": 1,
            "excluded": 1,
            "failed": 1,
        }
        assert student.get(url + "/notifications").json() == notifications

    for sql in (
        "UPDATE schedule_publications SET previous_id = NULL",
        "DELETE FROM publication_amendments",
    ):
        with pytest.raises(DBAPIError), database.tenant_transaction(actors.tenant) as tx:
            tx.execute(text(sql))
