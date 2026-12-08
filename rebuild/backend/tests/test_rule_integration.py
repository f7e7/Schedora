import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta, tzinfo
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from test_academics_integration import migrated_database as migrated_database
from test_identity_integration import PREFIX
from test_identity_integration import environment as environment
from test_policies_integration import Actors, approve, decision, draft
from test_policies_integration import actors as actors
from test_policies_integration import create as create_policy

from schedora.academics import institutional_policies
from schedora.academics.management_models import AcademicChange
from schedora.academics.rules import RuleInput, evaluate
from schedora.academics.seed import END, START, demo_id, seed_academics
from schedora.config import Settings
from schedora.database import Database

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("SCHEDORA_RUN_ACADEMIC_INTEGRATION") != "1",
        reason="requires an isolated PostgreSQL test server",
    ),
]


def key(actors: Actors, name: str) -> str:
    return str(demo_id(actors.tenant, name))


def admin(actors: Actors) -> str:
    return f"{PREFIX}/universities/{actors.tenant}/admin"


def program_term(actors: Actors, program: str | None = None) -> str:
    selected = program or key(actors, "program")
    return f"{admin(actors)}/programs/{selected}/semesters/{key(actors, 'semester')}"


def create(actors: Actors, catalog: str, **values: object) -> str:
    result = actors.owner.post(f"{admin(actors)}/catalogs/{catalog}", json={"values": values})
    assert result.status_code == 201, result.text
    return str(result.json()["id"])


def test_hierarchy_and_invalid_term_boundaries(
    actors: Actors, environment: tuple[Database, Settings]
) -> None:
    for catalog, name in (
        ("universities", None),
        ("campuses", "campus"),
        ("faculties", "faculty"),
        ("departments", "department"),
        ("educational_groups", "educational-group"),
        ("degree_levels", "level"),
        ("academic_programs", "program"),
        ("academic_years", "year"),
        ("semesters", "semester"),
        ("admission_cohorts", "cohort"),
        ("curriculum_versions", "curriculum"),
    ):
        identifier = key(actors, name) if name else str(actors.tenant)
        result = actors.owner.get(f"{admin(actors)}/catalogs/{catalog}/{identifier}")
        assert result.status_code == 200 and result.json()["id"] == identifier, result.text

    database, _ = environment
    other = seed_academics(database, "demo-rule-other-" + uuid4().hex[:8])
    invalid = actors.owner.post(
        f"{admin(actors)}/catalogs/departments",
        json={
            "values": {
                "faculty_id": str(demo_id(other, "faculty")),
                "code": "BAD",
                "name": "Synthetic",
            }
        },
    )
    assert invalid.status_code == 422
    department = create(
        actors, "departments", faculty_id=key(actors, "faculty"), code="TWO", name="Synthetic"
    )
    invalid = actors.owner.post(
        f"{admin(actors)}/catalogs/academic_programs",
        json={
            "values": {
                "department_id": department,
                "educational_group_id": key(actors, "educational-group"),
                "degree_level_id": key(actors, "level"),
                "code": "BAD",
                "name": "Synthetic",
            }
        },
    )
    assert invalid.status_code == 422
    invalid = actors.owner.post(
        f"{admin(actors)}/catalogs/semesters",
        json={
            "values": {
                "academic_year_id": key(actors, "year"),
                "code": "BAD",
                "starts_on": "2026-07-31",
                "ends_on": END.isoformat(),
            }
        },
    )
    assert invalid.status_code == 422 and invalid.json()["code"] == "semester_outside_year"


