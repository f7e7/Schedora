# API standards

## Greenfield foundation contract

The rebuild serves `GET /api/v1/health/live` for process liveness and `GET /api/v1/health/ready` for PostgreSQL and migration readiness. Readiness returns `200` with `status: "ready"` and `database: "ready"`, or `503` with `status: "degraded"` and database state `unavailable` or `migration_required`. The client can retry after readiness changes. FastAPI exposes the contract in OpenAPI. The rebuild's planned academic routes are in the [technical design](docs/rebuild/technical-design.md).

API failures use `application/problem+json` with `type`, `title`, `status`, `code` and `request_id`. Request validation adds field locations and machine codes. The API accepts a valid UUID in `X-Request-ID` or generates one, and emits it in logs and responses. Logs use route templates. CORS allows only explicit origins configured in `SCHEDORA_CORS_ORIGINS`, with cross-origin GET and correlation headers. Development browser requests normally use the same-origin Vite proxy.

Identity endpoints under `/api/v1/auth` cover login, session introspection, logout, invitation acceptance, recovery/reset and TOTP enrollment/confirmation/disable. Submit codes in JSON and use `X-CSRF-Token` with the session cookie on authenticated mutations. Secure deployments use the `__Host-schedora` cookie. University invitation, grant, course, personal and audit routes live under `/api/v1/universities/{university_id}`. See the [permission matrix](PERMISSION_MATRIX.md#greenfield-phase-04).

Phase 05 administrative catalogs use revision-aware mutations and shared form, JSON and XLSX validation. See [academic data management](docs/rebuild/academic-data-management.md#api-contract) for routes, row diagnostics and bulk transaction semantics.

Phase 06 adds the versioned template, upload preview, error report and filtered export endpoints under the university administration prefix. See [Excel interchange](docs/rebuild/excel-interchange.md#api) for the upload headers, limits and result contracts.

Phase 07 adds [calendar occurrence preview, generation and active reads](docs/rebuild/academic-calendar.md#api) under the university administration prefix. Confirmation uses a preview fingerprint and blocks stale plans or overlapping occurrences.

## Legacy API reference

## Interface

- Use JSON and versioned resource paths under `/api/v1`. Breaking changes require an explicit new version or a documented migration of existing consumers. FastAPI serves the OpenAPI contract at `/openapi.json` in the development stack.
- Use explicit typed Pydantic request and response schemas. Keep transport models out of domains and persistence. Forms, Excel imports, and API routes call the same application validation. Future list APIs should define stable pagination, ordering, and filters.
- Use opaque identifiers. Resolve tenant and actor from authenticated grants in the application boundary and authorize the target scope before any reads, writes, background submissions, or file access. University resources use `/api/v1/tenants/{tenant_id}`. The server validates current membership and scope before looking up the resource.
- Represent operational instants as RFC 3339 UTC timestamps. Represent institutional academic dates as dates and local session times with an IANA zone. Require disambiguation where a local time maps to two instants. Reject nonexistent local times.
- Use a transaction for authoritative source changes and the durable intent that drives downstream work. Define retry semantics, idempotency scope, and stale-revision responses for each mutating route. Reserve `409` for conflicting state and `422` for invalid input. Asynchronous creation should return `202` with a scoped job resource and expose authorized cancellation.

## Responses and observability

- Error responses use `application/problem+json` with `type`, `title`, `status`, stable machine-readable `code`, and `request_id`. Validation errors include field locations and codes. Keep credentials, input values, and internal exception messages out of error responses. Clients should branch on codes.
- Responses include `X-Request-ID`. Accept a valid caller UUID or issue a new server UUID. Include it in structured logs. Keep identifiers and raw paths out of metric labels.
- `GET /api/v1/health/live` returns `200` for a responding API process. `GET /api/v1/health/ready` returns a dependency report with `200` when PostgreSQL and Redis respond, or `503` with `status: "degraded"`. A readiness response has its own typed format.
- `GET /metrics` supports internal Prometheus scraping. The development stack publishes HTTP services only on loopback. Before a production deployment, restrict telemetry and interactive API docs at the ingress and verify its trusted proxy policy.

## Browser access

- Serve browser clients and the API on the same origin. Authenticate with the host-only session cookie and get the CSRF token from `GET /api/v1/auth/session` or the login response. Include `Origin` and `X-CSRF-Token` on authenticated state-changing requests.
- Submit invitation and reset codes in JSON request bodies. Never place tokens in URLs or local storage.
- Reports are read with `GET /reports/{report_id}` under the tenant prefix. Use `POST /reports/{report_id}/export` for a policy-gated attachment.
- Upload a bounded binary body with `POST /files?filename=...` under the tenant prefix. Downloads require access to the stored object metadata and return an attachment. Use standard `Content-Length` on uploads.
- See the [permission matrix](PERMISSION_MATRIX.md) for role and scope behavior.

## Greenfield Phase 08A contract authority

Existing catalog, bulk preview and confirm, workbook, identity and academic calendar paths are documented in the [technical design](docs/rebuild/technical-design.md). Extend those contracts through shared commands. Planned schedule routes pin revision, snapshot and validation evidence. Comparison and dashboard projections compute counts after grant filtering, and export service checks scope independently. Personal timetable identity comes from the authenticated membership. Future route paths remain planned until verified by OpenAPI and integration tests.

Phase 08 adds the [institutional policy contract](docs/rebuild/institutional-policies.md#api-and-evidence). Lifecycle writes accept an expected decision sequence, and effective lookup returns selected immutable revision evidence or explicit unresolved status.

Phase 09 adds [program group counts and dated rule evidence](docs/rebuild/academic-rule-evaluation.md#api). Group reconciliation uses shared academic commands and an expected count revision. Rule evidence returns replayable typed inputs and Persian findings. It derives scope from the stored program.

Phase 10 adds [semester input capture, availability and schedule evidence](docs/rebuild/semester-validation.md#authorized-api). The validation result separates hard validity, coverage and approved negotiable conflict budgets. A successful request can record a revision with a negative validation result.

Phase 11 adds [leased scheduling jobs](docs/rebuild/cp-sat-jobs.md#api) with actor-scoped idempotency, progress and cancellation. The terminal state retains separate native result, product outcome, proof scope and linked independently validated revision.

Phase 12 adds [lexicographic evidence, alternatives and Match Score](docs/rebuild/optimization.md). Clients opt in through `configuration.optimization`. Proven integer bounds, outcome, shortfall and alternative score evidence are available from the job resource.

The [solver diagnosis contract](docs/rebuild/infeasibility-diagnosis.md) uses the terminal attempt and immutable snapshot, with CSRF and the job's existing read scope. It returns explicit proof classes, exact run references, and a distinct status for unproved or interrupted work.

[Explicit partial planning](docs/rebuild/partial-planning.md) uses a separate CSRF-protected submission endpoint and returns a scoped durable job with a frozen obligation ledger.

[Correction search and merge decisions](docs/rebuild/recommendations.md) expose scoped immutable evidence through the semester scheduling API.

[Draft editing and locks](docs/rebuild/draft-editing.md) use the immutable source revision and expected snapshot digest. Save repeats the preview's independent checks inside the write transaction.

[Scenario and repair commands](docs/rebuild/scenarios.md) use the immutable base revision and explicit hypothetical changes with scoped retention.

[Schedule governance](docs/rebuild/governance.md) uses exact alternative and composite revision references and optimistic department selection versions.

[Publication](docs/rebuild/publication.md#api) pins the exact approved submission and revision plus the expected active publication. Readiness repeats the activation checks without persisting a publication. Notification status is aggregated for publishers, and inbox reads derive the recipient from the authenticated identity.

[Published reports and integrations](docs/rebuild/reports-and-integrations.md) expose version-pinned, private projections and file exports. Integration writes require the separately scoped bearer credential, an idempotency key and the same validated domain command used for manual and workbook writes.
