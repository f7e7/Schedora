import os
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from test_academics_integration import migrated_database as migrated_database
from test_identity_integration import Mailbox, address, client, enroll
from test_identity_integration import environment as environment
from test_management_integration import operator as operator
from test_management_integration import root

from schedora.academics.calendar import TeachingOccurrence
from schedora.academics.seed import demo_id
from schedora.config import Settings
from schedora.database import Database

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("SCHEDORA_RUN_ACADEMIC_INTEGRATION") != "1",
        reason="requires an isolated PostgreSQL test server",
    ),
]


def create(admin: TestClient, base: str, catalog: str, **values: object) -> str:
    response = admin.post(f"{base}/catalogs/{catalog}", json={"values": values})
    assert response.status_code == 201, response.text
    result: str = response.json()["id"]
    return result


def test_preview_generation_matches_historical_row_and_reconciles_cancellation(
    operator: tuple[TestClient, UUID, Mailbox],
    environment: tuple[Database, Settings],
) -> None:
    database, _ = environment
    admin, tenant, _ = operator
    base = root(tenant)
    term = str(demo_id(tenant, "semester"))
    calendar = str(demo_id(tenant, "calendar"))
    component = str(demo_id(tenant, "component"))
    scope = {"semester_id": term, "calendar_id": calendar}
    create(admin, base, "calendar_working_days", **scope, weekday=2)
    slot = create(
        admin,
        base,
        "calendar_time_slots",
        **scope,
        code="TUE",
        local_start="10:30",
        local_end="11:30",
    )
    week2 = create(
        admin,
        base,
        "academic_weeks",
        **scope,
        number=2,
        starts_on="2026-09-14",
        ends_on="2026-09-20",
        parity="even",
    )
    week3 = create(
        admin,
        base,
        "academic_weeks",
        **scope,
        number=3,
        starts_on="2026-09-21",
        ends_on="2026-09-27",
        parity="odd",
    )
    create(
        admin,
        base,
        "calendar_days",
        **scope,
        academic_week_id=week2,
        academic_date="2026-09-15",
        kind="holiday",
    )
    create(
        admin,
        base,
        "calendar_days",
        **scope,
        academic_week_id=week3,
        academic_date="2026-09-27",
        kind="makeup",
    )
    rule = create(
        admin,
        base,
        "recurring_sessions",
        **scope,
        component_id=component,
        code="TUE",
        pattern="weekly",
        weekday=2,
        time_slot_id=slot,
        planned_minutes=60,
    )
    create(
        admin,
        base,
        "session_exceptions",
        semester_id=term,
        recurring_session_id=rule,
        source_date="2026-09-22",
        action="reschedule",
        replacement_date="2026-09-27",
        replacement_start="14:00",
    )
    occurrence_path = f"{base}/calendars/{calendar}/occurrences"
    preview = admin.get(f"{occurrence_path}/preview")
    assert preview.status_code == 200, preview.text
    planned = preview.json()
    assert planned["problems"] == []
    assert [row["academic_date"] for row in planned["occurrences"]] == [
        "2026-09-07",
        "2026-09-08",
        "2026-09-27",
    ]
    assert planned["manual_matches"] == 1
    assert planned["omitted"][0]["code"] == "holiday"
    assert len(admin.get(occurrence_path).json()) == 1
    payload = {"fingerprint": planned["fingerprint"]}
    first = admin.post(f"{occurrence_path}/generate", json=payload)
    assert first.status_code == 200, first.text
    assert (first.json()["created"], first.json()["unchanged"]) == (2, 1)
    retry = admin.post(f"{occurrence_path}/generate", json=payload)
    assert retry.status_code == 200, retry.text
    assert (retry.json()["created"], retry.json()["unchanged"]) == (0, 3)
    create(
        admin,
        base,
        "session_exceptions",
        semester_id=term,
        recurring_session_id=rule,
        source_date="2026-09-08",
        action="cancel",
    )
    stale = admin.post(f"{occurrence_path}/generate", json=payload)
    assert stale.status_code == 409 and stale.json()["code"] == "calendar_preview_changed"
    revised = admin.get(f"{occurrence_path}/preview").json()
    updated = admin.post(
        f"{occurrence_path}/generate", json={"fingerprint": revised["fingerprint"]}
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["archived"] == 1
    assert len(admin.get(occurrence_path).json()) == 2
    with database.tenant_transaction(tenant) as session:
        cancelled = session.scalar(
            select(TeachingOccurrence).where(
                TeachingOccurrence.tenant_id == tenant,
                TeachingOccurrence.recurring_session_id == UUID(rule),
                TeachingOccurrence.archived_at.is_not(None),
            )
        )
        assert cancelled is not None


def test_overlaps_block_generation_and_department_grants_do_not_open_calendar(
    operator: tuple[TestClient, UUID, Mailbox],
    environment: tuple[Database, Settings],
) -> None:
    admin, tenant, mailbox = operator
    _, settings = environment
    base = root(tenant)
    term = str(demo_id(tenant, "semester"))
    calendar = str(demo_id(tenant, "calendar"))
    create(
        admin,
        base,
        "recurring_sessions",
        semester_id=term,
        calendar_id=calendar,
        component_id=str(demo_id(tenant, "component")),
        code="OVERLAP",
        pattern="once",
        specific_date="2026-09-07",
        local_start="11:45",
        planned_minutes=30,
    )
    occurrence_path = f"{base}/calendars/{calendar}/occurrences"
    planned = admin.get(f"{occurrence_path}/preview").json()
    assert {issue["code"] for issue in planned["problems"]} == {"overlapping_component"}
    response = admin.post(
        f"{occurrence_path}/generate", json={"fingerprint": planned["fingerprint"]}
    )
    assert response.status_code == 409 and response.json()["code"] == "calendar_has_conflicts"
    assert len(admin.get(occurrence_path).json()) == 1
    with client(settings, mailbox) as manager:
        enroll(
            admin,
            manager,
            mailbox,
            tenant,
            address(),
            "department_manager",
            department_id=str(demo_id(tenant, "department")),
        )
        assert manager.get(f"{occurrence_path}/preview").status_code == 404
        assert (
            manager.post(
                f"{occurrence_path}/generate", json={"fingerprint": planned["fingerprint"]}
            ).status_code
            == 404
        )
