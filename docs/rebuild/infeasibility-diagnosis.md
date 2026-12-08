# Infeasibility diagnosis

The diagnosis endpoint reads the terminal job and the finishing event under the existing job access rules. The event must reference the completed attempt for that job. University, term, snapshot identifier and digest, configuration and termination reason must agree. On a claimed proof, the recorded engine and native OR-Tools versions, native status and proof marker must also agree. Replay reconstructs the exact original finite model and verifies its SHA-256 digest, candidate count and empty-obligation identifiers. Phase 12 replay includes the original feasibility-tier auxiliaries and constant objective. A mismatch returns HTTP 409 with `diagnostic_evidence_mismatch`.

## Method

The first CP-SAT run must reproduce native `INFEASIBLE` before the report credits the replay with proof. A bounded sequence of rebuilt diagnostic models then omits named constraint families. CP-SAT runs with one search worker and the recorded seed. Each probe records the omitted families, model digest and native status. An infeasible probe establishes that the remaining model is sufficient for a contradiction. A feasible probe shows the tested family contributed in that probe's context. Earlier omissions are part of that context. A complementary probe can show a further conflict set after removing the first set's specific families.

| Evidence class | Interpretation |
| --- | --- |
| `proven_conflicting_evidence` | Native infeasibility for the exact replay or a named diagnostic submodel. |
| `verified_contributing_constraint` | Native feasible assignment for the probe that omits the reported family and any earlier exclusions. |
| `inconclusive_hypothesis` | The targeted probe did not return a usable feasibility or infeasibility result. |
| `missing_or_inconsistent_input` | Replayed input validation matches the run's recorded failure, such as missing or conflicting policy or mismatched contact minutes. |
| `resource_limited_or_interrupted` | Remaining work exceeds the eight-second shared diagnostic wall-time budget or has been interrupted. Previously established evidence stays attached. |

Families cover availability and qualification; workload conversion and limits; required occurrences and fixed contact obligations; student, group, instructor and room collisions; facilities, capacity and availability; cumulative shared resources; calendar windows and the fixed calendar domain; setup, campus travel and locks; hard policy and global and per-policy distinct-course budgets. The retained snapshot, policy revision identifiers and versions, constraint family and input record identifiers accompany the results. Original budget limits are exposed separately.

Source identifiers identify inputs to the reported family or submodel. They can include multiple records and do not imply that each independently causes infeasibility. The method establishes sufficient conflicting subsets at family granularity. It is not a minimal core, an enumeration of every conflict or a claim about a different grid, calendar or set of policies. A relaxed witness is diagnostic evidence only. It is never stored, published or used as a teaching schedule. Phase 15 owns candidate changes and their independent validation.

## Access and presentation

`POST /api/v1/universities/{university_id}/semesters/{semester_id}/scheduling/jobs/{key}/diagnosis` uses current session authentication and CSRF. Job owners with university-wide schedule read, authorized university managers and university-wide auditors follow existing job visibility. The handler releases its database transaction before solving. Diagnostic evidence is derived on demand and returned with `Cache-Control: no-store`. No new persistence, institutional policy, academic write or migration is introduced.

`/scheduling/diagnosis` offers a Persian RTL view with summary, source records, proof, missing data and next investigation. Links can prefill `university`, `semester` and `job` query parameters. For timed-out or otherwise unproven runs, the endpoint can report the original attempt outcome with no infeasibility diagnosis. Work cancelled before an attempt exists has no replayable run. Policies rejected during snapshot capture still surface via the existing capture error with its record reference.
