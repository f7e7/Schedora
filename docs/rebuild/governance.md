# Department selections and presidential review

The Persian RTL workspace at `/scheduling/governance` supports generation, department comparison and selection, global assembly, submission and presidential decisions. Generate alternatives with the existing durable optimizer and open one governance round from a finished complete-mode job with at least two distinct, independently valid complete alternatives. The round pins the job and exact immutable semester snapshot. For this phase, compatible selections share that exact job and snapshot.

## Department selection

A department manager grant permits access to its own department projection only. Derive ownership through frozen occurrence, component, section and offering IDs. Other departments' schedules, resource conflict source identifiers, memberships and workloads stay out of the projection. The scalar Match Score is labelled as a university-wide aggregate. The read response exposes local placements and conflicts, locally allocated instructor workload, and selected solver evidence. Selecting an option submits its exact alternative and revision IDs, expected department selection version and optional reason. Each decision appends a row. A university transaction lock and a unique department version reject competing stale writes.

## Assembly and submission

Take the latest selection for each department owning a required occurrence. Copy only that department's placements from its selected alternative. Record missing departments, missing or duplicate occurrences, exact selection pins, and global independent validation. The validator checks total concurrent shared pool demand and all cross-department collisions. Invalid combinations retain evidence without creating a schedule revision. A valid composite receives a separate immutable revision.

Submission rechecks the exact IDs, latest selections, current snapshot and all hard, coverage and budget evidence. Reject a stale, incomplete or invalid composite. There is one submission per composite and at most one pending submission per round. Each submission pins the exact revision with a tenant-and-term-aware foreign key. If later changes make a pending proposal stale, the President can still reject or request revision; approval requires current selections and fresh independent validation.

## Review and history

Only an explicit university-wide President grant can approve, reject or request revision. Existing university member managers may invite an account to that explicit role; administrative and scheduling grants alone provide no decision authority. Rejection and revision requests require a reason. The decision carries the exact submitted revision and there is at most one decision per proposal. A change requires a new composite revision and submission.

Migration `20261208_16` adds RLS and immutable history for the round, department choices, composites, submissions and decisions. Actor and timestamp are stored for every operation. The President sees submitted university proposals with full department selections, validation, native solver evidence and alternative scores. Department-scoped readers cannot access the university submission inbox. Approval here records a decision. Phase 19 [publication](publication.md) is a separate action. A replacement proposal must reference a registered amendment to the active publication before submission, and the President sees its reason and affected occurrences.

## API

All paths are relative to the university-and-semester scheduling prefix `/governance`.

| Path | Operation |
| --- | --- |
| `POST /rounds` | Open by complete optimizer job ID. |
| `GET /rounds/{round}` | University-scoped selection coverage. |
| `GET /rounds/{round}/departments/{department}` | Own department comparison and selection history. |
| `POST /rounds/{round}/departments/{department}/selections` | Append one scoped selection with optimistic version. |
| `POST /rounds/{round}/composites` | Assemble and independently validate. |
| `GET /composites/{id}` | Read immutable global evidence with university schedule scope. |
| `GET /submissions`, `GET /submissions/{id}` | University inbox and exact submitted evidence. |
| `POST /submissions` | Submit an eligible composite and its exact revision. |
| `POST /submissions/{id}/decision` | President-only decision on the exact revision. |
