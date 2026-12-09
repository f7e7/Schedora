# Schedora development progress

## Rebuild Phase 23 — Full product verification

- **Outcome** — Verification executed. The technical release gate failed on residual critical findings in the PostgreSQL and recovery images. Phase 24 remains gated. See the [Persian technical verification report](docs/rebuild/phase-23-verification.md).
- **Scope** — G01 and G63 passed. Restricted PostgreSQL confirmed same-code campuses in separate tenants, cross-tenant FK rejection and multi-university grants. Nine live negative requests for jobs, files, dashboards, revisions, exports, notifications and audit returned 404. The optimized worker result was linked through department selection and presidential review to an active publication and authorized report.
- **Verification** — 133 Pytest, 59 Playwright and seven Vitest cases passed. Ruff, mypy, Prettier, ESLint, TypeScript, Vite build and schema checks passed. Both production profiles passed after the Caddy and monitoring upgrades. The clean recovery drill took 25.703 s through application verification. The observed synthetic data-loss window was 3.022 s.
- **Measurements and limits** — Eight concurrent users completed 160 authorized dashboard reads, with p50/p95/p99 of 265/406/484 ms on the documented synthetic dataset. The worker completed an OPTIMAL run before and after restart, with nine proven tiers and two independently validated alternatives. These values are observations. Institutional recovery, workload, privacy and pilot decisions remain open.
- **Security findings** — Trivy confirmed remaining CVE-2026-6653 and CVE-2025-68121 in PostgreSQL and recovery images. The updated Caddy and monitoring images had zero critical scanner findings. The technical verification of secret injection, transport, least privilege and retention passed in the disposable environment. Fix or establish applicability and verify remediation before release.
- **Git** — Find the verification commit with `git log -1 --format=%H --grep="^test(phase-23): complete quality and security verification$"`. Compare its hash with `git ls-remote origin refs/heads/codex/schedora-rebuild`.

## Rebuild Phase 25 — Real backend-backed role dashboards

- **Scope** — G54 and the dashboard portion of G72. The Persian RTL dashboard supports eleven roles with live PostgreSQL projections, session-derived identity, effective grant filtering, scope and term selectors, source revision metadata and independently authorized workflow links.
- **Modules** — Dashboard projection and discovery, dedicated React dashboard and Persian availability form, expiry-aware identity and recipients, and Alembic migration `20261209_20`. See the [API and dashboard specification](docs/rebuild/dashboards.md).
- **Evidence** — The main Pytest run passed 131 cases. The final targeted dashboard and foundation run passed 24, including the timed invitation and multi-role case. The live fixture verified persisted metric changes for ten university roles. The platform test verified that provisioning changes onboarding counts and that platform authority grants no academic access.
- **Acceptance and limits** — Playwright passed 59 cases, including all 33 live role and viewport combinations and the live availability mutation. That mutation runs once with a separate synthetic tenant. Each live role and viewport check reported zero axe violations. Seven Vitest cases, Ruff, mypy, Prettier, ESLint, TypeScript, Vite build and migration drift checks passed. Global solver and presidential evidence remain university-scoped. Manual assistive-technology trials, representative load testing and institutional pilot validation remain open.
- **Git** — Find the commit with `git log -1 --format=%H --grep="^feat(phase-25): implement role-based dashboards$"`. Compare that hash with `git ls-remote origin refs/heads/codex/schedora-rebuild`.

## Rebuild Phase 22 — Production operations, backup, restore and monitoring

- **Scope** — G62, G65, G66, G67 and G76. Added SaaS and fixed-university profiles, verified PostgreSQL TLS, separate migration and runtime credentials, HTTPS ingress, encrypted snapshot tooling, Prometheus and Grafana, and auditable expiry.
- **Modules** — Production Compose and monitoring overlays, recovery CLI and isolated drill, backend settings and metrics, and migration `20261209_19` for aggregate metrics and restricted retention history. See the [operations runbook](docs/rebuild/production-operations.md).
- **Verification** — All 120 Pytest cases passed, including 46 PostgreSQL integrations. Ruff, mypy, Prettier, ESLint, TypeScript, seven Vitest cases, the Vite build and migration drift checks passed. Both production profiles imported workbook data, completed the academic approval/publication journey, produced equivalent student timetable rows and returned `FEASIBLE` from the durable worker. The private Prometheus targets reached a successful scrape. The edge rejected public metric requests.
- **Recovery and privacy acceptance** — The encrypted backup took 0.367 s. The restore command took 1.729 s. Clean cluster setup through authorized application verification took 26.828 s. The deliberate data-loss window was 4.169 s from the exported PostgreSQL snapshot to the synthetic incident marker. The drill rejected a damaged archive, preserved restricted function grants and restored academic, identity grants, snapshot, schedule, solver, approval and publication rows. The restored workbook error sheet XML matched the source export. The fixture contained no identity audit events. Retention tests verified an authorized batch, rejection of runtime access, immutable audit records and preservation of records still in use.
- **Institutional decisions** — The institution still owns RPO/RTO, backup frequency and custody, legal holds and retention durations, alert escalation, and the witnessed production pilot. The synthetic environment establishes observed behavior at its own workload.
- **Git** — Find the commit with `git log -1 --format=%H --grep="^feat(phase-22): implement production operations and recovery$"`. Compare that hash with `git ls-remote origin refs/heads/codex/schedora-rebuild`.

## Rebuild Phase 21 — Persian accessibility, localization and responsive UX

- **Status and scope** — Closes G61 and G69–G72 for current implemented flows. Persian locale, civil calendar display, geographic instant formatting and accessible report presentation reuse canonical academic values.
- **Modules** — Shared locale helpers and Persian editor controls, localized API and field errors, keyboard navigation and archive dialog, RTL report presentation, PDF shaping and embedded font, XLSX print sheet, and live Playwright acceptance fixture.
- **Verification** — 117 Pytest cases including 45 PostgreSQL integrations, 7 Vitest cases and 25 Playwright cases passed. The four targeted export and publishing tests also passed following the final spreadsheet rendering adjustment. The real API journey ran at desktop, tablet and mobile widths and reported zero axe violations in its three audited states at each width. It asserted canonical draft submission, validator rejection of an out-of-term edit, a localized field error, visible keyboard focus and a readable report table. Both pages of the synthetic report PDF and XLSX print preview were rendered and reviewed. Ruff, mypy, ESLint, Prettier, TypeScript, Vite build, Compose readiness and Alembic drift checks passed.
- **Acceptance and limits** — Persian date-only conversion and DST boundaries are tested. Published timetable and calendar displays use campus zones, while operational controls explicitly use UTC. Manual assistive-technology trials, additional browser/OS combinations, PDF/UA structure and the Phase 25 dashboards remain outside the tested scope.
- **Git** — Find the commit with `git log -1 --format=%H --grep="^feat(phase-21): complete Persian accessibility and responsive UX$"`. Compare that hash with `git ls-remote origin refs/heads/codex/schedora-rebuild`.

## Rebuild Phase 20 — Personal portals, reports and external integration

