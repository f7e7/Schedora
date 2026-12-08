# PostgreSQL database schema

## Greenfield Phase 07

Migration `20261208_06` adds tenant-scoped working days, time slots and session exceptions. Weeks carry an explicit teaching flag. Recurring sessions accept one-time dates or ISO weekdays and use a local start or a calendar-scoped slot. Occurrences retain a local academic date and a UTC interval. Managed rows carry their nominal source date and remain historically traceable when archived. The active component/start uniqueness rule excludes archived rows. Legacy dated rows retain null source dates and are never overwritten by generation. [Calendar and recurrence](docs/rebuild/academic-calendar.md)

## Greenfield Phase 06

Migration `20261208_05` adds `academic_workbook_reports`, a tenant-scoped table of row diagnostics with uploader and expiration. It uses forced PostgreSQL row-level security. The API also checks the uploader and current template authorization. Existing `academic_bulk_previews` still binds confirmation to its owner and payload digest. [Excel interchange](docs/rebuild/excel-interchange.md)

## Greenfield Phase 05

Migration `20261208_04` adds append-only `academic_changes` and tenant-scoped `academic_bulk_previews`. Audit rows carry actor, record, action, revision and time. Preview rows hold a digest, actor, expiry and consumption timestamp. Uploaded workbook bytes and row values are never stored in preview rows. Both tables use forced PostgreSQL row-level security. [Administrative transaction design](docs/rebuild/academic-data-management.md)

## Greenfield Phase 04

Migration `20261208_03` adds global account, session, password recovery and authentication rate-limit tables. The migration also adds university-scoped memberships, grants, invitations and append-only identity audit records. Token digests and TOTP ciphertext have separate columns. Composite foreign keys enforce university-relative organization and personal record links. Active grant and invitation state is persisted in PostgreSQL.

