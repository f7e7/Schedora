# Explainable academic rule evaluation

Phase 09 closes G02–G06 and G29. It reuses academic catalogs and the Phase 08 policy resolver. This is a dated, program-and-cohort evidence service. Full-semester snapshot persistence and independent scheduling validation belong to Phase 10.

## Hierarchy, terms and curriculum

Tenant foreign keys validate academic parent links. A program's optional educational group must belong to its own department. A cohort pins a curriculum of its program and an entry year. The shared write validator checks that the curriculum's effective date falls no later than the end of that entry year. Evaluation reports an inapplicable curriculum before its effective date or before the entry year. Semester dates are inclusive and must fall inside the parent academic year.

To configure a new curriculum, create its version and curriculum courses, then add prerequisite, corequisite or equivalency relationships with that `curriculum_version_id` before pinning cohorts. The relationship's source course must belong to that version. A related course may be an active university catalog course outside the curriculum. Existing relationships without a version stay in the catalog as reference data. Instructors and staff can inspect the exact relationship kind. The evaluator flags contradictory prerequisite cycles within the pinned version and does not infer a waiver, automatic merge or equivalency closure. The shared write validator guards pinned versions, their curriculum courses and their scoped relationship rows. Prepare a new version for changes affecting future cohorts.

## Program group count

The count is a department decision keyed by program and semester. A department manager can write only for an owned program. University administrators and other users with applicable catalog-read grants can see authorized counts. A missing count has revision zero. Saving a count without a reconciliation plan changes only the desired count. The API reports actual groups and any difference.

A manager may submit an explicit reconciliation plan containing group creates and revision-checked archives. The projected final group count must equal the desired count. Each command runs through existing academic validation, including protection for groups with active dependents. Count changes, group changes and their audit records commit together. Stale revisions, invalid group targets and invalid plans roll back the transaction. No group count is inferred from enrollment.

## Deterministic evidence

The evaluator captures typed inputs under the university data lock and returns those inputs alongside findings. Each finding contains a rule identifier and version, local academic date, scope, revision-bearing sources, input evidence, result, severity, blocking flag and Persian explanation. Sources include the exact activated policy revision and activation decision where relevant. Absence of an effective workload policy is blocking. Missing policies for the other categories are reported as unresolved warnings. A detected precedence conflict is blocking for any category. The service records policy provenance and leaves institution-specific formulas and constraint application to their delivery phases.

Replaying `evaluate(RuleInput)` requires no database, clock or network. A previously captured input can be replayed after live data changes. For one date, qualification evidence covers matching course/component qualifications and the assigned appointment. Component facts report existing offerings owned by the selected department where the course belongs to the pinned curriculum. Group-count divergence is a warning. A missing required fact, such as a qualification for an existing assignment, is blocking. The output supplies evidence only for the selected date and scope.

## API

Paths below are relative to `/api/v1/universities/{university_id}/admin/programs/{program_id}/semesters/{semester_id}`. The server derives department and faculty from stored records. Mutations require the existing session and CSRF header.

| Route | Request and result |
| --- | --- |
| `GET /group-count` | Read desired count, current group count, revision, status and authorized active group references. |
| `PUT /group-count` | Submit `expected_revision`, `desired_count` and optional `reconcile` with `create` and `archive` lists. Create items accept `code`, `name` and optional `admission_cohort_id`. Archive items use `id` and `revision`. |
| `GET /rule-evaluation` | Supply `cohort_id` and `on` as query fields. Returns typed `inputs` and Persian `findings`. Unauthorized targets return `404`. An editable-data contradiction appears as a blocking finding. |

See the [requirements matrix](requirements-traceability.md) and [institutional decision register](institutional-decision-register.md).