- **Status and scope** — G55 and G57–G60 implemented. G61 delivers XLSX, PDF, CSV, JSON and calendar exports. Persian typography and final RTL presentation remain Phase 21.
- **Modules** — Reusable published snapshot projections, report and export routes, Persian portal, scope-bound integration accounts and transactional command receipts, migration `20261208_18`.
- **Verification** — 114 Pytest cases including 45 PostgreSQL integrations, 5 Vitest cases and 22 Playwright desktop/mobile cases passed. The two targeted PostgreSQL cases verified personal ownership, scoped aggregate filtering, exact historical revisions, export equivalence, stable calendar move and cancellation identity, form and workbook validation parity, replay, stale writes and revocation. The browser report flow used mocked API responses. Ruff, mypy, ESLint, Prettier, TypeScript, Vite build, Compose readiness, and Alembic upgrade, empty-schema downgrade and drift checks passed. A synthetic PDF was rendered and reviewed with Poppler.
- **Acceptance and limits** — Personal views and exports derive the subject from membership and use the active publication. Staff reports pin one authorized revision and aggregate after filtering. Calendar moves and cancellations preserve the occurrence UID. Integration commands use the same domain validation as forms and workbook import, with live grant checks and optimistic revision handling. The Phase 25 dashboards can reuse these projections.
- **Git** — Find the commit with `git log -1 --format=%H --grep="^feat(phase-20): implement portals reports and integration$"`. Compare that hash with `git ls-remote origin refs/heads/codex/schedora-rebuild`.

## Rebuild Phase 19 — Publication, amendments and notifications

- **Status and scope** — Closes G36, G50–G53 for exact-revision publication, controlled republishing and in-app notification delivery. Explicit publisher grants and effective institutional policy guard activation. A fresh independent validation and approval evidence are pinned in the immutable publication record.
- **Modules** — Publication gates, historical placement comparison, governance amendment review, RLS migration `20261208_17`, transactional in-app outbox and worker, scoped API and Persian RTL workspace.
- **Verification** — 112 pytest cases, 5 Vitest cases and 20 Playwright desktop/mobile cases passed. The PostgreSQL fixture verified stale approval, incomplete and invalid schedules, competing activation, unchanged prior publication, amendment approval, elapsed-session rejection, transient delivery rollback, deduplication, revoked recipients and terminal retry failure. Browser coverage used simulated responses for the publication commands. Ruff, mypy, ESLint, Prettier, TypeScript, Vite build, Compose readiness, and Alembic upgrade, empty-schema downgrade and drift checks passed.
- **Acceptance and limits** — An immutable predecessor chain admits one active head per university and semester. Amendments protect started and elapsed occurrences and require a new presidential review. Outbox rows retry with exponential delay and use one logical delivery per recipient and publication. Real publication values, audience choices and publisher delegation require institutional approval. In-app delivery operates without external email. Phase 20 owns personal timetable projections, reports and integration access.
- **Git** — Find the commit with `git log -1 --format=%H --grep="^feat(phase-19): implement publication and notifications$"`. Compare that hash with `git ls-remote origin refs/heads/codex/schedora-rebuild`.

## Rebuild Phase 18 — Department selections, global assembly and presidential review

- **Status and scope** — G26 and G46–G49 implemented. G50 now has append-only governance evidence. Department managers compare and select complete alternatives within their own department; global assembly revalidates the composite independently; a university-wide President grant decides one exact submitted revision.
- **Modules** — Scoped governance contracts and API, stable ownership projection, composite and coverage checks, member grant, migration `20261208_16`, and Persian RTL governance workspace.
- **Verification** — 111 pytest cases including 42 PostgreSQL integrations passed. The three targeted governance tests also passed on the final backend. Five Vitest and 18 Playwright cases passed, including the mocked-API governance workflow on desktop and mobile. Ruff, mypy, ESLint, Prettier, TypeScript, Vite build, Compose readiness, and Alembic head and schema checks passed.
- **Acceptance and limits** — The shared-pool fixture exceeded capacity one with two simultaneous reservations in distinct rooms and blocked submission. Separate tests exercised instructor, student, group and room collisions and missing or duplicate coverage. All options in a governance round share the exact optimizer job and frozen snapshot. Composite submissions pin the latest scoped selections; decisions cannot be overwritten. Phase 19 owns publication and publication audit.
- **Git** — Find the commit with `git log -1 --format=%H --grep="^feat(phase-18): implement global assembly and presidential review$"`. Compare that hash with `git ls-remote origin refs/heads/codex/schedora-rebuild`.

## Rebuild Phase 17 — What-if scenarios and incremental schedule repair

- **Status and scope** — G44 implemented. Scoped scenario records retain independent proposed inputs, frozen base and prepared references, canonical digest, repair and validation evidence, and comparison. The Persian RTL workspace creates, loads, evaluates and compares scenarios.
- **Modules** — Scenario overlay contracts, bounded repair, score comparison, service and API, migration `20261208_15`, retention cleanup, and frontend workspace.
- **Verification** — 108 pytest cases including 41 PostgreSQL integrations, 5 Vitest cases, and 16 Playwright cases passed. Ruff, mypy, ESLint, Prettier, TypeScript, Vite build, Compose readiness, and Alembic head and schema checks passed. The PostgreSQL case verified immutable replay, scoped access, no changes to the official snapshot or revision, and expired-scenario cleanup.
- **Acceptance and limits** — Start with the directly affected occurrences free and all others pinned. A proved restricted contradiction permits expansion over unprotected placements with the same full constraint model. Synthetic tests proved expansion for a shared pool and preserved elapsed and locked placements. The minimum refers to changed retained placements and requires finite-domain proof. Broader calendar or policy changes use prepared approved snapshots. Active schedules and academic records are isolated from scenario writes.
- **Git** — Find the commit with `git log -1 --format=%H --grep="^feat(phase-17): implement what-if analysis and incremental repair$"`. Compare that hash with `git ls-remote origin refs/heads/codex/schedora-rebuild`.

## Rebuild Phase 16 — Manual schedule editing and placement locks

- **Status and scope** — G43 implemented and the draft portion of G36 verified. Authorized university scheduling operators preview, compare and save immutable successor drafts. The Persian RTL editor uses keyboard-accessible controls and shows active locks, validation and revision lineage.
- **Modules** — Draft commands, validator and solver field locks, scheduling job freshness gates, editor, migration `20261208_14` and immutable edit/lock events.
- **Verification** — 103 pytest cases including 40 PostgreSQL integrations, 5 Vitest cases, and 14 Playwright cases passed. Ruff, mypy, ESLint, Prettier, TypeScript, Vite build, Compose readiness, and Alembic head and schema checks passed. The PostgreSQL cases verified competing writes, stale job finalization, lock ownership, invalid placement rejection and exact retained history.
- **Acceptance and limits** — Parent uniqueness and transaction locking reject concurrent stale edits. Every accepted successor has current snapshot evidence and independent validation. A new instructor or resource allocation is adopted from an explicitly selected current approved snapshot through existing academic workflows. Phase 17 owns incremental repair; Phases 18 and 19 own composite and publication integration.
- **Git** — Find the commit with `git log -1 --format=%H --grep="^feat(phase-16): implement manual editing and placement locks$"`. Compare that hash with `git ls-remote origin refs/heads/codex/schedora-rebuild`.

