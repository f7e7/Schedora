# Versioned Excel interchange

Open the Persian administration workspace at `/admin`, select a university and catalog, and download its Excel template. The same [academic command service](academic-data-management.md) validates form, JSON and Excel input.

## Templates

| Version 1 key | Input fields and scope |
| --- | --- |
| `courses` | Course code, title, department UUID and academic credits |
| `professors` | Professor code and display name |
| `students` | Student code, display name and admission-cohort UUID |
| `student_groups` | Group code and name, term and program UUIDs, and optional cohort UUID |
| `classrooms` | Room code, name, campus UUID and capacity. The adapter fixes the space kind to classroom. |
| `course_offerings` | Offering code and term, course, owning department and campus UUIDs |
| `teaching_assignments` | Term, session component, professor and employment UUIDs |
| `academic_calendars` | Term and campus UUIDs, calendar sequence and IANA time zone. Dated rules and recurrence configuration are addressed in Phase 07. |

Keep the `Template` identification sheet and enter data below the headers in `Records`. Required columns must be present. Known columns can be reordered, and nullable columns can be omitted. References use canonical UUIDs from authorized catalog records. The versioned import creates records. For bulk updates or archives with expected revisions, use the Phase 05 JSON or single-sheet command interface.

## Preview and confirmation

The upload checks the `.xlsx` filename, MIME type when supplied, ZIP structure, workbook identity and schema version before running the shared validator. The limit is 1 MiB compressed, 8 MiB expanded and 100 worksheet data row positions. Blank rows are ignored, and diagnostics preserve physical worksheet row numbers. Nonempty rows appear in the preview with their validity status. Formula cells, Excel error cells, invalid references, duplicate keys and validation errors receive explicit diagnostics.

**Import policy:** a workbook with any invalid row has zero applied rows and cannot be confirmed. Download the XLSX error report, correct the source workbook and preview it again. A valid preview expires after 15 minutes. Confirmation rechecks authorization, references and uniqueness before committing all rows and their audit records in one transaction. If a race makes a row invalid, the entire commit rolls back and the response identifies the failing command. The admin screen maps confirmation diagnostics back to the preview's worksheet rows.

Reports are available to the same uploader in the same university for 30 minutes. The database stores row numbers, field names and error codes. Uploaded workbook bytes and row values are not stored in reports. Expired reports are removed when the same uploader generates a later report.

## Filters and spreadsheet safety

Exports read active records within the authorized university and accept the exact-match filters advertised for the selected template. A university administrator can export, and a department manager's import permission does not imply export permission. An export above 2,000 records requires narrower filters. Export workbooks include UUIDs and revisions and carry export metadata so they cannot be accidentally imported as create templates.

Workbook parsing rejects macros, embedded objects, encrypted ZIP entries, external relationships, document type declarations and external XML entities. It bounds sparse cell coordinates before openpyxl reads the sheets. Export and report cells derived from text are written as OOXML strings, including formula-like prefixes with leading whitespace. XML-invalid controls are represented as escaped text.

## API

All paths below start with `/api/v1/universities/{university_id}/admin`. Upload, confirmation and export require the session CSRF header.

| Path | Contract |
| --- | --- |
| `GET /excel/templates` | Lists available template keys, versions, authorized export state and filter fields. |
| `GET /excel/templates/{key}` | Downloads the XLSX input template. |
| `POST /excel/imports/preview` | Accepts raw XLSX bytes and `X-Workbook-Name`. Optional `template` query parameter checks the expected template key. Returns row outcomes and either a confirmation token or a report ID. |
| `POST /bulk/confirm` | Accepts the exact preview `commands` and `preview_id`. |
| `GET /excel/reports/{id}` | Downloads the actor-scoped XLSX error report. |
| `POST /excel/exports/{key}` | Takes a JSON `filters` object and downloads the filtered XLSX export. |
