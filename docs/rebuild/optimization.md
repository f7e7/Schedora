# Lexicographic optimization and Match Score

Set `configuration.optimization` when submitting a [scheduling job](cp-sat-jobs.md#api). The optional object accepts `alternatives` from 2 to 10 and `minimum_difference` of at least one. Phase 11 feasibility clients can continue using their existing requests. Optimization runs against the same immutable Phase 10 input and finite time grid.

## Exact priority

1. Establish hard feasibility with the entire Phase 11 model, including approved negotiable budgets. A validated witness proves satisfaction.
2. Minimize distinct conflicted courses using the selected Boolean course indicators.
3. Minimize conflict severity measured as the union of unavailable time overlapped per instructor and occurrence. Multiple approval records do not multiply duration.
4. Maximize the sum of preferred time overlapped per instructor and occurrence, counting the union of overlapping preference windows.
5. Minimize each student's longest daily teaching span summed across students.
6. Minimize each student group's longest daily teaching span summed across groups.
7. Minimize the sum of daily internal gaps across students, groups and instructors. A daily gap is the span between first start and last end less occupied teaching time.
8. Minimize the sum of campus max–min load spreads across eligible working dates, including eligible dates with zero load.
9. Minimize occupied instructor-days.

Durations use exact integer microseconds. Overnight sessions are split at the frozen local day boundaries. Balance and attendance can be constant on snapshots with fixed dates and no overnight variability. Each stage adds equality to the proved integer optimum before the next stage. The job reports the actual value, bound, native status and model digest per attempted stage. If proof fails, all lower stages are unattempted and a validated incumbent can be retained. No score weights enter the mathematical objectives.

## Alternatives

After proving the full objective vector, keep every proved value fixed and solve again under cumulative diversity cuts. Difference metric v1 counts occurrences with a changed UTC time interval or room. Every new option must meet the configured minimum against every previously accepted alternative. Alternative placements are validated independently before retention. Evidence includes a revision ID, native status, model digest and raw objective vector. The job reports exhaustion, incomplete objective proof, timeout or validation failure when fewer alternatives are available.

## Score and acceptance

Score configuration `equal-soft-weights-v1` assigns equal weight to priorities 4–9 only. The six metrics use linear normalization from zero to a frozen bound for the snapshot and model domain. For a quantity to maximize, divide its raw value by its bound. For a quantity to minimize, subtract that ratio from one. Clamp each ratio to [0, 1]. Multiply the mean of applicable positive-weight components by 100. A missing metric or zero-range metric is excluded with a reason. If none are applicable, the score is undefined and returned as null. Scores are decimal values serialized as strings.

The score is descriptive schedule quality. Hard validity, completeness, unresolved negotiable conflicts and budget acceptance come from the independent validator and are stored separately. A score of 100 cannot make an invalid schedule acceptable.

Migration `20261208_11` adds immutable alternative and score evidence. A record pins the snapshot, exact revision, native solver status, model evidence, metrics, bounds, weights and algorithm versions. `GET /jobs/{id}` returns the ordered alternatives subject to the existing job membership rules. `GET /revisions/{id}` returns the exact placements and full independent report.
