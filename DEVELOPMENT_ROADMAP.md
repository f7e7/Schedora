# Schedora development roadmap

The [greenfield roadmap](docs/rebuild/roadmap.md) governs rebuild delivery, with acceptance coverage in the [rebuild traceability matrix](docs/rebuild/requirements-traceability.md).

Phase 00 established the repository and Git workflow. Phase 01 defines the product. Phases 02–24 are planned. Use the [engineering and Git contract](AGENTS.md) at every phase boundary. Acceptance IDs refer to [Acceptance criteria](ACCEPTANCE_CRITERIA.md). A phase may produce only part of the evidence for a criterion that spans multiple phases.

## Foundation and academic data

- **Phase 00 · Repository and Git workflow.** Exit with a verified remote commit, repository protections, and progress tracking.
- **Phase 01 · Enterprise product definition.** Exit with reviewed product scope, business rules, stories, risk ownership, acceptance cases, and pilot gates.
- **Phase 02 · Application architecture.** Define trust boundaries, data and API ownership, asynchronous jobs, deployment profiles, and an architecture baseline. Establish test and quality gates. AC-01, AC-16.
- **Phase 03 · Academic domain models.** Build PostgreSQL schema, migrations, scope and reference integrity for the academic hierarchy, offerings, resources, and alignments. AC-01, AC-02.
- **Phase 04 · Identity, permissions, and audit.** Deliver explicit tenant scoping, delegations, service identities, and audit trails. AC-01.
- **Phase 05 · Shared validation and administration.** Deliver manual forms and shared domain validation and API services for academic and resource data. AC-02, AC-03, AC-05.
- **Phase 06 · Excel import and export.** Ship versioned templates, preview, normalized diagnostics, transactional commit, and replay protection. AC-03, AC-14.
- **Phase 07 · Calendars and recurrence.** Model campus-local teaching windows, term weeks, exceptions, and allowed recurrence candidates. AC-04.
- **Phase 08 · Institutional policy configuration.** Implement scoped precedence, effective dating, approvals, and missing-policy diagnostics. AC-04, AC-06.
- **Phase 09 · Explainable expert system.** Implement versioned facts, rules, and explanation traces for a reproducible snapshot. AC-06.
- **Phase 10 · Full-semester model and independent validator.** Specify the model inputs and build separate validation of occurrence-level academic and resource constraints and contact time. AC-04, AC-05, AC-07.

## Scheduling and decision support

- **Phase 11 · CP-SAT scheduling engine.** Solve pinned term snapshots asynchronously and preserve outcome and termination semantics. AC-07.
- **Phase 12 · Multi-objective optimization and alternatives.** Deliver configurable priorities, scoring evidence, and distinct validated results. AC-08.
- **Phase 13 · Infeasibility diagnosis.** Deliver evidence-backed conflicts and trace them to model inputs and policy. AC-09.
- **Phase 14 · Best-effort partial schedules.** Deliver hard-valid assigned occurrences and explicit outstanding academic obligations. AC-10.
- **Phase 15 · Minimum-change recommendations.** Verify single and combined admissible actions, track bounds, and distinguish proven minima from verified fixes without proof of minimality. AC-09.
- **Phase 16 · Manual editing and assignment locks.** Enforce revisions, authorization, conflicts, and field-level locks in drafts. AC-11.
- **Phase 17 · What-if scenarios and incremental repair.** Isolate scenarios and verify repair scope and disruption against a baseline revision. AC-11.

## Publication, operations, and pilot

- **Phase 18 · Approval and schedule versioning.** Implement review and revision-specific approvals, independent validation evidence, and stable history. AC-12.
- **Phase 19 · Publication, amendments, and notifications.** Activate verified revisions atomically and deliver tracked change events to affected recipients. AC-12, AC-13.
- **Phase 20 · Timetable views and export formats.** Deliver revision-consistent Excel, PDF, CSV, JSON, and iCalendar exports and scoped views. AC-14.
- **Phase 21 · Persian and English localization and accessibility.** Verify RTL and LTR across critical workflows, outputs, and notifications. Internationalize components as they are built. AC-15.
- **Phase 22 · SaaS and on-premise operations.** Deliver deployment parity, observability, backup and recovery, and controlled upgrades. AC-16.
- **Phase 23 · Quality and security verification.** Run scenario regression, isolation, recovery, accessibility, and performance verification against approved profiles. Resolve release blockers. AC-01 through AC-17.
- **Phase 24 · Production deployment preparation and pilot.** Establish pilot sponsorship and sign-off authority, onboard approved institutional inputs and real data, exercise operating procedures, stage controlled deployment, and apply the pilot exit gate. AC-18.

Institutional discovery begins before domain and rule configuration decisions are finalized. Confirm data ownership, privacy obligations, campus calendars, contact-time and workload rules, and the pilot baseline with responsible owners. The roadmap makes no timing or capacity commitments.
