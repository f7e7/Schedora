import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select
from test_academics_integration import migrated_database as migrated_database
from test_identity_integration import PASSWORD, Mailbox, address, client, enroll, login
from test_identity_integration import environment as environment

from schedora.academics.catalog import Department, Semester
from schedora.academics.seed import END, START, demo_id, seed_academics
from schedora.config import Settings
from schedora.database import Database
from schedora.identity.admin import create_platform_admin
from schedora.identity.auth import hash_password
from schedora.identity.models import Account, Membership, RoleGrant
from schedora.identity.policy import Role

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("SCHEDORA_RUN_ACADEMIC_INTEGRATION") != "1",
        reason="requires an isolated PostgreSQL test server",
    ),
]


@pytest.mark.parametrize("role", list(Role), ids=lambda role: role.value)
def test_dashboard_live_scope_empty_counts_and_lifecycle(
    environment: tuple[Database, Settings], role: Role
) -> None:
    database, settings = environment
    tag = uuid4().hex[:12]
    tenant = seed_academics(database, "demo-dashboard-" + tag)
    foreign = seed_academics(database, "demo-foreign-" + tag)
    term = demo_id(tenant, "semester")
    email = address()
    password = "Synthetic-Dashboard-" + tag
    platform = role is Role.PLATFORM_ADMIN
    with database.tenant_transaction(tenant) as tx:
        account = Account(
            email=email, password_hash=hash_password(password), platform_admin=platform
        )
        tx.add(account)
        tx.flush()
        actor_id = account.id
        member = Membership(
            tenant_id=tenant,
            account_id=actor_id,
            professor_id=demo_id(tenant, "professor") if role is Role.PROFESSOR else None,
            student_id=demo_id(tenant, "student") if role is Role.STUDENT else None,
        )
        tx.add(member)
        tx.flush()
        department = Department(
            tenant_id=tenant,
            faculty_id=demo_id(tenant, "faculty"),
            code="OTHER",
            name="Synthetic second department",
        )
        tx.add(department)
        tx.flush()
        other_department = department.id
        if not platform:
            grant = RoleGrant(
                tenant_id=tenant,
                membership_id=member.id,
                role=role,
                faculty_id=demo_id(tenant, "faculty") if role is Role.FACULTY_MANAGER else None,
                department_id=demo_id(tenant, "department")
                if role is Role.DEPARTMENT_MANAGER
                else None,
            )
            tx.add(grant)
            tx.flush()
            grant_id = grant.id
    path = f"/api/v1/universities/{tenant}/dashboards/{role}"
    with client(settings, Mailbox()) as browser:
        assert browser.get("/api/v1/dashboards").status_code == 401
        login(browser, email, password=password)
        discovery = browser.get("/api/v1/dashboards").json()
        if platform:
            assert discovery["universities"] == []
            available = discovery["platform"]["universities"]
            before = len(available)
            assert any(row["university_id"] == str(tenant) for row in available)
            assert all(
                set(row) == {"university_id", "code", "name", "onboarded", "pending_invitations"}
                for row in available
            )
            seed_academics(database, "demo-platform-new-" + tag)
            assert (
                len(browser.get("/api/v1/dashboards").json()["platform"]["universities"])
                == before + 1
            )
            assert (
                browser.get(
                    f"/api/v1/universities/{tenant}/dashboards/university_admin"
                ).status_code
                == 404
            )
            with database.tenant_transaction(tenant) as tx:
                root = tx.get(Account, actor_id)
                assert root is not None
                root.platform_admin = False
            assert browser.get("/api/v1/dashboards").json()["platform"] is None
            return
        assert discovery["platform"] is None
        assert [(row["university_id"], row["roles"]) for row in discovery["universities"]] == [
            (str(tenant), [role.value])
        ]
        assert "no-store" in browser.get(path).headers["cache-control"]
        response = browser.get(path, params={"semester_id": str(term)})
        assert response.status_code == 200, response.text
        view = response.json()
        assert view["semester_id"] == str(term) and view["generated_at"]
        assert view["university_id"] == str(tenant)
        assert view["semester_revision"] == 1
        assert browser.get(path.replace(str(tenant), str(foreign))).status_code == 404
        assert (
            browser.get(path, params={"semester_id": str(demo_id(foreign, "semester"))}).json()[
                "code"
            ]
            == "dashboard_invalid_term"
        )
        if role is Role.DEPARTMENT_MANAGER:
            assert (
                browser.get(path, params={"department_id": str(other_department)}).status_code
                == 404
            )
            assert str(other_department) not in response.text
        if role is Role.AUDITOR:
            assert view["links"] == []
            assert view["metrics"]["jobs"] == 0
        if role in {Role.PROFESSOR, Role.STUDENT}:
            assert view["metrics"]["published_meetings"] == 0
            assert view["status"] == "no_published_schedule"
        choices = browser.get(path).json()["terms"]
        with database.tenant_transaction(tenant) as tx:
            tx.add(
                Semester(
                    tenant_id=tenant,
                    academic_year_id=demo_id(tenant, "year"),
                    code="DASH25",
                    starts_on=START,
                    ends_on=END,
                )
            )
        assert len(browser.get(path).json()["terms"]) == len(choices) + 1
        with database.tenant_transaction(tenant) as tx:
            expiring = tx.scalar(select(RoleGrant).where(RoleGrant.id == grant_id))
            assert expiring is not None
            expiring.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        expired = browser.get(path)
        assert expired.status_code == 403 and expired.json()["code"] == "dashboard_grant_expired"
        assert browser.get("/api/v1/dashboards").json()["universities"] == []
        with database.tenant_transaction(tenant) as tx:
            revoking = tx.get(RoleGrant, grant_id)
            assert revoking is not None
            revoking.expires_at = None
            revoking.archived_at = datetime.now(UTC)
        assert browser.get(path).status_code == 404


