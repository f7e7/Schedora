"""Restricted operational aggregates and audited expiry."""

import sqlalchemy as sa
from alembic import op

revision = "20261209_19"
down_revision = "20261208_18"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ops_retention_runs",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("resource", sa.String(32), nullable=False),
        sa.Column("policy_reference", sa.String(120), nullable=False),
        sa.Column("database_actor", sa.String(63), nullable=False),
        sa.Column("cutoff", sa.DateTime(timezone=True), nullable=False),
        sa.Column("executed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("removed", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ops_retention_runs")),
    )
    op.execute("""
        CREATE TRIGGER immutable_retention_run
        BEFORE UPDATE OR DELETE OR TRUNCATE ON public.ops_retention_runs
        FOR EACH STATEMENT EXECUTE FUNCTION public.protect_schedule_evidence();

        CREATE FUNCTION public.ops_metrics()
        RETURNS TABLE(category text, state text, total bigint)
        LANGUAGE sql SECURITY DEFINER STABLE SET search_path = pg_catalog, pg_temp
        SET row_security = off
        AS $$
            SELECT 'job', job.state::text, count(*)
            FROM public.scheduling_jobs job GROUP BY job.state
            UNION ALL
            SELECT 'notification', notice.status::text, count(*)
            FROM public.publication_notifications notice GROUP BY notice.status
        $$;
        REVOKE ALL ON FUNCTION public.ops_metrics() FROM PUBLIC;

        CREATE FUNCTION public.ops_expire(resource text, grace_seconds integer,
                                          policy_reference text, batch_limit integer)
        RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp
        SET row_security = off
        AS $$
        DECLARE
            target text;
            expiry text;
            identifier text := 'id';
            as_of timestamptz := clock_timestamp();
            deadline timestamptz;
            affected integer;
            run_id uuid;
        BEGIN
            CASE resource
                WHEN 'sessions' THEN
                    target := 'auth_sessions';
                    identifier := 'token_hash';
                    expiry := 'LEAST(expires_at, idle_until, revoked_at)';
                WHEN 'password_recovery' THEN
                    target := 'auth_password_recoveries';
                    identifier := 'token_hash';
                    expiry := 'LEAST(expires_at, used_at)';
                WHEN 'workbook_reports' THEN target := 'academic_workbook_reports';
                WHEN 'bulk_previews' THEN target := 'academic_bulk_previews';
                WHEN 'scenarios' THEN target := 'schedule_scenarios';
                ELSE RAISE EXCEPTION 'Unsupported retention resource' USING ERRCODE = '22023';
            END CASE;
            IF grace_seconds IS NULL OR grace_seconds < 0 OR batch_limit IS NULL
               OR batch_limit < 1 OR batch_limit > 10000 OR policy_reference IS NULL
               OR policy_reference !~ '^[A-Za-z0-9._/-]{1,120}$' THEN
                RAISE EXCEPTION 'Invalid retention configuration' USING ERRCODE = '22023';
            END IF;
            deadline := as_of - make_interval(secs => grace_seconds);
            PERFORM pg_advisory_xact_lock(hashtextextended('schedora.retention.' || resource, 0));
            EXECUTE format(
                'DELETE FROM public.%1$I WHERE %2$I IN
                 (SELECT %2$I FROM public.%1$I WHERE %3$s <= $1 ORDER BY %3$s, %2$I LIMIT $2)',
                target, identifier, COALESCE(expiry, 'expires_at')
            ) USING deadline, batch_limit;
            GET DIAGNOSTICS affected = ROW_COUNT;
            INSERT INTO public.ops_retention_runs
                (resource, policy_reference, database_actor, cutoff, executed_at, removed)
            VALUES (resource, policy_reference, session_user, deadline, as_of, affected)
            RETURNING id INTO run_id;
            RETURN run_id;
        END;
        $$;
        REVOKE ALL ON FUNCTION public.ops_expire(text, integer, text, integer) FROM PUBLIC;
    """)


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM public.ops_retention_runs) THEN
                RAISE EXCEPTION 'Retention audit history cannot be removed';
            END IF;
        END $$;
        DROP FUNCTION public.ops_expire(text, integer, text, integer);
        DROP FUNCTION public.ops_metrics();
    """)
    op.drop_table("ops_retention_runs")
