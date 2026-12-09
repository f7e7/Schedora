# Example dataset analysis

The repository contains 27 untracked source files under `example/`, including 20 XLSX, three DOCX and four PDF files. All were read locally. Counts in the inventory mean nonblank physical rows per sheet, document tables or PDF pages. These are structural counts, with headers and labels included. No raw personal rows were published, imported or committed.

## Complete source inventory

| Relative to example | Bytes | Observed structure | Import decision |
| --- | ---: | --- | --- |
| 4051/کاردانی/برنامه ترم 1 کاردانی - خام.xlsx | 15784 | 20 rows, A1:N20, 26 merges, 1 formulas / 20 rows, A1:N20, 26 merges, 1 formulas | Timetable template. Parse grid and sanitize; confirm whether sheets duplicate views. |
| 4051/کاردانی/برنامه ترم 2 کاردانی - خام.xlsx | 16234 | 23 rows, A1:N23, 26 merges, 1 formulas / 23 rows, A1:N23, 26 merges, 1 formulas | Timetable template. Parse grid and sanitize; confirm whether sheets duplicate views. |
| 4051/کاردانی/برنامه ترم 3 کاردانی - خام.xlsx | 16561 | 23 rows, A1:N23, 26 merges, 1 formulas / 23 rows, A1:N23, 26 merges, 1 formulas | Timetable template. Parse grid and sanitize; confirm whether sheets duplicate views. |
| 4051/کاردانی/برنامه ترم 4 کاردانی - خام.xlsx | 16143 | 23 rows, A1:N23, 26 merges, 1 formulas / 23 rows, A1:N23, 26 merges, 1 formulas | Timetable template. Parse grid and sanitize; confirm whether sheets duplicate views. |
| 4051/کارشناسی/برنامه ترم 1 کارشناسی - خام.xlsx | 15285 | 19 rows, A1:N19, 25 merges, 0 formulas / 19 rows, A1:N19, 25 merges, 0 formulas | Timetable template. Parse grid and sanitize; confirm whether sheets duplicate views. |
| 4051/کارشناسی/برنامه ترم 2 کارشناسی - خام.xlsx | 16160 | 21 rows, A1:N21, 26 merges, 1 formulas / 21 rows, A1:N21, 26 merges, 1 formulas | Timetable template. Parse grid and sanitize; confirm whether sheets duplicate views. |
| 4051/کارشناسی/برنامه ترم 3 کارشناسی - خام.xlsx | 16032 | 21 rows, A1:N21, 26 merges, 1 formulas / 21 rows, A1:N21, 26 merges, 1 formulas | Timetable template. Parse grid and sanitize; confirm whether sheets duplicate views. |
| 4051/کارشناسی/برنامه ترم 4 کارشناسی - خام.xlsx | 15751 | 20 rows, A1:N20, 26 merges, 1 formulas / 20 rows, A1:N20, 26 merges, 1 formulas | Timetable template. Parse grid and sanitize; confirm whether sheets duplicate views. |
| 4051/کارشناسی/برنامه ترم 5 کارشناسی - خام.xlsx | 15768 | 20 rows, A1:N20, 26 merges, 1 formulas / 20 rows, A1:N20, 26 merges, 1 formulas | Timetable template. Parse grid and sanitize; confirm whether sheets duplicate views. |
| 4051/کارشناسی/برنامه ترم 6 کارشناسی -خام.xlsx | 15790 | 21 rows, A1:N21, 26 merges, 1 formulas / 21 rows, A1:N21, 26 merges, 1 formulas | Timetable template. Parse grid and sanitize; confirm whether sheets duplicate views. |
| 4051/کارشناسی/برنامه ترم 7  کارشناسی - خام.xlsx | 15822 | 21 rows, A1:N21, 26 merges, 1 formulas / 21 rows, A1:N21, 26 merges, 1 formulas | Timetable template. Parse grid and sanitize; confirm whether sheets duplicate views. |
| 4051/کارشناسی/برنامه ترم 8 کارشناسی - خام.xlsx | 15870 | 21 rows, A1:N21, 26 merges, 1 formulas / 21 rows, A1:N21, 26 merges, 1 formulas | Timetable template. Parse grid and sanitize; confirm whether sheets duplicate views. |
| 4051/کارشناسی ناپیوسته/برنامه ترم 1 کارشناسی ناپیوسته - خام.xlsx | 15725 | 19 rows, A1:O19, 27 merges, 2 formulas / 19 rows, A1:O19, 27 merges, 2 formulas | Timetable template. Parse grid and sanitize; confirm whether sheets duplicate views. |
| 4051/کارشناسی ناپیوسته/برنامه ترم 2 کارشناسی ناپیوسته -خام.xlsx | 16094 | 21 rows, A1:O21, 27 merges, 1 formulas / 21 rows, A1:O21, 27 merges, 1 formulas | Timetable template. Parse grid and sanitize; confirm whether sheets duplicate views. |
| 4051/کارشناسی ناپیوسته/برنامه ترم 3 کارشناسی ناپیوسته -خام.xlsx | 16192 | 22 rows, A1:O22, 27 merges, 1 formulas / 22 rows, A1:O22, 27 merges, 1 formulas | Timetable template. Parse grid and sanitize; confirm whether sheets duplicate views. |
| 4051/کارشناسی ناپیوسته/برنامه ترم4 کارشناسی ناپیوسته - خام.xlsx | 16156 | 21 rows, A1:O21, 27 merges, 1 formulas / 21 rows, A1:O21, 27 merges, 1 formulas | Timetable template. Parse grid and sanitize; confirm whether sheets duplicate views. |
| خروجی 346/Book1.xlsx | 29443 | 339 rows, A1:K339, 0 merges, 0 formulas | Teaching-history staging with field normalization and pseudonyms. |
| خروجی 346/خروجي اكسل - پرتال -20-03-1405.xlsx | 17435 | 62 rows, A1:I62, 0 merges, 0 formulas | Portal requests staging with explicit subject matching and privacy review. |
| موارد مورد نیاز برای برنامه ریزی/برنامه  (سایت - ازمایشگاه - کارگاه ).docx | 20317 | 1 nonempty paragraphs; 7×10 tables | Planning form reference; map labels, review merged cells. |
| موارد مورد نیاز برای برنامه ریزی/برنامه امتحانات.xlsx | 11762 | 34 rows, A1:E83, 0 merges, 0 formulas, 29 repeated populated row tuples | Reference layout; exclude from direct catalog import. |
| موارد مورد نیاز برای برنامه ریزی/برنامه گروهی اساتید.docx | 21332 | 0 nonempty paragraphs; 7×7, 7×7, 7×7, 7×7, 7×7, 7×7, 7×7, 7×7, 7×7, 7×7 tables | Planning form reference; map labels, review merged cells. |
| موارد مورد نیاز برای برنامه ریزی/موارد موردنیاز برای برنامه ریزی.docx | 17424 | 10 nonempty paragraphs; 8×2 tables | Planning form reference; map labels, review merged cells. |
| موارد مورد نیاز برای برنامه ریزی/نمونه برنامه ترم 1- مقطع کارشناسی - خام.xlsx | 12374 | 20 rows, A1:N20, 25 merges, 0 formulas | Reference layout; exclude from direct catalog import. |
| چارت ها -کددار/چارت كامپيوتر گرايش نرم افزار ورودي 95 به بعد-با کد.pdf | 106812 | 1 pages; extracted characters 2972 | Curriculum chart. Table extraction and owner review. |
| چارت ها -کددار/چارت مهندسی کامپیوتر-کارشناسی پیوسته -مهر1403 با کد.pdf | 110829 | 1 pages; extracted characters 3103 | Curriculum chart. Table extraction and owner review. |
| چارت ها -کددار/کاردانی پیوسته کامپیوتر 1400به بعد-با کد.pdf | 76677 | 1 pages; extracted characters 2148 | Curriculum chart. Table extraction and owner review. |
| چارت ها -کددار/کارشناسی ناپیوسته کامپیوتر- با کد درس.pdf | 56668 | 2 pages; extracted characters 1895/0 | Curriculum chart. Table extraction and owner review. |

