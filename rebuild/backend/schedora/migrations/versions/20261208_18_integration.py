"""Scoped integration accounts and immutable operation receipts."""

from alembic import op

revision = "20261208_18"
down_revision = "20261208_17"
branch_labels = None
depends_on = None

TABLES = ("integration_accounts", "integration_operations")
GRANT_KEY = "uq_identity_grants_tenant_id_id"


def upgrade() -> None:
    op.create_unique_constraint(op.f(GRANT_KEY), "identity_grants", ["tenant_id", "id"])
    op.execute("""
CREATE TABLE integration_accounts (
    id UUID NOT NULL,
    tenant_id UUID NOT NULL,
    owner_grant_id UUID NOT NULL,
    department_id UUID,
    label VARCHAR(120) NOT NULL,
    token_digest VARCHAR(64) NOT NULL,
    catalogs JSONB NOT NULL,
    actions JSONB NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    revoked_at TIMESTAMP WITH TIME ZONE,
    revoked_by UUID,
    CONSTRAINT pk_integration_accounts PRIMARY KEY (id),
    CONSTRAINT uq_integration_accounts_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_integration_accounts_tenant_id_department_id_departments
        FOREIGN KEY(tenant_id, department_id)
        REFERENCES departments (tenant_id, id)
        ON DELETE RESTRICT,
    CONSTRAINT fk_integration_accounts_tenant_id_owner_grant_id_identi_05fc
        FOREIGN KEY(tenant_id, owner_grant_id)
        REFERENCES identity_grants (tenant_id, id)
        ON DELETE RESTRICT,
    CONSTRAINT uq_integration_accounts_token_digest UNIQUE (token_digest),
    CONSTRAINT fk_integration_accounts_revoked_by_auth_accounts
        FOREIGN KEY(revoked_by)
        REFERENCES auth_accounts (id)
        ON DELETE RESTRICT
);
CREATE TABLE integration_operations (
    id UUID NOT NULL,
    tenant_id UUID NOT NULL,
    integration_id UUID NOT NULL,
    request_key VARCHAR(96) NOT NULL,
    request_digest VARCHAR(64) NOT NULL,
    catalog VARCHAR(48) NOT NULL,
    action VARCHAR(16) NOT NULL,
    record_id UUID,
    status INTEGER NOT NULL,
    error_code VARCHAR(64),
    error_field VARCHAR(64),
    response JSONB,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_integration_operations PRIMARY KEY (id),
    CONSTRAINT uq_integration_operations_tenant_id_integration_id_request_key
        UNIQUE (tenant_id, integration_id, request_key),
    CONSTRAINT fk_integration_operations_tenant_id_integration_id_inte_0eab
        FOREIGN KEY(tenant_id, integration_id)
        REFERENCES integration_accounts (tenant_id, id)
        ON DELETE RESTRICT
);
    """)
    predicate = "tenant_id = NULLIF(current_setting('schedora.tenant_id', true), '')::uuid"
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY university_scope ON {table} "
            f"USING ({predicate}) WITH CHECK ({predicate})"
        )
    op.execute("""
        CREATE TRIGGER immutable_integration_receipt BEFORE UPDATE OR DELETE OR TRUNCATE
        ON integration_operations FOR EACH STATEMENT
        EXECUTE FUNCTION protect_schedule_evidence();
    """)


def downgrade() -> None:
    for table in reversed(TABLES):
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"""
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM {table}) THEN
                    RAISE EXCEPTION 'Phase 20 integration history cannot be removed';
                END IF;
            END $$;
        """)
        op.drop_table(table)
    op.drop_constraint(op.f(GRANT_KEY), "identity_grants", type_="unique")
