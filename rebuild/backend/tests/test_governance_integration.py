import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from time import monotonic
from uuid import UUID

import pytest
from ortools.sat.python import cp_model
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from test_academics_integration import migrated_database as migrated_database
from test_calendar_integration import create
from test_identity_integration import address, client, enroll
from test_identity_integration import environment as environment
from test_management_integration import root
from test_policies_integration import Actors
from test_policies_integration import actors as actors
from test_rule_integration import key
from test_schedule_integration import build_semester, route

from schedora.academics.cp_scheduler import ORTOOLS_VERSION, SemesterModel
from schedora.academics.lexicographic import digest_model, solve_model
from schedora.academics.scenario_repair import fixed_score
from schedora.academics.schedule_contract import Candidate, Placement, Snapshot
from schedora.academics.schedule_models import ScheduleRevision
from schedora.academics.schedule_validator import validate
from schedora.academics.seed import START
from schedora.academics.solver_contract import OptimizationConfig, SolverConfig
from schedora.academics.solver_models import SchedulingAlternative, SchedulingJob
from schedora.config import Settings
from schedora.database import Database

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("SCHEDORA_RUN_ACADEMIC_INTEGRATION") != "1",
        reason="requires an isolated PostgreSQL test server",
    ),
]


def second_department(actors: Actors, monkeypatch: pytest.MonkeyPatch) -> tuple[str, str, str]:
    build_semester(actors, monkeypatch)
    admin = root(actors.tenant)
    owner = actors.owner
    term = key(actors, "semester")
    dept = create(
        owner,
        admin,
        "departments",
        faculty_id=key(actors, "faculty"),
        code="SYN-B",
        name="Synthetic second department",
    )
    course = create(
        owner,
        admin,
        "courses",
        department_id=dept,
        code="SYN-B",
        title="Synthetic second course",
        academic_credits="1",
    )
    offering = create(
        owner,
        admin,
        "offerings",
        department_id=dept,
        semester_id=term,
        course_id=course,
        campus_id=key(actors, "campus"),
        code="SYN-B",
    )
    section = create(
        owner, admin, "sections", semester_id=term, offering_id=offering, code="SYN-B", capacity=8
    )
    component = create(
        owner,
        admin,
        "session_components",
        semester_id=term,
        section_id=section,
        code="SYN-B",
        kind="theory",
        required_contact_minutes=60,
    )
    professor = create(
        owner, admin, "professors", code="SYN-B", display_name="Synthetic Instructor"
    )
    employment = create(
        owner,
        admin,
        "professor_employments",
        department_id=dept,
        professor_id=professor,
        employment_type_id=key(actors, "employment-type"),
        starts_on=START.isoformat(),
    )
    create(
        owner,
        admin,
        "professor_qualifications",
        course_id=course,
        professor_id=professor,
        component_kind="theory",
        valid_from=START.isoformat(),
    )
    assignment = create(
        owner,
        admin,
        "teaching_assignments",
        semester_id=term,
        component_id=component,
        professor_id=professor,
        employment_id=employment,
    )
    create(
        owner,
        admin,
        "workload_allocations",
        semester_id=term,
        assignment_id=assignment,
        credits="1",
        basis="Synthetic allocated credit",
    )
    create(
        owner,
        admin,
        "recurring_sessions",
        semester_id=term,
        calendar_id=key(actors, "calendar"),
        component_id=component,
        code="SYN-B",
        pattern="once",
        specific_date=START.isoformat(),
        local_start="08:30",
        planned_minutes=60,
    )
    original = owner.get(f"{admin}/catalogs/session_components").json()
    dept_a = next(
        item["id"]
        for item in original
        if item["code"] == "THEORY" and item["section_id"] == key(actors, "section")
    )
    resource = key(actors, "resource")
    limited = owner.patch(
        f"{admin}/catalogs/shared_resources/{resource}",
        json={"revision": 1, "values": {"quantity": 1}},
    )
    assert limited.status_code == 200, limited.text
    for item in (dept_a, component):
        create(
            owner,
            admin,
            "component_resources",
            semester_id=term,
            component_id=item,
            resource_id=resource,
            quantity=1,
        )
    calendar = f"{admin}/calendars/{key(actors, 'calendar')}/occurrences"
    preview = owner.get(calendar + "/preview").json()
    generated = owner.post(calendar + "/generate", json={"fingerprint": preview["fingerprint"]})
    assert generated.status_code == 200, generated.text
    return dept, dept_a, component