## Observed fields and quality

- Book1.xlsx is flat with 338 records after its header. Its eleven headers are دانشكده استاد (twice), شماره ترم, شماره استاد, نام خانوادگي و نام, شماره و گروه درس, نام درس, نوع واحد, واحد, مقطع درس and ساعات تدريس. The two faculty columns each had one distinct populated value; verify semantics rather than collapsing blindly. The instructor-number field was blank on 288 rows and had 49 distinct populated values. There were 198 distinct course-and-group values and 107 distinct titles. No identical full row tuple was found. Name-only joins and equating historical teaching hours with current contractual minutes are unsafe.
- The portal workbook has 61 records after its header. Fields are شناسه, نام و نام خانوادگی, حداقل واحد, حداکثر واحد, نام دروس, جدول ساعات, شماره نیمسال, تاریخ ایجاد and تاریخ بروزرسانی. There are 61 unique request IDs, 50 distinct name strings, one term value, ten missing minimums and six missing maximums. It records requests and stated hours, not verified membership, enrollment or instructor availability. Treat request ownership and field semantics as unresolved before using it.
- Timetable workbooks are spatial grids with day and time headings, merged blocks, blank slots and repeated views. The examination layout has 34 populated physical rows across an 83-row used range and 29 repeated populated row tuples. Repetition in a form is not evidence of duplicate exams. Formulas must never be treated as trusted executable input.
- The three Word files are planning forms. Lab/site/workshop and instructor planning forms are timetable grids. The planning needs file has an eight-row, two-column table. A layout cell or empty grid is not a room, availability assertion or resource inventory.
- Five PDF pages were rendered for visual inspection. Four show tabular charts with term blocks and course codes. One page of the non-continuous bachelor chart has no extracted text and appeared blank at review scale. Logical reading order and cell alignment require row-by-row validation before ingestion.
- Persian/Arabic letter variants, mixed digits, split course/section keys and embedded timetable strings require normalization with originals retained only in protected staging. The direct datasets do not provide a complete referential graph. Entity counts cannot be inferred from repeated grid and request occurrences.

