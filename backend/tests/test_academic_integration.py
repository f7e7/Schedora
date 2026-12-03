import os
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any, cast
from uuid import uuid4

import pytest
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from schedora.application.academic_service import AcademicService
from schedora.application.jobs import TenantContext
from schedora.application.schedule_versions import Placement, ScheduleVersions
from schedora.application.snapshot_service import SnapshotService, snapshot_digest
from schedora.config import Settings
from schedora.domains.academic.rules import AcademicConflict, AcademicError
from schedora.domains.workload.shares import InstructorShare
from schedora.persistence.academic_repository import AcademicRepository
from schedora.persistence.database import Database
from schedora.persistence.models.academic import Course, Department, StudentSubgroup
from schedora.persistence.models.evidence import (
    AuditEvent,
    PublicationRecord,
    ScheduleApproval,
    ValidationReport,
)
from schedora.persistence.models.scheduling import (
    AssignmentLock,
    InputSnapshot,
    ScheduleAssignment,
    ScheduleVersion,
)
from schedora.persistence.models.staff import (
    ComponentInstructor,
    ProfessorQualification,
    TeachingCreditAllocation,
)
from schedora.persistence.models.teaching import OfferingCrossList, Section
from schedora.seed_academic import SeedIds, load_demo

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("SCHEDORA_RUN_INTEGRATION_TESTS") != "1",
        reason="requires migrated PostgreSQL",
    ),
]


@pytest.fixture(scope="module")
def database() -> Iterator[Database]:
    database = Database(Settings())  # type: ignore[call-arg]
    try:
        yield database
    finally:
        database.close()


@pytest.fixture
def seed(database: Database) -> SeedIds:
    return load_demo(database, f"demo-{uuid4().hex[:16]}")


def context(seed: SeedIds) -> TenantContext:
    return TenantContext(seed.university, seed.actor)


def test_foreign_keys_reject_cross_tenant_links_and_protect_history(
    database: Database, seed: SeedIds
) -> None:
    other = load_demo(database, f"demo-{uuid4().hex[:16]}")
    services = AcademicService(database)
    with pytest.raises(AcademicError, match="unavailable"):
        services.create_offering(
            context(seed),
            seed.key("semester"),
            seed.key("MATH"),
            seed.key("course-MATH"),
            "INVALID",
            cross_listed_courses=(other.key("course-COMP"),),
        )
    with (
        pytest.raises(IntegrityError) as foreign,
        database.tenant_transaction(seed.university) as session,
    ):
        session.add(
            Department(
                tenant_id=seed.university,
                faculty_id=other.key("faculty"),
                code="FOREIGN",
                name="Foreign scope",
            )
        )
    assert getattr(foreign.value.orig, "sqlstate", None) == "23503"
    with pytest.raises(IntegrityError), database.tenant_transaction(seed.university) as session:
        session.execute(
            delete(Course).where(
                Course.tenant_id == seed.university,
                Course.id == seed.key("course-MATH"),
            )
        )
    with database.tenant_transaction(seed.university) as session:
        repo = AcademicRepository(session, seed.university)
        assert repo.get(Course, other.key("course-MATH")) is None
        assert repo.require(StudentSubgroup, seed.key("subgroup")).group_id == seed.key("group")
        assert (
            session.scalar(
                select(func.count())
                .select_from(OfferingCrossList)
                .where(OfferingCrossList.tenant_id == seed.university)
            )
            == 1
        )


def test_offering_section_must_share_a_semester(database: Database, seed: SeedIds) -> None:
    another_semester = AcademicService(database).create_semester(
        context(seed), seed.key("year"), "SPRING", date(2027, 2, 1), date(2027, 6, 1)
    )
    with (
        pytest.raises(IntegrityError) as different_term,
        database.tenant_transaction(seed.university) as session,
    ):
        session.add(
            Section(
                tenant_id=seed.university,
                semester_id=another_semester,
                offering_id=seed.key("offering"),
                campus_id=seed.key("campus"),
                code="C",
                capacity=24,
            )
        )
    assert getattr(different_term.value.orig, "sqlstate", None) == "23503"


