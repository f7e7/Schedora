from datetime import date
from typing import Literal, cast
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from schedora.academics import catalog as c
from schedora.academics import rules as r
from schedora.academics import teaching as t
from schedora.academics.base import VersionedRecord
from schedora.academics.group_counts import count_state, program_scope, require
from schedora.academics.institutional_policies import InstitutionalPolicies, PolicyConflict
from schedora.academics.policy_contract import Category, PolicyScope
from schedora.academics.validation import InputError
from schedora.identity.access import Access
from schedora.identity.auth import Principal
from schedora.identity.policy import Permission


def ref(row: VersionedRecord) -> r.Record:
    return r.Record(table=row.__tablename__, id=row.id, revision=row.revision)


def course_ref(session: Session, tenant: UUID, key: UUID) -> r.Record | None:
    row = session.get(c.Course, key)
    return (
        ref(row)
        if row is not None and row.tenant_id == tenant and row.archived_at is None
        else None
    )


class AcademicRules:
    def __init__(self, access: Access) -> None:
        self.access = access

    def inspect(
        self,
        principal: Principal,
        tenant: UUID,
        program_id: UUID,
        term_id: UUID,
        cohort_id: UUID,
        on: date,
    ) -> dict[str, object]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            self.access._with_university_lock(session, tenant)
            program = require(session, tenant, c.AcademicProgram, program_id)
            scope = program_scope(session, tenant, program)
            if not self.access._allowed(
                session, tenant, principal.account_id, Permission.CATALOG, scope
            ):
                raise InputError(404, "not_found")
            term = require(session, tenant, c.Semester, term_id)
            cohort = require(session, tenant, c.AdmissionCohort, cohort_id)
            if cohort.program_id != program.id:
                raise InputError(404, "not_found")
            inputs = self.capture(session, tenant, program, term, cohort, on)
            return {"inputs": inputs, "findings": r.evaluate(inputs)}

    @classmethod
    def capture(
        cls,
        session: Session,
        tenant: UUID,
        program: c.AcademicProgram,
        term: c.Semester,
        cohort: c.AdmissionCohort,
        on: date,
    ) -> r.RuleInput:
        department = require(session, tenant, c.Department, program.department_id)
        faculty = require(session, tenant, c.Faculty, department.faculty_id)
        level = require(session, tenant, c.DegreeLevel, program.degree_level_id)
        academic_group = (
            require(session, tenant, c.EducationalGroup, program.educational_group_id)
            if program.educational_group_id
            else None
        )
        year = require(session, tenant, c.AcademicYear, term.academic_year_id)
        entry = require(session, tenant, c.AcademicYear, cohort.entry_year_id)
        version = require(session, tenant, c.CurriculumVersion, cohort.curriculum_version_id)
        university = session.get(c.University, tenant)
        if university is None or university.archived_at is not None:
            raise InputError(404, "not_found")
        lessons = tuple(
            r.CurriculumItem(
                record=ref(row),
                course=course_ref(session, tenant, row.course_id),
                kind=row.requirement_kind,
            )
            for row in session.scalars(
                select(c.CurriculumCourse)
                .where(
                    c.CurriculumCourse.tenant_id == tenant,
                    c.CurriculumCourse.curriculum_version_id == version.id,
                    c.CurriculumCourse.archived_at.is_(None),
                )
                .order_by(c.CurriculumCourse.id)
            )
        )
        edges = tuple(
            r.Relationship(
                record=ref(row),
                course_id=row.course_id,
                related_course_id=row.related_course_id,
                related_course=course_ref(session, tenant, row.related_course_id),
                kind=cast(Literal["prerequisite", "corequisite", "equivalency"], row.kind),
            )
            for row in session.scalars(
                select(c.CourseRelationship)
                .where(
                    c.CourseRelationship.tenant_id == tenant,
                    c.CourseRelationship.curriculum_version_id == version.id,
                    c.CourseRelationship.archived_at.is_(None),
                )
                .order_by(c.CourseRelationship.id)
            )
        )
        components, assignments = cls._teaching(
            session,
            tenant,
            term.id,
            department.id,
            {item.course.id for item in lessons if item.course is not None},
        )
        count, groups = count_state(session, tenant, program.id, term.id)
        return r.RuleInput(
            scope=r.RuleScope(
                university_id=tenant,
                faculty_id=faculty.id,
                department_id=department.id,
                program_id=program.id,
                semester_id=term.id,
                cohort_id=cohort.id,
            ),
            on=on,
            hierarchy=(
                ref(university),
                ref(faculty),
                ref(department),
                *((ref(academic_group),) if academic_group else ()),
                ref(level),
                ref(program),
                ref(year),
                ref(term),
                ref(entry),
                ref(cohort),
            ),
            term_dates=(term.starts_on, term.ends_on),
            year_dates=(year.starts_on, year.ends_on),
            entry_dates=(entry.starts_on, entry.ends_on),
            curriculum_effective_on=version.effective_on,
            curriculum=ref(version),
            courses=lessons,
            relationships=edges,
            components=components,
            assignments=assignments,
            group_configuration=ref(count) if count else None,
            desired_count=count.desired_count if count else None,
            groups=tuple(ref(group) for group in groups),
            policies=cls._policies(session, tenant, program.id, term, on),
        )

    @staticmethod
    def _policies(
        session: Session,
        tenant: UUID,
        program_id: UUID,
        term: c.Semester,
        on: date,
    ) -> tuple[r.PolicyInput, ...]:
        if not term.starts_on <= on <= term.ends_on:
            return ()
        inputs = []
        for category in Category:
            try:
                result = InstitutionalPolicies.resolve_in_transaction(
                    session,
                    tenant,
                    PolicyScope(program_id=program_id, semester_id=term.id),
                    category,
                    on,
                )
            except PolicyConflict as error:
                inputs.append(
                    r.PolicyInput(
                        category=category.value,
                        status="conflict",
                        conflicts=tuple(
                            r.PolicyEvidence.model_validate(item.reference())
                            for item in error.candidates
                        ),
                    )
                )
                continue
            selected = result["selected"]
            if selected is not None:
                inputs.append(
                    r.PolicyInput(
                        category=category.value,
                        status="resolved",
                        selected=r.PolicyEvidence.model_validate(selected),
                    )
                )
            else:
                inputs.append(
                    r.PolicyInput(
                        category=category.value,
                        status="unresolved",
                        required=category is Category.WORKLOAD,
                    )
                )
        return tuple(inputs)

    @classmethod
    def _teaching(
        cls,
        session: Session,
        tenant: UUID,
        term: UUID,
        department: UUID,
        courses: set[UUID],
    ) -> tuple[tuple[r.Component, ...], tuple[r.Assignment, ...]]:
        records = session.execute(
            select(t.SessionComponent, t.Offering, c.Course, c.Campus)
            .join(t.Section, t.Section.id == t.SessionComponent.section_id)
            .join(t.Offering, t.Offering.id == t.Section.offering_id)
            .join(c.Course, c.Course.id == t.Offering.course_id)
            .join(c.Campus, c.Campus.id == t.Offering.campus_id)
            .where(
                t.SessionComponent.tenant_id == tenant,
                t.SessionComponent.semester_id == term,
                t.Offering.department_id == department,
                c.Course.id.in_(courses),
                t.SessionComponent.archived_at.is_(None),
                t.Section.archived_at.is_(None),
                t.Offering.archived_at.is_(None),
                c.Campus.archived_at.is_(None),
            )
            .order_by(t.SessionComponent.id)
        )
        components, assignments = [], []
        for component, offering, course, campus in records:
            components.append(
                r.Component(
                    record=ref(component),
                    offering=ref(offering),
                    course=ref(course),
                    campus=ref(campus),
                    kind=component.kind,
                    required_minutes=component.required_contact_minutes,
                )
            )
            assignments.extend(cls._assignments(session, tenant, term, component, course.id))
        return tuple(components), tuple(assignments)

    @staticmethod
    def _assignments(
        session: Session,
        tenant: UUID,
        term: UUID,
        component: t.SessionComponent,
        course: UUID,
    ) -> list[r.Assignment]:
        rows = session.execute(
            select(t.TeachingAssignment, c.ProfessorEmployment)
            .join(
                c.ProfessorEmployment,
                c.ProfessorEmployment.id == t.TeachingAssignment.employment_id,
            )
            .where(
                t.TeachingAssignment.tenant_id == tenant,
                t.TeachingAssignment.semester_id == term,
                t.TeachingAssignment.component_id == component.id,
                t.TeachingAssignment.archived_at.is_(None),
            )
            .order_by(t.TeachingAssignment.id)
        )
        return [
            r.Assignment(
                record=ref(assignment),
                professor_id=assignment.professor_id,
                component=ref(component),
                employment=(
                    r.Qualification(
                        record=ref(employment),
                        starts_on=employment.starts_on,
                        ends_on=employment.ends_on,
                    )
                    if employment.archived_at is None
                    else None
                ),
                qualifications=tuple(
                    r.Qualification(record=ref(q), starts_on=q.valid_from, ends_on=q.valid_until)
                    for q in session.scalars(
                        select(c.ProfessorQualification)
                        .where(
                            c.ProfessorQualification.tenant_id == tenant,
                            c.ProfessorQualification.professor_id == assignment.professor_id,
                            c.ProfessorQualification.course_id == course,
                            c.ProfessorQualification.component_kind == component.kind,
                            c.ProfessorQualification.archived_at.is_(None),
                        )
                        .order_by(c.ProfessorQualification.id)
                    )
                ),
            )
            for assignment, employment in rows
        ]
