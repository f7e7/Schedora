"""Isolate partial planning results from schedule revisions and alternatives."""

from alembic import op

revision = "20261208_12"
down_revision = "20261208_11"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_check_constraint(
        op.f("ck_scheduling_jobs_partial_isolation"),
        "scheduling_jobs",
        """CASE WHEN COALESCE(configuration->'partial' = 'true'::jsonb, false)
        THEN revision_id IS NULL
        ELSE COALESCE(result->'partial_plan', 'null'::jsonb) = 'null'::jsonb END""",
    )
    op.execute("""
        CREATE FUNCTION protect_scheduling_mode() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF (COALESCE(OLD.configuration->'partial' = 'true'::jsonb, false))
                <> (COALESCE(NEW.configuration->'partial' = 'true'::jsonb, false)) THEN
                RAISE EXCEPTION 'Scheduling mode is immutable' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END;
        $$;
        CREATE TRIGGER immutable_scheduling_mode BEFORE UPDATE OF configuration
        ON scheduling_jobs FOR EACH ROW EXECUTE FUNCTION protect_scheduling_mode()
    """)
    op.execute("""
        CREATE FUNCTION require_complete_alternative_job() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM public.scheduling_jobs AS job
                WHERE job.tenant_id = NEW.tenant_id AND job.semester_id = NEW.semester_id
                  AND job.id = NEW.job_id
                  AND NOT (COALESCE(job.configuration->'partial' = 'true'::jsonb, false))
            ) THEN
                RAISE EXCEPTION 'Alternative requires a complete-mode scheduling job'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END;
        $$;
        CREATE TRIGGER require_complete_alternative_job BEFORE INSERT
        ON scheduling_alternatives FOR EACH ROW EXECUTE FUNCTION require_complete_alternative_job()
    """)


def downgrade() -> None:
    op.execute("ALTER TABLE scheduling_jobs NO FORCE ROW LEVEL SECURITY")
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM scheduling_jobs
                WHERE COALESCE(configuration->'partial' = 'true'::jsonb, false)
            ) THEN
                RAISE EXCEPTION 'Partial planning evidence requires Phase 14 isolation';
            END IF;
        END;
        $$
    """)
    op.execute("ALTER TABLE scheduling_jobs FORCE ROW LEVEL SECURITY")
    op.execute("DROP TRIGGER require_complete_alternative_job ON scheduling_alternatives")
    op.execute("DROP FUNCTION require_complete_alternative_job()")
    op.execute("DROP TRIGGER immutable_scheduling_mode ON scheduling_jobs")
    op.execute("DROP FUNCTION protect_scheduling_mode()")
    op.drop_constraint(
        op.f("ck_scheduling_jobs_partial_isolation"), "scheduling_jobs", type_="check"
    )
