# Schedora product requirements

The greenfield scope and precedence decisions are recorded in the [rebuild specification](docs/rebuild/README.md) and [requirements reconciliation](docs/rebuild/requirements-traceability.md). The original requirements below provide context for those decisions.

- **Product** · Schedora
- **Tagline** · Complex Constraints. Simple Schedules.
- **Description** · Intelligent Scheduling & Decision Support Platform.
- **Status** · Phase 01 product definition. Requirements and proposed targets await institutional validation.

Schedora supports academic operations teams that must build, approve, publish, and maintain institution-wide teaching timetables. Each result must be traceable to approved academic data, policies, and decisions for the entire semester. The initial release scope covers teaching timetables. Examination scheduling, admissions, payroll, and learning delivery are outside that scope. Approved integrations can supply data or consume schedules.

## Personas and permissions

All access is denied by default and checked server-side against the university, authorized organizational units, semester, action, and record. A university is the default tenant boundary. A person with appointments at multiple universities receives distinct grants and works in an explicit tenant context.

- **Platform operator** provisions tenants and operates deployments. Access to academic records requires a separately approved, time-limited, audited support grant.
- **University administrator** manages the organizational hierarchy, memberships, role grants, and tenant settings. Academic approval or publication requires an explicit grant.
- **Policy owner or registrar** manages policy and calendar versions and reviews proposed institutional changes. The approval chain enforces separation of duties.
- **Department data steward** maintains scoped courses, offerings, groups, enrollment inputs, professor qualifications, and workload data. Stewards can import, correct, and submit data for review.
- **Facilities coordinator** manages rooms, laboratories, shared-resource capacity, closures, and reservations. Shared records expose only the information required by authorized participants.
- **Professor** submits own availability and preferences and views assigned work and published schedules. Authorized reviewers manage qualification and workload records.
- **Scheduler** validates snapshots, launches and compares runs, edits drafts, manages authorized locks, and submits scenarios, repairs, and recommendations for review.
- **Approver** reviews evidence and approves or rejects the exact policy change or schedule revision within delegated scope. **Publisher** activates an approved revision with an explicit publish grant.
- **Student or program adviser** views the published schedule within authorized scope. Student-facing views avoid exposing private enrollments and professor records.
- **Auditor** reads scoped versions, decisions, and audit history. **Integration account** uses narrowly scoped import or export permissions with independent credential lifecycle.

## Functional requirements

