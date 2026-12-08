import os
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from httpx2 import Response
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from test_academics_integration import migrated_database as migrated_database
from test_identity_integration import client
from test_identity_integration import environment as environment
from test_management_integration import course_values, root
from test_policies_integration import Actors
from test_policies_integration import actors as actors
from test_rule_integration import key
from test_workbook_integration import upload

from schedora.academics.workbooks import TEMPLATES
from schedora.config import Settings
from schedora.database import Database

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("SCHEDORA_RUN_ACADEMIC_INTEGRATION") != "1",
        reason="requires an isolated PostgreSQL test server",
    ),
]


def test_scoped_integration_has_transactional_replay_and_workbook_error_parity(
    actors: Actors, environment: tuple[Database, Settings]
) -> None:
    database, settings = environment
    university = f"/api/v1/universities/{actors.tenant}"
    base = university + "/integrations"
    grant = actors.owner.get(university + "/me/grants").json()[0]["id"]
    credentials = {
        "owner_grant_id": grant,
        "label": "Synthetic integration",
        "catalogs": ["courses"],
        "actions": ["create", "update"],
        "lifetime_days": 10,
    }
    assert actors.manager.post(base + "/accounts", json=credentials).status_code == 404
    response = actors.owner.post(base + "/accounts", json=credentials)
    assert response.status_code == 201, response.text
    account = response.json()
    assert response.headers["cache-control"] == "no-store"
    scopes = actors.manager.get(university + "/me/grants").json()
    scoped_credentials = {
        **credentials,
        "owner_grant_id": scopes[0]["id"],
        "department_id": key(actors, "department"),
        "catalogs": ["student_groups"],
    }
    scoped = actors.manager.post(base + "/accounts", json=scoped_credentials)
    assert scoped.status_code == 201, scoped.text
    with client(settings, actors.mailbox) as external:
        auth = {"Authorization": f"Bearer {account['token']}"}

        def send(command: Mapping[str, object], idempotency: str) -> Response:
            return external.post(
                base + "/commands",
                json=command,
                headers={**auth, "Idempotency-Key": idempotency},
            )

        values = course_values(actors.tenant, "SYN-INTEGRATION")
        command = {"catalog": "courses", "action": "create", "values": values}
        assert external.post(base + "/commands", headers=auth, json=command).status_code == 422
        assert (
            external.post(
                base + "/commands",
                headers={
                    **auth,
                    "Idempotency-Key": "over-limit",
                },
                content=b" " * 33000,
            ).status_code
            == 413
        )
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda _: send(command, "create-same"), range(2)))
        assert all(result.status_code == 200 for result in results), [r.text for r in results]
        assert results[0].json() == results[1].json()
        created = results[0].json()
        changed = {**command, "values": {**values, "title": "Changed"}}
        assert send(changed, "create-same").json()["code"] == "integration_key_reused"
        manual = actors.owner.post(
            root(actors.tenant) + "/catalogs/courses", json={"values": values}
        )
        duplicate = send(command, "create-duplicate")
        assert duplicate.status_code == manual.status_code == 409
        workbook = upload(
            actors.owner,
            root(actors.tenant),
            "courses",
            [
                [values[field] for field in TEMPLATES["courses"].fields],
            ],
        )
        assert workbook["issues"] == [
            {
                "row": 2,
                "code": duplicate.json()["code"],
                "field": None,
            }
        ]
        assert duplicate.json()["code"] == manual.json()["code"]
        assert send(command, "create-duplicate").json()["code"] == "duplicate_record"
        update = {
            "catalog": "courses",
            "action": "update",
            "id": created["id"],
            "revision": 1,
            "values": {"title": "Synthetic updated"},
        }
        assert send(update, "update-course").json()["revision"] == 2
        assert send(update, "update-stale").json()["code"] == "stale_revision"
        assert (
            external.post(
                base.replace(str(actors.tenant), str(uuid4())) + "/commands",
                json=command,
                headers={**auth, "Idempotency-Key": "foreign-tenant"},
            ).status_code
            == 401
        )
        scoped_auth = {
            "Authorization": f"Bearer {scoped.json()['token']}",
            "Idempotency-Key": "scoped-write",
        }
        assert (
            external.post(base + "/commands", json=command, headers=scoped_auth).status_code == 404
        )
        group = {
            "catalog": "student_groups",
            "action": "update",
            "id": key(actors, "group"),
            "revision": 1,
            "values": {"name": "Synthetic scope"},
        }
        assert external.post(base + "/commands", json=group, headers=scoped_auth).status_code == 200
        audit_path = f"{base}/accounts/{account['id']}/operations"
        assert actors.manager.get(audit_path).status_code == 404
        audit = actors.owner.get(audit_path).json()
        assert sorted(row["status"] for row in audit) == [200, 200, 409, 409]
        assert account["token"] not in str(audit)
        assert actors.owner.delete(f"{base}/accounts/{account['id']}").status_code == 204
        assert send(command, "create-same").status_code == 401
    with pytest.raises(DBAPIError), database.tenant_transaction(actors.tenant) as tx:
        tx.execute(text("DELETE FROM integration_operations"))
