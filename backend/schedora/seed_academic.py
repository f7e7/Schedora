"""Load a synthetic, idempotent university fixture into a migrated local database."""

import argparse
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import NAMESPACE_URL, UUID, uuid5

from sqlalchemy import select, text

from schedora.config import Settings
from schedora.domains.academic.rules import AcademicError
from schedora.persistence.academic_repository import AcademicRepository
from schedora.persistence.database import Database
from schedora.persistence.models.academic import (
    AcademicProgram,
    AcademicYear,
    Campus,
    Course,
    Curriculum,
    DegreeLevel,
    Department,
    EntryCohort,
    Faculty,
    GroupMember,
    Semester,
    Student,
    StudentGroup,
    StudentSubgroup,
    SubgroupMember,
    University,
)
from schedora.persistence.models.policies import (
    InstitutionalPolicy,
    OptimizationObjective,
    OptimizationProfile,
    PolicyVersion,
    SolverConfiguration,
)
from schedora.persistence.models.resources import CampusLocation, Space
from schedora.persistence.models.scheduling import (
    ComponentRecurrence,
    RecurrencePattern,
    TeachingOccurrence,
)
from schedora.persistence.models.staff import (
    EmploymentType,
    Professor,
    ProfessorEmployment,
    ProfessorQualification,
    WorkloadPolicy,
)
from schedora.persistence.models.teaching import (
    Component,
    ComponentAudience,
    InstructionalCalendar,
    InstructionalDay,
    InstructionalWeek,
    Offering,
    OfferingCrossList,
    OfferingDepartment,
    Section,
    SectionEnrollment,
)


@dataclass(frozen=True)
class SeedIds:
    university: UUID

    @property
    def actor(self) -> UUID:
        return self.key("fixture-actor")

    def key(self, label: str) -> UUID:
        return uuid5(self.university, label)


def load_demo(database: Database, code: str = "demo-schedora") -> SeedIds:
    if re.fullmatch(r"demo-[a-z0-9-]{1,27}", code) is None:
        raise AcademicError("synthetic university code must start with demo-")
    ids = SeedIds(uuid5(NAMESPACE_URL, f"schedora/academic-fixture/{code}"))
    tenant = ids.university
    with database.tenant_transaction(tenant) as session:
        session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": str(tenant)},
        )
        existing = session.scalar(select(University).where(University.id == tenant))
        if existing is not None:
            if existing.code != code:
                raise AcademicError("fixture identity does not match the existing university")
            return ids

        session.add(University(id=tenant, code=code, name="Synthetic University", timezone="UTC"))
        session.flush()
        repo = AcademicRepository(session, tenant)
        _academic(repo, ids)
        _teaching(repo, ids)
        _resources_and_policy(repo, ids)
    return ids


def _academic(repo: AcademicRepository, ids: SeedIds) -> None:
    tenant = ids.university
    key = ids.key
    repo.add(
        Campus(tenant_id=tenant, id=key("campus"), code="MAIN", name="Main Campus", timezone="UTC")
    )
    repo.add(Faculty(tenant_id=tenant, id=key("faculty"), code="SCI", name="Sciences"))
    for code in ("MATH", "COMP"):
        repo.add(
            Department(
                tenant_id=tenant,
                id=key(code),
                faculty_id=key("faculty"),
                code=code,
                name=code,
            )
        )
    repo.add(DegreeLevel(tenant_id=tenant, id=key("degree"), code="UG", name="Undergraduate"))
    repo.add(
        AcademicProgram(
            tenant_id=tenant,
            id=key("program"),
            department_id=key("COMP"),
            degree_level_id=key("degree"),
            code="COMPUTING",
            name="Computing",
        )
    )
    repo.add(
        Curriculum(
            tenant_id=tenant,
            id=key("curriculum"),
            program_id=key("program"),
            revision=1,
            title="Synthetic 2026 curriculum",
            effective_on=date(2026, 9, 1),
        )
    )
    repo.add(
        AcademicYear(
            tenant_id=tenant,
            id=key("year"),
            code="2026-27",
            starts_on=date(2026, 9, 1),
            ends_on=date(2027, 8, 31),
        )
    )
    repo.add(
        Semester(
            tenant_id=tenant,
            id=key("semester"),
            academic_year_id=key("year"),
            code="FALL",
            starts_on=date(2026, 9, 7),
            ends_on=date(2026, 12, 20),
        )
    )
    repo.add(
        EntryCohort(
            tenant_id=tenant,
            id=key("cohort"),
            curriculum_id=key("curriculum"),
            entry_year_id=key("year"),
            code="2026",
        )
    )
    repo.add(
        Student(
            tenant_id=tenant,
            id=key("student"),
            entry_cohort_id=key("cohort"),
            student_number="DEMO-01",
        )
    )
    for department in ("MATH", "COMP"):
        repo.add(
            Course(
                tenant_id=tenant,
                id=key(f"course-{department}"),
                department_id=key(department),
                code="101",
                title="Introduction to Modeling",
                academic_credits=Decimal("3.00"),
            )
        )


