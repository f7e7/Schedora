# Legacy PostgreSQL design

[Audit index](README.md) · [Classification and traceability](features-and-gaps.md)

The following is the declared schema at the audited Git revision. Installed revision, record counts, physical index usage, drift and data quality require confirmation. No database was opened, queried or migrated.

## Migrations

| Alembic revision | Declared changes |
| --- | --- |
| [20261203_01](../../backend/migrations/versions/20261203_01_background_jobs.py) | Creates durable background jobs, idempotency and dispatch/query support. |
| [20261203_02](../../backend/migrations/versions/20261203_02_academic_scheduling_domain.py) | Adds academic, policy, resource, schedule and evidence relations. Installs tenant RLS, append-only evidence and sealed schedule guards. |
| [20261203_03](../../backend/migrations/versions/20261203_03_add_enterprise_identity.py) | Adds identity, membership, grants, audit, privacy and file metadata. Extends tenant policies and dispatch permissions to support the runtime roles. |

```mermaid
flowchart TD
  U[University] --> F[Faculty]
  F --> D[Department]
  D --> P[Program]
  P --> CV[Curriculum version]
  CV --> C[Entry cohort]
  D --> Course[Course]
  Year[Academic year] --> Term[Semester]
  Course --> O[Offering]
  Term --> O
  O --> S[Section]
  S --> Comp[Session component]
  Comp --> Occ[Teaching occurrence]
  Term --> Snap[Input snapshot]
  Snap --> V[Schedule revision]
  V --> A[Assignment]
  Occ --> A
  V --> Evidence[Validation and approval]
  Evidence --> Pub[Publication]
```

## Relationships and indexes

| Model family | Source-verified structure and index examples |
| --- | --- |
| [Academic](../../backend/schedora/persistence/models/academic.py) | Campuses, faculties, departments, degree levels and programs. Curriculum revision is unique per program, and the entry cohort references the exact curriculum and entry year. Courses have owning departments, requirements and equivalencies. Student groups and subgroups represent term populations. Group membership has a tenant/semester/student lookup index. |
| [Teaching](../../backend/schedora/persistence/models/teaching.py) | Instructional calendars, weeks and days, offerings, participating departments, cross-lists, sections, components, enrollments and audiences. Lookups include offerings by tenant/semester/course and enrollment by tenant/semester/student. |
| [Staff](../../backend/schedora/persistence/models/staff.py) | Employment, dated qualifications, professor availability/preferences, external commitments, workload policies, teams and separate credit allocations. Preference and availability indexes lead with tenant, semester and professor. |
| [Resources](../../backend/schedora/persistence/models/resources.py) | Campus locations, spaces, shared resource pools, equipment, accessibility and availability. Availability lookups lead with tenant, semester and resource or space. |
| [Policy](../../backend/schedora/persistence/models/policies.py) | Institutional policies, versions, constraints, parameters, optimization profiles and solver configuration. Objective priorities have a tenant/profile/priority index. |
| [Scheduling](../../backend/schedora/persistence/models/scheduling.py) | Recurrence patterns/candidates, dated occurrences, fixed assignments, hashed snapshots, solver run metadata, version lineage, placements, instructors/resources and locks. Indexes include occurrence date, solver run snapshot, and assignment space/start. A version can hold at most one assignment per occurrence. |
| [Evidence](../../backend/schedora/persistence/models/evidence.py) | Conflict and validation findings, recommendations, proposed changes, scenarios, approvals, publication lineage and academic audit events. Validation indexes scope by schedule. Audit indexes scope by term and time. |
| [Identity](../../backend/schedora/persistence/models/identity.py) | Accounts, sessions, recoveries, OIDC bindings, memberships with personal links, role grants, invitations, privacy, files and identity audit. Indexes cover session expiry, grants, file age and tenant audit chronology. |

**Existing and working.** Composite foreign keys carry tenant and, where declared, semester identity. Versioned editable rows use optimistic revision tokens and archive state. Tenant-scoped transactions set context for RLS. Snapshots and academic evidence have database mutation guards. Sealed revisions freeze assignment children. Publication records reference a passing validation report and a positive approval for the same revision. A nulls-not-distinct unique constraint on the predecessor prevents competing publication roots or forks within a semester. [Model base](../../backend/schedora/persistence/models/base.py) · [Database](../../backend/schedora/persistence/database.py) · [Evidence model](../../backend/schedora/persistence/models/evidence.py)

**Existing but incomplete.** These constraints enforce relationship and record-state integrity. Sealing is independent of academic completeness, and the positive evidence fields describe supplied records. The migration does not compute collision freedom, verify the President's role or evaluate university-wide approval. Identity audit has a separate update/truncate trigger, with read-age filtering in the resource service. Read-age filtering does not establish physical deletion. [Schema guards](../../backend/migrations/versions/20261203_02_academic_scheduling_domain.py) · [Identity migration](../../backend/migrations/versions/20261203_03_add_enterprise_identity.py) · [Resource service](../../backend/schedora/application/tenant_resources.py)