## Rebuild Phase 15 — Verified corrective actions and course merge decisions

- **Status and scope** — Implemented G14, G15, G41 and G42 within the approved same-department merge scope and the recorded finite CP-SAT repair search. Corrections persist exact original and verification snapshots, placement and approved-input deltas, affected courses and sessions, independent validation, cost and native proof evidence.
- **Modules** — Scoped recommendation APIs, correction search, institutional merge policy schema, append-only proposal and decision history, migration `20261208_13`, and effective section mapping in semester capture.
- **Verification** — 100 pytest cases including 39 PostgreSQL integrations, 5 Vitest cases, and 12 Playwright cases passed. Ruff, mypy, ESLint, Prettier, TypeScript, Vite build, Compose readiness, and Alembic head and schema checks passed. The PostgreSQL cases verified a denied cross-department scope, stale and duplicate decisions, rollback after staging the mapping, and replay of the unmodified prior snapshot.
- **Acceptance and limits** — The enumerated synthetic repairs proved costs of one and two changed placements. A simulated unproved incumbent retained independent validation without a minimum claim. The applied merge consolidates future snapshot attendance while preserving source records and prior snapshots. Cross-department approval and institution-specific values remain pending. Academic and policy changes used in correction search enter through separately authorized frozen inputs.
- **Git** — Find the commit with `git log -1 --format=%H --grep="^feat(phase-15): implement verified corrective recommendations$"`. Compare that hash with `git ls-remote origin refs/heads/codex/schedora-rebuild`.

## Rebuild Phase 14 — Explicit partial planning

- **Status and scope** — G40 implemented with a separate opt-in submission, durable scoped execution, independent validation and an exact ledger of placed and omitted contact minutes by component and course. The Persian RTL workspace displays the ledger and its evidence.
- **Modules** — CP-SAT solver, job service and API, migration `20261208_12`, partial results workspace and regression tests. PostgreSQL rejects changes to job mode and any attempt to attach a partial job to a schedule revision or alternative.
- **Verification** — 94 Pytest cases including 37 PostgreSQL integrations, 5 Vitest cases, and 12 Playwright cases on desktop and mobile passed. Ruff, mypy, ESLint, Prettier, TypeScript, Vite, Compose readiness and Alembic head and schema checks passed. The full serial run passed after an earlier concurrent test run hit a PostgreSQL test database cleanup timeout.
- **Acceptance and limits** — The synthetic competing-session fixture placed 120 minutes and retained 60 minutes as outstanding. Optimization proves the maximum placed minutes within the frozen finite grid when CP-SAT returns OPTIMAL. The complete-mode workflow does not use this objective. Phases 18 and 19 own the eventual selection, composite, presidential and publication transitions and their endpoint-level tests. The database and service reference boundary was tested here.
- **Git** — Find the commit with `git log -1 --format=%H --grep="^feat(phase-14): implement explicit partial planning$"`. Verify that hash against `git ls-remote origin refs/heads/codex/schedora-rebuild`.

## Rebuild Phase 13 — Evidence-based infeasibility diagnosis

- **Status and scope** — Completed G39 and the diagnostic portion of G38. The scoped endpoint checks the finished attempt and replays its exact CP-SAT model. Controlled probes provide classified constraint and source evidence. The Persian RTL view displays the proof and the investigation context.
- **Modules** — CP-SAT compiler, diagnosis contracts and replay, scheduling job service and router, and frontend diagnosis page. Reports are read-only and derived on demand. No database migration or policy values were introduced.
- **Verification** — 91 pytest cases including 36 PostgreSQL integrations, 5 Vitest cases, and 10 Playwright cases across desktop and mobile. Ruff, mypy, ESLint, Prettier, TypeScript, Vite build, Compose health, and Alembic head and schema checks passed. Both solver engines from the Phase 12 commit reproduced their original finite-model hashes on synthetic inputs.
- **Acceptance and limits** — Proof applies to the recorded finite grid, snapshot and model. Constraint-family evidence gives sufficient conflict sets and context-specific contributors. The diagnostic budget is eight seconds. A timeout does not stand for a proof. Phase 14 partial planning remains separate.
- **Git** — Find the phase commit with `git log -1 --format=%H --grep="^feat(phase-13): implement infeasibility diagnosis$"`. Verify that hash against `git ls-remote origin refs/heads/codex/schedora-rebuild`.

## Rebuild Phase 12 — Lexicographic optimization, alternatives and Match Score

- **Status** — G34, G35 and G45 implemented and tested. G46 now includes tier and score evidence. Governance projections remain Phase 18.
- **Completed work** — Added an explicit nine-stage CP-SAT path with exact integer values, bounds and proof status. Proven optima are fixed before the next stage. Independently validate alternative revisions generated from the same frozen inputs under cumulative placement-distance cuts. Persist metric applicability, normalization, weights, exact revisions and separate acceptance fields.
- **Modified modules** — Updated the scheduling worker path and job evidence. Added lexicographic metrics, Match Score, migration `20261208_11`, [optimization contract](docs/rebuild/optimization.md), updated API, schema, roadmap and traceability, and added solver and PostgreSQL tests.
- **Verification** — 82 Pytest cases including 35 PostgreSQL integration cases. Tests cover priority dominance, interruption, alternatives and shortfall, score bounds and missing metrics, score 100 on a hard-invalid candidate and stored evidence replay. An enumerated synthetic run proved all nine stages, returned three alternatives and produced Match Score 65. Five Vitest and eight Playwright cases and backend and frontend quality gates passed. Compose started and Alembic reported no drift.
- **Acceptance and limits** — Proof covers the frozen recurrence, model and configured time grid. This phase offers equal-quality alternatives. Descriptive score weights are equal in v1, and no applicable metrics produce null. Phase 13 remains separate.
- **Commit and push verification** — Locate this commit with `git log -1 --format=%H --fixed-strings --grep="feat(phase-12): implement alternatives and match score" -- DEVELOPMENT_PROGRESS.md`. Fetch and verify the resulting commit against `origin/codex/schedora-rebuild`.

## Rebuild Phase 11 — CP-SAT scheduling engine and durable jobs

