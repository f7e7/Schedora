# PostgreSQL database schema

Phase 03 adds the academic and scheduling domain to the existing PostgreSQL 16 development stack. The [SQLAlchemy model package](backend/schedora/persistence/models) owns mappings. Alembic revision `20261203_02` contains standalone schema DDL and database guards.

## Table families

- **University and curriculum** — `universities`, `campuses`, `faculties`, `departments`, `degree_levels`, `academic_programs`, `curricula`, `curriculum_courses`, `elective_groups`, `entry_cohorts`.
- **Catalog, terms, and enrollment** — `courses`, `course_requirements`, `course_equivalencies`, `academic_years`, `semesters`, `students`, `student_groups`, `student_subgroups`, `group_members`, `subgroup_members`, `section_enrollments`.
- **Teaching and recurrence** — `instructional_calendars`, `instructional_weeks`, `instructional_days`, `offerings`, `offering_departments`, `offering_cross_lists`, `sections`, `session_components`, `component_audiences`, `recurrence_patterns`, `recurrence_weeks`, `recurrence_candidates`, `component_recurrences`, `teaching_occurrences`.
- **Faculty and facilities** — `professors`, `employment_types`, `professor_employments`, `professor_qualifications`, `teaching_preferences`, `professor_availability`, `external_commitments`, `workload_policies`, `component_instructors`, `teaching_credit_allocations`, `campus_locations`, `spaces`, `equipment_types`, `space_equipment`, `accessibility_features`, `space_accessibility`, `shared_resources`, `resource_departments`, `space_availability`, `resource_availability`, `component_resources`, `component_equipment`, `component_accessibility`.
- **Policies and solving** — `institutional_policies`, `policy_versions`, `scheduling_constraints`, `constraint_parameters`, `optimization_profiles`, `optimization_objectives`, `solver_configurations`, `input_snapshots`, `solver_runs`, and the existing `background_jobs`. Constraints identify rule types and use one typed value per parameter.
- **Results and governance** — `fixed_assignments`, `assignment_locks`, `schedule_versions`, `schedule_assignments`, `assignment_instructors`, `assignment_resources`, `conflict_reports`, `conflict_evidence`, `recommendations`, `proposed_modifications`, `scenario_snapshots`, `validation_reports`, `validation_findings`, `schedule_approvals`, `publication_records`, `audit_events`.

## Integrity and ownership

- The university is the root with a globally unique code and UUID. Academic rows use `(tenant_id, id)`. Foreign keys carry `tenant_id` and include `semester_id` or further scope keys where the relationship must match the same term, group, component, input, or revision. Tenant-scoped natural keys and indexes support catalog, enrollment, availability, and schedule access paths. PostgreSQL rejects foreign tenant references even for roles that bypass row security.
- Academic tables enable and force row security. `Database.tenant_transaction` sets transaction-local `schedora.tenant_id`, and the repository also supplies explicit tenant predicates. A missing setting denies rows for an ordinary database role. Use trusted authenticated application context to set the tenant. A runtime role must lack superuser and `BYPASSRLS` privileges for row isolation. The default local Compose database user is privileged for migrations and development tests. The restricted API and worker database roles use disjoint grants, with cross-tenant queue access reserved for worker dispatch and expiry. Each solver run binds to a queue row by both tenant and job ID.
- Foreign keys use `ON DELETE RESTRICT` for referenced data. Archive editable catalog and teaching records through `archived_at`. Versioned ORM updates include the loaded `row_version` in the update predicate. Use expected versions in edit commands and avoid bulk updates for editable records unless they implement equivalent version checks. [SQLAlchemy version counters](https://docs.sqlalchemy.org/en/21/orm/versioning.html)
- Input and scenario snapshots, policy version records, audit events, and report and governance evidence are append-only. PostgreSQL triggers reject updates, deletes, and truncate on those tables. Sealed schedule revisions and placement rows have database guards. Replacing an approved policy record or a sealed timetable requires a new revision. Delete restrictions retain referenced historical rows even when catalog records are retired.
- Courses use `numeric(7,2)` for academic credits, workload credits use `numeric(9,3)`, and shares use `numeric(7,6)`. Component and occurrence minutes and capacities are integers. Operational instants use `timestamptz`. Academic dates and local time preferences use `date` and `time`; treat them in their configured calendar or campus time zone.

## Snapshot format

`SnapshotService` captures the selected semester using a repeatable-read transaction. It sorts rows by UUID, serializes exact decimals as strings and times deterministically, and hashes canonical UTF-8 JSON with SHA-256. The payload records the schema version, university, semester, solver configuration, and normalized source records. Personal display names, staff and student numbers, and free-form policy provenance are excluded. The immutable policy version retains its original provenance. Live tables remain relational and authoritative for editing.

Identical input for the same term and schema version reuses the stored snapshot. The service retries concurrent serialization failures and inserts an audit event only when it creates a snapshot. Later runs and validation can reference that snapshot even after live data changes.

## Local verification and demo fixture

Run the development stack as described in the [README](README.md). The startup migration service upgrades the database. The synthetic fixture is opt-in. The command uses a reserved `demo-*` code, issues stable UUIDs, and treats re-running a successful load as a no-op. It preserves any edits made after the initial load.

```bash
docker compose exec -T backend alembic check
docker compose exec -T backend python -m schedora.seed_academic --code demo-schedora
docker compose exec -T -e SCHEDORA_RUN_INTEGRATION_TESTS=1 backend pytest
```

Run integration tests on an isolated development or CI database. Migration tests create and drop a scratch database. The row-security test creates a short-lived database role. The migration downgrade drops the Phase 03 tables and is a development verification path. Back up or export Phase 03 data before any planned downgrade.

## Identity and access

Revision `20261203_03` adds global account, opaque session, recovery, and OIDC subject tables.
University-scoped memberships link accounts to optional professor and student records through composite
tenant foreign keys. A partial unique index prevents duplicate active role grants for one membership
and scope. Invitations independently bind a scope and optional personal link. Files and identity audit
events use tenant-scoped keys. Privacy settings use one row per university. Identity metadata and
background jobs use forced row security. The API can append identity audit rows. Operator retention
can delete expired identity audit and file rows. The [security architecture](SECURITY_ARCHITECTURE.md)
describes the account-discovery and worker-dispatch policies and the production runtime roles.
