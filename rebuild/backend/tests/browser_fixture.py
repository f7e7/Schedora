"""Create a synthetic Phase 21 browser fixture in the disposable Compose database."""

import json
import os
import secrets
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from pytest import MonkeyPatch
from test_governance_integration import fixture_options, second_department
from test_identity_integration import Mailbox
from test_management_integration import root
from test_policies_integration import Actors, approve, create, decision, draft
from test_publication_integration import pick
from test_rule_integration import key
from test_schedule_integration import route
from test_solver_jobs_integration import enqueue
from test_workbook_integration import upload

from schedora.academics.schedule_contract import Snapshot
from schedora.academics.seed import START, demo_id, seed_academics
from schedora.app import create_app
from schedora.config import load_settings
from schedora.database import Database
from schedora.identity.auth import hash_password
from schedora.identity.models import Account, Membership, RoleGrant


def main() -> None:
    config = load_settings()
    if config.environment == "production" or os.environ.get("SCHEDORA_SEED_BROWSER") != "1":
        raise RuntimeError("Enable browser seeding only on a disposable development stack")
    if config.runtime_database_url is None:
        raise RuntimeError("The browser fixture requires the migrated runtime database")
    origin = os.environ.get("SCHEDORA_BROWSER_ORIGIN", "http://127.0.0.1:5174")
    settings = config.model_copy(
        update={
            "database_url": config.runtime_database_url,
            "auth_origin": origin,
            "secure_cookies": False,
            "log_level": "WARNING",
        }
    )
    database = Database(config.connection_url())
    code = os.environ.get("SCHEDORA_BROWSER_UNIVERSITY_CODE", "demo-browser-" + uuid4().hex[:12])
    tenant = seed_academics(database, code)
    password = secrets.token_urlsafe(27)
    test_hash = hash_password(password)
    mailbox = Mailbox()
    with ExitStack() as stack, MonkeyPatch.context() as monkeypatch:
        stack.callback(database.close)

        def actor(role: str, department: str | None = None) -> tuple[TestClient, str]:
            email = f"synthetic-{uuid4().hex}@example.test"
            with database.tenant_transaction(tenant) as tx:
                account = Account(email=email, password_hash=test_hash)
                tx.add(account)
                tx.flush()
                member = Membership(
                    tenant_id=tenant,
                    account_id=account.id,
                    student_id=demo_id(tenant, "student") if role == "student" else None,
                )
                tx.add(member)
                tx.flush()
                tx.add(
                    RoleGrant(
                        tenant_id=tenant,
                        membership_id=member.id,
                        role=role,
                        department_id=UUID(department) if department else None,
                    )
                )
            client = stack.enter_context(
                TestClient(
                    create_app(settings, mailer=mailbox),
                    base_url=origin,
                    headers={"Origin": origin},
                    client=(f"browser-seed-{uuid4().hex[:8]}", 50000),
                )
            )
            signed_in = client.post(
                "/api/v1/auth/login", json={"email": email, "password": password}
            )
            assert signed_in.status_code == 200
            client.headers["X-CSRF-Token"] = signed_in.json()["csrf_token"]
            return client, email

        owner, owner_email = actor("university_admin")
        operational_drill = os.environ.get("SCHEDORA_OPERATIONS_DRILL") == "1"
        workbook_report = None
        if operational_drill:
            admin_root = root(tenant)
            workbook_report = upload(owner, admin_root, "professors", [["DEMO-P002", "=1+1"]])[
                "report_id"
            ]
            preview = upload(owner, admin_root, "professors", [["DEMO-P002", "Synthetic import"]])
            applied = owner.post(
                f"{admin_root}/bulk/confirm",
                json={"preview_id": preview["preview_id"], "commands": preview["commands"]},
            )
            assert applied.status_code == 200 and applied.json()["applied"] == 1
        reviewer, _ = actor("university_admin")
        president, _ = actor("president")
        publisher, _ = actor("publisher")
        _, student_email = actor("student")
        department_a = str(demo_id(tenant, "department"))
        manager, _ = actor("department_manager", department_a)
        actors = Actors(tenant, owner, reviewer, manager, owner, mailbox)
        department_b, component_a, component_b = second_department(actors, monkeypatch)
        second_manager, _ = actor("department_manager", department_b)
        title = "آزمایشگاه ABC-123 دانشگاه"
        course = owner.patch(
            f"{root(tenant)}/catalogs/courses/{key(actors, 'course')}",
            json={
                "revision": 1,
                "values": {"title": title},
            },
        )
        assert course.status_code == 200, course.text
        base = route(actors)
        captured = owner.post(base + "/snapshots")
        assert captured.status_code == 201, captured.text
        snapshot = Snapshot.model_validate(captured.json()["inputs"])
        job, alternatives = fixture_options(
            actors,
            database,
            UUID(captured.json()["id"]),
            snapshot,
            component_a,
            component_b,
        )
        governance = base + "/governance"
        assert owner.post(governance + "/rounds", json={"job_id": str(job)}).status_code == 201
        for member, department in ((manager, department_a), (second_manager, department_b)):
            pick(member, f"{governance}/rounds/{job}/departments/{department}", alternatives[0], 0)
        composite = owner.post(f"{governance}/rounds/{job}/composites").json()
        submitted = owner.post(
            governance + "/submissions",
            json={
                "composite_id": composite["id"],
                "revision_id": composite["revision_id"],
            },
        )
        assert submitted.status_code == 201, submitted.text
        submission = submitted.json()["id"]
        approval = president.post(
            f"{governance}/submissions/{submission}/decision",
            json={
                "revision_id": composite["revision_id"],
                "action": "approve",
            },
        )
        assert approval.status_code == 201, approval.text
        policy = create(
            actors,
            draft(
                actors,
                category="publication",
                starts_on=START.isoformat(),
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
        published = publisher.post(
            base + "/publications",
            json={
                "submission_id": submission,
                "revision_id": composite["revision_id"],
                "expected_active_id": None,
            },
        )
        assert published.status_code == 201, published.text
        worker_job = (
            enqueue(actors, "operations-drill", captured.json()["id"])
            if operational_drill
            else None
        )
        print(
            json.dumps(
                {
                    "university": str(tenant),
                    "semester": key(actors, "semester"),
                    "calendar": key(actors, "calendar"),
                    "revision": composite["revision_id"],
                    "draftRevision": str(alternatives[0].revision_id),
                    "ownerEmail": owner_email,
                    "studentEmail": student_email,
                    "password": password,
                    "courseTitle": title,
                    "workbookReport": workbook_report,
                    "workerJob": worker_job,
                }
            )
        )


if __name__ == "__main__":
    main()
