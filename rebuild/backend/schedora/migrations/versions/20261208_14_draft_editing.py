"""Explicit placement locks and immutable draft editing history."""

import sqlalchemy as sa
from alembic import op

revision = "20261208_14"
down_revision = "20261208_13"
branch_labels = None
depends_on = None

TABLES = ("draft_revision_events", "schedule_lock_events")
FIELDS = ("lock_occurrence", "lock_instructor", "lock_resources")


def upgrade() -> None:
    for name in FIELDS:
        op.add_column(
            "schedule_locks",
            sa.Column(name, sa.Boolean(), server_default=sa.false(), nullable=False),
        )
    op.add_column("schedule_locks", sa.Column("owner_id", sa.Uuid()))
    op.add_column("schedule_locks", sa.Column("reason", sa.String(1000)))
    op.add_column("schedule_locks", sa.Column("updated_at", sa.DateTime(timezone=True)))
    op.create_foreign_key(
        op.f("fk_schedule_locks_owner_id_auth_accounts"),
        "schedule_locks",
        "auth_accounts",
        ["owner_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_unique_constraint(
        op.f("uq_schedule_locks_tenant_id_semester_id_id"),
        "schedule_locks",
        ["tenant_id", "semester_id", "id"],
    )
    op.drop_constraint(op.f("ck_schedule_locks_locked_fields"), "schedule_locks", type_="check")
    op.create_check_constraint(
        op.f("ck_schedule_locks_locked_fields"),
        "schedule_locks",
        "lock_time OR lock_room OR lock_occurrence OR lock_instructor OR lock_resources",
    )
    op.execute("""

CREATE TABLE draft_revision_events (
    id UUID NOT NULL,
    tenant_id UUID NOT NULL,
    semester_id UUID NOT NULL,
    parent_id UUID NOT NULL,
    revision_id UUID NOT NULL,
    actor_id UUID NOT NULL,
    reason VARCHAR(1000) NOT NULL,
    changes JSONB NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_draft_revision_events PRIMARY KEY (id),
    CONSTRAINT uq_draft_revision_events_tenant_id_semester_id_parent_id
       UNIQUE (tenant_id, semester_id, parent_id),
    CONSTRAINT uq_draft_revision_events_tenant_id_semester_id_revision_id
       UNIQUE (tenant_id, semester_id, revision_id),
    CONSTRAINT fk_draft_revision_events_tenant_id_semester_id_parent_i_30f8
       FOREIGN KEY(tenant_id, semester_id, parent_id)
       REFERENCES schedule_revisions (tenant_id, semester_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_draft_revision_events_tenant_id_semester_id_revision_187f
       FOREIGN KEY(tenant_id, semester_id, revision_id)
       REFERENCES schedule_revisions (tenant_id, semester_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_draft_revision_events_tenant_id_universities
       FOREIGN KEY(tenant_id)
       REFERENCES universities (id) ON DELETE RESTRICT,
    CONSTRAINT fk_draft_revision_events_actor_id_auth_accounts
       FOREIGN KEY(actor_id)
       REFERENCES auth_accounts (id) ON DELETE RESTRICT
)

;
CREATE TABLE schedule_lock_events (
    id UUID NOT NULL,
    tenant_id UUID NOT NULL,
    semester_id UUID NOT NULL,
    lock_id UUID NOT NULL,
    anchor_id UUID NOT NULL,
    actor_id UUID NOT NULL,
    revision INTEGER NOT NULL,
    action VARCHAR(10) NOT NULL,
    reason VARCHAR(1000) NOT NULL,
    fields JSONB NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_schedule_lock_events PRIMARY KEY (id),
    CONSTRAINT uq_schedule_lock_events_tenant_id_lock_id_revision
       UNIQUE (tenant_id, lock_id, revision),
    CONSTRAINT fk_schedule_lock_events_tenant_id_semester_id_anchor_id_8450
       FOREIGN KEY(tenant_id, semester_id, anchor_id)
       REFERENCES schedule_revisions (tenant_id, semester_id, id) ON DELETE RESTRICT,
    CONSTRAINT fk_schedule_lock_events_tenant_id_semester_id_lock_id_s_562a
       FOREIGN KEY(tenant_id, semester_id, lock_id)
       REFERENCES schedule_locks (tenant_id, semester_id, id) ON DELETE RESTRICT,
    CONSTRAINT ck_schedule_lock_events_action CHECK (action IN ('set', 'release')),
    CONSTRAINT fk_schedule_lock_events_tenant_id_universities
       FOREIGN KEY(tenant_id)
       REFERENCES universities (id) ON DELETE RESTRICT,
    CONSTRAINT fk_schedule_lock_events_actor_id_auth_accounts
       FOREIGN KEY(actor_id)
       REFERENCES auth_accounts (id) ON DELETE RESTRICT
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
            f"CREATE TRIGGER immutable_edit_evidence BEFORE UPDATE OR DELETE OR TRUNCATE "
            f"ON {table} FOR EACH STATEMENT EXECUTE FUNCTION protect_schedule_evidence()"
        )
    op.execute("""
        CREATE FUNCTION protect_schedule_lock_version() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF OLD.archived_at IS NOT NULL OR NEW.revision <> OLD.revision + 1
               OR ROW(NEW.id, NEW.tenant_id, NEW.semester_id, NEW.occurrence_id)
                  IS DISTINCT FROM ROW(OLD.id, OLD.tenant_id, OLD.semester_id, OLD.occurrence_id)
               OR (OLD.owner_id IS NOT NULL AND NEW.owner_id IS DISTINCT FROM OLD.owner_id)
            THEN
                RAISE EXCEPTION 'Invalid scheduling lock revision' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END;
        $$;
        CREATE TRIGGER protect_schedule_lock_version BEFORE UPDATE ON schedule_locks
        FOR EACH ROW EXECUTE FUNCTION protect_schedule_lock_version()
    """)


def downgrade() -> None:
    for table in reversed(TABLES):
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"""
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM {table}) THEN
                    RAISE EXCEPTION 'Phase 16 revision evidence cannot be removed';
                END IF;
            END $$;
        """)
        op.drop_table(table)
    op.execute("DROP TRIGGER protect_schedule_lock_version ON schedule_locks")
    op.execute("DROP FUNCTION protect_schedule_lock_version()")
    op.drop_constraint(op.f("ck_schedule_locks_locked_fields"), "schedule_locks", type_="check")
    op.drop_constraint(op.f("uq_schedule_locks_tenant_id_semester_id_id"), "schedule_locks")
    op.drop_constraint(op.f("fk_schedule_locks_owner_id_auth_accounts"), "schedule_locks")
    for field in ("owner_id", "reason", "updated_at", *FIELDS):
        op.drop_column("schedule_locks", field)
    op.create_check_constraint(
        op.f("ck_schedule_locks_locked_fields"), "schedule_locks", "lock_time OR lock_room"
    )
