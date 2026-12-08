import os
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, tzinfo
from ipaddress import IPv6Address
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from test_academics_integration import migrated_database as migrated_database
from test_identity_integration import PASSWORD, PREFIX, Mailbox, address, client, enroll, login
from test_identity_integration import environment as environment

from schedora.academics import institutional_policies
from schedora.academics.catalog import Department, Faculty
from schedora.academics.policy_models import PolicyDecision, PolicyVersion
from schedora.academics.seed import END, START, demo_id, seed_academics
from schedora.config import Settings
from schedora.database import Database
from schedora.identity.admin import create_platform_admin

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("SCHEDORA_RUN_ACADEMIC_INTEGRATION") != "1",
        reason="requires an isolated PostgreSQL test server",
    ),
]


@dataclass
class Actors:
    tenant: UUID
    owner: TestClient
    reviewer: TestClient
    manager: TestClient
    platform: TestClient
    mailbox: Mailbox

    @property
    def path(self) -> str:
        return f"{PREFIX}/universities/{self.tenant}/policies"

    def membership(self, actor: TestClient) -> str:
        grants = actor.get(f"{PREFIX}/universities/{self.tenant}/me/grants").json()
        return str(grants[0]["membership_id"])


@pytest.fixture
def actors(environment: tuple[Database, Settings]) -> Iterator[Actors]:
    database, settings = environment
    mailbox = Mailbox()
    tenant = seed_academics(database, "demo-policies-" + uuid4().hex[:12])
    # Isolate test networks while allowing the real rate limiter to run.
    source_ip = str(IPv6Address(int(IPv6Address("2001:db8::")) | (uuid4().int >> 32)))
    with ExitStack() as stack:
        platform, owner, reviewer, manager = [
            stack.enter_context(client(settings, mailbox, source_ip=source_ip)) for _ in range(4)
        ]
        email = address()
        create_platform_admin(database, email, PASSWORD)
        login(platform, email)
        for admin in (owner, reviewer):
            enroll(platform, admin, mailbox, tenant, address(), "university_admin")
        enroll(
            owner,
            manager,
            mailbox,
            tenant,
            address(),
            "department_manager",
            department_id=str(demo_id(tenant, "department")),
        )
        yield Actors(tenant, owner, reviewer, manager, platform, mailbox)


def draft(actors: Actors, **overrides: object) -> dict[str, object]:
    today = datetime.now(UTC).date()
    return {
        "scope": {},
        "category": "negotiable_conflicts",
        "starts_on": today.isoformat(),
        "ends_before": (today + timedelta(days=30)).isoformat(),
        "priority": 10,
        "source": "Synthetic approved-policy fixture",
        "payload": {"budget": 0, "eligible_constraints": []},
        "approver_id": actors.membership(actors.reviewer),
        **overrides,
    }


def create(actors: Actors, body: dict[str, object], actor: TestClient | None = None) -> str:
    response = (actor or actors.owner).post(actors.path, json=body)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def decision(
    actors: Actors,
    key: str,
    action: str,
    revision: int,
    *,
    actor: TestClient | None = None,
    replaces: str | None = None,
) -> Response:
    if actor is None:
        actor = actors.owner if action == "submit" else actors.reviewer
    return actor.post(
        f"{actors.path}/{key}/decisions/{action}",
        json={
            "expected_revision": revision,
            "reason": "Synthetic policy decision",
            "replaces_id": replaces,
        },
    )


def approve(actors: Actors, key: str, *, owner: TestClient | None = None) -> None:
    submitted = decision(actors, key, "submit", 1, actor=owner)
    assert submitted.status_code == 200, submitted.text
    approved = decision(actors, key, "approve", 2)
    assert approved.status_code == 200, approved.text


def resolve(actors: Actors, on: object, **selectors: str) -> Response:
    return actors.reviewer.get(
        actors.path + "/resolve",
        params={"on": str(on), "category": "negotiable_conflicts", **selectors},
    )


