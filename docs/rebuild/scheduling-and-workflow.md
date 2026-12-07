# Scheduling, permissions and workflow

[Phase 01 index](README.md)

## Semester model and evidence

Freeze a consistent PostgreSQL snapshot of the semester, approved calendar and policies, cohorts and enrollments, teaching obligations, instructor assignments and qualifications, rooms, resource limits, locks, and solver parameters. Record its canonical digest and schema version. Expand obligations to actual dated occurrences across all instructional weeks, including makeups and closures. Reject ambiguous time conversions until disambiguated and reject nonexistent local times. A full schedule places every required occurrence and preserves approved contact minutes per component. Include authorized recurrence choices as complete candidate patterns.

Compile a Boolean decision for each eligible occurrence placement, with exactly one chosen placement per occurrence and constraints coupling any shared recurrence patterns. Prune impossible candidates with recorded reasons. Use interval overlap or approved cumulative resource constraints for instructor, student or group, room and shared-capacity conflicts. Enforce hard availability, qualifications, contact minutes, mandatory overlaps, approved workload limits, resource capacities and locks. Shared identities resolve university-wide. Detect missing inputs before model compilation.

Only approved catalog entries may define negotiable conflict predicates. For each present violation, mark every involved canonical course ID within the university and semester. Use exact Boolean OR indicators so repeated pairs, sections and weeks count a course once, including self-pairs. Constrain the sum of those indicators to the configured budget in the range 0–5. Default to zero when no budget has been approved. Severity sums approved integer penalties over violations deduplicated at the policy-defined granularity. Persist occurrence-level details alongside the course count. A hard constraint never enters this budget.

Apply this exact lexicographic priority.

1. Satisfy all hard constraints.
2. Minimize the number of distinct courses involved in unresolved negotiable conflicts.
3. Minimize negotiable conflict severity.
4. Maximize instructor preference satisfaction.
5. Improve student timetable compactness.
6. Improve student-group timetable compactness.
7. Minimize gaps between sessions.
8. Balance teaching across working days.
9. Minimize instructor attendance days.

The first entry is a feasibility gate. Fix each proved objective value before considering a lower tier. A new objective or changed priority requires explicit approval. Separate partial-coverage and repair cost objectives apply only to their respective planning modes.

Optimize one integer objective at a time and fix it to its proved optimum before advancing. Record values, bounds, proof and termination reason per tier. A limit before proof permits a validated feasible incumbent with an unproved tier and blocks optimization at lower tiers. Without a feasible incumbent or proof of infeasibility, report an inconclusive run. Distinguish cancellation and model or worker failure. For proven infeasibility, surface verified constraint and input evidence where available, including whether the negotiable budget contributed. Report diagnosis limits when verification is inconclusive. Verify every proposed corrective action in CP-SAT and with independent validation before presenting it as verified. Record the change set, policy scope and objective. Require proof for a minimality claim and approval before altering institutional inputs.

Derive alternatives from the same snapshot with explicit minimum placement differences across alternatives. Use the same proved tier values for equal-quality alternatives. If policy permits lower-quality alternatives, record their objective vectors and separate proof scope. If eligible alternatives are exhausted or the runtime expires, report how many were found and the reason. Keep any explicitly requested partial planning results outside the selection and publication workflow.

An independent validator reads the snapshot and dated placements without the solver model or its flags. Recompute coverage, contact minutes, applicable policies, qualification and availability, collisions, capacities, locks, distinct courses and severity. Run on solver results, authorized manual edits, composites and immediately before publication. Keep failed results with diagnostics and block the affected transition. Never publish an invalid revision.

## Match Score

Normalize versioned soft metrics to `[0, 1]` with approved bounds and a defined direction. The default proposed formula is `100 × sum(weight × normalized_component) / sum(weight)` over applicable positively weighted metrics. Exclude inapplicable components and show the reason. If none apply, use 100 and label the absence of applicable preferences. Clamp to valid endpoints and round only for display. Store raw and normalized components, applicability, weights, bounds, configuration version, exact snapshot reference, revision, solver status, algorithm and validator versions. A manually composed revision records its origin and the status of each source run. Display completeness, hard validity and negotiable conflict count and severity alongside the score. Match Score measures quality and preference satisfaction and carries no probability interpretation or approval authority.

