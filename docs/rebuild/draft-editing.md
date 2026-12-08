# Draft timetable editing and placement locks

The university-wide scheduling write scope is required to edit complete placement sets. The editor at `/scheduling/editor` uses labelled controls, previews, field locks, current and proposed placements, Persian validation findings, and revision history. Current date/time controls show the browser's local time; the contract sends offset-aware instants and persists canonical UTC. Existing university-scoped supervision rules apply to solver results and edited revisions.

## Revision commands

Routes are relative to the university and semester scheduling prefix:

| Route | Contract |
| --- | --- |
| `GET /revisions/{id}/draft` | Read the exact revision and source snapshot digest, active locks, earlier edit events and the immediate successor. |
| `POST /revisions/{id}/draft/preview` | Validate proposed start or room changes and return before/after differences and full independent validation. No storage. |
| `POST /revisions/{id}/draft` | Repeat validation against live frozen inputs and locks, then save an immutable successor and audit event atomically when acceptable. |
| `POST /locks` | Create or replace selected fields, or release a lock, as its owner or authorized university administrator. |

A draft command supplies the expected parent snapshot digest, a reason, up to 500 distinct occurrence edits, and optionally the ID of an explicitly selected current verification snapshot. Each time edit preserves the original exact contact duration. The occurrence set, mandatory minutes, calendar, students, facilities and course identities stay pinned. Use an approved current snapshot to adopt an authorized instructor assignment, component resource allocation, availability or policy change. Academic writes and policy decisions retain their existing authorization workflows. The editor does not construct credentials or choose unapproved instructors and resources.

Each successor references its current frozen input and independent validation. Rejection returns structured violations without creating a successor. Every successful event records the actor, parent, successor, reason, timestamp and before/after differences. The university transaction lock serializes changes to inputs and locks, and PostgreSQL uniquely constrains both parent and successor. Stale parent commands return 409. An immutable solver result can seed a new draft; a partial job contains no editable revision. Publication workflows remain assigned to later phases.

## Lock semantics

A lock pins occurrence presence, the exact UTC time interval, teaching room, instructor identities, resource pool quantities, or a combination. Instructor and resource values come from the anchor revision's frozen input. A lock records its owner, university and semester, occurrence, anchor revision and optimistic revision. Each operation records the actor, reason, timestamp and before/after lock values. For existing locks both identity and expected revision are required, so release/recreate cannot replay a stale update. Releasing a lock is an auditable archival transition. Legacy time/room creation requests are still accepted and receive an explicit legacy request reason.

Snapshots include active lock evidence. The validator and CP-SAT enforce every pinned value, including occurrence presence in partial planning. Job submission, claim and result finalization reject stale lock pins. Historical snapshots still replay with their original lock data. Later repair must use the same lock-aware snapshot and full validation.
