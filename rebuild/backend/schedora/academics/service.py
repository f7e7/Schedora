from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select

from schedora.academics.calendar import (
    AcademicCalendar,
    CalendarDay,
    RecurringSession,
    TeachingOccurrence,
)
from schedora.academics.catalog import (
    AcademicYear,
    Course,
    Department,
    Professor,
    ProfessorEmployment,
    ProfessorQualification,
    Semester,
    Student,
)
from schedora.academics.repository import AcademicRepository
from schedora.academics.teaching import (
    Enrollment,
    Offering,
    Section,
    SessionComponent,
    TeachingAssignment,
    WorkloadAllocation,
)
from schedora.database import Database


class AcademicConflict(ValueError):
    pass


def valid_amount(value: Decimal, maximum: Decimal, scale: Decimal) -> bool:
    return value.is_finite() and 0 <= value <= maximum and value == value.quantize(scale)


class AcademicService:
    """Transactional use cases for callers that already resolved university scope."""

    def __init__(self, database: Database) -> None:
        self.database = database

    def create_semester(
        self, tenant: UUID, year_id: UUID, code: str, starts_on: date, ends_on: date
    ) -> UUID:
        with self.database.tenant_transaction(tenant) as session:
            repo = AcademicRepository(session, tenant)
            year = repo.require(AcademicYear, year_id)
            if not year.starts_on <= starts_on <= ends_on <= year.ends_on:
                raise ValueError("semester dates must fall within the academic year")
            return repo.add(
                Semester(
                    tenant_id=tenant,
                    academic_year_id=year_id,
                    code=code,
                    starts_on=starts_on,
                    ends_on=ends_on,
                )
            ).id

    def create_course(
        self, tenant: UUID, department_id: UUID, code: str, title: str, credits: Decimal
    ) -> UUID:
        if not valid_amount(credits, Decimal("99999.99"), Decimal("0.01")):
            raise ValueError("academic credits must be a nonnegative amount with two decimals")
        if not code.strip() or not title.strip():
            raise ValueError("course code and title are required")
        with self.database.tenant_transaction(tenant) as session:
            repo = AcademicRepository(session, tenant)
            repo.require(Department, department_id)
            return repo.add(
                Course(
                    tenant_id=tenant,
                    department_id=department_id,
                    code=code.strip(),
                    title=title.strip(),
                    academic_credits=credits,
                )
            ).id

    def rename_course(self, tenant: UUID, course_id: UUID, revision: int, title: str) -> int:
        if not title.strip():
            raise ValueError("course title is required")
        with self.database.tenant_transaction(tenant) as session:
            repo = AcademicRepository(session, tenant)
            course = repo.require(Course, course_id, lock=True)
            if course.revision != revision:
                raise AcademicConflict("course revision changed")
            course.title = title.strip()
            session.flush()
            return course.revision

    def archive_course(self, tenant: UUID, course_id: UUID, revision: int) -> None:
        with self.database.tenant_transaction(tenant) as session:
            course = AcademicRepository(session, tenant).require(Course, course_id, lock=True)
            if course.revision != revision:
                raise AcademicConflict("course revision changed")
            course.archived_at = datetime.now(UTC)

    def enroll(self, tenant: UUID, section_id: UUID, student_id: UUID) -> UUID:
        with self.database.tenant_transaction(tenant) as session:
            repo = AcademicRepository(session, tenant)
            section = repo.require(Section, section_id)
            repo.require(Student, student_id)
            return repo.add(
                Enrollment(
                    tenant_id=tenant,
                    semester_id=section.semester_id,
                    section_id=section_id,
                    student_id=student_id,
                )
            ).id

    def assign_professor(
        self, tenant: UUID, component_id: UUID, professor_id: UUID, employment_id: UUID
    ) -> UUID:
        with self.database.tenant_transaction(tenant) as session:
            repo = AcademicRepository(session, tenant)
            component = repo.require(SessionComponent, component_id, lock=True)
            self.validate_assignment(repo, component_id, professor_id, employment_id)
            return repo.add(
                TeachingAssignment(
                    tenant_id=tenant,
                    semester_id=component.semester_id,
                    component_id=component_id,
                    professor_id=professor_id,
                    employment_id=employment_id,
                )
            ).id

    @classmethod
    def validate_assignment(
        cls, repo: AcademicRepository, component_id: UUID, professor_id: UUID, employment_id: UUID
    ) -> None:
        component = repo.require(SessionComponent, component_id, lock=True)
        repo.require(Professor, professor_id)
        section = repo.require(Section, component.section_id)
        offering = repo.require(Offering, section.offering_id)
        semester = repo.require(Semester, offering.semester_id)
        employment = repo.require(ProfessorEmployment, employment_id)
        dates = repo.session.scalars(
            select(TeachingOccurrence.academic_date).where(
                TeachingOccurrence.tenant_id == repo.tenant_id,
                TeachingOccurrence.semester_id == semester.id,
                TeachingOccurrence.component_id == component_id,
                TeachingOccurrence.archived_at.is_(None),
            )
        ).all()
        cls._require_qualified(
            repo,
            component,
            offering,
            professor_id,
            employment,
            [(day, day) for day in dates] if dates else [(semester.starts_on, semester.ends_on)],
        )

    def allocate_workload(
        self, tenant: UUID, assignment_id: UUID, credits: Decimal, basis: str
    ) -> UUID:
        if not valid_amount(credits, Decimal("999999.999"), Decimal("0.001")) or not basis.strip():
            raise ValueError("workload credits and their basis must be explicit")
        with self.database.tenant_transaction(tenant) as session:
            repo = AcademicRepository(session, tenant)
            assignment = repo.require(TeachingAssignment, assignment_id)
            return repo.add(
                WorkloadAllocation(
                    tenant_id=tenant,
                    semester_id=assignment.semester_id,
                    assignment_id=assignment_id,
                    credits=credits,
                    basis=basis.strip(),
                )
            ).id

    def record_occurrence(
        self,
        tenant: UUID,
        component_id: UUID,
        calendar_id: UUID,
        starts_at: datetime,
        ends_at: datetime,
        *,
        recurring_session_id: UUID | None = None,
    ) -> UUID:
        if starts_at.utcoffset() is None or ends_at.utcoffset() is None:
            raise ValueError("occurrence timestamps must be timezone aware")
        starts_at = starts_at.astimezone(UTC)
        ends_at = ends_at.astimezone(UTC)
        duration = ends_at - starts_at
        if duration.total_seconds() <= 0 or duration.total_seconds() % 60:
            raise ValueError("occurrence duration must be positive whole minutes")
        with self.database.tenant_transaction(tenant) as session:
            repo = AcademicRepository(session, tenant)
            component = repo.require(SessionComponent, component_id, lock=True)
            section = repo.require(Section, component.section_id)
            offering = repo.require(Offering, section.offering_id)
            semester = repo.require(Semester, offering.semester_id)
            calendar = repo.require(AcademicCalendar, calendar_id)
            if (calendar.semester_id, calendar.campus_id) != (semester.id, offering.campus_id):
                raise ValueError("calendar must match the offering term and campus")
            academic_date = starts_at.astimezone(ZoneInfo(calendar.timezone)).date()
            day = session.scalar(
                select(CalendarDay).where(
                    CalendarDay.tenant_id == tenant,
                    CalendarDay.calendar_id == calendar_id,
                    CalendarDay.academic_date == academic_date,
                    CalendarDay.archived_at.is_(None),
                )
            )
            if (
                day is None
                or day.kind not in {"instruction", "makeup"}
                or not semester.starts_on <= academic_date <= semester.ends_on
            ):
                raise ValueError("occurrence must begin on an instructional date in the term")
            if recurring_session_id is not None:
                recurring = repo.require(RecurringSession, recurring_session_id)
                if (recurring.calendar_id, recurring.component_id) != (calendar_id, component_id):
                    raise ValueError("recurring session must match the occurrence")
            overlap = session.scalar(
                select(TeachingOccurrence.id)
                .where(
                    TeachingOccurrence.tenant_id == tenant,
                    TeachingOccurrence.semester_id == semester.id,
                    TeachingOccurrence.component_id == component_id,
                    TeachingOccurrence.archived_at.is_(None),
                    TeachingOccurrence.starts_at < ends_at,
                    TeachingOccurrence.ends_at > starts_at,
                )
                .limit(1)
            )
            if overlap is not None:
                raise ValueError("occurrence overlaps an existing component session")
            assignments = session.scalars(
                select(TeachingAssignment).where(
                    TeachingAssignment.tenant_id == tenant,
                    TeachingAssignment.component_id == component_id,
                    TeachingAssignment.archived_at.is_(None),
                )
            )
            for assignment in assignments:
                employment = repo.require(ProfessorEmployment, assignment.employment_id)
                self._require_qualified(
                    repo,
                    component,
                    offering,
                    assignment.professor_id,
                    employment,
                    [(academic_date, academic_date)],
                )
            return repo.add(
                TeachingOccurrence(
                    tenant_id=tenant,
                    semester_id=semester.id,
                    calendar_id=calendar_id,
                    component_id=component_id,
                    recurring_session_id=recurring_session_id,
                    academic_date=academic_date,
                    starts_at=starts_at,
                    ends_at=ends_at,
                )
            ).id

    @staticmethod
    def _require_qualified(
        repo: AcademicRepository,
        component: SessionComponent,
        offering: Offering,
        professor_id: UUID,
        employment: ProfessorEmployment,
        intervals: list[tuple[date, date]],
    ) -> None:
        if employment.professor_id != professor_id:
            raise ValueError("appointment must belong to the assigned professor")
        earliest = min(start for start, _ in intervals)
        latest = max(end for _, end in intervals)
        if employment.starts_on > earliest or (
            employment.ends_on is not None and employment.ends_on < latest
        ):
            raise ValueError("appointment must cover the teaching dates")
        qualifications = repo.session.scalars(
            select(ProfessorQualification).where(
                ProfessorQualification.tenant_id == repo.tenant_id,
                ProfessorQualification.professor_id == professor_id,
                ProfessorQualification.course_id == offering.course_id,
                ProfessorQualification.component_kind == component.kind,
                ProfessorQualification.valid_from <= latest,
                or_(
                    ProfessorQualification.valid_until.is_(None),
                    ProfessorQualification.valid_until >= earliest,
                ),
                ProfessorQualification.archived_at.is_(None),
            )
        ).all()
        if not all(
            any(
                q.valid_from <= start and (q.valid_until is None or q.valid_until >= end)
                for q in qualifications
            )
            for start, end in intervals
        ):
            raise ValueError("professor qualification must cover every teaching date")
