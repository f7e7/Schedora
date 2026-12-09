# Permission matrix

## Greenfield Phase 05

Platform administrators manage university records. University administrators manage the academic catalogs of their university. Department managers can maintain student groups, subgroups and teaching assignments within their assigned department. Bulk preview and confirmation apply the same scope as individual commands. University administrators can read academic change history. [Academic data management](docs/rebuild/academic-data-management.md)

## Greenfield Phase 04

Access is denied unless an active membership and grant cover the operation and the stored resource's scope. A person can hold multiple grants and memberships. University identifiers in routes select resources. Request headers grant no authority. A university grant applies only inside its university. On-premise mode also checks the configured university UUID.

| Initial role | Scope | Implemented access |
| --- | --- | --- |
| Platform administrator | Platform | Provision universities and invite, list or revoke university administrator grants. Academic access requires a separate university membership and grant. |
| University administrator | University | Invite and revoke subordinate grants, list manageable grants, read courses and identity audit. |
| Education manager | University | Read university courses. |
| Faculty manager | Assigned faculty | Read courses owned by its departments. |
| Department manager | Assigned department | Read its courses. |
| Scheduling operator | University or assigned campus, faculty or department | Read courses within matching scope. Courses have no campus ownership. |
| Professor | University and linked professor | Read their own linked professor record. |
| Student | University and linked student | Read their own linked student record. |
| Read-only auditor | University or assigned campus, faculty or department | Read courses within matching scope. Identity audit requires a university-wide grant. |

The shared authorization policy defines export permission for a university administrator and job/file permissions for university administrators, education managers and scheduling operators within their grant scope. There are no export, job or file routes in this phase. Future callers must resolve the resource and scope server-side and use the shared policy. Tests exercise denial for every reserved permission. President approval and the planned publication workflow follow the [rebuild workflow design](docs/rebuild/scheduling-and-workflow.md).

## Legacy permissions reference

University membership is required for university resources. An account can hold several active grants across universities and organizational scopes. Each request uses its current grants. Privileges accumulate within the current university. Access outside that university requires an independent membership and grant.

## Roles

- **Platform administrator** — Create universities and issue, list and revoke university-administrator grants. Tenant content access requires a separate qualifying membership. The platform role is provisioned out of band.
- **University administrator** — Read the university catalog and schedules, manage files, read validation reports, submit probes, inspect university jobs, administer subordinate grants and invitations, and manage privacy settings. Can read identity audit events. May export reports when the university enables exports. Appointment and revocation of university administrators belong to platform administration.
- **Education manager** — Read the university catalog and schedules, manage files, read validation reports and inspect university jobs. May submit probes and export reports when the university enables exports.
- **Faculty manager** — Read courses and schedule placements belonging to the appointed faculty.
- **Department manager** — Read courses and schedule placements belonging to the appointed department.
- **Scheduling operator** — A university-wide grant allows course and schedule reads, file operations, report reads and jobs. A campus, faculty, or department grant limits matching placements and eligible catalog records to that scope. A scoped operator can inspect their own existing jobs. The current probe, report and file routes require a university-wide grant.
- **Professor** — Read personal placements in the current published timetable through an active professor link and a matching assignment instructor. Invitation acceptance establishes the link.
- **Student** — Read personal placements in the current published timetable through an active student link, section enrollment and applicable group or subgroup membership. Invitation acceptance establishes the link.
- **Read-only auditor** — A university-wide grant allows academic, schedule, validation-report and identity-audit reads. A scoped grant allows the courses and placements that match the scope. Reports and identity audit history require university-wide access.

## Scope of current operations

- A faculty or department catalog grant applies through the course's owning department. Courses have no campus ownership. Campus grants apply to placements through a section's campus.
- A scoped schedule view applies the grant to each placement. Faculty and department schedule scope follows the offering's owning department. The API returns a limited projection with assignment and occurrence UUIDs, time, and space. Professor and student views require an active publication and exclude superseded schedules.
- A scoped or personal requester with no visible assignment receives `404`. Other-university requests and resource UUID mismatches also receive `404`. Insufficient permissions for a known university operation can return `403`.
- University-wide operators with job submission permission may cancel their own queued or running jobs. An authorized job reader may inspect jobs as described by its role.
- Report exports require both export permission and the university opt-in. The export request requires a valid session and CSRF header.
- Academic editing, publication and institutional policy approvals expose no public write endpoints in this phase. Future endpoints need explicit permissions, scope checks and audit rules.

## Greenfield Phase 08A

The [current policy enum](rebuild/backend/schedora/identity/policy.py) defines nine grants. Department managers have department scope, faculty managers faculty scope, and scheduling operators and auditors may hold an explicit organizational or university scope. Personal roles resolve self from membership. A global platform administrator can provision universities but receives no tenant catalog access from the platform grant alone.

