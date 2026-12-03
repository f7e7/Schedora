from dataclasses import dataclass
from datetime import datetime, timedelta
from io import BytesIO
from uuid import UUID, uuid4

import structlog
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session, aliased
from sqlalchemy.sql.elements import ColumnElement

from schedora.application.identity import IdentityError, Principal, now_utc
from schedora.application.jobs import JobAddress, JobKind, TenantContext
from schedora.application.storage import ObjectKey, ObjectStorage
from schedora.application.tenant_access import TenantAccess, audit
from schedora.domains.identity.access import ROLE_PERMISSIONS, Access, Permission, Role, Scope
from schedora.persistence.database import Database
from schedora.persistence.jobs import JobRow, JobStore
from schedora.persistence.models.academic import Course, Department, GroupMember, SubgroupMember
from schedora.persistence.models.evidence import PublicationRecord, ValidationReport
from schedora.persistence.models.identity import IdentityAudit, TenantFile
from schedora.persistence.models.scheduling import (
    AssignmentInstructor,
    ScheduleAssignment,
    ScheduleVersion,
)
from schedora.persistence.models.teaching import (
    Component,
    ComponentAudience,
    Offering,
    Section,
    SectionEnrollment,
)

MAX_FILE_BYTES = 1024 * 1024
logger = structlog.get_logger(__name__)


@dataclass(frozen=True)
class PlacementView:
    id: UUID
    occurrence_id: UUID
    starts_at: datetime
    ends_at: datetime
    space_id: UUID | None


@dataclass(frozen=True)
class ScheduleView:
    id: UUID
    semester_id: UUID
    revision: int
    assignments: list[PlacementView]


