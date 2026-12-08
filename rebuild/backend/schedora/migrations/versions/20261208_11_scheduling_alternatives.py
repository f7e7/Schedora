"""scheduling_alternatives

Revision ID: 20261208_11
Revises: 20261208_10
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261208_11"
down_revision = "20261208_10"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint(
        op.f("uq_scheduling_jobs_tenant_id_semester_id_id"),
        "scheduling_jobs",
        ["tenant_id", "semester_id", "id"],
    )
    op.create_table(
        "scheduling_alternatives",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("revision_id", sa.Uuid(), nullable=False),
        sa.Column("rank", sa.Integer(), nullable=False),
        sa.Column("evidence", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("score", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.CheckConstraint("rank >= 1", name=op.f("ck_scheduling_alternatives_rank")),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "job_id"],
            ["scheduling_jobs.tenant_id", "scheduling_jobs.semester_id", "scheduling_jobs.id"],
            name=op.f("fk_scheduling_alternatives_tenant_id_semester_id_job_id_scheduling_jobs"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "revision_id"],
            [
                "schedule_revisions.tenant_id",
                "schedule_revisions.semester_id",
                "schedule_revisions.id",
            ],
            name=op.f(
                "fk_scheduling_alternatives_tenant_id_semester_id_revision_id_schedule_revisions"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_scheduling_alternatives_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_scheduling_alternatives")),
        sa.UniqueConstraint(
            "tenant_id",
            "job_id",
            "rank",
            name=op.f("uq_scheduling_alternatives_tenant_id_job_id_rank"),
        ),
    )
    op.execute("ALTER TABLE scheduling_alternatives ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE scheduling_alternatives FORCE ROW LEVEL SECURITY")
    predicate = "tenant_id = NULLIF(current_setting('schedora.tenant_id', true), '')::uuid"
    op.execute(
        "CREATE POLICY university_scope ON scheduling_alternatives "
        f"USING ({predicate}) WITH CHECK ({predicate})"
    )
    op.execute("""
        CREATE TRIGGER immutable_alternatives BEFORE UPDATE OR DELETE OR TRUNCATE
        ON scheduling_alternatives FOR EACH STATEMENT
        EXECUTE FUNCTION protect_schedule_evidence()
    """)


def downgrade() -> None:
    op.execute("ALTER TABLE scheduling_alternatives NO FORCE ROW LEVEL SECURITY")
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM scheduling_alternatives) THEN
                RAISE EXCEPTION 'Phase 12 alternatives cannot be discarded by downgrade';
            END IF;
        END $$;
    """)
    op.drop_table("scheduling_alternatives")
    op.drop_constraint(
        op.f("uq_scheduling_jobs_tenant_id_semester_id_id"), "scheduling_jobs", type_="unique"
    )
