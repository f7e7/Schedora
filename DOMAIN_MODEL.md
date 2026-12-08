# Academic domain model

## Greenfield Phase 07

Academic calendar rules are scoped to a campus and semester, with explicit working weekdays, teaching weeks, local time slots and dated exceptions. Recurring sessions materialize actual teaching intervals. An occurrence's original date identifies it across rescheduling, while its academic date identifies where it falls in the campus calendar. [Calendar and recurrence](docs/rebuild/academic-calendar.md)

## Greenfield Phase 03

The [rebuild academic package](rebuild/backend/schedora/academics) implements tenant-scoped academic records and command services. The [database schema](DATABASE_SCHEMA.md#greenfield-phase-03) describes the realized PostgreSQL constraints.

```mermaid
flowchart TD
  University --> Campus
  University --> Faculty --> Department --> Program
  Department --> EducationalGroup
  DegreeLevel --> Program
  Program --> CurriculumVersion --> AdmissionCohort --> Student
  CurriculumVersion --> CurriculumCourse --> Course
  AcademicYear --> Semester --> Offering
  Course --> Offering --> Section --> SessionComponent
  Student --> Enrollment --> Section
  Semester --> StudentGroup --> StudentSubgroup
  Student --> GroupMembership --> StudentGroup
  Student --> SubgroupMembership --> StudentSubgroup
  Campus --> AcademicCalendar --> AcademicWeek --> CalendarDay
  SessionComponent --> RecurringSession --> TeachingOccurrence
  CalendarDay --> TeachingOccurrence
  Professor --> ProfessorEmployment --> TeachingAssignment
  Professor --> ProfessorQualification
  SessionComponent --> TeachingAssignment --> WorkloadAllocation
  Campus --> TeachingSpace
  Campus --> SharedResource --> ComponentResource --> SessionComponent
```

- A university owns campuses, faculties, departments and institutional catalogs. An educational group is an academic unit within a department. A student group is a semester population under a program, with an optional admission cohort.
- Curriculum versions belong to one program. A cohort pins one version of its program. Ordered curriculum version numbers and effective dates are explicit. Curriculum membership records required and elective courses. Prerequisite, corequisite and equivalency records carry distinct relationship kinds. They confer no teaching merge or waiver authority.
- A term offering has a campus, owning department and catalog course. Parallel sections contain components with required contact minutes. Member and enrollment relations serve different purposes. Subgroup membership requires a matching parent membership. A component audience targets a group or practical subgroup. Spaces distinguish classrooms, laboratories and workshops. Shared resource pools store counts separately from room capacity.
- A professor has one or more dated appointments and narrowly scoped dated course/component qualifications. Assignment commands verify the professor's appointment and every known occurrence date. If dates are pending, the command requires coverage through the term. Inserting a later occurrence rechecks active assignments under the same component lock.
- **Academic credits** are decimal course catalog units. **Teaching workload credits** are separate decimal allocations with an explicit basis. **Required contact minutes** are integer obligations recorded per session component. **Occurrences** are individual dated intervals with a calendar and optional recurrence source. No conversion between these quantities is inferred.
- Calendars belong to a campus and term and carry a time zone and revision sequence. Weeks hold explicit parity. Dated entries identify instruction, makeups, holidays and closures. Recurring sessions record weekday, local start, planned minutes and a pattern, with explicit week links for custom recurrence. Recurrence expansion, working-day and slot administration, contact-time reconciliation, scheduling and institutional workload policy evaluation are later phases.

The internal commands accept a trusted university context and run in a scoped transaction. Identity and HTTP authorization are later phases. The model supplies structural invariants for future workflows, including policy approvals and curriculum governance.

## Legacy domain reference

A university is a tenant. Its academic hierarchy, people, rooms, policy and semester data, and schedule records belong to that university. A campus describes where teaching occurs. Faculty and department describe academic ownership. Departments can participate in offerings and share resource pools across the university.

## Academic structure and enrollment

```mermaid
erDiagram
  UNIVERSITY ||--o{ CAMPUS : has
  UNIVERSITY ||--o{ FACULTY : has
  FACULTY ||--o{ DEPARTMENT : contains
  DEPARTMENT ||--o{ ACADEMIC_PROGRAM : owns
  DEGREE_LEVEL ||--o{ ACADEMIC_PROGRAM : classifies
  ACADEMIC_PROGRAM ||--o{ CURRICULUM : versions
  CURRICULUM ||--o{ ENTRY_COHORT : applies_to
  CURRICULUM ||--o{ CURRICULUM_COURSE : contains
  ELECTIVE_GROUP o|--o{ CURRICULUM_COURSE : groups
  ENTRY_COHORT ||--o{ STUDENT : admits
  ACADEMIC_YEAR ||--o{ SEMESTER : contains
  SEMESTER ||--o{ OFFERING : delivers
  COURSE ||--o{ OFFERING : scheduled_as
  OFFERING ||--o{ OFFERING_CROSS_LIST : aliases
  OFFERING ||--o{ OFFERING_DEPARTMENT : shared_with
  OFFERING ||--o{ SECTION : runs
  SECTION ||--o{ SESSION_COMPONENT : requires
  SECTION ||--o{ SECTION_ENROLLMENT : registers
  STUDENT ||--o{ SECTION_ENROLLMENT : enrolls
  STUDENT_GROUP ||--o{ STUDENT_SUBGROUP : divides
  GROUP_MEMBER ||--o{ SUBGROUP_MEMBER : narrows
  SESSION_COMPONENT ||--o{ COMPONENT_AUDIENCE : serves
```

- A versioned curriculum can require courses or place them in elective groups with explicit credit thresholds. Course relationships separately capture prerequisites, corequisites, and equivalencies. A course can be shared across programs without duplicating its catalog identity.
- An offering has a primary course and an owning department. Participating departments and cross-listed catalog entries use separate associations. Shared entries point to the same offering and sections so they do not imply duplicate teaching or enrollment.
- Sections run in parallel and contain theoretical, practical, laboratory, workshop, or hybrid components. Component audiences can address a group or a practical subgroup. Group membership and section enrollment represent different relationships. A subgroup member must also have a membership in the parent group.
- Course academic credits are decimal catalog values. Teaching workload credits are separate allocations associated with approved component instructors and employment. Required contact time is measured in integer minutes per component. Occurrences describe dated teaching commitments with their own integer minutes.

## Calendars, professors, and facilities

- A campus has an IANA time zone. Each campus calendar belongs to one semester and records numbered weeks, explicit parity, and dated instruction, holiday, closure, and makeup entries. Recurrence patterns refer to the calendar. A component links to one pattern, with explicit week selections and candidate links available for custom and automatic recurrence. Each occurrence references an exact calendar date.
- Professors have departmental employment records, an employment type, dated qualifications by course and component kind, teaching preferences, availability windows, and external commitments. Approved component instructors carry individually attributed approval and a decimal teaching share. The team service checks the complete share and applicable qualifications atomically. It checks every known dated occurrence, or checks the full term when occurrence dates are pending. The separate credit allocation service checks the professor's appointment and workload policy type. Institution-specific formulas and workload limit evaluation belong to later workload policy and scheduling phases.
- A campus location contains classrooms, laboratories, or workshops. Space equipment, accessibility features, resource sharing units, and component requirements are associations. Room capacity and pool quantity are separate. Availability and commitments are dated time windows in UTC.

## Scheduling and evidence

```mermaid
erDiagram
  SEMESTER ||--o{ INSTRUCTIONAL_CALENDAR : defines
  INSTRUCTIONAL_CALENDAR ||--o{ RECURRENCE_PATTERN : supports
  SESSION_COMPONENT ||--o| COMPONENT_RECURRENCE : specifies
  COMPONENT_RECURRENCE ||--o{ TEACHING_OCCURRENCE : expands_to
  TEACHING_OCCURRENCE ||--o| FIXED_ASSIGNMENT : fixes
  TEACHING_OCCURRENCE ||--o{ ASSIGNMENT_LOCK : constrains
  INSTITUTIONAL_POLICY ||--o{ POLICY_VERSION : versions
  POLICY_VERSION ||--o{ SCHEDULING_CONSTRAINT : defines
  OPTIMIZATION_PROFILE ||--o{ SOLVER_CONFIGURATION : configures
  SOLVER_CONFIGURATION ||--o{ INPUT_SNAPSHOT : captures
  INPUT_SNAPSHOT ||--o{ SOLVER_RUN : runs
  INPUT_SNAPSHOT ||--o{ SCHEDULE_VERSION : grounds
  INPUT_SNAPSHOT ||--o{ SCENARIO_SNAPSHOT : compares
  SOLVER_RUN ||--o{ CONFLICT_REPORT : diagnoses
  CONFLICT_REPORT ||--o{ CONFLICT_EVIDENCE : explains
  CONFLICT_REPORT ||--o{ RECOMMENDATION : addresses
  RECOMMENDATION ||--o{ PROPOSED_MODIFICATION : contains
  SCHEDULE_VERSION ||--o{ SCHEDULE_ASSIGNMENT : places
  SCHEDULE_VERSION ||--o{ VALIDATION_REPORT : checks
  SCHEDULE_VERSION ||--o{ SCHEDULE_APPROVAL : reviews
  SCHEDULE_VERSION ||--o| PUBLICATION_RECORD : publishes
```

- Fixed assignments are approved inputs. Locks pin selected fields from a source assignment for the same occurrence. Assignment rows are revision-specific and can carry approved component professors and required shared-resource quantities.
- The input snapshot includes the selected solver configuration and objectives, scoped calendar, academic/resource inputs, policy versions and constraints, and the values of locked source assignments. Frozen scenarios link a base and scenario input snapshot. Solver run records keep the input, job, engine version, observed outcome, termination reason, and available objective evidence.
- Draft schedule revisions can be edited with a revision counter. Sealing freezes a revision and its assignment graph. Conflict reports and evidence, recommendation and proposed modification records, validation reports, approvals, publication records, and audit events retain explicit references and provenance.
- Publication records require a sealed complete revision and passing validation and positive approval records for that exact revision. Those structural constraints support the later publication service. Authority, completeness, scheduling validity, mathematical recommendation verification, and approval routing still require the corresponding later-phase services.

See [database schema and operating instructions](DATABASE_SCHEMA.md).

## Greenfield Phase 08A domain extensions

Use existing curriculum, cohort, catalog, group, enrollment, appointment, qualification, workload and calendar records. Phase 08 adds effective approved policy dimensions. Phase 09 introduces a revision-aware program-group count decision scoped by university, semester, owning department and program. The active group records remain separate. The manager can record a divergence or explicitly reconcile it transactionally.

Existing course relationships can be attached to a curriculum version. That relationship references a course in the version while permitting an active related course elsewhere in the university catalog. The cohort's pin determines applicable relationships. The [dated rule evaluator](docs/rebuild/academic-rule-evaluation.md) records applicability, qualification, policy and other facts with their source revisions.

## Greenfield Phase 10

A [semester snapshot](docs/rebuild/semester-validation.md) freezes dated teaching obligations separately from candidate placements and workload credits. Rooms and pools expose capabilities, capacity and half-open availability windows. Explicit lock records refer to one evidence revision and selected occurrence. New evidence pins verified placement issues and does not change the original snapshot.

Phase 10 snapshots minutes, dated obligations, memberships, qualifications, scoped windows and resource capacities. Phase 11 adds run and job evidence. Phase 12 binds placements, objective proofs and score evidence to exact snapshot and schedule revisions. Phase 18 pins departmental selections and President decisions. Phase 19 stores activation, supersession, amendments and notification attempts. Each candidate merge retains links to original offerings and requires an authorized decision before apply. See [field and authority mapping](docs/rebuild/requirements-traceability.md).
