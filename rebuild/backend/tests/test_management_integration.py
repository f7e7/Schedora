import os
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import delete
from sqlalchemy.exc import DBAPIError
from test_academics_integration import migrated_database as migrated_database
from test_identity_integration import (
    PASSWORD,
    PREFIX,
    Mailbox,
    address,
    client,
    enroll,
    login,
)
from test_identity_integration import environment as environment

from schedora.academics.management_models import AcademicChange
from schedora.academics.seed import demo_id, seed_academics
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


@pytest.fixture
def operator(environment: tuple[Database, Settings]) -> Iterator[tuple[TestClient, UUID, Mailbox]]:
    database, settings = environment
    mailbox = Mailbox()
    owner_email, admin_email = address(), address()
    create_platform_admin(database, owner_email, PASSWORD)
    tenant = seed_academics(database, "demo-management-" + uuid4().hex[:12])
    with client(settings, mailbox) as owner, client(settings, mailbox) as admin:
        login(owner, owner_email)
        enroll(owner, admin, mailbox, tenant, admin_email, "university_admin")
        yield admin, tenant, mailbox


def root(tenant: UUID) -> str:
    return f"{PREFIX}/universities/{tenant}/admin"


def course_values(tenant: UUID, code: str) -> dict[str, object]:
    return {
        "department_id": str(demo_id(tenant, "department")),
        "code": code,
        "title": "Synthetic course",
        "academic_credits": "2.50",
    }


def create_course(admin: TestClient, tenant: UUID, code: str) -> dict[str, object]:
    response = admin.post(
        root(tenant) + "/catalogs/courses", json={"values": course_values(tenant, code)}
    )
    assert response.status_code == 201, response.text
    result: dict[str, object] = response.json()
    return result


def test_crud_references_audit_and_concurrent_writes(
    operator: tuple[TestClient, UUID, Mailbox],
    environment: tuple[Database, Settings],
) -> None:
    admin, tenant, _ = operator
    database, _ = environment
    endpoint = root(tenant) + "/catalogs/courses"
    other = seed_academics(database, "demo-management-other")
    invalid = admin.post(endpoint, json={"values": course_values(other, "FORGED")})
    assert invalid.status_code == 422
    assert invalid.json()["code"] == "invalid_reference"
    assert invalid.json()["fields"][0]["location"] == ["values", "department_id"]
    assert (
        admin.post(
            endpoint, json={"values": {**course_values(tenant, "BAD"), "tenant_id": str(other)}}
        ).status_code
        == 422
    )
    created = create_course(admin, tenant, "TEST100")
    duplicate = admin.post(endpoint, json={"values": course_values(tenant, "TEST100")})
    assert duplicate.status_code == 409 and duplicate.json()["code"] == "duplicate_record"
    record = f"{endpoint}/{created['id']}"
    assert admin.get(record).json()["revision"] == 1
    with ThreadPoolExecutor(max_workers=2) as pool:

        def edit(title: str) -> int:
            return admin.patch(record, json={"revision": 1, "values": {"title": title}}).status_code

        assert sorted(pool.map(edit, ["Synthetic update A", "Synthetic update B"])) == [200, 409]
    revision = admin.get(record).json()["revision"]
    assert revision == 2
    assert admin.delete(f"{record}?revision={revision}").status_code == 204
    assert admin.get(record).status_code == 404
    events = admin.get(root(tenant) + "/history").json()
    affected = [event for event in events if event["record_id"] == created["id"]]
    assert [event["action"] for event in affected] == ["archive", "update", "create"]
    with pytest.raises(DBAPIError), database.tenant_transaction(tenant) as session:
        session.execute(delete(AcademicChange).where(AcademicChange.tenant_id == tenant))


