import os
from collections.abc import Iterator
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import delete, inspect, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from schedora.academics.calendar import CalendarDay, TeachingOccurrence
from schedora.academics.catalog import (
    AdmissionCohort,
    Course,
    CourseRelationship,
    ProfessorQualification,
    Semester,
    Student,
)
from schedora.academics.repository import AcademicRecordNotFound, AcademicRepository
from schedora.academics.seed import END, START, demo_id, seed_academics
from schedora.academics.service import AcademicConflict, AcademicService
from schedora.academics.teaching import (
    Enrollment,
    Offering,
    Section,
    SessionComponent,
    SubgroupMembership,
    WorkloadAllocation,
)
from schedora.config import load_settings
from schedora.database import Database

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("SCHEDORA_RUN_ACADEMIC_INTEGRATION") != "1",
        reason="requires an isolated PostgreSQL test server",
    ),
]


@pytest.fixture(scope="module")
def migrated_database() -> Iterator[tuple[Database, Config]]:
    settings = load_settings()
    if settings.environment == "production":
        pytest.fail("the academic tests require a development or test environment")
    base_url = settings.connection_url()
    name = f"schedora_test_{uuid4().hex}"
    admin = Database(base_url)
    with admin.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        connection.exec_driver_sql(f"CREATE DATABASE {name}")

    url = base_url.set(database=name)
    database = Database(url)
    config = Config()
    config.set_main_option("script_location", "schedora:migrations")
    config.attributes["database_url"] = url
    try:
        command.upgrade(config, "20261208_01")
        assert database.migration_revision() == "20261208_01"
        assert "universities" not in inspect(database.engine).get_table_names()
        command.upgrade(config, "head")
        command.check(config)
        command.downgrade(config, "20261208_01")
        assert database.migration_revision() == "20261208_01"
        assert "workload_allocations" not in inspect(database.engine).get_table_names()
        command.upgrade(config, "head")
        yield database, config
    finally:
        database.close()
        try:
            with admin.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
                conn.exec_driver_sql(f"DROP DATABASE {name}")
        finally:
            admin.close()


@pytest.fixture
def database(migrated_database: tuple[Database, Config]) -> Database:
    return migrated_database[0]


@pytest.fixture
def tenant(database: Database) -> UUID:
    # Distinct synthetic fixture per test within the shared disposable database.
    code = "demo-" + uuid4().hex[:16]
    return seed_academics(database, code)


def test_upgrade_metadata_and_reversible_empty_schema(
    migrated_database: tuple[Database, Config],
) -> None:
    database, config = migrated_database
    assert database.migration_revision() == "20261208_17"
    assert "teaching_occurrences" in inspect(database.engine).get_table_names()
    command.check(config)


def test_curriculum_and_units_survive_seed_replay(database: Database) -> None:
    tenant = seed_academics(database, "demo-replay")
    course_id = demo_id(tenant, "course")
    with database.tenant_transaction(tenant) as session:
        repo = AcademicRepository(session, tenant)
        cohort = repo.require(AdmissionCohort, demo_id(tenant, "cohort"))
        course = repo.require(Course, course_id)
        component = repo.require(SessionComponent, demo_id(tenant, "component"))
        allocation = repo.require(WorkloadAllocation, demo_id(tenant, "workload"))
        occurrence = repo.require(TeachingOccurrence, demo_id(tenant, "occurrence"))
        assert cohort.curriculum_version_id == demo_id(tenant, "curriculum")
        assert course.academic_credits == Decimal("3.00")
        assert allocation.credits == Decimal("1.500")
        assert component.required_contact_minutes == 960
        assert (occurrence.ends_at - occurrence.starts_at).total_seconds() // 60 == 120
    service = AcademicService(database)
    assert service.rename_course(tenant, course_id, 1, "Edited Synthetic Course") == 2
    assert seed_academics(database, "demo-replay") == tenant
    with database.tenant_transaction(tenant) as session:
        assert AcademicRepository(session, tenant).require(Course, course_id).revision == 2
        assert AcademicRepository(session, tenant).require(Course, course_id).title == (
            "Edited Synthetic Course"
        )


