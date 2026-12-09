# Role dashboards

Open `/dashboard` and select an authorized university, role and semester. The Persian interface uses persisted projections from Phases 18–21. Existing administration and governance pages own their commands.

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

## API contract

- `GET /api/v1/dashboards` returns the actor's selectable universities and effective role keys plus `generated_at`. An effective platform grant adds onboarding rows with university code and name, active university administrator status, pending administrator invitations and database reachability.
- `GET /api/v1/universities/{university_id}/dashboards/{role}` accepts optional `semester_id`, `faculty_id` and `department_id`. The selectors intersect effective grants for the selected role. The response carries scope IDs, term revision, optional snapshot and publication pointers, UTC read time, source timestamp when available, allowed filter options, state, metrics, projection sections and workflow keys. A request without a term returns selector data. Zero means the query found no qualifying records. Historical lists use a recent window with whole-scope counts.
- Unauthenticated requests return 401. An expired role grant on the actor's own membership returns 403 with `dashboard_grant_expired`. Unauthorized roles, tenant or organizational targets return 404. A valid role request with an invalid term returns 404 with `dashboard_invalid_term`. Academic readiness and publication status distinguish missing input, incomplete scheduling and absent publication. Responses use `Cache-Control: no-store`.
- Existing command APIs reauthorize each write. Instructor availability uses the existing digest-protected replacement API. Department selection and presidential review use their pinned round and exact revision commands. Publisher readiness delegates to the existing independent validation and approval preview.

The report projection filters meetings before totals. The job and presidential evidence services require university-level authority for global evidence. Organizational views expose scope-filtered academic readiness, published meetings and eligible department decisions. The auditor view contains no write links. The dashboard API never returns invitation tokens or personal identifiers for other students or instructors.

The PostgreSQL role matrix tests role and scope denials, revisions, zero counts, expiry and revocation. Browser acceptance uses a disposable seeded database and real APIs at desktop, tablet and mobile sizes. The fixture checks indicator changes during persisted onboarding, scheduling, governance and publication. See [G54 and G72](requirements-traceability.md).