def fixture_options(
    actors: Actors,
    database: Database,
    snapshot_id: UUID,
    snapshot: Snapshot,
    dept_a: str,
    dept_b: str,
) -> tuple[UUID, list[SchedulingAlternative]]:
    settings = SolverConfig(grid_minutes=60, optimization=OptimizationConfig(alternatives=2))
    options: list[SchedulingAlternative] = []
    spaces = {row.kind: row.id for row in snapshot.spaces}
    kinds = {row.id: row.kind for row in snapshot.components}
    early = next(row.starts_at for row in snapshot.obligations if str(row.component_id) == dept_b)
    late = early + timedelta(hours=1)
    actor = UUID(actors.owner.get("/api/v1/auth/session").json()["account_id"])
    with database.tenant_transaction(actors.tenant) as tx:
        now = datetime.now(UTC)
        job = SchedulingJob(
            tenant_id=actors.tenant,
            semester_id=snapshot.semester_id,
            snapshot_id=snapshot_id,
            snapshot_digest=snapshot.digest(),
            actor_id=actor,
            idempotency_key="governance-pool",
            state="finished",
            attempts=1,
            created_at=now,
            started_at=now,
            completed_at=now,
            configuration=settings.model_dump(mode="json"),
            result={"outcome": "FEASIBLE", "solver_version": ORTOOLS_VERSION},
        )
        tx.add(job)
        tx.flush()
        for rank, (first, second) in enumerate(((late, early), (early, late)), 1):
            desired = {}
            for occurrence in snapshot.obligations:
                starts = {dept_a: first, dept_b: second}.get(
                    str(occurrence.component_id), occurrence.starts_at
                )
                space = (
                    spaces["laboratory"]
                    if str(occurrence.component_id) == dept_b
                    else spaces.get(kinds[occurrence.component_id], spaces["classroom"])
                )
                desired[occurrence.id] = Placement(
                    occurrence_id=occurrence.id,
                    space_id=space,
                    starts_at=starts,
                    ends_at=starts + (occurrence.ends_at - occurrence.starts_at),
                )
            model = SemesterModel(snapshot, settings, lambda: None)
            model.additional_starts = {key: place.starts_at for key, place in desired.items()}
            model.build()
            for choice in model.choices:
                if desired[choice.visit.id] != choice.visit.placement:
                    model.model.add(choice.selected == 0)
            solver, native = solve_model(model, monotonic() + 8)
            assert native == cp_model.OPTIMAL
            plans = [
                row.visit.placement for row in model.choices if solver.boolean_value(row.selected)
            ]
            valid = validate(snapshot, Candidate(placements=plans))
            assert valid.valid and valid.complete and valid.within_negotiable_budget
            revision = ScheduleRevision(
                tenant_id=actors.tenant,
                semester_id=snapshot.semester_id,
                snapshot_id=snapshot_id,
                actor_id=actor,
                created_at=now,
                placements=[p.model_dump(mode="json") for p in plans],
                validation=valid.model_dump(mode="json"),
            )
            tx.add(revision)
            tx.flush()
            score = fixed_score(snapshot, plans, snapshot_id, revision.id, settings)
            option = SchedulingAlternative(
                tenant_id=actors.tenant,
                semester_id=snapshot.semester_id,
                job_id=job.id,
                rank=rank,
                revision_id=revision.id,
                evidence={
                    "native_status": solver.status_name(native),
                    "model_digest": digest_model(model),
                },
                score=score.model_dump(mode="json") if score else {},
            )
            tx.add(option)
            options.append(option)
        tx.flush()
        for item in options:
            tx.expunge(item)
        return job.id, options


