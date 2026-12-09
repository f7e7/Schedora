# University workflows

Evidence codes: **L** current live browser to API, **A** real API/worker fixture or automated backend evidence, **M** browser with intercepted endpoints, **S** source inspection. Coverage describes the whole workflow. [Browser evidence and limitations](test-evidence.md).

| # | Workflow | Coverage and evidence | Remaining gap |
| --- | --- | --- | --- |
| 1 | Authentication, users, roles and switching | Partial · L admin and student login, grant-aware dashboard, denied direct route; A session and grant lifecycle | Invitation, grant and recovery administration as one guided experience |
| 2 | University through program hierarchy | Partial · S academic admin catalogs, A management and tenant FK | Guided provisioning and navigation through parents; no live setup from scratch |
| 3 | Terms and semesters | Partial · L term context on seeded tenant, S catalog editors | Live create-to-scheduling workflow with calendar/time-zone validation |
| 4 | Curricula and cohorts | Partial · S admin and curriculum pinning service, A two-cohort regression | Guided version/cohort history and assignment from product |
| 5 | Courses and offerings | Partial · L persisted list and invalid update, M expected CRUD actions | Positive multi-record setup journey from a clean tenant |
| 6 | Components and required teaching minutes | Partial · S admin catalogs, A five-kind snapshot tests | Explain contact minutes vs credit and workload; live all-kind setup |
| 7 | Instructors, qualifications, availability and workload | Partial · L instructor availability persisted; A dated qualification and workload | Joined guided workflow and policy-backed workload editor/review |
| 8 | Students, enrollments and groups | Partial · S academic catalogs; A membership, group-count and scope tests | Live enrollment/group reconciliation with revision and permission feedback |
| 9 | Classrooms, laboratories, shared resources | Partial · S admin catalogs; A facilities, pools and shared-capacity validation | Live entry and conflict-to-resource navigation |
| 10 | Teaching assignments | Partial · S catalogs; A scoped assignments and snapshot links | Scoped interactive assignment, qualifications and workload comparison |
| 11 | Calendar, holidays, teaching weeks, recurrence | Partial · L authorized preview; A recurrence/DST tests | Live create, exception and edit journey on calendar surface |
| 12 | Institutional policies | Backend only · A policies and scope tests; L education dashboard read projection | Effective coverage, conflict explanations and approval/activation UI; approved values external |
| 13 | Readiness and missing inputs | Partial · L dashboard projections; A snapshot preconditions | Actionable single-term checklist with source-record links |
| 14 | Snapshot | Backend only · A release fixture created immutable snapshot | Capture, review, provenance and readiness UI |
| 15 | Full scheduling configuration and start | Backend only · A release fixture submitted full job | Scope-derived execution controls; partial planning is separate |
| 16 | Job progress, cancel and recovery | Partial · A worker/lease tests and live API read; S role projection | Dedicated polling console, authorized cancellation and recovery history |
| 17 | Multiple alternatives | Partial · A real worker outputs; M comparator UI responses | Browser starts generation and opens ranked validated exact revisions |
| 18 | Validation, diagnosis and correction | Partial · L editor invalid preview; M diagnosis; A proof/repair services | Integrated conflict-to-evidence-and-verified-correction journey |
| 19 | Manual edits and locks | Partial · L draft reads/invalid preview; M edit/lock interactions; A immutable revision and locks | Real save/refresh/re-login/lock enforcement plus usable visual grid |
| 20 | What-if and incremental repair | Partial · M scenario UI; A isolated repair | Real interactive scenario from schedule context with comparison |
| 21 | Department review and selection | Partial · M governance page; A scoped exact-revision selection | Real manager browser compares, selects and confirms persistence |
| 22 | Global composite | Partial · M governance; A persisted assembly and shared-conflict checks | Global conflict-to-grid links, live invalid and success journeys |
| 23 | Presidential decision | Partial · M governance; A exact approval in release fixture | Live approve/reject/request revision as separately authenticated President |
| 24 | Publication, amendments and notifications | Partial · M publication; A exact publication, amendment/outbox coverage | Live publish/amend/republish and recipient notification acceptance |
| 25 | Student and instructor portals | Partial · L student report/export and instructor dashboard; A ownership | Personal default entry, notification/calendar deep links and live ownership acceptance |
| 26 | Reports, exports and dashboards | Verified slices · L all role dashboards, student report/export; A report and format parity | Cross-report navigation and live workflow/readback coverage for all export roles |
| 27 | Audit and monitoring | Partial · L auditor dashboard; A operational services and Phase 23 recovery | Connected audit drilldown, signed operational thresholds and incident exercise |
| 28 | Demo data and problem simulations | Missing · S test seeds and what-if infrastructure exist | Safe import/generation/catalog/reset UI and 18 verified scenario families |
