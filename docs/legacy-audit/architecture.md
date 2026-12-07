# Legacy architecture and runtime surfaces

[Audit index](README.md) · [Classification and traceability](features-and-gaps.md)

```mermaid
flowchart LR
  Browser --> Vite[React and Vite]
  Vite --> API[FastAPI]
  API --> App[Application services]
  App --> PG[(PostgreSQL)]
  App --> Storage[Local or S3-compatible storage]
  App --> Mail[Local spool or SMTP]
  API --> Redis[(Redis)]
  Beat[Celery dispatcher] --> PG
  Beat --> Redis
  Redis --> Worker[Probe worker]
  Worker --> PG
```

## Repository map

| Path | Observed responsibility |
| --- | --- |
| [Backend manifest](../../backend/pyproject.toml) and [lockfile](../../backend/uv.lock) | Python 3.12 toolchain, FastAPI, Pydantic settings, SQLAlchemy, Psycopg, Alembic, Celery, Redis, OR-Tools, openpyxl, Argon2 and observability dependencies. |
| [API composition](../../backend/schedora/api/app.py) | Health, identity and tenant routes under `/api/v1`, correlated problem responses, request bounds, response headers, metrics and optional tracing. |
| [Academic service](../../backend/schedora/application/academic_service.py), [snapshot service](../../backend/schedora/application/snapshot_service.py), [schedule versions](../../backend/schedora/application/schedule_versions.py) | Internal academic commands, canonical snapshot capture, versioned draft insertion and sealing. |
| [Academic repository](../../backend/schedora/persistence/academic_repository.py) and [database](../../backend/schedora/persistence/database.py) | SQLAlchemy persistence with scoped transactions and runtime role assertions. |
| [Academic rules](../../backend/schedora/domains/academic/rules.py), [workload shares](../../backend/schedora/domains/workload/shares.py), [local time](../../backend/schedora/domains/calendar/local_time.py), [inference](../../backend/schedora/domains/knowledge/inference.py) | Dated qualification, exact workload shares, gap/fold handling and typed forward inference. Scheduling, validation and interchange domain packages are placeholders. |
| [Worker](../../backend/schedora/infrastructure/worker.py) and [job store](../../backend/schedora/persistence/jobs.py) | PostgreSQL job state, idempotency, skip-locked dispatch reservation, cancellation and timeout fencing. Redis transports Celery tasks. The registered handler is a health probe. |
| [Frontend manifest](../../frontend/package.json), [app](../../frontend/src/app.tsx), [account access](../../frontend/src/access.tsx) | React, TypeScript, Vite, Tailwind, TanStack Query, React Hook Form and Zod. A pathname check selects `/access` or the service status view. |

## Reachable workflows

- **Existing and working.** The status page polls and refreshes readiness, displays dependency status and links to account access. The account screen implements local sign-in and sign-out, session display, invitation acceptance, password recovery and reset, and MFA enrollment controls. The identity API also exposes configured OIDC flows. Browser language is English. [App](../../frontend/src/app.tsx) · [Account UI](../../frontend/src/access.tsx) · [Identity routes](../../backend/schedora/api/identity.py) · [Document language](../../frontend/index.html)
- **Existing and working.** Tenant routes support platform university creation, grants, invitations, privacy, scoped course and schedule reads by identifier, validation report summaries and JSON attachment export, job probes and status/cancellation, binary files and identity audit reads. Files are stored and served as bytes. A file being accepted does not make its format a supported academic import. [Tenant routes](../../backend/schedora/api/tenants.py) · [Resource services](../../backend/schedora/application/tenant_resources.py)
- **Existing but incomplete.** Academic commands are internal Python services. Browser navigation has no catalog, calendar, scheduling, departmental comparison, approval or portal page. The API has no matching public academic mutations or solver job creation. [Academic service](../../backend/schedora/application/academic_service.py) · [Tenant routes](../../backend/schedora/api/tenants.py) · [App](../../frontend/src/app.tsx)

## Deployment and operations

**Existing and working.** The development Compose topology starts PostgreSQL, Redis, an Alembic migration service, API, Celery worker and dispatcher, and the Vite frontend. Optional observability includes Prometheus, Grafana and OpenTelemetry. Persistent volumes hold PostgreSQL data, local objects and development mail. Typed settings select deployment and identity options, local or S3-compatible storage, job limits and optional SMTP/OIDC. The API and worker have distinct database runtime roles. The environment example is a template. [Compose](../../compose.yaml) · [Settings](../../backend/schedora/config.py) · [Runtime roles](../../backend/ops/postgres-runtime.sql) · [Environment example](../../.env.example)

**Missing.** The tracked deployment configuration supplies development orchestration and CI teardown. It supplies no audited backup/restore runbook, production recovery exercise or pilot sign-off. **Unknown or requiring confirmation.** Production topology, live identity-provider behavior, delivery, load and recovery times require environment-specific evidence.

## Test evidence and coverage gaps

| Tests | What the tracked assertions cover |
| --- | --- |
| [API](../../backend/tests/test_api.py), [foundation](../../backend/tests/test_foundation.py), [academic rules](../../backend/tests/test_academic_rules.py) | Liveness, dependency degradation, redaction, settings, time conversion, inference, local and mocked S3 storage, native CP-SAT and synthetic XLSX smoke, qualification and exact shares. |
| [Academic integration](../../backend/tests/test_academic_integration.py), [migration test](../../backend/tests/test_academic_migration.py) | Tenant and term foreign keys, RLS, stale versions, qualification and workload, immutable snapshots, sealed placements, partial publication guard and migration replay. |
| [Identity integration](../../backend/tests/test_identity_integration.py), [jobs integration](../../backend/tests/test_jobs_integration.py) | Scoped resources and grants, personal published reads, auth flows, controlled OIDC, idle refresh, deployment mode, idempotent jobs and cancellation/timeout. |
| [Vitest](../../frontend/src/lib/health.test.ts), [Playwright status](../../frontend/e2e/health.spec.ts), [Playwright access](../../frontend/e2e/access.spec.ts) | Readiness data and refresh settings, browser/backend health smoke, account page and same-origin recovery. |

**Existing but incomplete.** CI configures Ruff, mypy, Pytest, formatting, ESLint, TypeScript, Vitest, frontend build, Compose integration, Alembic drift and Playwright. The local integration tests require opt-in infrastructure. The CI definition provides no measured coverage threshold. Browser checks do not exercise complete account or academic lifecycles. [Quality workflow](../../.github/workflows/quality.yml)

**Unknown or requiring confirmation.** Historical test counts and the session idle correction are documented in the [progress record](../../DEVELOPMENT_PROGRESS.md). This inspection did not execute suites against the legacy database or establish any current runtime failures or coverage percentages.
