import argparse
from getpass import getpass

from psycopg import sql
from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

from schedora.academics import calendar
from schedora.academics.validation import CATALOGS
from schedora.config import Settings, load_settings
from schedora.database import Database
from schedora.identity.auth import hash_password, normalize_email
from schedora.identity.models import Account


def provision_runtime(database: Database, settings: Settings) -> None:
    if settings.runtime_database_url is None:
        raise ValueError("runtime database URL is required")
    url = make_url(settings.runtime_database_url.get_secret_value())
    if not url.username or not url.password or url.username == database.engine.url.username:
        raise ValueError("runtime database credentials must belong to a separate role")
    role = sql.Identifier(url.username)
    with database.engine.begin() as connection:
        driver = connection.connection.driver_connection
        flags = connection.exec_driver_sql(
            "SELECT rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb "
            "FROM pg_roles WHERE rolname = %s",
            (url.username,),
        ).scalar_one_or_none()
        if flags is None:
            connection.exec_driver_sql(
                sql.SQL(
                    "CREATE ROLE {} LOGIN NOINHERIT PASSWORD {}",
                )
                .format(role, sql.Literal(url.password))
                .as_string(driver)
            )
        elif flags:
            raise RuntimeError("runtime role has elevated PostgreSQL privileges")

        catalogs = sql.SQL(", ").join(sql.Identifier(name) for name in CATALOGS)
        calendars = sql.SQL(", ").join(
            sql.Identifier(model.__tablename__)
            for model in (
                calendar.AcademicCalendar,
                calendar.AcademicWeek,
                calendar.CalendarDay,
                calendar.RecurringSession,
                calendar.RecurringSessionWeek,
                calendar.TeachingOccurrence,
            )
        )
        connection.exec_driver_sql(
            sql.SQL("GRANT SELECT, INSERT, UPDATE ON {} TO {}")
            .format(catalogs, role)
            .as_string(driver)
        )
        connection.exec_driver_sql(
            sql.SQL("GRANT SELECT ON {} TO {}").format(calendars, role).as_string(driver)
        )

        for statement in (
            "GRANT USAGE ON SCHEMA public TO {}",
            "GRANT SELECT ON alembic_version, universities, campuses, faculties, departments, "
            "courses, professors, students TO {}",
            "GRANT INSERT ON universities TO {}",
            "GRANT UPDATE (revision) ON universities TO {}",
            "GRANT SELECT ON auth_accounts TO {}",
            "GRANT INSERT (id, email, password_hash, disabled_at, mfa_secret, mfa_pending, "
            "mfa_pending_until, mfa_step) ON auth_accounts TO {}",
            "GRANT UPDATE (password_hash, mfa_secret, mfa_pending, mfa_pending_until, mfa_step) "
            "ON auth_accounts TO {}",
            "GRANT SELECT, INSERT, UPDATE ON auth_sessions, auth_password_recoveries, "
            "identity_memberships, identity_grants, identity_invitations TO {}",
            "GRANT SELECT, INSERT ON identity_audit TO {}",
            "GRANT SELECT, INSERT ON integration_accounts, integration_operations TO {}",
            "GRANT UPDATE (revoked_at, revoked_by) ON integration_accounts TO {}",
            "GRANT SELECT, INSERT ON academic_changes TO {}",
            "GRANT SELECT, INSERT ON institutional_policy_versions, "
            "institutional_policy_decisions TO {}",
            "GRANT SELECT, INSERT, UPDATE ON program_group_counts TO {}",
            "GRANT SELECT, INSERT, UPDATE ON instructor_windows TO {}",
            "GRANT SELECT, INSERT ON semester_snapshots, schedule_revisions, schedule_locks TO {}",
            "GRANT UPDATE ON schedule_locks TO {}",
            "GRANT SELECT, INSERT ON draft_revision_events, schedule_lock_events TO {}",
            "GRANT SELECT, INSERT, UPDATE, DELETE ON schedule_scenarios TO {}",
            "GRANT SELECT, INSERT ON governance_rounds, department_selections, "
            "university_composites, presidential_submissions, presidential_decisions TO {}",
            "GRANT SELECT, INSERT ON schedule_publications, publication_amendments TO {}",
            "GRANT SELECT, INSERT ON publication_notifications TO {}",
            "GRANT UPDATE (status, attempts, available_at, delivered_at, failure) "
            "ON publication_notifications TO {}",
            "GRANT SELECT, INSERT, UPDATE ON scheduling_jobs, scheduling_attempts TO {}",
            "GRANT SELECT, INSERT ON scheduling_events TO {}",
            "GRANT SELECT, INSERT ON scheduling_alternatives TO {}",
            "GRANT SELECT, INSERT ON correction_evidence, course_merge_proposals, "
            "course_merge_decisions, applied_section_merges TO {}",
            "GRANT EXECUTE ON FUNCTION solver_tenant_ids() TO {}",
            "GRANT EXECUTE ON FUNCTION ops_metrics() TO {}",
            "GRANT SELECT, INSERT, UPDATE ON academic_bulk_previews TO {}",
            "GRANT SELECT, INSERT, DELETE ON academic_workbook_reports TO {}",
            "GRANT INSERT, UPDATE ON teaching_occurrences TO {}",
            "GRANT SELECT, INSERT, UPDATE, DELETE ON auth_rate_limits TO {}",
        ):
            connection.exec_driver_sql(sql.SQL(statement).format(role).as_string(driver))


def create_platform_admin(database: Database, email: str, password: str) -> None:
    email = normalize_email(email)
    with database.sessions.begin() as session:
        if session.scalar(select(Account.id).where(Account.email == email)) is not None:
            raise ValueError("account already exists")
        session.add(
            Account(email=email, password_hash=hash_password(password), platform_admin=True)
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Provision Schedora identity operations.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("provision-runtime")
    admin = commands.add_parser("create-platform-admin")
    admin.add_argument("email")
    args = parser.parse_args()
    settings = load_settings()
    database = Database(settings.connection_url())
    try:
        if args.command == "provision-runtime":
            provision_runtime(database, settings)
        else:
            password = getpass("Password: ")
            if password != getpass("Repeat password: "):
                parser.error("passwords differ")
            create_platform_admin(database, args.email, password)
    except SQLAlchemyError:
        parser.exit(
            1, "Identity database operation failed. Check connection and role configuration.\n"
        )
    finally:
        database.close()


if __name__ == "__main__":
    main()
