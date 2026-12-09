# Phase 26 product reality audit

Audit date: 2026-12-09. Branch: codex/schedora-rebuild. Repository: Schedora. Scope: the rebuild application, its tested service boundaries, the real browser interface, synthetic end-to-end fixture, original `/example` files, previous release evidence and institutional decisions. This is a read-only product audit. No application, schema, migration or example input was edited.

## Executive assessment

The rebuild contains substantial working backend capabilities: versioned academic data, policy-aware frozen semester snapshots, CP-SAT, independent schedule validation, persisted jobs, alternatives, scoring, governance, publication, reports and scoped dashboards. The production-style fixture completed an optimized run through composite, presidential approval and publication. Several operational dashboards and a small set of student/instructor views use live APIs.

Schedora remains an engineering platform with separate route workspaces, not a fully navigable university product. Most browser interactions for academic CRUD and scheduling governance are covered by intercepted API mocks. A synthetic seed and acceptance fixture make the product demonstrable to QA, while a product-facing example import and scenario lab are absent. The timetable editor has draft forms, validation and locks but no working weekly timetable grid. At 390 px the editor measured 559 px of horizontal content.

The current core headless tests and selected live browser/API tests passed. Historical Phase 23 release evidence still reports unresolved critical image findings. Twelve institutional decision areas remain pending; formal pilot and production approval are absent.

## Scope and evidence

Phase 26 instructions were supplied as [Pasted text](../../../..). Structural source review covered rebuild React/Vite, FastAPI, SQLAlchemy/Alembic, scheduling, reports, identity, Compose, automated tests, progress and traceability. The live application ran from current source against an isolated disposable PostgreSQL environment. The original source example set was inspected locally. Structural counts and source references avoid reproducing names or sensitive rows.

Automated evidence in this audit includes 74 backend unit tests and 59 browser tests passing, two browser tests skipped. Separate visual browser captures exercised dashboard/editor at 1440, 820 and 390 CSS pixels. Verified endpoints returned 200 for live dashboards, editor draft, solver job, governance submission and publications. Test provenance and exact limitations are in [test evidence](test-evidence.md).

## Critical findings

- P0 · The source editor exceeds mobile viewport width. Usability across the 28 workflows is incomplete.
- P0 · 12 institutional decision areas, security image remediation, and institutional pilot/sign-off block release acceptance.
- P1 · Existing source spreadsheets and charts lack a validated guided import, sanitized example generator and scenarios.
- P1 · Solver, independent validator, governance and publication services have a working synthetic pipeline, while the browser only exposes slices of that pipeline.
- P1 · Most mock-backed UI journeys do not establish live persistence. Keep them distinct from real API/service evidence.

## Audit documents

- [Architecture inventory](architecture-inventory.md)
- [Frontend inventory](frontend-inventory.md)
- [28 user workflows](user-workflows.md)
- [Scheduling workspace](scheduling-workspace.md)
- [Example dataset analysis](example-dataset-analysis.md)
- [Synthetic scenario requirements](synthetic-scenario-requirements.md)
- [Requirements gaps](requirements-gaps.md)
- [Test evidence](test-evidence.md)
- [Institutional decisions](institutional-decisions.md)
- [Security and operations](security-and-operations.md)
- [Recommended implementation plan](recommended-implementation-plan.md)

Product readiness remains below technical feature completeness. Backend implementation evidence, usable frontend journeys, technical release readiness, pilot readiness and formal approval are distinct states. Phase 27 has not started.