- **FR-01 · Organization and access.** Support multiple universities, campuses, faculties, departments, programs, and semesters. Scope identity, roles, integrations, files, jobs, schedules, and audit records. Support authorized resource sharing within a tenant and isolation between tenants.
- **FR-02 · Academic and resource data.** Manage professors, qualifications with validity, availability, teaching credits and workload limits, courses, term offerings and sections, student groups, enrollments, classrooms, labs, pools, and shared resources. Support theoretical, practical, laboratory, workshop, and hybrid components with their own delivery, contact-time, qualification, equipment, and capacity requirements.
- **FR-03 · Data entry and interchange.** Provide administrative forms, versioned Excel import and export templates, and scoped external APIs. Use shared validation and canonical identifiers across inputs. Stage imports, show row and field diagnostics, preview changes, and commit reviewed changes transactionally. Support safe retries and reconciliation by stable identifiers.
- **FR-04 · Policy and calendar configuration.** Configure approved, versioned policies at authorized scopes, including inheritance and precedence. Configure academic weeks, holidays, closures, makeup dates, campus time zones, teaching windows, and exceptions. Support every-week, odd-week, even-week, custom-week, and solver-selected recurrence from an approved candidate set.
- **FR-05 · Expert system.** Apply a versioned knowledge base to derive explainable facts, warnings, and applicable constraints. Include source records, rule versions, and a trace understandable to academic staff. Detect conflicting or missing rules before solving.
- **FR-06 · Constraint programming.** Build a full-semester model from immutable data, policy, and calendar snapshots. Preserve all hard constraints and required contact time. Run asynchronously with progress, cancellation, limits, and recorded versions, outcome, and termination reason. Store solver inputs and results in PostgreSQL with appropriate retention.
- **FR-07 · Objectives and alternatives.** Apply the fixed nine-tier greenfield priority. Obtain explicit approval before adding or reordering an objective. Show the metric breakdown, objective configuration, proof status, and meaningful assignment differences for each alternative. Report when the requested number of distinct schedules has not been found.
- **FR-08 · Diagnosis and corrective actions.** Explain proven conflicts using affected assignments, input facts, and policy references. Evaluate approved candidate changes individually and in combination. Label each displayed fix with verification evidence, its impact and cost, search scope, and proof status. Require approval and fresh validation before applying a change.
- **FR-09 · Partial schedules.** Offer an explicitly requested best-effort mode with hard-valid assigned occurrences and a separate list of omissions, reasons where known, outstanding contact time, and coverage metrics. Keep partial schedules out of the publication workflow.
- **FR-10 · Editing, what-if, and repair.** Permit authorized draft edits and assignment locks with immediate conflict feedback and revision checks. Isolate what-if scenarios. For repairs, use the chosen base revision, preserve locks and completed occurrences, minimize disruption using the configured objective, and show an occurrence-level diff.
- **FR-11 · Lifecycle and publication.** Assign review permissions and approval steps by policy. Record review decisions, version history, and audit events. Independently validate the exact complete approved revision before activating it. Keep prior versions accessible to authorized users and publish amendments as new versions. Notify only authorized affected recipients with delivery tracking and retries.
- **FR-12 · Views and exports.** Provide scoped views by group, professor, space, and program. Export Excel, PDF, CSV, JSON, and iCalendar from a selected authorized version. Include revision, scope, and time-zone metadata as appropriate. Calendar exports must represent actual occurrences, changes, and cancellations using stable event identifiers. [iCalendar specification](https://www.rfc-editor.org/rfc/rfc5545.html)
- **FR-13 · Localization and accessibility.** Deliver Persian-first RTL interfaces, validation messages, reports and notifications. English LTR delivery requires a separate product decision. Support mixed-direction names and codes, local date display, and accessible keyboard interactions. Retain canonical dates, identifiers, and time zones.
- **FR-14 · Deployment and operations.** Support SaaS and on-premise deployment, configuration and audit exports, controlled upgrades, backups and restoration, monitoring, and internal or external notification delivery. The core product must operate without external AI APIs.

## Semester lifecycle

1. **Prepare.** Registrar creates a semester and assigns owners. Policy owners approve the scoped calendar and policy version. Stewards and facilities staff maintain data using forms, imports, and APIs. Professors confirm availability through the configured process.
2. **Reconcile.** Validate identities, qualifications, capacities, contact-time inputs, recurrence, and resource availability. Assign each blocking data issue to its owner. Freeze a versioned set of inputs for a solver run.
3. **Schedule.** Run the full-semester model. Compare valid alternatives using the same snapshot and objective configuration. Route data errors to stewards, proven conflicts to diagnosis, and inconclusive runs to investigation or retry.
4. **Resolve.** Review independent verification for suggested corrections. Approve institutional changes before they take effect. Rebuild the input snapshot after approved changes. Use scenarios, manual edits, locks, or valid partial schedules for planning.
5. **Approve and publish.** Submit a complete revision. Approvers see the input versions, independent validation, and change summary. The publisher activates the approved version, makes scoped exports available, and records notifications.
6. **Amend.** Log a closure, absence, enrollment change, or other incident. Branch from the published revision, preserve elapsed occurrences, assess impact, repair within scope, and reapprove. Publish a new revision and deliver the delta to affected people.
7. **Close.** Reconcile remaining obligations and outstanding delivery incidents with the registrar. Archive versions and evidence under the approved retention policy and review operational outcomes before the next cycle.

## Non-functional requirements

- **NFR-01 · Data integrity and recoverability.** PostgreSQL is authoritative for versions, inputs, approvals, jobs, publication state, and audit evidence. Caches and exports are derived. Use transaction boundaries, revision checks, and idempotency so crashes and retries cannot create duplicate imports, approvals, or publications. Demonstrate restore and recovery against approved RPO and RTO.
- **NFR-02 · Security and privacy.** Enforce tenant and scope checks across requests, storage, asynchronous workers, exports, and notifications. Encrypt data in transit and at rest, restrict service privileges, redact operational logs, and version retention and access policies. Use synthetic data in the repository. Confirm applicable institutional and jurisdictional obligations during intake.
- **NFR-03 · Capacity and responsiveness.** Make service latency, import capacity, job budgets, throughput, queue latency, and operational SLOs configurable by approved deployment profile. Document a repeatable reference workload and report measured results with inputs and environment.
- **NFR-04 · Accessibility and localization.** Target WCAG 2.2 AA in the supported Persian critical flows. Test with assistive technology and verify Persian bidirectional layout, date display, and supported exports. [WCAG 2.2](https://www.w3.org/TR/WCAG22/)
- **NFR-05 · Evidence and observability.** Correlate requests, runs, revisions, approvals, and notifications without logging unnecessary personal data. Record model and validator versions, configuration, objective values and bounds where available, time limits, and termination reasons. Retain enough approved evidence to reproduce and investigate decisions.
- **NFR-06 · Deployment parity.** Use equivalent core validation, solving, editing, and publication behavior across approved SaaS and on-premise profiles. Validate installation, migration, rollback or forward recovery, backup restoration, and operation with external AI endpoints unavailable.

See [Business rules](BUSINESS_RULES.md) for missing institutional inputs and [Acceptance criteria](ACCEPTANCE_CRITERIA.md) for release gates and proposed performance targets.

## Greenfield Phase 08A requirements authority

The [76-requirement matrix](docs/rebuild/requirements-traceability.md) expands FR-01–14 and NFR-01–06 into testable delivery contracts. It governs greenfield scope when earlier statements differ. The exact nine scheduling priorities are fixed. Weight and normalization choices apply to Match Score or approved inputs within a tier. President approval of the exact composite revision is required. Publication uses a separate explicit grant and a freshly validated complete revision.

Persian is the default experience. English LTR delivery requires a separate product decision. PDF, CSV, JSON, XLSX and applicable iCalendar exports are committed scope. Phase 25 delivers authorized real-data dashboards. Department managers control program group counts and decide eligible merge proposals. Institutional decision owners must approve effective policies before they are used.
