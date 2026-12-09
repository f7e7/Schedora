from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    LargeBinary,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from schedora.academics.base import TenantRecord, tenant_key, tenant_link
from schedora.database import Base
from schedora.identity.policy import Role


class Account(Base):
    __tablename__ = "auth_accounts"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(512))
    platform_admin: Mapped[bool] = mapped_column(Boolean, server_default="false")
    disabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    mfa_secret: Mapped[bytes | None] = mapped_column(LargeBinary)
    mfa_pending: Mapped[bytes | None] = mapped_column(LargeBinary)
    mfa_pending_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    mfa_step: Mapped[int | None]


class LoginSession(Base):
    __tablename__ = "auth_sessions"
    __table_args__ = (Index("ix_auth_sessions_account", "account_id"),)

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    account_id: Mapped[UUID] = mapped_column(ForeignKey("auth_accounts.id", ondelete="RESTRICT"))
    csrf_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    idle_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PasswordRecovery(Base):
    __tablename__ = "auth_password_recoveries"
    __table_args__ = (Index("ix_auth_password_recoveries_account", "account_id"),)

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    account_id: Mapped[UUID] = mapped_column(ForeignKey("auth_accounts.id", ondelete="RESTRICT"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuthLimit(Base):
    __tablename__ = "auth_rate_limits"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    window: Mapped[int] = mapped_column(primary_key=True)
    attempts: Mapped[int]


class Membership(TenantRecord):
    __tablename__ = "identity_memberships"
    __table_args__ = (
        tenant_key("id"),
        tenant_key("account_id"),
        tenant_key("professor_id"),
        tenant_key("student_id"),
        tenant_link("professors", "professor_id"),
        tenant_link("students", "student_id"),
        Index("ix_identity_memberships_account", "account_id", "tenant_id"),
    )

    account_id: Mapped[UUID] = mapped_column(ForeignKey("auth_accounts.id", ondelete="RESTRICT"))
    professor_id: Mapped[UUID | None]
    student_id: Mapped[UUID | None]


ROLE_VALUES = ", ".join(f"'{role.value}'" for role in Role if role is not Role.PLATFORM_ADMIN)
SCOPE_CHECK = """
    CASE
        WHEN role = 'faculty_manager' THEN faculty_id IS NOT NULL
            AND num_nonnulls(campus_id, faculty_id, department_id) = 1
        WHEN role = 'department_manager' THEN department_id IS NOT NULL
            AND num_nonnulls(campus_id, faculty_id, department_id) = 1
        WHEN role IN ('scheduling_operator', 'auditor')
            THEN num_nonnulls(campus_id, faculty_id, department_id) <= 1
        ELSE num_nonnulls(campus_id, faculty_id, department_id) = 0
    END
"""


class RoleGrant(TenantRecord):
    __tablename__ = "identity_grants"
    __table_args__ = (
        tenant_key("id"),
        tenant_link("identity_memberships", "membership_id"),
        tenant_link("campuses", "campus_id"),
        tenant_link("faculties", "faculty_id"),
        tenant_link("departments", "department_id"),
        tenant_key(
            "membership_id",
            "role",
            "campus_id",
            "faculty_id",
            "department_id",
            nulls_not_distinct=True,
        ),
        CheckConstraint(f"role IN ({ROLE_VALUES})", name="role"),
        CheckConstraint(SCOPE_CHECK, name="scope"),
    )

    membership_id: Mapped[UUID]
    role: Mapped[str] = mapped_column(String(32))
    campus_id: Mapped[UUID | None]
    faculty_id: Mapped[UUID | None]
    department_id: Mapped[UUID | None]
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Invitation(TenantRecord):
    __tablename__ = "identity_invitations"
    __table_args__ = (
        UniqueConstraint("token_hash"),
        tenant_link("campuses", "campus_id"),
        tenant_link("faculties", "faculty_id"),
        tenant_link("departments", "department_id"),
        tenant_link("professors", "professor_id"),
        tenant_link("students", "student_id"),
        CheckConstraint(f"role IN ({ROLE_VALUES})", name="role"),
        CheckConstraint(SCOPE_CHECK, name="scope"),
    )

    inviter_id: Mapped[UUID] = mapped_column(ForeignKey("auth_accounts.id", ondelete="RESTRICT"))
    token_hash: Mapped[str] = mapped_column(String(64))
    email: Mapped[str] = mapped_column(String(254))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    grant_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    role: Mapped[str] = mapped_column(String(32))
    campus_id: Mapped[UUID | None]
    faculty_id: Mapped[UUID | None]
    department_id: Mapped[UUID | None]
    professor_id: Mapped[UUID | None]
    student_id: Mapped[UUID | None]


class IdentityAudit(TenantRecord):
    __tablename__ = "identity_audit"
    __table_args__ = (Index("ix_identity_audit_tenant_created", "tenant_id", "created_at"),)

    account_id: Mapped[UUID] = mapped_column(ForeignKey("auth_accounts.id", ondelete="RESTRICT"))
    action: Mapped[str] = mapped_column(String(40))
    subject_id: Mapped[UUID]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
