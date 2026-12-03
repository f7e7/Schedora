# Permission matrix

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
