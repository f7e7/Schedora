# Rebuild roadmap and acceptance gates

[Phase 01 index](README.md)

Each phase needs its own authorization and commit. Existing progress on the legacy implementation supplies reference evidence. Rebuild phases require their own verification.

| Phase | Deliverable and exit evidence |
| --- | --- |
| 01 | Confirmed requirements, open policy decisions, greenfield architecture, schema and API contracts, scheduling and independent validation, permissions, workflow and Persian screen map. Verify links, coverage and legacy preservation. |
| 02 | Reconcile legacy findings and confirm requirement precedence in the [traceability matrix](requirements-traceability.md). Bootstrap isolated Compose, FastAPI, PostgreSQL, Alembic, React and CI. Verify clean installation, migration, startup, health and Persian RTL browser smoke. |
| 03 | Academic domain and curriculum persistence. Verify cohort pinning, term and university integrity, equivalencies and version concurrency. |
| 04 | Identity and scoped access. Verify multi-role grants, revocation, unauthorized direct requests and tenant isolation. |
| 05 | [Academic data management](academic-data-management.md), scoped CRUD, shared form/API/XLSX validation and atomic bulk preview and confirmation. Verify concurrent edits, audit, duplicate handling, references and denied operations. |
| 06 | [Versioned Excel interchange](excel-interchange.md), scoped error reports and filtered exports. Verify shared diagnostics, input bounds, formula safety, preview isolation and atomic imports. |
| 07 | [Academic calendar and recurrence](academic-calendar.md). Verify campus calendars, working days, time slots, parity, exceptions, full-term occurrence materialization and overlap checks. |
| 08 | Institutional policies. Verify approvals, effective scope, budget bounds and precedence conflicts. |
| 09 | Explainable rule evaluation. Verify the source and version of each derived fact or warning. |
| 10 | Full-semester model inputs and independent validator. Verify contact minutes, qualification, availability, overlaps, capacity and distinct-course counting with synthetic edge cases. |
| 11 | CP-SAT and durable jobs. Verify feasible, infeasible, inconclusive, cancellation and lease recovery paths. |
| 12 | Lexicographic objectives, alternatives and Match Score. Verify priority dominance, truncated proof and duplicate avoidance with small enumerated fixtures. |
| 13 | Infeasibility diagnosis. Verify evidence and distinguish proven budget conflicts from inconclusive hypotheses. |
| 14 | Partial planning. Verify omitted requirements remain explicit and partial schedules cannot enter approval. |
| 15 | Corrective actions. Verify each reported action with the solver and validator and test proof scope for minimum-change claims. |
| 16 | Manual editing and locks. Verify all saved revisions receive independent validation and stale writes fail. |
| 17 | What-if and repair. Verify isolation, change impact, locks and preservation of elapsed occurrences. |
| 18 | Department selection, global assembly and President review. Verify scope, all decisions, stale submissions and blocking cross-department clashes. |
| 19 | Publication, amendments and notifications. Verify exact revision approval, independent revalidation, atomic activation and authorized distribution. |
| 20 | Personal portals and reports. Verify student, instructor and student-group export scope and agreement with the selected revision. |
| 21 | Persian accessibility. Verify mobile, tablet and desktop layouts, keyboard operation and mixed-direction content across critical flows and outputs. |
| 22 | Operations. Verify install, configuration, migration, backup and restore, monitoring and recovery on the supported deployment topology. |
| 23 | Quality and security. Execute representative regression, isolation, performance and failure-recovery checks against an approved workload. |
| 24 | Production deployment preparation and pilot. Require institution-approved inputs, operating targets, pilot outcomes and accountable sign-off. |

Use synthetic Pytest domain fixtures for exact constraints and scoring examples. Use PostgreSQL integration tests for transaction and concurrency guarantees. Use Playwright for Persian workflows and authorization boundaries, including a case where two independently valid alternatives produce an invalid composite. Run lint, format, typing and applicable test gates in each implementation phase. Capture observed results and unresolved issues in the development progress record.

**Next phase** · Phase 02, greenfield application architecture and engineering foundation.
