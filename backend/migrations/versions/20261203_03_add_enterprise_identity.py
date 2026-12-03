"""add enterprise identity

Revision ID: 20261203_03
Revises: 20261203_02
"""

import sqlalchemy as sa
from alembic import op

revision = "20261203_03"
down_revision = "20261203_02"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "identity_accounts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("password_hash", sa.String(length=400), nullable=True),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("platform_admin", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("mfa_secret", sa.String(length=256), nullable=True),
        sa.Column("mfa_last_counter", sa.BigInteger(), nullable=True),
        sa.Column("pending_mfa_secret", sa.String(length=256), nullable=True),
        sa.Column("pending_mfa_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(mfa_secret IS NULL) = (mfa_last_counter IS NULL)",
            name=op.f("ck_identity_accounts_mfa_pair"),
        ),
        sa.CheckConstraint(
            "email = lower(email)", name=op.f("ck_identity_accounts_normalized_email")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_identity_accounts")),
        sa.UniqueConstraint("email", name=op.f("uq_identity_accounts_email")),
    )
    op.create_table(
        "identity_oidc_subjects",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("issuer", sa.String(length=300), nullable=False),
        sa.Column("subject", sa.String(length=255), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["identity_accounts.id"],
            name=op.f("fk_identity_oidc_subjects_account_id_identity_accounts"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_identity_oidc_subjects")),
        sa.UniqueConstraint(
            "issuer", "account_id", name=op.f("uq_identity_oidc_subjects_issuer_account_id")
        ),
        sa.UniqueConstraint(
            "issuer", "subject", name=op.f("uq_identity_oidc_subjects_issuer_subject")
        ),
    )
    op.create_table(
        "identity_password_recoveries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("token_digest", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["identity_accounts.id"],
            name=op.f("fk_identity_password_recoveries_account_id_identity_accounts"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_identity_password_recoveries")),
        sa.UniqueConstraint(
            "token_digest", name=op.f("uq_identity_password_recoveries_token_digest")
        ),
    )
    op.create_index(
        "ix_identity_recoveries_account",
        "identity_password_recoveries",
        ["account_id", "expires_at"],
        unique=False,
    )
    op.create_table(
        "identity_sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("token_digest", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("oidc_pending", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["identity_accounts.id"],
            name=op.f("fk_identity_sessions_account_id_identity_accounts"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_identity_sessions")),
        sa.UniqueConstraint("token_digest", name=op.f("uq_identity_sessions_token_digest")),
    )
    op.create_index(
        "ix_identity_sessions_account",
        "identity_sessions",
        ["account_id", "expires_at"],
        unique=False,
    )
    op.create_table(
        "tenant_files",
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("filename", sa.String(length=180), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("size_bytes BETWEEN 1 AND 1048576", name=op.f("ck_tenant_files_size")),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["identity_accounts.id"],
            name=op.f("fk_tenant_files_created_by_identity_accounts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_tenant_files_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_tenant_files")),
    )
    op.create_index(
        "ix_tenant_files_retention", "tenant_files", ["tenant_id", "created_at"], unique=False
    )
    op.create_table(
        "tenant_identity_audit",
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.String(length=60), nullable=False),
        sa.Column("target_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["actor_id"],
            ["identity_accounts.id"],
            name=op.f("fk_tenant_identity_audit_actor_id_identity_accounts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_tenant_identity_audit_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_tenant_identity_audit")),
    )
    op.create_index(
        "ix_tenant_identity_audit_time",
        "tenant_identity_audit",
        ["tenant_id", "created_at"],
        unique=False,
    )
    op.create_table(
        "tenant_privacy",
        sa.Column("file_retention_days", sa.Integer(), nullable=False),
        sa.Column("audit_retention_days", sa.Integer(), nullable=False),
        sa.Column("allow_exports", sa.Boolean(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "file_retention_days BETWEEN 1 AND 3650 AND audit_retention_days BETWEEN 1 AND 3650",
            name=op.f("ck_tenant_privacy_retention"),
        ),
        sa.CheckConstraint("id = tenant_id", name=op.f("ck_tenant_privacy_one_per_tenant")),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_tenant_privacy_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_tenant_privacy")),
    )
    op.create_table(
        "tenant_invitations",
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("professor_id", sa.Uuid(), nullable=True),
        sa.Column("student_id", sa.Uuid(), nullable=True),
        sa.Column("granted_by", sa.Uuid(), nullable=False),
        sa.Column("token_digest", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("campus_id", sa.Uuid(), nullable=True),
        sa.Column("faculty_id", sa.Uuid(), nullable=True),
        sa.Column("department_id", sa.Uuid(), nullable=True),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "(role = 'professor') = (professor_id IS NOT NULL) "
            "AND (role = 'student') = (student_id IS NOT NULL)",
            name=op.f("ck_tenant_invitations_personal_link"),
        ),
        sa.CheckConstraint(
            "num_nonnulls(campus_id, faculty_id, department_id) <= 1 "
            "AND (role <> 'faculty_manager' OR faculty_id IS NOT NULL) "
            "AND (role <> 'department_manager' OR department_id IS NOT NULL) "
            "AND (role IN ('faculty_manager','department_manager','scheduling_operator','auditor') "
            "OR num_nonnulls(campus_id, faculty_id, department_id) = 0)",
            name=op.f("ck_tenant_invitations_scope"),
        ),
        sa.CheckConstraint(
            "role IN ('university_admin','education_manager','faculty_manager',"
            "'department_manager','scheduling_operator','professor','student','auditor')",
            name=op.f("ck_tenant_invitations_role"),
        ),
        sa.ForeignKeyConstraint(
            ["granted_by"],
            ["identity_accounts.id"],
            name=op.f("fk_tenant_invitations_granted_by_identity_accounts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "campus_id"],
            ["campuses.tenant_id", "campuses.id"],
            name=op.f("fk_tenant_invitations_tenant_id_campus_id_campuses"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "department_id"],
            ["departments.tenant_id", "departments.id"],
            name=op.f("fk_tenant_invitations_tenant_id_department_id_departments"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "faculty_id"],
            ["faculties.tenant_id", "faculties.id"],
            name=op.f("fk_tenant_invitations_tenant_id_faculty_id_faculties"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "professor_id"],
            ["professors.tenant_id", "professors.id"],
            name=op.f("fk_tenant_invitations_tenant_id_professor_id_professors"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "student_id"],
            ["students.tenant_id", "students.id"],
            name=op.f("fk_tenant_invitations_tenant_id_student_id_students"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_tenant_invitations_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_tenant_invitations")),
        sa.UniqueConstraint(
            "tenant_id", "token_digest", name=op.f("uq_tenant_invitations_tenant_id_token_digest")
        ),
    )
    op.create_index(
        "ix_tenant_invitations_expiry",
        "tenant_invitations",
        ["tenant_id", "expires_at"],
        unique=False,
    )
    op.create_table(
        "tenant_memberships",
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("professor_id", sa.Uuid(), nullable=True),
        sa.Column("student_id", sa.Uuid(), nullable=True),
        sa.Column("disabled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["identity_accounts.id"],
            name=op.f("fk_tenant_memberships_account_id_identity_accounts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "professor_id"],
            ["professors.tenant_id", "professors.id"],
            name=op.f("fk_tenant_memberships_tenant_id_professor_id_professors"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "student_id"],
            ["students.tenant_id", "students.id"],
            name=op.f("fk_tenant_memberships_tenant_id_student_id_students"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_tenant_memberships_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_tenant_memberships")),
        sa.UniqueConstraint(
            "tenant_id", "account_id", name=op.f("uq_tenant_memberships_tenant_id_account_id")
        ),
        sa.UniqueConstraint(
            "tenant_id", "professor_id", name=op.f("uq_tenant_memberships_tenant_id_professor_id")
        ),
        sa.UniqueConstraint(
            "tenant_id", "student_id", name=op.f("uq_tenant_memberships_tenant_id_student_id")
        ),
    )
    op.create_index(
        "ix_tenant_memberships_account",
        "tenant_memberships",
        ["account_id", "tenant_id"],
        unique=False,
    )
    op.create_table(
        "tenant_role_grants",
        sa.Column("membership_id", sa.Uuid(), nullable=False),
        sa.Column("granted_by", sa.Uuid(), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("campus_id", sa.Uuid(), nullable=True),
        sa.Column("faculty_id", sa.Uuid(), nullable=True),
        sa.Column("department_id", sa.Uuid(), nullable=True),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "num_nonnulls(campus_id, faculty_id, department_id) <= 1 "
            "AND (role <> 'faculty_manager' OR faculty_id IS NOT NULL) "
            "AND (role <> 'department_manager' OR department_id IS NOT NULL) "
            "AND (role IN ('faculty_manager','department_manager','scheduling_operator','auditor') "
            "OR num_nonnulls(campus_id, faculty_id, department_id) = 0)",
            name=op.f("ck_tenant_role_grants_scope"),
        ),
        sa.CheckConstraint(
            "role IN ('university_admin','education_manager','faculty_manager',"
            "'department_manager','scheduling_operator','professor','student','auditor')",
            name=op.f("ck_tenant_role_grants_role"),
        ),
        sa.ForeignKeyConstraint(
            ["granted_by"],
            ["identity_accounts.id"],
            name=op.f("fk_tenant_role_grants_granted_by_identity_accounts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "campus_id"],
            ["campuses.tenant_id", "campuses.id"],
            name=op.f("fk_tenant_role_grants_tenant_id_campus_id_campuses"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "department_id"],
            ["departments.tenant_id", "departments.id"],
            name=op.f("fk_tenant_role_grants_tenant_id_department_id_departments"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "faculty_id"],
            ["faculties.tenant_id", "faculties.id"],
            name=op.f("fk_tenant_role_grants_tenant_id_faculty_id_faculties"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "membership_id"],
            ["tenant_memberships.tenant_id", "tenant_memberships.id"],
            name=op.f("fk_tenant_role_grants_tenant_id_membership_id_tenant_memberships"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_tenant_role_grants_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_tenant_role_grants")),
    )
    op.create_index(
        "ux_tenant_role_grants_active",
        "tenant_role_grants",
        ["tenant_id", "membership_id", "role", "campus_id", "faculty_id", "department_id"],
        unique=True,
        postgresql_where=sa.text("revoked_at IS NULL"),
        postgresql_nulls_not_distinct=True,
    )

    tenant = "NULLIF(current_setting('schedora.tenant_id', true), '')::uuid"
    account = "NULLIF(current_setting('schedora.account_id', true), '')::uuid"
    for table in (
        "tenant_memberships",
        "tenant_role_grants",
        "tenant_invitations",
        "tenant_privacy",
        "tenant_files",
        "tenant_identity_audit",
        "background_jobs",
    ):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_scope ON {table} USING (tenant_id = {tenant}) "
            f"WITH CHECK (tenant_id = {tenant})"
        )

    op.execute(
        f"CREATE POLICY own_membership ON tenant_memberships FOR SELECT "
        f"USING ({tenant} IS NULL AND account_id = {account})"
    )
    op.execute(f"""
        CREATE POLICY own_grants ON tenant_role_grants FOR SELECT
        USING ({tenant} IS NULL AND EXISTS (
            SELECT 1 FROM tenant_memberships member
            WHERE member.tenant_id = tenant_role_grants.tenant_id
              AND member.id = tenant_role_grants.membership_id
              AND member.account_id = {account}
        ))
    """)
    op.execute(f"""
        CREATE POLICY worker_dispatch ON background_jobs
        USING (current_user = 'schedora_worker' AND {tenant} IS NULL)
        WITH CHECK (current_user = 'schedora_worker' AND {tenant} IS NULL)
    """)
    op.execute("""
        CREATE TRIGGER protect_identity_audit BEFORE UPDATE OR TRUNCATE ON tenant_identity_audit
        FOR EACH STATEMENT EXECUTE FUNCTION schedora_immutable_history()
    """)


def downgrade() -> None:
    op.execute("DROP POLICY worker_dispatch ON background_jobs")
    op.execute("DROP POLICY tenant_scope ON background_jobs")
    op.execute("ALTER TABLE background_jobs NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE background_jobs DISABLE ROW LEVEL SECURITY")
    op.drop_index(
        "ux_tenant_role_grants_active",
        table_name="tenant_role_grants",
        postgresql_where=sa.text("revoked_at IS NULL"),
        postgresql_nulls_not_distinct=True,
    )
    op.drop_table("tenant_role_grants")
    op.drop_index("ix_tenant_memberships_account", table_name="tenant_memberships")
    op.drop_table("tenant_memberships")
    op.drop_index("ix_tenant_invitations_expiry", table_name="tenant_invitations")
    op.drop_table("tenant_invitations")
    op.drop_table("tenant_privacy")
    op.drop_index("ix_tenant_identity_audit_time", table_name="tenant_identity_audit")
    op.drop_table("tenant_identity_audit")
    op.drop_index("ix_tenant_files_retention", table_name="tenant_files")
    op.drop_table("tenant_files")
    op.drop_index("ix_identity_sessions_account", table_name="identity_sessions")
    op.drop_table("identity_sessions")
    op.drop_index("ix_identity_recoveries_account", table_name="identity_password_recoveries")
    op.drop_table("identity_password_recoveries")
    op.drop_table("identity_oidc_subjects")
    op.drop_table("identity_accounts")
