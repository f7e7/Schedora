import os
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pyotp
import pytest
from alembic.config import Config
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select, update
from sqlalchemy.exc import DBAPIError
from test_academics_integration import migrated_database as migrated_database

from schedora.academics.catalog import Course, Department
from schedora.academics.seed import demo_id, seed_academics
from schedora.app import create_app
from schedora.config import Settings
from schedora.database import Database
from schedora.identity.access import Access
from schedora.identity.admin import create_platform_admin, provision_runtime
from schedora.identity.auth import Auth, IdentityError
from schedora.identity.models import Account, LoginSession
from schedora.identity.policy import Permission, Scope

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("SCHEDORA_RUN_ACADEMIC_INTEGRATION") != "1",
        reason="requires an isolated PostgreSQL test server",
    ),
]

ORIGIN = "https://schedora.test"
PASSWORD = "synthetic password for identity tests"
PREFIX = "/api/v1"


class Mailbox:
    def __init__(self) -> None:
        self.messages: dict[tuple[str, str], str] = {}

    def send(self, recipient: str, purpose: str, code: str) -> None:
        self.messages[recipient, purpose] = code


@pytest.fixture(scope="module")
def environment(migrated_database: tuple[Database, Config]) -> Iterator[tuple[Database, Settings]]:
    database = migrated_database[0]
    role = f"schedora_identity_{uuid4().hex}"
    url = database.engine.url.set(username=role, password=uuid4().hex)
    runtime = SecretStr(url.render_as_string(hide_password=False))
    owner_url = SecretStr(database.engine.url.render_as_string(hide_password=False))
    provision_runtime(database, Settings(database_url=owner_url, runtime_database_url=runtime))
    try:
        yield (
            database,
            Settings(
                database_url=runtime,
                environment="test",
                auth_origin=ORIGIN,
                secure_cookies=True,
                mfa_key=SecretStr(Fernet.generate_key().decode()),
            ),
        )
    finally:
        with database.engine.begin() as connection:
            connection.exec_driver_sql(f"DROP OWNED BY {role}")
            connection.exec_driver_sql(f"DROP ROLE {role}")


def address() -> str:
    return f"{uuid4().hex}@example.test"