## Entity mapping

| Academic entity | Present | Importable | Incomplete | Must generate for demo |
| --- | --- | --- | --- | --- |
| University and campus | Context hints | Source labels only | Stable IDs, campus links, timezone | Yes |
| Faculty and department | Faculty labels, program context | Reviewed aliases | Formal hierarchy, owner grants | Yes, for missing links |
| Program / degree | File and chart labels | Reviewed qualification | Program codes and active scope | Yes where absent |
| Course and curriculum | Titles, chart codes, units, term blocks | Yes after reviewed chart parsing | Equivalencies, effective versions and cohort pins | Missing metadata only |
| Teaching assignment / offering | Historical instructor and course-section rows | Staging only | Person keys, section split, component minutes, term mapping | Approved synthetic associations |
| Professors | Historical names and partial IDs | Synthetic aliases after safe matching | Qualifications, appointment, availability, workload policy | Yes |
| Students / enrollments | Portal requests with names | No authoritative enrollment import | Identity, cohorts, actual registrations | Yes, entirely de-identified |
| Student groups | Group suffixes / form references | Candidate identifiers | Rosters, program ownership and capacity | Yes |
| Classrooms and resources | Form labels and grid references | Candidate labels only | IDs, capacity, facilities, sharing, availability | Yes |
| Semester and calendar | Historical term labels, weekday/time headings | Alias/slot candidates | Date anchors, holidays, sessions, DST and rules | Yes |
| Policy, locks, decisions and snapshots | No trusted records | No | All policy provenance and approvals | Test-only policies and later workflow evidence |

## Required import path

1. Hash a read-only input manifest and classify artifacts and protected fields before staging.
2. Build per-format parsers with sheet, row and page provenance. Keep ambiguity, invalid references, conflicting code normalization and attendance-hour semantics visible in preview.
3. Map trusted chart/catalog facts through existing academic validation. Maintain a source-to-synthetic-key mapping and fail ambiguous joins. Strip or replace personal names, identifiers and free text before storing shareable demo records.
4. Generate only missing facts and map timetable grids to independently validated recurrence candidates. Apply an explicit synthetic policy set in a dedicated demo tenant or separate database. Use generator version, seed, parser versions and source digests as the reproducible identity.
5. Produce counts and unresolved issues before any commit. Require approved input access, transactional write or dry run, selected-scope reset, integrity checks, snapshot capture and real solver verification. Never run this pipeline against production.
