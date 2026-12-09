# Security and operations

## Current evidence

The rebuild has scoped grants, tenant-aware relationships, PostgreSQL row-level controls, cookie sessions, CSRF/origin handling, integration credentials, idempotency, scoped exports and role-filtered dashboard projections. Source boundaries and negative tests are described in [architecture inventory](architecture-inventory.md) and [traceability matrix](../../../docs/rebuild/requirements-traceability.md). Live tests denied an invalid reference edit and unauthorized direct dashboard access. Existing release tests cover additional tenant, role and IDOR cases.

PostgreSQL is the source of truth. Compose includes SaaS and on-premise profiles, persistent database storage, worker and monitoring configuration. Phase 23 documented backup/restore drills and both deployment profiles. Its synthetic drill measured 25.703 seconds through application verification and 3.022 seconds of observed data-loss window. These values have no institutional targets and the drill was not repeated for Phase 26.

## Release blockers

The Phase 23 verification report documents two unresolved critical container-image findings: CVE-2026-6653 in libxml2 and CVE-2025-68121 related to Go standard library/gosu in PostgreSQL and recovery images. Debian's cited tracker reports version/status details. The report states applicability assessment or remediation remains required. Do not equate that finding with confirmed exploitability. A fresh scanner run was not made during this audit.

Twelve institutional decisions remain open, including privacy retention, key custody, workload, conflict policies, RPO/RTO, performance and pilot approval. See [decision register](institutional-decisions.md). They block policy calibration and formal acceptance.

## Operational gaps to close

- Link operational dashboards, alerts and incident runbooks to institution-owned thresholds.
- Confirm retention schedules, custodians and key rotation before enabling production policies.
- Repeat restore under the target environment and compare to approved RPO/RTO.
- Re-scan pinned runtime and recovery images, resolve or formally disposition findings with evidence.
- Run a documented, production-like load profile and compare results only to approved targets.
- Exercise credential rotation, tenant isolation, export authorization and notification failures in a witnessed pilot.

No security certification, production readiness or real institutional-data validation is claimed.
