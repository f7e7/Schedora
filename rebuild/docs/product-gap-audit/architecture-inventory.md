# Architecture inventory

| Layer | Actual implementation | Evidence and product boundary |
| --- | --- | --- |
| Browser | React and TypeScript via Vite; main.tsx dispatches by exact pathname; fallback to App.tsx | Ten named surfaces including home. Unknown paths show home. Pages have independent context forms and query parameters; there is no shared session-aware app shell. |
| HTTP | FastAPI app factory in schedora/app.py; routers in schedora/api | Versioned API, request correlation, typed problems and health. UI wrappers repeat fetch, CSRF acquisition and error translation. Several contracts have no corresponding UI. |
| Data | PostgreSQL, SQLAlchemy, Alembic through 20261209_20, composite keys, RLS and optimistic revisions | Real persistence for catalogs, roles, immutable snapshots, revisions, jobs and publication. See restricted role isolation tests. No schema changes in the audit. |
| Identity | identity/auth.py, access.py, policy.py | Cookie sessions, Origin and CSRF, timed grants, invitations, recovery, scoped authorization. Dashboard and admin login surfaces are narrower than the identity API. |
| Jobs | solver_jobs.py, solver_worker.py, scheduling jobs/attempts/events | Durable queue, leases, worker child process, cancellation, attempt fencing and evidence. Full job lifecycle is not a user-facing console. |
| Solver | cp_scheduler.py, solver_contract.py, match_score.py and optimization helpers | CP-SAT against frozen data, tier-by-tier objectives, alternative difference, immutable validation and scores. Calibration of approved policies and realistic sizes remains external. |
| Validation and repairs | schedule_validator.py, diagnosis.py, scenarios and correction services | Independent constraint checks, bounded proofs or unknown outcomes, exact changes and partial isolation. Dedicated corrective workspace missing. |
| Governance | governance.py and publication.py; React governance/publication workspaces | Scoped selections, global composite checks, exact approval, publication, amendment and notification history. Connected APIs and selected operational pages; browser write chain only partly verified. |
| File and external integration | workbooks.py, academic management, identity/integration.py, report exports | Validated staged XLSX, conditional exports, scoped idempotent integration keys. Existing source examples have no import adapters. |
| Runtime | Compose base and SaaS/on-premise overlays, TLS ingress, PostgreSQL, separately running worker | Current source served on disposable development stack with cached image dependencies. Phase 23 production lab passed recovery but failed release security. |
| Operations and QA | metrics.py, compose.monitoring.yaml, ops/recovery.py, ops/drill.py, pytest, Vitest, Playwright and CI | Prometheus/Grafana, targeted retention, encrypted restore and test evidence. Multiple browser suites intercept API; user workflows must be qualified by proof type. |

Retain the service and persistence boundaries. Main risks are disconnected product entry points, raw UUID handoffs, duplicated browser HTTP integration behavior, section-specific authorization ergonomics, lack of a full setup smoke journey and upstream runtime image findings. Duplicate request wrappers were observed; this audit found no basis for replacing the working solver, database or governance service.

[Application and migrations](../../backend/schedora) · [Browser source](../../frontend/src) · [Deployment](../../compose.production.yaml) · [Technical design](../../../docs/rebuild/technical-design.md)
