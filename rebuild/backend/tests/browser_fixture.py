"""Create a synthetic Phase 21 browser fixture in the disposable Compose database."""

import json
import os
import secrets
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
from time import monotonic, sleep
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from pytest import MonkeyPatch
from sqlalchemy import select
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
from schedora.academics.solver_models import SchedulingAlternative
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
    dashboard_fixture = os.environ.get("SCHEDORA_SEED_DASHBOARDS") == "1"
    dashboard_accounts: dict[str, str] = {}
    dashboard_clients: dict[str, TestClient] = {}
    with ExitStack() as stack, MonkeyPatch.context() as monkeypatch:
        stack.callback(database.close)

        def actor(role: str, department: str | None = None) -> tuple[TestClient, str]:
            email = f"synthetic-{uuid4().hex}@example.test"
            with database.tenant_transaction(tenant) as tx:
                account = Account(
                    email=email, password_hash=test_hash, platform_admin=role == "platform_admin"
                )
                tx.add(account)
                tx.flush()
                member = Membership(
                    tenant_id=tenant,
                    account_id=account.id,
                    student_id=demo_id(tenant, "student") if role == "student" else None,
                    professor_id=demo_id(tenant, "professor") if role == "professor" else None,
                )
                tx.add(member)
                tx.flush()
                if role != "platform_admin":
                    tx.add(
                        RoleGrant(
                            tenant_id=tenant,
                            membership_id=member.id,
                            role=role,
                            faculty_id=demo_id(tenant, "faculty")
                            if role == "faculty_manager"
                            else None,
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
            if dashboard_fixture:
                dashboard_clients.setdefault(role, client)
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
        president, president_email = actor("president")
        publisher, publisher_email = actor("publisher")
        _, student_email = actor("student")
        department_a = str(demo_id(tenant, "department"))
        manager, manager_email = actor("department_manager", department_a)
        if dashboard_fixture:
            dashboard_accounts.update(
                university_admin=owner_email,
                president=president_email,
                publisher=publisher_email,
                student=student_email,
                department_manager=manager_email,
            )
            for role in (
                "platform_admin",
                "education_manager",
                "faculty_manager",
                "scheduling_operator",
                "professor",
                "auditor",
            ):
                _, dashboard_accounts[role] = actor(role)
        actors = Actors(tenant, owner, reviewer, manager, owner, mailbox)
        indicators = {
            "university_admin": "authorized_users",
            "education_manager": "effective_policies",
            "faculty_manager": "published_meetings",
            "department_manager": "alternatives",
            "scheduling_operator": "jobs",
            "professor": "published_meetings",
            "student": "published_meetings",
            "auditor": "publications",
            "president": "proposals",
            "publisher": "publications",
        }

        def dashboard_values() -> dict[str, int]:
            values = {}
            for role, metric in indicators.items():
                view = dashboard_clients[role].get(
                    f"/api/v1/universities/{tenant}/dashboards/{role}",
                    params={"semester_id": key(actors, "semester")},
                )
                assert view.status_code == 200, view.text
                values[role] = view.json()["metrics"][metric]
            return values

        initial_metrics = dashboard_values() if dashboard_fixture else {}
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
        if os.environ.get("SCHEDORA_RELEASE_JOURNEY") == "1":
            job = UUID(
                enqueue(
                    actors,
                    "release-journey",
                    captured.json()["id"],
                    {
                        "grid_minutes": 60,
                        "time_limit_seconds": 25,
                        "optimization": {"alternatives": 2, "minimum_difference": 1},
                    },
                )
            )
            deadline = monotonic() + 55
            while monotonic() < deadline:
                status = owner.get(f"{base}/jobs/{job}").json()
                if status["state"] == "finished":
                    assert status["result"]["outcome"] == "OPTIMAL", status["result"]["outcome"]
                    assert len(status["alternatives"]) == 2
                    assert all(item["match_score"] for item in status["alternatives"])
                    with database.tenant_transaction(tenant) as tx:
                        alternatives = list(
                            tx.scalars(
                                select(SchedulingAlternative)
                                .where(
                                    SchedulingAlternative.tenant_id == tenant,
                                    SchedulingAlternative.job_id == job,
                                )
                                .order_by(SchedulingAlternative.rank)
                            )
                        )
                        tx.expunge_all()
                    break
                sleep(0.25)
            else:
                raise TimeoutError("Release journey solver job did not finish")
        else:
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
                    "notify_affected_students": dashboard_fixture,
                    "notify_affected_instructors": dashboard_fixture,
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
        final_metrics = dashboard_values() if dashboard_fixture else {}
        assert all(final_metrics[role] > count for role, count in initial_metrics.items())
        availability_tenant = None
        if dashboard_fixture:
            availability_tenant = seed_academics(database, "demo-availability-" + uuid4().hex[:12])
            with database.tenant_transaction(availability_tenant) as tx:
                professor_account = tx.scalar(
                    select(Account.id).where(Account.email == dashboard_accounts["professor"])
                )
                assert professor_account is not None
                availability_member = Membership(
                    tenant_id=availability_tenant,
                    account_id=professor_account,
                    professor_id=demo_id(availability_tenant, "professor"),
                )
                tx.add(availability_member)
                tx.flush()
                tx.add(
                    RoleGrant(
                        tenant_id=availability_tenant,
                        membership_id=availability_member.id,
                        role="professor",
                    )
                )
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
                    "releaseJob": str(job),
                    "dashboardAccounts": dashboard_accounts,
                    "dashboardInitialMetrics": initial_metrics,
                    "dashboardFinalMetrics": final_metrics,
                    "availabilityUniversity": str(availability_tenant)
                    if availability_tenant
                    else None,
                    "availabilitySemester": str(demo_id(availability_tenant, "semester"))
                    if availability_tenant
                    else None,
                    "department": department_a,
                    "otherDepartment": department_b,
                }
            )
        )


if __name__ == "__main__":
    main()
