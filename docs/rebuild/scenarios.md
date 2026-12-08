# What-if scenarios and incremental repair

The Persian RTL workspace is at `/scheduling/scenarios`. A scenario starts from a complete, independently valid schedule revision and its immutable semester snapshot. It uses a separate PostgreSQL record. Creating, evaluating and retaining a scenario never writes the academic catalogs, job queue, schedule revision chain or publication records.

## Inputs and retention

Relative to `/api/v1/universities/{university_id}/semesters/{semester_id}/scheduling`:

| Operation | Contract |
| --- | --- |
| `POST /revisions/{id}/scenarios` | Store an isolated scenario from the pinned base, optional prepared snapshot and typed changes. |
| `GET /scenarios/{id}` | Read the authorized saved input, digest and evidence before expiry. |
| `POST /scenarios/{id}/repair` | Run bounded repair and store the first result immutably. Replays return that result. |
| `POST /scenarios/cleanup` | University administration removes up to 100 expired scenario records per invocation for the term. Base history is retained. |

Typed overlays cover prospective instructor period changes and qualified replacements from known same-course/kind assignment evidence; room and pool closures; room selection; transfer to a compatible approved calendar window from the same calendar; and explicit exclusion of sections. Availability windows are additive. A compatible source window must carry the same resolved policy references. A separately prepared immutable snapshot carries broader course, section, calendar or approved effective policy changes, including added occurrences. Only already authorized snapshot content is usable for changes outside the typed overlay. A replacement must preserve any affected previously started meetings, so a change that would affect an entire historical component is rejected. Scenario credits and assignments have no official effects.

Creation requires university scheduling write and access to the base revision. Scenario reads are limited to the creator and authorized oversight; evaluation rechecks write authority. A scenario records its exact original and prepared snapshot IDs, canonical hypothetical inputs and digest, typed request, creator and retention cutoff. API and SQL enforce expiration; pre-expiry records and completed evidence are protected from modification and deletion. Retention defaults to seven days and accepts an explicit range of 1–720 hours.

## Repair and comparison

At evaluation the server freezes a UTC cutoff and fixes the placement and scoped inputs of every already started meeting. Recheck that boundary before storing a verified result. Pin the snapshot's active occurrence, time, room, instructor, and resource locks. If active lock versions have changed, a new scenario must be based on current pins. CP-SAT keeps all dated constraints and the exact duration of each retained occurrence. Time-grid candidates include valid original starts so an off-grid baseline placement can remain unchanged.

Build the full constraint model for both passes. First, allow only affected occurrences to move and pin the remaining placements. The initial scope includes added sessions, explicit room changes, and occurrences implicated by independent validation of the projected original timetable on the hypothetical inputs. If CP-SAT proves this restricted model infeasible, expand to all unprotected occurrences. This handles resource, instructor and cross-department dependencies conservatively. Each pass records its movable occurrence set, solver and model version evidence, native status, cost and bound. The cost counts changed placements among retained occurrences. A minimum claim requires objective proof over the expanded mutable domain or a proved zero cost. Timeout and unproved outcomes remain separate from infeasibility.

Independently validate every complete repair, including exact minutes, locks and the negotiable budget. The comparison retains original and proposed schedules, added, removed and moved occurrences, instructor, room and resource changes, projected and resolved conflicts, and minutes. Match Score uses the existing versioned scoring metrics for each independently valid fixed timetable. If a score cannot be evaluated within its separate bounded calculation, leave it empty. Scores from different inputs use their respective normalization bounds.