def test_timed_invitation_and_multiple_roles_keep_dashboard_grants_separate(
    environment: tuple[Database, Settings],
) -> None:
    database, settings = environment
    tenant = seed_academics(database, "demo-timed-" + uuid4().hex[:12])
    platform_email, admin_email, participant_email = address(), address(), address()
    create_platform_admin(database, platform_email, PASSWORD)
    mailbox = Mailbox()
    expires = datetime.now(UTC) + timedelta(days=1)
    with (
        client(settings, mailbox) as platform,
        client(settings, mailbox) as admin,
        client(settings, mailbox) as attendee,
    ):
        login(platform, platform_email)
        enroll(platform, admin, mailbox, tenant, admin_email, "university_admin")
        enroll(
            admin,
            attendee,
            mailbox,
            tenant,
            participant_email,
            "student",
            student_id=str(demo_id(tenant, "student")),
            grant_expires_at=expires.isoformat(),
        )
        enroll(
            admin,
            attendee,
            mailbox,
            tenant,
            participant_email,
            "department_manager",
            department_id=str(demo_id(tenant, "department")),
        )
        prefix = f"/api/v1/universities/{tenant}"
        grants = attendee.get(prefix + "/me/grants").json()
        assert {item["role"] for item in grants} == {"student", "department_manager"}
        student = next(item for item in grants if item["role"] == "student")
        assert datetime.fromisoformat(student["expires_at"]) == expires
        params = {"semester_id": str(demo_id(tenant, "semester"))}
        personal = attendee.get(prefix + "/dashboards/student", params=params).json()
        scoped = attendee.get(prefix + "/dashboards/department_manager", params=params).json()
        assert "programs" not in personal["metrics"]
        assert "programs" in scoped["metrics"]
        assert "department" not in personal["links"]
        assert "department" in scoped["links"]
        assert admin.delete(f"{prefix}/grants/{student['id']}").status_code == 204
        assert attendee.get(prefix + "/dashboards/student").status_code == 404
        assert attendee.get(prefix + "/dashboards/department_manager").status_code == 200
