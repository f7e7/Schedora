# Academic calendar and session recurrence

## Configure a calendar

Use the [academic administration workspace](academic-data-management.md) to create a calendar for a semester and campus. Pick its IANA time zone, then configure the following catalogs using the calendar UUID.

| Catalog | Configuration |
| --- | --- |
| `academic_weeks` | Give each week a number, one to seven inclusive local dates, an explicit `odd` or `even` label, and a teaching flag. Week ranges must stay in the semester and may leave gaps. Overlapping ranges block generation. |
| `calendar_working_days` | List permitted ISO weekdays, with Monday as 1 and Sunday as 7. The system does not preselect working days. |
| `calendar_days` | Record specific `instruction`, `makeup`, `holiday` or `closure` dates. Instruction and makeup open a date explicitly. Holiday and closure override weekly working days. Outside a configured teaching week, an explicit open date can host a one-time or moved session. |
| `calendar_time_slots` | Name a time window with ordered local start and end times. A session can fit within a slot or use its own local start. Different slot definitions may overlap. Actual conflicting occurrences block generation. |
| `recurring_sessions` | Reference a session component from an offering at this campus. Supply duration in elapsed minutes and use a time slot UUID or a local clock start. Patterns `weekly`, `odd`, `even` and `custom` take a weekday. Pattern `once` takes a date. |
| `recurring_session_weeks` | Select the week UUIDs for a custom rule. Each selected teaching week must contain the selected weekday. |
| `session_exceptions` | Address a nominal occurrence by rule UUID and original local date. Use `cancel` or `reschedule`. A reschedule requires a new local date and start and can specify a replacement duration. The replacement uses its own start and duration rather than its old slot. |

Odd and even rules use the stored week labels. Holidays, nonworking weekdays, closures and cancellations appear in the preview as omissions. An exception that has no matching nominal occurrence blocks generation. A one-time or replacement session aimed at a closed date also blocks generation.

## Preview and materialize

Select an academic calendar record and preview its occurrences. The preview includes local academic dates, actual UTC intervals, explicit omissions and conflicts, and recurring minutes compared with each component's required contact minutes. Generation leaves academic obligations unchanged. An incomplete recurring plan remains visible for subsequent validation.

Time zones use IANA rules. For a clock time repeated during a transition, set `fold` to 0 for the earlier occurrence or 1 for the later occurrence. A nonexistent local time requires a corrected start. Once resolved, intervals are half-open and durations use elapsed time. An unslotted overnight session is allowed only when its occupied local dates are open and within the semester.

The service detects overlaps for the same component and shared assigned professors. It compares new occurrences with active dated records in the same university semester, including other campuses, using UTC. It verifies appointment and qualification coverage for assigned professors. Student, room and resource feasibility remain part of the full scheduling model and independent validator.

Generation requires the latest preview fingerprint. It recomputes validation in a scoped transaction, blocks conflicts and stale plans, and reconciles dated rows by rule and original date. Unchanged generation is idempotent. Cancelled or removed generated occurrences are archived. An existing dated occurrence that exactly matches its rule and interval is retained. Other manually recorded occurrences remain in place and participate in conflict detection. Each material change records an academic audit event.

## API

University administrators configure the catalogs through the existing academic commands. The following routes are under `/api/v1/universities/{university_id}/admin/calendars/{calendar_id}/occurrences`.

| Method and suffix | Result |
| --- | --- |
| `GET /preview` | Returns the calendar zone, term, proposed occurrences, omissions, problems, coverage and confirmation fingerprint. |
| `POST /generate` | Checks the supplied `fingerprint` and returns created, updated, archived and unchanged counts. Requires the session CSRF header. |
| `GET` | Returns active dated occurrences, with original recurrence dates when generated. |
