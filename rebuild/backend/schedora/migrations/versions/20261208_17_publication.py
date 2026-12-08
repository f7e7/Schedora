"""Immutable publication activation, amendments and the in-app outbox."""

from alembic import op

revision = "20261208_17"
down_revision = "20261208_16"
branch_labels = None
depends_on = None

TABLES = ("schedule_publications", "publication_amendments", "publication_notifications")
DECISION_KEY = "uq_presidential_decisions_tenant_id_semester_id_submission_id_id_action"


def roles(publisher: bool) -> None:
    values = (
        "'university_admin', 'education_manager', 'faculty_manager', "
        "'department_manager', 'scheduling_operator', 'professor', 'student', "
        "'auditor', 'president'"
    )
    if publisher:
        values += ", 'publisher'"
    for table in ("identity_grants", "identity_invitations"):
        constraint = op.f(f"ck_{table}_role")
        op.drop_constraint(constraint, table, type_="check")
        op.create_check_constraint(constraint, table, f"role IN ({values})")


def upgrade() -> None:
    roles(True)
    op.create_unique_constraint(
        op.f(DECISION_KEY),
        "presidential_decisions",
        ["tenant_id", "semester_id", "submission_id", "id", "action"],
    )
    op.execute("""
CREATE TABLE schedule_publications (
    id UUID NOT NULL,
    tenant_id UUID NOT NULL,
    semester_id UUID NOT NULL,
    previous_id UUID,
    submission_id UUID NOT NULL,
    revision_id UUID NOT NULL,
    decision_id UUID NOT NULL,
    decision_action VARCHAR(24) NOT NULL,
    actor_id UUID NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    policy_evidence JSONB NOT NULL,
    validation JSONB NOT NULL,
    CONSTRAINT pk_schedule_publications PRIMARY KEY (id),
    CONSTRAINT uq_schedule_publications_tenant_id_semester_id_id
        UNIQUE (tenant_id, semester_id, id),
    CONSTRAINT uq_schedule_publications_tenant_id_semester_id_previous_id
        UNIQUE NULLS NOT DISTINCT (tenant_id, semester_id, previous_id),
    CONSTRAINT uq_schedule_publications_tenant_id_semester_id_revision_id
        UNIQUE (tenant_id, semester_id, revision_id),
    CONSTRAINT fk_schedule_publications_tenant_id_semester_id_previous_089c
        FOREIGN KEY(tenant_id, semester_id, previous_id)
        REFERENCES schedule_publications (tenant_id, semester_id, id)
        ON DELETE RESTRICT,
    CONSTRAINT fk_schedule_publications_tenant_id_semester_id_submissi_f64f
        FOREIGN KEY(tenant_id, semester_id, submission_id, revision_id)
        REFERENCES presidential_submissions (tenant_id, semester_id, id, revision_id)
        ON DELETE RESTRICT,
    CONSTRAINT fk_schedule_publications_tenant_id_semester_id_submissi_cfad
        FOREIGN KEY(tenant_id, semester_id, submission_id, decision_id, decision_action)
        REFERENCES presidential_decisions (tenant_id, semester_id, submission_id, id, action)
        ON DELETE RESTRICT,
    CONSTRAINT ck_schedule_publications_approved CHECK (decision_action = 'approve'),
    CONSTRAINT ck_schedule_publications_not_self CHECK (previous_id IS NULL OR previous_id <> id),
    CONSTRAINT ck_schedule_publications_valid_evidence CHECK (
        (validation->'valid' = 'true'::jsonb
         AND validation->'complete' = 'true'::jsonb
         AND validation->'within_negotiable_budget' = 'true'::jsonb) IS TRUE
    ),
    CONSTRAINT fk_schedule_publications_actor_id_auth_accounts
        FOREIGN KEY(actor_id)
        REFERENCES auth_accounts (id)
        ON DELETE RESTRICT
);
CREATE TABLE publication_amendments (
    id UUID NOT NULL,
    tenant_id UUID NOT NULL,
    semester_id UUID NOT NULL,
    publication_id UUID NOT NULL,
    revision_id UUID NOT NULL,
    actor_id UUID NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    reason VARCHAR(1000) NOT NULL,
    affected JSONB NOT NULL,
    CONSTRAINT pk_publication_amendments PRIMARY KEY (id),
    CONSTRAINT uq_publication_amendments_tenant_id_semester_id_revision_id
        UNIQUE (tenant_id, semester_id, revision_id),
    CONSTRAINT fk_publication_amendments_tenant_id_semester_id_publica_56ce
        FOREIGN KEY(tenant_id, semester_id, publication_id)
        REFERENCES schedule_publications (tenant_id, semester_id, id)
        ON DELETE RESTRICT,
    CONSTRAINT fk_publication_amendments_tenant_id_semester_id_revisio_3a59
        FOREIGN KEY(tenant_id, semester_id, revision_id)
        REFERENCES schedule_revisions (tenant_id, semester_id, id)
        ON DELETE RESTRICT,
    CONSTRAINT fk_publication_amendments_actor_id_auth_accounts
        FOREIGN KEY(actor_id)
        REFERENCES auth_accounts (id)
        ON DELETE RESTRICT
);
CREATE TABLE publication_notifications (
    id UUID NOT NULL,
    tenant_id UUID NOT NULL,
    semester_id UUID NOT NULL,
    publication_id UUID NOT NULL,
    membership_id UUID NOT NULL,
    channel VARCHAR(16) NOT NULL,
    professor_id UUID,
    student_id UUID,
    status VARCHAR(16) NOT NULL,
    attempts INTEGER NOT NULL,
    available_at TIMESTAMP WITH TIME ZONE NOT NULL,
    delivered_at TIMESTAMP WITH TIME ZONE,
    failure VARCHAR(64),
    CONSTRAINT pk_publication_notifications PRIMARY KEY (id),
    CONSTRAINT uq_publication_notifications_tenant_id_publication_id_m_9b83
        UNIQUE (tenant_id, publication_id, membership_id, channel),
    CONSTRAINT fk_publication_notifications_tenant_id_semester_id_publ_fb96
        FOREIGN KEY(tenant_id, semester_id, publication_id)
        REFERENCES schedule_publications (tenant_id, semester_id, id)
        ON DELETE RESTRICT,
    CONSTRAINT fk_publication_notifications_tenant_id_membership_id_id_087d
        FOREIGN KEY(tenant_id, membership_id)
        REFERENCES identity_memberships (tenant_id, id)
        ON DELETE RESTRICT,
    CONSTRAINT ck_publication_notifications_channel CHECK (channel = 'in_app'),
    CONSTRAINT ck_publication_notifications_recipient
        CHECK (num_nonnulls(professor_id, student_id) > 0),
    CONSTRAINT ck_publication_notifications_status
        CHECK (status IN ('pending', 'delivered', 'failed', 'excluded'))
);
CREATE INDEX ix_publication_notifications_dispatch
        ON publication_notifications (tenant_id, status, available_at);
    """)
    predicate = "tenant_id = NULLIF(current_setting('schedora.tenant_id', true), '')::uuid"
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY university_scope ON {table} "
            f"USING ({predicate}) WITH CHECK ({predicate})"
        )
    for table in TABLES[:2]:
        op.execute(
            f"CREATE TRIGGER immutable_publication BEFORE UPDATE OR DELETE OR TRUNCATE "
            f"ON {table} FOR EACH STATEMENT EXECUTE FUNCTION protect_schedule_evidence()"
        )
    op.execute("""
        CREATE FUNCTION check_publication_predecessor() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
        BEGIN
            IF NEW.previous_id IS NOT NULL AND NOT EXISTS (
                SELECT 1 FROM public.schedule_publications
                WHERE tenant_id = NEW.tenant_id AND semester_id = NEW.semester_id
                    AND id = NEW.previous_id
            ) THEN
                RAISE EXCEPTION 'A publication must reference an existing predecessor';
            END IF;
            RETURN NEW;
        END;
        $$;
        CREATE TRIGGER publication_predecessor BEFORE INSERT ON schedule_publications
        FOR EACH ROW EXECUTE FUNCTION check_publication_predecessor();
    """)


def downgrade() -> None:
    for table in reversed(TABLES):
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"""
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM {table}) THEN
                    RAISE EXCEPTION 'Phase 19 publication history cannot be removed';
                END IF;
            END $$;
        """)
        op.drop_table(table)
    op.execute("DROP FUNCTION check_publication_predecessor()")
    op.drop_constraint(op.f(DECISION_KEY), "presidential_decisions", type_="unique")
    roles(False)