## Permissions

Grants accumulate within the selected university. Every action additionally checks record scope and workflow state. Deny by default. This table describes the proposed implementation roles and confirmed restrictions.

| Role | Scope and actions |
| --- | --- |
| University administrator | University structure, account lifecycle and scoped grants. Approval and publication require separate authority. |
| Registrar or policy owner | Maintain term calendars and policy drafts within assigned scope. Institutional changes need the configured approval decision recorded before activation. |
| Department manager | Own departments only. Set program student-group counts, assign qualified instructors, decide eligible merges, compare scoped alternatives and select a preferred alternative. |
| Facilities coordinator | Authorized rooms and resource pools. Cross-department sharing exposes the minimum scheduling information needed. |
| Scheduling operator | Authorized semester runs, validation, editable drafts and composite preparation. University scope required for global submission. |
| University President | University-wide proposal and evidence review. Approve, reject with reason, or request revision with explanation. No inherited publish privilege. |
| Publisher | Activate an approved and freshly validated revision within the university. |
| Instructor | Submit own preferences and availability and read own published assignments. |
| Student | Read own applicable published timetable only. Personal views never accept a different student identifier. |
| Auditor and integration account | Explicit scoped read-only evidence access or authorized import and export capabilities, respectively. |

## Approval transitions

1. Generate a set of complete, independently validated university-wide alternatives against one snapshot. Department managers see only their offering placements and authorized conflict projections. Select one alternative revision per participating department. Apply optimistic concurrency and record replacements as new selections.
2. Pin one current selection per required department. Copy placements by owning department using stable occurrence IDs. Shared teaching and resources retain canonical identities. Require all owners and obligations to be represented exactly once. Independently validate the university composite. Show redacted conflict details to managers and full evidence to an authorized university operator.
3. Block submission for incomplete selections, invalid composites, stale inputs or policy, or conflicts beyond approved limits. Atomically verify the selection versions and snapshot before freezing the submitted proposal. A valid proposal moves from draft to submitted and becomes immutable.
4. The President reviews the exact submitted revision and decides once. Rejection and revision requests require explanations. Requested revisions start a new draft linked to the prior proposal. Any changed selections, input or placements require fresh evidence and a new submission.
5. A publisher rechecks current authorized policy and inputs, exact presidential approval, completeness and independent validation. Atomically activate the new revision, supersede the prior active publication and append the audit event. Personal timetable reads resolve the active publication. Amendments repeat review and approval.

## Persian interface

See the [role dashboard specifications](dashboards.md) for phase ownership, visibility and acceptance.

Use Persian strings and `lang="fa"` with document-level `dir="rtl"`. Use CSS logical properties and direction isolation for English course codes, dates and identifiers. Store canonical Gregorian dates and render the approved local display calendar. Design mobile navigation and a chronological agenda view, plus day and week tables for wider screens. Offer keyboard access, semantic headings, visible focus, field errors with associated labels, and status announcements for background operations.

| Screen | Content and primary actions |
| --- | --- |
| Sign-in and context | Session entry, university and semester switcher, effective responsibilities. |
| Academic setup | Organization, terms and calendar, programs, cohorts, curricula, courses, groups, assignments and resource inventories. Forms and Excel preview show inline errors. |
| Scheduling workspace | Snapshot readiness, run controls, cancellation, progress, evidence, objective values and alternatives. Label loading, empty, failed and inconclusive states. |
| Department comparison | Scoped timetable comparison, conflict evidence, candidate merges, and selection with revision confirmation. |
| University review | Selection coverage, composite validation and conflicts, President decision and reason forms, approval history. |
| Publication and portals | Role-gated publication, personal instructor and student timetables, instructor availability and preference forms, scoped reporting, exports and audit. |
