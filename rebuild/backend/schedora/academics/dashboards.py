"""Read projections for dashboard audiences. Existing services own all mutations."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import cast
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from schedora.academics.calendar import AcademicCalendar, TeachingOccurrence
from schedora.academics.catalog import (
    AcademicProgram,
    Campus,
    Course,
    Department,
    Faculty,
    Professor,
    Semester,
    Student,
    University,
)
from schedora.academics.governance import Governance
from schedora.academics.governance_contract import ownership
from schedora.academics.governance_models import (
    DepartmentSelection,
    GovernanceRound,
    PresidentialDecision,
    PresidentialSubmission,
    UniversityComposite,
)
from schedora.academics.institutional_policies import InstitutionalPolicies, scope_of, target
from schedora.academics.policy_models import PolicyVersion
from schedora.academics.publication import Activation, Publications
from schedora.academics.publication_amendments import active
from schedora.academics.publication_models import Amendment, Notification, Publication
from schedora.academics.publication_outbox import authorized
from schedora.academics.recommendation_models import CourseMergeProposal
from schedora.academics.report_projection import Kind
from schedora.academics.reports import Audience, Reports, minutes, workload
from schedora.academics.schedule_contract import Validation
from schedora.academics.schedule_models import ScheduleRevision, SemesterSnapshot
from schedora.academics.schedule_service import ScheduleService
from schedora.academics.solver_jobs import now
from schedora.academics.solver_models import SchedulingAlternative, SchedulingJob
from schedora.academics.teaching import (
    Offering,
    ProgramGroupCount,
    Section,
    SessionComponent,
    StudentGroup,
    TeachingAssignment,
    WorkloadAllocation,
)
from schedora.academics.validation import InputError
from schedora.identity.access import UNIVERSITY_SCOPE, Access, grant_scope, unexpired_grant
from schedora.identity.auth import Principal
from schedora.identity.models import Account, IdentityAudit, Invitation, Membership, RoleGrant
from schedora.identity.policy import Role, Scope


@dataclass(frozen=True)
class Selection:
    scopes: tuple[Scope, ...]
    faculty: UUID | None
    department: UUID | None

    def permits(self, scope: Scope) -> bool:
        return (
            (self.faculty is None or scope.faculty_id == self.faculty)
            and (self.department is None or scope.department_id == self.department)
            and any(grant.covers(scope) for grant in self.scopes)
        )

    @property
    def global_read(self) -> bool:
        return self.permits(UNIVERSITY_SCOPE)

    @property
    def projection(self) -> tuple[Scope, ...]:
        return tuple(
            Scope(
                grant.campus_id,
                self.faculty or grant.faculty_id,
                self.department or grant.department_id,
            )
            for grant in self.scopes
            if (self.faculty is None or grant.faculty_id in {None, self.faculty})
            and (self.department is None or grant.department_id in {None, self.department})
        )


def term_rows[T](session: Session, model: type[T], tenant: UUID, term: UUID) -> Sequence[T]:
    table = model.__table__  # type: ignore[attr-defined]
    query = select(model).where(table.c.tenant_id == tenant, table.c.semester_id == term)
    if "archived_at" in table.c:
        query = query.where(table.c.archived_at.is_(None))
    return session.scalars(query).all()


def entry(key: str, **values: object) -> dict[str, object]:
    return {"key": key, **values}


class Dashboards:
    def __init__(self, access: Access) -> None:
        self.access = access
        self.reports = Reports(ScheduleService(access))
        self.policies = InstitutionalPolicies(access)
        self.governance = Governance(self.reports.service)

    def index(self, principal: Principal) -> dict[str, object]:
        with self.access.db.sessions() as session:
            tenants = session.scalars(text("SELECT public.solver_tenant_ids()")).all()
            generated = now(session)
        options: list[dict[str, object]] = []
        provisioning: list[dict[str, object]] = []
        for tenant in tenants:
            if self.access.auth.settings.university_id not in {None, tenant}:
                continue
            with self.access.db.tenant_transaction(tenant) as session:
                university = session.get(University, tenant)
                if university is None or university.archived_at is not None:
                    continue
                member = self.access._member(session, tenant, principal.account_id)
                grants = self.access._grants(session, member) if member else []
                roles = sorted({grant.role for grant in grants})
                record = {"university_id": tenant, "name": university.name, "code": university.code}
                if roles:
                    options.append({**record, "roles": roles})
                if principal.platform_admin:
                    onboarded = session.scalar(
                        select(RoleGrant.id)
                        .join(Membership, RoleGrant.membership_id == Membership.id)
                        .join(Account, Membership.account_id == Account.id)
                        .where(
                            RoleGrant.tenant_id == tenant,
                            RoleGrant.role == Role.UNIVERSITY_ADMIN.value,
                            RoleGrant.archived_at.is_(None),
                            unexpired_grant(),
                            Membership.archived_at.is_(None),
                            Account.disabled_at.is_(None),
                        )
                        .limit(1)
                    )
                    pending = self.invitations(session, tenant, generated, platform=True)
                    provisioning.append(
                        {
                            **record,
                            "onboarded": onboarded is not None,
                            "pending_invitations": pending,
                        }
                    )
        options.sort(key=lambda row: str(row["code"]))
        provisioning.sort(key=lambda row: str(row["code"]))
        return {
            "generated_at": generated,
            "universities": options,
            "platform": {
                "universities": provisioning,
                "database": "reachable",
            }
            if principal.platform_admin
            else None,
        }

    @staticmethod
    def invitations(session: Session, tenant: UUID, at: datetime, *, platform: bool = False) -> int:
        query = (
            select(func.count())
            .select_from(Invitation)
            .where(
                Invitation.tenant_id == tenant,
                Invitation.archived_at.is_(None),
                Invitation.used_at.is_(None),
                Invitation.expires_at > at,
                (Invitation.grant_expires_at.is_(None) | (Invitation.grant_expires_at > at)),
            )
        )
        query = query.where(
            Invitation.role == Role.UNIVERSITY_ADMIN.value
            if platform
            else Invitation.role != Role.UNIVERSITY_ADMIN.value
        )
        return session.scalar(query) or 0

    def view(
        self,
        principal: Principal,
        tenant: UUID,
        role: Role,
        term: UUID | None,
        faculty: UUID | None,
        department: UUID | None,
    ) -> dict[str, object]:
        self.access._mode(tenant)
        with self.access.db.tenant_transaction(tenant) as session:
            member = self.access._member(session, tenant, principal.account_id)
            grants = self.access._grants(session, member) if member else []
            scopes = tuple(grant_scope(grant) for grant in grants if grant.role == role)
            if member is None or not scopes:
                if (
                    member is not None
                    and session.scalar(
                        select(RoleGrant.id)
                        .where(
                            RoleGrant.tenant_id == tenant,
                            RoleGrant.membership_id == member.id,
                            RoleGrant.role == role,
                            RoleGrant.archived_at.is_(None),
                            RoleGrant.expires_at <= func.now(),
                        )
                        .limit(1)
                    )
                    is not None
                ):
                    raise InputError(403, "dashboard_grant_expired")
                raise InputError(404, "not_found")
            view = self.project(
                session, tenant, member, role, Selection(scopes, faculty, department), term
            )
        if role is Role.PUBLISHER and term:
            sections = cast(dict[str, object], view["sections"])
            proposals = cast(list[dict[str, UUID]], sections.get("proposals", []))
            if proposals:
                approval = proposals[0]
                try:
                    Publications(self.reports.service).activate(
                        principal,
                        tenant,
                        term,
                        Activation(
                            submission_id=approval["submission_id"],
                            revision_id=approval["id"],
                            expected_active_id=cast(UUID | None, view["publication_id"]),
                        ),
                        preview=True,
                    )
                except InputError as error:
                    if error.status != 409:
                        raise
                    sections["publication_readiness"] = [entry("readiness", status=error.code)]
                else:
                    sections["publication_readiness"] = [entry("readiness", status="eligible")]
            else:
                sections["publication_readiness"] = [entry("readiness", status="no_approval")]
        return view

    def project(
        self,
        session: Session,
        tenant: UUID,
        member: Membership,
        role: Role,
        selection: Selection,
        term: UUID | None,
    ) -> dict[str, object]:
        generated = now(session)
        personal = role in {Role.PROFESSOR, Role.STUDENT}
        management = role in {
            Role.UNIVERSITY_ADMIN,
            Role.EDUCATION_MANAGER,
            Role.FACULTY_MANAGER,
            Role.DEPARTMENT_MANAGER,
            Role.SCHEDULING_OPERATOR,
            Role.AUDITOR,
        }
        if not management and (selection.faculty or selection.department):
            raise InputError(404, "not_found")
        departments: list[dict[str, object]] = []
        faculties: list[dict[str, object]] = []
        if management:
            departments, faculties = self.organizations(session, tenant, selection)
        terms = session.scalars(
            select(Semester)
            .where(Semester.tenant_id == tenant, Semester.archived_at.is_(None))
            .order_by(Semester.starts_on.desc(), Semester.id)
        ).all()
        selected = next((item for item in terms if item.id == term), None)
        if term is not None and selected is None:
            raise InputError(404, "dashboard_invalid_term")
        subject: Professor | Student | None = None
        if personal:
            subject = (
                session.get(Professor, member.professor_id)
                if role is Role.PROFESSOR and member.professor_id
                else (
                    session.get(Student, member.student_id)
                    if member.student_id and role is Role.STUDENT
                    else None
                )
            )
            if subject is None or subject.tenant_id != tenant or subject.archived_at:
                raise InputError(404, "not_found")
        options = [
            entry(
                "semester",
                id=item.id,
                code=item.code,
                starts_on=item.starts_on,
                ends_on=item.ends_on,
            )
            for item in terms
        ]
        result: dict[str, object] = {
            "university_id": tenant,
            "role": role,
            "generated_at": generated,
            "semester_id": term,
            "faculty_id": selection.faculty,
            "department_id": selection.department,
            "semester_revision": selected.revision if selected else None,
            "snapshot_id": None,
            "publication_id": None,
            "revision_id": None,
            "status": "select_term" if terms else "no_records",
            "terms": options,
            "faculties": faculties,
            "departments": departments,
            "metrics": {},
            "sections": {},
            "links": [],
        }
        if selected is None:
            return result
        publication = active(session, tenant, selected.id)
        metrics: dict[str, object] = {}
        sections: dict[str, object] = {}
        links: list[str] = []
        result.update(status="ready", metrics=metrics, sections=sections, links=links)
        if management and role is not Role.AUDITOR:
            self.academic(
                session, tenant, selected.id, role, selection, departments, metrics, sections
            )
        if role is Role.UNIVERSITY_ADMIN and selection.global_read:
            metrics["campuses"] = (
                session.scalar(
                    select(func.count())
                    .select_from(Campus)
                    .where(Campus.tenant_id == tenant, Campus.archived_at.is_(None))
                )
                or 0
            )
            metrics["courses"] = (
                session.scalar(
                    select(func.count())
                    .select_from(Course)
                    .where(Course.tenant_id == tenant, Course.archived_at.is_(None))
                )
                or 0
            )
            metrics["pending_invitations"] = self.invitations(session, tenant, generated)
            metrics["authorized_users"] = (
                session.scalar(
                    select(func.count())
                    .select_from(Membership)
                    .join(Account, Membership.account_id == Account.id)
                    .where(
                        Membership.tenant_id == tenant,
                        Membership.archived_at.is_(None),
                        Account.disabled_at.is_(None),
                    )
                )
                or 0
            )
            grants = termless_grants(session, tenant)
            metrics["grants"] = len(grants)
            sections["grants"] = [
                entry("grant", role=g.role, id=g.id, expires_at=g.expires_at) for g in grants
            ]
            invitations = session.scalars(
                select(Invitation)
                .where(
                    Invitation.tenant_id == tenant,
                    Invitation.archived_at.is_(None),
                    Invitation.role != Role.UNIVERSITY_ADMIN.value,
                )
                .order_by(Invitation.expires_at.desc(), Invitation.id)
                .limit(20)
            ).all()
            sections["invitations"] = [
                entry(
                    "invitation",
                    role=row.role,
                    id=row.id,
                    expires_at=row.expires_at,
                    status="closed"
                    if row.used_at
                    else "expired"
                    if row.expires_at <= generated
                    else "pending",
                )
                for row in invitations
            ]
            links.append("admin")
        if role is Role.EDUCATION_MANAGER:
            self.policy_summary(session, tenant, selected, selection, generated, metrics, sections)
        if role is Role.DEPARTMENT_MANAGER:
            round_row = self.department_work(
                session, tenant, selected.id, selection, departments, metrics, sections
            )
            if round_row is not None:
                result.update(
                    round_id=round_row.id,
                    snapshot_id=round_row.snapshot_id,
                    source_updated_at=round_row.created_at,
                )
            links.append("department")
        if personal or role in {Role.FACULTY_MANAGER, Role.DEPARTMENT_MANAGER}:
            self.published(
                session,
                tenant,
                selected.id,
                role,
                selection,
                member,
                publication,
                result,
                metrics,
                sections,
            )
            links.append("reports")
        if role is Role.PROFESSOR and subject is not None:
            windows = ScheduleService._windows(session, tenant, selected.id, subject.id)
            metrics["availability_windows"] = len(windows)
            sections["availability"] = ScheduleService._instructor_view(windows)
        if (
            role in {Role.SCHEDULING_OPERATOR, Role.AUDITOR, Role.PRESIDENT, Role.PUBLISHER}
            and selection.global_read
        ):
            self.global_schedule(
                session, tenant, selected.id, role, publication, result, metrics, sections, links
            )
        elif role in {Role.SCHEDULING_OPERATOR, Role.AUDITOR}:
            sections["scope_limited"] = True
            if role is Role.AUDITOR:
                self.published(
                    session,
                    tenant,
                    selected.id,
                    role,
                    selection,
                    member,
                    publication,
                    result,
                    metrics,
                    sections,
                )
                scoped = {
                    row["id"] for row in departments if selection.department in {None, row["id"]}
                }
                decisions = [
                    row
                    for row in term_rows(session, DepartmentSelection, tenant, selected.id)
                    if row.department_id in scoped
                ]
                sections["department_selections"] = [
                    entry(
                        "selection",
                        id=row.id,
                        round_id=row.round_id,
                        department_id=row.department_id,
                        revision_id=row.revision_id,
                        version=row.version,
                        created_at=row.created_at,
                    )
                    for row in sorted(
                        decisions, key=lambda row: (row.created_at, row.id), reverse=True
                    )[:20]
                ]
        if role in {Role.SCHEDULING_OPERATOR, Role.UNIVERSITY_ADMIN}:
            if not metrics["offerings"] or not metrics["generated_occurrences"]:
                result["status"] = "missing_configuration"
            elif metrics["unassigned_components"] or (
                selection.global_read
                and "snapshot" not in sections
                and role is Role.SCHEDULING_OPERATOR
            ):
                result["status"] = "incomplete_scheduling"
        return result

    @staticmethod
    def organizations(
        session: Session, tenant: UUID, selection: Selection
    ) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
        # Campus-only grants can see campus-bound offerings but do not grant directory access.
        unfiltered = Selection(selection.scopes, None, None)
        rows = session.execute(
            select(Department, Faculty)
            .join(Faculty, Faculty.id == Department.faculty_id)
            .where(
                Department.tenant_id == tenant,
                Faculty.tenant_id == tenant,
                Department.archived_at.is_(None),
                Faculty.archived_at.is_(None),
            )
            .order_by(Faculty.name, Department.name, Department.id)
        ).all()
        visible = [
            (dept, fac)
            for dept, fac in rows
            if unfiltered.permits(Scope(faculty_id=fac.id, department_id=dept.id))
        ]
        options = {fac.id: entry("faculty", id=fac.id, name=fac.name) for _, fac in visible}
        if selection.faculty is not None and selection.faculty not in options:
            raise InputError(404, "not_found")
        if selection.department is not None and not any(
            dept.id == selection.department and selection.faculty in {None, fac.id}
            for dept, fac in visible
        ):
            raise InputError(404, "not_found")
        return (
            [
                entry("department", id=dept.id, name=dept.name, faculty_id=fac.id)
                for dept, fac in visible
                if selection.faculty in {None, fac.id}
            ],
            list(options.values()),
        )

    @staticmethod
    def academic(
        session: Session,
        tenant: UUID,
        term: UUID,
        role: Role,
        selection: Selection,
        departments: list[dict[str, object]],
        metrics: dict[str, object],
        sections: dict[str, object],
    ) -> None:
        visible = {cast(UUID, row["id"]): row for row in departments}
        faculty = dict(
            session.execute(
                select(Department.id, Department.faculty_id).where(
                    Department.tenant_id == tenant, Department.archived_at.is_(None)
                )
            ).all()
        )
        offerings = {
            row.id: row
            for row in term_rows(session, Offering, tenant, term)
            if row.department_id in faculty
            and selection.permits(
                Scope(row.campus_id, faculty[row.department_id], row.department_id)
            )
        }
        section_ids = {
            row.id: row.offering_id
            for row in term_rows(session, Section, tenant, term)
            if row.offering_id in offerings
        }
        components = {
            row.id: offerings[section_ids[row.section_id]].department_id
            for row in term_rows(session, SessionComponent, tenant, term)
            if row.section_id in section_ids
        }
        assignments = [
            row
            for row in term_rows(session, TeachingAssignment, tenant, term)
            if row.component_id in components
        ]
        occurrences = [
            row
            for row in term_rows(session, TeachingOccurrence, tenant, term)
            if row.component_id in components
        ]
        calendars = {
            row.campus_id
            for row in term_rows(session, AcademicCalendar, tenant, term)
            if selection.permits(Scope(campus_id=row.campus_id))
            or row.campus_id in {offering.campus_id for offering in offerings.values()}
        }
        metrics.update(
            offerings=len(offerings),
            components=len(components),
            assignments=len(assignments),
            generated_occurrences=len(occurrences),
            calendars=len(calendars),
            unassigned_components=len(
                components.keys() - {row.component_id for row in assignments}
            ),
        )
        rows = [
            entry(
                "department",
                id=key,
                name=row["name"],
                offerings=sum(item.department_id == key for item in offerings.values()),
                components=sum(item == key for item in components.values()),
                assignments=sum(components[item.component_id] == key for item in assignments),
            )
            for key, row in visible.items()
            if selection.permits(Scope(faculty_id=faculty[key], department_id=key))
        ]
        sections["department_readiness"] = rows
        if role is Role.DEPARTMENT_MANAGER:
            credits = {
                row.assignment_id: row.credits
                for row in term_rows(session, WorkloadAllocation, tenant, term)
            }
            metrics["allocated_credits"] = str(
                sum((credits.get(item.id, Decimal(0)) for item in assignments), Decimal(0))
            )
            sections["assignments"] = [
                entry(
                    "assignment",
                    id=item.id,
                    allocated_credits=str(credits[item.id]) if item.id in credits else None,
                )
                for item in assignments
            ]

    def department_work(
        self,
        session: Session,
        tenant: UUID,
        term: UUID,
        selection: Selection,
        departments: list[dict[str, object]],
        metrics: dict[str, object],
        sections: dict[str, object],
    ) -> GovernanceRound | None:
        keys = {
            cast(UUID, row["id"])
            for row in departments
            if selection.department in {None, row["id"]}
        }
        programs = session.scalars(
            select(AcademicProgram)
            .where(
                AcademicProgram.tenant_id == tenant,
                AcademicProgram.archived_at.is_(None),
                AcademicProgram.department_id.in_(keys),
            )
            .order_by(AcademicProgram.name)
        ).all()
        counts = {
            row.program_id: row.desired_count
            for row in term_rows(session, ProgramGroupCount, tenant, term)
        }
        groups = term_rows(session, StudentGroup, tenant, term)
        sections["programs"] = [
            entry(
                "program",
                id=row.id,
                name=row.name,
                desired_count=counts.get(row.id),
                actual_count=sum(group.program_id == row.id for group in groups),
            )
            for row in programs
        ]
        proposals = [
            row
            for row in term_rows(session, CourseMergeProposal, tenant, term)
            if row.department_id in keys
        ]
        selections: dict[tuple[UUID, UUID], DepartmentSelection] = {}
        for row in term_rows(session, DepartmentSelection, tenant, term):
            key = row.round_id, row.department_id
            if row.department_id in keys and (
                key not in selections or selections[key].version < row.version
            ):
                selections[key] = row
        sections["merge_candidates"] = [
            entry("merge", id=row.id, source_id=row.source_id, target_id=row.target_id)
            for row in proposals
        ]
        sections["department_selections"] = [
            entry(
                "selection",
                id=row.id,
                round_id=row.round_id,
                department_id=row.department_id,
                revision_id=row.revision_id,
                version=row.version,
            )
            for row in selections.values()
        ]
        metrics.update(
            programs=len(programs), merge_candidates=len(proposals), selections=len(selections)
        )
        rounds = sorted(
            term_rows(session, GovernanceRound, tenant, term),
            key=lambda item: (item.created_at, item.id),
            reverse=True,
        )
        for round_row in rounds:
            owned = ownership(self.governance._snapshot(session, round_row))
            visible = {key for key, department in owned.items() if department in keys}
            if not visible:
                continue
            comparisons = []
            for option in self.governance._options(session, tenant, term, round_row.id):
                revision = ScheduleService._revision(session, tenant, term, option.revision_id)
                placements = self.governance._option_revision(session, round_row, option)
                evidence = Validation.model_validate(revision.validation)
                comparisons.append(
                    entry(
                        "alternative",
                        id=option.id,
                        revision_id=option.revision_id,
                        rank=option.rank,
                        placed=sum(item.occurrence_id in visible for item in placements),
                        hard_conflicts=sum(
                            bool(visible.intersection(item.occurrence_ids))
                            for item in evidence.hard_violations
                        ),
                        negotiable_conflicts=sum(
                            bool(visible.intersection(item.occurrence_ids))
                            for item in evidence.negotiable_conflicts
                        ),
                    )
                )
            sections["alternatives"] = comparisons
            metrics["alternatives"] = len(comparisons)
            return round_row
        sections["alternatives"] = []
        metrics["alternatives"] = 0
        return None

    def policy_summary(
        self,
        session: Session,
        tenant: UUID,
        term: Semester,
        selection: Selection,
        at: datetime,
        metrics: dict[str, object],
        sections: dict[str, object],
    ) -> None:
        rows = session.scalars(
            select(PolicyVersion).where(
                PolicyVersion.tenant_id == tenant,
                (PolicyVersion.semester_id == term.id) | PolicyVersion.semester_id.is_(None),
            )
        ).all()
        visible = []
        effective = {
            candidate.version.id: candidate.ends_before
            for category in {row.category for row in rows}
            for candidate in self.policies._candidates(session, tenant, category, at.date())
        }
        for row in rows:
            selected = target(session, tenant, scope_of(row), historical=True)
            if selection.permits(selected.scope):
                view = self.policies._view(row, self.policies._history(session, row))
                status = view["status"]
                visible.append(
                    entry(
                        "policy",
                        id=row.id,
                        category=row.category,
                        version=row.version,
                        status=status,
                        effective=row.id in effective,
                        starts_on=row.starts_on,
                        ends_before=effective.get(row.id, row.ends_before),
                    )
                )
        sections["policies"] = visible
        metrics["effective_policies"] = sum(row["effective"] is True for row in visible)
        metrics["outstanding_approvals"] = sum(row["status"] == "submitted" for row in visible)

    def published(
        self,
        session: Session,
        tenant: UUID,
        term: UUID,
        role: Role,
        selection: Selection,
        member: Membership,
        publication: Publication | None,
        result: dict[str, object],
        metrics: dict[str, object],
        sections: dict[str, object],
    ) -> None:
        is_student = role is Role.STUDENT
        is_instructor = role is Role.PROFESSOR
        if publication is None:
            result["status"] = "no_published_schedule"
            metrics.update(published_meetings=0, published_minutes=0)
            if is_student or is_instructor:
                metrics["notifications"] = 0
            return
        subject = (
            member.student_id if is_student else member.professor_id if is_instructor else None
        )
        audience = Audience(selection.projection, subject)
        kind: Kind = "student" if is_student else "instructor" if is_instructor else "faculty"
        revision, _, _, _, visits = self.reports.projection(
            session, tenant, term, publication.revision_id, audience, kind, None
        )
        result.update(
            publication_id=publication.id,
            revision_id=revision.id,
            snapshot_id=revision.snapshot_id,
            source_updated_at=publication.created_at,
        )
        metrics.update(published_meetings=len(visits), published_minutes=sum(map(minutes, visits)))
        if is_student or is_instructor:
            fields = {
                "course",
                "room",
                "section",
                "starts_at",
                "ends_at",
                "campus_timezone",
                "minutes",
            }
            sections["timetable"] = [
                {key: value for key, value in visit.row().items() if key in fields}
                for visit in visits
            ]
            if is_instructor:
                sections["workload"] = [
                    {k: v for k, v in row.items() if k != "instructor_id"}
                    for row in workload(visits, subject)
                ]
            notices = session.scalars(
                select(Notification)
                .where(
                    Notification.tenant_id == tenant,
                    Notification.semester_id == term,
                    Notification.membership_id == member.id,
                    Notification.status == "delivered",
                )
                .order_by(Notification.delivered_at.desc())
            ).all()
            messages = [
                entry(
                    "schedule_updated",
                    delivered_at=row.delivered_at,
                    message_fa="برنامهٔ نیم‌سال به‌روزرسانی شد.",
                )
                for row in notices
                if authorized(session, row, member.account_id)
            ]
            sections["notifications"] = messages
            metrics["notifications"] = len(messages)
        if role is Role.AUDITOR:
            local = {item.placement.occurrence_id for item in visits}
            sections["validation_findings"] = findings(revision, local)

    @staticmethod
    def global_schedule(
        session: Session,
        tenant: UUID,
        term: UUID,
        role: Role,
        publication: Publication | None,
        result: dict[str, object],
        metrics: dict[str, object],
        sections: dict[str, object],
        links: list[str],
    ) -> None:
        revisions = sorted(
            term_rows(session, ScheduleRevision, tenant, term),
            key=lambda row: (row.created_at, row.id),
            reverse=True,
        )
        if role in {Role.SCHEDULING_OPERATOR, Role.AUDITOR, Role.UNIVERSITY_ADMIN}:
            snapshots = sorted(
                term_rows(session, SemesterSnapshot, tenant, term),
                key=lambda row: (row.created_at, row.id),
                reverse=True,
            )
            if snapshots:
                snapshot = snapshots[0]
                result.update(snapshot_id=snapshot.id, source_updated_at=snapshot.created_at)
                sections["snapshot"] = entry("snapshot", id=snapshot.id, digest=snapshot.digest)
            metrics["snapshots"] = len(snapshots)
        if role in {Role.SCHEDULING_OPERATOR, Role.AUDITOR}:
            jobs = sorted(
                term_rows(session, SchedulingJob, tenant, term),
                key=lambda row: (row.created_at, row.id),
                reverse=True,
            )
            sections["jobs"] = [
                entry(
                    "job",
                    id=row.id,
                    state=row.state,
                    snapshot_id=row.snapshot_id,
                    outcome=(row.result or {}).get("outcome"),
                    solver_version=(row.result or {}).get("solver_version"),
                )
                for row in jobs[:20]
            ]
            sections["revisions"] = [revision_entry(row) for row in revisions[:20]]
            if revisions:
                sections["validation_findings"] = findings(revisions[0])
            metrics.update(
                jobs=len(jobs),
                revisions=len(revisions),
                alternatives=len(term_rows(session, SchedulingAlternative, tenant, term)),
            )
            if role is Role.SCHEDULING_OPERATOR:
                links.extend(["global", "editor", "diagnosis"])
        if role in {Role.PRESIDENT, Role.PUBLISHER, Role.AUDITOR, Role.SCHEDULING_OPERATOR}:
            proposals = term_rows(session, PresidentialSubmission, tenant, term)
            decisions = {
                row.submission_id: row
                for row in term_rows(session, PresidentialDecision, tenant, term)
            }
            lookup = {row.id: row for row in revisions}
            ordered = sorted(proposals, key=lambda row: (row.created_at, row.id), reverse=True)
            eligible = [
                row
                for row in ordered
                if role is not Role.PUBLISHER
                or (row.id in decisions and decisions[row.id].action == "approve")
            ]
            if role is Role.PUBLISHER:
                eligible.sort(
                    key=lambda row: (decisions[row.id].created_at, decisions[row.id].id),
                    reverse=True,
                )
                if eligible and publication is None:
                    approved = eligible[0]
                    result.update(
                        revision_id=approved.revision_id,
                        snapshot_id=lookup[approved.revision_id].snapshot_id,
                        source_updated_at=decisions[approved.id].created_at,
                    )
            sections["proposals"] = [
                entry(
                    "proposal",
                    **{
                        k: v
                        for k, v in revision_entry(lookup[row.revision_id]).items()
                        if k != "key"
                    },
                    submission_id=row.id,
                    status=decisions[row.id].action if row.id in decisions else "submitted",
                    decided_at=decisions[row.id].created_at if row.id in decisions else None,
                    reason=(
                        decisions[row.id].reason
                        if role is Role.AUDITOR and row.id in decisions
                        else None
                    ),
                )
                for row in eligible[:20]
                if row.revision_id in lookup
            ]
            metrics["proposals"] = len(eligible)
            if role is Role.PRESIDENT:
                latest = next((row for row in eligible if row.id not in decisions), None)
                if latest is not None:
                    composite = session.get(UniversityComposite, latest.composite_id)
                    if composite is not None:
                        sections["selection_pins"] = composite.selection_pins
                        sections["proposal_coverage"] = composite.coverage
                    sections["validation_findings"] = findings(lookup[latest.revision_id])
                    result.update(
                        revision_id=latest.revision_id,
                        snapshot_id=lookup[latest.revision_id].snapshot_id,
                        source_updated_at=latest.created_at,
                    )
                links.append("president")
            if role is Role.SCHEDULING_OPERATOR:
                metrics["assembly_rounds"] = len(term_rows(session, GovernanceRound, tenant, term))
                metrics["assembled_composites"] = len(
                    term_rows(session, UniversityComposite, tenant, term)
                )
        if role in {Role.PUBLISHER, Role.AUDITOR}:
            publications = sorted(
                term_rows(session, Publication, tenant, term),
                key=lambda row: (row.created_at, row.id),
                reverse=True,
            )
            amendments = term_rows(session, Amendment, tenant, term)
            metrics.update(publications=len(publications), amendments=len(amendments))
            sections["publications"] = [
                entry(
                    "publication",
                    id=row.id,
                    revision_id=row.revision_id,
                    created_at=row.created_at,
                    active=row == publication,
                )
                for row in publications[:20]
            ]
            sections["amendments"] = [
                entry(
                    "amendment",
                    id=row.id,
                    revision_id=row.revision_id,
                    publication_id=row.publication_id,
                    created_at=row.created_at,
                    reason=row.reason,
                    affected=len(row.affected),
                )
                for row in sorted(
                    amendments, key=lambda row: (row.created_at, row.id), reverse=True
                )[:20]
            ]
            if publication:
                selected = next(row for row in revisions if row.id == publication.revision_id)
                result.update(
                    publication_id=publication.id,
                    revision_id=selected.id,
                    snapshot_id=selected.snapshot_id,
                    source_updated_at=publication.created_at,
                )
        if role is Role.PUBLISHER:
            notices = term_rows(session, Notification, tenant, term)
            for state in ("pending", "delivered", "failed", "excluded"):
                metrics[f"notifications_{state}"] = sum(row.status == state for row in notices)
            links.append("publication")
        if role is Role.AUDITOR:
            records = session.scalars(
                select(IdentityAudit)
                .where(IdentityAudit.tenant_id == tenant)
                .order_by(IdentityAudit.created_at.desc())
                .limit(20)
            ).all()
            sections["audit"] = [
                entry("audit_event", action=row.action, created_at=row.created_at)
                for row in records
            ]


def termless_grants(session: Session, tenant: UUID) -> Sequence[RoleGrant]:
    return session.scalars(
        select(RoleGrant)
        .join(Membership, Membership.id == RoleGrant.membership_id)
        .join(Account, Account.id == Membership.account_id)
        .where(
            RoleGrant.tenant_id == tenant,
            RoleGrant.archived_at.is_(None),
            unexpired_grant(),
            RoleGrant.role != Role.UNIVERSITY_ADMIN.value,
            Membership.archived_at.is_(None),
            Account.disabled_at.is_(None),
        )
        .order_by(RoleGrant.role, RoleGrant.id)
    ).all()


def revision_entry(row: ScheduleRevision) -> dict[str, object]:
    validation = Validation.model_validate(row.validation)
    return entry(
        "revision",
        id=row.id,
        snapshot_id=row.snapshot_id,
        created_at=row.created_at,
        hard_valid=validation.valid,
        complete=validation.complete,
        in_budget=validation.within_negotiable_budget,
        placed=len(row.placements),
        hard_conflicts=len(validation.hard_violations),
        negotiable_conflicts=len(validation.negotiable_conflicts),
    )


def findings(row: ScheduleRevision, local: set[UUID] | None = None) -> list[dict[str, object]]:
    validation = Validation.model_validate(row.validation)
    return [
        entry(
            "finding",
            category=category,
            explanation_fa=finding.explanation_fa,
            affected=len(finding.occurrence_ids),
        )
        for category, items in (
            ("hard", validation.hard_violations),
            ("omission", validation.omissions),
            ("negotiable", validation.negotiable_conflicts),
        )
        for finding in items
        if local is None or (finding.occurrence_ids and set(finding.occurrence_ids) <= local)
    ]