def _teaching(repo: AcademicRepository, ids: SeedIds) -> None:
    tenant = ids.university
    key = ids.key
    term = key("semester")
    repo.add(
        InstructionalCalendar(
            tenant_id=tenant,
            id=key("calendar"),
            semester_id=term,
            campus_id=key("campus"),
            timezone="UTC",
        )
    )
    repo.add(
        InstructionalWeek(
            tenant_id=tenant,
            id=key("week"),
            semester_id=term,
            calendar_id=key("calendar"),
            week_number=1,
            parity="odd",
            starts_on=date(2026, 9, 7),
            ends_on=date(2026, 9, 13),
        )
    )
    repo.add(
        InstructionalDay(
            tenant_id=tenant,
            semester_id=term,
            calendar_id=key("calendar"),
            week_id=key("week"),
            academic_date=date(2026, 9, 8),
            kind="instructional",
        )
    )
    repo.add(
        Offering(
            tenant_id=tenant,
            id=key("offering"),
            semester_id=term,
            department_id=key("MATH"),
            course_id=key("course-MATH"),
            code="LAB101",
        )
    )
    repo.add(
        OfferingDepartment(
            tenant_id=tenant,
            semester_id=term,
            offering_id=key("offering"),
            department_id=key("COMP"),
        )
    )
    repo.add(
        OfferingCrossList(
            tenant_id=tenant,
            semester_id=term,
            offering_id=key("offering"),
            course_id=key("course-COMP"),
        )
    )
    for code in ("A", "B"):
        repo.add(
            Section(
                tenant_id=tenant,
                id=key(f"section-{code}"),
                semester_id=term,
                offering_id=key("offering"),
                campus_id=key("campus"),
                code=code,
                capacity=24,
            )
        )
    repo.add(
        Component(
            tenant_id=tenant,
            id=key("component"),
            semester_id=term,
            section_id=key("section-A"),
            code="LAB",
            kind="laboratory",
            modality="onsite",
            required_contact_minutes=120,
        )
    )
    repo.add(
        SectionEnrollment(
            tenant_id=tenant,
            semester_id=term,
            section_id=key("section-A"),
            student_id=key("student"),
            status="enrolled",
        )
    )
    repo.add(
        StudentGroup(
            tenant_id=tenant,
            id=key("group"),
            semester_id=term,
            entry_cohort_id=key("cohort"),
            code="UG-1",
            name="Synthetic Group",
        )
    )
    repo.add(
        StudentSubgroup(
            tenant_id=tenant,
            id=key("subgroup"),
            semester_id=term,
            group_id=key("group"),
            code="LAB-1",
            name="Practical Subgroup 1",
        )
    )
    repo.add(
        GroupMember(
            tenant_id=tenant,
            semester_id=term,
            group_id=key("group"),
            student_id=key("student"),
        )
    )
    repo.add(
        SubgroupMember(
            tenant_id=tenant,
            semester_id=term,
            group_id=key("group"),
            subgroup_id=key("subgroup"),
            student_id=key("student"),
        )
    )
    repo.add(
        ComponentAudience(
            tenant_id=tenant,
            semester_id=term,
            component_id=key("component"),
            group_id=key("group"),
            subgroup_id=key("subgroup"),
        )
    )
    repo.add(
        RecurrencePattern(
            tenant_id=tenant,
            id=key("recurrence"),
            semester_id=term,
            calendar_id=key("calendar"),
            code="WEEKLY",
            kind="every_week",
        )
    )
    repo.add(
        ComponentRecurrence(
            tenant_id=tenant,
            semester_id=term,
            calendar_id=key("calendar"),
            component_id=key("component"),
            pattern_id=key("recurrence"),
        )
    )
    repo.add(
        TeachingOccurrence(
            tenant_id=tenant,
            id=key("occurrence"),
            semester_id=term,
            calendar_id=key("calendar"),
            component_id=key("component"),
            sequence=1,
            contact_minutes=120,
            academic_date=date(2026, 9, 8),
        )
    )