| Action | Live or planned scope | Phase |
| --- | --- | --- |
| Academic administration and Excel | University administrator within own university. Department manager only supported own-department group/assignment writes and imports. Export is independently authorized. | Live 05–07 |
| Program group count | Manager of the program's owning department. Recheck existing and proposed ownership, audit and revision. | 09 |
| Personal availability and resource scheduling | Instructor self for availability. Explicit facilities authority for resource writes. Scheduling operator reads only needed scoped inputs. | 10 |
| Jobs, scenarios and validation | Scheduling operator in effective scope. Scoped auditor evidence reads are read-only. Recheck authorization on job submission, result retrieval and execution. | 11–17 |
| Merge decisions | Department manager must approve. Hold cross-department cases until applicable authority is approved. Solver and scheduler can recommend changes only. | 15 |
| Select, assemble and review | Department managers select within own departments. University-wide scheduler submits a globally valid composite. President alone decides the exact submitted revision within that university. | 18 |
| Publication and amendment | Separate publisher grant. Exact approval, completeness and current independent validation required. Reapproval for changed revisions. | 19 |
| Reports, dashboards and integration | Authorize each projection and export independently. Education managers and faculty managers see their effective academic scope. Students and instructors see self. Auditors cannot mutate. Integration authority uses explicit scoped credentials. | 20, 25 |

President and publisher are distinct explicit university-wide grants. Existing job/file permission constants do not imply implemented routes. Verify distinct approval and publication privileges, withholding counts for other scopes, denial after grant revocation and no self-identity substitution.

## Greenfield Phase 08 policy permissions

Use the existing grants with explicit policy permissions. University administrators and education managers can draft within their university. Faculty and department managers draft within their organizational scope. The recorded owner submits. Only the named university administrator with a live approval grant can approve, reject, activate or record expiry. That reviewer must differ from the owner. Scoped auditors and scheduling operators may read and resolve policies within their grants. Tenant administrators may inspect historical policy decisions. The policy service rechecks scope and authority under the university transaction lock before changes. See the [institutional workflow](docs/rebuild/institutional-policies.md).

## Greenfield Phase 09

Only a department manager with the program's owning-department grant can write a program group count or its reconciliation. Program count and rule evaluation reads require a catalog grant covering the program's derived faculty and department. Term and cohort IDs must resolve inside the university, and the cohort must belong to the requested program. See [academic rule evidence](docs/rebuild/academic-rule-evaluation.md).

## Greenfield Phase 10

The instructor role manages its own availability through the authenticated membership. The scheduling evidence read permission applies to university administrators, scheduling operators and auditors. Only explicitly university-wide grants can read full snapshots and revisions. Scoped grants can read only availability projections for authorized assignments. University-wide administrators or operators may capture, validate and create evidence-backed locks. Facilities configuration uses the existing university-administrator catalog permission. See [semester evidence](docs/rebuild/semester-validation.md).

## Greenfield Phase 11

University-wide scheduling writers submit jobs and control their own jobs. University administrators can oversee jobs in their university. University-wide auditors can inspect without cancelling. The same read boundary applies to job-linked schedule revisions. Tenant-scoped workers recheck the requesting actor's grant before claim, heartbeat and terminal evidence. See [solver job permissions](docs/rebuild/cp-sat-jobs.md#worker-and-permissions).

The [solver diagnosis view and endpoint](docs/rebuild/infeasibility-diagnosis.md) inherit existing job evidence read permissions. The POST requires CSRF and performs no academic changes.

[Course merge decisions](docs/rebuild/recommendations.md) require the owning department manager and any additional accounts named in the activated policy with scoped approval. Scheduling writers can request correction evidence within existing revision visibility.

[Manual draft editing](docs/rebuild/draft-editing.md) uses university-scoped schedule write. Lock changes require the same grant and the lock owner or university management authority.

[Scenario creation and repair](docs/rebuild/scenarios.md) require university scheduling write and base-revision access. Only the creator or granted oversight can read evidence. University administrators can clean up expired scenarios.

[Department selection and presidential review](docs/rebuild/governance.md) require the respective explicit grants. The President can see submitted university proposals; general university scheduling writes carry no presidential decision permission.

## Greenfield Phase 19

The explicit publisher grant permits readiness, activation and aggregate notification status. University-wide schedule writers register amendments and submit the new revision through governance. The explicit President grant authorizes the exact presidential decision. Publishers and university-wide governance readers can inspect publication history. Student and professor inboxes derive the recipient from the current authenticated membership and active matching personal grant. [Publication and delivery](docs/rebuild/publication.md)

## Greenfield Phase 20

Student and professor reports derive the subject from the authenticated membership. The active publication is the only selectable personal revision. Staff report scope applies before placement rows and aggregate values are built. University administrators and education managers have staff export authority. University-wide scope is required for history, full score and solver-job summaries. An integration credential delegates selected academic actions from one live university administrator or department manager grant. The API checks both the credential and its live owner grant. [Reports and integration access](docs/rebuild/reports-and-integrations.md)

## Greenfield Phase 25

Dashboard discovery uses authenticated, active memberships and effective role grants. Role dashboards intersect requested filters with grants for the selected role. A platform grant alone provides university onboarding metadata and operational reachability. Academic projections require a distinct university role. Personal views derive the subject from membership. Auditor dashboards have no write links. Scope-limited auditors receive eligible local evidence and selections. Global solver and presidential evidence require the existing university-wide grant.

An authorized invitation may specify `grant_expires_at` as a future instant. Access to dashboards, linked actions, integration ownership and publication notifications checks the effective grant on every request. An accepted invitation records its expiry on the role grant. Omitted deadlines retain the existing open-ended grant behavior. See the [dashboard API contract](docs/rebuild/dashboards.md#api-contract).
