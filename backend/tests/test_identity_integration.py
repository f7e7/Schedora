import os
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pyotp
import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError

from schedora.api.app import create_app
from schedora.application.academic_service import AcademicService
from schedora.application.identity import IdentityError, IdentityService, digest, now_utc
from schedora.application.jobs import TenantContext
from schedora.application.schedule_versions import Placement, ScheduleVersions
from schedora.application.snapshot_service import SnapshotService
from schedora.config import Settings
from schedora.domains.workload.shares import InstructorShare
from schedora.identity_admin import bind_oidc, prune_tenant
from schedora.infrastructure.storage import create_storage
from schedora.persistence.academic_repository import AcademicRepository
from schedora.persistence.database import Database
from schedora.persistence.jobs import JobRow
from schedora.persistence.models.academic import Course
from schedora.persistence.models.evidence import (
    PublicationRecord,
    ScheduleApproval,
    ValidationReport,
)
from schedora.persistence.models.identity import Account, LoginSession, Membership, TenantFile
from schedora.persistence.models.scheduling import AssignmentInstructor
from schedora.seed_academic import SeedIds, load_demo

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("SCHEDORA_RUN_INTEGRATION_TESTS") != "1",
        reason="requires migrated PostgreSQL and Redis",
    ),
]

ORIGIN = "https://schedora.example.com"
AUTH = "/api/v1/auth"
SESSION_COOKIE = "__Host-schedora_session"
INITIAL = "synthetic exam password"
REPLACEMENT = "another synthetic phrase"


def address() -> str:
    return f"identity-{uuid4().hex}@example.com"


def seed(database: Database) -> SeedIds:
    return load_demo(database, f"demo-id-{uuid4().hex[:15]}")


@dataclass
class Mailbox:
    messages: list[tuple[str, str, str]] = field(default_factory=list)

    def send(self, recipient: str, action: str, token: str) -> None:
        self.messages.append((recipient, action, token))

    def token(self, recipient: str, action: str) -> str:
        return next(
            token
            for email, kind, token in reversed(self.messages)
            if (email, kind) == (recipient, action)
        )


@dataclass
class Environment:
    database: Database
    settings: Settings
    app: FastAPI
    mail: Mailbox

    def account(self, email: str, *, platform: bool = False) -> UUID:
        password_hash = IdentityService(self.database, self.settings).hash_new_password(INITIAL)
        with self.database.transaction() as session:
            row = Account(email=email, password_hash=password_hash, platform_admin=platform)
            session.add(row)
            session.flush()
            return row.id

    def client(self, number: int) -> TestClient:
        client = TestClient(
            self.app,
            base_url=ORIGIN,
            client=(f"test-{uuid4().hex}-{number}", 40000),
            headers={"Origin": ORIGIN},
        )
        return client


@pytest.fixture(scope="module")
def runtime_database() -> Iterator[tuple[Database, SecretStr]]:
    settings = Settings()  # type: ignore[call-arg]
    database = Database(settings)
    suffix = uuid4().hex
    api, worker = f"test_api_{suffix}", f"test_worker_{suffix}"
    password = uuid4().hex
    sql = (Path(__file__).resolve().parents[1] / "ops/postgres-runtime.sql").read_text()
    with database.engine.begin() as connection:
        connection.exec_driver_sql(f"CREATE ROLE {api} LOGIN PASSWORD '{password}'")
        connection.exec_driver_sql(f"CREATE ROLE {worker} NOLOGIN")
    statements = sql.replace("schedora_api", api).replace("schedora_worker", worker)
    with database.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        connection.exec_driver_sql(statements)
    url = database.engine.url.set(username=api, password=password)
    try:
        yield database, SecretStr(url.render_as_string(hide_password=False))
    finally:
        with database.engine.begin() as connection:
            connection.exec_driver_sql(f"DROP OWNED BY {api}, {worker}")
            connection.exec_driver_sql(f"DROP ROLE {api}, {worker}")
        database.close()


