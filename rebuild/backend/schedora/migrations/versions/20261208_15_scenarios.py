"""Retain isolated and immutable scenario inputs and one repair result."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261208_15"
down_revision = "20261208_14"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "schedule_scenarios",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("revision_id", sa.Uuid(), nullable=False),
        sa.Column("snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("prepared_id", sa.Uuid(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("spec", postgresql.JSONB(), nullable=False),
        sa.Column("scenario_input", postgresql.JSONB(), nullable=False),
        sa.Column("scenario_digest", sa.String(64), nullable=False),
        sa.Column("evidence", postgresql.JSONB(none_as_null=True)),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_schedule_scenarios")),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_schedule_scenarios_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["actor_id"],
            ["auth_accounts.id"],
            name=op.f("fk_schedule_scenarios_actor_id_auth_accounts"),
            ondelete="RESTRICT",
        ),
        *(
            sa.ForeignKeyConstraint(
                ["tenant_id", "semester_id", field],
                [f"{table}.tenant_id", f"{table}.semester_id", f"{table}.id"],
                name=op.f(f"fk_schedule_scenarios_tenant_id_semester_id_{field}_{table}"),
                ondelete="RESTRICT",
            )
            for field, table in (
                ("revision_id", "schedule_revisions"),
                ("snapshot_id", "semester_snapshots"),
                ("prepared_id", "semester_snapshots"),
            )
        ),
    )
    op.create_index(
        "ix_schedule_scenarios_expiry",
        "schedule_scenarios",
        ["tenant_id", "semester_id", "expires_at"],
    )
    op.execute("ALTER TABLE schedule_scenarios ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE schedule_scenarios FORCE ROW LEVEL SECURITY")
    predicate = "tenant_id = NULLIF(current_setting('schedora.tenant_id', true), '')::uuid"
    op.execute(
        f"CREATE POLICY university_scope ON schedule_scenarios USING ({predicate}) "
        f"WITH CHECK ({predicate})"
    )
    op.execute("""
        CREATE FUNCTION protect_scenario_evidence() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                IF OLD.expires_at <= clock_timestamp() THEN
                    RETURN OLD;
                END IF;
                RAISE EXCEPTION 'Scenario retention has not expired' USING ERRCODE = '23514';
            END IF;
            IF OLD.evidence IS NOT NULL OR NEW.evidence IS NULL
               OR OLD.expires_at <= clock_timestamp()
               OR (to_jsonb(NEW) - 'evidence') IS DISTINCT FROM (to_jsonb(OLD) - 'evidence')
            THEN
                RAISE EXCEPTION 'Scenario inputs and results are immutable' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END;
        $$;
        CREATE TRIGGER protect_scenario_evidence BEFORE UPDATE OR DELETE ON schedule_scenarios
        FOR EACH ROW EXECUTE FUNCTION protect_scenario_evidence();
        CREATE TRIGGER protect_scenario_truncate BEFORE TRUNCATE ON schedule_scenarios
        FOR EACH STATEMENT EXECUTE FUNCTION protect_schedule_evidence()
    """)


def downgrade() -> None:
    op.execute("ALTER TABLE schedule_scenarios NO FORCE ROW LEVEL SECURITY")
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM schedule_scenarios) THEN
                RAISE EXCEPTION 'Phase 17 scenario evidence cannot be removed by downgrade';
            END IF;
        END $$;
    """)
    op.drop_table("schedule_scenarios")
    op.execute("DROP FUNCTION protect_scenario_evidence()")
