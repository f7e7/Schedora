import csv
import json
import os
from collections.abc import Sequence
from datetime import UTC, datetime, time, timedelta
from io import BytesIO, StringIO
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from openpyxl import load_workbook
from pypdf import PdfReader
from test_academics_integration import migrated_database as migrated_database
from test_governance_integration import fixture_options, second_department
from test_identity_integration import address, client, enroll
from test_identity_integration import environment as environment
from test_policies_integration import Actors, approve, create, decision, draft
from test_policies_integration import actors as actors
from test_publication_integration import pick
from test_rule_integration import key
from test_schedule_integration import route

from schedora.academics import publication
from schedora.academics.publication_amendments import PLACEMENTS
from schedora.academics.publication_models import Publication
from schedora.academics.report_exports import calendar_export
from schedora.academics.report_projection import Facts
from schedora.academics.reports import Report, Reports
from schedora.academics.schedule_contract import Snapshot
from schedora.academics.seed import START
from schedora.academics.solver_models import SchedulingAlternative
from schedora.config import Settings
from schedora.database import Database

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("SCHEDORA_RUN_ACADEMIC_INTEGRATION") != "1",
        reason="requires an isolated PostgreSQL test server",
    ),
]


def decode_table(rows: Sequence[tuple[object, ...]]) -> dict[tuple[str, int, str], object]:
    grouped: dict[tuple[str, int, str], list[tuple[int, str]]] = {}
    for table, index, field, part, fragment in rows:
        key = (str(table), int(str(index)), str(field))
        grouped.setdefault(key, []).append((int(str(part)), json.loads(str(fragment))))
    return {
        key: json.loads("".join(fragment for _, fragment in sorted(parts)))
        for key, parts in grouped.items()
    }


