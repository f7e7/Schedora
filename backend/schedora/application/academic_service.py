from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm.exc import StaleDataError

from schedora.application.jobs import TenantContext
from schedora.domains.academic.rules import AcademicConflict, AcademicError, DateRange, covers_dates
from schedora.domains.workload.shares import InstructorShare, validate_team
from schedora.persistence.academic_repository import AcademicRepository
from schedora.persistence.database import Database
from schedora.persistence.models.academic import AcademicYear, Course, Department, Semester
from schedora.persistence.models.policies import PolicyVersion
from schedora.persistence.models.scheduling import TeachingOccurrence
from schedora.persistence.models.staff import (
    ComponentInstructor,
    Professor,
    ProfessorEmployment,
    ProfessorQualification,
    TeachingCreditAllocation,
    WorkloadPolicy,
)
from schedora.persistence.models.teaching import (
    Component,
    Offering,
    OfferingCrossList,
    OfferingDepartment,
    Section,
)


class AcademicService:
    def __init__(self, database: Database) -> None:
        self.database = database

    def create_semester(
        self, tenant: TenantContext, year_id: UUID, code: str, starts_on: date, ends_on: date
    ) -> UUID:
        DateRange(starts_on, ends_on)
        with self.database.tenant_transaction(tenant.tenant_id) as session:
            repo = AcademicRepository(session, tenant.tenant_id)
            repo.university()
            year = repo.require(AcademicYear, year_id, lock=True)
            if starts_on < year.starts_on or ends_on > year.ends_on:
                raise AcademicError("semester dates must be within its academic year")
            return repo.add(
                Semester(
                    tenant_id=tenant.tenant_id,
                    academic_year_id=year_id,
                    code=code,
                    starts_on=starts_on,
                    ends_on=ends_on,
                )
            ).id

    def create_offering(
        self,
        tenant: TenantContext,
        semester_id: UUID,
        department_id: UUID,
        course_id: UUID,
        code: str,
        *,
        shared_departments: Sequence[UUID] = (),
        cross_listed_courses: Sequence[UUID] = (),
    ) -> UUID:
        tenant_id = tenant.tenant_id
        with self.database.tenant_transaction(tenant_id) as session:
            repo = AcademicRepository(session, tenant_id)
            repo.university()
            repo.require(Semester, semester_id)
            repo.require(Department, department_id)
            repo.require(Course, course_id)
            offering = repo.add(
                Offering(
                    tenant_id=tenant_id,
                    semester_id=semester_id,
                    department_id=department_id,
                    course_id=course_id,
                    code=code,
                )
            )
            for shared_id in dict.fromkeys(shared_departments):
                if shared_id == department_id:
                    raise AcademicError("the owner already participates in the offering")
                repo.require(Department, shared_id)
                repo.add(
                    OfferingDepartment(
                        tenant_id=tenant_id,
                        semester_id=semester_id,
                        offering_id=offering.id,
                        department_id=shared_id,
                    )
                )
            for alias_id in dict.fromkeys(cross_listed_courses):
                if alias_id == course_id:
                    raise AcademicError("the primary course cannot be cross-listed with itself")
                repo.require(Course, alias_id)
                repo.add(
                    OfferingCrossList(
                        tenant_id=tenant_id,
                        semester_id=semester_id,
                        offering_id=offering.id,
                        course_id=alias_id,
                    )
                )
            return offering.id

    def rename_course(
        self, tenant: TenantContext, course_id: UUID, title: str, expected_version: int
    ) -> int:
        try:
            with self.database.tenant_transaction(tenant.tenant_id) as session:
                repo = AcademicRepository(session, tenant.tenant_id)
                repo.university()
                course = repo.require(Course, course_id)
                if course.row_version != expected_version:
                    raise AcademicConflict("course version changed")
                course.title = title
                session.flush()
                return course.row_version
        except StaleDataError as error:
            raise AcademicConflict("course version changed") from error

    def approve_component_team(
        self, tenant: TenantContext, component_id: UUID, team: Sequence[InstructorShare]
    ) -> tuple[UUID, ...]:
        validate_team(team)
        tenant_id = tenant.tenant_id
        with self.database.tenant_transaction(tenant_id) as session:
            repo = AcademicRepository(session, tenant_id)
            repo.university()
            component = repo.require(Component, component_id, lock=True)
            section = repo.require(Section, component.section_id)
            offering = repo.require(Offering, section.offering_id)
            semester = repo.require(Semester, component.semester_id)
            repo.require(Course, offering.course_id)
            if (
                session.scalar(
                    select(ComponentInstructor.id)
                    .where(
                        ComponentInstructor.tenant_id == tenant_id,
                        ComponentInstructor.semester_id == semester.id,
                        ComponentInstructor.component_id == component_id,
                    )
                    .limit(1)
                )
                is not None
            ):
                raise AcademicConflict("component already has a recorded teaching team")

            dates = list(
                session.scalars(
                    select(TeachingOccurrence.academic_date)
                    .where(
                        TeachingOccurrence.tenant_id == tenant_id,
                        TeachingOccurrence.semester_id == semester.id,
                        TeachingOccurrence.component_id == component_id,
                        TeachingOccurrence.archived_at.is_(None),
                    )
                    .distinct()
                )
            )
            if not dates:
                dates = [
                    semester.starts_on + timedelta(days=offset)
                    for offset in range((semester.ends_on - semester.starts_on).days + 1)
                ]

            now = datetime.now(UTC)
            approved: list[UUID] = []
            for member in team:
                repo.require(Professor, member.professor_id)
                qualifications = session.scalars(
                    select(ProfessorQualification)
                    .where(
                        ProfessorQualification.tenant_id == tenant_id,
                        ProfessorQualification.professor_id == member.professor_id,
                        ProfessorQualification.course_id == offering.course_id,
                        ProfessorQualification.component_kind == component.kind,
                        ProfessorQualification.archived_at.is_(None),
                        ProfessorQualification.approved_at <= now,
                    )
                    .with_for_update(read=True)
                ).all()
                intervals = [
                    DateRange(item.valid_from, item.valid_until) for item in qualifications
                ]
                if not covers_dates(intervals, dates):
                    raise AcademicError(
                        "professor qualification does not cover the component dates"
                    )
                approved.append(
                    repo.add(
                        ComponentInstructor(
                            tenant_id=tenant_id,
                            semester_id=semester.id,
                            component_id=component_id,
                            professor_id=member.professor_id,
                            role=member.role,
                            teaching_share=member.share,
                            approved_by=tenant.actor_id,
                            approved_at=now,
                        )
                    ).id
                )
            return tuple(approved)

    def allocate_workload(
        self,
        tenant: TenantContext,
        instructor_id: UUID,
        employment_id: UUID,
        workload_policy_id: UUID,
        credits: Decimal,
    ) -> UUID:
        if (
            not credits.is_finite()
            or not 0 <= credits <= Decimal("999999.999")
            or credits != credits.quantize(Decimal("0.001"))
        ):
            raise AcademicError("invalid teaching workload credit precision or value")
        tenant_id = tenant.tenant_id
        with self.database.tenant_transaction(tenant_id) as session:
            repo = AcademicRepository(session, tenant_id)
            repo.university()
            instructor = repo.require(ComponentInstructor, instructor_id)
            employment = repo.require(ProfessorEmployment, employment_id)
            policy = repo.require(WorkloadPolicy, workload_policy_id)
            policy_version = repo.require(PolicyVersion, policy.policy_version_id)
            semester = repo.require(Semester, instructor.semester_id)
            if employment.professor_id != instructor.professor_id:
                raise AcademicError("employment belongs to a different professor")
            if employment.employment_type_id != policy.employment_type_id:
                raise AcademicError("workload policy does not apply to the employment type")
            if employment.starts_on > semester.ends_on or (
                employment.ends_on is not None and employment.ends_on < semester.starts_on
            ):
                raise AcademicError("employment does not overlap the semester")
            if policy_version.approved_at is None or policy_version.approved_at > datetime.now(UTC):
                raise AcademicError("workload policy version has no effective approval")
            if policy_version.effective_on > semester.ends_on or (
                policy_version.effective_until is not None
                and policy_version.effective_until < semester.starts_on
            ):
                raise AcademicError("workload policy version does not overlap the semester")
            return repo.add(
                TeachingCreditAllocation(
                    tenant_id=tenant_id,
                    semester_id=instructor.semester_id,
                    instructor_id=instructor_id,
                    professor_id=instructor.professor_id,
                    employment_id=employment_id,
                    workload_policy_id=workload_policy_id,
                    workload_credits=credits,
                )
            ).id