def test_foreign_keys_reject_cross_tenant_and_cross_semester(
    database: Database, tenant: UUID
) -> None:
    other = seed_academics(database, "demo-other-tenant")
    semester = demo_id(tenant, "semester")
    with pytest.raises(IntegrityError), database.tenant_transaction(tenant) as session:
        session.add(
            Offering(
                tenant_id=tenant,
                semester_id=semester,
                course_id=demo_id(other, "course"),
                department_id=demo_id(tenant, "department"),
                campus_id=demo_id(tenant, "campus"),
                code="BAD-CROSS-TENANT",
            )
        )
    spring = AcademicService(database).create_semester(
        tenant, demo_id(tenant, "year"), "SPRING", date(2027, 1, 1), date(2027, 6, 30)
    )
    with pytest.raises(IntegrityError), database.tenant_transaction(tenant) as session:
        session.add(
            Section(
                tenant_id=tenant,
                semester_id=spring,
                offering_id=demo_id(tenant, "offering"),
                code="BAD-CROSS-TERM",
            )
        )
    with database.tenant_transaction(tenant) as session:
        assert session.get(Semester, spring) is not None
        repo = AcademicRepository(session, tenant)
        with pytest.raises(AcademicRecordNotFound):
            repo.require(Course, demo_id(other, "course"))


def test_subgroup_requires_parent_membership_and_course_links_reject_self_links(
    database: Database, tenant: UUID
) -> None:
    course_id = demo_id(tenant, "course")
    with pytest.raises(IntegrityError), database.tenant_transaction(tenant) as session:
        session.add(
            CourseRelationship(
                tenant_id=tenant,
                course_id=course_id,
                related_course_id=course_id,
                kind="prerequisite",
            )
        )
    with database.tenant_transaction(tenant) as session:
        new_student = (
            AcademicRepository(session, tenant)
            .add(
                Student(
                    tenant_id=tenant,
                    admission_cohort_id=demo_id(tenant, "cohort"),
                    code="DEMO-S002",
                    display_name="Synthetic Student 002",
                )
            )
            .id
        )
    with pytest.raises(IntegrityError), database.tenant_transaction(tenant) as session:
        session.add(
            SubgroupMembership(
                tenant_id=tenant,
                semester_id=demo_id(tenant, "semester"),
                student_group_id=demo_id(tenant, "group"),
                subgroup_id=demo_id(tenant, "subgroup"),
                student_id=new_student,
            )
        )


def test_services_enroll_assign_and_allocate_explicit_credits(
    database: Database, tenant: UUID
) -> None:
    service = AcademicService(database)
    with pytest.raises(ValueError, match="two decimals"):
        service.create_course(
            tenant, demo_id(tenant, "department"), "CS102", "Synthetic", Decimal("1.234")
        )
    course_id = service.create_course(
        tenant, demo_id(tenant, "department"), "CS102", "Synthetic", Decimal("4.25")
    )
    term = demo_id(tenant, "semester")
    with database.tenant_transaction(tenant) as session:
        repo = AcademicRepository(session, tenant)
        section = repo.add(
            Section(
                tenant_id=tenant,
                semester_id=term,
                offering_id=demo_id(tenant, "offering"),
                code="A2",
                capacity=12,
            )
        ).id
        component = repo.add(
            SessionComponent(
                tenant_id=tenant,
                semester_id=term,
                section_id=section,
                code="LAB",
                kind="laboratory",
                required_contact_minutes=180,
            )
        ).id
    enrollment = service.enroll(tenant, section, demo_id(tenant, "student"))
    assignment = service.assign_professor(
        tenant, component, demo_id(tenant, "professor"), demo_id(tenant, "employment")
    )
    allocation = service.allocate_workload(tenant, assignment, Decimal("0.750"), "Example basis")
    with database.tenant_transaction(tenant) as session:
        repo = AcademicRepository(session, tenant)
        assert repo.require(Course, course_id).academic_credits == Decimal("4.25")
        assert repo.require(Enrollment, enrollment).section_id == section
        assert repo.require(WorkloadAllocation, allocation).credits == Decimal("0.750")


