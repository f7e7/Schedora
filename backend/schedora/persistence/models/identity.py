from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from schedora.persistence.database import Base
from schedora.persistence.models.base import RecordedAt, TenantRow, tenant_fk, tenant_key

TENANT_ROLES = (
    "'university_admin','education_manager','faculty_manager','department_manager',"
    "'scheduling_operator','professor','student','auditor'"
)
SCOPE_CHECK = (
    "num_nonnulls(campus_id, faculty_id, department_id) <= 1 AND "
    "(role <> 'faculty_manager' OR faculty_id IS NOT NULL) AND "
    "(role <> 'department_manager' OR department_id IS NOT NULL) AND "
    "(role IN ('faculty_manager','department_manager','scheduling_operator','auditor') OR "
    "num_nonnulls(campus_id, faculty_id, department_id) = 0)"
)


class Account(RecordedAt, Base):
    __tablename__ = "identity_accounts"
    __table_args__ = (
        CheckConstraint("email = lower(email)", name="normalized_email"),
        CheckConstraint("(mfa_secret IS NULL) = (mfa_last_counter IS NULL)", name="mfa_pair"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str | None] = mapped_column(String(400))
    active: Mapped[bool] = mapped_column(default=True, server_default=text("true"))
    platform_admin: Mapped[bool] = mapped_column(server_default=text("false"))
    mfa_secret: Mapped[str | None] = mapped_column(String(256))
    mfa_last_counter: Mapped[int | None] = mapped_column(BigInteger)
    pending_mfa_secret: Mapped[str | None] = mapped_column(String(256))
    pending_mfa_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LoginSession(RecordedAt, Base):
    __tablename__ = "identity_sessions"
    __table_args__ = (Index("ix_identity_sessions_account", "account_id", "expires_at"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        ForeignKey("identity_accounts.id", ondelete="RESTRICT")
    )
    token_digest: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    oidc_pending: Mapped[bool] = mapped_column(server_default=text("false"))


class PasswordRecovery(RecordedAt, Base):
    __tablename__ = "identity_password_recoveries"
    __table_args__ = (Index("ix_identity_recoveries_account", "account_id", "expires_at"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        ForeignKey("identity_accounts.id", ondelete="RESTRICT")
    )
    token_digest: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OIDCIdentity(RecordedAt, Base):
    __tablename__ = "identity_oidc_subjects"
    __table_args__ = (
        UniqueConstraint("issuer", "subject"),
        UniqueConstraint("issuer", "account_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        ForeignKey("identity_accounts.id", ondelete="RESTRICT")
    )
    issuer: Mapped[str] = mapped_column(String(300))
    subject: Mapped[str] = mapped_column(String(255))


class Membership(RecordedAt, TenantRow):
    __tablename__ = "tenant_memberships"
    __table_args__ = (
        tenant_key("account_id"),
        tenant_key("professor_id"),
        tenant_key("student_id"),
        tenant_fk("professors", "professor_id"),
        tenant_fk("students", "student_id"),
        Index("ix_tenant_memberships_account", "account_id", "tenant_id"),
    )

    account_id: Mapped[UUID] = mapped_column(
        ForeignKey("identity_accounts.id", ondelete="RESTRICT")
    )
    professor_id: Mapped[UUID | None]
    student_id: Mapped[UUID | None]
    disabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ScopeFields:
    campus_id: Mapped[UUID | None]
    faculty_id: Mapped[UUID | None]
    department_id: Mapped[UUID | None]
    role: Mapped[str] = mapped_column(String(32))


class RoleGrant(ScopeFields, RecordedAt, TenantRow):
    __tablename__ = "tenant_role_grants"
    __table_args__ = (
        tenant_fk("tenant_memberships", "membership_id"),
        tenant_fk("campuses", "campus_id"),
        tenant_fk("faculties", "faculty_id"),
        tenant_fk("departments", "department_id"),
        CheckConstraint(f"role IN ({TENANT_ROLES})", name="role"),
        CheckConstraint(SCOPE_CHECK, name="scope"),
        Index(
            "ux_tenant_role_grants_active",
            "tenant_id",
            "membership_id",
            "role",
            "campus_id",
            "faculty_id",
            "department_id",
            unique=True,
            postgresql_where=text("revoked_at IS NULL"),
            postgresql_nulls_not_distinct=True,
        ),
    )

    membership_id: Mapped[UUID]
    granted_by: Mapped[UUID] = mapped_column(
        ForeignKey("identity_accounts.id", ondelete="RESTRICT")
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Invitation(ScopeFields, RecordedAt, TenantRow):
    __tablename__ = "tenant_invitations"
    __table_args__ = (
        tenant_fk("campuses", "campus_id"),
        tenant_fk("faculties", "faculty_id"),
        tenant_fk("departments", "department_id"),
        tenant_fk("professors", "professor_id"),
        tenant_fk("students", "student_id"),
        tenant_key("token_digest"),
        CheckConstraint(f"role IN ({TENANT_ROLES})", name="role"),
        CheckConstraint(SCOPE_CHECK, name="scope"),
        CheckConstraint(
            "(role = 'professor') = (professor_id IS NOT NULL) AND "
            "(role = 'student') = (student_id IS NOT NULL)",
            name="personal_link",
        ),
        Index("ix_tenant_invitations_expiry", "tenant_id", "expires_at"),
    )

    email: Mapped[str] = mapped_column(String(320))
    professor_id: Mapped[UUID | None]
    student_id: Mapped[UUID | None]
    granted_by: Mapped[UUID] = mapped_column(
        ForeignKey("identity_accounts.id", ondelete="RESTRICT")
    )
    token_digest: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TenantPrivacy(TenantRow):
    __tablename__ = "tenant_privacy"
    __table_args__ = (
        CheckConstraint("id = tenant_id", name="one_per_tenant"),
        CheckConstraint(
            "file_retention_days BETWEEN 1 AND 3650 AND audit_retention_days BETWEEN 1 AND 3650",
            name="retention",
        ),
    )

    file_retention_days: Mapped[int]
    audit_retention_days: Mapped[int]
    allow_exports: Mapped[bool]


class TenantFile(RecordedAt, TenantRow):
    __tablename__ = "tenant_files"
    __table_args__ = (
        CheckConstraint("size_bytes BETWEEN 1 AND 1048576", name="size"),
        Index("ix_tenant_files_retention", "tenant_id", "created_at"),
    )

    created_by: Mapped[UUID] = mapped_column(
        ForeignKey("identity_accounts.id", ondelete="RESTRICT")
    )
    filename: Mapped[str] = mapped_column(String(180))
    size_bytes: Mapped[int]


class IdentityAudit(RecordedAt, TenantRow):
    __tablename__ = "tenant_identity_audit"
    __table_args__ = (Index("ix_tenant_identity_audit_time", "tenant_id", "created_at"),)

    actor_id: Mapped[UUID] = mapped_column(ForeignKey("identity_accounts.id", ondelete="RESTRICT"))
    action: Mapped[str] = mapped_column(String(60))
    target_id: Mapped[UUID | None]
