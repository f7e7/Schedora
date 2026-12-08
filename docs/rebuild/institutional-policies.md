# Institutional policy management

Phase 08 implements G28 through the existing authenticated Rebuild API. Policies are immutable revisions with separate append-only decisions. Configure a category, provenance source, priority, effective local academic dates, scoped owner and a named independent reviewer. A new draft never becomes effective by creation or approval alone.

## Scope and precedence

A selector may be university-wide or target one faculty, department or program. A semester can narrow any of these selectors. The service derives parent faculty and department from current tenant-scoped academic records. Semester-scoped intervals must fit the semester. The effective interval is half-open `[starts_on, ends_before)` using Gregorian academic dates and no clock conversion. Supply the schedule's local academic date to resolve a policy. The administrative activation and explicit expiry guards use the current UTC civil date. A future-dated approved activation contributes only on dates in its effective interval.

Each revision has an explicit integer priority. The largest number wins among activated applicable versions. Organizational specificity and creation time provide no implicit priority. Overlapping effective intervals at the same rank for the same category and compatible scopes block activation. Resolution also fails closed if overlapping equal ranks are encountered, for example after an academic hierarchy change. The response includes the selected immutable version, activation decision, source, effective interval, payload and lower-priority references. A missing match returns `unresolved` and no payload.

## Revision and authorization

- Creation records the authenticated owner and requires the membership ID of a different enabled university administrator. The reviewer can obtain their membership ID from `GET /universities/{id}/me/grants`. University and education managers can draft within their grant. Faculty and department managers can draft for covered organizational scopes. Students, professors and platform-only administrators have no policy grant.
- The owner submits. The named reviewer approves or rejects, then activates an approved revision. The same reviewer can record expiry after the exclusive end. Actions require a reason and the last decision sequence as `expected_revision`. Grant checks rerun inside the same university-locked transaction as the decision. Replayed and stale decisions return `409`.
- Create a successor with `previous_id` pointing to the latest revision. This allows correction of blocked or unfinished proposals. Only the latest revision can advance toward activation. The category and exact scope stay fixed for the series. Activation can name an overlapping earlier active revision of the same series with `replaces_id`. The transaction appends a supersession event to the old revision at the new start date, preserving old content and its earlier dated applicability. An already expired interval stops matching even if no expiry decision has been recorded.
- Read-only auditors and scheduling operators may inspect within their effective scopes. For exact-scope listing, pass the desired selectors. Resolution can return an inherited policy applicable to the caller's authorized target. PostgreSQL uses forced tenant RLS, restrictive foreign keys and append-only triggers.

## Category configuration

| Category | Intended content |
| --- | --- |
| `workload` | Approved limits, appointment periods, units and conversion |
| `constraints` | Approved hard and negotiable predicate definitions |
| `negotiable_conflicts` | Integer `budget` from 0 to 5 and distinct `eligible_constraints` rule keys |
| `course_merge` | Explicit source-enrollment threshold, curriculum equivalency eligibility and additional approver accounts for [merge decisions](recommendations.md) |
| `resource_intervals` | Travel and setup interval rules |
| `publication` | Approval, publication and amendment rules |
| `academic_constraints` | Other approved academic policy documents |

The six non-budget categories accept bounded JSON configuration with a cited source. Phase 08 stores these documents as data. Domain evaluation and supported rule keys belong to later phases. The negotiable budget cannot waive hard constraints. No seed or runtime default supplies institutional values. See the [decision register](institutional-decision-register.md).

## API and evidence

All operations below are relative to `/api/v1/universities/{university_id}/policies`. Writes use the existing same-origin cookie and CSRF contract.

| Path | Contract |
| --- | --- |
| `POST /` | Create using `scope`, `category`, `starts_on`, `ends_before`, `priority`, `source`, `payload`, `approver_id` and optional `previous_id`. Returns immutable version and its first decision. |
| `GET /` | List exact scope with optional bounded `offset` and `limit`. |
| `GET /{policy_id}` | Read immutable version and complete decision chain. |
| `POST /{policy_id}/decisions/{action}` | Submit, approve, reject, activate or expire with `expected_revision` and `reason`. Optional `replaces_id` on activation. |
| `GET /resolve` | Supply `category`, effective date `on` and optional scope selectors as query fields. Returns rule explanation and version evidence or explicit unresolved status. |

The internal `InstitutionalPolicies.resolve_in_transaction` service can be called within the tenant's snapshot transaction. A later snapshot should persist the returned reference, payload and evaluation date, then bind solver evidence to that snapshot. Policy decisions never modify existing snapshot or publication data. A later live lookup can resolve different inputs after a new activation or organizational change.
