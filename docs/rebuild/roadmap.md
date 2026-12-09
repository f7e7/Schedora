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
| 18 | [Department selection and presidential review](governance.md). G26 and G46–G49 verified; G50 has immutable governance evidence. | — |
| 19 | [Controlled publication, amendments and in-app notifications](publication.md). G36 and G50–G53 verified with synthetic policies. The university supplies its own approved publication policy and delegates the publisher grant. | — |
| 20 | [Personal portals, scoped reports, integration accounts and selected-revision exports](reports-and-integrations.md). G55 and G57–G60 implemented. G61 has all functional formats. Dashboard work can reuse the same projections. | — |
| 21 | [Persian localization, RTL exports and accessibility](persian-accessibility.md). G61 and G69–G72 verified for implemented flows with real-API browser and export tests. | — |
| 22 | [Production deployment, monitoring and recovery](production-operations.md). G62, G66 and G67 verified with two Compose profiles and a clean restore. Technical G65 and G76 evidence complete for the synthetic environment. | — |
| 23 | [Verification report](phase-23-verification.md). Product regression, SaaS campus isolation and synthetic recovery passed. The technical release gate failed on unresolved PostgreSQL and recovery image findings. | G68 and G76 still have release or institutional conditions |
| 24 | Verify institution-approved recovery targets and complete the witnessed production pilot. Requires Phase 25 and final Phase 23 release evidence. | G65, G74 |
| 25 | [Role dashboards](dashboards.md) for all eleven roles. G54 and dashboard G72 verified against real APIs with scoped PostgreSQL fixtures and three browser widths. | — |

**Delivery order after Phase 08A** — 08 through 21, then Phase 25 before the final Phase 23 quality gate and the Phase 24 pilot. Phase 22 can proceed after its feature dependencies are available. Phase 25 is an additional dashboard delivery phase with an explicit position before release.

Use synthetic fixtures to prove edge cases and objective priority. Use PostgreSQL integration tests for permission boundaries, transactional behavior and historical evidence, and Playwright for real authorized Persian journeys. Keep mocked UI tests for deterministic error states and use live-backed checks for acceptance. Record observed outcomes and unresolved decisions in development progress.

**Next gate** · Resolve the remaining Phase 23 image findings and repeat release verification before Phase 24.