def test_bulk_preview_failure_rollback_and_replay(
    operator: tuple[TestClient, UUID, Mailbox],
) -> None:
    admin, tenant, _ = operator
    prefix = root(tenant)
    create = {"catalog": "courses", "action": "create", "values": course_values(tenant, "BULK100")}
    existing = create_course(admin, tenant, "BULK101")
    edit = {
        "catalog": "courses",
        "action": "update",
        "id": existing["id"],
        "revision": 1,
        "values": {"title": "Batch edit"},
    }
    bad = admin.post(prefix + "/bulk/preview", json={"commands": [create, create]}).json()
    assert bad == {
        "status": "invalid",
        "applied": 0,
        "issues": [{"row": 2, "code": "duplicate_record", "field": None}],
    }
    commands = [create, edit]
    ready = admin.post(prefix + "/bulk/preview", json={"commands": commands}).json()
    assert ready["status"] == "ready" and ready["count"] == 2
    assert all(row["code"] != "BULK100" for row in admin.get(prefix + "/catalogs/courses").json())
    assert (
        admin.patch(
            f"{prefix}/catalogs/courses/{existing['id']}",
            json={"revision": 1, "values": {"title": "Concurrent edit"}},
        ).status_code
        == 200
    )
    failed = admin.post(
        prefix + "/bulk/confirm", json={"preview_id": ready["preview_id"], "commands": commands}
    ).json()
    assert failed["status"] == "rolled_back" and failed["applied"] == 0
    assert failed["issues"][0]["code"] == "stale_revision"
    assert all(row["code"] != "BULK100" for row in admin.get(prefix + "/catalogs/courses").json())
    preview = admin.post(prefix + "/bulk/preview", json={"commands": [create]}).json()
    request = {"preview_id": preview["preview_id"], "commands": [create]}
    assert admin.post(prefix + "/bulk/confirm", json=request).json() == {
        "status": "committed",
        "applied": 1,
    }
    replay = admin.post(prefix + "/bulk/confirm", json=request)
    assert replay.status_code == 409 and replay.json()["code"] == "preview_consumed"


def workbook(rows: list[list[str]]) -> bytes:
    result = Workbook()
    sheet = result.active
    assert sheet is not None
    for row in rows:
        sheet.append(row)
    stream = BytesIO()
    result.save(stream)
    result.close()
    return stream.getvalue()


def test_excel_and_json_share_preview_validator(operator: tuple[TestClient, UUID, Mailbox]) -> None:
    admin, tenant, _ = operator
    base = root(tenant) + "/bulk"
    headers = {"Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}
    first = ["department_id", "code", "title", "academic_credits"]
    row = [str(demo_id(tenant, "department")), "XLSX100", "Synthetic workbook", "2.50"]
    invalid = workbook([first, [str(uuid4()), *row[1:]]])
    response = admin.post(base + "/excel/courses", content=invalid, headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["issues"][0]["code"] == "invalid_reference"
    assert (
        admin.post(
            base + "/excel/courses",
            content=workbook([first, [*row[:2], "=1+1", row[3]]]),
            headers=headers,
        ).status_code
        == 422
    )
    uploaded = admin.post(base + "/excel/courses", content=workbook([first, row]), headers=headers)
    assert uploaded.status_code == 200, uploaded.text
    preview = uploaded.json()
    assert preview["status"] == "ready"
    confirmed = admin.post(
        base + "/confirm",
        json={
            "preview_id": preview["preview_id"],
            "commands": preview["commands"],
        },
    )
    assert confirmed.json()["applied"] == 1


def test_department_scope_and_qualification_revalidation(
    operator: tuple[TestClient, UUID, Mailbox],
    environment: tuple[Database, Settings],
) -> None:
    admin, tenant, mailbox = operator
    database, settings = environment
    other = seed_academics(database, "demo-management-scope-other")
    with client(settings, mailbox) as manager, client(settings, mailbox) as student:
        enroll(
            admin,
            manager,
            mailbox,
            tenant,
            address(),
            "department_manager",
            department_id=str(demo_id(tenant, "department")),
        )
        enroll(
            admin,
            student,
            mailbox,
            tenant,
            address(),
            "student",
            student_id=str(demo_id(tenant, "student")),
        )
        route = root(tenant)
        assert student.get(route + "/catalogs").status_code == 404
        assert (
            manager.post(
                route + "/catalogs/courses", json={"values": course_values(tenant, "ESC")}
            ).status_code
            == 404
        )
        assert manager.get(root(other) + "/catalogs").status_code == 404
        values = {
            "semester_id": str(demo_id(tenant, "semester")),
            "program_id": str(demo_id(tenant, "program")),
            "code": "SECOND",
            "name": "Synthetic group",
        }
        granted = manager.post(route + "/catalogs/student_groups", json={"values": values})
        assert granted.status_code == 201, granted.text
        forged = manager.post(
            route + "/catalogs/student_groups",
            json={
                "values": {**values, "program_id": str(demo_id(other, "program"))},
            },
        )
        assert forged.status_code == 404
        assert manager.get(route + "/history").status_code == 404
    qualification = demo_id(tenant, "qualification")
    invalid = admin.patch(
        f"{root(tenant)}/catalogs/professor_qualifications/{qualification}",
        json={"revision": 1, "values": {"valid_until": "2026-09-06", "valid_from": "2026-09-01"}},
    )
    assert invalid.status_code == 422 and invalid.json()["code"] == "unqualified_assignment"
