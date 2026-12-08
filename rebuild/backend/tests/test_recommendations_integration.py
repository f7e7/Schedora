import os
from datetime import UTC, datetime, timedelta, tzinfo
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from test_academics_integration import migrated_database as migrated_database
from test_calendar_integration import create
from test_identity_integration import environment as environment
from test_management_integration import root
from test_policies_integration import Actors, approve, decision, draft
from test_policies_integration import actors as actors
from test_policies_integration import create as policy
from test_rule_integration import key
from test_schedule_integration import build_semester, route

from schedora.academics import course_merges
from schedora.academics.recommendation_models import AppliedSectionMerge, CourseMergeProposal
from schedora.academics.schedule_contract import Snapshot
from schedora.academics.seed import END, START
from schedora.academics.validation import InputError
from schedora.config import Settings
from schedora.database import Database
from schedora.identity.auth import Principal

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("SCHEDORA_RUN_ACADEMIC_INTEGRATION") != "1",
        reason="requires an isolated PostgreSQL test server",
    ),
]


def test_scoped_correction_is_verified_and_persisted(
    actors: Actors,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    build_semester(actors, monkeypatch)
    base = route(actors)
    snap = actors.owner.post(base + "/snapshots")
    assert snap.status_code == 201, snap.text
    data = snap.json()
    snapshot = Snapshot.model_validate(data["inputs"])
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
    for placement in placements[:2]:
        placement["space_id"] = str(uuid4())
    revision = actors.owner.post(
        f"{base}/snapshots/{data['id']}/validate", json={"placements": placements}
    )
    assert revision.status_code == 201, revision.text
    uri = f"{base}/revisions/{revision.json()['id']}/corrections"
    assert actors.manager.post(uri, json={}).status_code == 404
    corrected = actors.owner.post(uri, json={"grid_minutes": 60})
    assert corrected.status_code == 201, corrected.text
    item = corrected.json()
    report = item["evidence"]
    assert report["minimum_proven"] and report["cost"] == report["lower_bound"] == 2, report
    assert report["validation"]["valid"] and report["validation"]["complete"]
    saved = actors.owner.get(f"{base}/corrections/{item['id']}")
    assert saved.json() == item
    assert actors.manager.get(f"{base}/corrections/{item['id']}").status_code == 404


def test_merge_policy_approval_stale_rollback_and_historical_snapshot(
    actors: Actors,
    environment: tuple[Database, Settings],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    build_semester(actors, monkeypatch)
    base, admin = route(actors), root(actors.tenant)
    term = key(actors, "semester")

    class BeforeClasses(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> "BeforeClasses":
            return cls.combine(START, datetime.min.time(), UTC)

    monkeypatch.setattr(course_merges, "datetime", BeforeClasses)
    pairs = []
    for label, hour in (("MERGE-A", 8), ("MERGE-B", 9)):
        section = create(
            actors.owner,
            admin,
            "sections",
            semester_id=term,
            offering_id=key(actors, "offering"),
            code=label,
            capacity=10,
        )
        component = create(
            actors.owner,
            admin,
            "session_components",
            semester_id=term,
            section_id=section,
            code="MERGE",
            kind="theory",
            required_contact_minutes=60,
        )
        assignment = create(
            actors.owner,
            admin,
            "teaching_assignments",
            semester_id=term,
            component_id=component,
            professor_id=key(actors, "professor"),
            employment_id=key(actors, "employment"),
        )
        create(
            actors.owner,
            admin,
            "workload_allocations",
            semester_id=term,
            assignment_id=assignment,
            credits="1",
            basis="Synthetic workload",
        )
        create(
            actors.owner,
            admin,
            "recurring_sessions",
            semester_id=term,
            calendar_id=key(actors, "calendar"),
            component_id=component,
            code=label,
            pattern="once",
            specific_date=START.isoformat(),
            local_start=f"{hour:02}:30",
            planned_minutes=60,
        )
        pairs.append((section, component))
    (source, omitted), (target, recipient) = pairs
    create(
        actors.owner,
        admin,
        "enrollments",
        semester_id=term,
        section_id=source,
        student_id=key(actors, "student"),
    )
    calendar = f"{admin}/calendars/{key(actors, 'calendar')}/occurrences"
    preview = actors.owner.get(calendar + "/preview").json()
    generated = actors.owner.post(
        calendar + "/generate", json={"fingerprint": preview["fingerprint"]}
    )
    assert generated.status_code == 200, generated.text
    old = actors.owner.post(base + "/snapshots")
    assert old.status_code == 201, old.text

    url = base + "/course-merges"
    payload = {"source_section_id": source, "target_section_id": target}
    assert actors.manager.post(url, json=payload).status_code == 409
    reviewer = actors.reviewer.get("/api/v1/auth/session").json()["account_id"]
    merge_policy = policy(
        actors,
        draft(
            actors,
            category="course_merge",
            starts_on=START.isoformat(),
            ends_before=(END + timedelta(days=1)).isoformat(),
            payload={
                "allow_equivalent_courses": False,
                "maximum_source_enrollment": 1,
                "additional_approver_ids": [reviewer],
            },
        ),
    )
    approve(actors, merge_policy)
    activated = decision(actors, merge_policy, "activate", 3)
    assert activated.status_code == 200, activated.text

    candidates = actors.manager.get(url + "/candidates", params={"source_section_id": source})
    assert candidates.status_code == 200, candidates.text
    assert {row["target_section_id"] for row in candidates.json()["eligible"]} == {target}
    database, settings = environment
    runtime = Database(settings.connection_url())
    try:
        proposed = actors.manager.post(url, json=payload)
        assert proposed.status_code == 201, proposed.text
        rejected_path = f"{url}/{proposed.json()['id']}/decisions"
        assert (
            actors.owner.post(
                rejected_path,
                json={
                    "action": "approve",
                    "reason": "Synthetic",
                    "expected_revision": 1,
                },
            ).status_code
            == 404
        )
        assert (
            actors.manager.post(
                rejected_path,
                json={
                    "action": "reject",
                    "reason": "Synthetic",
                    "expected_revision": 1,
                },
            ).json()["status"]
            == "rejected"
        )

        stale = actors.manager.post(url, json=payload)
        assert stale.status_code == 201, stale.text
        change = actors.owner.patch(
            f"{admin}/catalogs/sections/{target}",
            json={
                "revision": 1,
                "values": {"capacity": 11},
            },
        )
        assert change.status_code == 200, change.text
        stale_decision = actors.manager.post(
            f"{url}/{stale.json()['id']}/decisions",
            json={
                "action": "approve",
                "reason": "Synthetic",
                "expected_revision": 1,
            },
        )
        assert stale_decision.json()["code"] == "stale_merge_inputs"

        proposed = actors.manager.post(url, json=payload)
        assert proposed.status_code == 201, proposed.text
        proposal_id = proposed.json()["id"]
        assert proposed.json()["evidence"]["combined_enrollment"] == 1
        path = f"{url}/{proposal_id}/decisions"
        with pytest.raises(DBAPIError), runtime.tenant_transaction(actors.tenant) as tx:
            tx.execute(
                text("""
                INSERT INTO applied_section_merges
                   (id, tenant_id, semester_id, source_id, target_id, proposal_id)
                VALUES (gen_random_uuid(), :tenant, :term, :source, :target, :proposal)
                """),
                {
                    "tenant": actors.tenant,
                    "term": UUID(term),
                    "source": UUID(source),
                    "target": UUID(target),
                    "proposal": UUID(proposal_id),
                },
            )
        pending = actors.manager.post(
            path,
            json={
                "action": "approve",
                "reason": "Synthetic",
                "expected_revision": 1,
            },
        )
        assert pending.status_code == 200 and pending.json()["status"] == "pending", pending.text
        with database.tenant_transaction(actors.tenant) as tx:
            assert tx.scalar(select(AppliedSectionMerge)) is None
        duplicate = actors.manager.post(
            path,
            json={
                "action": "approve",
                "reason": "Synthetic duplicate",
                "expected_revision": 2,
            },
        )
        assert duplicate.status_code == 409
        apply_merge = course_merges.CourseMerges._apply

        def fail_after_staging(*args: object) -> None:
            session, proposal, principal, events = args
            assert isinstance(session, Session) and isinstance(proposal, CourseMergeProposal)
            assert isinstance(principal, Principal) and isinstance(events, list)
            apply_merge(session, proposal, principal, events)
            session.flush()
            raise InputError(409, "synthetic_after_apply")

        with monkeypatch.context() as patch:
            patch.setattr(course_merges.CourseMerges, "_apply", staticmethod(fail_after_staging))
            failed = actors.reviewer.post(
                path,
                json={"action": "approve", "reason": "Synthetic", "expected_revision": 2},
            )
            assert failed.json()["code"] == "synthetic_after_apply"
        persisted = actors.manager.get(f"{url}/{proposal_id}").json()
        assert persisted["revision"] == 2 and persisted["status"] == "pending"
        with database.tenant_transaction(actors.tenant) as tx:
            assert tx.scalar(select(AppliedSectionMerge)) is None
        final = actors.reviewer.post(
            path,
            json={
                "action": "approve",
                "reason": "Synthetic",
                "expected_revision": 2,
            },
        )
        assert final.status_code == 200 and final.json()["status"] == "applied", final.text
        assert (
            actors.reviewer.post(
                path,
                json={
                    "action": "approve",
                    "reason": "Synthetic replay",
                    "expected_revision": 2,
                },
            ).status_code
            == 409
        )
        refreshed = actors.owner.post(base + "/snapshots")
        assert refreshed.status_code == 201, refreshed.text
        by_id = {row["id"]: row for row in refreshed.json()["inputs"]["components"]}
        assert omitted not in by_id and by_id[recipient]["students"] == [key(actors, "student")]
        assert actors.owner.get(f"{base}/snapshots/{old.json()['id']}").json() == old.json()
        assert actors.owner.get(f"{admin}/catalogs/sections/{source}").status_code == 200
        other_department = create(
            actors.owner,
            admin,
            "departments",
            faculty_id=key(actors, "faculty"),
            code="MERGE-OTHER",
            name="Synthetic",
        )
        other_course = create(
            actors.owner,
            admin,
            "courses",
            department_id=other_department,
            code="OTHER",
            title="Synthetic",
            academic_credits="1",
        )
        other_offering = create(
            actors.owner,
            admin,
            "offerings",
            semester_id=term,
            department_id=other_department,
            campus_id=key(actors, "campus"),
            course_id=other_course,
            code="OTHER",
        )
        other_section = create(
            actors.owner,
            admin,
            "sections",
            semester_id=term,
            offering_id=other_offering,
            code="OTHER",
            capacity=10,
        )
        foreign_pair = {"source_section_id": source, "target_section_id": other_section}
        assert actors.manager.post(url, json=foreign_pair).status_code == 404
        held = actors.owner.post(url, json=foreign_pair)
        assert held.json()["code"] == "cross_department_merge_governance_unresolved"
    finally:
        runtime.close()