def test_published_reports_filter_before_totals_and_exports_preserve_lineage(
    actors: Actors,
    environment: tuple[Database, Settings],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    department_b, component_a, component_b = second_department(actors, monkeypatch)
    owner = actors.owner
    database, settings = environment
    gov = route(actors) + "/governance"
    pubs = route(actors) + "/publications"
    reports = route(actors) + "/reports"
    captured = owner.post(route(actors) + "/snapshots")
    assert captured.status_code == 201, captured.text
    snapshot = Snapshot.model_validate(captured.json()["inputs"])
    job, options = fixture_options(
        actors,
        database,
        UUID(captured.json()["id"]),
        snapshot,
        component_a,
        component_b,
    )
    assert owner.post(gov + "/rounds", json={"job_id": str(job)}).status_code == 201
    round_url = f"{gov}/rounds/{job}"
    dep_a = key(actors, "department")
    path_a = f"{round_url}/departments/{dep_a}"
    path_b = f"{round_url}/departments/{department_b}"
    cutoff = datetime.combine(START - timedelta(days=1), time.min, tzinfo=UTC)
    monkeypatch.setattr(publication, "now", lambda _session: cutoff)
    policy = create(
        actors,
        draft(
            actors,
            category="publication",
            starts_on=cutoff.date().isoformat(),
            ends_before=(datetime.now(UTC).date() + timedelta(days=365)).isoformat(),
            payload={
                "allow_publication": True,
                "allow_amendments": True,
                "allow_negotiable_conflicts": False,
                "notify_affected_students": False,
                "notify_affected_instructors": False,
            },
        ),
    )
    approve(actors, policy)
    assert decision(actors, policy, "activate", 3).status_code == 200
    other_occurrence = next(
        str(o.id) for o in snapshot.obligations if str(o.component_id) == component_b
    )
    group_id = key(actors, "group")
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

        def publish(
            option: SchedulingAlternative, index: int, previous: str | None
        ) -> dict[str, str]:
            pick(actors.manager, path_a, option, index)
            pick(manager, path_b, option, index)
            composite = owner.post(round_url + "/composites").json()
            candidate = {"composite_id": composite["id"], "revision_id": composite["revision_id"]}
            if previous:
                change = owner.post(
                    pubs + "/amendments",
                    json={
                        **candidate,
                        "expected_active_id": previous,
                        "reason": "Synthetic resource swap",
                    },
                )
                assert change.status_code == 201, change.text
            proposed = owner.post(gov + "/submissions", json=candidate)
            assert proposed.status_code == 201, proposed.text
            submission = proposed.json()["id"]
            approved = president.post(
                f"{gov}/submissions/{submission}/decision",
                json={
                    "revision_id": candidate["revision_id"],
                    "action": "approve",
                },
            )
            assert approved.status_code == 201, approved.text
            published = publisher.post(
                pubs,
                json={
                    "revision_id": candidate["revision_id"],
                    "submission_id": submission,
                    "expected_active_id": previous,
                },
            )
            assert published.status_code == 201, published.text
            return {"id": published.json()["id"], "revision": candidate["revision_id"]}

        first = publish(options[0], 0, None)

        def read(actor: TestClient, kind: str, revision: str, **filters: str) -> Response:
            return actor.get(reports, params={"kind": kind, "revision_id": revision, **filters})

        def export(actor: TestClient, kind: str, revision: str, format: str) -> Response:
            return actor.post(
                reports + "/exports",
                json={
                    "kind": kind,
                    "revision_id": revision,
                    "format": format,
                },
            )

        mine = read(student, "student", first["revision"]).json()
        assert mine["rows"] and other_occurrence not in json.dumps(mine)
        assert (
            read(student, "student", first["revision"], target_id=str(uuid4())).status_code == 422
        )
        assert read(student, "instructor", first["revision"]).status_code == 404
        teaching = read(instructor, "instructor", first["revision"]).json()
        assert len(teaching["summary"]["workload"]) == 1
        assert teaching["summary"]["workload"][0]["instructor_id"] == key(actors, "professor")
        assert other_occurrence not in json.dumps(teaching)
        assert manager.get(reports + "/versions", params={"kind": "group"}).json() == []
        assert read(manager, "group", first["revision"], target_id=group_id).status_code == 404
        assert read(actors.manager, "group", first["revision"], target_id=group_id).json()["rows"]
        limited = read(actors.manager, "department", first["revision"]).json()
        assert limited["summary"]["visible_meetings"] == len(limited["rows"])
        assert other_occurrence not in json.dumps(limited)
        quality = read(actors.manager, "quality", first["revision"]).json()["summary"]
        assert quality["match_score"] is None and quality["hard_valid"] is None
        assert "snapshot_digest" not in quality and "source_job_id" not in quality
        whole = read(owner, "department", first["revision"]).json()
        assert whole["summary"]["visible_meetings"] == len(limited["rows"]) + 1
        for kind in (
            "course",
            "section",
            "faculty",
            "program",
            "room",
            "resource",
            "coverage",
            "workload",
            "quality",
            "history",
            "evidence",
        ):
            result = read(owner, kind, first["revision"])
            assert result.status_code == 200, (kind, result.text)
            assert result.json()["revision_id"] == first["revision"]
        assert read(owner, "quality", first["revision"]).json()["summary"]["hard_valid"]
        assert read(owner, "evidence", first["revision"]).json()["summary"]["source_job_id"] == str(
            job
        )
        assert export(actors.manager, "department", first["revision"], "json").status_code == 404
        assert read(owner, "department", str(uuid4())).status_code == 404

        exported = export(student, "student", first["revision"], "json").json()
        assert exported == mine
        csv_rows = list(
            csv.reader(
                StringIO(
                    export(student, "student", first["revision"], "csv").content.decode("utf-8-sig")
                )
            )
        )
        with BytesIO(export(student, "student", first["revision"], "xlsx").content) as data:
            book = load_workbook(data, read_only=True)
            try:
                from_workbook = decode_table(list(book["Report"].values)[1:])
            finally:
                book.close()
        expected = decode_table([tuple(row) for row in csv_rows[1:]])
        assert from_workbook == expected
        assert expected[("report", 0, "revision_id")] == first["revision"]
        assert expected[("rows", 1, "occurrence_id")] == mine["rows"][0]["occurrence_id"]
        pdf = export(student, "student", first["revision"], "pdf")
        assert pdf.status_code == 200, pdf.text
        visible_text = " ".join(
            page.extract_text() for page in PdfReader(BytesIO(pdf.content)).pages
        )
        assert (
            mine["rows"][0]["occurrence_id"] in visible_text
            and other_occurrence not in visible_text
        )
        first_ics = export(student, "student", first["revision"], "ics").text.replace("\r\n ", "")
        assert "SEQUENCE:1" in first_ics
        second = publish(options[1], 1, first["id"])
        assert read(student, "student", first["revision"]).status_code == 404
        assert read(owner, "department", first["revision"]).json() == whole
        history = read(owner, "history", second["revision"]).json()["rows"]
        assert [row["revision_id"] for row in history] == [second["revision"], first["revision"]]
        second_ics = export(student, "student", second["revision"], "ics").text.replace("\r\n ", "")
        uid = [line for line in first_ics.splitlines() if line.startswith("UID:")]
        assert uid and uid == [line for line in second_ics.splitlines() if line.startswith("UID:")]
        assert "SEQUENCE:2" in second_ics
        assert second_ics != first_ics
        old = publisher.get(f"{pubs}/{first['id']}").json()
        facts = Facts(snapshot)
        previously_visible = [
            facts.visit(item)
            for item in PLACEMENTS.validate_python(old["placements"])
            if str(item.occurrence_id) == mine["rows"][0]["occurrence_id"]
        ]
        before = Publication(created_at=cutoff)
        after = Publication(created_at=cutoff + timedelta(days=1))
        cancelled = Reports.calendar_history([(after, []), (before, previously_visible)])
        calendar = (
            calendar_export(
                actors.tenant,
                Report(UUID(second["revision"]), None, "student", [], {}),
                cancelled,
            )
            .decode()
            .replace("\r\n ", "")
        )
        cancelled_uid = next(line for line in uid if mine["rows"][0]["occurrence_id"] in line)
        assert (
            cancelled_uid in calendar
            and "STATUS:CANCELLED" in calendar
            and "SEQUENCE:2" in calendar
        )