def test_runtime_role_requires_transaction_scope(database: Database, tenant: UUID) -> None:
    other = seed_academics(database, "demo-rls-other")
    role = f"schedora_reader_{uuid4().hex}"
    with database.engine.begin() as connection:
        connection.exec_driver_sql(f"CREATE ROLE {role} NOLOGIN")
        connection.exec_driver_sql(f"GRANT SELECT ON courses TO {role}")
    try:
        with database.engine.begin() as connection:
            connection.exec_driver_sql(f"SET LOCAL ROLE {role}")
            assert connection.execute(select(Course.id)).all() == []
        with database.tenant_transaction(tenant) as session:
            session.execute(text(f"SET LOCAL ROLE {role}"))
            assert set(session.scalars(select(Course.tenant_id))) == {tenant}
            assert session.scalar(select(Course.id).where(Course.tenant_id == other)) is None
    finally:
        with database.engine.begin() as connection:
            connection.exec_driver_sql(f"DROP OWNED BY {role}")
            connection.exec_driver_sql(f"DROP ROLE {role}")


def test_concurrent_course_updates_and_archival(database: Database, tenant: UUID) -> None:
    course_id = demo_id(tenant, "course")
    with (
        pytest.raises(StaleDataError),
        database.tenant_transaction(tenant) as stale_session,
    ):
        stale = AcademicRepository(stale_session, tenant).require(Course, course_id)
        service = AcademicService(database)
        assert service.rename_course(tenant, course_id, stale.revision, "First Change") == 2
        stale.title = "Competing Change"
        stale_session.flush()
    with pytest.raises(AcademicConflict):
        service.rename_course(tenant, course_id, 1, "Stale Command")
    service.archive_course(tenant, course_id, 2)
    with database.tenant_transaction(tenant) as session:
        with pytest.raises(AcademicRecordNotFound):
            AcademicRepository(session, tenant).require(Course, course_id)
        assert session.get(Offering, demo_id(tenant, "offering")) is not None
        archived = session.get(Course, course_id)
        assert archived is not None and archived.archived_at is not None
        assert archived.title == "First Change"


def test_historical_rows_reject_delete_and_truncate(database: Database, tenant: UUID) -> None:
    with (
        pytest.raises(IntegrityError, match="academic history"),
        database.tenant_transaction(tenant) as session,
    ):
        session.execute(delete(WorkloadAllocation).where(WorkloadAllocation.tenant_id == tenant))
    with (
        pytest.raises(DBAPIError, match="academic history"),
        database.tenant_transaction(tenant) as session,
    ):
        session.execute(text("TRUNCATE teaching_occurrences, schedule_locks, schedule_lock_events"))
    with pytest.raises(IntegrityError), database.tenant_transaction(tenant) as session:
        session.execute(delete(Course).where(Course.id == demo_id(tenant, "course")))


def test_occurrence_requires_current_qualification_and_calendar(
    database: Database, tenant: UUID
) -> None:
    calendar_id = demo_id(tenant, "calendar")
    component_id = demo_id(tenant, "component")
    service = AcademicService(database)
    new_day = date(2026, 9, 8)
    with database.tenant_transaction(tenant) as session:
        repo = AcademicRepository(session, tenant)
        qualification = repo.require(ProfessorQualification, demo_id(tenant, "qualification"))
        qualification.valid_until = START
        repo.add(
            CalendarDay(
                tenant_id=tenant,
                semester_id=demo_id(tenant, "semester"),
                calendar_id=calendar_id,
                academic_week_id=demo_id(tenant, "week"),
                academic_date=new_day,
                kind="instruction",
            )
        )
    starts = datetime(2026, 9, 8, 8, tzinfo=UTC)
    ends = datetime(2026, 9, 8, 10, tzinfo=UTC)
    with pytest.raises(ValueError, match="qualification"):
        service.record_occurrence(tenant, component_id, calendar_id, starts, ends)
    with database.tenant_transaction(tenant) as session:
        repo = AcademicRepository(session, tenant)
        qualification = repo.require(ProfessorQualification, demo_id(tenant, "qualification"))
        qualification.valid_until = END
    occurrence_id = service.record_occurrence(tenant, component_id, calendar_id, starts, ends)
    with database.tenant_transaction(tenant) as session:
        repo = AcademicRepository(session, tenant)
        assert repo.require(TeachingOccurrence, occurrence_id).academic_date == new_day