- **Status** — G31–G33, G37 and G38 implemented and tested. G46 has native solver and independent revision evidence.
- **Completed work** — Compile frozen recurrence dates, exact contact obligations, room and pool reservations, people and group non-overlap, approved workload, travel, setup and locks into a finite CP-SAT feasibility model. Approved negotiable predicates use distinct-course Boolean indicators. Persist jobs with actor-scoped idempotency, job and attempt history, lease expiry recovery, cancellation and fencing. Persist incumbents only after independent validation.
- **Modified modules** — Added the CP-SAT compiler, scheduling job service, worker, API and migration `20261208_10`. Updated the [solver and queue contract](docs/rebuild/cp-sat-jobs.md), permissions, deployment, architecture, CI and requirement evidence.
- **Verification** — 76 Pytest cases including 34 PostgreSQL integration cases. Enumerated tests confirmed feasible witnesses and finite-model infeasibility, hard separation, the five-course ceiling, repeated course counting, setup and travel. PostgreSQL verified a real worker process over the full semester, concurrent claims, elapsed leases and fencing, crash, timeout, cancellation, completed evidence, independent validation and actor isolation. Five Vitest and eight Playwright cases passed along with backend and frontend quality gates, Compose startup, native solver smoke, API health and Alembic drift checks.
- **Acceptance and limits** — Proof covers the configured finite time grid, approved frozen recurrence dates, snapshot and model digest. Evaluation has no scheduling objective in this phase. A native feasibility-model `OPTIMAL` is exposed without a product optimality claim. University-specific values remain subject to approval. Phase 12 adds lexicographic objectives, alternatives and Match Score.
- **Commit and push verification** — Locate this commit with `git log -1 --format=%H --fixed-strings --grep="feat(phase-11): implement CP-SAT scheduling engine" -- DEVELOPMENT_PROGRESS.md`. Fetch and verify the resulting commit against `origin/codex/schedora-rebuild`.

## Rebuild Phase 10 — Full-semester snapshot and independent schedule validator

- **Status** — G08, G09, G11–G13, G23–G25, G27 and G30 implemented and tested. G26 now has global resource-pool evidence. G36 now has an independent validator and immutable revision evidence.
- **Completed work** — Captured source revisions, approved policies, dates, workload, facilities, instructor windows and locks as canonical SHA-256 snapshots. Added self-owned availability and scoped assignment projections. Independently validate candidates and persist separate hard, completeness and negotiable conflict results with Persian evidence.
- **Modified modules** — Added the scheduling contracts, snapshot service and independent validator, scheduling API, academic facility catalogs and migration `20261208_09`. Updated the [semester evidence contract](docs/rebuild/semester-validation.md), architecture, permissions, domain, schema, roadmap and traceability.
- **Verification** — 70 Pytest cases including 32 PostgreSQL integration cases. The round trip contains all five component kinds and dates at both semester boundaries. Tested exact contact and omissions, calendar windows, qualifications including occupied dates after midnight, workload limits and conversion, approved unavailability, all collision families, room capability and capacity, pool capacity, availability and closure, setup and travel, locks and negotiable budgets. An adversarial candidate claiming feasibility was rejected. Five Vitest cases, eight desktop/mobile Playwright checks, Ruff lint and format, strict mypy, Prettier, ESLint, TypeScript, build, Compose and Alembic drift checks passed.
- **Acceptance and limits** — Workload and resource policy values require university approval. Instructor submission uses the API. Edit, composite and publication integration still own the remaining G26 and G36 criteria. Phase 11 is the next separate delivery phase.
- **Commit and push verification** — Locate this commit with `git log -1 --format=%H --fixed-strings --grep="feat(phase-10): implement semester snapshots and independent validation" -- DEVELOPMENT_PROGRESS.md`. Fetch and verify the resulting commit against `origin/codex/schedora-rebuild`.

## Rebuild Phase 09 — Explainable academic rule evaluation

- **Status** — G02, G03, G04, G05, G06 and G29 implemented and tested.
- **Completed work** — Verified hierarchy integrity and term boundaries. Added explicit curriculum-scoped relationships and dated applicability to the original cohort pin. Added manager-only program counts, optimistic revisions and atomic group reconciliation with audit. Added typed, replayable rule inputs and Persian findings for curriculum, qualifications, academic scope, components, groups and applicable policies.
- **Modified modules** — Updated academic catalogs and shared validation, academic APIs, policy conflict evidence, runtime grants and migration `20261208_08`. Added rule, integration and replay tests. Updated [rule evaluation](docs/rebuild/academic-rule-evaluation.md), domain, schema, API, permissions, roadmap and traceability documentation.
- **Verification** — 59 Pytest cases including 30 PostgreSQL integration cases, five Vitest cases and eight desktop/mobile Playwright checks. Ruff lint and format, strict mypy, Prettier, ESLint, TypeScript, build, Compose startup and Alembic drift checks passed. Test evidence includes two cohort pins, contradictory prerequisite input, approved policy provenance, manager scoping, concurrent writes and reconciliation rollback.
- **Acceptance and limits** — Existing catalog-only course relationships need explicit version mapping before they can become applicable to a cohort. Group counts require an explicit manager decision. Missing institutional policies remain unresolved. The dated workflow is available through the API. Full-semester snapshot persistence and the independent scheduling validator remain Phase 10.
- **Commit and push verification** — Locate this commit with `git log -1 --format=%H --fixed-strings --grep="feat(phase-09): implement explainable rule evaluation" -- DEVELOPMENT_PROGRESS.md`. Fetch and verify the resulting commit against `origin/codex/schedora-rebuild`.

## Rebuild Phase 08 — Institutional policies and approval

- **Status** — G28 implemented and tested through the authenticated policy API.
- **Completed work** — Added scoped university, faculty, department, program and semester policy versions with effective date ranges. Added independent named review, rejection, activation, supersession, expiry, append-only decision history, explicit precedence and unresolved decisions. Resolution rejects tied overlapping policies and returns exact immutable version and activation references. Negotiable conflict budgets are validated as integers from zero through five.
- **Modified modules** — Added policy contracts, service, SQLAlchemy models, API, role permissions, PostgreSQL integration tests and migration `20261208_07`. Updated the [workflow](docs/rebuild/institutional-policies.md), [decision register](docs/rebuild/institutional-decision-register.md), permissions, API design, schema, roadmap and traceability.
- **Verification** — 55 Pytest cases including 27 PostgreSQL integration cases, five Vitest cases and eight desktop/mobile Playwright checks. Ruff lint and format, strict mypy, Prettier, ESLint, TypeScript, frontend build, schema drift and isolated Compose startup checks passed. The PostgreSQL cases cover live policy behavior and the browser cases cover existing workflows.
- **Acceptance and limits** — The G28 lifecycle, scope, effective dates, precedence conflicts and immutable history are verified. Named independent reviewer authority uses the existing university administrator role. No institutional values were seeded. Domain rule evaluation and persistence of future scheduling snapshots remain separate phases. The workflow currently uses the API.
- **Commit and push verification** — Locate this commit with `git log -1 --format=%H --fixed-strings --grep="feat(phase-08): implement institutional policies" -- DEVELOPMENT_PROGRESS.md`. Fetch and verify the resulting commit against `origin/codex/schedora-rebuild`.

## Rebuild Phase 08A — Product requirements coverage audit

