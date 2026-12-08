# CP-SAT scheduling and durable jobs

Phase 11 schedules a pinned university-wide semester snapshot. `POST /jobs` accepts its UUID and a bounded solver configuration. A separate worker runs OR-Tools CP-SAT in a supervised subprocess. PostgreSQL stores the job, attempts, append-only transition history and validated revision. The worker uses one search thread. The development Compose service reserves a one-CPU limit and a 768 MiB memory limit.

## Mathematical model

The approved weekly, odd, even, custom and one-time recurrences reach the solver as materialized dated obligations. Calendar dates and required contact minutes are fixed. The search domain includes the approved UTC windows, the configured minute grid anchored to each window, and the original or locked start when allowed. Version 1 defaults to a five-minute grid. It does not choose alternate recurrence dates beyond the frozen approved expansion.

- Every obligation selects exactly one eligible time and room. Unary domain checks enforce dated qualifications, workload conversion and limits, facilities, approved policy, applicable locks and exact duration. A fixed workload violation makes the mathematical model infeasible.
- Optional intervals enforce half-open non-overlap for instructors, students, group populations and rooms. Setup expands room and pool reservations. Cumulative resource constraints enforce integer pool capacities across departments. Directed travel constraints compare consecutive selected commitments across campuses.
- A negotiable violation implies a Boolean course flag. The flag is the logical OR of all selected options with that violation. CP-SAT constrains the sum of distinct course flags per approved policy and globally to at most five. An approved hard restriction never enters this budget.
- The candidate cap bounds room/start enumeration. The wall-clock limit covers compilation and native solving. A limit hit before a proof cannot become an infeasibility result.

The independent validator checks every accepted incumbent against the frozen input. The job and exact revision retain validation, native status, engine and OR-Tools versions, snapshot and model digests, configuration, candidate count and witness or infeasibility evidence. The model digest hashes the rendered CP-SAT model protobuf for this engine and OR-Tools version. A proof applies to that finite domain, including the time grid and pinned policy. It does not establish impossibility for other grids, recurrence dates or university decisions.

## Outcomes and proof

| Outcome | Meaning |
| --- | --- |
| `FEASIBLE` | A complete independently validated witness within the approved negotiable budget. |
| `OPTIMAL` | Reserved for objective optimization with proof. A native `OPTIMAL` on this feasibility-only model is exposed as native evidence and reported as `FEASIBLE` at product level. |
| `PROVEN_INFEASIBLE` | CP-SAT returned `INFEASIBLE` for the recorded mathematical model. |
| `INCONCLUSIVE` | Candidate limit or an unproven native result without a verified wall-limit diagnosis. |
| `TIME_LIMIT` | Compilation or native solve exceeded the execution limit, or the supervisor reached its watchdog cutoff. An incumbent may be stored only when it was returned and independently validated. |
| `CANCELLED` | Cancellation or loss of the authority that allowed the job. |
| `WORKER_FAILURE` | A process failed or a lease expired and the allowed attempts have been exhausted. |
| `INVALID_INPUT`, `MISSING_POLICY` | Invalid snapshot/model/evidence, or missing or out-of-effect required policy. |

Phase 11 feasibility requests have empty objective values and bounds. Phase 12 clients opt in to [lexicographic optimization, alternatives and Match Score](optimization.md). See [Google's native status definitions](https://developers.google.com/optimization/cp/cp_solver/).

## Worker and permissions

University-wide scheduling writers submit jobs. Inspect and cancel operations check the requesting actor and live grants. University administrators can oversee jobs in their university. University-wide auditors can inspect without cancelling. A scheduling operator cannot inspect another operator's job or its linked revision by guessing an ID. The worker rechecks authority at claim, renewal and result persistence.

The dispatch directory exposes only tenant UUIDs to the internal runtime role. Every job, attempt and event query then runs with university row-level security. Workers claim eligible rows with `FOR UPDATE SKIP LOCKED`. Each attempt has a worker and a unique fence token. Heartbeats renew a 15-second database-clock lease every two seconds. A crashed worker stops renewing. A later worker retries up to the configured attempt limit. A cancellation or newer attempt prevents the previous worker from publishing a result. The watchdog allows two seconds of subprocess overhead beyond the configured compile/solve limit. A stale snapshot may still be evaluated against its original inputs. Later editing and publication must revalidate current prerequisites.

## API

Paths are relative to `/api/v1/universities/{university_id}/semesters/{semester_id}/scheduling`.

| Method and path | Contract |
| --- | --- |
| `POST /jobs` | Accepts `snapshot_id` and optional `configuration`. Requires `Idempotency-Key`, the current session and CSRF. Returns `202` and `Location`. A replay by the same actor returns the original job. A different payload under the same key returns `409`. |
| `GET /jobs/{id}` | Returns queue state, attempt history, lease, transitions, outcome, and independently validated revision reference when available. |
| `POST /jobs/{id}/diagnosis` | Replays proof for the exact terminal attempt and returns [classified diagnostic evidence](infeasibility-diagnosis.md). |
| `POST /jobs/{id}/cancel` | Records a cancellation request and fences active work. A terminal job is returned without creating a new decision. |
| `GET /revisions/{id}` | Reads the retained placements and independent evidence with the linked job's visibility rules. |

The worker and API require no Redis, Celery or external AI service.