def test_row_security_hides_other_tenants_and_fails_closed(
    database: Database, seed: SeedIds
) -> None:
    other = load_demo(database, f"demo-{uuid4().hex[:16]}")
    # Generated identifier contains only trusted fixed characters and hex.
    role = f"test_tenant_{uuid4().hex}"
    with database.transaction() as session:
        session.execute(text(f"CREATE ROLE {role} NOLOGIN NOBYPASSRLS"))
        session.execute(text(f"GRANT SELECT, INSERT ON courses TO {role}"))
    try:
        with database.transaction() as session:
            session.execute(text(f"SET LOCAL ROLE {role}"))
            assert session.scalar(select(func.count()).select_from(Course)) == 0
        with database.tenant_transaction(seed.university) as session:
            session.execute(text(f"SET LOCAL ROLE {role}"))
            assert set(session.scalars(select(Course.tenant_id))) == {seed.university}
        with (
            pytest.raises(DBAPIError) as forbidden,
            database.tenant_transaction(seed.university) as session,
        ):
            session.execute(text(f"SET LOCAL ROLE {role}"))
            session.add(
                Course(
                    tenant_id=other.university,
                    department_id=other.key("MATH"),
                    code="DENIED",
                    title="Wrong tenant",
                    academic_credits=Decimal("3"),
                )
            )
        assert getattr(forbidden.value.orig, "sqlstate", None) == "42501"
        with database.transaction() as session:
            session.execute(text(f"SET LOCAL ROLE {role}"))
            assert session.scalar(select(func.count()).select_from(Course)) == 0
    finally:
        with database.transaction() as session:
            session.execute(text(f"REVOKE ALL ON courses FROM {role}"))
            session.execute(text(f"DROP ROLE {role}"))


def test_stale_orm_write_and_stale_command_are_rejected(database: Database, seed: SeedIds) -> None:
    course_id = seed.key("course-MATH")
    service = AcademicService(database)
    with pytest.raises(StaleDataError), database.tenant_transaction(seed.university) as first:
        course_a = AcademicRepository(first, seed.university).require(Course, course_id)
        assert course_a.row_version == 1
        assert service.rename_course(context(seed), course_id, "Current title", 1) == 2
        course_a.title = "Stale title"
        first.flush()
    with pytest.raises(AcademicConflict, match="version"):
        service.rename_course(context(seed), course_id, "Stale command", 1)
    with database.tenant_transaction(seed.university) as session:
        course = AcademicRepository(session, seed.university).require(Course, course_id)
        assert course.title == "Current title" and course.row_version == 2


def test_approved_teaching_requires_qualified_team_and_separate_workload(
    database: Database, seed: SeedIds
) -> None:
    service = AcademicService(database)
    tenant = context(seed)
    professor_a, professor_b = seed.key("professor-A"), seed.key("professor-B")
    team = [
        InstructorShare(professor_a, "lead", Decimal("0.75")),
        InstructorShare(professor_b, "co_teacher", Decimal("0.25")),
    ]
    with pytest.raises(AcademicError):
        service.approve_component_team(
            tenant,
            seed.key("component"),
            [
                InstructorShare(professor_a, "lead", Decimal("0.75")),
                InstructorShare(uuid4(), "co_teacher", Decimal("0.25")),
            ],
        )
    with database.tenant_transaction(seed.university) as session:
        qualification = session.scalars(
            select(ProfessorQualification).where(
                ProfessorQualification.tenant_id == seed.university,
                ProfessorQualification.professor_id == professor_b,
            )
        ).one()
        qualification.valid_until = date(2026, 9, 7)
    with pytest.raises(AcademicError, match="qualification"):
        service.approve_component_team(tenant, seed.key("component"), team)
    with database.tenant_transaction(seed.university) as session:
        assert (
            session.scalar(
                select(func.count())
                .select_from(ComponentInstructor)
                .where(ComponentInstructor.tenant_id == seed.university)
            )
            == 0
        )
        qualification = AcademicRepository(session, seed.university).require(
            ProfessorQualification, qualification.id
        )
        qualification.valid_until = None
    instructor_a, _ = service.approve_component_team(tenant, seed.key("component"), team)
    with pytest.raises(AcademicError, match="different professor"):
        service.allocate_workload(
            tenant,
            instructor_a,
            seed.key("employment-B"),
            seed.key("workload"),
            Decimal("1.125"),
        )
    credit_id = service.allocate_workload(
        tenant,
        instructor_a,
        seed.key("employment-A"),
        seed.key("workload"),
        Decimal("1.125"),
    )
    with database.tenant_transaction(seed.university) as session:
        repo = AcademicRepository(session, seed.university)
        assert repo.require(TeachingCreditAllocation, credit_id).workload_credits == Decimal(
            "1.125"
        )
        assert repo.require(Course, seed.key("course-MATH")).academic_credits == Decimal("3.00")


