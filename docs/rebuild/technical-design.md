# Architecture, database and API

[Phase 01 index](README.md)

## Application boundaries

Build a modular monolith in `rebuild/` using Python, FastAPI, Pydantic, SQLAlchemy, Alembic and PostgreSQL. React, TypeScript and Vite serve a same-origin browser client. Phase 02 Compose runs web, API, database and migrations. Add the separate worker process when a background use case is implemented. The API and future worker share a backend package. Pytest covers domain and PostgreSQL integration, Vitest covers client behavior, and Playwright covers Persian browser workflows. OR-Tools CP-SAT will execute in the worker. Core features must operate offline from external AI APIs.

Identity resolves active tenant membership and role grants. Academics owns catalogs, curriculum, offerings and enrollment. Calendar and policy own effective rules and recurrence. Interchange calls academic application commands. Scheduling compiles frozen data and solves. Validation independently evaluates assignments against the frozen academic facts. Governance owns comparison, selection, review and publication. Reporting reads authorized versioned projections. Audit records committed decisions in the same transaction. Transport and persistence adapters depend on application contracts.

Start with a PostgreSQL-backed durable job queue. Claim queued rows with row locks and skip locked rows, persist a lease and attempt identifier, and fence writes by attempt. Cancellation and expiry fence late results. Retry interrupted jobs within configured limits, recording each attempt. A process kill after claiming a job is recoverable after lease expiry. Apply CPU, memory and elapsed-time limits to solving. Add Redis or Celery only when a measured workload justifies an ADR.

## Relational design

Use opaque UUID primary keys and scope every academic relation with university identity. Include semester identity in term-bound relationships. Composite foreign keys prevent cross-tenant and cross-semester references. Use unique normalized institutional keys for import reconciliation, foreign keys with controlled deletion, checks for value ranges, and optimistic revisions for mutable data. Enforce server-side authorization and tenant-scoped queries with PostgreSQL row-level security as defense in depth. Runtime roles have minimal grants. Apply migrations with a separate role.

| Tables | Ownership and principal relationships |
| --- | --- |
| `universities`, `faculties`, `departments`, `educational_groups`, `programs` | University hierarchy. Programs belong to an owning department and may be linked to educational groups. Educational groups are academic units. Student groups are scheduling populations. |
| `users`, `memberships`, `role_grants`, `sessions` | An account has memberships and multiple role grants with explicit university or department scope. Link personal records through the active membership. Store password hashes and hashed opaque session tokens. |
| `academic_years`, `semesters`, `calendar_versions`, `academic_weeks`, `working_days`, `time_slots`, `calendar_exceptions` | A semester belongs to an academic year. Approved calendar versions define zones, eligible instructional dates, slot intervals and makeup exceptions. |
| `courses`, `course_equivalencies`, `curriculum_versions`, `curriculum_requirements`, `admission_cohorts` | A cohort pins a published curriculum version of its program. Equivalency rules have effective scope and provenance. Equivalency alone grants no permission to combine offerings. |
| `instructors`, `students`, `qualifications`, `availability_windows`, `student_groups`, `group_memberships` | Dated qualifications and instructor availability. Group membership and group counts are term-scoped, with program and cohort references. |
| `offerings`, `sections`, `teaching_requirements`, `enrollments`, `instructor_assignments`, `merge_proposals` | Department-owned offerings reference canonical courses. Sections and teaching requirements carry contact minutes and recurrence rules. Assignments reference qualified instructors. Accepted merge decisions link originals to their replacement without destroying provenance. |
| `rooms`, `resource_pools`, `resource_requirements`, `resource_closures`, `policy_versions` | Capacity, features, approved dates, scope and sharing rules. Policy versions include provenance and approvals, with ambiguous precedence rejected before snapshot capture. |
| `import_batches`, `import_rows`, `jobs`, `job_attempts`, `input_snapshots`, `solver_runs` | Stage imports with diagnostics and canonical mapping. Store job state and exact frozen, schema-versioned inputs with a digest and version references. Store solver status, limits, bounds and provenance. |
| `schedule_revisions`, `placements`, `validation_results`, `score_results`, `alternative_sets`, `department_selections` | Revisions contain dated occurrences. Validation and scoring reference the exact revision and snapshot. Alternatives belong to the same set and snapshot. Selections are scoped to a department and revision. |
| `proposals`, `proposal_selections`, `review_decisions`, `publications`, `audit_events` | Proposals pin selections and composite revision. Decisions pin the submitted proposal. Enforce one active publication per university and semester. Append audit records with actor, scope, action, target, request correlation and version references. |

Store dated occurrences with UTC start and end and the source local date and IANA zone. Use half-open intervals and integer minutes. Keep credentials and personal information out of operational logs. Runtime roles can insert audit events and read authorized projections. Updates and deletes are denied for audit events, approved snapshots, and sealed revisions. Backups cover data and evidence and follow institution-approved retention.

## HTTP contract

### Shipped paths through Phase 12

