# Explicit partial planning

A university-scoped scheduling writer can explicitly submit a partial planning job with `POST /api/v1/universities/{university_id}/semesters/{semester_id}/scheduling/partial-plans`. The request uses the existing scheduling limits, a frozen `snapshot_id`, a session, CSRF and an actor-scoped `Idempotency-Key`. It returns 202 and the normal job URL. Complete scheduling has its own request contract and never falls back to this operation. Inspect or cancel with the existing scoped job endpoints. The Persian RTL workspace lives at `/scheduling/partial-planning`.

## Solver and ledger

Use the complete solver's finite dated candidate domain and approved constraints, including qualifications, calendar, exact occurrence duration, resources, workload checks and negotiable conflict budgets. Unlocked occurrences may have zero or one placement. Applicable time or room locks still require placement. Maximize the sum of placed contact minutes with CP-SAT and retain the incumbent, objective value, bound and native status. An optimality claim applies only to this objective and frozen grid. Partial planning does not optimize the complete scheduler's preference tiers.

Independently validate every saved placement and its exact duration. Record the full frozen contact obligation as required, count each placed occurrence once, and list every remaining occurrence with its approved duration. Group these minutes by component and course. A zero-placement witness is meaningful for valid unlocked inputs; missing policies, invalid input and termination without a witness remain separate outcomes. An all-covered result from this operation still carries partial mode.

The JSON result contains `partial_plan` alongside original snapshot digest, model digest, engine and solver versions, objective evidence, exact independent validation and job attempt history. The plan includes `placements`, `unplaced`, `by_component`, `by_course`, `remaining_minutes` and policy revision versions. For an empty domain the compiler records the unary constraint families that rejected candidates. A solver omission with eligible candidates is labelled `not_selected`; the result makes no individual causal or minimum-change claim.

## Governance boundary

PostgreSQL enforces an immutable job mode. Partial jobs cannot hold a schedule revision foreign key, and the alternatives trigger rejects any partial job even if a valid complete revision is supplied. Complete-mode results cannot store a partial ledger. The backend persists the ledger only on the job and never creates a revision or alternative from it.

The planned department selection consumes complete alternatives, while composite assembly, presidential submission and approval, publication and active publication replacement consume typed complete schedule revisions through the governance chain. A partial job or its ledger cannot satisfy any of those reference types. Phases 18 and 19 still own the positive governance transitions and their end-to-end negative tests. The Phase 14 integration test verifies the database and service boundaries those phases must use.
