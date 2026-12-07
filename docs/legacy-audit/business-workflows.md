# Legacy roles and academic lifecycle

[Audit index](README.md) · [Classification and traceability](features-and-gaps.md)

The workflows below describe reachable software and internal capabilities. Staff practice, spreadsheet hand-offs and exceptions outside the repository require confirmation.

## Role journeys

| Role | Available behavior and boundary | Classification |
| --- | --- | --- |
| Platform administrator | Provision universities and administer university-admin appointments. Platform role alone grants no academic data access. | Existing and working |
| University administrator | Invite users, manage subordinate grants and privacy, access university-scoped courses, schedules, jobs, files, reports and identity audit. Export requires opt-in. Academic CRUD and timetable management are unavailable as public workflows. | Existing but incomplete |
| Education manager | University-wide course, schedule, validation-report and file access, plus probes and policy-gated exports. | Existing and working |
| Faculty or department manager | Read courses and placements within the authorized organizational scope through API identifiers. Department group counts, instructor assignment, candidate merges and schedule selection have no manager workflow. | Existing but incomplete |
| Scheduling operator and auditor | Scoped reads. University-wide operators have probe/file/report operations. Auditors have authorized reads including university-level identity audit when granted. Academic scheduling commands are unavailable through the browser or API. | Existing but incomplete |
| Professor | Sign in and retrieve eligible personal published assignments through a linked identity. No personal availability/preferences submission or timetable page. | Existing but incomplete |
| Student | Sign in and retrieve applicable placements from an active publication through a linked student record, enrollment and group/audience membership. No student portal. | Existing but incomplete |
| University President | No role or presidential review transition in the permission catalog. | Missing |

[Roles and permissions](../../backend/schedora/domains/identity/access.py) · [Grant and invitation services](../../backend/schedora/application/tenant_access.py) · [Personal projection](../../backend/schedora/application/tenant_resources.py)

## Lifecycle from data entry to amendment

| Step | Observable path | Classification |
| --- | --- | --- |
| Provision and authenticate | Provision a tenant, issue invitation and grant through the API, accept via account screen, establish session. Multiple active grants apply within authorized scope. | Existing and working |
| Enter academic records | Synthetic seed and internal commands can establish academic records. Internal commands cover semesters, offerings, course rename, teaching-team approval and workload allocation. No general forms, Excel commit or public academic write API. | Existing but incomplete |
| Prepare term and freeze inputs | Calendar, policy and recurrence structures exist. Internal snapshot capture records canonical input data and digest against a term and configuration. Automatic recurrence expansion and a readiness workflow are absent. | Existing but incomplete |
| Generate and compare | CP-SAT dependency smoke exists. There is no workflow that compiles a semester, runs the solver, returns alternatives, diagnoses clashes or computes Match Score. | Missing |
| Add or change placements | Internal draft, append and seal methods enforce stale-write protection, same term, snapshot membership, dated occurrence and duration. No public editor or independently checked change/repair workflow. | Existing but incomplete |
| Review and approve | Approval rows can represent a stage, reviewer, Boolean decision and comment. No department selection, composite validation or presidential decision transitions. | Existing but incomplete |
| Publish and read | Database rules accept sealed complete-kind revisions with matching positive report and approval evidence. Personal APIs project active published assignments. No public publication command creates and verifies that evidence. | Existing but incomplete |
| Amend and notify | Version parent and publication predecessor references preserve lineage. No application transition for amendment, reapproval, publication notifications or timetable change delivery. | Existing but incomplete |

The executable path reaches account access, scoped reads and service operations. The academic lifecycle can be studied in internal services and fixture data. A university cannot complete it end to end using the current browser and public API.

[Synthetic seed](../../backend/schedora/seed_academic.py) · [Academic commands](../../backend/schedora/application/academic_service.py) · [Snapshot service](../../backend/schedora/application/snapshot_service.py) · [Draft service](../../backend/schedora/application/schedule_versions.py) · [Publication evidence](../../backend/schedora/persistence/models/evidence.py)