@pytest.fixture
def env(runtime_database: tuple[Database, SecretStr], tmp_path: Path) -> Environment:
    database, restricted_url = runtime_database
    settings = Settings(  # type: ignore[call-arg]
        environment="test",
        api_database_url=restricted_url,
        identity_key=SecretStr(Fernet.generate_key().decode()),
        auth_origin=ORIGIN,
        storage_directory=tmp_path,
        oidc_issuer="https://login.example.com",
        oidc_client_id="test-client",
        oidc_client_secret=SecretStr("synthetic application client secret"),
    )
    mail = Mailbox()
    return Environment(database, settings, create_app(settings, mailer=mail), mail)


def login(client: TestClient, email: str, password: str = INITIAL, code: str | None = None) -> None:
    result = client.post(f"{AUTH}/login", json={"email": email, "password": password, "code": code})
    assert result.status_code == 200, result.text
    assert "Secure" in result.headers["set-cookie"]
    assert "HttpOnly" in result.headers["set-cookie"]
    assert "SameSite=lax" in result.headers["set-cookie"]
    assert result.headers["cache-control"] == "no-store"
    client.headers["X-CSRF-Token"] = result.json()["csrf_token"]


def invite(
    sender: TestClient,
    receiver: TestClient,
    mail: Mailbox,
    tenant: UUID,
    email: str,
    role: str,
    *,
    existing: bool = False,
    **scope: str,
) -> None:
    response = sender.post(
        f"/api/v1/tenants/{tenant}/invitations",
        json={
            "email": email,
            "role": role,
            **scope,
        },
    )
    assert response.status_code == 202, response.text
    secret = mail.token(email, "invitation")
    body = {"token": secret, "password": None if existing else INITIAL}
    response = receiver.post(f"{AUTH}/invitation/accept", json=body)
    assert response.status_code == 200, response.text
    assert response.json() == {"tenant_id": str(tenant)}
    assert receiver.post(f"{AUTH}/invitation/accept", json=body).status_code == 400
    login(receiver, email)


def admin(env: Environment, platform: TestClient, client: TestClient, tenant: UUID) -> str:
    email = address()
    invite(platform, client, env.mail, tenant, email, "university_admin")
    return email


def add_schedule(database: Database, ids: SeedIds, *, publish: bool) -> tuple[UUID, UUID, UUID]:
    ctx = TenantContext(ids.university, ids.actor)
    term = ids.key("semester")
    if publish:
        AcademicService(database).approve_component_team(
            ctx,
            ids.key("component"),
            (InstructorShare(ids.key("professor-A"), "lead", Decimal("1")),),
        )
    snapshot_id = SnapshotService(database).capture(ctx, term, ids.key("solver"))
    schedules = ScheduleVersions(database)
    version = schedules.create_draft(ctx, snapshot_id, "complete")
    start = datetime(2026, 9, 8, 8, tzinfo=UTC)
    placement = Placement(
        ids.key("occurrence"), start, start + timedelta(hours=2), ids.key("space")
    )
    assignment = schedules.add_placement(ctx, version, placement, 1)
    if publish:
        with database.tenant_transaction(ids.university) as session:
            repo = AcademicRepository(session, ids.university)
            repo.add(
                AssignmentInstructor(
                    tenant_id=ids.university,
                    semester_id=term,
                    assignment_id=assignment,
                    component_id=ids.key("component"),
                    schedule_version_id=version,
                    professor_id=ids.key("professor-A"),
                )
            )
    schedules.seal(ctx, version, 2)
    with database.tenant_transaction(ids.university) as session:
        repo = AcademicRepository(session, ids.university)
        report = repo.add(
            ValidationReport(
                tenant_id=ids.university,
                semester_id=term,
                schedule_version_id=version,
                validator_version="fixture",
                passed=True,
                violation_count=0,
            )
        )
        if publish:
            approval = repo.add(
                ScheduleApproval(
                    tenant_id=ids.university,
                    semester_id=term,
                    schedule_version_id=version,
                    stage="fixture-review",
                    reviewer_id=ids.actor,
                    approved=True,
                )
            )
            repo.add(
                PublicationRecord(
                    tenant_id=ids.university,
                    semester_id=term,
                    schedule_version_id=version,
                    validation_report_id=report.id,
                    validation_passed=True,
                    approval_id=approval.id,
                    approval_granted=True,
                    published_by=ids.actor,
                )
            )
        return version, report.id, assignment


