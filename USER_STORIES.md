# User stories

The acceptance criterion IDs are defined in [Acceptance criteria](ACCEPTANCE_CRITERIA.md). Role permissions and scoping are defined in [Product requirements](PRODUCT_REQUIREMENTS.md).

- **US-01 · University administrator.** I can set up the academic hierarchy and scope delegated memberships so each administrator sees the correct university, campus, and semester. Outcomes · scope verification and inaccessible records across tenants. AC-01.
- **US-02 · Department data steward.** I can maintain offerings, groups, enrollments, professors, and components and enter the same changes through forms, Excel, or an API. The same rules apply to all inputs. Rejected rows have field diagnostics, and replays create no duplicate writes. AC-02, AC-03.
- **US-03 · Facilities coordinator.** I can reserve rooms, labs, pools, and equipment and record closures and travel or setup requirements. Outcomes · over-capacity and concurrent demand are prevented across sharing departments. AC-05.
- **US-04 · Professor.** I can submit availability and review assigned classes and teaching load without seeing other professors' private details. Outcomes · only approved availability and effective qualifications influence assignment. AC-01, AC-05.
- **US-05 · Registrar and policy owner.** I can configure a semester, calendar, recurrence, and policy precedence and approve the applicable rule set. Week parity, makeup, and exceptions follow the institution's decisions. Missing requirements identify the responsible owner. AC-04, AC-06.
- **US-06 · Scheduler.** I can run a full-semester model and review a trace of the inferred constraints and solver outcome. Outcomes · invalid inputs, timeouts, feasible incumbents, and proven results are distinguishable. AC-06, AC-07.
- **US-07 · Academic planning lead.** I can compare distinct alternatives by objective breakdown and assignment differences. Outcomes · comparisons use equivalent inputs and clearly state proof status. AC-08.
- **US-08 · Scheduler.** I can inspect an infeasible model, evaluate single and combined fixes, and submit a verified proposal. Outcomes · every presented fix holds a full validated witness and scope-limited proof status. AC-09.
- **US-09 · Scheduler.** I can request a best-effort planning schedule when full coverage is unavailable. Assigned meetings are valid, omissions show outstanding contact time, and publication is blocked. AC-10.
- **US-10 · Scheduler.** I can experiment in a scenario, edit draft assignments, lock selected fields, or repair a closure or absence. Edits and repairs enforce revisions and locks, preserve elapsed meetings, and provide a change summary for review. AC-11.
- **US-11 · Approver and publisher.** I can inspect the validation and decision history and approve or publish the exact revision in my scope. Outcomes · changes invalidate prior approval, amendments are versioned, and retries do not duplicate activation or alerts. AC-12, AC-13.
- **US-12 · Student, professor, or adviser.** I can get an authorized timetable and an affected-occurrence update in Persian, with an export suited to my use. Outcomes · mixed-direction content works with keyboard navigation and files and calendar events represent the published revision. AC-13, AC-14, AC-15.
- **US-13 · Auditor.** I can inspect policy provenance, solver evidence, approvals, and amendment history for my scope. Outcomes · decision lineage is retrievable with sensitive values access-controlled. AC-01, AC-06, AC-12.
- **US-14 · IT operator and pilot sponsor.** I can install, upgrade, restore, observe, and evaluate SaaS and on-premise deployments against the agreed profiles. Outcomes · offline core operations, measured capacity and recovery, and a documented pilot sign-off. AC-16, AC-17, AC-18.

## Greenfield Phase 08A journeys

The [matrix](docs/rebuild/requirements-traceability.md) holds acceptance tests and phase assignments. The [dashboard specification](docs/rebuild/dashboards.md) holds role projections and access rules.

- A platform administrator can provision universities and check onboarding state without reading tenant academic metrics. A university administrator manages authorized tenant data and account invitations.
- An education manager can see scoped data and policy readiness. A faculty manager can see only authorized faculty reports. A department manager can set a program's group count, assign eligible instructors, decide merge candidates and choose a scoped alternative.
- A scheduling operator can generate, validate and compare complete alternatives, see termination evidence and preview isolated repairs. A read-only auditor can trace exact revisions and decisions without changing them.
- An instructor can submit personal preferences and see their published lessons. A student can see only their own published lessons. Both use a Persian-first timetable with local presentation and accessible alternate views.
- A President can approve, reject or request revision on the exact university composite. A publisher with a separate grant can activate a complete approved revision and republish through amendment review.