The development migration service provisions a distinct PostgreSQL runtime login. Tenant scope is transaction-local and forced row-level security applies to academic and identity rows. The [permission matrix](PERMISSION_MATRIX.md#greenfield-phase-04) and [security architecture](SECURITY_ARCHITECTURE.md#greenfield-phase-04) define runtime authorization and privileged operating boundaries.

## Greenfield Phase 03

The rebuild runs its own Alembic chain on PostgreSQL 16. The academic migration `20261208_02` follows the foundation revision `20261208_01`. It creates 39 tables with named constraints and indexes. [Migration](rebuild/backend/schedora/migrations/versions/20261208_02_academic_domain.py)

| Family | Tables and keys |
| --- | --- |
| Organization and terms | `universities`, `campuses`, `faculties`, `departments`, `educational_groups`, `degree_levels`, `academic_programs`, `academic_years`, `semesters`. Internal codes have university- or parent-scoped uniqueness. Academic years and semesters have ordered dates. |
| Curriculum and people | `curriculum_versions`, `curriculum_courses`, `admission_cohorts`, `courses`, `course_relationships`, `students`, `professors`, `employment_types`, `professor_employments`, `professor_qualifications`. Composite program/curriculum keys constrain cohorts. Appointment and qualification windows have ordered dates. |
| Teaching and groups | `offerings`, `sections`, `session_components`, `enrollments`, `student_groups`, `student_subgroups`, `group_memberships`, `subgroup_memberships`, `component_audiences`. Key indexes support courses and students within a semester. Subgroup links include the parent group and the enrolled member. |
| Facilities and assignments | `teaching_spaces`, `shared_resources`, `component_resources`, `teaching_assignments`, `workload_allocations`. Positive capacity and quantity constraints apply where defined. An assignment's appointment must belong to its professor. Workload credits are `numeric(9,3)` independently of course credits `numeric(7,2)`. |
| Calendars and occurrences | `academic_calendars`, `academic_weeks`, `calendar_days`, `recurring_sessions`, `recurring_session_weeks`, `teaching_occurrences`. The occurrence date references a recorded calendar day. A recurrence link must match term, calendar and component. Occurrences use `timestamptz` intervals, with date and component lookup indexes. |

Academic tables use UUID keys. Scope columns are part of foreign keys to tenant-owned and semester-owned rows. Referenced entities use restrictive deletion. The migration forces row-level security using the transaction-local university identifier. An absent scope yields no accessible academic rows for the restricted role. PostgreSQL superusers and roles with bypass privileges remain outside that guarantee. The development Compose account provisions the database, and Phase 04 will establish the authenticated runtime role boundary.

SQLAlchemy version counters detect concurrent ORM writes. Commands requiring an expected revision also lock the target before comparison. Archive timestamps preserve referenced catalog records while excluding them from active repository reads. Database triggers reject truncation across the academic schema. They also reject deletes from historical relations including curricula, cohorts, term offerings and enrollments, teaching assignments, occurrences, and workload allocations. Run downgrades only on disposable databases or with an approved recovery plan because an Alembic downgrade removes the phase's schema.

The synthetic seed uses deterministic IDs, a tenant advisory lock, and inserts missing records without overwriting edits. The [rebuild runbook](rebuild/README.md#academic-schema-verification) provides the exact seed and test commands. Integration tests create their own disposable database and temporary restricted role on the configured development test server.

## Legacy schema reference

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

## Greenfield Phase 08A persistence acceptance

Extend the rebuild Alembic chain after `20261208_06`. Reuse existing canonical university, term, campus, program, component, resource and occurrence keys. Future policy revisions and snapshots include effective dates, versions and immutable provenance. Composite foreign keys carry university and term across placements, selections and publication evidence. Tenant-scoped RLS, runtime denial without tenant context and restrictive historical deletion apply to every new table.

Persist score evidence against exact snapshot and schedule revision with raw and normalized components, weights, bounds, applicability, algorithm version, solver status and independent validation reference. A single active publication per university and semester is enforced transactionally alongside append-only decisions and delivery outbox entries. Reports and dashboards are authorized read projections over these records. The [matrix](docs/rebuild/requirements-traceability.md) identifies phase ownership and tests.

## Greenfield Phase 08

Migration `20261208_07` adds `institutional_policy_versions` and `institutional_policy_decisions`. They use tenant-aware foreign keys and forced RLS. Revisions store immutable scope, category, dates, source, priority and payload. The decision sequence and transition triggers prevent historical edits and activation without a recorded approval. Future snapshots reference the immutable version and its exact activation decision.

## Greenfield Phase 09

Migration `20261208_08` adds `program_group_counts` with forced tenant RLS, a nonnegative intended count and a unique university/semester/program key. It extends `course_relationships` with a nullable curriculum version and a compound constraint linking a scoped relationship to its source curriculum course. Version-aware uniqueness also covers existing unversioned relationships. Downgrade refuses to discard populated Phase 09 records.

## Greenfield Phase 10

Migration `20261208_09` adds instructor and facility windows, space and component capabilities, semester snapshots, schedule revisions and schedule locks. The seven tables use tenant RLS. Snapshots and revisions reject updates, deletes and truncation. Snapshot digests are unique within a university and semester. Locks bind a term occurrence to a revision of the same term and university. Downgrade guards against discarding populated tables.

## Greenfield Phase 11

Migration `20261208_10` adds tenant-isolated scheduling jobs, attempts and events. Jobs reference the exact snapshot and resulting schedule revision through tenant-and-term foreign keys. Attempt numbers and event order are unique per job. Database triggers prevent updates to completed jobs and attempts and protect append-only transitions. The internal dispatch directory function returns only tenant UUIDs. Downgrade rejects populated job evidence.

## Greenfield Phase 12

Migration `20261208_11` adds `scheduling_alternatives`. Each tenant-scoped immutable record links a job and exact revision in the same semester and university. It stores ordinal rank, optimization evidence and Match Score. The terminal job stores all attempted tier proofs and the diversity configuration.

Migration `20261208_12` enforces immutable partial job mode and blocks revision and alternative links for [partial planning](docs/rebuild/partial-planning.md). The ledger is retained in terminal job evidence under existing university RLS.

Migration `20261208_13` records immutable [corrections, merge proposals, decisions and effective enrollment mappings](docs/rebuild/recommendations.md).

Migration `20261208_14` extends placement lock fields and adds immutable edit and lock evidence. [Draft editing and placement locks](docs/rebuild/draft-editing.md)

Migration `20261208_15` adds tenant-scoped immutable [scenario inputs and expiring repair evidence](docs/rebuild/scenarios.md).

Migration `20261208_16` adds tenant-scoped immutable [governance records](docs/rebuild/governance.md) and exact revision links for selections, submissions and presidential decisions.

Migration `20261208_17` adds the RLS-protected [publication chain, amendment evidence and transactional notification outbox](docs/rebuild/publication.md). Immutable publication rows have at most one predecessor and successor in the same tenant and semester. Delivery rows are unique per publication, membership and channel.

Migration `20261208_18` adds tenant-scoped [integration accounts and append-only receipts](docs/rebuild/reports-and-integrations.md). A tenant-aware foreign key pins the credential to one explicit role grant. Reports reuse existing immutable revision, publication and snapshot tables.