- **Status** — Documentation audit complete against the Rebuild Phase 07 baseline `8135fad`. Phase 08 implementation requires separate authorization.
- **Coverage** — Audited 76 requirements. 14 implemented and tested, 20 partially implemented, 23 documented but unimplemented, 10 missing as concrete capabilities, and nine blocked by institutional decisions. Each [matrix row](docs/rebuild/requirements-traceability.md) identifies source, authority, model, contract, closure phase, observable acceptance, required automated tests and evidence.
- **Reconciliation** — Retained the nine exact lexicographic priorities. Set explicit greenfield precedence for President review, Match Score, Persian-first scope and report formats. Assigned backend-backed role dashboard delivery to Phase 25 after Phase 21 and before release verification and pilot. The [roadmap](docs/rebuild/roadmap.md) indexes every open requirement by closure phase.
- **Verification** — 50 Pytest cases including 22 PostgreSQL integration cases, five Vitest cases and eight desktop/mobile Playwright checks passed. Ruff, mypy, Prettier, ESLint, TypeScript, frontend build and Alembic drift check passed. The browser administration checks used intercepted responses. There was one upstream backend telemetry deprecation warning.
- **Limits and decisions** — The department count reconciliation, calendar display inputs, workload and merge policies, negotiable conflicts, publication authority and operational targets need institutional input. Phase 08 owns the policy contracts. No application, test, migration or legacy database changes were made.
- **Git verification** — Locate this commit with `git log -1 --format=%H --fixed-strings --grep="docs(phase-08a): complete product requirements coverage audit" -- DEVELOPMENT_PROGRESS.md`. Fetch and verify the resulting commit against `origin/codex/schedora-rebuild`.

## Rebuild Phase 07 — Academic calendar and recurring sessions

- **Status** — Campus calendars and full-semester occurrence generation implemented.
- **Completed work** — Added configurable local working days, teaching weeks, holidays, closures, makeup days and time slots. Weekly, odd, even, custom and one-time rules expand into dated UTC intervals with explicit timezone handling. Exceptions cancel or move occurrences. The preview shows omissions, contact minutes and overlaps. Generation checks the preview fingerprint, preserves manually recorded occurrences and audits material changes.
- **Modified modules** — Updated academic models, validation, occurrence services, API routes and the Persian administration workspace. Added migration `20261208_06` and recurrence, PostgreSQL and browser tests. Updated the [calendar guide](docs/rebuild/academic-calendar.md), roadmap, traceability, API and schema documentation.
- **Verification** — Passed 50 Pytest cases, including 22 PostgreSQL integration cases, and eight desktop/mobile Playwright checks. Verified isolated Compose startup, migration head and zero Alembic drift. Passed Ruff lint and format, strict mypy, five Vitest cases, Prettier, ESLint, TypeScript and the frontend build. The calendar browser checks used intercepted API responses. FastAPI emitted one upstream OpenTelemetry deprecation warning.
- **Limitations and remaining work** — Occurrence overlap checks cover the same course component and shared professors. Room, student and shared-resource feasibility remain part of independent scheduling validation. Campuses configure their own working days and weeks. Phase 08 requires separate authorization. Legacy application files and the legacy database were preserved.
- **Commit and push verification** — Locate this commit with `git log -1 --format=%H --fixed-strings --grep="feat(phase-07): implement academic calendar and recurrence" -- DEVELOPMENT_PROGRESS.md`. Fetch and verify the resulting commit against `origin/codex/schedora-rebuild`.

## Rebuild Phase 06 — Excel import and export

- **Status** — Versioned Excel interchange implemented. Phase 06 acceptance passed locally.
- **Completed work** — Added eight openpyxl templates for courses, professors, students, groups, classrooms, offerings, teaching assignments and calendar definitions. Added bounded upload validation, template and column checks, physical-row previews, expiring uploader-scoped error reports and filtered exports. Text is emitted as literal OOXML strings to prevent formula interpretation.
- **Import policy** — Uses the shared academic command service. Any invalid data row blocks confirmation. A valid import rechecks permissions, references and uniqueness before committing all rows and audit events together. A failed confirmation reports zero rows applied.
- **Modified modules** — Added versioned workbook parsing and interchange services, admin routes and Persian workspace controls, migration `20261208_05`, and workbook unit, PostgreSQL and browser tests. Updated the [Excel guide](docs/rebuild/excel-interchange.md), API standards, schema, roadmap and traceability.
- **Verification** — Upgraded the isolated Phase 05 database to `20261208_05` with zero Alembic drift and verified Compose health. Passed 44 Pytest cases including 20 PostgreSQL integration cases. Tested malformed files, missing columns, duplicates, size limits, external links, formula-like export text, report scope, authorized filters, calendar import and atomic rollback. Passed Ruff lint and format, strict mypy, five Vitest cases, six desktop/mobile Playwright checks, Prettier, ESLint, TypeScript and the frontend build. Browser workbook previews used intercepted API responses. FastAPI emitted one upstream OpenTelemetry deprecation warning.
- **Limitations and remaining work** — Versioned imports create records using canonical UUID references. Bulk updates remain available through the existing command interface. Institution-specific workbook mappings require approved sample data. Phase 07 requires separate authorization. Core legacy files and the legacy database were preserved.
- **Commit and push verification** — Locate this commit with `git log -1 --format=%H --fixed-strings --grep="feat(phase-06): implement Excel import and export" -- DEVELOPMENT_PROGRESS.md`. Fetch and verify the resulting commit against `origin/codex/schedora-rebuild`.

## Rebuild Phase 05 — Data management and shared validation

- **Status** — Academic administration and shared validation implemented. Phase 05 acceptance passed locally.
- **Completed work** — Added scoped CRUD for 33 academic catalogs, Persian administration forms, and one shared validation service for forms, JSON and XLSX. Added revision-aware updates, reference and duplicate errors, qualification rechecks, soft archival, and tenant-scoped append-only change history.
- **Bulk operations** — Preview rolls back trial writes and returns row diagnostics. Valid previews bind the submitted commands to the caller and university. Confirmation rechecks permissions, references and revisions and applies every row and audit record together or reports zero applied rows.
- **Modified modules** — Added the academic management service, catalog validation, XLSX adapter, administration API and UI, migration `20261208_04` and integration and browser tests. Updated the [administration contract](docs/rebuild/academic-data-management.md), permission matrix, API standards, schema, roadmap and traceability.
- **Verification** — Upgraded the isolated Phase 04 database to `20261208_04`, found zero Alembic drift and verified Compose health. Passed 27 Pytest cases including 17 PostgreSQL integration cases. Verified foreign references, duplicate keys, concurrent writes, denied operations, append-only audit, XLSX/JSON validation parity, replay and whole-batch rollback. Passed Ruff lint and format, strict mypy, five Vitest cases, four desktop/mobile Playwright checks, Prettier, ESLint, TypeScript and the frontend build. The administration browser check used an intercepted API response. FastAPI emitted one upstream OpenTelemetry deprecation warning.
- **Limitations and remaining work** — The bounded, single-sheet XLSX adapter accepts catalog headers. Versioned institutional templates, template mapping and exports belong to Phase 06, which requires separate authorization. Core legacy files and the legacy database were preserved.
- **Commit and push verification** — Locate this commit with `git log -1 --format=%H --fixed-strings --grep="feat(phase-05): implement academic data management" -- DEVELOPMENT_PROGRESS.md`. Fetch and verify the resulting commit against `origin/codex/schedora-rebuild`.

