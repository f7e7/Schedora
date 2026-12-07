# Rebuild roadmap and acceptance gates

[Product scope](README.md) · [Testable traceability matrix](requirements-traceability.md)

Each phase needs separate authorization. A closure phase owns the remaining acceptance tests for the listed requirements. Earlier phases shown in the matrix identify implementation to reuse or dependencies. Existing calendars, identity, catalogs and workbook endpoints remain the starting point for their respective extensions.

| Phase | Delivery and verification | Open requirements closed by this phase |
| --- | --- | --- |
| 01–07 | Product/design, legacy audit, foundation, domain, identity, management, Excel and calendar. Use the [progress record](../../DEVELOPMENT_PROGRESS.md) for phase-specific evidence. | See existing greenfield evidence in the matrix. |
| 08A | Requirements coverage audit, provenance and delivery reconciliation. | Documentation only. |
| 08 | Version and approve scoped policy effective dates, precedence, negotiation eligibility and budget, workload and merge rules. Synthetic fixtures exercise two contrasting policies. Obtain the actual decisions from the institutional register. | G28 |
| 09 | Derive explainable versioned facts and warnings. Add targeted hierarchy, term and two-cohort curriculum regressions to existing services. Resolve relationship semantics and connect the authorized program group count to group records. | G02, G03, G04, G05, G06, G29 |
| 10 | Capture immutable full-term input, add instructor/resource windows and enforce component contact obligations, qualifications, capacities and all collision classes in the independent validator. Verify all five existing component kinds in one round trip. | G08, G09, G11, G12, G13, G23, G24, G25, G27, G30 |
| 11 | Deliver CP-SAT with durable jobs, approved patterns, scope checks, hard/negotiable separation and outcome evidence. Preserve failed, cancelled and time-limited outcomes. | G31, G32, G33, G37 |
| 12 | Use the exact nine priorities. Generate complete distinct alternatives, then calculate and persist separate Match Score evidence. | G34, G35, G45 |
| 13 | Verify diagnosed conflicts against the exact run. Distinguish proof from hypotheses and resource limits. | G38, G39 |
| 14 | Deliver opt-in hard-valid partial planning with explicit outstanding occurrences and minutes; exclude it from approval. | G40 |
| 15 | Verify individual and combined changes, gate minimum claims on proof and implement non-mutating merge recommendations with explicit department decisions and transactional application. | G14, G15, G41, G42 |
| 16 | Implement scoped manual editing, locks, revision checks and independent revalidation. | G43 |
| 17 | Implement isolated scenarios and incremental repair with locks, elapsed-lesson preservation and diffs. | G44 |
| 18 | Implement departmental selection, shared-resource composite revalidation, immutable submissions and presidential decisions. Deliver exact revision evidence and block invalid proposals. | G26, G46, G47, G48, G49 |
| 19 | Activate only approved complete freshly validated proposals. Implement amendments, immutable governance history and authorized notification delivery with deduplication. | G36, G50, G51, G52, G53 |
| 20 | Deliver self-only portals, scoped report projections, integration access and selected-revision exports. Dashboard data services reuse these projections. | G55, G57, G58, G59, G60 |
| 21 | Verify Persian-first critical flows, dates/numbers, mixed direction, RTL output and keyboard operation. Implement Persian rendering for files and calendar clients. | G61, G69, G70, G71 |
| 22 | Verify equivalent deployment profiles, observability and restore tooling. Run a synthetic restore drill before the institutional recovery gate. | G62, G66 |
| 23 | Verify security across all data surfaces, approved workload and recovery metrics, least privilege and privacy controls. Add targeted multi-campus SaaS fixture on existing models. Include all Phase 25 workflows in the final test pass. | G01, G63, G68, G76 |
| 24 | Verify institution-approved recovery targets and complete the witnessed production pilot. Requires Phase 25 and final Phase 23 release evidence. | G65, G74 |
| 25 | Ship real backend-backed role dashboards and verify cross-role responsive and accessible journeys. Execute after Phase 21 and before the Phase 23 final gate and Phase 24 pilot. | G54, G72 |

**Delivery order after Phase 08A** — 08 through 21, then Phase 25 before the final Phase 23 quality gate and the Phase 24 pilot. Phase 22 can proceed after its feature dependencies are available. Phase 25 is an additional dashboard delivery phase with an explicit position before release.

Use synthetic fixtures to prove edge cases and objective priority. Use PostgreSQL integration tests for permission boundaries, transactional behavior and historical evidence, and Playwright for real authorized Persian journeys. Keep mocked UI tests for deterministic error states and use live-backed checks for acceptance. Record observed outcomes and unresolved decisions in development progress.

**Next phase** · Phase 08, Institutional policies.
