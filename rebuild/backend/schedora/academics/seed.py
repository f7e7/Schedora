import argparse
from datetime import UTC, date, datetime, time
from decimal import Decimal
from uuid import NAMESPACE_URL, UUID, uuid5

from sqlalchemy import text

from schedora.academics import calendar, catalog, teaching
from schedora.academics.base import TenantRecord
from schedora.config import load_settings
from schedora.database import Database

START = date(2026, 9, 7)
END = date(2026, 12, 18)
SEED_NAMESPACE = uuid5(NAMESPACE_URL, "schedora:rebuild:synthetic-academic-v1")


def demo_id(tenant: UUID, key: str) -> UUID:
    return uuid5(tenant, key)


def seed_academics(database: Database, code: str = "demo-schedora") -> UUID:
    if not 5 < len(code) <= 32 or not code.startswith("demo-") or not code.isascii():
        raise ValueError("use a synthetic university code beginning with demo-")
    tenant = uuid5(SEED_NAMESPACE, code)
    with database.tenant_transaction(tenant) as session:
        session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:tenant, 0))"),
            {"tenant": str(tenant)},
        )
        if session.get(catalog.University, tenant) is None:
            session.add(catalog.University(id=tenant, code=code, name="Synthetic University"))
            session.flush()

        def put(model: type[TenantRecord], key: str, **fields: object) -> UUID:
            record_id = demo_id(tenant, key)
            if session.get(model, record_id) is None:
                session.add(model(id=record_id, tenant_id=tenant, **fields))
                session.flush()
            return record_id

        campus = put(
            catalog.Campus, "campus", code="MAIN", name="Demo Campus", timezone="Asia/Tehran"
        )
        faculty = put(catalog.Faculty, "faculty", code="SCI", name="Demo Faculty")
        department = put(
            catalog.Department,
            "department",
            faculty_id=faculty,
            code="COMP",
            name="Demo Department",
        )
        education_group = put(
            catalog.EducationalGroup,
            "educational-group",
            department_id=department,
            code="SYSTEMS",
            name="Demo Academic Unit",
        )
        level = put(catalog.DegreeLevel, "level", code="BSC", name="Demo Degree")
        program = put(
            catalog.AcademicProgram,
            "program",
            department_id=department,
            educational_group_id=education_group,
            degree_level_id=level,
            code="CS",
            name="Demo Program",
        )
        year = put(
            catalog.AcademicYear,
            "year",
            code="2026-27",
            starts_on=date(2026, 8, 1),
            ends_on=date(2027, 7, 31),
        )
        term = put(
            catalog.Semester,
            "semester",
            academic_year_id=year,
            code="FALL",
            starts_on=START,
            ends_on=END,
        )
        curriculum = put(
            catalog.CurriculumVersion,
            "curriculum",
            program_id=program,
            sequence=1,
            effective_on=START,
            title="Demo Curriculum",
        )
        cohort = put(
            catalog.AdmissionCohort,
            "cohort",
            program_id=program,
            curriculum_version_id=curriculum,
            entry_year_id=year,
            code="A",
        )
        course = put(
            catalog.Course,
            "course",
            department_id=department,
            code="CS101",
            title="Demo Computing",
            academic_credits=Decimal("3.00"),
        )
        companion = put(
            catalog.Course,
            "companion-course",
            department_id=department,
            code="CS100",
            title="Demo Systems",
            academic_credits=Decimal("2.00"),
        )
        put(
            catalog.CourseRelationship,
            "prerequisite",
            course_id=course,
            related_course_id=companion,
            kind="prerequisite",
        )
        put(
            catalog.CurriculumCourse,
            "curriculum-course",
            curriculum_version_id=curriculum,
            course_id=course,
            requirement_kind="required",
        )
        student = put(
            catalog.Student,
            "student",
            admission_cohort_id=cohort,
            code="DEMO-S001",
            display_name="Synthetic Student 001",
        )
        professor = put(
            catalog.Professor, "professor", code="DEMO-P001", display_name="Synthetic Professor 001"
        )
        employment_type = put(
            catalog.EmploymentType, "employment-type", code="DEMO", name="Demo Appointment Type"
        )
        employment = put(
            catalog.ProfessorEmployment,
            "employment",
            professor_id=professor,
            department_id=department,
            employment_type_id=employment_type,
            starts_on=START,
            ends_on=END,
        )
        put(
            catalog.ProfessorQualification,
            "qualification",
            professor_id=professor,
            course_id=course,
            component_kind="laboratory",
            valid_from=START,
            valid_until=END,
        )
        for kind, room_code in [("classroom", "C1"), ("laboratory", "L1"), ("workshop", "W1")]:
            put(
                catalog.TeachingSpace,
                kind,
                campus_id=campus,
                code=room_code,
                name=f"Demo {kind}",
                kind=kind,
                capacity=24,
            )
        resource = put(
            catalog.SharedResource,
            "resource",
            campus_id=campus,
            code="KIT",
            name="Demo Equipment Kit",
            quantity=8,
        )
        group = put(
            teaching.StudentGroup,
            "group",
            semester_id=term,
            program_id=program,
            admission_cohort_id=cohort,
            code="G1",
            name="Demo Student Group",
        )
        subgroup = put(
            teaching.StudentSubgroup,
            "subgroup",
            semester_id=term,
            student_group_id=group,
            code="P1",
            kind="practical",
        )
        put(
            teaching.GroupMembership,
            "membership",
            semester_id=term,
            student_group_id=group,
            student_id=student,
        )
        put(
            teaching.SubgroupMembership,
            "subgroup-membership",
            semester_id=term,
            student_group_id=group,
            subgroup_id=subgroup,
            student_id=student,
        )
        offering = put(
            teaching.Offering,
            "offering",
            semester_id=term,
            course_id=course,
            department_id=department,
            campus_id=campus,
            code="CS101",
        )
        section = put(
            teaching.Section,
            "section",
            semester_id=term,
            offering_id=offering,
            code="A1",
            capacity=24,
        )
        component = put(
            teaching.SessionComponent,
            "component",
            semester_id=term,
            section_id=section,
            code="LAB",
            kind="laboratory",
            required_contact_minutes=960,
        )
        put(
            teaching.Enrollment,
            "enrollment",
            semester_id=term,
            section_id=section,
            student_id=student,
        )
        put(
            teaching.ComponentAudience,
            "audience",
            semester_id=term,
            component_id=component,
            student_group_id=group,
            subgroup_id=subgroup,
        )
        put(
            teaching.ComponentResource,
            "component-resource",
            semester_id=term,
            component_id=component,
            resource_id=resource,
            quantity=1,
        )
        calendar_id = put(
            calendar.AcademicCalendar,
            "calendar",
            semester_id=term,
            campus_id=campus,
            sequence=1,
            timezone="Asia/Tehran",
        )
        week = put(
            calendar.AcademicWeek,
            "week",
            semester_id=term,
            calendar_id=calendar_id,
            number=1,
            starts_on=START,
            ends_on=date(2026, 9, 13),
            parity="odd",
        )
        put(
            calendar.CalendarDay,
            "day",
            semester_id=term,
            calendar_id=calendar_id,
            academic_week_id=week,
            academic_date=START,
            kind="instruction",
        )
        recurring = put(
            calendar.RecurringSession,
            "recurring-session",
            semester_id=term,
            calendar_id=calendar_id,
            component_id=component,
            code="FIRST-LAB",
            pattern="custom",
            weekday=1,
            local_start=time(11, 30),
            planned_minutes=120,
        )
        put(
            calendar.RecurringSessionWeek,
            "recurring-week",
            semester_id=term,
            calendar_id=calendar_id,
            component_id=component,
            recurring_session_id=recurring,
            academic_week_id=week,
        )
        put(
            calendar.TeachingOccurrence,
            "occurrence",
            semester_id=term,
            calendar_id=calendar_id,
            component_id=component,
            recurring_session_id=recurring,
            academic_date=START,
            starts_at=datetime(2026, 9, 7, 8, tzinfo=UTC),
            ends_at=datetime(2026, 9, 7, 10, tzinfo=UTC),
        )
        assignment = put(
            teaching.TeachingAssignment,
            "assignment",
            semester_id=term,
            component_id=component,
            professor_id=professor,
            employment_id=employment,
        )
        put(
            teaching.WorkloadAllocation,
            "workload",
            semester_id=term,
            assignment_id=assignment,
            credits=Decimal("1.500"),
            basis="Synthetic workload example",
        )
    return tenant


def main() -> None:
    parser = argparse.ArgumentParser(description="Create an isolated synthetic academic fixture.")
    parser.add_argument("--code", default="demo-schedora")
    options = parser.parse_args()
    settings = load_settings()
    if settings.environment == "production":
        parser.error("synthetic seed requires a development or test environment")
    database = Database(settings.connection_url())
    try:
        print(seed_academics(database, options.code))
    finally:
        database.close()


if __name__ == "__main__":
    main()