## Rebuild Phase 04 — Multi-tenancy, identity and access control

- **Status** — Identity and scoped access implemented. Phase 04 acceptance passed locally.
- **Completed work** — Added SaaS and fixed-university on-premise modes, Argon2id local login, invitation activation, password recovery, hashed revocable sessions, Origin and CSRF checks, database-backed rate limits, optional encrypted TOTP and nine initial roles. Protected university course and personal reads with scoped grants, forced PostgreSQL row-level security and a dedicated runtime database role. Grant revocation invalidates matching pending invitations.
- **Modified modules** — Added the identity package and API, migration `20261208_03`, restricted-role provisioning and negative integration tests. Updated Compose, CI, [permissions](PERMISSION_MATRIX.md#greenfield-phase-04), [security architecture](SECURITY_ARCHITECTURE.md#greenfield-phase-04), API documentation and the rebuild runbook.
- **Verification** — Upgraded the isolated Phase 03 database, confirmed zero Alembic drift and verified Compose readiness under the restricted role. Passed 23 Pytest cases including 13 PostgreSQL integration cases. Identity cases cover forged tenants, cross-scope and personal reads, privilege escalation, reserved export/job/file permission denial, grant revocation and pending invitation invalidation, on-premise scope, recovery replay, session expiry, CSRF and MFA replay. Passed Ruff lint and format, strict mypy, five Vitest cases, two desktop/mobile Playwright checks, Prettier, ESLint, TypeScript and the frontend build. FastAPI emitted one upstream OpenTelemetry deprecation warning.
- **Limitations and remaining work** — Identity currently operates through APIs and the provisioning CLI. Delivery workflows were tested with a controlled mail adapter. Live SMTP and institution-specific deployment remain unverified. OIDC is deferred until a provider requirement is confirmed. Job, file and export routes belong to later phases. Phase 05 requires separate authorization. Core legacy files and the legacy database were preserved.
- **Commit and push verification** — Locate this commit with `git log -1 --format=%H --fixed-strings --grep="feat(phase-04): implement identity and access control" -- DEVELOPMENT_PROGRESS.md`. Fetch and verify the resulting commit against `origin/codex/schedora-rebuild`.

## Rebuild Phase 03 — Academic domain model and database architecture

- **Status** — Academic persistence and internal command services implemented. Phase 03 acceptance passed locally.
- **Completed work** — Added 39 normalized PostgreSQL tables across academic catalogs, curricula, people, enrollment, facilities, calendars, recurring sessions, teaching assignments and workload. Added tenant and semester foreign keys, restrictive deletion, scoped row policies, archive state and optimistic revisions. Added course, semester, enrollment, professor assignment, occurrence and workload commands plus deterministic synthetic seed data.
- **Modified modules** — Added `rebuild/backend/schedora/academics/`, migration `20261208_02` and PostgreSQL integration tests. Updated the rebuild CI workflow and runbook, [domain model](DOMAIN_MODEL.md#greenfield-phase-03), [database schema](DATABASE_SCHEMA.md#greenfield-phase-03) and [architecture](ARCHITECTURE.md).
- **Verification** — Upgraded the isolated Phase 02 database to revision `20261208_02`, confirmed zero Alembic drift and verified stack startup. Passed 19 Pytest cases including nine PostgreSQL integration cases covering upgrade/downgrade/re-upgrade in a disposable database, synthetic replay, relationship integrity, scoped access, stale revisions, history protections and qualification. Passed Ruff lint and format, strict mypy, five Vitest cases, two desktop/mobile Playwright checks, Prettier, ESLint, TypeScript and the frontend build. FastAPI emitted one upstream OpenTelemetry deprecation warning.
- **Limitations and remaining work** — Academic commands are internal. Authenticated scope resolution and restricted runtime grants enter Phase 04. Calendar expansion, institutional credit formulas and scheduling are later phases. The legacy database and application were preserved.
- **Commit and push verification** — Locate this commit with `git log -1 --format=%H --fixed-strings --grep="feat(phase-03): implement academic domain models" -- DEVELOPMENT_PROGRESS.md`. Fetch and verify the resulting commit against `origin/codex/schedora-rebuild`.

## Rebuild Phase 02 — Requirements reconciliation and application foundation

- **Status** — Reconciliation and foundation acceptance passed locally.
- **Completed work** — Reconciled the legacy audit and confirmed requirements in the [traceability matrix](docs/rebuild/requirements-traceability.md). Updated requirement precedence and the roadmap. Created the [isolated foundation](rebuild/README.md) with FastAPI, Pydantic settings, SQLAlchemy PostgreSQL connection management, Alembic, structured logs, centralized errors, versioned health routes, explicit CORS, React, Persian RTL, Compose and CI.
- **Verification** — Fresh image dependency installs, isolated PostgreSQL volume initialization, Alembic upgrade to `20261208_01`, migration drift check and final Compose startup passed. Both health endpoints responded successfully. Passed 10 Pytest cases, five Vitest cases, two Playwright desktop/mobile cases using installed Chrome, Ruff lint and format, strict mypy, Prettier, ESLint, TypeScript and the frontend build. The FastAPI dependency emitted one OpenTelemetry deprecation warning. The clean frontend install reported zero npm audit vulnerabilities.
- **Scope** — No academic models or workflows in this phase. The initial migration establishes its own chain. Background processing, Redis and Celery are deferred until a product use case requires a worker. Open institutional decisions remain in the rebuild requirements.
- **Commit and push verification** — Locate this commit with `git log -1 --format=%H --fixed-strings --grep="feat(phase-02): establish application foundation" -- DEVELOPMENT_PROGRESS.md`. Fetch and verify the resulting commit against `origin/codex/schedora-rebuild`.

## Rebuild Phase 01A — Legacy project discovery and technical audit

- **Status** — Read-only source and design audit complete for legacy baseline `c592c1b`.
- **Completed work** — Documented the tracked architecture, runtime routes, schema and migration guards, institutional journeys, test scope and operational gaps. Classified 19 findings and mapped them to rebuild requirements. Recorded a publication evidence integrity gap and recommended verification for the new implementation.
- **Modified files** — Added six documents under [the audit directory](docs/legacy-audit/README.md) and updated this progress record.
- **Acceptance and checks** — Source traceability, Markdown links and fences, whitespace, intended paths and preservation of legacy tracked files verified. The inspection ran no application tests, deployment jobs or migrations and opened no database.
- **Limitations and remaining work** — Real data and sample content, installed schema, live integrations and staff practices remain unverified. Phase 02 requires separate authorization.
- **Commit and push verification** — Locate this commit with `git log -1 --format=%H --fixed-strings --grep="docs(phase-01a): audit legacy Schedora implementation" -- DEVELOPMENT_PROGRESS.md`. Fetch the dedicated remote branch and verify ancestry against `origin/codex/schedora-rebuild`.

## Rebuild Phase 01 — Product and technical documentation

- **Status** — Documentation phase complete on the dedicated rebuild branch. The existing Phase 00–04 records below describe the legacy implementation.
- **Completed work** — Established the [rebuild specification](docs/rebuild/README.md), covering product requirements, institutional decisions, architecture, schema, API, CP-SAT, independent validation, Match Score, permissions, global approval, Persian UI and phased acceptance gates.
- **Modified files** — Added four documents under `docs/rebuild/` and updated this progress record.
- **Acceptance and checks** — Documentation coverage, repository links, code fences, phase numbering, Git whitespace and legacy-file isolation verified. Application checks are outside the documentation gate.
- **Limitations and remaining work** — Institutional decisions remain open as recorded in the specification. Phase 02 requires separate authorization. No pilot or performance evidence has been collected for the rebuild.
- **Commit and push verification** — Locate this commit with `git log -1 --format=%H --fixed-strings --grep="docs(phase-01): define greenfield Schedora rebuild" -- DEVELOPMENT_PROGRESS.md`. Fetch the dedicated remote branch and verify that the printed commit is an ancestor of `origin/codex/schedora-rebuild` with `git merge-base --is-ancestor`.

## Phase 00 — Schedora Repository Setup and Git Workflow

- **Implementation status** — Repository setup files implemented. Phase 00 closes when the phase commit is verified on GitHub.
- **Completed features** — Verified the official checkout and synchronized `main` with `origin/main`. Documented the mandatory workflow for Phases 01–24, added ignore rules and a safe environment template, and preserved the existing README and history.
- **Modified modules** — Repository configuration in `.gitignore` and `.env.example`, and project documentation in `AGENTS.md` and this file.
- **Test results** — Verified ignore behavior and environment template inclusion with `git check-ignore`. Checked staged whitespace with `git diff --cached --check` and reviewed the staged files for secrets and unintended content.
- **Acceptance criteria status** — Repository identity, synchronization, README preservation, required files, and repository checks passed. The remote verification below confirms publication.
- **Known limitations** — The repository has no application code or configured unit, integration, regression, lint, formatting, or type-checking commands. Git whitespace checking applies to this phase.
- **Remaining tasks** — Phase 00 has no remaining tasks once the remote verification below passes. Phase 01 is outside this phase.
- **Commit hash and push status** — Git computes the phase commit hash from the committed contents. Run the following in a checkout with the phase commit in local history. A successful ancestry check verifies that GitHub's `main` contains the printed commit.

  ```bash
  phase_commit=$(git log -1 --format=%H --fixed-strings \
    --grep='chore(phase-00): initialize Schedora repository' -- DEVELOPMENT_PROGRESS.md)
  test -n "$phase_commit" &&
    printf '%s\n' "$phase_commit" &&
    git fetch origin &&
    git merge-base --is-ancestor "$phase_commit" origin/main &&
    printf '%s\n' 'Push status: verified on origin/main'
  ```

## Phase 01 — Enterprise University Timetabling Product Definition

- **Implementation status** — Product definition complete. Application implementation and pilot validation remain future work.
- **Completed features** — Documented product and deployment scope, personas and permissions, the semester lifecycle, institutional policy decisions, academic invariants, solver evidence requirements, acceptance cases, proposed performance targets, delivery phases, and operational risks.
- **Modified modules** — Updated `AGENTS.md` and this progress record. Added `PRODUCT_REQUIREMENTS.md`, `BUSINESS_RULES.md`, `USER_STORIES.md`, `ACCEPTANCE_CRITERIA.md`, `DEVELOPMENT_ROADMAP.md`, and `RISK_REGISTER.md`. This phase changed documentation only.
- **Test results** — Verified Markdown links and fenced blocks, identifier and acceptance coverage, continuous roadmap phase numbering, preservation of Phase 00 content, and Git whitespace. Reviewed all phase files for sensitive and unintended content. Application unit, integration, and regression tests, lint, formatting, and type checking have no configured commands.
- **Acceptance criteria status** — Phase 01 definition gate passed. AC-01 through AC-18 require implementation and later evidence. Performance and availability targets remain proposals pending sponsor approval. No benchmark or pilot results are recorded.
- **Known limitations** — Institutional rules, workload assumptions, data access, and pilot sponsorship still require confirmation by accountable owners. Production readiness requires real-world pilot validation and sign-off.
- **Remaining tasks** — Confirm GitHub publication. Phase 02 architecture and institutional discovery are planned for a separately started phase.
- **Commit hash and push status** — The following lookup prints the phase commit and verifies that `origin/main` contains it.

  ```bash
  phase_commit=$(git log -1 --format=%H --fixed-strings \
    --grep='docs(phase-01): define product requirements' -- DEVELOPMENT_PROGRESS.md)
  test -n "$phase_commit" &&
    printf '%s\n' "$phase_commit" &&
    git fetch origin &&
    git merge-base --is-ancestor "$phase_commit" origin/main &&
    printf '%s\n' 'Push status: verified on origin/main'
  ```

## Phase 02 — Enterprise Software Architecture and Engineering Foundation

- **Implementation status** — Modular monolith and local engineering foundation implemented.
- **Completed features** — Added the FastAPI application and health contracts, PostgreSQL and Alembic, Redis-backed Celery workers with durable tenant-scoped job state, a React/Vite service status frontend, typed inference and local-time conversion foundations, local and S3-compatible storage adapters, and an observability profile. Pinned application dependencies and established GitHub Actions and pre-commit gates.
- **Modified modules** — Added `backend/`, `frontend/`, `ops/`, `compose.yaml`, workflow and hook configuration, [architecture](ARCHITECTURE.md), [API standards](API_STANDARDS.md), [coding standards](CODING_STANDARDS.md), and three [architecture decisions](docs/adr). Updated the README and development environment template.
- **Test results** — Passed 12 backend tests in the Python 3.12 Compose image, including two live PostgreSQL, Redis, and Celery integration tests. Passed nine Vitest cases, one Playwright browser check against Compose, Ruff lint and format, mypy, ESLint, Prettier, TypeScript, and the frontend build. Alembic reported no schema drift. Verified a Locust health smoke, Prometheus scraping, Grafana provisioning, and OpenTelemetry trace reception. Used the matching Chromium build from a cached official Playwright image because the browser download was unavailable locally.
- **Acceptance criteria status** — Phase 02 passed its architecture, module boundaries, startup, foundational checks, and operational smoke gate. Verified API and worker health, worker CPU and memory limits, durable dispatch, cancellation and timeout state, the shared local volume, and migration execution. Full product acceptance cases, including academic access control and deployment recovery exercises, remain for later phases.
- **Known limitations** — The published development API exposes health and telemetry. Academic records, identity grants, authenticated academic endpoints, and real scheduling are later phases. The S3 adapter test uses a mock client. Release performance, production deployment, and pilot validation remain future work.
- **Remaining tasks** — Verify GitHub publication. Phase 03 requires a separately started phase.
- **Commit hash and push status** — The following lookup prints the phase commit and verifies that `origin/main` contains it.

  ```bash
  phase_commit=$(git log -1 --format=%H --fixed-strings \
    --grep='feat(phase-02): establish application architecture' -- DEVELOPMENT_PROGRESS.md)
  test -n "$phase_commit" &&
    printf '%s\n' "$phase_commit" &&
    git fetch origin &&
    git merge-base --is-ancestor "$phase_commit" origin/main &&
    printf '%s\n' 'Push status: verified on origin/main'
  ```

## Phase 03 — Academic Domain Model and Database Architecture

- **Implementation status** — Normalized academic and scheduling persistence, domain services, and synthetic seed implemented.
- **Completed features** — Added 83 tenant-scoped academic and scheduling tables, semester-aware relationships, row security, optimistic versions, audited immutable snapshot capture, and sealed schedule evidence. Implemented scoped offerings, qualified co-teaching and workload allocation, and draft placement and sealing services.
- **Modified modules** — Added SQLAlchemy models, the scoped repository, domain rules, application services, synthetic seed CLI, and migration `20261203_02`. Added [domain model](DOMAIN_MODEL.md) and [database schema](DATABASE_SCHEMA.md) documentation and updated the architecture and README.
- **Test results** — Passed 23 backend tests on Python 3.12 and PostgreSQL 16 in Compose, nine Vitest tests, and one Chromium end-to-end smoke. Ruff lint and formatting, mypy, ESLint, Prettier, TypeScript, frontend build, seed replay, and Alembic drift checks passed. Existing worker tests passed against the upgraded schema.
- **Acceptance criteria status** — Phase 03 passed. Verified tenant- and semester-scoped foreign keys, row security with a restricted role and absent context, stale concurrent writes, qualification coverage, separate workload credits, snapshot replay and immutability, sealed placements, and blocked partial publication. A scratch PostgreSQL database verified migration from Phase 02, downgrade and re-upgrade, with existing job data preserved.
- **Known limitations** — Privileged development database roles can bypass row security, while foreign keys continue to enforce tenant references. Production role integration, authenticated grants, recurrence expansion, solver execution, institutional workload evaluation, and workflow enforcement are planned separately.
- **Remaining tasks** — Verify GitHub publication. Phase 04 requires a separately started phase.
- **Commit hash and push status** — The following lookup prints the phase commit and verifies that `origin/main` contains it.

  ```bash
  phase_commit=$(git log -1 --format=%H --fixed-strings \
    --grep='feat(phase-03): implement academic domain models' -- DEVELOPMENT_PROGRESS.md)
  test -n "$phase_commit" &&
    printf '%s\n' "$phase_commit" &&
    git fetch origin &&
    git merge-base --is-ancestor "$phase_commit" origin/main &&
    printf '%s\n' 'Push status: verified on origin/main'
  ```

## Phase 04 — Multi-Tenancy, Identity and Enterprise Access Control

- **Implementation status** — Enterprise identity, tenant isolation, and access controls implemented for the current API and browser account flows.
- **Completed features** — Added university memberships and nine roles with organizational scopes, account activation and invitations, local login, password recovery, revocable sessions, optional TOTP and explicitly bound OIDC, same-origin request protection, rate limits, tenant-scoped jobs and files, tenant audit, export controls, and privacy retention.
- **Modified modules** — Updated the FastAPI application, identity and tenant services, PostgreSQL models and migration `20261203_03`, runtime role grants, Redis rate protection, Celery job persistence and dispatch, storage adapters, Compose, and the React account screen. Added the [permission matrix](PERMISSION_MATRIX.md) and [security architecture](SECURITY_ARCHITECTURE.md).
- **Test results** — Passed 29 backend tests in the Python 3.12 Compose image, nine Vitest tests, and two Chromium end-to-end checks. Ruff lint and formatting, mypy, ESLint, Prettier, TypeScript, frontend build, dependency lock validation, and Alembic drift checks passed. Verified restricted-role worker dispatch and local mail spool permissions separately.
- **Acceptance criteria status** — Phase 04 passed its local quality gate. The automated restricted-role API tests deny cross-tenant courses, schedules, reports, files, jobs, and audit history. Checks include forged tenant and scope identifiers, unauthorized direct calls, session expiration, sliding idle refresh, revocation, grant changes, personal published schedule access, denied exports, and single-university mode. Verified signed OIDC token, PKCE, state and nonce validation with a controlled provider. Migration checks preserve existing jobs through upgrade, downgrade, and re-upgrade.
- **Known limitations** — SSO uses one configured issuer per deployment. Verification used a controlled identity provider, local mail delivery, and local or mocked object storage. Organization-specific identity providers, SMTP relays, cloud storage policies, and production pilot validation remain deployment work.
- **Remaining tasks** — Verify the idle timeout correction on GitHub. Phase 05 requires a separately started phase.
- **Commit hash and push status** — The initial implementation commit `6426be0f8bf8f3ef47771c34b70e45b09a8714b0` was verified on `origin/main` and passed GitHub Actions. The lookup below verifies the idle timeout correction.

  ```bash
  idle_fix=$(git log -1 --format=%H --fixed-strings \
    --grep='fix(phase-04): honor configured session idle timeout' -- DEVELOPMENT_PROGRESS.md)
  test -n "$idle_fix" &&
    printf '%s\n' "$idle_fix" &&
    git fetch origin &&
    git merge-base --is-ancestor "$idle_fix" origin/main &&
    printf '%s\n' 'Push status: verified on origin/main'
  ```
- **Next phase** — Phase 27, after explicit user approval, beginning with unified Persian navigation and mobile overflow acceptance as specified in the audit roadmap.

## Phase 26 — Product reality audit

- **Status** — Audit documentation completed. No product implementation started.
- **Completed** — Inspected actual rebuild source, frontend routes, backend/domain and solver services, example files, past phase evidence, policies, dashboards, reports, operations and browser journeys. Created the 12 requested audit documents.
- **Modified modules** — Audit documentation only, plus this progress entry. No application source, schema or migration files changed.
- **Verification** — 74 backend unit tests passed, with 59 deselected and two read-only-cache warnings. Playwright reported 59 passed and two skipped. Live synthetic API probes returned 200 for dashboard, draft, solver job, governance submission and publication. Dashboard widths fit at 1440/820/390 px. Timetable editor scroll width was 559 px at 390 px. Original example SHA-256 comparison matched all 27 files. git diff --check passed.
- **Acceptance status** — Audit evidence and roadmap documented. Product readiness is not established. Four traceability items remain institution-blocked. Historical Phase 23 release gate includes unresolved critical image findings. No institutional pilot occurred.
- **Known limitations** — Browser app ran using cached image dependencies after the configured registry returned HTTP 403. Full integration suite and Phase 23 gate were not rerun. Browser CRUD/governance/editor specs often mock APIs. Mobile editor overflow remains.
- **Remaining tasks** — Review, commit and push audit documentation to the dedicated rebuild branch.
- **Commit hash and push status** — Verify the phase commit using git log and the remote ancestry check.
- **Next phase** — Phase 27, after explicit user approval, beginning with unified Persian navigation and mobile overflow acceptance as specified in the audit roadmap.
