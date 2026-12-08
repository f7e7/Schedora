# Role dashboards

Phase 25 builds dashboard views on live read projections from Phases 18–21. Phase 05–07 administration forms and readiness checks remain available. Dashboard acceptance uses persistent synthetic records and real API responses.

Reuse [Phase 20 published projections](reports-and-integrations.md) for personal timetables, scoped meeting counts, contact minutes, utilization and coverage. They bind each result to a selected publication revision and apply the same authorization as report exports. Retain the dashboard's action-specific permission checks and show unavailable university-wide metrics explicitly for scoped roles.

| Role | Authorized data and primary actions |
| --- | --- |
| Platform administrator | University provisioning and onboarding state. Platform grants alone expose no academic facts. |
| University administrator | University catalog health, scoped grant and invitation state, calendar and input readiness. Link to authorized administration actions. |
| Education manager | Authorized university or organizational readiness, effective policy and outstanding approvals. Separate grants control activation. |
| Faculty manager | Assigned faculty's department readiness and published report aggregates. |
| Department manager | Own departments' group counts, assignments, merge candidates, alternatives and current selection. |
| Scheduling operator | Scoped semesters, actual run status, coverage, validation, conflicts and revisions. University grant required for global submission. |
| Instructor | Own published classes, workload projection and availability submission. |
| Student | Own published timetable and affected updates. |
| Read-only auditor | Scoped evidence and immutable decision and publication history. Read actions only. |
| University President | University-wide submitted proposal, coverage, validation and exact-revision decisions. |
| Publisher | University-scoped approved revisions, current publication and authorized amendments. |

Use the authenticated actor and explicit effective grants to derive server-side scope. A dashboard response carries the applicable university, term, snapshot or publication revision and freshness metadata. Authorize links and target actions independently. Apply grant filtering before aggregating, and return no unseen population totals. Show actual zero counts and distinguish missing data, invalid term, no published timetable, expired authorization and request failure.

Acceptance changes persisted records then checks that visible metrics update. Each role has a positive and negative API case. Browser checks cover cross-role grant changes, independent direct URL authorization, Persian RTL, mixed script, keyboard and desktop, tablet and mobile widths. See [G54 and G72](requirements-traceability.md).