class TenantResources:
    def __init__(self, database: Database, access: TenantAccess, storage: ObjectStorage) -> None:
        self.db = database
        self.tenants = access
        self.storage = storage
        self.jobs = JobStore(database)

    def course(self, principal: Principal, tenant_id: UUID, course_id: UUID) -> Course:
        with self.db.tenant_transaction(tenant_id) as session:
            access = self.tenants.access(session, principal, tenant_id)
            pair = session.execute(
                select(Course, Department)
                .join(
                    Department,
                    and_(
                        Department.tenant_id == Course.tenant_id,
                        Department.id == Course.department_id,
                    ),
                )
                .where(
                    Course.tenant_id == tenant_id,
                    Course.id == course_id,
                    Course.archived_at.is_(None),
                )
            ).one_or_none()
            if pair is None:
                raise IdentityError(404, "not_found")
            course, dept = pair
            if not access.allows(
                Permission.COURSE_READ, Scope(faculty_id=dept.faculty_id, department_id=dept.id)
            ):
                raise IdentityError(404, "not_found")
            return course

    def schedule(
        self,
        principal: Principal,
        tenant_id: UUID,
        version_id: UUID,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> ScheduleView:
        with self.db.tenant_transaction(tenant_id) as session:
            access = self.tenants.access(session, principal, tenant_id)
            version = session.get(ScheduleVersion, (tenant_id, version_id))
            if version is None or version.archived_at is not None:
                raise IdentityError(404, "not_found")
            statement = (
                select(ScheduleAssignment)
                .join(
                    Component,
                    and_(
                        Component.tenant_id == ScheduleAssignment.tenant_id,
                        Component.semester_id == ScheduleAssignment.semester_id,
                        Component.id == ScheduleAssignment.component_id,
                    ),
                )
                .join(
                    Section,
                    and_(
                        Section.tenant_id == Component.tenant_id,
                        Section.semester_id == Component.semester_id,
                        Section.id == Component.section_id,
                    ),
                )
                .join(
                    Offering,
                    and_(
                        Offering.tenant_id == Section.tenant_id,
                        Offering.semester_id == Section.semester_id,
                        Offering.id == Section.offering_id,
                    ),
                )
                .join(
                    Department,
                    and_(
                        Department.tenant_id == Offering.tenant_id,
                        Department.id == Offering.department_id,
                    ),
                )
                .where(
                    ScheduleAssignment.tenant_id == tenant_id,
                    ScheduleAssignment.schedule_version_id == version_id,
                    ScheduleAssignment.archived_at.is_(None),
                )
            )
            if not access.allows(Permission.SCHEDULE_READ):
                selectors = self._placement_scope(session, access, version_id)
                if not selectors:
                    raise IdentityError(404, "not_found")
                statement = statement.where(or_(*selectors))
                if (
                    session.scalar(statement.with_only_columns(ScheduleAssignment.id).limit(1))
                    is None
                ):
                    raise IdentityError(404, "not_found")
            placements = session.scalars(
                statement.order_by(ScheduleAssignment.id).offset(offset).limit(limit)
            ).all()
            return ScheduleView(
                version.id,
                version.semester_id,
                version.revision,
                [
                    PlacementView(
                        row.id, row.occurrence_id, row.starts_at, row.ends_at, row.space_id
                    )
                    for row in placements
                ],
            )

    def get_report(
        self,
        principal: Principal,
        tenant_id: UUID,
        report_id: UUID,
        *,
        export: bool = False,
    ) -> ValidationReport:
        with self.db.tenant_transaction(tenant_id) as session:
            access = self.tenants.access(session, principal, tenant_id)
            self.tenants.require(access, Permission.REPORT_READ)
            if export:
                self.tenants.require(access, Permission.EXPORT)
                if not self.tenants.privacy(session, tenant_id).allow_exports:
                    raise IdentityError(403, "exports_disabled")
            report = session.get(ValidationReport, (tenant_id, report_id))
            if report is None:
                raise IdentityError(404, "not_found")
            if export:
                audit(session, tenant_id, principal.account_id, "report.exported", report.id)
            return report

    def probe(self, principal: Principal, tenant_id: UUID, key: str) -> UUID:
        with self.db.tenant_transaction(tenant_id) as session:
            access = self.tenants.access(session, principal, tenant_id)
            self.tenants.require(access, Permission.JOB_SUBMIT)
            address = self.jobs.submit(
                TenantContext(tenant_id, principal.account_id),
                JobKind.HEALTH_PROBE,
                key,
                transaction=session,
            )
            audit(session, tenant_id, principal.account_id, "job.submitted", address.job_id)
            return address.job_id

    def get_job(self, principal: Principal, tenant_id: UUID, job_id: UUID) -> JobRow:
        with self.db.tenant_transaction(tenant_id) as session:
            access = self.tenants.access(session, principal, tenant_id)
            stmt = select(JobRow).where(JobRow.tenant_id == tenant_id, JobRow.id == job_id)
            if not access.has(Permission.JOB_READ):
                raise IdentityError(404, "not_found")
            if not access.allows(Permission.JOB_READ):
                stmt = stmt.where(JobRow.actor_id == principal.account_id)
            job = session.scalar(stmt)
            if job is None:
                raise IdentityError(404, "not_found")
            return job

    def cancel_job(self, principal: Principal, tenant_id: UUID, job_id: UUID) -> None:
        with self.db.tenant_transaction(tenant_id) as session:
            access = self.tenants.access(session, principal, tenant_id)
            self.tenants.require(access, Permission.JOB_SUBMIT)
            job = session.scalar(
                select(JobRow).where(JobRow.tenant_id == tenant_id, JobRow.id == job_id)
            )
            if job is None or job.actor_id != principal.account_id:
                raise IdentityError(404, "not_found")
            if not self.jobs.cancel(JobAddress(tenant_id, job_id), transaction=session):
                raise IdentityError(409, "job_not_cancellable")
            audit(session, tenant_id, principal.account_id, "job.cancelled", job_id)

    def authorize_upload(self, principal: Principal, tenant_id: UUID) -> None:
        with self.db.tenant_transaction(tenant_id) as session:
            self.tenants.require(
                self.tenants.access(session, principal, tenant_id), Permission.FILE_WRITE
            )

    def put_file(self, principal: Principal, tenant_id: UUID, filename: str, data: bytes) -> UUID:
        if not 0 < len(data) <= MAX_FILE_BYTES:
            raise IdentityError(413, "file_size")
        key = ObjectKey(tenant_id, uuid4())
        put_attempted = False
        try:
            with self.db.tenant_transaction(tenant_id) as session:
                access = self.tenants.access(session, principal, tenant_id)
                self.tenants.require(access, Permission.FILE_WRITE)
                session.add(
                    TenantFile(
                        tenant_id=tenant_id,
                        id=key.object_id,
                        filename=filename,
                        size_bytes=len(data),
                        created_by=principal.account_id,
                    )
                )
                session.flush()
                put_attempted = True
                self.storage.put(key, BytesIO(data))
                audit(session, tenant_id, principal.account_id, "file.created", key.object_id)
        except Exception:
            if put_attempted:
                self._cleanup_object(key)
            raise
        return key.object_id

    def read_file(self, principal: Principal, tenant_id: UUID, file_id: UUID) -> tuple[str, bytes]:
        with self.db.tenant_transaction(tenant_id) as session:
            access = self.tenants.access(session, principal, tenant_id)
            self.tenants.require(access, Permission.FILE_READ)
            privacy = self.tenants.privacy(session, tenant_id)
            file = session.get(TenantFile, (tenant_id, file_id))
            if file is None or file.created_at <= now_utc() - timedelta(
                days=privacy.file_retention_days
            ):
                raise IdentityError(404, "not_found")
            destination = BytesIO()
            try:
                self.storage.read(ObjectKey(tenant_id, file_id), destination)
            except FileNotFoundError:
                raise IdentityError(404, "not_found") from None
            audit(session, tenant_id, principal.account_id, "file.downloaded", file_id)
            return file.filename, destination.getvalue()

    def audit_history(self, principal: Principal, tenant_id: UUID) -> list[IdentityAudit]:
        with self.db.tenant_transaction(tenant_id) as session:
            self.tenants.require(
                self.tenants.access(session, principal, tenant_id), Permission.AUDIT
            )
            cutoff = now_utc() - timedelta(
                days=self.tenants.privacy(session, tenant_id).audit_retention_days
            )
            return list(
                session.scalars(
                    select(IdentityAudit)
                    .where(
                        IdentityAudit.tenant_id == tenant_id,
                        IdentityAudit.created_at > cutoff,
                    )
                    .order_by(IdentityAudit.created_at.desc(), IdentityAudit.id)
                    .limit(100)
                )
            )

    def _cleanup_object(self, key: ObjectKey) -> None:
        try:
            self.storage.delete(key)
        except Exception as error:
            logger.error("file.rollback_cleanup_failed", error_type=type(error).__name__)

    @staticmethod
    def _placement_scope(
        session: Session,
        access: Access,
        version_id: UUID,
    ) -> list[ColumnElement[bool]]:
        selectors: list[ColumnElement[bool]] = []
        for grant in access.grants:
            if Permission.SCHEDULE_READ in ROLE_PERMISSIONS[grant.role]:
                if grant.scope.campus_id is not None:
                    selectors.append(Section.campus_id == grant.scope.campus_id)
                if grant.scope.faculty_id is not None:
                    selectors.append(Department.faculty_id == grant.scope.faculty_id)
                if grant.scope.department_id is not None:
                    selectors.append(Department.id == grant.scope.department_id)
        if access.has(Permission.PERSONAL_SCHEDULE) and TenantResources._published(
            session,
            access.tenant_id,
            version_id,
        ):
            if access.has_role(Role.PROFESSOR) and access.professor_id is not None:
                selectors.append(
                    select(AssignmentInstructor.id)
                    .where(
                        AssignmentInstructor.tenant_id == access.tenant_id,
                        AssignmentInstructor.assignment_id == ScheduleAssignment.id,
                        AssignmentInstructor.professor_id == access.professor_id,
                        AssignmentInstructor.archived_at.is_(None),
                    )
                    .exists()
                )
            if access.has_role(Role.STUDENT) and access.student_id is not None:
                selectors.append(
                    TenantResources._student_placement(access.tenant_id, access.student_id)
                )
        return selectors

    @staticmethod
    def _published(session: Session, tenant_id: UUID, version_id: UUID) -> bool:
        successor = aliased(PublicationRecord)
        return (
            session.scalar(
                select(PublicationRecord.id).where(
                    PublicationRecord.tenant_id == tenant_id,
                    PublicationRecord.schedule_version_id == version_id,
                    ~select(successor.id)
                    .where(
                        successor.tenant_id == tenant_id,
                        successor.supersedes_id == PublicationRecord.id,
                    )
                    .exists(),
                )
            )
            is not None
        )

    @staticmethod
    def _student_placement(tenant_id: UUID, student_id: UUID) -> ColumnElement[bool]:
        enrolled = (
            select(SectionEnrollment.id)
            .where(
                SectionEnrollment.tenant_id == tenant_id,
                SectionEnrollment.section_id == Section.id,
                SectionEnrollment.student_id == student_id,
                SectionEnrollment.status == "enrolled",
                SectionEnrollment.archived_at.is_(None),
            )
            .exists()
        )
        audiences = select(ComponentAudience.id).where(
            ComponentAudience.tenant_id == tenant_id,
            ComponentAudience.component_id == Component.id,
            ComponentAudience.archived_at.is_(None),
        )
        matches_group = (
            select(GroupMember.id)
            .where(
                GroupMember.tenant_id == tenant_id,
                GroupMember.group_id == ComponentAudience.group_id,
                GroupMember.student_id == student_id,
                GroupMember.archived_at.is_(None),
            )
            .exists()
        )
        matches_subgroup = (
            select(SubgroupMember.id)
            .where(
                SubgroupMember.tenant_id == tenant_id,
                SubgroupMember.subgroup_id == ComponentAudience.subgroup_id,
                SubgroupMember.student_id == student_id,
                SubgroupMember.archived_at.is_(None),
            )
            .exists()
        )
        matches_audience = audiences.where(
            matches_group,
            or_(
                ComponentAudience.subgroup_id.is_(None),
                matches_subgroup,
            ),
        ).exists()
        return and_(enrolled, or_(~audiences.exists(), matches_audience))