The implementation exposes [identity](../../rebuild/backend/schedora/api/identity.py), [academic admin](academic-data-management.md#api-contract), [Excel](excel-interchange.md#api) and [recurrence](academic-calendar.md#api) routes. Catalog listing uses bounded offset/limit. Catalog stale writes return `409`. Personal identity reads currently resolve academic profiles. The table below describes the planned schedule contracts and earlier design names. Keep shipped paths and response shapes for existing callers.

The [institutional policy API](institutional-policies.md#api-and-evidence) exposes immutable revisions, lifecycle decisions, effective dated resolution and traceable explicit precedence. Snapshot capture can pin the immutable policy and activation references in the same tenant transaction.

The [academic rule service](academic-rule-evaluation.md#api) adds program group-count reconciliation and scoped, dated evidence. It captures typed inputs in PostgreSQL and evaluates them with a pure deterministic function. Later services can persist the same inputs and findings with the semester snapshot.

The [semester scheduling evidence API](semester-validation.md#authorized-api) persists content-addressed snapshots and candidate revisions. Its validator receives typed frozen inputs and explicit placements and records exact hard, incomplete and negotiable results.

The [CP-SAT jobs API](cp-sat-jobs.md#api) dispatches frozen snapshots to a separately supervised worker through PostgreSQL. Independent validation gates any persisted incumbent revision. Proof scope includes the pinned recurrence dates, time grid and approved rules.

[Lexicographic requests](optimization.md) reuse that queue. They pin each proved priority with equality and persist distinct validated alternatives and their normalized quality evidence. An interrupted higher tier prevents optimizing later tiers.

### Shipped dashboard and timed grant contracts

The [dashboard API](dashboards.md#api-contract) exposes authenticated role discovery and role-scoped term projections under `/api/v1`. Its freshness fields identify the read time and applicable source revisions. Dashboard workflow links resolve to independently authorized endpoints. Invitations accept an optional `grant_expires_at` field. Expiry is stored on the accepted grant and evaluated on every applicable authorization path.

### Phase 08A planned contract details

Paths are relative to the university scope. All state changes require current effective grant, revision where applicable and audit or evidence persistence.

| Phase | Operation and payload | Observable outcome |
| --- | --- | --- |
| 13–15 | Request partial result, diagnosis or corrective evaluation with snapshot and declared parameters. | Job status and reason, omissions, provenance or independently checked change witness. |
| 16–17 | Edit revision, lock occurrence fields or repair an isolated scenario with baseline revision. | Candidate validation and diff. Stale or locked changes rejected. |
| 18–19 | Select, submit, decide and publish with expected revision. Reject and revision decisions require reason. Amendments link to prior publication. | Exact pinned composite/decision, atomic active publication and authorized notification status. |
| 20–25 | Read reports, exports, personal timetable and dashboard views by permitted term/revision. | Scope-filtered live data, archive lineage and effective revision metadata. Personal APIs derive identity from session. |

Use versioned JSON under `/api/v1`. Except authentication, the routes below are relative to `/universities/{university_id}`. Require HTTPS and a secure, HttpOnly, SameSite session cookie, CSRF and same-origin checks for browser mutations. Hash passwords with Argon2id and use rate-limited login and recovery with expiring single-use tokens. Evaluate grants against the current request and at job execution.

| Route | Request and result |
| --- | --- |
| `POST /api/v1/auth/login`, `GET /api/v1/auth/session`, `POST /api/v1/auth/logout` | Authenticate and rotate session, return current grants and CSRF token, or revoke session. |
| `GET/POST /{catalog}`, `GET/PATCH /{catalog}/{id}` | Explicit allowlist of named catalog routes with typed fields and scoped filters. Mutations validate through the common command service. Writes return the new revision. |
| `POST /imports`, `GET /imports/{id}`, `POST /imports/{id}/commit` | Stage a versioned template upload and show row diagnostics, proposed changes and source revision. Commit an authorized reviewed batch atomically. |
| `POST /semesters/{id}/solver-runs`, `GET /jobs/{id}`, `POST /jobs/{id}/cancel` | Submit requested alternatives against a pinned snapshot. Return `202` and job location. Job reads expose status and applicable evidence links. |
| `GET /alternative-sets/{id}`, `PUT /alternative-sets/{id}/selections/{department_id}` | Fetch the authorized comparison projection. Select an eligible revision, with expected selection version and audit. |
| `POST /proposals`, `GET /proposals/{id}`, `POST /proposals/{id}/submit` | Build a composite from explicit selection versions. Show validation results. Submit the exact eligible revision. |
| `POST /proposals/{id}/decisions`, `POST /proposals/{id}/publish` | Accept decision and explanation fields subject to transition rules. Publish with exact proposal revision and expected active publication version. |
| `GET /semesters/{id}/me/timetable`, `GET /reports`, `POST /reports/exports` | Resolve personal identity from membership. Reports and exports check target scope and use an explicit schedule revision. |

Return stable cursor pagination ordered by business sort key and UUID. Use `application/problem+json` with code, request ID and field paths on failure. Use `401` for missing sessions, `403` for forbidden known operations, `404` for invisible resources, `409` for invalid transitions and conflicting keys, `412` for stale expected revisions and `422` for semantically invalid payloads. Versioned mutations require an expected revision. Non-idempotent creates and transitions store idempotency keys scoped to university, actor and operation with request digest and response reference. Reusing the key with a different payload yields `409`. Transactional audit and database uniqueness guard duplicate decisions, imports and publications.