def test_snapshot_is_replayable_deduplicated_and_database_immutable(
    database: Database, seed: SeedIds
) -> None:
    tenant = context(seed)
    snapshots = SnapshotService(database)

    def capture(_: int) -> object:
        return snapshots.capture(tenant, seed.key("semester"), seed.key("solver"))

    with ThreadPoolExecutor(max_workers=2) as executor:
        captured = list(executor.map(capture, range(2)))
    snapshot_id = snapshots.capture(tenant, seed.key("semester"), seed.key("solver"))
    assert captured == [snapshot_id, snapshot_id]
    first = snapshots.get(tenant, snapshot_id)
    assert first.digest == snapshot_digest(first.payload)
    tables = cast(dict[str, list[dict[str, Any]]], first.payload["tables"])
    assert "student_number" not in tables["students"][0]
    assert "display_name" not in tables["professors"][0]
    assert tables["teaching_occurrences"][0]["contact_minutes"] == 120
    assert {row["tenant_id"] for row in tables["courses"]} == {str(seed.university)}

    with (
        pytest.raises(DBAPIError) as immutable,
        database.tenant_transaction(seed.university) as session,
    ):
        session.execute(
            update(InputSnapshot)
            .where(
                InputSnapshot.tenant_id == seed.university,
                InputSnapshot.id == snapshot_id,
            )
            .values(payload={})
        )
    assert getattr(immutable.value.orig, "sqlstate", None) == "55000"

    AcademicService(database).rename_course(
        tenant,
        seed.key("course-MATH"),
        "Edited after capture",
        1,
    )
    second = snapshots.capture(tenant, seed.key("semester"), seed.key("solver"))
    assert second != snapshot_id
    assert snapshots.get(tenant, snapshot_id).payload == first.payload
    with database.tenant_transaction(seed.university) as session:
        assert (
            session.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(
                    AuditEvent.tenant_id == seed.university,
                    AuditEvent.input_snapshot_id == snapshot_id,
                )
            )
            == 1
        )


def test_sealing_freezes_assignments_and_blocks_partial_publication(
    database: Database, seed: SeedIds
) -> None:
    tenant = context(seed)
    snapshots = SnapshotService(database)
    snapshot_id = snapshots.capture(tenant, seed.key("semester"), seed.key("solver"))
    service = ScheduleVersions(database)
    version_id = service.create_draft(tenant, snapshot_id, "partial")
    starts = datetime(2026, 9, 8, 8, tzinfo=UTC)
    placement = Placement(
        seed.key("occurrence"), starts, starts + timedelta(hours=2), seed.key("space")
    )
    wrong_day = Placement(
        placement.occurrence_id,
        starts + timedelta(days=1),
        starts + timedelta(days=1, hours=2),
        placement.space_id,
    )
    with pytest.raises(AcademicError, match="academic date"):
        service.add_placement(tenant, version_id, wrong_day, 1)
    assignment_id = service.add_placement(tenant, version_id, placement, 1)
    with pytest.raises(AcademicConflict):
        service.seal(tenant, version_id, 1)
    service.seal(tenant, version_id, 2)
    with (
        pytest.raises(DBAPIError) as frozen,
        database.tenant_transaction(seed.university) as session,
    ):
        session.execute(
            update(ScheduleAssignment)
            .where(
                ScheduleAssignment.tenant_id == seed.university,
                ScheduleAssignment.id == assignment_id,
            )
            .values(starts_at=starts + timedelta(minutes=5))
        )
    assert getattr(frozen.value.orig, "sqlstate", None) == "55000"

    semester_id = seed.key("semester")
    with database.tenant_transaction(seed.university) as session:
        repo = AcademicRepository(session, seed.university)
        assert repo.require(ScheduleVersion, version_id).sealed_at is not None
        repo.add(
            AssignmentLock(
                tenant_id=seed.university,
                semester_id=semester_id,
                assignment_id=assignment_id,
                occurrence_id=seed.key("occurrence"),
                field="time",
                locked_by=seed.actor,
            )
        )
        report = repo.add(
            ValidationReport(
                tenant_id=seed.university,
                semester_id=semester_id,
                schedule_version_id=version_id,
                validator_version="fixture",
                passed=True,
                violation_count=0,
            )
        )
        approval = repo.add(
            ScheduleApproval(
                tenant_id=seed.university,
                semester_id=semester_id,
                schedule_version_id=version_id,
                stage="fixture-review",
                reviewer_id=seed.actor,
                approved=True,
            )
        )
    locked_snapshot = snapshots.get(
        tenant,
        snapshots.capture(tenant, seed.key("semester"), seed.key("solver")),
    )
    tables = cast(dict[str, list[dict[str, Any]]], locked_snapshot.payload["tables"])
    assert tables["schedule_assignments"][0]["id"] == str(assignment_id)
    with (
        pytest.raises(IntegrityError, match="complete schedule"),
        database.tenant_transaction(seed.university) as session,
    ):
        session.add(
            PublicationRecord(
                tenant_id=seed.university,
                semester_id=semester_id,
                schedule_version_id=version_id,
                validation_report_id=report.id,
                validation_passed=True,
                approval_id=approval.id,
                approval_granted=True,
                published_by=seed.actor,
            )
        )


def test_seed_reuses_identifiers_without_overwriting_updates(
    database: Database, seed: SeedIds
) -> None:
    tenant = context(seed)
    AcademicService(database).rename_course(tenant, seed.key("course-MATH"), "Edited", 1)
    with database.tenant_transaction(seed.university) as session:
        code = AcademicRepository(session, seed.university).university().code
    assert load_demo(database, code) == seed
    with database.tenant_transaction(seed.university) as session:
        updated = AcademicRepository(session, seed.university).require(
            Course, seed.key("course-MATH")
        )
        assert updated.title == "Edited" and updated.row_version == 2
