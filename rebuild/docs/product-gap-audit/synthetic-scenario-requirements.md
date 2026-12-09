# Synthetic scenario requirements

Use an isolated demo tenant with a generated identity namespace and optional sanitized input mapping from the [example dataset](example-dataset-analysis.md). Start with an independently validated baseline. A scenario recipe specifies prerequisite resources, mutations and expected evidence, rather than a prewritten result. Generate complete input, run real capture and solver, independently validate each candidate, and classify the observed run with its limits and proof. Unexpected outcomes fail the recipe and stay visible.

| # | Recipe | Construct and observe |
| --- | --- | --- |
| 1 | Valid semester | Multiple weeks, all component types, enough staff and resources. Require complete independently valid result. |
| 2 | Instructor unavailable | Cover every compatible window for one qualified assignee; confirm exact dated availability or prove an alternative. |
| 3 | Instructor collision | Force two required sessions into one slot under one instructor, then relax one input in a copy. |
| 4 | Capacity | Enrollment exceeds every otherwise compatible room; confirm cutoff at exact capacity. |
| 5 | Room availability | Close otherwise eligible rooms for all legal windows; prove source closures. |
| 6 | Laboratory shortage | Pin simultaneous labs with one available compatible room. |
| 7 | Equipment incompatibility | Demand a defined capability absent from matching rooms and available inventory. |
| 8 | Student group collision | Pin mandatory offerings with shared group/enrollment to the same legal slot. |
| 9 | Cross-department shared resource | Departments independently fit, with cumulative pool demand one unit over under joint placements. |
| 10 | Qualification scarcity | Let the only instructor qualification expire before later required meetings. |
| 11 | Workload excessive | Approve a synthetic workload conversion and limit; exceed by the smallest modeled unit. |
| 12 | Recurrence mismatch | Use odd/even or custom weeks and closures that leave no admissible full-term coverage. |
| 13 | Overconstrained | Combine locks, dates and availability, prove infeasibility for exact model. |
| 14 | Simultaneous causes | Two independent blockers across departments; avoid claiming a unique cause. |
| 15 | Impossible complete schedule | Enumerate a small case with zero feasible assignments; run with finite budget and prove status. |
| 16 | Valid partial case | Opt in separately, verify placed sessions, absent occurrences and residual minutes; block publication. |
| 17 | Single verified correction | Change one eligible room/instructor/placement or input; freeze others and check complete result. |
| 18 | Coordinated correction | Construct a two-change universe; enumerate allowed singles and verify a valid pair, with proof limits visible. |

Sizes are fixture targets, without performance promises. Small enumerated cases use 1–2 departments, 2–6 components and 2–4 teaching weeks. A teaching lab uses 3–6 departments, 30–80 sections, multiple rooms/instructors, 12–16 weeks. A realistic dataset follows sanitized source distributions with hundreds of sections, cohorts, multiple campuses and constrained resources. Document seed, recipe and generator versions, canonical input digest, policy IDs, timezone, OR-Tools configuration and limits. Compare canonical data and validity across runs; time-limited incumbent and wall time can vary.

Use existing snapshot, solver, validator, diagnosis, correction and partial-planning services. Record original problem and source evidence, proposed exact delta, affected constraints, resulting validation/solver status, verification and minimality proof if available. Interrupted and unknown results remain visible. Missing policies are first-class input errors. Restore a demo baseline by creating a new generation or expiring only that generation's synthetic state, fenced against running jobs and referenced evidence. Disallow publication to live tenants, external notifications and automatic merges. Test foreign-tenant and stale reset denial.

Persian workspace flow: choose source preview and anonymization, select size/seed and recipe, create isolated data, inspect errors/readiness, capture and run, compare evidence and corrections, download sanitized manifest, reset/replay with explicit confirmation. Acceptance requires all 18 recipes, independent validation of viable results, stable input hashes, real worker evidence, same-seed replay, a deliberate unknown outcome and zero changes in a neighboring tenant.