def test_tenant_routes_reject_forged_ids_and_enforce_live_grants(env: Environment) -> None:
    a, b = seed(env.database), seed(env.database)
    email = address()
    env.account(email, platform=True)
    with env.client(1) as platform, env.client(2) as first, env.client(3) as second:
        login(platform, email)
        assert (
            first.get(f"/api/v1/tenants/{a.university}/courses/{a.key('course-MATH')}").status_code
            == 401
        )
        admin(env, platform, first, a.university)
        admin(env, platform, second, b.university)
        assert (
            platform.post(
                "/api/v1/platform/universities",
                json={
                    "code": f"test-{uuid4().hex[:12]}",
                    "name": "Synthetic",
                    "timezone": "UTC",
                },
            ).status_code
            == 201
        )
        assert first.get(f"{AUTH}/session").json()["tenants"] == [str(a.university)]

        version, report, _ = add_schedule(env.database, b, publish=False)
        own = f"/api/v1/tenants/{a.university}"
        foreign = f"/api/v1/tenants/{b.university}"
        one_record = f"/courses/{a.key('course-MATH')}"
        assert (
            first.get(own + one_record, headers={"X-Tenant-ID": str(b.university)}).status_code
            == 200
        )
        assert platform.get(own + one_record).status_code == 404
        file_info = second.post(
            foreign + "/files",
            params={"filename": "synthetic.txt"},
            content=b"x" * 20000,
        )
        assert file_info.status_code == 201, file_info.text
        file_id = file_info.json()["file_id"]
        probe = second.post(foreign + "/jobs/probes", json={"idempotency_key": "test-key"})
        assert probe.status_code == 202, probe.text
        assert (
            second.post(foreign + "/jobs/probes", json={"idempotency_key": "test-key"}).json()
            == probe.json()
        )
        job_id = probe.json()["job_id"]
        protected = [
            f"/courses/{b.key('course-MATH')}",
            f"/schedules/{version}",
            f"/reports/{report}",
            f"/files/{file_id}",
            f"/jobs/{job_id}",
        ]
        for path in protected:
            response = second.get(foreign + path)
            assert response.status_code == 200, (path, response.text)
            for url in (own + path, foreign + path):
                denied = first.get(url, headers={"X-Tenant-ID": str(b.university)})
                assert denied.status_code == 404, (path, denied.text)
        assert second.post(foreign + f"/reports/{report}/export").status_code == 403
        assert (
            second.put(
                foreign + "/privacy",
                json={
                    "file_retention_days": 1,
                    "audit_retention_days": 14,
                    "allow_exports": True,
                },
            ).status_code
            == 204
        )
        assert second.post(foreign + f"/reports/{report}/export").status_code == 200
        assert first.post(foreign + f"/reports/{report}/export").status_code == 404
        assert second.get(foreign + "/audit").status_code == 200
        assert first.get(foreign + "/audit").status_code == 404
        assert (
            first.post(
                own + "/invitations",
                json={
                    "email": address(),
                    "role": "department_manager",
                    "department_id": str(b.key("MATH")),
                },
            ).status_code
            == 404
        )
        assert (
            first.post(
                own + "/invitations",
                json={
                    "email": address(),
                    "role": "university_admin",
                },
            ).status_code
            == 403
        )

        operator_email = address()
        with env.client(4) as operator:
            invite(first, operator, env.mail, a.university, operator_email, "scheduling_operator")
            assert operator.get(own + one_record).status_code == 200
            assert operator.get(own + "/grants").status_code == 403
            assert (
                operator.post(
                    own + "/invitations",
                    json={
                        "email": address(),
                        "role": "university_admin",
                    },
                ).status_code
                == 403
            )
            grants = first.get(own + "/grants").json()
            old_id = next(item["id"] for item in grants if item["role"] == "scheduling_operator")
            assert first.delete(own + f"/grants/{old_id}").status_code == 204
            assert operator.get(own + one_record).status_code == 404
            assert operator.get(f"{AUTH}/session").json()["tenants"] == []

        pending_email = address()
        assert (
            first.post(
                own + "/invitations",
                json={
                    "email": pending_email,
                    "role": "auditor",
                },
            ).status_code
            == 202
        )
        assert (
            first.post(
                own + "/invitations",
                json={
                    "email": address(),
                    "role": "platform_admin",
                },
            ).status_code
            == 403
        )
        grant_id = platform.get(own + "/grants").json()[0]["id"]
        assert platform.delete(own + f"/grants/{grant_id}").status_code == 204
        pending = env.mail.token(pending_email, "invitation")
        assert (
            first.post(
                f"{AUTH}/invitation/accept",
                json={
                    "token": pending,
                    "password": INITIAL,
                },
            ).status_code
            == 400
        )