def _resources_and_policy(repo: AcademicRepository, ids: SeedIds) -> None:
    tenant = ids.university
    key = ids.key
    approved = datetime(2026, 8, 1, tzinfo=UTC)
    repo.add(
        CampusLocation(
            tenant_id=tenant,
            id=key("location"),
            campus_id=key("campus"),
            code="SCI-1",
            building="Sciences",
            floor="1",
        )
    )
    repo.add(
        Space(
            tenant_id=tenant,
            id=key("space"),
            location_id=key("location"),
            name="Computing Lab",
            code="LAB-1",
            kind="laboratory",
            capacity=24,
        )
    )
    repo.add(
        EmploymentType(
            tenant_id=tenant,
            id=key("employment-type"),
            code="TEACH",
            name="Teaching appointment",
        )
    )
    for code in ("A", "B"):
        professor = key(f"professor-{code}")
        repo.add(
            Professor(
                tenant_id=tenant,
                id=professor,
                home_department_id=key("MATH"),
                employee_code=f"DEMO-{code}",
                display_name=f"Synthetic Professor {code}",
            )
        )
        repo.add(
            ProfessorEmployment(
                tenant_id=tenant,
                id=key(f"employment-{code}"),
                professor_id=professor,
                department_id=key("MATH"),
                employment_type_id=key("employment-type"),
                starts_on=date(2026, 9, 1),
            )
        )
        repo.add(
            ProfessorQualification(
                tenant_id=tenant,
                professor_id=professor,
                course_id=key("course-MATH"),
                component_kind="laboratory",
                valid_from=date(2026, 9, 1),
                approved_by=ids.actor,
                approved_at=approved,
            )
        )
    repo.add(
        InstitutionalPolicy(
            tenant_id=tenant,
            id=key("policy"),
            code="DEMO-WORK",
            title="Synthetic Workload",
        )
    )
    repo.add(
        PolicyVersion(
            tenant_id=tenant,
            id=key("policy-version"),
            policy_id=key("policy"),
            revision=1,
            effective_on=date(2026, 9, 1),
            provenance="Synthetic fixture only",
            approved_by=ids.actor,
            approved_at=approved,
        )
    )
    repo.add(
        WorkloadPolicy(
            tenant_id=tenant,
            id=key("workload"),
            policy_version_id=key("policy-version"),
            employment_type_id=key("employment-type"),
            period="semester",
            minimum_credits=Decimal("0.000"),
            maximum_credits=Decimal("10.000"),
        )
    )
    repo.add(
        OptimizationProfile(
            tenant_id=tenant,
            id=key("profile"),
            code="DEMO",
            revision=1,
            name="Synthetic profile",
            method="weighted",
        )
    )
    repo.add(
        OptimizationObjective(
            tenant_id=tenant,
            profile_id=key("profile"),
            metric_key="group_gaps",
            direction="minimize",
            priority=1,
            weight=Decimal("1.0000"),
        )
    )
    repo.add(
        SolverConfiguration(
            tenant_id=tenant,
            id=key("solver"),
            profile_id=key("profile"),
            code="DEMO",
            revision=1,
            engine="cp-sat",
            time_limit_seconds=30,
            workers=1,
            random_seed=0,
        )
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--code", default="demo-schedora", help="unique demo-* university code")
    args = parser.parse_args()
    settings = Settings()  # type: ignore[call-arg]
    if settings.environment == "production":
        parser.error("synthetic demo fixtures are disabled in production")
    database = Database(settings)
    try:
        ids = load_demo(database, args.code)
        print(f"Synthetic university {args.code} ready with tenant ID {ids.university}.")
    finally:
        database.close()


if __name__ == "__main__":
    main()
