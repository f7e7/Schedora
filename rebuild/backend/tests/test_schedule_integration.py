import os
from datetime import UTC, datetime, timedelta, tzinfo
from uuid import uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from test_academics_integration import migrated_database as migrated_database
from test_calendar_integration import create
from test_identity_integration import address, client, enroll
from test_identity_integration import environment as environment
from test_management_integration import root
from test_policies_integration import Actors, approve, decision, draft
from test_policies_integration import actors as actors
from test_policies_integration import create as create_policy
from test_rule_integration import key

from schedora.academics import institutional_policies
from schedora.academics.schedule_contract import Snapshot
from schedora.academics.schedule_models import SemesterSnapshot
from schedora.academics.seed import END, START, seed_academics
from schedora.config import Settings
from schedora.database import Database

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("SCHEDORA_RUN_ACADEMIC_INTEGRATION") != "1",
        reason="requires an isolated PostgreSQL test server",
    ),
]


def route(actors: Actors) -> str:
    return f"/api/v1/universities/{actors.tenant}/semesters/{key(actors, 'semester')}/scheduling"


def build_semester(actors: Actors, monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    admin, base = actors.owner, root(actors.tenant)
    term, component = key(actors, "semester"), key(actors, "component")
    response = admin.patch(
        f"{base}/catalogs/session_components/{component}",
        json={
            "revision": 1,
            "values": {"required_contact_minutes": 120},
        },
    )
    assert response.status_code == 200, response.text
    for hour, kind in enumerate(("theory", "practical", "workshop", "hybrid"), start=13):
        component_id = create(
            admin,
            base,
            "session_components",
            semester_id=term,
            section_id=key(actors, "section"),
            code=kind.upper(),
            kind=kind,
            required_contact_minutes=120 if kind == "workshop" else 60,
        )
        create(
            admin,
            base,
            "professor_qualifications",
            course_id=key(actors, "course"),
            professor_id=key(actors, "professor"),
            component_kind=kind,
            valid_from=START.isoformat(),
        )
        assignment = create(
            admin,
            base,
            "teaching_assignments",
            semester_id=term,
            component_id=component_id,
            professor_id=key(actors, "professor"),
            employment_id=key(actors, "employment"),
        )
        create(
            admin,
            base,
            "workload_allocations",
            semester_id=term,
            assignment_id=assignment,
            credits="1",
            basis="Synthetic approved workload",
        )
        create(
            admin,
            base,
            "recurring_sessions",
            semester_id=term,
            calendar_id=key(actors, "calendar"),
            component_id=component_id,
            code=kind.upper(),
            pattern="once",
            specific_date=START.isoformat(),
            local_start=f"{hour}:30",
            planned_minutes=60,
        )
        if kind == "workshop":
            create(
                admin,
                base,
                "calendar_days",
                semester_id=term,
                calendar_id=key(actors, "calendar"),
                academic_date=END.isoformat(),
                kind="makeup",
            )
            create(
                admin,
                base,
                "recurring_sessions",
                semester_id=term,
                calendar_id=key(actors, "calendar"),
                component_id=component_id,
                code="WORKSHOP-LATE",
                pattern="once",
                specific_date=END.isoformat(),
                local_start="12:00",
                planned_minutes=60,
            )
    calendars = f"{base}/calendars/{key(actors, 'calendar')}/occurrences"
    preview = admin.get(calendars + "/preview")
    assert preview.status_code == 200 and not preview.json()["problems"], preview.text
    built = admin.post(calendars + "/generate", json={"fingerprint": preview.json()["fingerprint"]})
    assert built.status_code == 200 and built.json()["created"] == 5, built.text

    class SemesterClock(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> "SemesterClock":
            return cls.combine(START, datetime.min.time(), UTC)

    monkeypatch.setattr(institutional_policies, "datetime", SemesterClock)
    policies = {}
    for category, payload in (
        ("workload", {"schema_version": 1, "max_credits": "5.5", "mode": "allocated"}),
        ("resource_intervals", {"schema_version": 1, "setup_minutes": 0, "travel": []}),
        ("constraints", {"schema_version": 1, "instructor_unavailability": "hard"}),
    ):
        policy = create_policy(
            actors,
            draft(
                actors,
                category=category,
                starts_on=START.isoformat(),
                ends_before=(END + timedelta(days=1)).isoformat(),
                payload=payload,
            ),
        )
        approve(actors, policy)
        activated = decision(actors, policy, "activate", 3)
        assert activated.status_code == 200, activated.text
        policies[category] = policy
    return policies


def test_full_term_round_trip_immutable_replay_and_adversarial_validation(
    actors: Actors,
    environment: tuple[Database, Settings],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    base = route(actors)
    assert actors.owner.post(base + "/snapshots").status_code == 422
    policies = build_semester(actors, monkeypatch)
    captured = actors.owner.post(base + "/snapshots")
    assert captured.status_code == 201, captured.text
    content = captured.json()
    snapshot = Snapshot.model_validate(content["inputs"])
    assert snapshot.digest() == content["digest"]
    assert {str(p.id) for p in snapshot.policies} == set(policies.values())
    assert {c.kind for c in snapshot.components} == {
        "theory",
        "practical",
        "laboratory",
        "workshop",
        "hybrid",
    }
    assert len(snapshot.obligations) == 6
    assert {row.academic_date for row in snapshot.obligations} == {START, END}
    assert {r["revision"] for r in snapshot.records["teaching_occurrences"]} == {1}
    assert "display_name" not in snapshot.records["students"][0]
    assert actors.owner.post(base + "/snapshots").json()["id"] == content["id"]
    assert actors.manager.get(f"{base}/snapshots/{content['id']}").status_code == 404
    database, _ = environment
    other = seed_academics(database, "demo-snapshot-other-" + uuid4().hex[:6])
    assert (
        actors.owner.get(
            f"{base.replace(str(actors.tenant), str(other))}/snapshots/{content['id']}"
        ).status_code
        == 404
    )

    kinds = {row.id: row.kind for row in snapshot.components}
    spaces = {row.kind: str(row.id) for row in snapshot.spaces}
    placements = [
        {
            "occurrence_id": str(o.id),
            "space_id": spaces.get(kinds[o.component_id], spaces["classroom"]),
            "starts_at": o.starts_at.isoformat(),
            "ends_at": o.ends_at.isoformat(),
        }
        for o in snapshot.obligations
    ]
    validate = f"{base}/snapshots/{content['id']}/validate"
    accepted = actors.owner.post(validate, json={"placements": placements})
    assert accepted.status_code == 201, accepted.text
    revision = accepted.json()
    assert revision["validation"]["valid"] and revision["validation"]["complete"]
    assert revision["validation"]["snapshot_digest"] == content["digest"]
    fake = actors.owner.post(
        validate,
        json={
            "placements": [
                {**placements[0], "space_id": str(uuid4())},
            ],
            "feasible": True,
        },
    )
    assert fake.status_code == 201, fake.text
    assert not fake.json()["validation"]["valid"] and not fake.json()["validation"]["complete"]

    selected = placements[0]
    lock = actors.owner.post(
        base + "/locks",
        json={
            "revision_id": revision["id"],
            "occurrence_id": selected["occurrence_id"],
            "lock_time": True,
            "lock_room": True,
        },
    )
    assert lock.status_code == 201, lock.text
    updated = actors.owner.post(base + "/snapshots")
    assert updated.status_code == 201, updated.text
    assert updated.json()["digest"] != content["digest"]
    assert updated.json()["inputs"]["locks"][0]["revision_id"] == revision["id"]
    blocked = actors.owner.post(
        f"{base}/snapshots/{updated.json()['id']}/validate",
        json={
            "placements": [{**selected, "space_id": str(uuid4())}, *placements[1:]],
            "feasible": True,
        },
    )
    assert "lock_room" in {row["code"] for row in blocked.json()["validation"]["hard_violations"]}

    with pytest.raises(DBAPIError), database.tenant_transaction(actors.tenant) as session:
        session.execute(
            text("UPDATE semester_snapshots SET digest = 'forged' WHERE id = :id"),
            {"id": content["id"]},
        )
    with pytest.raises(DBAPIError), database.tenant_transaction(actors.tenant) as session:
        session.execute(
            text("DELETE FROM schedule_revisions WHERE id = :id"), {"id": revision["id"]}
        )

    changed = actors.owner.patch(
        f"{root(actors.tenant)}/catalogs/courses/{key(actors, 'course')}",
        json={"revision": 1, "values": {"title": "Synthetic course revision"}},
    )
    assert changed.status_code == 200, changed.text
    recapture = actors.owner.post(base + "/snapshots").json()
    assert recapture["digest"] != updated.json()["digest"]
    pinned = actors.owner.get(f"{base}/snapshots/{content['id']}").json()
    assert pinned["inputs"] == content["inputs"]
    assert (
        actors.owner.post(validate, json={"placements": placements}).json()["validation"]
        == revision["validation"]
    )


def test_availability_self_service_revision_and_scoped_projection(
    actors: Actors,
    environment: tuple[Database, Settings],
) -> None:
    database, settings = environment
    mailbox = actors.mailbox
    endpoint = route(actors)
    own = endpoint + "/me/availability"
    assignment = endpoint + f"/assignments/{key(actors, 'assignment')}/availability"
    assert actors.owner.get(own).status_code == 404
    other_department = create(
        actors.owner,
        root(actors.tenant),
        "departments",
        faculty_id=key(actors, "faculty"),
        code="OTHER",
        name="Synthetic",
    )
    with (
        client(settings, mailbox) as professor,
        client(settings, mailbox) as operator,
        client(settings, mailbox) as other,
    ):
        enroll(
            actors.owner,
            professor,
            mailbox,
            actors.tenant,
            address(),
            "professor",
            professor_id=key(actors, "professor"),
        )
        enroll(
            actors.owner,
            operator,
            mailbox,
            actors.tenant,
            address(),
            "scheduling_operator",
            department_id=key(actors, "department"),
        )
        enroll(
            actors.owner,
            other,
            mailbox,
            actors.tenant,
            address(),
            "scheduling_operator",
            department_id=other_department,
        )
        empty = professor.get(own)
        assert empty.status_code == 200 and empty.json()["windows"] == [], empty.text
        body = {
            "expected_digest": empty.json()["digest"],
            "windows": [
                {
                    "kind": "preferred",
                    "starts_at": "2026-09-07T08:00:00Z",
                    "ends_at": "2026-09-07T09:00:00Z",
                },
                {
                    "kind": "unavailable",
                    "starts_at": "2026-09-07T09:00:00Z",
                    "ends_at": "2026-09-07T10:00:00Z",
                },
            ],
        }
        assert professor.put(own, json={**body, "professor_id": str(uuid4())}).status_code == 422
        assert operator.put(own, json=body).status_code == 404
        stored = professor.put(own, json=body)
        assert stored.status_code == 200 and len(stored.json()["windows"]) == 2, stored.text
        assert professor.put(own, json=body).status_code == 409
        assert operator.get(assignment).json()["windows"] == stored.json()["windows"]
        assert other.get(assignment).status_code == 404
        assert operator.post(endpoint + "/snapshots").status_code == 404

    runtime = Database(settings.connection_url())
    try:
        with runtime.sessions.begin() as session:
            assert list(session.scalars(select(SemesterSnapshot))) == []
    finally:
        runtime.close()