def test_scoped_courses_and_personal_published_assignments(env: Environment) -> None:
    tenant = seed(env.database)
    version, _, assignment = add_schedule(env.database, tenant, publish=True)
    unpublished, _, _ = add_schedule(env.database, tenant, publish=False)
    email = address()
    env.account(email, platform=True)
    prefix = f"/api/v1/tenants/{tenant.university}"
    with env.client(1) as platform, env.client(2) as manager, env.client(3) as member:
        login(platform, email)
        admin(env, platform, manager, tenant.university)
        person = address()
        invite(
            manager,
            member,
            env.mail,
            tenant.university,
            person,
            "department_manager",
            department_id=str(tenant.key("COMP")),
        )
        assert member.get(prefix + f"/courses/{tenant.key('course-COMP')}").status_code == 200
        assert member.get(prefix + f"/courses/{tenant.key('course-MATH')}").status_code == 404
        assert member.get(prefix + f"/schedules/{version}").status_code == 404
        invite(
            manager,
            member,
            env.mail,
            tenant.university,
            person,
            "student",
            existing=True,
            student_id=str(tenant.key("student")),
        )
        personal = member.get(prefix + f"/schedules/{version}")
        assert personal.status_code == 200, personal.text
        assert [row["id"] for row in personal.json()["assignments"]] == [str(assignment)]
        assert member.get(prefix + f"/schedules/{unpublished}").status_code == 404
        assert (
            member.post(prefix + "/jobs/probes", json={"idempotency_key": "blocked"}).status_code
            == 403
        )
        for num, (label, expected) in enumerate((("professor-A", 200), ("professor-B", 404)), 4):
            with env.client(num) as teacher:
                invite(
                    manager,
                    teacher,
                    env.mail,
                    tenant.university,
                    address(),
                    "professor",
                    professor_id=str(tenant.key(label)),
                )
                assert teacher.get(prefix + f"/schedules/{version}").status_code == expected
                assert teacher.get(prefix + f"/schedules/{unpublished}").status_code == 404


