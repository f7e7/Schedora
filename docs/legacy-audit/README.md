# Phase 01A · Legacy Schedora audit

The audited source baseline is `c592c1bea66a8b2936960140031042a1b727bfab` on `origin/main`. The current development line is the separate rebuild branch. The legacy repository had reached Phase 04 of its original roadmap, with academic persistence and identity services. Its browser experience covers operational status and account access. The academic lifecycle remains incomplete.

## Evidence and classification

The audit used the tracked tree, route registrations, UI entry points, application and domain code, ORM and Alembic definitions, worker registrations, test assertions, lockfiles, deployment definitions and project records. Tests and their assertions provide evidence of intended behavior. Previous execution results are historical. The audit used no live database connection and ran no migrations or integration jobs. Runtime state, real enrollment data, external services and institutional practice remain unverified. Local example assets were inventoried by extension only, without copying filenames or contents into the audit.

| Classification | Evidence standard |
| --- | --- |
| Existing and working | Reachable implementation backed by relevant repository tests or direct source inspection. Current execution status is reported separately. |
| Existing but incomplete | Defined, partially reachable or usable only through an internal service, with required behavior still missing. |
| Existing but defective | Source establishes a concrete mismatch with an invariant or an implemented behavior. |
| Missing | No implementation found in the tracked tree or relevant composition roots. |
| Unknown or requiring confirmation | Repository evidence cannot establish the answer. |

## Audit documents

- [Architecture, API, UI, tests and operations](architecture.md)
- [Database, migrations, constraints and indexes](database.md)
- [Role-based workflows and lifecycle](business-workflows.md)
- [Classified findings and rebuild traceability](features-and-gaps.md)
- [Risks and recommendations](risks-and-recommendations.md)

The [rebuild specification](../rebuild/README.md) governs new implementation. The [progress record](../../DEVELOPMENT_PROGRESS.md) records the audit gate and Git verification.
