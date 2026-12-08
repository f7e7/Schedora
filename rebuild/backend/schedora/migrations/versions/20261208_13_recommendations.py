"""Persist immutable corrective evidence and approved section consolidations."""

from alembic import op

revision = "20261208_13"
down_revision = "20261208_12"
branch_labels = None
depends_on = None

TABLES = (
    "correction_evidence",
    "course_merge_proposals",
    "course_merge_decisions",
    "applied_section_merges",
)


def upgrade() -> None:
    op.execute("""

CREATE TABLE correction_evidence (
    id UUID NOT NULL,
    tenant_id UUID NOT NULL,
    semester_id UUID NOT NULL,
    revision_id UUID NOT NULL,
    original_id UUID NOT NULL,
    verification_id UUID NOT NULL,
    actor_id UUID NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    evidence JSONB NOT NULL,
    CONSTRAINT pk_correction_evidence PRIMARY KEY (id),
    CONSTRAINT fk_correction_evidence_tenant_id_semester_id_revision_i_7f51
       FOREIGN KEY(tenant_id, semester_id, revision_id)
       REFERENCES schedule_revisions (tenant_id, semester_id, id)
       ON DELETE RESTRICT,
    CONSTRAINT fk_correction_evidence_tenant_id_semester_id_original_i_d0ba
       FOREIGN KEY(tenant_id, semester_id, original_id)
       REFERENCES semester_snapshots (tenant_id, semester_id, id)
       ON DELETE RESTRICT,
    CONSTRAINT fk_correction_evidence_tenant_id_semester_id_verificati_9db0
       FOREIGN KEY(tenant_id, semester_id, verification_id)
       REFERENCES semester_snapshots (tenant_id, semester_id, id)
       ON DELETE RESTRICT,
    CONSTRAINT fk_correction_evidence_tenant_id_universities
       FOREIGN KEY(tenant_id)
       REFERENCES universities (id)
       ON DELETE RESTRICT,
    CONSTRAINT fk_correction_evidence_actor_id_auth_accounts
       FOREIGN KEY(actor_id)
       REFERENCES auth_accounts (id)
       ON DELETE RESTRICT
)

;
CREATE TABLE course_merge_proposals (
    id UUID NOT NULL,
    tenant_id UUID NOT NULL,
    semester_id UUID NOT NULL,
    source_id UUID NOT NULL,
    target_id UUID NOT NULL,
    department_id UUID NOT NULL,
    actor_id UUID NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    fingerprint VARCHAR(64) NOT NULL,
    evidence JSONB NOT NULL,
    CONSTRAINT pk_course_merge_proposals PRIMARY KEY (id),
    CONSTRAINT uq_course_merge_proposals_tenant_id_id UNIQUE (tenant_id, id),
    CONSTRAINT fk_course_merge_proposals_tenant_id_semester_id_source__abb1
       FOREIGN KEY(tenant_id, semester_id, source_id)
       REFERENCES sections (tenant_id, semester_id, id)
       ON DELETE RESTRICT,
    CONSTRAINT fk_course_merge_proposals_tenant_id_semester_id_target__263b
       FOREIGN KEY(tenant_id, semester_id, target_id)
       REFERENCES sections (tenant_id, semester_id, id)
       ON DELETE RESTRICT,
    CONSTRAINT fk_course_merge_proposals_tenant_id_department_id_departments
       FOREIGN KEY(tenant_id, department_id)
       REFERENCES departments (tenant_id, id)
       ON DELETE RESTRICT,
    CONSTRAINT ck_course_merge_proposals_distinct_sections CHECK (source_id <> target_id),
    CONSTRAINT fk_course_merge_proposals_tenant_id_universities
       FOREIGN KEY(tenant_id)
       REFERENCES universities (id)
       ON DELETE RESTRICT,
    CONSTRAINT fk_course_merge_proposals_actor_id_auth_accounts
       FOREIGN KEY(actor_id)
       REFERENCES auth_accounts (id)
       ON DELETE RESTRICT
)

;
CREATE TABLE course_merge_decisions (
    id UUID NOT NULL,
    tenant_id UUID NOT NULL,
    proposal_id UUID NOT NULL,
    actor_id UUID NOT NULL,
    sequence INTEGER NOT NULL,
    action VARCHAR(24) NOT NULL,
    reason VARCHAR(1000) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_course_merge_decisions PRIMARY KEY (id),
    CONSTRAINT fk_course_merge_decisions_tenant_id_proposal_id_course__832d
       FOREIGN KEY(tenant_id, proposal_id)
       REFERENCES course_merge_proposals (tenant_id, id)
       ON DELETE RESTRICT,
    CONSTRAINT uq_course_merge_decisions_tenant_id_proposal_id_sequence
        UNIQUE (tenant_id, proposal_id, sequence),
    CONSTRAINT ck_course_merge_decisions_action
        CHECK (action IN ('department_approved', 'additional_approved', 'rejected', 'applied')),
    CONSTRAINT fk_course_merge_decisions_tenant_id_universities
       FOREIGN KEY(tenant_id)
       REFERENCES universities (id)
       ON DELETE RESTRICT,
    CONSTRAINT fk_course_merge_decisions_actor_id_auth_accounts
       FOREIGN KEY(actor_id)
       REFERENCES auth_accounts (id)
       ON DELETE RESTRICT
)

;
CREATE TABLE applied_section_merges (
    id UUID NOT NULL,
    tenant_id UUID NOT NULL,
    semester_id UUID NOT NULL,
    source_id UUID NOT NULL,
    target_id UUID NOT NULL,
    proposal_id UUID NOT NULL,
    CONSTRAINT pk_applied_section_merges PRIMARY KEY (id),
    CONSTRAINT uq_applied_section_merges_tenant_id_semester_id_source_id
        UNIQUE (tenant_id, semester_id, source_id),
    CONSTRAINT uq_applied_section_merges_tenant_id_proposal_id UNIQUE (tenant_id, proposal_id),
    CONSTRAINT fk_applied_section_merges_tenant_id_semester_id_source__cf80
       FOREIGN KEY(tenant_id, semester_id, source_id)
       REFERENCES sections (tenant_id, semester_id, id)
       ON DELETE RESTRICT,
    CONSTRAINT fk_applied_section_merges_tenant_id_semester_id_target__07e7
       FOREIGN KEY(tenant_id, semester_id, target_id)
       REFERENCES sections (tenant_id, semester_id, id)
       ON DELETE RESTRICT,
    CONSTRAINT fk_applied_section_merges_tenant_id_proposal_id_course__1a09
       FOREIGN KEY(tenant_id, proposal_id)
       REFERENCES course_merge_proposals (tenant_id, id)
       ON DELETE RESTRICT,
    CONSTRAINT ck_applied_section_merges_distinct_sections CHECK (source_id <> target_id),
    CONSTRAINT fk_applied_section_merges_tenant_id_universities
       FOREIGN KEY(tenant_id)
       REFERENCES universities (id)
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
            f"CREATE TRIGGER immutable_recommendation BEFORE UPDATE OR DELETE OR TRUNCATE "
            f"ON {table} FOR EACH STATEMENT EXECUTE FUNCTION protect_schedule_evidence()"
        )
    op.execute("""
        CREATE FUNCTION require_approved_section_merge() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM public.course_merge_proposals p
                WHERE p.tenant_id = NEW.tenant_id AND p.id = NEW.proposal_id
                  AND p.semester_id = NEW.semester_id
                  AND p.source_id = NEW.source_id AND p.target_id = NEW.target_id
                  AND EXISTS (
                      SELECT 1 FROM public.course_merge_decisions d
                      WHERE d.tenant_id = p.tenant_id AND d.proposal_id = p.id
                        AND d.action = 'department_approved'
                  )
                  AND NOT EXISTS (
                      SELECT 1 FROM public.course_merge_decisions d
                      WHERE d.tenant_id = p.tenant_id AND d.proposal_id = p.id
                        AND d.action = 'rejected'
                  )
                  AND NOT EXISTS (
                      SELECT 1
                      FROM jsonb_array_elements_text(
                          p.evidence #> '{policy,payload,additional_approver_ids}'
                      ) AS a(account_id)
                      WHERE NOT EXISTS (
                          SELECT 1 FROM public.course_merge_decisions d
                          WHERE d.tenant_id = p.tenant_id AND d.proposal_id = p.id
                            AND d.action = 'additional_approved'
                            AND d.actor_id::text = a.account_id
                      )
                  )
            ) THEN
                RAISE EXCEPTION 'Section consolidation requires approvals' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END;
        $$;
        CREATE TRIGGER approved_section_merge BEFORE INSERT ON applied_section_merges
        FOR EACH ROW EXECUTE FUNCTION require_approved_section_merge()
    """)


def downgrade() -> None:
    for table in reversed(TABLES):
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"""
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM {table}) THEN
                    RAISE EXCEPTION 'Phase 15 evidence cannot be removed by downgrade';
                END IF;
            END $$;
        """)
        op.drop_table(table)
    op.execute("DROP FUNCTION require_approved_section_merge()")