def test_authentication_expiry_recovery_mfa_and_login_protection(
    env: Environment,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    email, unknown = address(), address()
    account_id = env.account(email)
    with env.client(1) as first, env.client(2) as second:
        assert first.get(f"{AUTH}/session").status_code == 401
        bad_headers = {"Origin": "https://foreign.example.com"}
        assert (
            first.post(
                f"{AUTH}/login",
                headers=bad_headers,
                json={
                    "email": email,
                    "password": INITIAL,
                },
            ).status_code
            == 403
        )
        login(first, email)
        login(second, email)
        csrf = first.headers.pop("X-CSRF-Token")
        assert first.post(f"{AUTH}/logout").status_code == 403
        first.headers["X-CSRF-Token"] = csrf
        token = first.cookies[SESSION_COOKIE]
        with env.database.transaction() as session:
            session.execute(
                update(LoginSession)
                .where(LoginSession.token_digest == digest(token))
                .values(expires_at=now_utc() - timedelta(seconds=1))
            )
        assert first.get(f"{AUTH}/session").status_code == 401
        login(first, email)

        for target in (email, unknown):
            recovery = first.post(f"{AUTH}/password/recovery", json={"email": target})
            assert recovery.status_code == 202 and recovery.json() == {"status": "accepted"}
        assert all(item[0] != unknown for item in env.mail.messages)
        token = env.mail.token(email, "reset")
        reset = {"token": token, "password": REPLACEMENT}
        assert first.post(f"{AUTH}/password/reset", json=reset).status_code == 204
        assert first.post(f"{AUTH}/password/reset", json=reset).status_code == 400
        assert first.get(f"{AUTH}/session").status_code == 401
        assert second.get(f"{AUTH}/session").status_code == 401
        assert (
            first.post(f"{AUTH}/login", json={"email": email, "password": INITIAL}).status_code
            == 401
        )
        login(first, email, REPLACEMENT)

        begun = first.post(f"{AUTH}/mfa/enrollment", json={"password": REPLACEMENT})
        assert begun.status_code == 200, begun.text
        totp = pyotp.parse_uri(begun.json()["provisioning_uri"])
        assert isinstance(totp, pyotp.TOTP)
        instant = now_utc()
        monkeypatch.setattr("schedora.application.identity.now_utc", lambda: instant)
        code = totp.at(instant)
        mfa = first.post(f"{AUTH}/mfa/confirm", json={"code": code})
        assert mfa.status_code == 200, mfa.text
        assert (
            first.post(
                f"{AUTH}/login",
                json={
                    "email": email,
                    "password": REPLACEMENT,
                    "code": code,
                },
            ).status_code
            == 401
        )
        instant += timedelta(seconds=30)
        login(first, email, REPLACEMENT, totp.at(instant))
        with env.database.transaction() as session:
            account = session.get(Account, account_id)
            assert account is not None and account.mfa_secret and account.mfa_secret != totp.secret
        assert first.post(f"{AUTH}/logout?all_sessions=true").status_code == 204
        assert first.get(f"{AUTH}/session").status_code == 401

        for _ in range(8):
            assert (
                second.post(
                    f"{AUTH}/login",
                    json={
                        "email": unknown,
                        "password": REPLACEMENT,
                    },
                ).status_code
                == 401
            )
        limited = second.post(f"{AUTH}/login", json={"email": unknown, "password": REPLACEMENT})
        assert limited.status_code == 429 and limited.headers["retry-after"] == "60"


def test_database_policy_and_on_premise_mode(env: Environment) -> None:
    a, b = seed(env.database), seed(env.database)
    email = address()
    env.account(email, platform=True)
    with env.client(1) as platform, env.client(2) as first, env.client(3) as second:
        login(platform, email)
        admin(env, platform, first, a.university)
        admin(env, platform, second, b.university)
        prefix = f"/api/v1/tenants/{a.university}"
        assert (
            first.post(prefix + "/jobs/probes", json={"idempotency_key": "test-key"}).status_code
            == 202
        )
        result = first.post(prefix + "/files", params={"filename": "test.txt"}, content=b"test")
        file_id = UUID(result.json()["file_id"])
        account_id = UUID(first.get(f"{AUTH}/session").json()["account_id"])

    restricted = Database(env.settings, url=env.settings.api_database_url)
    try:
        with restricted.transaction() as session:
            assert list(session.scalars(select(Membership.tenant_id))) == []
            assert list(session.scalars(select(JobRow.id))) == []
            session.execute(
                text("SELECT set_config('schedora.account_id', :actor, true)"),
                {"actor": str(account_id)},
            )
            assert list(session.scalars(select(Membership.tenant_id))) == [a.university]

        with restricted.tenant_transaction(b.university) as session:
            assert list(session.scalars(select(Membership.account_id))) != [account_id]
            assert session.get(TenantFile, (a.university, file_id)) is None
            assert session.get(Course, (a.university, a.key("course-MATH"))) is None
            assert not list(
                session.scalars(select(JobRow.id).where(JobRow.tenant_id == a.university))
            )
        with (
            pytest.raises(DBAPIError) as denied,
            restricted.tenant_transaction(b.university) as session,
        ):
            session.add(
                TenantFile(
                    tenant_id=a.university,
                    filename="forged.txt",
                    size_bytes=1,
                    created_by=account_id,
                )
            )
        assert getattr(denied.value.orig, "sqlstate", None) == "42501"
        with pytest.raises(DBAPIError) as elevation, restricted.transaction() as session:
            session.execute(
                update(Account).where(Account.id == account_id).values(platform_admin=True)
            )
        assert getattr(elevation.value.orig, "sqlstate", None) == "42501"
    finally:
        restricted.close()

    on_prem = env.settings.model_copy(
        update={
            "deployment_mode": "on_premise",
            "on_premise_tenant_id": a.university,
        }
    )
    with TestClient(
        create_app(on_prem, mailer=env.mail), base_url=ORIGIN, headers={"Origin": ORIGIN}
    ) as client:
        login(client, email)
        assert client.get(f"/api/v1/tenants/{b.university}/grants").status_code == 404
        assert client.get(f"/api/v1/tenants/{a.university}/grants").status_code == 200
        assert (
            client.post(
                "/api/v1/platform/universities",
                json={
                    "code": "another",
                    "name": "Another",
                    "timezone": "UTC",
                },
            ).status_code
            == 409
        )

    assert (env.settings.storage_directory / str(a.university) / str(file_id)).is_file()
    with env.database.tenant_transaction(a.university) as session:
        session.execute(
            update(TenantFile)
            .where(
                TenantFile.tenant_id == a.university,
                TenantFile.id == file_id,
            )
            .values(created_at=now_utc() - timedelta(days=120))
        )
    prune_tenant(env.database, env.app.state.tenants, create_storage(env.settings), a.university)
    assert not (env.settings.storage_directory / str(a.university) / str(file_id)).exists()
    with env.database.tenant_transaction(a.university) as session:
        assert session.get(TenantFile, (a.university, file_id)) is None


def test_oidc_validates_state_pkce_signature_nonce_and_subject(
    env: Environment,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from base64 import urlsafe_b64encode
    from hashlib import sha256
    from urllib.parse import parse_qs, urlsplit

    import httpx2
    from joserfc import jwt
    from joserfc.jwk import RSAKey

    issuer = env.settings.oidc_issuer
    assert issuer is not None
    email = address()
    account = env.account(email)
    subject = f"bound-{uuid4().hex}"
    bind_oidc(env.database, issuer, email, subject)
    key = RSAKey.generate_key(2048, parameters={"kid": "oidc-test"})
    untrusted_key = RSAKey.generate_key(2048, parameters={"kid": "oidc-test"})
    flow: dict[str, str] = {}

    def provider(request: httpx2.Request) -> httpx2.Response:
        if request.url.path.endswith("openid-configuration"):
            return httpx2.Response(
                200,
                json={
                    "issuer": issuer,
                    "authorization_endpoint": f"{issuer}/authorize",
                    "token_endpoint": f"{issuer}/token",
                    "jwks_uri": f"{issuer}/keys",
                    "id_token_signing_alg_values_supported": ["RS256"],
                },
            )
        if request.url.path == "/keys":
            return httpx2.Response(200, json={"keys": [key.as_dict(private=False)]})
        assert request.url.path == "/token"
        form = parse_qs(request.content.decode())
        challenge = urlsafe_b64encode(sha256(form["code_verifier"][0].encode()).digest())
        assert challenge.decode().rstrip("=") == flow["code_challenge"]
        assert form["redirect_uri"] == [f"{ORIGIN}{AUTH}/oidc/callback"]
        case = form["code"][0]
        now = int(now_utc().timestamp())
        token = jwt.encode(
            {"alg": "RS256", "kid": "oidc-test"},
            {
                "sub": "unbound-subject" if case == "unbound" else subject,
                "iss": issuer,
                "aud": "test-client",
                "email": email,
                "nonce": "incorrect" if case == "wrong-nonce" else flow["nonce"],
                "exp": now + 60,
                "iat": now,
            },
            untrusted_key if case == "bad-signature" else key,
        )
        return httpx2.Response(
            200, json={"id_token": token, "access_token": "fixture", "token_type": "Bearer"}
        )

    env.app.state.oidc.client_kwargs["transport"] = httpx2.MockTransport(provider)
    with env.client(1) as client:
        for case in ("wrong-state", "wrong-nonce", "bad-signature", "unbound", "accepted"):
            result = client.get(f"{AUTH}/oidc/start", follow_redirects=False)
            assert result.status_code == 302, result.text
            params = parse_qs(urlsplit(result.headers["location"]).query)
            flow.update({key: value[0] for key, value in params.items()})
            assert flow["code_challenge_method"] == "S256"
            state = "unmatched" if case == "wrong-state" else flow["state"]
            callback = client.get(
                f"{AUTH}/oidc/callback",
                params={"state": state, "code": case},
                follow_redirects=False,
            )
            if case == "accepted":
                assert callback.status_code == 303, callback.text
                assert client.get(f"{AUTH}/session").json()["account_id"] == str(account)
            else:
                assert callback.status_code == 401, (case, callback.text)
                assert client.get(f"{AUTH}/session").status_code == 401

        session_response = client.get(f"{AUTH}/session")
        csrf = session_response.json()["csrf_token"]
        begun = client.post(
            f"{AUTH}/mfa/enrollment", json={"password": INITIAL}, headers={"X-CSRF-Token": csrf}
        )
        assert begun.status_code == 200
        totp = pyotp.parse_uri(begun.json()["provisioning_uri"])
        assert isinstance(totp, pyotp.TOTP)
        instant = now_utc()
        monkeypatch.setattr("schedora.application.identity.now_utc", lambda: instant)
        confirmed = client.post(
            f"{AUTH}/mfa/confirm", json={"code": totp.at(instant)}, headers={"X-CSRF-Token": csrf}
        )
        assert confirmed.status_code == 200
        assert (
            client.post(
                f"{AUTH}/logout",
                headers={
                    "X-CSRF-Token": confirmed.json()["csrf_token"],
                },
            ).status_code
            == 204
        )

        start = client.get(f"{AUTH}/oidc/start", follow_redirects=False)
        params = parse_qs(urlsplit(start.headers["location"]).query)
        flow.update({key: value[0] for key, value in params.items()})
        callback = client.get(
            f"{AUTH}/oidc/callback",
            params={
                "state": flow["state"],
                "code": "accepted",
            },
            follow_redirects=False,
        )
        assert callback.headers["location"] == "/access?sso=mfa"
        assert client.get(f"{AUTH}/session").status_code == 401
        assert client.post(f"{AUTH}/oidc/mfa", json={"code": totp.at(instant)}).status_code == 401
        instant += timedelta(seconds=30)
        assert client.post(f"{AUTH}/oidc/mfa", json={"code": totp.at(instant)}).status_code == 200
        assert client.get(f"{AUTH}/session").json()["account_id"] == str(account)


def test_session_activity_refreshes_minimum_idle_lifetime(
    env: Environment,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = env.settings.model_copy(update={"session_idle_seconds": 30})
    identity = IdentityService(env.database, settings)
    email = address()
    account_id = env.account(email)
    instant = now_utc()
    monkeypatch.setattr("schedora.application.identity.now_utc", lambda: instant)
    issued = identity.login(email, INITIAL, code=None)
    instant += timedelta(seconds=5)
    assert identity.authenticate(issued.token).account_id == account_id
    instant += timedelta(seconds=29)
    assert identity.authenticate(issued.token).account_id == account_id
    instant += timedelta(seconds=30)
    with pytest.raises(IdentityError, match="session_required"):
        identity.authenticate(issued.token)
