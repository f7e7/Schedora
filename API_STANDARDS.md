# API standards

## Interface

- Use JSON and versioned resource paths under `/api/v1`. Breaking changes require an explicit new version or a documented migration of existing consumers. FastAPI serves the OpenAPI contract at `/openapi.json` in the development stack.
- Use explicit typed Pydantic request and response schemas. Keep transport models out of domains and persistence. Forms, Excel imports, and API routes call the same application validation. Future list APIs should define stable pagination, ordering, and filters.
- Use opaque identifiers. Resolve tenant and actor from authenticated grants in the application boundary and authorize the target scope before any reads, writes, background submissions, or file access. Phase 02 exposes health and telemetry only. Academic writes and job submission have no HTTP routes.
- Represent operational instants as RFC 3339 UTC timestamps. Represent institutional academic dates as dates and local session times with an IANA zone. Require disambiguation where a local time maps to two instants. Reject nonexistent local times.
- Use a transaction for authoritative source changes and the durable intent that drives downstream work. Define retry semantics, idempotency scope, and stale-revision responses for each mutating route. Reserve `409` for conflicting state and `422` for invalid input. Future asynchronous creation should return `202` with a scoped job resource and expose authorized cancellation.

## Responses and observability

- Error responses use `application/problem+json` with `type`, `title`, `status`, stable machine-readable `code`, and `request_id`. Validation errors include field locations and codes. Keep credentials, input values, and internal exception messages out of error responses. Clients should branch on codes.
- Responses include `X-Request-ID`. Accept a valid caller UUID or issue a new server UUID. Include it in structured logs. Keep identifiers and raw paths out of metric labels.
- `GET /api/v1/health/live` returns `200` for a responding API process. `GET /api/v1/health/ready` returns a dependency report with `200` when PostgreSQL and Redis respond, or `503` with `status: "degraded"`. A readiness response has its own typed format.
- `GET /metrics` supports internal Prometheus scraping. The development stack publishes HTTP services only on loopback. Before a production deployment, restrict telemetry and interactive API docs at the ingress and verify its trusted proxy policy.
