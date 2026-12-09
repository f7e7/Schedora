import os
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from test_academics_integration import migrated_database as migrated_database
from test_identity_integration import PASSWORD, Mailbox, address, client, enroll, login
from test_identity_integration import environment as environment
from test_management_integration import root

from schedora.academics.catalog import Campus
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


def test_saas_provisioning_same_campus_code_and_restricted_role_isolation(
    environment: tuple[Database, Settings],
) -> None:
    owner, settings = environment
    mailbox = Mailbox()
    platform_email, shared_email, second_email = address(), address(), address()
    create_platform_admin(owner, platform_email, PASSWORD)
    with (
        client(settings, mailbox) as platform,
        client(settings, mailbox) as first_admin,
        client(settings, mailbox) as second_admin,
    ):
        login(platform, platform_email)
        universities = []
        for label in ("First", "Second"):
            result = platform.post(
                "/api/v1/platform/universities",
                json={"code": uuid4().hex, "name": f"Synthetic {label} University"},
            )
            assert result.status_code == 201, result.text
            universities.append(UUID(result.json()["id"]))
        first, second = universities
        enroll(platform, first_admin, mailbox, first, shared_email, "university_admin")
        enroll(platform, second_admin, mailbox, second, second_email, "university_admin")
        campuses = []
        for admin, tenant, name in (
            (first_admin, first, "Synthetic East"),
            (second_admin, second, "Synthetic West"),
        ):
            result = admin.post(
                root(tenant) + "/catalogs/campuses",
                json={"values": {"code": "CENTRAL", "name": name, "timezone": "Asia/Tehran"}},
            )
            assert result.status_code == 201, result.text
            campuses.append(UUID(result.json()["id"]))
        first_campus, second_campus = campuses
        assert first_admin.get(root(second) + "/catalogs/campuses").status_code == 404
        forged = first_admin.post(
            root(first) + "/catalogs/teaching_spaces",
            json={
                "values": {
                    "campus_id": str(second_campus),
                    "code": "R1",
                    "name": "Synthetic room",
                    "kind": "classroom",
                    "capacity": 24,
                }
            },
        )
        assert forged.status_code == 422 and forged.json()["code"] == "invalid_reference"
        assert platform.get(root(first) + "/catalogs/campuses").status_code == 404
        runtime = Database(settings.connection_url())
        try:
            runtime.require_restricted()
            with runtime.sessions() as tx:
                assert tx.scalars(select(Campus.id)).all() == []
            with runtime.tenant_transaction(first) as tx:
                assert tx.scalars(select(Campus.id)).all() == [first_campus]
            with runtime.tenant_transaction(second) as tx:
                assert tx.scalars(select(Campus.id)).all() == [second_campus]
        finally:
            runtime.close()
        enroll(platform, first_admin, mailbox, second, shared_email, "university_admin")
        for tenant, expected in ((first, first_campus), (second, second_campus)):
            records = first_admin.get(root(tenant) + "/catalogs/campuses").json()
            assert [(item["code"], item["id"]) for item in records] == [("CENTRAL", str(expected))]