def test_governance_pool_conflict_exact_decisions_and_immutable_audit(
    actors: Actors,
    environment: tuple[Database, Settings],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dept_b, comp_a, comp_b = second_department(actors, monkeypatch)
    dept_a = key(actors, "department")
    database, settings = environment
    snap = actors.owner.post(route(actors) + "/snapshots")
    assert snap.status_code == 201, snap.text
    frozen = Snapshot.model_validate(snap.json()["inputs"])
    job, options = fixture_options(
        actors, database, UUID(snap.json()["id"]), frozen, comp_a, comp_b
    )
    base = route(actors) + "/governance"
    owner = actors.owner
    opened = owner.post(base + "/rounds", json={"job_id": str(job)})
    assert opened.status_code == 201, opened.text
    assert set(opened.json()["required_department_ids"]) == {dept_a, dept_b}
    round_path = f"{base}/rounds/{job}"
    view_a = f"{round_path}/departments/{dept_a}"
    view_b = f"{round_path}/departments/{dept_b}"
    assert actors.manager.get(view_b).status_code == 404
    assert actors.manager.get(round_path).status_code == 404
    with client(settings, actors.mailbox) as manager, client(settings, actors.mailbox) as president:
        enroll(
            owner,
            manager,
            actors.mailbox,
            actors.tenant,
            address(),
            "department_manager",
            department_id=dept_b,
        )
        enroll(owner, president, actors.mailbox, actors.tenant, address(), "president")
        projection = actors.manager.get(view_a)
        assert projection.status_code == 200, projection.text
        assert len(projection.json()["alternatives"]) == 2
        assert (
            str(next(o.id for o in frozen.obligations if str(o.component_id) == comp_b))
            not in projection.text
        )
        assert president.get(round_path).status_code == 404

        def pick(option: SchedulingAlternative, version: int) -> dict[str, object]:
            return {
                "alternative_id": str(option.id),
                "revision_id": str(option.revision_id),
                "expected_version": version,
                "reason": "Synthetic selected alternative",
            }

        a_path, b_path = view_a + "/selections", view_b + "/selections"
        with ThreadPoolExecutor(2) as pool:
            responses = list(
                pool.map(lambda _: actors.manager.post(a_path, json=pick(options[1], 0)), range(2))
            )
        assert sorted(response.status_code for response in responses) == [201, 409]
        incomplete = owner.post(round_path + "/composites").json()
        assert incomplete["coverage"]["missing_departments"] == [dept_b]
        assert not incomplete["eligible"]
        assert manager.post(b_path, json=pick(options[0], 0)).status_code == 201
        mixed = owner.post(round_path + "/composites").json()
        assert not mixed["eligible"] and mixed["revision_id"] is None
        assert "resource_capacity" in {
            row["code"] for row in mixed["validation"]["hard_violations"]
        }
        assert (
            owner.post(
                base + "/submissions",
                json={
                    "composite_id": mixed["id"],
                    "revision_id": str(options[0].revision_id),
                },
            ).json()["code"]
            == "governance_composite_invalid"
        )

        assert manager.post(b_path, json=pick(options[1], 0)).status_code == 409
        assert manager.post(b_path, json=pick(options[1], 1)).status_code == 201
        build_url = round_path + "/composites"
        old = owner.post(build_url).json()
        assert old["eligible"]
        optional_reason = pick(options[1], 2)
        del optional_reason["reason"]
        assert manager.post(b_path, json=optional_reason).status_code == 201
        submit_url = base + "/submissions"
        assert (
            owner.post(
                submit_url,
                json={
                    "composite_id": old["id"],
                    "revision_id": old["revision_id"],
                },
            ).json()["code"]
            == "governance_selections_stale"
        )

        for action in ("reject", "request_revision", "approve"):
            composite = owner.post(build_url).json()
            assert composite["eligible"]
            submitted = owner.post(
                submit_url,
                json={
                    "composite_id": composite["id"],
                    "revision_id": composite["revision_id"],
                },
            )
            assert submitted.status_code == 201, submitted.text
            path = f"{submit_url}/{submitted.json()['id']}"
            assert actors.manager.get(path).status_code == 404
            proof = president.get(path).json()
            assert (
                proof["composite"]["validation"]["complete"]
                and len(proof["alternative_evidence"]) == 2
            )
            command = {
                "revision_id": composite["revision_id"],
                "action": action,
                "reason": "Synthetic presidential decision",
            }
            assert owner.post(path + "/decision", json=command).status_code == 404
            assert (
                president.post(
                    path + "/decision",
                    json={
                        **command,
                        "revision_id": old["revision_id"],
                    },
                ).status_code
                == 409
            )
            if action != "approve":
                assert (
                    president.post(
                        path + "/decision",
                        json={
                            "revision_id": composite["revision_id"],
                            "action": action,
                        },
                    ).status_code
                    == 422
                )
            with ThreadPoolExecutor(2) as pool:
                futures = [
                    pool.submit(president.post, path + "/decision", json=command) for _ in range(2)
                ]
            results = [task.result() for task in futures]
            assert sorted(result.status_code for result in results) == [201, 409]
            decided = president.get(path).json()
            assert decided["decision"]["revision_id"] == composite["revision_id"]
            assert decided["decision"]["action"] == action

        before_change = owner.post(build_url).json()
        changed = owner.patch(
            f"{root(actors.tenant)}/catalogs/shared_resources/{key(actors, 'resource')}",
            json={"revision": 2, "values": {"quantity": 2}},
        )
        assert changed.status_code == 200, changed.text
        assert (
            owner.post(
                submit_url,
                json={
                    "composite_id": before_change["id"],
                    "revision_id": before_change["revision_id"],
                },
            ).json()["code"]
            == "governance_snapshot_stale"
        )

        for table in (
            "department_selections",
            "university_composites",
            "presidential_submissions",
            "presidential_decisions",
        ):
            with (
                pytest.raises(DBAPIError, match="Schedule evidence is immutable"),
                database.tenant_transaction(actors.tenant) as tx,
            ):
                tx.execute(text(f"DELETE FROM {table}"))
            with (
                pytest.raises(DBAPIError, match="Schedule evidence is immutable"),
                database.tenant_transaction(actors.tenant) as tx,
            ):
                tx.execute(text(f"UPDATE {table} SET actor_id = actor_id"))
