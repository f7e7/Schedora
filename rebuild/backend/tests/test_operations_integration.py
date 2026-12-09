import os
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from test_academics_integration import database as database
from test_academics_integration import migrated_database as migrated_database

from schedora.database import Database

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("SCHEDORA_RUN_ACADEMIC_INTEGRATION") != "1",
        reason="requires an isolated PostgreSQL test server",
    ),
]


def test_retention_uses_explicit_grant_and_audits_only_eligible_records(database: Database) -> None:
    role = f"maintenance_{uuid4().hex}"
    with database.engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE ROLE {role}")
        conn.exec_driver_sql(f"GRANT USAGE ON SCHEMA public TO {role}")
        conn.exec_driver_sql("""
            INSERT INTO auth_accounts (id, email, password_hash)
            VALUES ('f7b14bd5-4758-4547-aecc-21eabcf51384', 'restore-fixture@example.test', 'test')
        """)
        conn.exec_driver_sql("""
            INSERT INTO auth_password_recoveries (token_hash, account_id, expires_at)
            VALUES ('expired', 'f7b14bd5-4758-4547-aecc-21eabcf51384', now() - interval '1 day'),
                   ('live', 'f7b14bd5-4758-4547-aecc-21eabcf51384', now() + interval '1 day')
        """)
    try:
        with pytest.raises(DBAPIError, match="permission denied"):
            with database.engine.begin() as conn:
                conn.exec_driver_sql(f"SET LOCAL ROLE {role}")
                conn.exec_driver_sql("SELECT ops_expire('password_recovery', 0, 'test', 20)")
        with database.engine.begin() as conn:
            conn.exec_driver_sql(
                f"GRANT EXECUTE ON FUNCTION ops_expire(text, integer, text, integer) TO {role}"
            )
            conn.exec_driver_sql(f"SET LOCAL ROLE {role}")
            entry = conn.scalar(text("SELECT ops_expire('password_recovery', 0, 'test', 20)"))
            conn.exec_driver_sql("RESET ROLE")
            assert conn.scalar(text("SELECT token_hash FROM auth_password_recoveries")) == "live"
            assert (
                conn.scalar(
                    text("SELECT removed FROM ops_retention_runs WHERE id = :id"), {"id": entry}
                )
                == 1
            )
        with pytest.raises(DBAPIError):
            with database.engine.begin() as conn:
                conn.exec_driver_sql("DELETE FROM ops_retention_runs")
        with pytest.raises(DBAPIError, match="Unsupported retention resource"):
            with database.engine.begin() as conn:
                conn.exec_driver_sql("SELECT ops_expire('schedule_revisions', 0, 'test', 20)")
    finally:
        with database.engine.begin() as conn:
            conn.exec_driver_sql(f"DROP OWNED BY {role}")
            conn.exec_driver_sql(f"DROP ROLE {role}")
