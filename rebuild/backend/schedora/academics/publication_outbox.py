from collections import Counter
from datetime import datetime, timedelta
from uuid import UUID

from pydantic import JsonValue
from sqlalchemy import Select, and_, literal, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.sql.selectable import Exists

from schedora.academics.policy_contract import PublicationPayload
from schedora.academics.publication_models import Notification, Publication
from schedora.academics.schedule_contract import Snapshot
from schedora.academics.solver_jobs import now
from schedora.identity.access import UNIVERSITY_SCOPE, Access, unexpired_grant
from schedora.identity.auth import IdentityError, Principal
from schedora.identity.models import Account, Membership, RoleGrant
from schedora.identity.policy import Permission, Role
from schedora.metrics import DELIVERY, STORAGE

MAX_ATTEMPTS = 5


def audience(
    snapshot: Snapshot,
    policy: PublicationPayload,
    before: Snapshot | None,
    affected: list[JsonValue] | None,
) -> tuple[set[UUID], set[UUID]]:
    ids = {UUID(str(item["occurrence_id"])) for item in affected or [] if isinstance(item, dict)}
    students: set[UUID] = set()
    professors: set[UUID] = set()
    for data in (snapshot, before):
        if data is None:
            continue
        relevant = {
            entry.component_id for entry in data.obligations if affected is None or entry.id in ids
        }
        for component in data.components:
            if component.id not in relevant:
                continue
            if policy.notify_affected_students:
                students.update(component.students)
            if policy.notify_affected_instructors:
                professors.update(instructor.id for instructor in component.instructors)
    return students, professors


def role_present(tenant: UUID, role: Role) -> Exists:
    return (
        select(RoleGrant.id)
        .where(
            RoleGrant.tenant_id == tenant,
            RoleGrant.membership_id == Membership.id,
            RoleGrant.role == role.value,
            RoleGrant.archived_at.is_(None),
            unexpired_grant(),
            RoleGrant.campus_id.is_(None),
            RoleGrant.faculty_id.is_(None),
            RoleGrant.department_id.is_(None),
        )
        .exists()
    )


def recipients(tenant: UUID) -> Select[Membership]:
    return (
        select(Membership)
        .join(Account, Account.id == Membership.account_id)
        .where(
            Membership.tenant_id == tenant,
            Membership.archived_at.is_(None),
            Account.disabled_at.is_(None),
        )
    )


def enqueue(
    session: Session, publication: Publication, targets: tuple[set[UUID], set[UUID]]
) -> None:
    students, professors = targets
    tenant = publication.tenant_id
    professor = and_(Membership.professor_id.in_(professors), role_present(tenant, Role.PROFESSOR))
    student = and_(Membership.student_id.in_(students), role_present(tenant, Role.STUDENT))
    for member, is_professor, is_student in session.execute(
        recipients(tenant).add_columns(professor, student).where(or_(professor, student))
    ):
        session.add(
            Notification(
                tenant_id=tenant,
                semester_id=publication.semester_id,
                publication_id=publication.id,
                membership_id=member.id,
                channel="in_app",
                status="pending",
                attempts=0,
                available_at=publication.created_at,
                professor_id=member.professor_id if is_professor else None,
                student_id=member.student_id if is_student else None,
            )
        )


def authorized(session: Session, row: Notification, actor: UUID | None = None) -> bool:
    tenant = row.tenant_id
    query = recipients(tenant).where(
        Membership.id == row.membership_id,
        or_(
            and_(
                literal(row.professor_id is not None),
                Membership.professor_id == row.professor_id,
                role_present(tenant, Role.PROFESSOR),
            ),
            and_(
                literal(row.student_id is not None),
                Membership.student_id == row.student_id,
                role_present(tenant, Role.STUDENT),
            ),
        ),
    )
    if actor is not None:
        query = query.where(Membership.account_id == actor)
    return session.scalar(query) is not None


def deliver(session: Session, row: Notification, at: datetime) -> None:
    """Make the unique outbox row visible in the recipient's in-app inbox."""
    row.status = "delivered"
    row.delivered_at = at
    row.failure = None
    session.flush()


def dispatch(access: Access, tenant: UUID) -> int:
    with access.db.tenant_transaction(tenant) as session:
        at = now(session)
        rows = list(
            session.scalars(
                select(Notification)
                .where(
                    Notification.tenant_id == tenant,
                    Notification.status == "pending",
                    Notification.available_at <= at,
                )
                .order_by(Notification.available_at, Notification.id)
                .limit(50)
                .with_for_update(skip_locked=True)
            )
        )
        for row in rows:
            row.attempts += 1
            if not authorized(session, row):
                row.status = "excluded"
                row.failure = "recipient_no_longer_authorized"
                continue
            try:
                with session.begin_nested():
                    deliver(session, row, at)
            except SQLAlchemyError:
                STORAGE.labels("notification_database").inc()
                row.failure = "delivery_storage_failure"
                row.available_at = at + timedelta(seconds=2**row.attempts)
                if row.attempts >= MAX_ATTEMPTS:
                    row.status = "failed"
        outcomes = Counter(row.status for row in rows)
    for status, total in outcomes.items():
        DELIVERY.labels(status).inc(total)
    return sum(outcomes.values())


def inbox(
    access: Access, principal: Principal, tenant: UUID, term: UUID
) -> list[dict[str, object]]:
    access._mode(tenant)
    with access.db.tenant_transaction(tenant) as session:
        rows = session.scalars(
            select(Notification)
            .join(Membership, Membership.id == Notification.membership_id)
            .where(
                Notification.tenant_id == tenant,
                Notification.semester_id == term,
                Notification.status == "delivered",
                Membership.account_id == principal.account_id,
            )
            .order_by(Notification.delivered_at.desc(), Notification.id.desc())
            .limit(100)
        )
        return [
            {
                "id": row.id,
                "delivered_at": row.delivered_at,
                "message_fa": "برنامهٔ نیم‌سال به‌روزرسانی شد.",
            }
            for row in rows
            if authorized(session, row, principal.account_id)
        ]


def delivery_status(
    access: Access,
    principal: Principal,
    tenant: UUID,
    term: UUID,
) -> dict[str, int]:
    access._mode(tenant)
    with access.db.tenant_transaction(tenant) as session:
        if not access._allowed(
            session, tenant, principal.account_id, Permission.PUBLISH, UNIVERSITY_SCOPE
        ):
            raise IdentityError(404, "not_found")
        return dict(
            Counter(
                session.scalars(
                    select(Notification.status).where(
                        Notification.tenant_id == tenant,
                        Notification.semester_id == term,
                    )
                )
            )
        )
