# Rebuild roadmap and acceptance gates

[Product scope](README.md) · [Testable traceability matrix](requirements-traceability.md)

Each phase needs separate authorization. A closure phase owns the remaining acceptance tests for the listed requirements. Earlier phases shown in the matrix identify implementation to reuse or dependencies. Existing calendars, identity, catalogs and workbook endpoints remain the starting point for their respective extensions.

| Phase | Delivery and verification | Open requirements closed by this phase |
| --- | --- | --- |
| 01–07 | Product/design, legacy audit, foundation, domain, identity, management, Excel and calendar. Use the [progress record](../../DEVELOPMENT_PROGRESS.md) for phase-specific evidence. | See existing greenfield evidence in the matrix. |
| 08A | Requirements coverage audit, provenance and delivery reconciliation. | Documentation only. |
| 08 | [Institutional policy lifecycle and precedence](institutional-policies.md). G28 is implemented with synthetic conflict-budget fixtures. The institution still owns the [pending choices](institutional-decision-register.md). | — |
| 09 | [Dated rule evaluation](academic-rule-evaluation.md), hierarchy and curriculum pin regression, scoped curriculum relationships, plus group counts and reconciliation. G02–G06 and G29 are verified. | — |
| 10 | [Immutable semester input and independent validator](semester-validation.md). G08, G09, G11–G13, G23–G25, G27 and G30 are implemented. Global pool validation and frozen evidence prepare G26 and G36 integrations. | — |
| 11 | [CP-SAT feasibility and PostgreSQL jobs](cp-sat-jobs.md). G31–G33, G37 and G38 are implemented with witness, finite infeasibility and unproved outcomes. G46 has native and independent evidence. | — |
| 12 | [Lexicographic objectives, alternatives and Match Score](optimization.md). G34, G35 and G45 are verified. G46 now includes exact objective proof and score evidence. | — |
| 13 | [Evidence-based infeasibility diagnosis](infeasibility-diagnosis.md). Exact-run replay, bounded probes and Persian evidence view. G38 and G39 verified. | — |
| 14 | [Explicit partial planning](partial-planning.md) with hard-valid placements, a residual ledger and database isolation. G40 verified. | — |
| 15 | [Verified corrections and course merge decisions](recommendations.md). G14, G15, G41 and G42 tested within approved same-department and finite-search scope. | — |
| 16 | [Scoped manual editing and placement locks](draft-editing.md). G43 verified; G36 adds independent draft validation. | — |
| 17 | [Isolated scenarios and incremental repair](scenarios.md). G44 verified with locked and elapsed preservation, dependency expansion and comparison. | — |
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

**Next phase** · Phase 18, departmental selections, composite validation and presidential decisions.
