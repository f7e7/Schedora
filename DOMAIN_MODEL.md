# Academic domain model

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