def test_lifecycle_replay_concurrency_expiry_and_immutable_rows(
    actors: Actors,
    environment: tuple[Database, Settings],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    body = draft(actors)
    key = create(actors, body)
    assert decision(actors, key, "activate", 1).status_code == 409
    assert resolve(actors, body["starts_on"]).json()["status"] == "unresolved"

    submitted = decision(actors, key, "submit", 1)
    assert submitted.status_code == 200, submitted.text
    assert decision(actors, key, "approve", 2, actor=actors.owner).status_code == 403
    assert decision(actors, key, "approve", 1).json()["code"] == "policy_stale_revision"
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(
            pool.map(lambda _: decision(actors, key, "approve", 2).status_code, range(2))
        ) == [200, 409]
    assert resolve(actors, body["starts_on"]).json()["status"] == "unresolved"
    active = decision(actors, key, "activate", 3)
    assert active.status_code == 200, active.text
    evidence = resolve(actors, body["starts_on"]).json()["selected"]
    assert evidence["id"] == key
    assert evidence["activation_id"] == active.json()["history"][-1]["id"]
    assert resolve(actors, body["ends_before"]).json()["status"] == "unresolved"
    assert decision(actors, key, "expire", 4).json()["code"] == "policy_still_effective"

    class AfterExpiry(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> "AfterExpiry":
            return cls.combine(
                date.fromisoformat(str(body["ends_before"])), datetime.min.time(), UTC
            )

    monkeypatch.setattr(institutional_policies, "datetime", AfterExpiry)
    assert actors.owner.get(f"{actors.path}/{key}").json()["status"] == "expired"
    expired = decision(actors, key, "expire", 4)
    assert expired.status_code == 200, expired.text
    assert [event["action"] for event in expired.json()["history"]] == [
        "draft",
        "submit",
        "approve",
        "activate",
        "expire",
    ]
    assert decision(actors, key, "expire", 4).status_code == 409

    database, settings = environment
    runtime = Database(settings.connection_url())
    try:
        with runtime.sessions.begin() as session:
            assert (
                session.scalar(select(PolicyVersion.id).where(PolicyVersion.id == UUID(key)))
                is None
            )
        with pytest.raises(DBAPIError), runtime.tenant_transaction(actors.tenant) as session:
            session.execute(
                text("DELETE FROM institutional_policy_decisions WHERE policy_id = :id"),
                {"id": key},
            )
    finally:
        runtime.close()
    with pytest.raises(DBAPIError), database.tenant_transaction(actors.tenant) as session:
        session.execute(
            text("UPDATE institutional_policy_versions SET priority = 0 WHERE id = :id"),
            {"id": key},
        )
    with database.tenant_transaction(actors.tenant) as session:
        assert (
            len(
                list(
                    session.scalars(
                        select(PolicyDecision).where(PolicyDecision.policy_id == UUID(key))
                    )
                )
            )
            == 5
        )


def test_precedence_same_rank_conflict_and_supersession(actors: Actors) -> None:
    baseline = draft(actors)
    day = date.fromisoformat(str(baseline["starts_on"]))
    university = create(actors, baseline)
    approve(actors, university)
    assert decision(actors, university, "activate", 3).status_code == 200

    department_id = str(demo_id(actors.tenant, "department"))
    delegated = {"department_id": department_id}
    conflict = create(actors, draft(actors, scope=delegated), actors.manager)
    approve(actors, conflict, owner=actors.manager)
    assert decision(actors, conflict, "activate", 3).json()["code"] == "policy_precedence_conflict"

    stricter = draft(
        actors,
        scope=delegated,
        priority=20,
        previous_id=conflict,
        payload={"budget": 5, "eligible_constraints": ["test_negotiable_predicate"]},
    )
    departmental = create(actors, stricter, actors.manager)
    assert decision(actors, conflict, "activate", 3).json()["code"] == "policy_stale_revision"
    approve(actors, departmental, owner=actors.manager)
    assert decision(actors, departmental, "activate", 3).status_code == 200
    before = resolve(actors, day, **delegated).json()
    assert before["selected"]["id"] == departmental
    assert before["selected"]["payload"]["budget"] == 5
    assert before["lower_precedence"] == [{"id": university, "priority": 10}]
    assert resolve(actors, day).json()["selected"]["payload"]["budget"] == 0
    assert resolve(actors, day - timedelta(days=1), **delegated).json()["status"] == "unresolved"

    cutoff = day + timedelta(days=5)
    replacement = create(
        actors,
        {
            **stricter,
            "previous_id": departmental,
            "starts_on": cutoff.isoformat(),
            "payload": {"budget": 0, "eligible_constraints": []},
        },
    )
    approve(actors, replacement)
    assert decision(actors, replacement, "activate", 3, replaces=departmental).status_code == 200
    assert (
        resolve(actors, cutoff - timedelta(days=1), **delegated).json()["selected"]["id"]
        == departmental
    )
    after = resolve(actors, cutoff, **delegated).json()["selected"]
    assert after["id"] == replacement
    assert after["version"] == 3 and after["series_id"] == conflict
    old = actors.reviewer.get(f"{actors.path}/{departmental}").json()
    assert old["history"][-1]["replacement_id"] == replacement
    assert old["payload"]["budget"] == before["selected"]["payload"]["budget"] == 5


def test_scopes_and_approved_authority(
    actors: Actors, environment: tuple[Database, Settings], monkeypatch: pytest.MonkeyPatch
) -> None:
    database, _ = environment
    another = seed_academics(database, "demo-policy-other-" + uuid4().hex[:8])
    body = draft(actors)
    assert actors.platform.post(actors.path, json=body).status_code == 404
    assert actors.manager.post(actors.path, json=body).status_code == 404
    assert (
        actors.owner.post(
            actors.path.replace(str(actors.tenant), str(another)), json=body
        ).status_code
        == 404
    )
    assert (
        actors.owner.post(
            actors.path, json={**body, "approver_id": actors.membership(actors.owner)}
        ).status_code
        == 422
    )
    assert (
        actors.owner.post(
            actors.path,
            json={**body, "scope": {"department_id": str(demo_id(another, "department"))}},
        ).status_code
        == 404
    )
    assert (
        actors.owner.post(
            actors.path,
            json={
                **body,
                "scope": {
                    "faculty_id": str(demo_id(actors.tenant, "faculty")),
                    "department_id": str(demo_id(actors.tenant, "department")),
                },
            },
        ).status_code
        == 422
    )

    scoped = {
        "program_id": str(demo_id(actors.tenant, "program")),
        "semester_id": str(demo_id(actors.tenant, "semester")),
    }
    version = create(
        actors,
        {
            **body,
            "scope": scoped,
            "starts_on": START.isoformat(),
            "ends_before": (END + timedelta(days=1)).isoformat(),
        },
        actors.manager,
    )
    listing = actors.manager.get(actors.path, params=scoped)
    assert listing.status_code == 200, listing.text
    assert [row["id"] for row in listing.json()] == [version]
    assert decision(actors, version, "submit", 1, actor=actors.manager).status_code == 200
    assert decision(actors, version, "reject", 2, actor=actors.manager).status_code == 404
    denied = decision(actors, version, "reject", 2)
    assert denied.status_code == 200, denied.text
    assert denied.json()["status"] == "rejected"
    assert decision(actors, version, "activate", 3).status_code == 409
    assert (
        resolve(actors, END + timedelta(days=1), **scoped).json()["code"]
        == "policy_outside_semester"
    )

    class TermClock(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> "TermClock":
            return cls.combine(START, datetime.min.time(), UTC)

    monkeypatch.setattr(institutional_policies, "datetime", TermClock)
    revised = create(
        actors,
        {
            **body,
            "scope": scoped,
            "starts_on": START.isoformat(),
            "ends_before": (END + timedelta(days=1)).isoformat(),
            "previous_id": version,
        },
        actors.manager,
    )
    approve(actors, revised, owner=actors.manager)
    activated = decision(actors, revised, "activate", 3)
    assert activated.status_code == 200, activated.text
    assert resolve(actors, START, **scoped).json()["selected"]["id"] == revised
    assert resolve(actors, END, **scoped).json()["selected"]["id"] == revised
    assert resolve(actors, END, program_id=scoped["program_id"]).json()["status"] == "unresolved"


def test_resolution_blocks_equal_precedence_after_hierarchy_changes(
    actors: Actors, environment: tuple[Database, Settings]
) -> None:
    database, _ = environment
    other_faculty = uuid4()
    department_id = demo_id(actors.tenant, "department")
    with database.tenant_transaction(actors.tenant) as session:
        session.add(
            Faculty(
                id=other_faculty,
                tenant_id=actors.tenant,
                code="ALT",
                name="Synthetic other faculty",
            )
        )
    body = draft(actors)
    for selectors in ({"faculty_id": str(other_faculty)}, {"department_id": str(department_id)}):
        key = create(actors, {**body, "scope": selectors})
        approve(actors, key)
        activated = decision(actors, key, "activate", 3)
        assert activated.status_code == 200, activated.text
    assert resolve(actors, body["starts_on"], department_id=str(department_id)).status_code == 200
    with database.tenant_transaction(actors.tenant) as session:
        department = session.get(Department, department_id)
        assert department is not None
        department.faculty_id = other_faculty
    result = resolve(actors, body["starts_on"], department_id=str(department_id))
    assert result.status_code == 409 and result.json()["code"] == "policy_precedence_conflict"


def test_budget_payload_rejects_non_integer_or_out_of_range(actors: Actors) -> None:
    body = draft(actors)
    for value in [-1, 6, True, 1.5, "3"]:
        response = actors.owner.post(
            actors.path,
            json={**body, "payload": {"budget": value, "eligible_constraints": ["test_key"]}},
        )
        assert response.status_code == 422, response.text
