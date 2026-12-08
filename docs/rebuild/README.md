# Schedora rebuild product requirements

Schedora is a university-wide teaching timetable and decision support platform. The rebuild starts in a new `rebuild/` application directory in Phase 02. The repository root's backend, frontend, Compose configuration, migrations, and databases are legacy references. The dedicated branch retains their history. Use a separate Compose project and database for the rebuild, with independent migration roots and storage. Any future data transfer requires an approved mapping and dry run through the new import service.

The legacy baseline is `c592c1b` on `origin/main`. Its Phase 04 work includes tenant-scoped accounts, organizational grants, academic records, academic snapshots, and personal published timetable views. Its documentation also describes staged imports, policy configuration, full-semester scheduling, and publication as target workflows. Treat those designs as reference material. The [legacy architecture](../../ARCHITECTURE.md), [database](../../DATABASE_SCHEMA.md), [permissions](../../PERMISSION_MATRIX.md), and [progress](../../DEVELOPMENT_PROGRESS.md) distinguish implemented behavior from planned work. Local example documents are outside this phase's evidence and deliverables.

## Confirmed product scope

- Manage universities, faculties, departments, educational groups, programs, academic years and semesters, admission cohorts, curriculum versions, course catalogs and equivalencies, instructors, students, student groups, rooms, and shared resources.
- Bind each admission cohort to its applicable curriculum version. Department managers set group counts per program and assign qualified instructors to offerings. Instructors submit personal teaching preferences and unavailability. Calendar owners configure working days and time slots.
- Suggest low-enrollment merges using an approved eligibility policy. Show affected offerings, cohorts, equivalencies, enrollments, teaching requirements, qualifications, resources, and timetable impacts. Require a department manager's decision before any merge takes effect. If a candidate spans departments, hold it until an institutional rule identifies all required approvers. Record the decision, update the source data transactionally, and capture a fresh snapshot.
- Generate university-wide alternatives, explain conflicts and verified corrective actions, collect departmental selections, assemble and validate the composite, obtain presidential approval, and publish versioned timetables. Preserve immutable decisions and evidence.
- Deliver personal instructor and student portals and scoped reports and exports by student, instructor, and student group. Support manual forms, versioned Excel import and export, and scoped integrations through shared services.
- Deliver a Persian RTL interface across desktop, tablet, and mobile. Use English names in code, data schemas, and API fields. Support accessible feedback, keyboard operation, mixed-direction codes and names, and canonical machine-readable dates.
- Provide authentication, secure password storage, short-lived revocable sessions, scoped authorization, migrations, structured error handling, audit history, automated tests, Docker deployment, environment configuration, installation and operations guides, and verified backup and restore. Production readiness requires an approved institutional pilot.

## Institutional decisions

The [decision register](institutional-decision-register.md) tracks pending institutional inputs and consequences. The [Phase 08 policy service](institutional-policies.md) records independent approval and resolves explicit scoped precedence.

| Decision owner to confirm | Input needed | Behavior while unresolved |
| --- | --- | --- |
| Registrar and calendar owner | Term dates, time zone, instructional weeks, holidays, makeups, display calendar and contact-minute conversion | Block snapshot capture for affected terms with missing required policy. Use synthetic calendars in development. |
| Academic policy owner | Qualification and workload rules, equivalencies, mandatory overlaps, candidate merge eligibility and cross-department approvals | Block decisions with missing facts. Hold merges awaiting policy or an authorized decision. |
| Academic policy owner | Negotiable constraint catalog, effective budget, severity rules and preference settings | Use an empty negotiable catalog until approved. Hard constraints continue to apply. |
| Registrar and President | Target alternative count, diversity threshold, treatment of validated composites with approved negotiable conflicts, who may publish | Require at least two alternatives to start departmental comparison. Hold publication until approved policy and an explicit publisher grant are available. |
| Data and operations owners | Import identifiers and formats, retention, privacy, service targets, recovery objectives, identity provider and pilot sign-off | Use synthetic fixtures, local identity and uncommitted secrets in development. Require operational decisions before pilot. |

The fallback behavior above is a proposed engineering default for missing configuration. Institutional policy changes require approval and an effective version.

## Design and delivery

- [Architecture, database and API](technical-design.md)
- [Scheduling, permissions, workflow and Persian UI](scheduling-and-workflow.md)
- [Implementation roadmap and acceptance gates](roadmap.md)
- [Requirements reconciliation and traceability](requirements-traceability.md)
- [Role dashboards](dashboards.md)
- [Explainable academic rule evaluation](academic-rule-evaluation.md)
- [Full-semester inputs and independent validation](semester-validation.md)
- [CP-SAT scheduling and durable jobs](cp-sat-jobs.md)
- [Lexicographic optimization and Match Score](optimization.md)

The Phase 08A matrix makes dashboards, versioned reporting in PDF, CSV, JSON, XLSX and applicable iCalendar, manual editing, locks, isolated what-if and verified repairs explicit. Persian is the default with Persian calendar display and locale formatting. English UI remains subject to a separate scope decision. Institutional rules remain versioned decisions made by the appropriate university authority. Phase 08A assigns ownership and verification to remaining implementation phases.
