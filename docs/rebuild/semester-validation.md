# Full-semester inputs and independent schedule validation

Phase 10 captures the university's entire active semester under the same transaction lock used by academic, availability and policy writes. The snapshot pins source IDs and revisions, the applicable approved policy IDs and exact activation decisions, start and end dates, Phase 07 dated occurrences, and locks and their evidence revisions. Students and instructors are represented by opaque IDs in scheduling inputs. Personal display names and codes are excluded.

## Snapshot readiness

Each active offering needs a section and each section needs at least one component. Every component needs a teaching assignment and a workload allocation for each assigned instructor. Calendars must be materialized from their current recurrence and exception definitions, or contain explicit dated occurrences with valid calendar coverage. The sum of occurrence durations must exactly match each component's required minutes. A snapshot with no components, missing reference, incomplete recurrence, unsupported applicable policy or incomplete contact time is rejected. It is valid to capture a complete input whose constraints later prove unsatisfiable, such as a semester with insufficient room capacity.

The snapshot preserves all five component kinds, enrollments, audience membership, qualifications, capacities and known facilities. If a component declares an audience, each listed audience member must be enrolled in its section. Seat demand counts distinct attending students. An explicit whole-group assignment conflicts with assignment of any subgroup of that group. Disjoint practical subgroups may meet in parallel if they share no actual students, staff or other resources.

Calendar candidate windows are frozen as UTC instants using the approved campus zone and eligible local days. Each placement stays on its obligation's local start date. A configured recurrence slot constrains the corresponding occurrence. A moved occurrence uses the makeup calendar day. An overnight obligation includes the UTC boundaries for every occupied academic date. Qualification checks cover every date actually occupied. Adjacent half-open intervals are allowed unless an approved setup or travel buffer requires a gap.

Canonical serialization uses sorted object keys, stable ID ordering for database inputs, exact decimal credit strings and normalized UTC interval instants. SHA-256 covers the schema version, university, term, source rows, executable projections, policies and lock anchors. Actors and capture timestamps are recorded separately. An unchanged capture reuses the stored snapshot ID. PostgreSQL row-level security and immutable-table triggers protect snapshots and revision evidence.

## Approved policy payloads

Phase 08 approval and precedence select any applicable version by the obligation's local start date. Capture records departmental and applicable program-specific policies. Every applicable scope must approve a negotiable exception for that exception to be treated as negotiable. Unsupported workload, scheduling constraints or resource policy payloads stop capture.

| Category | Phase 10 schema |
| --- | --- |
| Workload | `schema_version: 1`, nonnegative decimal `max_credits`, `mode: allocated` or `contact_minutes`. The latter requires an explicit positive `minutes_per_credit`. Each assigned instructor's allocation must match that exact conversion. Allocated mode uses the recorded assignment credits. Limits sum distinct assignments covered by that instructor and policy for the whole semester. |
| Constraints and academic constraints | `schema_version: 1`, optional `instructor_unavailability` of `hard` or `negotiable` and optional `forbidden_space_ids`. An unavailable window intersecting a possible placement window requires an approved classification. Preferences remain input for later optimization. |
| Negotiable conflicts | Phase 08 `budget` and `eligible_constraints` schema. The implemented negotiable predicate is instructor unavailability. Hard rules still gate validity. The report counts distinct courses globally and per applicable budget. |
| Resource intervals | `schema_version: 1`, `setup_minutes`, and `travel` entries with directed `from_campus_id`, `to_campus_id`, `minutes`. Setup reserves the room and pools immediately before class. Travel checks adjacent commitments for a person or group at different campuses with gaps under 24 hours. An absent route is reported as unresolved. |

Workload and resource-interval policies must resolve. No conversion, workload cap, setup duration or route is seeded by the product. Facilities have explicit capability keys. Laboratory and workshop components require their corresponding space kind. Optional availability windows restrict the facility to their union. Closure windows always take precedence. Shared pools have integer capacity across simultaneous reservations, including setup.

## Authorized API

The following routes are relative to `/api/v1/universities/{university_id}/semesters/{semester_id}/scheduling`. Writes use the existing session and CSRF header.

| Route | Behavior |
| --- | --- |
| `GET /me/availability`, `PUT /me/availability` | Read or replace the current instructor's semester windows. Replacement requires `expected_digest` and a list of typed, timezone-aware intervals. No instructor ID is accepted. |
| `GET /assignments/{assignment_id}/availability` | Return only preference and unavailability windows for the instructor of an authorized assignment. Scope follows the offering's campus, faculty and department. |
| `POST /snapshots`, `GET /snapshots/{key}` | Capture or retrieve full frozen evidence. Full access requires a university-wide evidence grant. |
| `POST /snapshots/{key}/validate` | Submit a candidate containing occurrence UUID, space UUID and timezone-aware interval for each placement. Returns and stores an immutable revision with an independent report. An optional solver feasibility claim has no effect on validation. |
| `GET /revisions/{key}` | Retrieve the recorded placements and evidence for the exact revision and snapshot. |
| `POST /locks` | Pin time, space or both from a valid, complete revision within its negotiable budget. The originating snapshot must still match current inputs. A new snapshot includes the lock and its evidence. |

University administrators configure `space_capabilities`, `component_capabilities` and `facility_windows` through the shared academic catalog commands. Evidence writes require a university-wide administrator or scheduling operator. University-wide auditors can read the stored evidence. Scoped operators use the assignment projection.

## Validation report

The independent function reads only the stored snapshot and candidate. It returns `valid` for hard constraints, `complete` for coverage, and `within_negotiable_budget` for the distinct-course limits. Each hard violation, omission and negotiable conflict carries the rule code, applicable source or occurrence identifiers, details and Persian explanation. The persisted result identifies the validator version and snapshot digest. This phase provides validation evidence for later editing, composite assembly and publication. It does not activate or publish schedules.
