import os
from io import BytesIO
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from test_academics_integration import migrated_database as migrated_database
from test_identity_integration import Mailbox, address, client, enroll
from test_identity_integration import environment as environment
from test_management_integration import course_values, create_course, root
from test_management_integration import operator as operator
from test_workbooks import fill_template

from schedora.academics.seed import demo_id
from schedora.academics.workbooks import EXCEL_TYPE, TEMPLATES
from schedora.config import Settings
from schedora.database import Database

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("SCHEDORA_RUN_ACADEMIC_INTEGRATION") != "1",
        reason="requires an isolated PostgreSQL test server",
    ),
]


def upload(
    admin: TestClient, base: str, template: str, rows: list[list[object]]
) -> dict[str, object]:
    download = admin.get(f"{base}/excel/templates/{template}")
    assert download.status_code == 200
    result = admin.post(
        f"{base}/excel/imports/preview",
        content=fill_template(download.content, rows),
        headers={"X-Workbook-Name": f"{template}.xlsx", "Content-Type": EXCEL_TYPE},
    )
    assert result.status_code == 200, result.text
    body: dict[str, object] = result.json()
    return body


def test_preview_preserves_physical_rows_and_produces_owner_scoped_error_report(
    operator: tuple[TestClient, UUID, Mailbox],
    environment: tuple[Database, Settings],
) -> None:
    admin, tenant, mailbox = operator
    _, settings = environment
    base = root(tenant)
    templates = admin.get(base + "/excel/templates").json()
    assert {item["key"] for item in templates} == set(TEMPLATES)
    data = upload(
        admin,
        base,
        "professors",
        [
            ["DEMO-P002", "Synthetic valid"],
            [None, None],
            ["DEMO-P002", "Synthetic duplicate"],
            ["DEMO-P003", "=1+1"],
        ],
    )
    assert data["status"] == "invalid" and data["applied"] == 0
    assert "preview_id" not in data and "commands" not in data
    assert isinstance(data["rows"], list) and isinstance(data["issues"], list)
    assert [(row["row"], row["valid"]) for row in data["rows"]] == [
        (2, True),
        (4, False),
        (5, False),
    ]
    assert [(issue["row"], issue["code"]) for issue in data["issues"]] == [
        (4, "duplicate_record"),
        (5, "invalid_workbook_cell"),
    ]
    report_path = f"{base}/excel/reports/{data['report_id']}"
    report = admin.get(report_path)
    assert report.status_code == 200 and report.headers["content-type"] == EXCEL_TYPE
    book = load_workbook(BytesIO(report.content), read_only=True)
    try:
        rows = list(book["Errors"].values)
        assert [row[0] for row in rows[1:]] == [4, 5]
        assert "Synthetic duplicate" not in repr(rows)
    finally:
        book.close()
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
        assert manager.get(report_path).status_code == 404
        assert manager.post(base + "/excel/exports/student_groups", json={}).status_code == 404
    assert admin.get(f"{root(uuid4())}/excel/reports/{data['report_id']}").status_code == 404
    assert all(
        row["code"] != "DEMO-P002" for row in admin.get(base + "/catalogs/professors").json()
    )


def test_import_confirmation_rechecks_duplicate_and_rolls_back_every_row(
    operator: tuple[TestClient, UUID, Mailbox],
) -> None:
    admin, tenant, _ = operator
    base = root(tenant)
    course_fields = list(TEMPLATES["courses"].fields)
    values = [course_values(tenant, code) for code in ("XLSX-FIRST", "XLSX-SECOND")]
    data = upload(
        admin, base, "courses", [[row[field] for field in course_fields] for row in values]
    )
    assert data["status"] == "ready" and data["applied"] == 0
    create_course(admin, tenant, "XLSX-SECOND")
    response = admin.post(
        base + "/bulk/confirm",
        json={
            "preview_id": data["preview_id"],
            "commands": data["commands"],
        },
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == "rolled_back" and result["applied"] == 0
    assert result["issues"] == [{"row": 2, "code": "duplicate_record", "field": None}]
    assert all(row["code"] != "XLSX-FIRST" for row in admin.get(base + "/catalogs/courses").json())


def test_calendar_import_and_filtered_export_use_authorized_real_records(
    operator: tuple[TestClient, UUID, Mailbox],
) -> None:
    admin, tenant, _ = operator
    base = root(tenant)
    values = {
        "semester_id": str(demo_id(tenant, "semester")),
        "campus_id": str(demo_id(tenant, "campus")),
        "timezone": "Asia/Tehran",
        "sequence": 2,
    }
    fields = list(TEMPLATES["academic_calendars"].fields)
    preview = upload(admin, base, "academic_calendars", [[values[key] for key in fields]])
    assert preview["status"] == "ready"
    confirmed = admin.post(
        base + "/bulk/confirm",
        json={
            "preview_id": preview["preview_id"],
            "commands": preview["commands"],
        },
    )
    assert confirmed.json() == {"status": "committed", "applied": 1}
    export = admin.post(
        base + "/excel/exports/academic_calendars", json={"filters": {"sequence": 2}}
    )
    assert export.status_code == 200, export.text
    book = load_workbook(BytesIO(export.content), read_only=True)
    try:
        headings, row = list(book["Records"].values)
        assert dict(zip(headings, row, strict=True))["sequence"] == 2
        assert book["Template"]["B3"].value == "export"
    finally:
        book.close()
    classes = admin.post(base + "/excel/exports/classrooms", json={})
    assert classes.status_code == 200
    book = load_workbook(BytesIO(classes.content), read_only=True)
    try:
        headings, row = list(book["Records"].values)
        assert dict(zip(headings, row, strict=True))["code"] == "C1"
    finally:
        book.close()
    assert (
        admin.post(
            base + "/excel/exports/classrooms", json={"filters": {"kind": "laboratory"}}
        ).status_code
        == 422
    )