def test_two_pinned_cohorts_share_no_rules_and_capture_approved_policy(
    actors: Actors, monkeypatch: pytest.MonkeyPatch
) -> None:
    version = create(
        actors,
        "curriculum_versions",
        program_id=key(actors, "program"),
        sequence=2,
        effective_on=START.isoformat(),
        title="Synthetic revision",
    )
    source = key(actors, "course")
    related = key(actors, "companion-course")
    create(
        actors,
        "curriculum_courses",
        curriculum_version_id=version,
        course_id=source,
        requirement_kind="required",
    )
    for kind in ("prerequisite", "corequisite", "equivalency"):
        create(
            actors,
            "course_relationships",
            curriculum_version_id=version,
            course_id=source,
            related_course_id=related,
            kind=kind,
        )
    invalid = actors.owner.post(
        f"{admin(actors)}/catalogs/course_relationships",
        json={
            "values": {
                "curriculum_version_id": version,
                "course_id": source,
                "related_course_id": source,
                "kind": "corequisite",
            }
        },
    )
    assert invalid.status_code == 422 and invalid.json()["code"] == "self_course_relationship"
    cohort = create(
        actors,
        "admission_cohorts",
        program_id=key(actors, "program"),
        curriculum_version_id=version,
        entry_year_id=key(actors, "year"),
        code="B",
    )
    protected = actors.owner.patch(
        f"{admin(actors)}/catalogs/curriculum_versions/{version}",
        json={"revision": 1, "values": {"title": "Changed"}},
    )
    assert protected.status_code == 409 and protected.json()["code"] == "pinned_curriculum"
    create(
        actors,
        "curriculum_versions",
        program_id=key(actors, "program"),
        sequence=3,
        effective_on=START.isoformat(),
        title="Current unpinned revision",
    )

    class FixtureClock(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> "FixtureClock":
            return cls.combine(START, datetime.min.time(), UTC)

    monkeypatch.setattr(institutional_policies, "datetime", FixtureClock)
    policy = create_policy(
        actors,
        draft(
            actors,
            category="workload",
            starts_on=START.isoformat(),
            ends_before=(END + timedelta(days=1)).isoformat(),
            payload={"synthetic_units": "test_only"},
        ),
    )
    approve(actors, policy)
    endpoint = program_term(actors) + "/rule-evaluation"
    params = {"cohort_id": cohort, "on": START.isoformat()}
    before = actors.manager.get(endpoint, params=params)
    assert before.status_code == 200, before.text
    assert any(item["result"] == "unresolved" for item in before.json()["findings"])
    active = decision(actors, policy, "activate", 3)
    assert active.status_code == 200, active.text
    result = actors.manager.get(endpoint, params=params)
    assert result.status_code == 200, result.text
    payload = result.json()
    assert payload["inputs"]["curriculum"]["id"] == version
    assert {
        item["evidence"]["kind"]
        for item in payload["findings"]
        if item["rule_id"] == "curriculum.relationship"
    } == {"prerequisite", "corequisite", "equivalency"}
    policy_result = next(
        item
        for item in payload["findings"]
        if item["rule_id"] == "policy.effective" and item["evidence"]["category"] == "workload"
    )
    assert policy_result["policy"]["id"] == policy
    assert policy_result["policy"]["activation_id"] == active.json()["history"][-1]["id"]
    replay = evaluate(RuleInput.model_validate(payload["inputs"]))
    assert [row.model_dump(mode="json") for row in replay] == payload["findings"]
    assert any(item["result"] == "qualified" for item in payload["findings"])
    old = actors.manager.get(endpoint, params={**params, "cohort_id": key(actors, "cohort")}).json()
    assert old["inputs"]["curriculum"]["id"] == key(actors, "curriculum")
    assert old["inputs"]["relationships"] == []
    invalid = actors.manager.get(
        endpoint, params={**params, "on": (END + timedelta(days=1)).isoformat()}
    ).json()
    assert invalid["findings"][0]["blocking"]


def test_department_group_count_audit_and_transactional_reconciliation(
    actors: Actors, environment: tuple[Database, Settings]
) -> None:
    endpoint = program_term(actors) + "/group-count"
    body = {"desired_count": 2, "expected_revision": 0}
    assert actors.owner.put(endpoint, json=body).status_code == 404
    assert actors.manager.get(endpoint).json()["status"] == "unconfigured"
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(
            pool.map(lambda _: actors.manager.put(endpoint, json=body).status_code, range(2))
        ) == [200, 409]
    mismatch = actors.manager.get(endpoint).json()
    assert mismatch["status"] == "different" and mismatch["actual_count"] == 1
    bad = actors.manager.put(
        endpoint,
        json={
            "expected_revision": 1,
            "desired_count": 3,
            "reconcile": {
                "create": [
                    {"code": "NEW", "name": "Synthetic"},
                    {"code": "G1", "name": "Duplicate"},
                ]
            },
        },
    )
    assert bad.status_code == 409
    assert actors.manager.get(endpoint).json() == mismatch
    good = actors.manager.put(
        endpoint,
        json={
            "expected_revision": 1,
            "desired_count": 2,
            "reconcile": {"create": [{"code": "NEW", "name": "Synthetic"}]},
        },
    )
    assert good.status_code == 200, good.text
    assert good.json()["status"] == "matched" and good.json()["revision"] == 2

    department = create(
        actors, "departments", faculty_id=key(actors, "faculty"), code="TWO", name="Synthetic"
    )
    elsewhere = create(
        actors,
        "academic_programs",
        department_id=department,
        degree_level_id=key(actors, "level"),
        code="ZZ",
        name="Synthetic",
    )
    restricted = program_term(actors, elsewhere) + "/group-count"
    assert actors.manager.get(restricted).status_code == 404
    assert actors.manager.put(restricted, json=body).status_code == 404
    database, _ = environment
    with database.tenant_transaction(actors.tenant) as session:
        audits = list(
            session.scalars(
                select(AcademicChange)
                .where(
                    AcademicChange.record_id == UUID(good.json()["id"]),
                )
                .order_by(AcademicChange.record_revision)
            )
        )
        assert [event.record_revision for event in audits] == [1, 2]
