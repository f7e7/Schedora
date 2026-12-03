"""add tenant academic and scheduling domain

Revision ID: 20261203_02
Revises: 20261203_01
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261203_02"
down_revision = "20261203_01"
branch_labels = None
depends_on = None


TENANT_TABLES = (
    "academic_programs",
    "academic_years",
    "accessibility_features",
    "assignment_instructors",
    "assignment_locks",
    "assignment_resources",
    "audit_events",
    "campus_locations",
    "campuses",
    "component_accessibility",
    "component_audiences",
    "component_equipment",
    "component_instructors",
    "component_recurrences",
    "component_resources",
    "conflict_evidence",
    "conflict_reports",
    "constraint_parameters",
    "course_equivalencies",
    "course_requirements",
    "courses",
    "curricula",
    "curriculum_courses",
    "degree_levels",
    "departments",
    "elective_groups",
    "employment_types",
    "entry_cohorts",
    "equipment_types",
    "external_commitments",
    "faculties",
    "fixed_assignments",
    "group_members",
    "input_snapshots",
    "institutional_policies",
    "instructional_calendars",
    "instructional_days",
    "instructional_weeks",
    "offering_cross_lists",
    "offering_departments",
    "offerings",
    "optimization_objectives",
    "optimization_profiles",
    "policy_versions",
    "professor_availability",
    "professor_employments",
    "professor_qualifications",
    "professors",
    "proposed_modifications",
    "publication_records",
    "recommendations",
    "recurrence_candidates",
    "recurrence_patterns",
    "recurrence_weeks",
    "resource_availability",
    "resource_departments",
    "scenario_snapshots",
    "schedule_approvals",
    "schedule_assignments",
    "schedule_versions",
    "scheduling_constraints",
    "section_enrollments",
    "sections",
    "semesters",
    "session_components",
    "shared_resources",
    "solver_configurations",
    "solver_runs",
    "space_accessibility",
    "space_availability",
    "space_equipment",
    "spaces",
    "student_groups",
    "student_subgroups",
    "students",
    "subgroup_members",
    "teaching_credit_allocations",
    "teaching_occurrences",
    "teaching_preferences",
    "universities",
    "validation_findings",
    "validation_reports",
    "workload_policies",
)
IMMUTABLE_TABLES = (
    "policy_versions",
    "input_snapshots",
    "scenario_snapshots",
    "audit_events",
    "conflict_reports",
    "conflict_evidence",
    "recommendations",
    "proposed_modifications",
    "validation_reports",
    "validation_findings",
    "schedule_approvals",
    "publication_records",
)
ASSIGNMENT_TABLES = ("schedule_assignments", "assignment_instructors", "assignment_resources")


def install_guards() -> None:
    tenant = "NULLIF(current_setting('schedora.tenant_id', true), '')::uuid"
    for table in TENANT_TABLES:
        column = "id" if table == "universities" else "tenant_id"
        predicate = f"{column} = {tenant}"
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_scope ON {table} USING ({predicate}) WITH CHECK ({predicate})"
        )

    op.execute("""
        CREATE FUNCTION schedora_immutable_history() RETURNS trigger LANGUAGE plpgsql
        AS $$
        BEGIN
            RAISE EXCEPTION '% records are immutable', TG_TABLE_NAME
                USING ERRCODE = '55000';
        END;
        $$
    """)
    for table in IMMUTABLE_TABLES:
        op.execute(f"""
            CREATE TRIGGER immutable_history BEFORE UPDATE OR DELETE OR TRUNCATE ON {table}
            FOR EACH STATEMENT EXECUTE FUNCTION schedora_immutable_history()
        """)
    for table in ("schedule_versions", *ASSIGNMENT_TABLES):
        op.execute(f"""
            CREATE TRIGGER protect_truncate BEFORE TRUNCATE ON {table}
            FOR EACH STATEMENT EXECUTE FUNCTION schedora_immutable_history()
        """)

    op.execute("""
        CREATE FUNCTION schedora_guard_schedule_version() RETURNS trigger LANGUAGE plpgsql
        AS $$
        BEGIN
            IF OLD.sealed_at IS NOT NULL THEN
                RAISE EXCEPTION 'sealed schedule versions are immutable' USING ERRCODE = '55000';
            END IF;
            IF TG_OP = 'DELETE' THEN
                RETURN OLD;
            END IF;
            RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER protect_sealed_version BEFORE UPDATE OR DELETE ON schedule_versions
        FOR EACH ROW EXECUTE FUNCTION schedora_guard_schedule_version()
    """)

    op.execute("""
        CREATE FUNCTION schedora_guard_assignment() RETURNS trigger LANGUAGE plpgsql
        AS $$
        DECLARE
            assignment_row record;
            sealed timestamptz;
        BEGIN
            IF TG_OP = 'UPDATE' AND
                (OLD.tenant_id, OLD.semester_id, OLD.schedule_version_id) IS DISTINCT FROM
                (NEW.tenant_id, NEW.semester_id, NEW.schedule_version_id) THEN
                RAISE EXCEPTION 'cannot move an assignment between versions'
                    USING ERRCODE = '55000';
            END IF;
            IF TG_OP = 'DELETE' THEN
                assignment_row := OLD;
            ELSE
                assignment_row := NEW;
            END IF;
            SELECT sealed_at INTO sealed FROM schedule_versions
            WHERE tenant_id = assignment_row.tenant_id
              AND semester_id = assignment_row.semester_id
              AND id = assignment_row.schedule_version_id
            FOR UPDATE;
            IF sealed IS NOT NULL THEN
                RAISE EXCEPTION 'sealed schedule assignments are immutable'
                    USING ERRCODE = '55000';
            END IF;
            RETURN assignment_row;
        END;
        $$
    """)
    for table in ASSIGNMENT_TABLES:
        op.execute(f"""
            CREATE TRIGGER protect_sealed_assignments BEFORE INSERT OR UPDATE OR DELETE ON {table}
            FOR EACH ROW EXECUTE FUNCTION schedora_guard_assignment()
        """)

    op.execute("""
        CREATE FUNCTION schedora_require_sealed_schedule() RETURNS trigger LANGUAGE plpgsql
        AS $$
        DECLARE
            version_kind varchar;
            sealed timestamptz;
        BEGIN
            SELECT kind, sealed_at INTO version_kind, sealed FROM schedule_versions
            WHERE tenant_id = NEW.tenant_id AND semester_id = NEW.semester_id
              AND id = NEW.schedule_version_id
            FOR SHARE;
            IF sealed IS NULL THEN
                RAISE EXCEPTION 'schedule evidence requires a sealed version'
                    USING ERRCODE = '23514';
            END IF;
            IF TG_TABLE_NAME = 'publication_records' AND version_kind <> 'complete' THEN
                RAISE EXCEPTION 'publication requires a complete schedule version'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END;
        $$
    """)
    for table in ("validation_reports", "schedule_approvals", "publication_records"):
        op.execute(f"""
            CREATE TRIGGER require_sealed_version BEFORE INSERT ON {table}
            FOR EACH ROW EXECUTE FUNCTION schedora_require_sealed_schedule()
        """)


def uninstall_guards() -> None:
    op.execute("DROP FUNCTION schedora_require_sealed_schedule() CASCADE")
    op.execute("DROP FUNCTION schedora_guard_assignment() CASCADE")
    op.execute("DROP FUNCTION schedora_guard_schedule_version() CASCADE")
    op.execute("DROP FUNCTION schedora_immutable_history() CASCADE")


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_background_jobs_tenant_id", "background_jobs", ["tenant_id", "id"]
    )
    # ### commands auto generated by Alembic - please adjust! ###
    op.create_table(
        "universities",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("timezone", sa.String(length=80), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_universities")),
        sa.UniqueConstraint("code", name=op.f("uq_universities_code")),
    )
    op.create_table(
        "academic_years",
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("starts_on", sa.Date(), nullable=False),
        sa.Column("ends_on", sa.Date(), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("starts_on <= ends_on", name=op.f("ck_academic_years_dates")),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_academic_years_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_academic_years")),
        sa.UniqueConstraint("tenant_id", "code", name=op.f("uq_academic_years_tenant_id_code")),
    )
    op.create_table(
        "accessibility_features",
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_accessibility_features_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_accessibility_features")),
        sa.UniqueConstraint(
            "tenant_id", "code", name=op.f("uq_accessibility_features_tenant_id_code")
        ),
    )
    op.create_table(
        "campuses",
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("timezone", sa.String(length=80), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_campuses_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_campuses")),
        sa.UniqueConstraint("tenant_id", "code", name=op.f("uq_campuses_tenant_id_code")),
    )
    op.create_table(
        "degree_levels",
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_degree_levels_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_degree_levels")),
        sa.UniqueConstraint("tenant_id", "code", name=op.f("uq_degree_levels_tenant_id_code")),
    )
    op.create_table(
        "employment_types",
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_employment_types_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_employment_types")),
        sa.UniqueConstraint("tenant_id", "code", name=op.f("uq_employment_types_tenant_id_code")),
    )
    op.create_table(
        "equipment_types",
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_equipment_types_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_equipment_types")),
        sa.UniqueConstraint("tenant_id", "code", name=op.f("uq_equipment_types_tenant_id_code")),
    )
    op.create_table(
        "faculties",
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_faculties_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_faculties")),
        sa.UniqueConstraint("tenant_id", "code", name=op.f("uq_faculties_tenant_id_code")),
    )
    op.create_table(
        "optimization_profiles",
        sa.Column("code", sa.String(length=48), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("method", sa.String(length=16), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "method IN ('weighted','lexicographic')", name=op.f("ck_optimization_profiles_method")
        ),
        sa.CheckConstraint("revision > 0", name=op.f("ck_optimization_profiles_revision")),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_optimization_profiles_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_optimization_profiles")),
        sa.UniqueConstraint(
            "tenant_id",
            "code",
            "revision",
            name=op.f("uq_optimization_profiles_tenant_id_code_revision"),
        ),
    )
    op.create_table(
        "campus_locations",
        sa.Column("campus_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("building", sa.String(length=120), nullable=False),
        sa.Column("floor", sa.String(length=32), nullable=True),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "campus_id"],
            ["campuses.tenant_id", "campuses.id"],
            name=op.f("fk_campus_locations_tenant_id_campus_id_campuses"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_campus_locations_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_campus_locations")),
        sa.UniqueConstraint(
            "tenant_id",
            "campus_id",
            "code",
            name=op.f("uq_campus_locations_tenant_id_campus_id_code"),
        ),
    )
    op.create_table(
        "departments",
        sa.Column("faculty_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "faculty_id"],
            ["faculties.tenant_id", "faculties.id"],
            name=op.f("fk_departments_tenant_id_faculty_id_faculties"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_departments_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_departments")),
        sa.UniqueConstraint(
            "tenant_id", "faculty_id", "code", name=op.f("uq_departments_tenant_id_faculty_id_code")
        ),
    )
    op.create_table(
        "optimization_objectives",
        sa.Column("profile_id", sa.Uuid(), nullable=False),
        sa.Column("metric_key", sa.String(length=64), nullable=False),
        sa.Column("direction", sa.String(length=8), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False),
        sa.Column("weight", sa.Numeric(precision=12, scale=4), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "direction IN ('minimize','maximize')",
            name=op.f("ck_optimization_objectives_direction"),
        ),
        sa.CheckConstraint(
            "priority > 0 AND weight > 0 AND weight <> 'NaN'",
            name=op.f("ck_optimization_objectives_objective"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "profile_id"],
            ["optimization_profiles.tenant_id", "optimization_profiles.id"],
            name=op.f("fk_optimization_objectives_tenant_id_profile_id_optimization_profiles"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_optimization_objectives_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_optimization_objectives")),
        sa.UniqueConstraint(
            "tenant_id",
            "profile_id",
            "metric_key",
            name=op.f("uq_optimization_objectives_tenant_id_profile_id_metric_key"),
        ),
    )
    op.create_index(
        "ix_optimization_objectives_priority",
        "optimization_objectives",
        ["tenant_id", "profile_id", "priority"],
        unique=False,
    )
    op.create_table(
        "semesters",
        sa.Column("academic_year_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("starts_on", sa.Date(), nullable=False),
        sa.Column("ends_on", sa.Date(), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("starts_on <= ends_on", name=op.f("ck_semesters_dates")),
        sa.ForeignKeyConstraint(
            ["tenant_id", "academic_year_id"],
            ["academic_years.tenant_id", "academic_years.id"],
            name=op.f("fk_semesters_tenant_id_academic_year_id_academic_years"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_semesters_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_semesters")),
        sa.UniqueConstraint(
            "tenant_id",
            "academic_year_id",
            "code",
            name=op.f("uq_semesters_tenant_id_academic_year_id_code"),
        ),
    )
    op.create_table(
        "solver_configurations",
        sa.Column("profile_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=48), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("engine", sa.String(length=40), nullable=False),
        sa.Column("time_limit_seconds", sa.Integer(), nullable=False),
        sa.Column("workers", sa.Integer(), nullable=False),
        sa.Column("random_seed", sa.Integer(), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "revision > 0 AND time_limit_seconds > 0 AND workers > 0 AND random_seed >= 0",
            name=op.f("ck_solver_configurations_positive_limits"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "profile_id"],
            ["optimization_profiles.tenant_id", "optimization_profiles.id"],
            name=op.f("fk_solver_configurations_tenant_id_profile_id_optimization_profiles"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_solver_configurations_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_solver_configurations")),
        sa.UniqueConstraint(
            "tenant_id",
            "code",
            "revision",
            name=op.f("uq_solver_configurations_tenant_id_code_revision"),
        ),
    )
    op.create_table(
        "academic_programs",
        sa.Column("department_id", sa.Uuid(), nullable=False),
        sa.Column("degree_level_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "degree_level_id"],
            ["degree_levels.tenant_id", "degree_levels.id"],
            name=op.f("fk_academic_programs_tenant_id_degree_level_id_degree_levels"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "department_id"],
            ["departments.tenant_id", "departments.id"],
            name=op.f("fk_academic_programs_tenant_id_department_id_departments"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_academic_programs_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_academic_programs")),
        sa.UniqueConstraint(
            "tenant_id",
            "department_id",
            "code",
            name=op.f("uq_academic_programs_tenant_id_department_id_code"),
        ),
    )
    op.create_table(
        "courses",
        sa.Column("department_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("academic_credits", sa.Numeric(precision=7, scale=2), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "academic_credits >= 0 AND academic_credits <> 'NaN'", name=op.f("ck_courses_credits")
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "department_id"],
            ["departments.tenant_id", "departments.id"],
            name=op.f("fk_courses_tenant_id_department_id_departments"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_courses_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_courses")),
        sa.UniqueConstraint(
            "tenant_id",
            "department_id",
            "code",
            name=op.f("uq_courses_tenant_id_department_id_code"),
        ),
    )
    op.create_table(
        "input_snapshots",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("configuration_id", sa.Uuid(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("schema_version", sa.Integer(), nullable=False),
        sa.Column("digest", sa.String(length=64), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "jsonb_typeof(payload) = 'object'", name=op.f("ck_input_snapshots_payload_object")
        ),
        sa.CheckConstraint(
            "schema_version > 0 AND digest ~ '^[0-9a-f]{64}$'",
            name=op.f("ck_input_snapshots_format"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "configuration_id"],
            ["solver_configurations.tenant_id", "solver_configurations.id"],
            name=op.f("fk_input_snapshots_tenant_id_configuration_id_solver_configurations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id"],
            ["semesters.tenant_id", "semesters.id"],
            name=op.f("fk_input_snapshots_tenant_id_semester_id_semesters"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_input_snapshots_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_input_snapshots")),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "id",
            "configuration_id",
            name=op.f("uq_input_snapshots_tenant_id_semester_id_id_configuration_id"),
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "id",
            name=op.f("uq_input_snapshots_tenant_id_semester_id_id"),
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "schema_version",
            "digest",
            name=op.f("uq_input_snapshots_tenant_id_semester_id_schema_version_digest"),
        ),
    )
    op.create_table(
        "instructional_calendars",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("campus_id", sa.Uuid(), nullable=False),
        sa.Column("timezone", sa.String(length=80), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "campus_id"],
            ["campuses.tenant_id", "campuses.id"],
            name=op.f("fk_instructional_calendars_tenant_id_campus_id_campuses"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id"],
            ["semesters.tenant_id", "semesters.id"],
            name=op.f("fk_instructional_calendars_tenant_id_semester_id_semesters"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_instructional_calendars_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_instructional_calendars")),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "campus_id",
            name=op.f("uq_instructional_calendars_tenant_id_semester_id_campus_id"),
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "id",
            name=op.f("uq_instructional_calendars_tenant_id_semester_id_id"),
        ),
    )
    op.create_table(
        "professors",
        sa.Column("home_department_id", sa.Uuid(), nullable=False),
        sa.Column("employee_code", sa.String(length=48), nullable=False),
        sa.Column("display_name", sa.String(length=160), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "home_department_id"],
            ["departments.tenant_id", "departments.id"],
            name=op.f("fk_professors_tenant_id_home_department_id_departments"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_professors_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_professors")),
        sa.UniqueConstraint(
            "tenant_id", "employee_code", name=op.f("uq_professors_tenant_id_employee_code")
        ),
    )
    op.create_table(
        "shared_resources",
        sa.Column("location_id", sa.Uuid(), nullable=False),
        sa.Column("equipment_id", sa.Uuid(), nullable=True),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("capacity", sa.Integer(), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("capacity > 0", name=op.f("ck_shared_resources_capacity")),
        sa.ForeignKeyConstraint(
            ["tenant_id", "equipment_id"],
            ["equipment_types.tenant_id", "equipment_types.id"],
            name=op.f("fk_shared_resources_tenant_id_equipment_id_equipment_types"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "location_id"],
            ["campus_locations.tenant_id", "campus_locations.id"],
            name=op.f("fk_shared_resources_tenant_id_location_id_campus_locations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_shared_resources_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_shared_resources")),
        sa.UniqueConstraint("tenant_id", "code", name=op.f("uq_shared_resources_tenant_id_code")),
    )
    op.create_table(
        "spaces",
        sa.Column("location_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("capacity", sa.Integer(), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "kind IN ('classroom','laboratory','workshop')", name=op.f("ck_spaces_kind")
        ),
        sa.CheckConstraint("capacity > 0", name=op.f("ck_spaces_capacity")),
        sa.ForeignKeyConstraint(
            ["tenant_id", "location_id"],
            ["campus_locations.tenant_id", "campus_locations.id"],
            name=op.f("fk_spaces_tenant_id_location_id_campus_locations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_spaces_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_spaces")),
        sa.UniqueConstraint(
            "tenant_id", "location_id", "code", name=op.f("uq_spaces_tenant_id_location_id_code")
        ),
    )
    op.create_table(
        "course_equivalencies",
        sa.Column("course_id", sa.Uuid(), nullable=False),
        sa.Column("equivalent_course_id", sa.Uuid(), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "course_id < equivalent_course_id", name=op.f("ck_course_equivalencies_canonical_pair")
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "course_id"],
            ["courses.tenant_id", "courses.id"],
            name=op.f("fk_course_equivalencies_tenant_id_course_id_courses"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "equivalent_course_id"],
            ["courses.tenant_id", "courses.id"],
            name=op.f("fk_course_equivalencies_tenant_id_equivalent_course_id_courses"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_course_equivalencies_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_course_equivalencies")),
        sa.UniqueConstraint(
            "tenant_id",
            "course_id",
            "equivalent_course_id",
            name=op.f("uq_course_equivalencies_tenant_id_course_id_equivalent_course_id"),
        ),
    )
    op.create_table(
        "course_requirements",
        sa.Column("course_id", sa.Uuid(), nullable=False),
        sa.Column("required_course_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "kind IN ('prerequisite','corequisite')", name=op.f("ck_course_requirements_kind")
        ),
        sa.CheckConstraint(
            "course_id <> required_course_id", name=op.f("ck_course_requirements_different_courses")
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "course_id"],
            ["courses.tenant_id", "courses.id"],
            name=op.f("fk_course_requirements_tenant_id_course_id_courses"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "required_course_id"],
            ["courses.tenant_id", "courses.id"],
            name=op.f("fk_course_requirements_tenant_id_required_course_id_courses"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_course_requirements_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_course_requirements")),
        sa.UniqueConstraint(
            "tenant_id",
            "course_id",
            "required_course_id",
            "kind",
            name=op.f("uq_course_requirements_tenant_id_course_id_required_course_id_kind"),
        ),
    )
    op.create_table(
        "curricula",
        sa.Column("program_id", sa.Uuid(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("effective_on", sa.Date(), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("revision > 0", name=op.f("ck_curricula_positive_revision")),
        sa.ForeignKeyConstraint(
            ["tenant_id", "program_id"],
            ["academic_programs.tenant_id", "academic_programs.id"],
            name=op.f("fk_curricula_tenant_id_program_id_academic_programs"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_curricula_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_curricula")),
        sa.UniqueConstraint(
            "tenant_id",
            "program_id",
            "revision",
            name=op.f("uq_curricula_tenant_id_program_id_revision"),
        ),
    )
    op.create_table(
        "external_commitments",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("professor_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=40), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("starts_at < ends_at", name=op.f("ck_external_commitments_interval")),
        sa.ForeignKeyConstraint(
            ["tenant_id", "professor_id"],
            ["professors.tenant_id", "professors.id"],
            name=op.f("fk_external_commitments_tenant_id_professor_id_professors"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id"],
            ["semesters.tenant_id", "semesters.id"],
            name=op.f("fk_external_commitments_tenant_id_semester_id_semesters"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_external_commitments_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_external_commitments")),
    )
    op.create_index(
        "ix_external_commitments_term",
        "external_commitments",
        ["tenant_id", "semester_id", "professor_id", "starts_at"],
        unique=False,
    )
    op.create_table(
        "institutional_policies",
        sa.Column("code", sa.String(length=48), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("campus_id", sa.Uuid(), nullable=True),
        sa.Column("faculty_id", sa.Uuid(), nullable=True),
        sa.Column("department_id", sa.Uuid(), nullable=True),
        sa.Column("program_id", sa.Uuid(), nullable=True),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "num_nonnulls(campus_id, faculty_id, department_id, program_id) <= 1",
            name=op.f("ck_institutional_policies_single_scope"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "campus_id"],
            ["campuses.tenant_id", "campuses.id"],
            name=op.f("fk_institutional_policies_tenant_id_campus_id_campuses"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "department_id"],
            ["departments.tenant_id", "departments.id"],
            name=op.f("fk_institutional_policies_tenant_id_department_id_departments"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "faculty_id"],
            ["faculties.tenant_id", "faculties.id"],
            name=op.f("fk_institutional_policies_tenant_id_faculty_id_faculties"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "program_id"],
            ["academic_programs.tenant_id", "academic_programs.id"],
            name=op.f("fk_institutional_policies_tenant_id_program_id_academic_programs"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_institutional_policies_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_institutional_policies")),
        sa.UniqueConstraint(
            "tenant_id", "code", name=op.f("uq_institutional_policies_tenant_id_code")
        ),
    )
    op.create_table(
        "instructional_weeks",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("calendar_id", sa.Uuid(), nullable=False),
        sa.Column("week_number", sa.Integer(), nullable=False),
        sa.Column("parity", sa.String(length=8), nullable=False),
        sa.Column("starts_on", sa.Date(), nullable=False),
        sa.Column("ends_on", sa.Date(), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "week_number > 0 AND parity IN ('odd','even')", name=op.f("ck_instructional_weeks_week")
        ),
        sa.CheckConstraint("starts_on <= ends_on", name=op.f("ck_instructional_weeks_dates")),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "calendar_id"],
            [
                "instructional_calendars.tenant_id",
                "instructional_calendars.semester_id",
                "instructional_calendars.id",
            ],
            name=op.f(
                "fk_instructional_weeks_tenant_id_semester_id_calendar_id_instructional_calendars"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_instructional_weeks_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_instructional_weeks")),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "calendar_id",
            "id",
            name=op.f("uq_instructional_weeks_tenant_id_semester_id_calendar_id_id"),
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "calendar_id",
            "week_number",
            name=op.f("uq_instructional_weeks_tenant_id_semester_id_calendar_id_week_number"),
        ),
    )
    op.create_table(
        "offerings",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("department_id", sa.Uuid(), nullable=False),
        sa.Column("course_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "course_id"],
            ["courses.tenant_id", "courses.id"],
            name=op.f("fk_offerings_tenant_id_course_id_courses"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "department_id"],
            ["departments.tenant_id", "departments.id"],
            name=op.f("fk_offerings_tenant_id_department_id_departments"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id"],
            ["semesters.tenant_id", "semesters.id"],
            name=op.f("fk_offerings_tenant_id_semester_id_semesters"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_offerings_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_offerings")),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "department_id",
            "code",
            name=op.f("uq_offerings_tenant_id_semester_id_department_id_code"),
        ),
        sa.UniqueConstraint(
            "tenant_id", "semester_id", "id", name=op.f("uq_offerings_tenant_id_semester_id_id")
        ),
    )
    op.create_index(
        "ix_offerings_course", "offerings", ["tenant_id", "semester_id", "course_id"], unique=False
    )
    op.create_table(
        "professor_availability",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("professor_id", sa.Uuid(), nullable=False),
        sa.Column("available", sa.Boolean(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("starts_at < ends_at", name=op.f("ck_professor_availability_interval")),
        sa.ForeignKeyConstraint(
            ["tenant_id", "professor_id"],
            ["professors.tenant_id", "professors.id"],
            name=op.f("fk_professor_availability_tenant_id_professor_id_professors"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id"],
            ["semesters.tenant_id", "semesters.id"],
            name=op.f("fk_professor_availability_tenant_id_semester_id_semesters"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_professor_availability_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_professor_availability")),
    )
    op.create_index(
        "ix_professor_availability_term",
        "professor_availability",
        ["tenant_id", "semester_id", "professor_id", "starts_at"],
        unique=False,
    )
    op.create_table(
        "professor_employments",
        sa.Column("professor_id", sa.Uuid(), nullable=False),
        sa.Column("department_id", sa.Uuid(), nullable=False),
        sa.Column("employment_type_id", sa.Uuid(), nullable=False),
        sa.Column("starts_on", sa.Date(), nullable=False),
        sa.Column("ends_on", sa.Date(), nullable=True),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "ends_on IS NULL OR starts_on <= ends_on", name=op.f("ck_professor_employments_dates")
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "department_id"],
            ["departments.tenant_id", "departments.id"],
            name=op.f("fk_professor_employments_tenant_id_department_id_departments"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "employment_type_id"],
            ["employment_types.tenant_id", "employment_types.id"],
            name=op.f("fk_professor_employments_tenant_id_employment_type_id_employment_types"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "professor_id"],
            ["professors.tenant_id", "professors.id"],
            name=op.f("fk_professor_employments_tenant_id_professor_id_professors"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_professor_employments_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_professor_employments")),
        sa.UniqueConstraint(
            "tenant_id",
            "professor_id",
            "department_id",
            "employment_type_id",
            "starts_on",
            name=op.f(
                "uq_professor_employments_tenant_id_professor_id_department_id_employment_t"
                "ype_id_starts_on"
            ),
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "professor_id",
            "id",
            name=op.f("uq_professor_employments_tenant_id_professor_id_id"),
        ),
    )
    op.create_table(
        "professor_qualifications",
        sa.Column("professor_id", sa.Uuid(), nullable=False),
        sa.Column("course_id", sa.Uuid(), nullable=False),
        sa.Column("component_kind", sa.String(length=16), nullable=False),
        sa.Column("valid_from", sa.Date(), nullable=False),
        sa.Column("valid_until", sa.Date(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("approved_by", sa.Uuid(), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "component_kind IN ('theoretical','practical','laboratory','workshop','hybrid')",
            name=op.f("ck_professor_qualifications_kind"),
        ),
        sa.CheckConstraint(
            "valid_until IS NULL OR valid_from <= valid_until",
            name=op.f("ck_professor_qualifications_dates"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "course_id"],
            ["courses.tenant_id", "courses.id"],
            name=op.f("fk_professor_qualifications_tenant_id_course_id_courses"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "professor_id"],
            ["professors.tenant_id", "professors.id"],
            name=op.f("fk_professor_qualifications_tenant_id_professor_id_professors"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_professor_qualifications_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_professor_qualifications")),
        sa.UniqueConstraint(
            "tenant_id",
            "professor_id",
            "course_id",
            "component_kind",
            "valid_from",
            name=op.f(
                "uq_professor_qualifications_tenant_id_professor_id_course_id_component_kin"
                "d_valid_from"
            ),
        ),
    )
    op.create_table(
        "recurrence_patterns",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("calendar_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "kind IN ('every_week','odd_week','even_week','custom','automatic')",
            name=op.f("ck_recurrence_patterns_kind"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "calendar_id"],
            [
                "instructional_calendars.tenant_id",
                "instructional_calendars.semester_id",
                "instructional_calendars.id",
            ],
            name=op.f(
                "fk_recurrence_patterns_tenant_id_semester_id_calendar_id_instructional_calendars"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_recurrence_patterns_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_recurrence_patterns")),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "calendar_id",
            "code",
            name=op.f("uq_recurrence_patterns_tenant_id_semester_id_calendar_id_code"),
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "calendar_id",
            "id",
            name=op.f("uq_recurrence_patterns_tenant_id_semester_id_calendar_id_id"),
        ),
    )
    op.create_table(
        "resource_availability",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("resource_id", sa.Uuid(), nullable=False),
        sa.Column("available_quantity", sa.Integer(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "available_quantity >= 0", name=op.f("ck_resource_availability_quantity")
        ),
        sa.CheckConstraint("starts_at < ends_at", name=op.f("ck_resource_availability_interval")),
        sa.ForeignKeyConstraint(
            ["tenant_id", "resource_id"],
            ["shared_resources.tenant_id", "shared_resources.id"],
            name=op.f("fk_resource_availability_tenant_id_resource_id_shared_resources"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id"],
            ["semesters.tenant_id", "semesters.id"],
            name=op.f("fk_resource_availability_tenant_id_semester_id_semesters"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_resource_availability_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_resource_availability")),
    )
    op.create_index(
        "ix_resource_availability_term",
        "resource_availability",
        ["tenant_id", "semester_id", "resource_id", "starts_at"],
        unique=False,
    )
    op.create_table(
        "resource_departments",
        sa.Column("resource_id", sa.Uuid(), nullable=False),
        sa.Column("department_id", sa.Uuid(), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "department_id"],
            ["departments.tenant_id", "departments.id"],
            name=op.f("fk_resource_departments_tenant_id_department_id_departments"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "resource_id"],
            ["shared_resources.tenant_id", "shared_resources.id"],
            name=op.f("fk_resource_departments_tenant_id_resource_id_shared_resources"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_resource_departments_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_resource_departments")),
        sa.UniqueConstraint(
            "tenant_id",
            "resource_id",
            "department_id",
            name=op.f("uq_resource_departments_tenant_id_resource_id_department_id"),
        ),
    )
    op.create_table(
        "solver_runs",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("input_snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("configuration_id", sa.Uuid(), nullable=False),
        sa.Column("background_job_id", sa.Uuid(), nullable=False),
        sa.Column("engine_version", sa.String(length=80), nullable=False),
        sa.Column("outcome", sa.String(length=16), nullable=True),
        sa.Column("termination_reason", sa.String(length=80), nullable=True),
        sa.Column("objective_value", sa.Numeric(precision=20, scale=6), nullable=True),
        sa.Column("best_bound", sa.Numeric(precision=20, scale=6), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            (
                "(objective_value IS NULL OR objective_value <> 'NaN') AND (best_bound IS NULL "
                "OR best_bound <> 'NaN')"
            ),
            name=op.f("ck_solver_runs_finite_scores"),
        ),
        sa.CheckConstraint(
            (
                "outcome IS NULL OR outcome IN "
                "('optimal','feasible','infeasible','inconclusive','cancelled','failed')"
            ),
            name=op.f("ck_solver_runs_outcome"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "background_job_id"],
            ["background_jobs.tenant_id", "background_jobs.id"],
            name=op.f("fk_solver_runs_tenant_id_background_job_id_background_jobs"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "input_snapshot_id", "configuration_id"],
            [
                "input_snapshots.tenant_id",
                "input_snapshots.semester_id",
                "input_snapshots.id",
                "input_snapshots.configuration_id",
            ],
            name=op.f(
                "fk_solver_runs_tenant_id_semester_id_input_snapshot_id_configuration_id_in"
                "put_snapshots"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_solver_runs_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_solver_runs")),
        sa.UniqueConstraint(
            "tenant_id",
            "background_job_id",
            name=op.f("uq_solver_runs_tenant_id_background_job_id"),
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "id",
            "input_snapshot_id",
            name=op.f("uq_solver_runs_tenant_id_semester_id_id_input_snapshot_id"),
        ),
    )
    op.create_index(
        "ix_solver_runs_snapshot",
        "solver_runs",
        ["tenant_id", "semester_id", "input_snapshot_id"],
        unique=False,
    )
    op.create_table(
        "space_accessibility",
        sa.Column("space_id", sa.Uuid(), nullable=False),
        sa.Column("feature_id", sa.Uuid(), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "feature_id"],
            ["accessibility_features.tenant_id", "accessibility_features.id"],
            name=op.f("fk_space_accessibility_tenant_id_feature_id_accessibility_features"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "space_id"],
            ["spaces.tenant_id", "spaces.id"],
            name=op.f("fk_space_accessibility_tenant_id_space_id_spaces"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_space_accessibility_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_space_accessibility")),
        sa.UniqueConstraint(
            "tenant_id",
            "space_id",
            "feature_id",
            name=op.f("uq_space_accessibility_tenant_id_space_id_feature_id"),
        ),
    )
    op.create_table(
        "space_availability",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("space_id", sa.Uuid(), nullable=False),
        sa.Column("available", sa.Boolean(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("starts_at < ends_at", name=op.f("ck_space_availability_interval")),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id"],
            ["semesters.tenant_id", "semesters.id"],
            name=op.f("fk_space_availability_tenant_id_semester_id_semesters"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "space_id"],
            ["spaces.tenant_id", "spaces.id"],
            name=op.f("fk_space_availability_tenant_id_space_id_spaces"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_space_availability_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_space_availability")),
    )
    op.create_index(
        "ix_space_availability_window",
        "space_availability",
        ["tenant_id", "semester_id", "space_id", "starts_at"],
        unique=False,
    )
    op.create_table(
        "space_equipment",
        sa.Column("space_id", sa.Uuid(), nullable=False),
        sa.Column("equipment_id", sa.Uuid(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("quantity > 0", name=op.f("ck_space_equipment_quantity")),
        sa.ForeignKeyConstraint(
            ["tenant_id", "equipment_id"],
            ["equipment_types.tenant_id", "equipment_types.id"],
            name=op.f("fk_space_equipment_tenant_id_equipment_id_equipment_types"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "space_id"],
            ["spaces.tenant_id", "spaces.id"],
            name=op.f("fk_space_equipment_tenant_id_space_id_spaces"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_space_equipment_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_space_equipment")),
        sa.UniqueConstraint(
            "tenant_id",
            "space_id",
            "equipment_id",
            name=op.f("uq_space_equipment_tenant_id_space_id_equipment_id"),
        ),
    )
    op.create_table(
        "teaching_preferences",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("professor_id", sa.Uuid(), nullable=False),
        sa.Column("course_id", sa.Uuid(), nullable=True),
        sa.Column("campus_id", sa.Uuid(), nullable=True),
        sa.Column("weekday", sa.Integer(), nullable=True),
        sa.Column("starts_local", sa.Time(), nullable=True),
        sa.Column("ends_local", sa.Time(), nullable=True),
        sa.Column("weight", sa.Integer(), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            (
                "(starts_local IS NULL AND ends_local IS NULL) OR (weekday IS NOT NULL AND "
                "starts_local IS NOT NULL AND ends_local > starts_local AND ends_local IS NOT "
                "NULL)"
            ),
            name=op.f("ck_teaching_preferences_window"),
        ),
        sa.CheckConstraint(
            "num_nonnulls(course_id, campus_id, weekday) > 0",
            name=op.f("ck_teaching_preferences_target"),
        ),
        sa.CheckConstraint(
            "weekday IS NULL OR weekday BETWEEN 1 AND 7",
            name=op.f("ck_teaching_preferences_weekday"),
        ),
        sa.CheckConstraint("weight <> 0", name=op.f("ck_teaching_preferences_weight")),
        sa.ForeignKeyConstraint(
            ["tenant_id", "campus_id"],
            ["campuses.tenant_id", "campuses.id"],
            name=op.f("fk_teaching_preferences_tenant_id_campus_id_campuses"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "course_id"],
            ["courses.tenant_id", "courses.id"],
            name=op.f("fk_teaching_preferences_tenant_id_course_id_courses"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "professor_id"],
            ["professors.tenant_id", "professors.id"],
            name=op.f("fk_teaching_preferences_tenant_id_professor_id_professors"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id"],
            ["semesters.tenant_id", "semesters.id"],
            name=op.f("fk_teaching_preferences_tenant_id_semester_id_semesters"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_teaching_preferences_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_teaching_preferences")),
    )
    op.create_index(
        "ix_teaching_preferences_term",
        "teaching_preferences",
        ["tenant_id", "semester_id", "professor_id"],
        unique=False,
    )
    op.create_table(
        "conflict_reports",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("input_snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("solver_run_id", sa.Uuid(), nullable=True),
        sa.Column("outcome", sa.String(length=20), nullable=False),
        sa.Column("diagnostic_version", sa.String(length=80), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "outcome IN ('proven_conflict','inconclusive','invalid_data')",
            name=op.f("ck_conflict_reports_outcome"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "input_snapshot_id"],
            ["input_snapshots.tenant_id", "input_snapshots.semester_id", "input_snapshots.id"],
            name=op.f(
                "fk_conflict_reports_tenant_id_semester_id_input_snapshot_id_input_snapshots"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "solver_run_id", "input_snapshot_id"],
            [
                "solver_runs.tenant_id",
                "solver_runs.semester_id",
                "solver_runs.id",
                "solver_runs.input_snapshot_id",
            ],
            name=op.f(
                "fk_conflict_reports_tenant_id_semester_id_solver_run_id_input_snapshot_id_"
                "solver_runs"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_conflict_reports_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_conflict_reports")),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "id",
            name=op.f("uq_conflict_reports_tenant_id_semester_id_id"),
        ),
    )
    op.create_index(
        "ix_conflict_reports_input",
        "conflict_reports",
        ["tenant_id", "semester_id", "input_snapshot_id"],
        unique=False,
    )
    op.create_table(
        "elective_groups",
        sa.Column("curriculum_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("minimum_credits", sa.Numeric(precision=7, scale=2), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "minimum_credits >= 0 AND minimum_credits <> 'NaN'",
            name=op.f("ck_elective_groups_minimum_credits"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "curriculum_id"],
            ["curricula.tenant_id", "curricula.id"],
            name=op.f("fk_elective_groups_tenant_id_curriculum_id_curricula"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_elective_groups_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_elective_groups")),
        sa.UniqueConstraint(
            "tenant_id",
            "curriculum_id",
            "code",
            name=op.f("uq_elective_groups_tenant_id_curriculum_id_code"),
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "curriculum_id",
            "id",
            name=op.f("uq_elective_groups_tenant_id_curriculum_id_id"),
        ),
    )
    op.create_table(
        "entry_cohorts",
        sa.Column("curriculum_id", sa.Uuid(), nullable=False),
        sa.Column("entry_year_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "curriculum_id"],
            ["curricula.tenant_id", "curricula.id"],
            name=op.f("fk_entry_cohorts_tenant_id_curriculum_id_curricula"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "entry_year_id"],
            ["academic_years.tenant_id", "academic_years.id"],
            name=op.f("fk_entry_cohorts_tenant_id_entry_year_id_academic_years"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_entry_cohorts_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_entry_cohorts")),
        sa.UniqueConstraint(
            "tenant_id",
            "curriculum_id",
            "entry_year_id",
            "code",
            name=op.f("uq_entry_cohorts_tenant_id_curriculum_id_entry_year_id_code"),
        ),
    )
    op.create_table(
        "instructional_days",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("calendar_id", sa.Uuid(), nullable=False),
        sa.Column("week_id", sa.Uuid(), nullable=False),
        sa.Column("academic_date", sa.Date(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("makeup_for_date", sa.Date(), nullable=True),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "kind IN ('instructional','holiday','closure','makeup')",
            name=op.f("ck_instructional_days_kind"),
        ),
        sa.CheckConstraint(
            "makeup_for_date IS NULL OR (kind = 'makeup' AND makeup_for_date <> academic_date)",
            name=op.f("ck_instructional_days_makeup"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "calendar_id", "makeup_for_date"],
            [
                "instructional_days.tenant_id",
                "instructional_days.semester_id",
                "instructional_days.calendar_id",
                "instructional_days.academic_date",
            ],
            name=op.f(
                "fk_instructional_days_tenant_id_semester_id_calendar_id_makeup_for_date_in"
                "structional_days"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "calendar_id", "week_id"],
            [
                "instructional_weeks.tenant_id",
                "instructional_weeks.semester_id",
                "instructional_weeks.calendar_id",
                "instructional_weeks.id",
            ],
            name=op.f(
                "fk_instructional_days_tenant_id_semester_id_calendar_id_week_id_instructio"
                "nal_weeks"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_instructional_days_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_instructional_days")),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "calendar_id",
            "academic_date",
            name=op.f("uq_instructional_days_tenant_id_semester_id_calendar_id_academic_date"),
        ),
    )
    op.create_table(
        "offering_cross_lists",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("offering_id", sa.Uuid(), nullable=False),
        sa.Column("course_id", sa.Uuid(), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "course_id"],
            ["courses.tenant_id", "courses.id"],
            name=op.f("fk_offering_cross_lists_tenant_id_course_id_courses"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "offering_id"],
            ["offerings.tenant_id", "offerings.semester_id", "offerings.id"],
            name=op.f("fk_offering_cross_lists_tenant_id_semester_id_offering_id_offerings"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_offering_cross_lists_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_offering_cross_lists")),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "offering_id",
            "course_id",
            name=op.f("uq_offering_cross_lists_tenant_id_semester_id_offering_id_course_id"),
        ),
    )
    op.create_table(
        "offering_departments",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("offering_id", sa.Uuid(), nullable=False),
        sa.Column("department_id", sa.Uuid(), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "department_id"],
            ["departments.tenant_id", "departments.id"],
            name=op.f("fk_offering_departments_tenant_id_department_id_departments"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "offering_id"],
            ["offerings.tenant_id", "offerings.semester_id", "offerings.id"],
            name=op.f("fk_offering_departments_tenant_id_semester_id_offering_id_offerings"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_offering_departments_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_offering_departments")),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "offering_id",
            "department_id",
            name=op.f("uq_offering_departments_tenant_id_semester_id_offering_id_department_id"),
        ),
    )
    op.create_table(
        "policy_versions",
        sa.Column("policy_id", sa.Uuid(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("effective_on", sa.Date(), nullable=False),
        sa.Column("effective_until", sa.Date(), nullable=True),
        sa.Column("provenance", sa.Text(), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_by", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "(approved_at IS NULL) = (approved_by IS NULL)",
            name=op.f("ck_policy_versions_approval_pair"),
        ),
        sa.CheckConstraint(
            "effective_until IS NULL OR effective_on <= effective_until",
            name=op.f("ck_policy_versions_dates"),
        ),
        sa.CheckConstraint("revision > 0", name=op.f("ck_policy_versions_revision")),
        sa.ForeignKeyConstraint(
            ["tenant_id", "policy_id"],
            ["institutional_policies.tenant_id", "institutional_policies.id"],
            name=op.f("fk_policy_versions_tenant_id_policy_id_institutional_policies"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_policy_versions_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_policy_versions")),
        sa.UniqueConstraint(
            "tenant_id",
            "policy_id",
            "revision",
            name=op.f("uq_policy_versions_tenant_id_policy_id_revision"),
        ),
    )
    op.create_table(
        "recurrence_candidates",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("calendar_id", sa.Uuid(), nullable=False),
        sa.Column("automatic_pattern_id", sa.Uuid(), nullable=False),
        sa.Column("candidate_pattern_id", sa.Uuid(), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "automatic_pattern_id <> candidate_pattern_id",
            name=op.f("ck_recurrence_candidates_different_patterns"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "calendar_id", "automatic_pattern_id"],
            [
                "recurrence_patterns.tenant_id",
                "recurrence_patterns.semester_id",
                "recurrence_patterns.calendar_id",
                "recurrence_patterns.id",
            ],
            name=op.f(
                "fk_recurrence_candidates_tenant_id_semester_id_calendar_id_automatic_patte"
                "rn_id_recurrence_patterns"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "calendar_id", "candidate_pattern_id"],
            [
                "recurrence_patterns.tenant_id",
                "recurrence_patterns.semester_id",
                "recurrence_patterns.calendar_id",
                "recurrence_patterns.id",
            ],
            name=op.f(
                "fk_recurrence_candidates_tenant_id_semester_id_calendar_id_candidate_patte"
                "rn_id_recurrence_patterns"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_recurrence_candidates_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_recurrence_candidates")),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "automatic_pattern_id",
            "candidate_pattern_id",
            name=op.f(
                "uq_recurrence_candidates_tenant_id_semester_id_automatic_pattern_id_candid"
                "ate_pattern_id"
            ),
        ),
    )
    op.create_table(
        "recurrence_weeks",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("calendar_id", sa.Uuid(), nullable=False),
        sa.Column("pattern_id", sa.Uuid(), nullable=False),
        sa.Column("week_id", sa.Uuid(), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "calendar_id", "pattern_id"],
            [
                "recurrence_patterns.tenant_id",
                "recurrence_patterns.semester_id",
                "recurrence_patterns.calendar_id",
                "recurrence_patterns.id",
            ],
            name=op.f(
                "fk_recurrence_weeks_tenant_id_semester_id_calendar_id_pattern_id_recurrenc"
                "e_patterns"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "calendar_id", "week_id"],
            [
                "instructional_weeks.tenant_id",
                "instructional_weeks.semester_id",
                "instructional_weeks.calendar_id",
                "instructional_weeks.id",
            ],
            name=op.f(
                "fk_recurrence_weeks_tenant_id_semester_id_calendar_id_week_id_instructional_weeks"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_recurrence_weeks_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_recurrence_weeks")),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "pattern_id",
            "week_id",
            name=op.f("uq_recurrence_weeks_tenant_id_semester_id_pattern_id_week_id"),
        ),
    )
    op.create_table(
        "schedule_versions",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("input_snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("solver_run_id", sa.Uuid(), nullable=True),
        sa.Column("parent_id", sa.Uuid(), nullable=True),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=12), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("sealed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "kind IN ('complete','partial','scenario')", name=op.f("ck_schedule_versions_kind")
        ),
        sa.CheckConstraint(
            "revision > 0 AND (parent_id IS NULL OR parent_id <> id)",
            name=op.f("ck_schedule_versions_revision"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "input_snapshot_id"],
            ["input_snapshots.tenant_id", "input_snapshots.semester_id", "input_snapshots.id"],
            name=op.f(
                "fk_schedule_versions_tenant_id_semester_id_input_snapshot_id_input_snapshots"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "parent_id"],
            [
                "schedule_versions.tenant_id",
                "schedule_versions.semester_id",
                "schedule_versions.id",
            ],
            name=op.f("fk_schedule_versions_tenant_id_semester_id_parent_id_schedule_versions"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "solver_run_id", "input_snapshot_id"],
            [
                "solver_runs.tenant_id",
                "solver_runs.semester_id",
                "solver_runs.id",
                "solver_runs.input_snapshot_id",
            ],
            name=op.f(
                "fk_schedule_versions_tenant_id_semester_id_solver_run_id_input_snapshot_id"
                "_solver_runs"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_schedule_versions_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_schedule_versions")),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "id",
            "input_snapshot_id",
            name=op.f("uq_schedule_versions_tenant_id_semester_id_id_input_snapshot_id"),
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "id",
            name=op.f("uq_schedule_versions_tenant_id_semester_id_id"),
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "revision",
            name=op.f("uq_schedule_versions_tenant_id_semester_id_revision"),
        ),
    )
    op.create_table(
        "sections",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("offering_id", sa.Uuid(), nullable=False),
        sa.Column("campus_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("capacity", sa.Integer(), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("capacity > 0", name=op.f("ck_sections_capacity")),
        sa.ForeignKeyConstraint(
            ["tenant_id", "campus_id"],
            ["campuses.tenant_id", "campuses.id"],
            name=op.f("fk_sections_tenant_id_campus_id_campuses"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "offering_id"],
            ["offerings.tenant_id", "offerings.semester_id", "offerings.id"],
            name=op.f("fk_sections_tenant_id_semester_id_offering_id_offerings"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_sections_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_sections")),
        sa.UniqueConstraint(
            "tenant_id", "semester_id", "id", name=op.f("uq_sections_tenant_id_semester_id_id")
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "offering_id",
            "code",
            name=op.f("uq_sections_tenant_id_semester_id_offering_id_code"),
        ),
    )
    op.create_table(
        "audit_events",
        sa.Column("semester_id", sa.Uuid(), nullable=True),
        sa.Column("schedule_version_id", sa.Uuid(), nullable=True),
        sa.Column("input_snapshot_id", sa.Uuid(), nullable=True),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.String(length=80), nullable=False),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "semester_id IS NOT NULL OR num_nonnulls(schedule_version_id, input_snapshot_id) = 0",
            name=op.f("ck_audit_events_term_required"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "input_snapshot_id"],
            ["input_snapshots.tenant_id", "input_snapshots.semester_id", "input_snapshots.id"],
            name=op.f("fk_audit_events_tenant_id_semester_id_input_snapshot_id_input_snapshots"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "schedule_version_id"],
            [
                "schedule_versions.tenant_id",
                "schedule_versions.semester_id",
                "schedule_versions.id",
            ],
            name=op.f(
                "fk_audit_events_tenant_id_semester_id_schedule_version_id_schedule_versions"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id"],
            ["semesters.tenant_id", "semesters.id"],
            name=op.f("fk_audit_events_tenant_id_semester_id_semesters"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_audit_events_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_audit_events")),
    )
    op.create_index(
        "ix_audit_events_term",
        "audit_events",
        ["tenant_id", "semester_id", "created_at"],
        unique=False,
    )
    op.create_table(
        "curriculum_courses",
        sa.Column("curriculum_id", sa.Uuid(), nullable=False),
        sa.Column("course_id", sa.Uuid(), nullable=False),
        sa.Column("elective_group_id", sa.Uuid(), nullable=True),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "course_id"],
            ["courses.tenant_id", "courses.id"],
            name=op.f("fk_curriculum_courses_tenant_id_course_id_courses"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "curriculum_id", "elective_group_id"],
            ["elective_groups.tenant_id", "elective_groups.curriculum_id", "elective_groups.id"],
            name=op.f(
                "fk_curriculum_courses_tenant_id_curriculum_id_elective_group_id_elective_groups"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "curriculum_id"],
            ["curricula.tenant_id", "curricula.id"],
            name=op.f("fk_curriculum_courses_tenant_id_curriculum_id_curricula"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_curriculum_courses_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_curriculum_courses")),
        sa.UniqueConstraint(
            "tenant_id",
            "curriculum_id",
            "course_id",
            "elective_group_id",
            name=op.f("uq_curriculum_courses_tenant_id_curriculum_id_course_id_elective_group_id"),
            postgresql_nulls_not_distinct=True,
        ),
    )
    op.create_table(
        "scenario_snapshots",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("base_snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("scenario_input_id", sa.Uuid(), nullable=False),
        sa.Column("base_schedule_id", sa.Uuid(), nullable=True),
        sa.Column("code", sa.String(length=48), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("revision > 0", name=op.f("ck_scenario_snapshots_revision")),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "base_schedule_id", "base_snapshot_id"],
            [
                "schedule_versions.tenant_id",
                "schedule_versions.semester_id",
                "schedule_versions.id",
                "schedule_versions.input_snapshot_id",
            ],
            name=op.f(
                "fk_scenario_snapshots_tenant_id_semester_id_base_schedule_id_base_snapshot"
                "_id_schedule_versions"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "base_snapshot_id"],
            ["input_snapshots.tenant_id", "input_snapshots.semester_id", "input_snapshots.id"],
            name=op.f(
                "fk_scenario_snapshots_tenant_id_semester_id_base_snapshot_id_input_snapshots"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "scenario_input_id"],
            ["input_snapshots.tenant_id", "input_snapshots.semester_id", "input_snapshots.id"],
            name=op.f(
                "fk_scenario_snapshots_tenant_id_semester_id_scenario_input_id_input_snapshots"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_scenario_snapshots_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_scenario_snapshots")),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "code",
            "revision",
            name=op.f("uq_scenario_snapshots_tenant_id_semester_id_code_revision"),
        ),
    )
    op.create_table(
        "schedule_approvals",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("schedule_version_id", sa.Uuid(), nullable=False),
        sa.Column("stage", sa.String(length=48), nullable=False),
        sa.Column("reviewer_id", sa.Uuid(), nullable=False),
        sa.Column("approved", sa.Boolean(), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "schedule_version_id"],
            [
                "schedule_versions.tenant_id",
                "schedule_versions.semester_id",
                "schedule_versions.id",
            ],
            name=op.f(
                "fk_schedule_approvals_tenant_id_semester_id_schedule_version_id_schedule_versions"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_schedule_approvals_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_schedule_approvals")),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "schedule_version_id",
            "id",
            "approved",
            name=op.f(
                "uq_schedule_approvals_tenant_id_semester_id_schedule_version_id_id_approved"
            ),
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "schedule_version_id",
            "stage",
            "reviewer_id",
            name=op.f(
                "uq_schedule_approvals_tenant_id_semester_id_schedule_version_id_stage_reviewer_id"
            ),
        ),
    )
    op.create_table(
        "scheduling_constraints",
        sa.Column("policy_version_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("rule_key", sa.String(length=80), nullable=False),
        sa.Column("severity", sa.String(length=8), nullable=False),
        sa.Column("weight", sa.Numeric(precision=12, scale=4), nullable=True),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            (
                "(severity = 'hard' AND weight IS NULL) OR (severity = 'soft' AND weight IS NOT"
                " NULL AND weight > 0 AND weight <> 'NaN')"
            ),
            name=op.f("ck_scheduling_constraints_severity_weight"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "policy_version_id"],
            ["policy_versions.tenant_id", "policy_versions.id"],
            name=op.f("fk_scheduling_constraints_tenant_id_policy_version_id_policy_versions"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_scheduling_constraints_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_scheduling_constraints")),
        sa.UniqueConstraint(
            "tenant_id",
            "policy_version_id",
            "code",
            name=op.f("uq_scheduling_constraints_tenant_id_policy_version_id_code"),
        ),
    )
    op.create_table(
        "session_components",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("section_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("modality", sa.String(length=16), nullable=False),
        sa.Column("required_contact_minutes", sa.Integer(), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "kind IN ('theoretical','practical','laboratory','workshop','hybrid')",
            name=op.f("ck_session_components_kind"),
        ),
        sa.CheckConstraint(
            "modality IN ('onsite','online','hybrid')", name=op.f("ck_session_components_modality")
        ),
        sa.CheckConstraint(
            "required_contact_minutes > 0", name=op.f("ck_session_components_contact_minutes")
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "section_id"],
            ["sections.tenant_id", "sections.semester_id", "sections.id"],
            name=op.f("fk_session_components_tenant_id_semester_id_section_id_sections"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_session_components_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_session_components")),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "id",
            name=op.f("uq_session_components_tenant_id_semester_id_id"),
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "section_id",
            "code",
            name=op.f("uq_session_components_tenant_id_semester_id_section_id_code"),
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "section_id",
            "id",
            name=op.f("uq_session_components_tenant_id_semester_id_section_id_id"),
        ),
    )
    op.create_table(
        "student_groups",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("entry_cohort_id", sa.Uuid(), nullable=True),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "entry_cohort_id"],
            ["entry_cohorts.tenant_id", "entry_cohorts.id"],
            name=op.f("fk_student_groups_tenant_id_entry_cohort_id_entry_cohorts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id"],
            ["semesters.tenant_id", "semesters.id"],
            name=op.f("fk_student_groups_tenant_id_semester_id_semesters"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_student_groups_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_student_groups")),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "code",
            name=op.f("uq_student_groups_tenant_id_semester_id_code"),
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "id",
            name=op.f("uq_student_groups_tenant_id_semester_id_id"),
        ),
    )
    op.create_table(
        "students",
        sa.Column("entry_cohort_id", sa.Uuid(), nullable=False),
        sa.Column("student_number", sa.String(length=48), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "entry_cohort_id"],
            ["entry_cohorts.tenant_id", "entry_cohorts.id"],
            name=op.f("fk_students_tenant_id_entry_cohort_id_entry_cohorts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_students_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_students")),
        sa.UniqueConstraint(
            "tenant_id", "student_number", name=op.f("uq_students_tenant_id_student_number")
        ),
    )
    op.create_table(
        "validation_reports",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("schedule_version_id", sa.Uuid(), nullable=False),
        sa.Column("validator_version", sa.String(length=80), nullable=False),
        sa.Column("passed", sa.Boolean(), nullable=False),
        sa.Column("violation_count", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "violation_count >= 0 AND (NOT passed OR violation_count = 0)",
            name=op.f("ck_validation_reports_violations"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "schedule_version_id"],
            [
                "schedule_versions.tenant_id",
                "schedule_versions.semester_id",
                "schedule_versions.id",
            ],
            name=op.f(
                "fk_validation_reports_tenant_id_semester_id_schedule_version_id_schedule_versions"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_validation_reports_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_validation_reports")),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "id",
            name=op.f("uq_validation_reports_tenant_id_semester_id_id"),
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "schedule_version_id",
            "id",
            "passed",
            name=op.f("uq_validation_reports_tenant_id_semester_id_schedule_version_id_id_passed"),
        ),
    )
    op.create_index(
        "ix_validation_reports_schedule",
        "validation_reports",
        ["tenant_id", "semester_id", "schedule_version_id"],
        unique=False,
    )
    op.create_table(
        "workload_policies",
        sa.Column("policy_version_id", sa.Uuid(), nullable=False),
        sa.Column("employment_type_id", sa.Uuid(), nullable=False),
        sa.Column("period", sa.String(length=16), nullable=False),
        sa.Column("minimum_credits", sa.Numeric(precision=9, scale=3), nullable=False),
        sa.Column("maximum_credits", sa.Numeric(precision=9, scale=3), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            (
                "minimum_credits >= 0 AND minimum_credits <= maximum_credits AND "
                "maximum_credits <> 'NaN'"
            ),
            name=op.f("ck_workload_policies_credits"),
        ),
        sa.CheckConstraint(
            "period IN ('semester','academic_year')", name=op.f("ck_workload_policies_period")
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "employment_type_id"],
            ["employment_types.tenant_id", "employment_types.id"],
            name=op.f("fk_workload_policies_tenant_id_employment_type_id_employment_types"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "policy_version_id"],
            ["policy_versions.tenant_id", "policy_versions.id"],
            name=op.f("fk_workload_policies_tenant_id_policy_version_id_policy_versions"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_workload_policies_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_workload_policies")),
        sa.UniqueConstraint(
            "tenant_id",
            "policy_version_id",
            "employment_type_id",
            "period",
            name=op.f("uq_workload_policies_tenant_id_policy_version_id_employment_type_id_period"),
        ),
    )
    op.create_table(
        "component_accessibility",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("component_id", sa.Uuid(), nullable=False),
        sa.Column("feature_id", sa.Uuid(), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "feature_id"],
            ["accessibility_features.tenant_id", "accessibility_features.id"],
            name=op.f("fk_component_accessibility_tenant_id_feature_id_accessibility_features"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "component_id"],
            [
                "session_components.tenant_id",
                "session_components.semester_id",
                "session_components.id",
            ],
            name=op.f(
                "fk_component_accessibility_tenant_id_semester_id_component_id_session_components"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_component_accessibility_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_component_accessibility")),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "component_id",
            "feature_id",
            name=op.f("uq_component_accessibility_tenant_id_semester_id_component_id_feature_id"),
        ),
    )
    op.create_table(
        "component_equipment",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("component_id", sa.Uuid(), nullable=False),
        sa.Column("equipment_id", sa.Uuid(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("quantity > 0", name=op.f("ck_component_equipment_quantity")),
        sa.ForeignKeyConstraint(
            ["tenant_id", "equipment_id"],
            ["equipment_types.tenant_id", "equipment_types.id"],
            name=op.f("fk_component_equipment_tenant_id_equipment_id_equipment_types"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "component_id"],
            [
                "session_components.tenant_id",
                "session_components.semester_id",
                "session_components.id",
            ],
            name=op.f(
                "fk_component_equipment_tenant_id_semester_id_component_id_session_components"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_component_equipment_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_component_equipment")),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "component_id",
            "equipment_id",
            name=op.f("uq_component_equipment_tenant_id_semester_id_component_id_equipment_id"),
        ),
    )
    op.create_table(
        "component_instructors",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("component_id", sa.Uuid(), nullable=False),
        sa.Column("professor_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(length=12), nullable=False),
        sa.Column("teaching_share", sa.Numeric(precision=7, scale=6), nullable=False),
        sa.Column("approved_by", sa.Uuid(), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "role IN ('lead','co_teacher')", name=op.f("ck_component_instructors_role")
        ),
        sa.CheckConstraint(
            "teaching_share > 0 AND teaching_share <= 1",
            name=op.f("ck_component_instructors_share"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "professor_id"],
            ["professors.tenant_id", "professors.id"],
            name=op.f("fk_component_instructors_tenant_id_professor_id_professors"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "component_id"],
            [
                "session_components.tenant_id",
                "session_components.semester_id",
                "session_components.id",
            ],
            name=op.f(
                "fk_component_instructors_tenant_id_semester_id_component_id_session_components"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_component_instructors_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_component_instructors")),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "component_id",
            "professor_id",
            name=op.f("uq_component_instructors_tenant_id_semester_id_component_id_professor_id"),
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "professor_id",
            "id",
            name=op.f("uq_component_instructors_tenant_id_semester_id_professor_id_id"),
        ),
    )
    op.create_index(
        "ix_component_instructors_professor",
        "component_instructors",
        ["tenant_id", "semester_id", "professor_id"],
        unique=False,
    )
    op.create_table(
        "component_recurrences",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("calendar_id", sa.Uuid(), nullable=False),
        sa.Column("component_id", sa.Uuid(), nullable=False),
        sa.Column("pattern_id", sa.Uuid(), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "calendar_id", "pattern_id"],
            [
                "recurrence_patterns.tenant_id",
                "recurrence_patterns.semester_id",
                "recurrence_patterns.calendar_id",
                "recurrence_patterns.id",
            ],
            name=op.f(
                "fk_component_recurrences_tenant_id_semester_id_calendar_id_pattern_id_recu"
                "rrence_patterns"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "component_id"],
            [
                "session_components.tenant_id",
                "session_components.semester_id",
                "session_components.id",
            ],
            name=op.f(
                "fk_component_recurrences_tenant_id_semester_id_component_id_session_components"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_component_recurrences_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_component_recurrences")),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "calendar_id",
            "component_id",
            name=op.f("uq_component_recurrences_tenant_id_semester_id_calendar_id_component_id"),
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "component_id",
            name=op.f("uq_component_recurrences_tenant_id_semester_id_component_id"),
        ),
    )
    op.create_table(
        "component_resources",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("component_id", sa.Uuid(), nullable=False),
        sa.Column("resource_id", sa.Uuid(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("quantity > 0", name=op.f("ck_component_resources_quantity")),
        sa.ForeignKeyConstraint(
            ["tenant_id", "resource_id"],
            ["shared_resources.tenant_id", "shared_resources.id"],
            name=op.f("fk_component_resources_tenant_id_resource_id_shared_resources"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "component_id"],
            [
                "session_components.tenant_id",
                "session_components.semester_id",
                "session_components.id",
            ],
            name=op.f(
                "fk_component_resources_tenant_id_semester_id_component_id_session_components"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_component_resources_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_component_resources")),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "component_id",
            "resource_id",
            name=op.f("uq_component_resources_tenant_id_semester_id_component_id_resource_id"),
        ),
    )
    op.create_table(
        "constraint_parameters",
        sa.Column("constraint_id", sa.Uuid(), nullable=False),
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("number_value", sa.Numeric(precision=16, scale=6), nullable=True),
        sa.Column("text_value", sa.Text(), nullable=True),
        sa.Column("boolean_value", sa.Boolean(), nullable=True),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            (
                "num_nonnulls(number_value, text_value, boolean_value) = 1 AND (number_value IS"
                " NULL OR number_value <> 'NaN')"
            ),
            name=op.f("ck_constraint_parameters_single_value"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "constraint_id"],
            ["scheduling_constraints.tenant_id", "scheduling_constraints.id"],
            name=op.f("fk_constraint_parameters_tenant_id_constraint_id_scheduling_constraints"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_constraint_parameters_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_constraint_parameters")),
        sa.UniqueConstraint(
            "tenant_id",
            "constraint_id",
            "key",
            name=op.f("uq_constraint_parameters_tenant_id_constraint_id_key"),
        ),
    )
    op.create_table(
        "group_members",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("group_id", sa.Uuid(), nullable=False),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "group_id"],
            ["student_groups.tenant_id", "student_groups.semester_id", "student_groups.id"],
            name=op.f("fk_group_members_tenant_id_semester_id_group_id_student_groups"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "student_id"],
            ["students.tenant_id", "students.id"],
            name=op.f("fk_group_members_tenant_id_student_id_students"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_group_members_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_group_members")),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "group_id",
            "student_id",
            name=op.f("uq_group_members_tenant_id_semester_id_group_id_student_id"),
        ),
    )
    op.create_index(
        "ix_group_members_student",
        "group_members",
        ["tenant_id", "semester_id", "student_id"],
        unique=False,
    )
    op.create_table(
        "publication_records",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("schedule_version_id", sa.Uuid(), nullable=False),
        sa.Column("validation_report_id", sa.Uuid(), nullable=False),
        sa.Column("validation_passed", sa.Boolean(), nullable=False),
        sa.Column("approval_id", sa.Uuid(), nullable=False),
        sa.Column("approval_granted", sa.Boolean(), nullable=False),
        sa.Column("supersedes_id", sa.Uuid(), nullable=True),
        sa.Column("published_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "supersedes_id IS NULL OR supersedes_id <> id",
            name=op.f("ck_publication_records_different_publication"),
        ),
        sa.CheckConstraint(
            "validation_passed AND approval_granted",
            name=op.f("ck_publication_records_evidence_required"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "schedule_version_id", "approval_id", "approval_granted"],
            [
                "schedule_approvals.tenant_id",
                "schedule_approvals.semester_id",
                "schedule_approvals.schedule_version_id",
                "schedule_approvals.id",
                "schedule_approvals.approved",
            ],
            name=op.f(
                "fk_publication_records_tenant_id_semester_id_schedule_version_id_approval_"
                "id_approval_granted_schedule_approvals"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            [
                "tenant_id",
                "semester_id",
                "schedule_version_id",
                "validation_report_id",
                "validation_passed",
            ],
            [
                "validation_reports.tenant_id",
                "validation_reports.semester_id",
                "validation_reports.schedule_version_id",
                "validation_reports.id",
                "validation_reports.passed",
            ],
            name=op.f(
                "fk_publication_records_tenant_id_semester_id_schedule_version_id_validatio"
                "n_report_id_validation_passed_validation_reports"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "supersedes_id"],
            [
                "publication_records.tenant_id",
                "publication_records.semester_id",
                "publication_records.id",
            ],
            name=op.f(
                "fk_publication_records_tenant_id_semester_id_supersedes_id_publication_records"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_publication_records_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_publication_records")),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "id",
            name=op.f("uq_publication_records_tenant_id_semester_id_id"),
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "schedule_version_id",
            name=op.f("uq_publication_records_tenant_id_semester_id_schedule_version_id"),
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "supersedes_id",
            name=op.f("uq_publication_records_tenant_id_semester_id_supersedes_id"),
            postgresql_nulls_not_distinct=True,
        ),
    )
    op.create_table(
        "recommendations",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("conflict_report_id", sa.Uuid(), nullable=False),
        sa.Column("witness_version_id", sa.Uuid(), nullable=True),
        sa.Column("validation_report_id", sa.Uuid(), nullable=True),
        sa.Column("validation_passed", sa.Boolean(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("rank", sa.Integer(), nullable=False),
        sa.Column("cost", sa.Numeric(precision=14, scale=4), nullable=False),
        sa.Column("proof_summary", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            (
                "(status = 'unverified' AND num_nonnulls(witness_version_id, "
                "validation_report_id, validation_passed) = 0) OR (status IN "
                "('verified','proven_minimum') AND witness_version_id IS NOT NULL AND "
                "validation_report_id IS NOT NULL AND validation_passed IS TRUE)"
            ),
            name=op.f("ck_recommendations_verification"),
        ),
        sa.CheckConstraint(
            "rank > 0 AND cost >= 0 AND cost <> 'NaN'", name=op.f("ck_recommendations_ranking")
        ),
        sa.CheckConstraint(
            "status <> 'proven_minimum' OR proof_summary IS NOT NULL",
            name=op.f("ck_recommendations_proof"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "conflict_report_id"],
            ["conflict_reports.tenant_id", "conflict_reports.semester_id", "conflict_reports.id"],
            name=op.f(
                "fk_recommendations_tenant_id_semester_id_conflict_report_id_conflict_reports"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            [
                "tenant_id",
                "semester_id",
                "witness_version_id",
                "validation_report_id",
                "validation_passed",
            ],
            [
                "validation_reports.tenant_id",
                "validation_reports.semester_id",
                "validation_reports.schedule_version_id",
                "validation_reports.id",
                "validation_reports.passed",
            ],
            name=op.f(
                "fk_recommendations_tenant_id_semester_id_witness_version_id_validation_rep"
                "ort_id_validation_passed_validation_reports"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "witness_version_id"],
            [
                "schedule_versions.tenant_id",
                "schedule_versions.semester_id",
                "schedule_versions.id",
            ],
            name=op.f(
                "fk_recommendations_tenant_id_semester_id_witness_version_id_schedule_versions"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_recommendations_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_recommendations")),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "conflict_report_id",
            "rank",
            name=op.f("uq_recommendations_tenant_id_semester_id_conflict_report_id_rank"),
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "id",
            name=op.f("uq_recommendations_tenant_id_semester_id_id"),
        ),
    )
    op.create_table(
        "section_enrollments",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("section_id", sa.Uuid(), nullable=False),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "status IN ('enrolled','waitlisted','withdrawn')",
            name=op.f("ck_section_enrollments_status"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "section_id"],
            ["sections.tenant_id", "sections.semester_id", "sections.id"],
            name=op.f("fk_section_enrollments_tenant_id_semester_id_section_id_sections"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "student_id"],
            ["students.tenant_id", "students.id"],
            name=op.f("fk_section_enrollments_tenant_id_student_id_students"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_section_enrollments_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_section_enrollments")),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "section_id",
            "student_id",
            name=op.f("uq_section_enrollments_tenant_id_semester_id_section_id_student_id"),
        ),
    )
    op.create_index(
        "ix_section_enrollments_student",
        "section_enrollments",
        ["tenant_id", "semester_id", "student_id"],
        unique=False,
    )
    op.create_table(
        "student_subgroups",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("group_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "group_id"],
            ["student_groups.tenant_id", "student_groups.semester_id", "student_groups.id"],
            name=op.f("fk_student_subgroups_tenant_id_semester_id_group_id_student_groups"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_student_subgroups_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_student_subgroups")),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "group_id",
            "code",
            name=op.f("uq_student_subgroups_tenant_id_semester_id_group_id_code"),
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "group_id",
            "id",
            name=op.f("uq_student_subgroups_tenant_id_semester_id_group_id_id"),
        ),
    )
    op.create_table(
        "component_audiences",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("component_id", sa.Uuid(), nullable=False),
        sa.Column("group_id", sa.Uuid(), nullable=False),
        sa.Column("subgroup_id", sa.Uuid(), nullable=True),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "component_id"],
            [
                "session_components.tenant_id",
                "session_components.semester_id",
                "session_components.id",
            ],
            name=op.f(
                "fk_component_audiences_tenant_id_semester_id_component_id_session_components"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "group_id", "subgroup_id"],
            [
                "student_subgroups.tenant_id",
                "student_subgroups.semester_id",
                "student_subgroups.group_id",
                "student_subgroups.id",
            ],
            name=op.f(
                "fk_component_audiences_tenant_id_semester_id_group_id_subgroup_id_student_"
                "subgroups"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "group_id"],
            ["student_groups.tenant_id", "student_groups.semester_id", "student_groups.id"],
            name=op.f("fk_component_audiences_tenant_id_semester_id_group_id_student_groups"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_component_audiences_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_component_audiences")),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "component_id",
            "group_id",
            "subgroup_id",
            name=op.f(
                "uq_component_audiences_tenant_id_semester_id_component_id_group_id_subgroup_id"
            ),
            postgresql_nulls_not_distinct=True,
        ),
    )
    op.create_table(
        "subgroup_members",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("group_id", sa.Uuid(), nullable=False),
        sa.Column("subgroup_id", sa.Uuid(), nullable=False),
        sa.Column("student_id", sa.Uuid(), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "group_id", "student_id"],
            [
                "group_members.tenant_id",
                "group_members.semester_id",
                "group_members.group_id",
                "group_members.student_id",
            ],
            name=op.f(
                "fk_subgroup_members_tenant_id_semester_id_group_id_student_id_group_members"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "group_id", "subgroup_id"],
            [
                "student_subgroups.tenant_id",
                "student_subgroups.semester_id",
                "student_subgroups.group_id",
                "student_subgroups.id",
            ],
            name=op.f(
                "fk_subgroup_members_tenant_id_semester_id_group_id_subgroup_id_student_subgroups"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_subgroup_members_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_subgroup_members")),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "subgroup_id",
            "student_id",
            name=op.f("uq_subgroup_members_tenant_id_semester_id_subgroup_id_student_id"),
        ),
    )
    op.create_table(
        "teaching_credit_allocations",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("instructor_id", sa.Uuid(), nullable=False),
        sa.Column("professor_id", sa.Uuid(), nullable=False),
        sa.Column("employment_id", sa.Uuid(), nullable=False),
        sa.Column("workload_policy_id", sa.Uuid(), nullable=False),
        sa.Column("workload_credits", sa.Numeric(precision=9, scale=3), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "workload_credits >= 0 AND workload_credits <> 'NaN'",
            name=op.f("ck_teaching_credit_allocations_credits"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "professor_id", "employment_id"],
            [
                "professor_employments.tenant_id",
                "professor_employments.professor_id",
                "professor_employments.id",
            ],
            name=op.f(
                "fk_teaching_credit_allocations_tenant_id_professor_id_employment_id_profes"
                "sor_employments"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "professor_id"],
            ["professors.tenant_id", "professors.id"],
            name=op.f("fk_teaching_credit_allocations_tenant_id_professor_id_professors"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "professor_id", "instructor_id"],
            [
                "component_instructors.tenant_id",
                "component_instructors.semester_id",
                "component_instructors.professor_id",
                "component_instructors.id",
            ],
            name=op.f(
                "fk_teaching_credit_allocations_tenant_id_semester_id_professor_id_instruct"
                "or_id_component_instructors"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "workload_policy_id"],
            ["workload_policies.tenant_id", "workload_policies.id"],
            name=op.f(
                "fk_teaching_credit_allocations_tenant_id_workload_policy_id_workload_policies"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_teaching_credit_allocations_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_teaching_credit_allocations")),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "instructor_id",
            "employment_id",
            "workload_policy_id",
            name=op.f(
                "uq_teaching_credit_allocations_tenant_id_semester_id_instructor_id_employm"
                "ent_id_workload_policy_id"
            ),
        ),
    )
    op.create_table(
        "teaching_occurrences",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("calendar_id", sa.Uuid(), nullable=False),
        sa.Column("component_id", sa.Uuid(), nullable=False),
        sa.Column("academic_date", sa.Date(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("contact_minutes", sa.Integer(), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "sequence > 0 AND contact_minutes > 0",
            name=op.f("ck_teaching_occurrences_sequence_and_minutes"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "calendar_id", "academic_date"],
            [
                "instructional_days.tenant_id",
                "instructional_days.semester_id",
                "instructional_days.calendar_id",
                "instructional_days.academic_date",
            ],
            name=op.f(
                "fk_teaching_occurrences_tenant_id_semester_id_calendar_id_academic_date_in"
                "structional_days"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "calendar_id", "component_id"],
            [
                "component_recurrences.tenant_id",
                "component_recurrences.semester_id",
                "component_recurrences.calendar_id",
                "component_recurrences.component_id",
            ],
            name=op.f(
                "fk_teaching_occurrences_tenant_id_semester_id_calendar_id_component_id_com"
                "ponent_recurrences"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_teaching_occurrences_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_teaching_occurrences")),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "component_id",
            "id",
            name=op.f("uq_teaching_occurrences_tenant_id_semester_id_component_id_id"),
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "component_id",
            "sequence",
            name=op.f("uq_teaching_occurrences_tenant_id_semester_id_component_id_sequence"),
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "id",
            name=op.f("uq_teaching_occurrences_tenant_id_semester_id_id"),
        ),
    )
    op.create_index(
        "ix_teaching_occurrence_date",
        "teaching_occurrences",
        ["tenant_id", "semester_id", "academic_date"],
        unique=False,
    )
    op.create_table(
        "conflict_evidence",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("report_id", sa.Uuid(), nullable=False),
        sa.Column("occurrence_id", sa.Uuid(), nullable=True),
        sa.Column("constraint_id", sa.Uuid(), nullable=True),
        sa.Column("professor_id", sa.Uuid(), nullable=True),
        sa.Column("space_id", sa.Uuid(), nullable=True),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("evidence_code", sa.String(length=80), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("sequence > 0", name=op.f("ck_conflict_evidence_sequence")),
        sa.ForeignKeyConstraint(
            ["tenant_id", "constraint_id"],
            ["scheduling_constraints.tenant_id", "scheduling_constraints.id"],
            name=op.f("fk_conflict_evidence_tenant_id_constraint_id_scheduling_constraints"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "professor_id"],
            ["professors.tenant_id", "professors.id"],
            name=op.f("fk_conflict_evidence_tenant_id_professor_id_professors"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "occurrence_id"],
            [
                "teaching_occurrences.tenant_id",
                "teaching_occurrences.semester_id",
                "teaching_occurrences.id",
            ],
            name=op.f(
                "fk_conflict_evidence_tenant_id_semester_id_occurrence_id_teaching_occurrences"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "report_id"],
            ["conflict_reports.tenant_id", "conflict_reports.semester_id", "conflict_reports.id"],
            name=op.f("fk_conflict_evidence_tenant_id_semester_id_report_id_conflict_reports"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "space_id"],
            ["spaces.tenant_id", "spaces.id"],
            name=op.f("fk_conflict_evidence_tenant_id_space_id_spaces"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_conflict_evidence_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_conflict_evidence")),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "report_id",
            "sequence",
            name=op.f("uq_conflict_evidence_tenant_id_semester_id_report_id_sequence"),
        ),
    )
    op.create_table(
        "fixed_assignments",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("occurrence_id", sa.Uuid(), nullable=False),
        sa.Column("space_id", sa.Uuid(), nullable=True),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("approved_by", sa.Uuid(), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "occurrence_id"],
            [
                "teaching_occurrences.tenant_id",
                "teaching_occurrences.semester_id",
                "teaching_occurrences.id",
            ],
            name=op.f(
                "fk_fixed_assignments_tenant_id_semester_id_occurrence_id_teaching_occurrences"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "space_id"],
            ["spaces.tenant_id", "spaces.id"],
            name=op.f("fk_fixed_assignments_tenant_id_space_id_spaces"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_fixed_assignments_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_fixed_assignments")),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "occurrence_id",
            name=op.f("uq_fixed_assignments_tenant_id_semester_id_occurrence_id"),
        ),
    )
    op.create_table(
        "proposed_modifications",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("recommendation_id", sa.Uuid(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=24), nullable=False),
        sa.Column("occurrence_id", sa.Uuid(), nullable=True),
        sa.Column("replacement_professor_id", sa.Uuid(), nullable=True),
        sa.Column("replacement_space_id", sa.Uuid(), nullable=True),
        sa.Column("availability_space_id", sa.Uuid(), nullable=True),
        sa.Column("proposed_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("availability_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("proposed_policy_version_id", sa.Uuid(), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            (
                "(\n                (kind = 'move' AND occurrence_id IS NOT NULL AND"
                "\n                  num_nonnulls(proposed_start, replacement_space_id) >= 1 AND"
                "\n                  num_nonnulls(replacement_professor_id, "
                "availability_space_id, availability_end,\n                               "
                "proposed_policy_version_id) = 0)\n                OR (kind = "
                "'change_instructor' AND occurrence_id IS NOT NULL AND\n                  "
                "replacement_professor_id IS NOT NULL AND\n                  "
                "num_nonnulls(proposed_start, replacement_space_id, availability_space_id,"
                "\n                               availability_end, proposed_policy_version_id) "
                "= 0)\n                OR (kind = 'extend_availability' AND "
                "availability_space_id IS NOT NULL AND\n                  proposed_start IS NOT "
                "NULL AND availability_end IS NOT NULL AND\n                  proposed_start < "
                "availability_end AND\n                  num_nonnulls(occurrence_id, "
                "replacement_space_id, replacement_professor_id,"
                "\n                               proposed_policy_version_id) = 0)"
                "\n                OR (kind = 'policy_revision' AND proposed_policy_version_id "
                "IS NOT NULL AND\n                  num_nonnulls(occurrence_id, "
                "replacement_space_id, replacement_professor_id,"
                "\n                               proposed_start, availability_space_id, "
                "availability_end) = 0)\n            )"
            ),
            name=op.f("ck_proposed_modifications_change_shape"),
        ),
        sa.CheckConstraint("sequence > 0", name=op.f("ck_proposed_modifications_sequence")),
        sa.ForeignKeyConstraint(
            ["tenant_id", "availability_space_id"],
            ["spaces.tenant_id", "spaces.id"],
            name=op.f("fk_proposed_modifications_tenant_id_availability_space_id_spaces"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "proposed_policy_version_id"],
            ["policy_versions.tenant_id", "policy_versions.id"],
            name=op.f(
                "fk_proposed_modifications_tenant_id_proposed_policy_version_id_policy_versions"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "replacement_professor_id"],
            ["professors.tenant_id", "professors.id"],
            name=op.f("fk_proposed_modifications_tenant_id_replacement_professor_id_professors"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "replacement_space_id"],
            ["spaces.tenant_id", "spaces.id"],
            name=op.f("fk_proposed_modifications_tenant_id_replacement_space_id_spaces"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "occurrence_id"],
            [
                "teaching_occurrences.tenant_id",
                "teaching_occurrences.semester_id",
                "teaching_occurrences.id",
            ],
            name=op.f(
                "fk_proposed_modifications_tenant_id_semester_id_occurrence_id_teaching_occurrences"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "recommendation_id"],
            ["recommendations.tenant_id", "recommendations.semester_id", "recommendations.id"],
            name=op.f(
                "fk_proposed_modifications_tenant_id_semester_id_recommendation_id_recommendations"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_proposed_modifications_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_proposed_modifications")),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "recommendation_id",
            "sequence",
            name=op.f("uq_proposed_modifications_tenant_id_semester_id_recommendation_id_sequence"),
        ),
    )
    op.create_table(
        "schedule_assignments",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("schedule_version_id", sa.Uuid(), nullable=False),
        sa.Column("component_id", sa.Uuid(), nullable=False),
        sa.Column("occurrence_id", sa.Uuid(), nullable=False),
        sa.Column("space_id", sa.Uuid(), nullable=True),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("starts_at < ends_at", name=op.f("ck_schedule_assignments_interval")),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "component_id", "occurrence_id"],
            [
                "teaching_occurrences.tenant_id",
                "teaching_occurrences.semester_id",
                "teaching_occurrences.component_id",
                "teaching_occurrences.id",
            ],
            name=op.f(
                "fk_schedule_assignments_tenant_id_semester_id_component_id_occurrence_id_t"
                "eaching_occurrences"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "schedule_version_id"],
            [
                "schedule_versions.tenant_id",
                "schedule_versions.semester_id",
                "schedule_versions.id",
            ],
            name=op.f(
                "fk_schedule_assignments_tenant_id_semester_id_schedule_version_id_schedule"
                "_versions"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "space_id"],
            ["spaces.tenant_id", "spaces.id"],
            name=op.f("fk_schedule_assignments_tenant_id_space_id_spaces"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_schedule_assignments_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_schedule_assignments")),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "occurrence_id",
            "id",
            name=op.f("uq_schedule_assignments_tenant_id_semester_id_occurrence_id_id"),
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "schedule_version_id",
            "component_id",
            "id",
            name=op.f(
                "uq_schedule_assignments_tenant_id_semester_id_schedule_version_id_component_id_id"
            ),
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "schedule_version_id",
            "occurrence_id",
            name=op.f(
                "uq_schedule_assignments_tenant_id_semester_id_schedule_version_id_occurrence_id"
            ),
        ),
    )
    op.create_index(
        "ix_schedule_assignments_space",
        "schedule_assignments",
        ["tenant_id", "semester_id", "space_id", "starts_at"],
        unique=False,
    )
    op.create_table(
        "validation_findings",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("report_id", sa.Uuid(), nullable=False),
        sa.Column("occurrence_id", sa.Uuid(), nullable=True),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("severity", sa.String(length=8), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "sequence > 0 AND severity IN ('error','warning')",
            name=op.f("ck_validation_findings_severity"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "occurrence_id"],
            [
                "teaching_occurrences.tenant_id",
                "teaching_occurrences.semester_id",
                "teaching_occurrences.id",
            ],
            name=op.f(
                "fk_validation_findings_tenant_id_semester_id_occurrence_id_teaching_occurrences"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "report_id"],
            [
                "validation_reports.tenant_id",
                "validation_reports.semester_id",
                "validation_reports.id",
            ],
            name=op.f("fk_validation_findings_tenant_id_semester_id_report_id_validation_reports"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_validation_findings_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_validation_findings")),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "report_id",
            "sequence",
            name=op.f("uq_validation_findings_tenant_id_semester_id_report_id_sequence"),
        ),
    )
    op.create_table(
        "assignment_instructors",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("schedule_version_id", sa.Uuid(), nullable=False),
        sa.Column("component_id", sa.Uuid(), nullable=False),
        sa.Column("assignment_id", sa.Uuid(), nullable=False),
        sa.Column("professor_id", sa.Uuid(), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "component_id", "professor_id"],
            [
                "component_instructors.tenant_id",
                "component_instructors.semester_id",
                "component_instructors.component_id",
                "component_instructors.professor_id",
            ],
            name=op.f(
                "fk_assignment_instructors_tenant_id_semester_id_component_id_professor_id_"
                "component_instructors"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "schedule_version_id", "component_id", "assignment_id"],
            [
                "schedule_assignments.tenant_id",
                "schedule_assignments.semester_id",
                "schedule_assignments.schedule_version_id",
                "schedule_assignments.component_id",
                "schedule_assignments.id",
            ],
            name=op.f(
                "fk_assignment_instructors_tenant_id_semester_id_schedule_version_id_compon"
                "ent_id_assignment_id_schedule_assignments"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_assignment_instructors_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_assignment_instructors")),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "assignment_id",
            "professor_id",
            name=op.f("uq_assignment_instructors_tenant_id_semester_id_assignment_id_professor_id"),
        ),
    )
    op.create_table(
        "assignment_locks",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("occurrence_id", sa.Uuid(), nullable=False),
        sa.Column("assignment_id", sa.Uuid(), nullable=False),
        sa.Column("field", sa.String(length=16), nullable=False),
        sa.Column("locked_by", sa.Uuid(), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "field IN ('time','space','instructors','resources')",
            name=op.f("ck_assignment_locks_field"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "occurrence_id", "assignment_id"],
            [
                "schedule_assignments.tenant_id",
                "schedule_assignments.semester_id",
                "schedule_assignments.occurrence_id",
                "schedule_assignments.id",
            ],
            name=op.f(
                "fk_assignment_locks_tenant_id_semester_id_occurrence_id_assignment_id_sche"
                "dule_assignments"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_assignment_locks_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_assignment_locks")),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "occurrence_id",
            "field",
            name=op.f("uq_assignment_locks_tenant_id_semester_id_occurrence_id_field"),
        ),
    )
    op.create_table(
        "assignment_resources",
        sa.Column("semester_id", sa.Uuid(), nullable=False),
        sa.Column("schedule_version_id", sa.Uuid(), nullable=False),
        sa.Column("component_id", sa.Uuid(), nullable=False),
        sa.Column("assignment_id", sa.Uuid(), nullable=False),
        sa.Column("resource_id", sa.Uuid(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("quantity > 0", name=op.f("ck_assignment_resources_quantity")),
        sa.ForeignKeyConstraint(
            ["tenant_id", "resource_id"],
            ["shared_resources.tenant_id", "shared_resources.id"],
            name=op.f("fk_assignment_resources_tenant_id_resource_id_shared_resources"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "semester_id", "schedule_version_id", "component_id", "assignment_id"],
            [
                "schedule_assignments.tenant_id",
                "schedule_assignments.semester_id",
                "schedule_assignments.schedule_version_id",
                "schedule_assignments.component_id",
                "schedule_assignments.id",
            ],
            name=op.f(
                "fk_assignment_resources_tenant_id_semester_id_schedule_version_id_componen"
                "t_id_assignment_id_schedule_assignments"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["universities.id"],
            name=op.f("fk_assignment_resources_tenant_id_universities"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=op.f("pk_assignment_resources")),
        sa.UniqueConstraint(
            "tenant_id",
            "semester_id",
            "assignment_id",
            "resource_id",
            name=op.f("uq_assignment_resources_tenant_id_semester_id_assignment_id_resource_id"),
        ),
    )
    install_guards()


def downgrade() -> None:
    uninstall_guards()
    # ### commands auto generated by Alembic - please adjust! ###
    op.drop_table("assignment_resources")
    op.drop_table("assignment_locks")
    op.drop_table("assignment_instructors")
    op.drop_table("validation_findings")
    op.drop_index("ix_schedule_assignments_space", table_name="schedule_assignments")
    op.drop_table("schedule_assignments")
    op.drop_table("proposed_modifications")
    op.drop_table("fixed_assignments")
    op.drop_table("conflict_evidence")
    op.drop_index("ix_teaching_occurrence_date", table_name="teaching_occurrences")
    op.drop_table("teaching_occurrences")
    op.drop_table("teaching_credit_allocations")
    op.drop_table("subgroup_members")
    op.drop_table("component_audiences")
    op.drop_table("student_subgroups")
    op.drop_index("ix_section_enrollments_student", table_name="section_enrollments")
    op.drop_table("section_enrollments")
    op.drop_table("recommendations")
    op.drop_table("publication_records")
    op.drop_index("ix_group_members_student", table_name="group_members")
    op.drop_table("group_members")
    op.drop_table("constraint_parameters")
    op.drop_table("component_resources")
    op.drop_table("component_recurrences")
    op.drop_index("ix_component_instructors_professor", table_name="component_instructors")
    op.drop_table("component_instructors")
    op.drop_table("component_equipment")
    op.drop_table("component_accessibility")
    op.drop_table("workload_policies")
    op.drop_index("ix_validation_reports_schedule", table_name="validation_reports")
    op.drop_table("validation_reports")
    op.drop_table("students")
    op.drop_table("student_groups")
    op.drop_table("session_components")
    op.drop_table("scheduling_constraints")
    op.drop_table("schedule_approvals")
    op.drop_table("scenario_snapshots")
    op.drop_table("curriculum_courses")
    op.drop_index("ix_audit_events_term", table_name="audit_events")
    op.drop_table("audit_events")
    op.drop_table("sections")
    op.drop_table("schedule_versions")
    op.drop_table("recurrence_weeks")
    op.drop_table("recurrence_candidates")
    op.drop_table("policy_versions")
    op.drop_table("offering_departments")
    op.drop_table("offering_cross_lists")
    op.drop_table("instructional_days")
    op.drop_table("entry_cohorts")
    op.drop_table("elective_groups")
    op.drop_index("ix_conflict_reports_input", table_name="conflict_reports")
    op.drop_table("conflict_reports")
    op.drop_index("ix_teaching_preferences_term", table_name="teaching_preferences")
    op.drop_table("teaching_preferences")
    op.drop_table("space_equipment")
    op.drop_index("ix_space_availability_window", table_name="space_availability")
    op.drop_table("space_availability")
    op.drop_table("space_accessibility")
    op.drop_index("ix_solver_runs_snapshot", table_name="solver_runs")
    op.drop_table("solver_runs")
    op.drop_table("resource_departments")
    op.drop_index("ix_resource_availability_term", table_name="resource_availability")
    op.drop_table("resource_availability")
    op.drop_table("recurrence_patterns")
    op.drop_table("professor_qualifications")
    op.drop_table("professor_employments")
    op.drop_index("ix_professor_availability_term", table_name="professor_availability")
    op.drop_table("professor_availability")
    op.drop_index("ix_offerings_course", table_name="offerings")
    op.drop_table("offerings")
    op.drop_table("instructional_weeks")
    op.drop_table("institutional_policies")
    op.drop_index("ix_external_commitments_term", table_name="external_commitments")
    op.drop_table("external_commitments")
    op.drop_table("curricula")
    op.drop_table("course_requirements")
    op.drop_table("course_equivalencies")
    op.drop_table("spaces")
    op.drop_table("shared_resources")
    op.drop_table("professors")
    op.drop_table("instructional_calendars")
    op.drop_table("input_snapshots")
    op.drop_table("courses")
    op.drop_table("academic_programs")
    op.drop_table("solver_configurations")
    op.drop_table("semesters")
    op.drop_index("ix_optimization_objectives_priority", table_name="optimization_objectives")
    op.drop_table("optimization_objectives")
    op.drop_table("departments")
    op.drop_table("campus_locations")
    op.drop_table("optimization_profiles")
    op.drop_table("faculties")
    op.drop_table("equipment_types")
    op.drop_table("employment_types")
    op.drop_table("degree_levels")
    op.drop_table("campuses")
    op.drop_table("accessibility_features")
    op.drop_table("academic_years")
    op.drop_table("universities")
    op.drop_constraint("uq_background_jobs_tenant_id", "background_jobs", type_="unique")
    # ### end Alembic commands ###
