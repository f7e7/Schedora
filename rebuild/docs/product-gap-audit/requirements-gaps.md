# Requirements gaps audit

The authoritative 76-row requirement matrix, including IDs, descriptions, source, priority, model, API/service, roles, phase, acceptance criteria, automated tests, pre-audit implementation status and evidence, is [requirements-traceability.md](../../../docs/rebuild/requirements-traceability.md). This overlay records what Phase 26 independently established about product usability. A row marked implemented in the source matrix does not imply a complete user-facing journey. Workflow references link to [28 evaluated workflows](user-workflows.md); API/service and evidence are linked in that original matrix.

| Audit disposition | Count | Interpretation |
| --- | ---: | --- |
| Backend/service evidence exists; browser workflow incomplete or only partly live | 51 | Includes domain setup, scheduling operations, governance, portal/report slices and responsive requirements. Service test evidence exists; task journey remains partial. |
| Live browser-backed role projections verified in this audit | 1 | G54 dashboard slices across roles with real APIs. Full route and linked action evidence remains bounded by test fixture. |
| Institutional decision blocked | 4 | G65, G68, G74, G76 have explicit unresolved acceptance dependencies. |
| Product demo/example workflow missing | 1 new cross-cutting finding | No product import/generator/scenario lab for original examples. |
| Distinct complete user-facing workflows verified end to end | 1 bounded synthetic chain | Solver→validation→composite→exact approval→publication, preseeded synthetic fixture. Not a clean-start institutional workflow. |

Counts are a product-journey audit overlay, not a replacement or reinterpretation of traceability matrix status. The 51 workflows may have different boundaries inside a requirement. One G54 row may cover multiple dashboard slices. Original requirement tests and technical release results are in the linked matrix and [test evidence](test-evidence.md).

## Evidence-informed requirement findings

- Academic catalog G01–G10, calendars G16–G22, snapshot G30, job/solver G31–G38, validation G36, repairs G39–G44, governance G47–G53 and portal/report/export G55–G61 have implementations and phase test evidence. Product pages are fragmented and several acceptance specs mock their APIs. See [architecture](architecture-inventory.md) and [workflows](user-workflows.md).
- G13 instructor preference submission is live and persisted. The preference/workload/assignment journey is incomplete.
- G28 institutional policy lifecycle exists behind services and role dashboard projections; production values remain undecided.
- G35 alternatives and G45 score have real solver/service evidence. Browser comparison and launch coverage is incomplete.
- G43 editor loads real draft and rejects invalid preview, and service tests cover revision/locks. The visual weekly grid is absent and mobile overflow exists.
- G48–G53 governance and publication have exact synthetic backend evidence. Most governance browser workflows are mocked.
- G54 dashboard routes use backend projections and the live role suite tests permissions and responsive dashboards. This does not prove a clean setup, complete linked actions, or every role task.
- G69–G72 have current browser and export evidence described by their Phase 21/25 report; the Phase 26 mobile editor check qualifies overall responsive acceptance.
- G65/G68/G74/G76 remain acceptance-blocked by institutional targets/approval, while Phase 22 technical drills and Phase 23 security evidence remain useful technical inputs.

## Additional cross-cutting findings

| Finding | Priority | Evidence | Needed closure |
| --- | --- | --- | --- |
| Unified navigation and term context absent | P0 | Ten path-dispatched routes, raw UUID context forms | Phase 27 |
| Academic admin is fragmented | P1 | Catalog route/API list and mostly mocked browser CRUD | Phase 28 |
| Example-based onboarding unavailable | P1 | 27 real files inspected; no adapter/generator workflow found | Phase 29 |
| No reproducible synthetic scenario lab | P1 | Scenario repair service exists; no generation workflow | Phase 30 |
| Scheduling operation console lacks complete job launch/evidence chain | P1 | Backend job exists; seeded live read only | Phase 31 |
| Calendar workspace unsuitable for full timetable work | P1 | Mobile scrollWidth 559 at 390 px, no weekly placement grid | Phase 32 |
| Governance front-end chain incomplete | P1 | Mocked browser journey, real API evidence exists | Phase 33 |
| User-facing adoption, guide and witnessed pilot remain | P1 | No institutional sign-off | Phase 36 |
| Release image security finding and target controls open | P0 | Phase 23 report | Phase 35 |

No new requirement is considered institutionally satisfied by synthetic data.