def login(client: TestClient, email: str, *, password: str = PASSWORD) -> None:
    response = client.post(PREFIX + "/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    cookie = response.headers["set-cookie"]
    assert "Secure" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie
    client.headers["X-CSRF-Token"] = response.json()["csrf_token"]


def enroll(
    sender: TestClient,
    receiver: TestClient,
    mailbox: Mailbox,
    tenant: UUID,
    email: str,
    role: str,
    **scope: str,
) -> None:
    response = sender.post(
        f"{PREFIX}/universities/{tenant}/invitations",
        json={"email": email, "role": role, **scope},
    )
    assert response.status_code == 202, response.text
    body = {"code": mailbox.messages[email, "invitation"], "password": PASSWORD}
    accept = receiver.post(PREFIX + "/auth/invitations/accept", json=body)
    assert accept.status_code == 204, accept.text
    assert receiver.post(PREFIX + "/auth/invitations/accept", json=body).status_code == 400
    login(receiver, email)


def client(settings: Settings, mailbox: Mailbox, *, source_ip: str = "testclient") -> TestClient:
    return TestClient(
        create_app(settings, mailer=mailbox),
        base_url=ORIGIN,
        headers={"Origin": ORIGIN},
        client=(source_ip, 50000),
    )


def test_scopes_multiple_roles_revocation_and_escalation(
    environment: tuple[Database, Settings],
) -> None:
    database, settings = environment
    mailbox = Mailbox()
    platform_email, admin_email, manager_email = address(), address(), address()
    create_platform_admin(database, platform_email, PASSWORD)
    tenant = seed_academics(database, "demo-identity-scopes")
    other = seed_academics(database, "demo-identity-other")
    target = f"{PREFIX}/universities/{tenant}"
    course = demo_id(tenant, "course")
    with database.tenant_transaction(tenant) as session:
        department = Department(
            tenant_id=tenant,
            faculty_id=demo_id(tenant, "faculty"),
            code="OTHER",
            name="Synthetic second department",
        )
        session.add(department)
        session.flush()
        hidden = Course(
            tenant_id=tenant,
            department_id=department.id,
            code="HIDDEN",
            title="Synthetic restricted course",
            academic_credits=2,
        )
        session.add(hidden)
        session.flush()
        hidden_id = hidden.id
    with (
        client(settings, mailbox) as platform,
        client(settings, mailbox) as admin,
        client(settings, mailbox) as manager,
    ):
        login(platform, platform_email)
        assert platform.get(f"{target}/courses/{course}").status_code == 404
        enroll(platform, admin, mailbox, tenant, admin_email, "university_admin")
        enroll(
            admin,
            manager,
            mailbox,
            tenant,
            manager_email,
            "department_manager",
            department_id=str(demo_id(tenant, "department")),
        )
        assert manager.get(f"{target}/courses/{course}").status_code == 200
        assert manager.get(f"{target}/courses/{hidden_id}").status_code == 404
        assert manager.get(f"{target}/courses/{demo_id(other, 'course')}").status_code == 404
        assert (
            manager.get(
                f"{PREFIX}/universities/{other}/courses/{demo_id(other, 'course')}",
                headers={"X-Tenant-ID": str(tenant)},
            ).status_code
            == 404
        )
        assert (
            manager.post(
                f"{target}/invitations",
                json={
                    "email": address(),
                    "role": "university_admin",
                },
            ).status_code
            == 403
        )
        assert (
            admin.post(
                f"{target}/invitations",
                json={
                    "email": address(),
                    "role": "university_admin",
                },
            ).status_code
            == 403
        )
        assert (
            admin.post(
                f"{target}/invitations",
                json={
                    "email": address(),
                    "role": "platform_admin",
                },
            ).status_code
            == 422
        )
        assert (
            admin.post(
                f"{target}/invitations",
                json={
                    "email": address(),
                    "role": "department_manager",
                    "department_id": str(demo_id(other, "department")),
                },
            ).status_code
            == 404
        )
        enroll(admin, manager, mailbox, tenant, manager_email, "auditor")
        grants = manager.get(f"{target}/me/grants").json()
        assert {entry["role"] for entry in grants} == {"auditor", "department_manager"}
        assert manager.get(f"{target}/courses/{hidden_id}").status_code == 200
        assert manager.get(f"{target}/audit").status_code == 200
        auditor = next(entry["id"] for entry in grants if entry["role"] == "auditor")
        reinvite = admin.post(
            f"{target}/invitations", json={"email": manager_email, "role": "auditor"}
        )
        assert reinvite.status_code == 202
        pending = mailbox.messages[manager_email, "invitation"]
        assert admin.delete(f"{target}/grants/{auditor}").status_code == 204
        assert (
            manager.post(
                PREFIX + "/auth/invitations/accept", json={"code": pending, "password": PASSWORD}
            ).status_code
            == 400
        )
        assert manager.get(f"{target}/courses/{hidden_id}").status_code == 404
        assert manager.get(f"{target}/audit").status_code == 404
        assert manager.delete(f"{target}/grants/{auditor}").status_code == 404
        assert (
            manager.post(
                PREFIX + "/platform/universities",
                json={
                    "code": "FORGED",
                    "name": "Synthetic",
                },
            ).status_code
            == 403
        )

    runtime = Database(settings.connection_url())
    try:
        auth = Auth(runtime, settings, mailbox)
        credentials = auth.login(manager_email, PASSWORD, None, "unit-service")
        principal = auth.principal(credentials.token)
        for permission in (
            Permission.EXPORT,
            Permission.JOB_READ,
            Permission.FILE_READ,
            Permission.FILE_WRITE,
        ):
            with pytest.raises(IdentityError, match="not_found"):
                Access(auth).authorize(principal, tenant, permission, Scope())
        with runtime.engine.begin() as connection:
            assert connection.execute(select(Course.id)).all() == []
        with pytest.raises(DBAPIError), runtime.sessions.begin() as session:
            session.execute(
                update(Account).where(Account.email == manager_email).values(platform_admin=True)
            )
    finally:
        runtime.close()


def test_personal_idor_and_on_premise_mode(environment: tuple[Database, Settings]) -> None:
    database, settings = environment
    mailbox = Mailbox()
    owner_email, admin_email, student_email = address(), address(), address()
    create_platform_admin(database, owner_email, PASSWORD)
    tenant = seed_academics(database, "demo-identity-personal")
    other = seed_academics(database, "demo-identity-premise-other")
    target = f"{PREFIX}/universities/{tenant}"
    with (
        client(settings, mailbox) as owner,
        client(settings, mailbox) as admin,
        client(settings, mailbox) as student,
    ):
        login(owner, owner_email)
        enroll(owner, admin, mailbox, tenant, admin_email, "university_admin")
        enroll(owner, admin, mailbox, other, admin_email, "university_admin")
        enroll(
            admin,
            student,
            mailbox,
            tenant,
            student_email,
            "student",
            student_id=str(demo_id(tenant, "student")),
        )
        assert student.get(f"{target}/me/student").json()["id"] == str(demo_id(tenant, "student"))
        assert student.get(f"{target}/me/professor").status_code == 404
        assert student.get(f"{target}/courses/{demo_id(tenant, 'course')}").status_code == 404
        assert student.get(f"{PREFIX}/universities/{other}/me/student").status_code == 404
        for resource in ("exports", "jobs", "files"):
            assert student.get(f"{target}/{resource}/{uuid4()}").status_code == 404
    local = settings.model_copy(update={"deployment_mode": "on_premise", "university_id": tenant})
    with client(local, mailbox) as admin:
        login(admin, admin_email)
        assert admin.get(f"{target}/courses/{demo_id(tenant, 'course')}").status_code == 200
        assert (
            admin.get(
                f"{PREFIX}/universities/{other}/courses/{demo_id(other, 'course')}"
            ).status_code
            == 404
        )


def test_reset_csrf_and_session_expiry(environment: tuple[Database, Settings]) -> None:
    database, settings = environment
    mailbox = Mailbox()
    email = address()
    create_platform_admin(database, email, PASSWORD)
    with client(settings, mailbox) as browser:
        login(browser, email)
        assert (
            browser.post(PREFIX + "/auth/logout", headers={"X-CSRF-Token": "forged"}).status_code
            == 403
        )
        assert (
            browser.post(
                PREFIX + "/auth/logout", headers={"Origin": "https://other.test"}
            ).status_code
            == 403
        )
        assert (
            browser.post(PREFIX + "/auth/password/recovery", json={"email": email}).status_code
            == 202
        )
        assert (
            browser.post(PREFIX + "/auth/password/recovery", json={"email": address()}).status_code
            == 202
        )
        body = {"code": mailbox.messages[email, "password reset"], "password": PASSWORD + " new"}
        assert browser.post(PREFIX + "/auth/password/reset", json=body).status_code == 204
        assert browser.get(PREFIX + "/auth/session").status_code == 401
        assert browser.post(PREFIX + "/auth/password/reset", json=body).status_code == 400
        assert (
            browser.post(
                PREFIX + "/auth/login", json={"email": email, "password": PASSWORD}
            ).status_code
            == 401
        )
        login(browser, email, password=body["password"])
        account_id = UUID(browser.get(PREFIX + "/auth/session").json()["account_id"])
        with database.sessions.begin() as session:
            session.execute(
                update(LoginSession)
                .where(LoginSession.account_id == account_id)
                .values(idle_until=datetime.now(UTC) - timedelta(seconds=1))
            )
        assert browser.get(PREFIX + "/auth/session").status_code == 401
        login(browser, email, password=body["password"])
        assert browser.post(PREFIX + "/auth/logout").status_code == 204
        assert browser.get(PREFIX + "/auth/session").status_code == 401


def test_optional_mfa_blocks_missing_and_replayed_codes(
    environment: tuple[Database, Settings],
) -> None:
    database, settings = environment
    mailbox = Mailbox()
    email = address()
    create_platform_admin(database, email, PASSWORD)
    with client(settings, mailbox) as browser:
        login(browser, email)
        response = browser.post(PREFIX + "/auth/mfa/enroll", json={"password": PASSWORD})
        assert response.status_code == 200, response.text
        totp = pyotp.parse_uri(response.json()["provisioning_uri"])
        assert isinstance(totp, pyotp.TOTP)
        current = totp.now()
        assert (
            browser.post(
                PREFIX + "/auth/mfa/confirm", json={"password": PASSWORD, "otp": current}
            ).status_code
            == 204
        )
        assert browser.get(PREFIX + "/auth/session").status_code == 401
        body = {"email": email, "password": PASSWORD}
        assert browser.post(PREFIX + "/auth/login", json=body).status_code == 401
        assert (
            browser.post(PREFIX + "/auth/login", json={**body, "otp": current}).status_code == 401
        )
        next_code = totp.at(int(datetime.now(UTC).timestamp()) + 30)
        assert (
            browser.post(PREFIX + "/auth/login", json={**body, "otp": next_code}).status_code == 200
        )
