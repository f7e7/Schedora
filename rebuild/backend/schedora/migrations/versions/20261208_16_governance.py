"""Department selections, global composites and immutable presidential review."""

from alembic import op

revision = "20261208_16"
down_revision = "20261208_15"
branch_labels = None
depends_on = None

TABLES = (
    "governance_rounds",
    "department_selections",
    "university_composites",
    "presidential_submissions",
    "presidential_decisions",
)
ROLE_TABLES = ("identity_grants", "identity_invitations")
BASE_ROLES = (
    "'university_admin', 'education_manager', 'faculty_manager', "
    "'department_manager', 'scheduling_operator', 'professor', 'student', 'auditor'"
)
ALTERNATIVE_KEY = "uq_scheduling_alternatives_tenant_id_semester_id_job_id_id_revision_id"


def _roles(include_president: bool) -> None:
    values = BASE_ROLES + (", 'president'" if include_president else "")
    for table in ROLE_TABLES:
        op.drop_constraint(op.f(f"ck_{table}_role"), table, type_="check")
        op.create_check_constraint(op.f(f"ck_{table}_role"), table, f"role IN ({values})")


def upgrade() -> None:
    _roles(True)
    op.create_unique_constraint(
        op.f(ALTERNATIVE_KEY),
        "scheduling_alternatives",
        ["tenant_id", "semester_id", "job_id", "id", "revision_id"],
    )
    op.execute("""

CREATE TABLE governance_rounds (
    id UUID NOT NULL,
    tenant_id UUID NOT NULL,
    semester_id UUID NOT NULL,
    snapshot_id UUID NOT NULL,
    actor_id UUID NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_governance_rounds PRIMARY KEY (id),
    CONSTRAINT uq_governance_rounds_tenant_id_semester_id_id
       UNIQUE (tenant_id, semester_id, id),
    CONSTRAINT fk_governance_rounds_tenant_id_semester_id_id_scheduling_jobs
       FOREIGN KEY(tenant_id, semester_id, id)
       REFERENCES scheduling_jobs (tenant_id, semester_id, id)
       ON DELETE RESTRICT,
    CONSTRAINT fk_governance_rounds_tenant_id_semester_id_snapshot_id__d8e2
       FOREIGN KEY(tenant_id, semester_id, snapshot_id)
       REFERENCES semester_snapshots (tenant_id, semester_id, id)
       ON DELETE RESTRICT,
    CONSTRAINT fk_governance_rounds_tenant_id_universities
       FOREIGN KEY(tenant_id)
       REFERENCES universities (id)
       ON DELETE RESTRICT,
    CONSTRAINT fk_governance_rounds_actor_id_auth_accounts
       FOREIGN KEY(actor_id)
       REFERENCES auth_accounts (id)
       ON DELETE RESTRICT
)

;
CREATE TABLE department_selections (
    id UUID NOT NULL,
    tenant_id UUID NOT NULL,
    semester_id UUID NOT NULL,
    round_id UUID NOT NULL,
    department_id UUID NOT NULL,
    version INTEGER NOT NULL,
    alternative_id UUID NOT NULL,
    revision_id UUID NOT NULL,
    actor_id UUID NOT NULL,
    reason VARCHAR(1000) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_department_selections PRIMARY KEY (id),
    CONSTRAINT uq_department_selections_tenant_id_semester_id_round_id_f18e
       UNIQUE (tenant_id, semester_id, round_id, department_id, version),
    CONSTRAINT fk_department_selections_tenant_id_semester_id_round_id_682c
       FOREIGN KEY(tenant_id, semester_id, round_id)
       REFERENCES governance_rounds (tenant_id, semester_id, id)
       ON DELETE RESTRICT,
    CONSTRAINT fk_department_selections_tenant_id_department_id_departments
       FOREIGN KEY(tenant_id, department_id)
       REFERENCES departments (tenant_id, id)
       ON DELETE RESTRICT,
    CONSTRAINT fk_department_selections_tenant_id_semester_id_round_id_927c
       FOREIGN KEY(tenant_id, semester_id, round_id, alternative_id, revision_id)
       REFERENCES scheduling_alternatives (tenant_id, semester_id, job_id, id, revision_id)
       ON DELETE RESTRICT,
    CONSTRAINT ck_department_selections_version
       CHECK (version > 0),
    CONSTRAINT fk_department_selections_tenant_id_universities
       FOREIGN KEY(tenant_id)
       REFERENCES universities (id)
       ON DELETE RESTRICT,
    CONSTRAINT fk_department_selections_actor_id_auth_accounts
       FOREIGN KEY(actor_id)
       REFERENCES auth_accounts (id)
       ON DELETE RESTRICT
)

;
CREATE TABLE university_composites (
    id UUID NOT NULL,
    tenant_id UUID NOT NULL,
    semester_id UUID NOT NULL,
    round_id UUID NOT NULL,
    revision_id UUID,
    actor_id UUID NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    selection_pins JSONB NOT NULL,
    placements JSONB NOT NULL,
    validation JSONB NOT NULL,
    coverage JSONB NOT NULL,
    CONSTRAINT pk_university_composites PRIMARY KEY (id),
    CONSTRAINT uq_university_composites_tenant_id_semester_id_round_id_d2dd
       UNIQUE (tenant_id, semester_id, round_id, id, revision_id),
    CONSTRAINT ck_university_composites_valid_revision
       CHECK (revision_id IS NULL OR (validation->'valid' = 'true'::jsonb
        AND validation->'complete' = 'true'::jsonb
        AND validation->'within_negotiable_budget' = 'true'::jsonb
        AND coverage->'missing_departments' = '[]'::jsonb
        AND coverage->'missing_occurrences' = '[]'::jsonb
        AND coverage->'duplicate_occurrences' = '[]'::jsonb) IS TRUE),
    CONSTRAINT fk_university_composites_tenant_id_semester_id_round_id_2925
       FOREIGN KEY(tenant_id, semester_id, round_id)
       REFERENCES governance_rounds (tenant_id, semester_id, id)
       ON DELETE RESTRICT,
    CONSTRAINT fk_university_composites_tenant_id_semester_id_revision_b556
       FOREIGN KEY(tenant_id, semester_id, revision_id)
       REFERENCES schedule_revisions (tenant_id, semester_id, id)
       ON DELETE RESTRICT,
    CONSTRAINT fk_university_composites_tenant_id_universities
       FOREIGN KEY(tenant_id)
       REFERENCES universities (id)
       ON DELETE RESTRICT,
    CONSTRAINT fk_university_composites_actor_id_auth_accounts
       FOREIGN KEY(actor_id)
       REFERENCES auth_accounts (id)
       ON DELETE RESTRICT
)

;
CREATE TABLE presidential_submissions (
    id UUID NOT NULL,
    tenant_id UUID NOT NULL,
    semester_id UUID NOT NULL,
    round_id UUID NOT NULL,
    composite_id UUID NOT NULL,
    revision_id UUID NOT NULL,
    actor_id UUID NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_presidential_submissions PRIMARY KEY (id),
    CONSTRAINT uq_presidential_submissions_tenant_id_semester_id_id_re_25d7
       UNIQUE (tenant_id, semester_id, id, revision_id),
    CONSTRAINT uq_presidential_submissions_tenant_id_semester_id_composite_id
       UNIQUE (tenant_id, semester_id, composite_id),
    CONSTRAINT fk_presidential_submissions_tenant_id_semester_id_round_d944
       FOREIGN KEY(tenant_id, semester_id, round_id, composite_id, revision_id)
       REFERENCES university_composites (tenant_id, semester_id, round_id, id, revision_id)
       ON DELETE RESTRICT,
    CONSTRAINT fk_presidential_submissions_tenant_id_semester_id_round_8a97
       FOREIGN KEY(tenant_id, semester_id, round_id)
       REFERENCES governance_rounds (tenant_id, semester_id, id)
       ON DELETE RESTRICT,
    CONSTRAINT fk_presidential_submissions_tenant_id_universities
       FOREIGN KEY(tenant_id)
       REFERENCES universities (id)
       ON DELETE RESTRICT,
    CONSTRAINT fk_presidential_submissions_actor_id_auth_accounts
       FOREIGN KEY(actor_id)
       REFERENCES auth_accounts (id)
       ON DELETE RESTRICT
)

;
CREATE TABLE presidential_decisions (
    id UUID NOT NULL,
    tenant_id UUID NOT NULL,
    semester_id UUID NOT NULL,
    submission_id UUID NOT NULL,
    revision_id UUID NOT NULL,
    actor_id UUID NOT NULL,
    action VARCHAR(24) NOT NULL,
    reason VARCHAR(1000),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_presidential_decisions PRIMARY KEY (id),
    CONSTRAINT uq_presidential_decisions_tenant_id_semester_id_submission_id
       UNIQUE (tenant_id, semester_id, submission_id),
    CONSTRAINT fk_presidential_decisions_tenant_id_semester_id_submiss_bfe5
       FOREIGN KEY(tenant_id, semester_id, submission_id, revision_id)
       REFERENCES presidential_submissions (tenant_id, semester_id, id, revision_id)
       ON DELETE RESTRICT,
    CONSTRAINT ck_presidential_decisions_action
       CHECK (action IN ('approve', 'reject', 'request_revision')),
    CONSTRAINT ck_presidential_decisions_reason
       CHECK (action = 'approve' OR length(btrim(reason)) > 0
        AND reason IS NOT NULL),
    CONSTRAINT fk_presidential_decisions_tenant_id_universities
       FOREIGN KEY(tenant_id)
       REFERENCES universities (id)
       ON DELETE RESTRICT,
    CONSTRAINT fk_presidential_decisions_actor_id_auth_accounts
       FOREIGN KEY(actor_id)
       REFERENCES auth_accounts (id)
       ON DELETE RESTRICT
)

;
    """)
    predicate = "tenant_id = NULLIF(current_setting('schedora.tenant_id', true), '')::uuid"
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY university_scope ON {table} "
            f"USING ({predicate}) WITH CHECK ({predicate})"
        )
        op.execute(
            f"CREATE TRIGGER immutable_governance BEFORE UPDATE OR DELETE OR TRUNCATE "
            f"ON {table} FOR EACH STATEMENT EXECUTE FUNCTION protect_schedule_evidence()"
        )


def downgrade() -> None:
    for table in reversed(TABLES):
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"""
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM {table}) THEN
                    RAISE EXCEPTION 'Phase 18 governance history cannot be removed';
                END IF;
            END $$;
        """)
        op.drop_table(table)
    op.drop_constraint(op.f(ALTERNATIVE_KEY), "scheduling_alternatives", type_="unique")
    _roles(False)
