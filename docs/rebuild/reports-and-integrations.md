# Published reports, personal portals and integration accounts

The Persian workspace at `/scheduling/reports` selects a published revision before loading or exporting a report. The API joins the immutable publication, schedule revision and verified semester snapshot. Program and group associations come from the frozen attendance, cohort and audience records. Room and resource usage is measured from the displayed placements as allocated unit-minutes, with capacity shown separately.

## Permission and revision rules

| Report | Viewers and data boundary |
| --- | --- |
| Student timetable | Active student grant and linked identity. Active publication only. Section enrollment and group or subgroup attendance come from its frozen snapshot. |
| Instructor timetable and personal workload | Active professor grant and linked identity. Active publication only. Workload includes that instructor's contact minutes and assignment credits. |
| Student-group timetable | University-wide or scoped report reader, limited to matching offering placements and authorized group ownership. |
| Course, section, department and faculty schedules | University-wide or scoped report reader. Ownership comes from each frozen offering. |
| Program schedule | University-wide or scoped report reader, limited to authorized program associations and offering scope. |
| Room and resource utilization | University-wide or scoped report reader. Totals include authorized placements and allocations. |
| Workload and course/group coverage | University-wide or scoped report reader. Aggregate after filtering, with credits recorded once per visible teaching assignment. |
| Quality, hard validity, completeness, conflicts and solver/validator evidence | University-wide or scoped report reader. Restricted viewers receive only safe findings entirely within their visible occurrences. University metrics and source job details require university-wide access. |
| Publication and amendment history | University-wide report reader. History follows predecessors from the selected publication. |

University administrators, education managers, faculty managers, department managers, scheduling operators and auditors have report-read authority within their existing scope. University administrators and education managers have staff export authority. A student or instructor may export their own active schedule. Personal selectors accept no person identifier. The portal uses the existing self-only in-app notification inbox for affected updates.

Staff can select an earlier publication if their current role covers the projected scope. A personal report or export becomes unavailable when superseded. The read and export code share projection and authorization logic. For quality reports the system uses exact-revision stored score evidence where available, or attempts a bounded score evaluation on fixed placements using the originating configuration. A missing score is explicitly unavailable. Solver status is labelled as source-job evidence separately from independent validity.

## Report API and formats

Paths are relative to `/api/v1/universities/{university_id}/semesters/{semester_id}/scheduling/reports`.

| Path | Operation |
| --- | --- |
| `GET /versions?kind=...` | Publish-aware revision choices filtered by current role. |
| `GET ?kind=...&revision_id=...` | Read one exact revision. An optional `target_id` filters an authorized academic dimension. |
| `POST /exports` | CSRF-protected attachment using `kind`, `revision_id`, optional `target_id` and `format`. |

JSON represents the projected rows and summary directly. CSV and XLSX encode that same content with `table,row,field,part,json_fragment` headers. Group by table, row and field, decode the fragments in part order, concatenate them and decode the resulting JSON value. This preserves arbitrary strings, protects spreadsheet cells and avoids truncating large fields. PDF presents the values in a paginated reading view with a Unicode font. Phase 21 owns Persian shaping, typographic layout and final RTL presentation. The Docker image installs DejaVu Sans for the functional PDF renderer. Exports are bounded at 10,000 rows or calendar events.

Calendar output applies to timetable reports. The UID binds university and immutable occurrence IDs. Sequence follows the publication chain, and a removed occurrence previously visible to the requesting projection generates a cancellation with the same UID. Dates are emitted as UTC instants. Calendar exports contain meeting events, while the other formats also carry the report summary.

## External integration API

Paths are relative to `/api/v1/universities/{university_id}/integrations`.

| Path | Operation |
| --- | --- |
| `POST /accounts` | Issue one named integration account and return its opaque credential once. The request names the authenticated owner's current administrator or department-manager grant, the optional department, catalog/action allowlists and lifetime in days. |
| `DELETE /accounts/{id}` | Revoke as the current grant owner or university member administrator. |
| `GET /accounts/{id}/operations` | Inspect the latest 100 operation receipts as the grant owner or university member administrator. |
| `POST /commands` | Use the scoped bearer credential and an 8–96 character `Idempotency-Key`. Send the same typed academic command used by manual forms and Excel validation. |

A department-scoped credential is limited to the department catalogs supported by existing management validation. A university account may grant supported catalogs excluding university provisioning. The live owner grant, membership, department and account status are rechecked on every write. Credentials expire after an explicit lifetime of 1–90 days. The API stores only a credential digest, limits accepted command bodies to 32 KiB and uses PostgreSQL-backed rate limits of 60 requests per credential and 180 per client address per minute.

A university lock serializes revocation and command execution. A successful domain write and its immutable receipt commit together. Domain errors roll back the mutation and keep the same structured error code, field and status in the receipt. Replay of the same request returns the prior outcome, and a different command using that key returns a conflict. Updates and archives retain existing optimistic revisions. Receipts store identifiers and result metadata without command bodies or credentials.
