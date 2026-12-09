# Test and browser evidence

## Executed in this audit

| Check | Result | What it proves |
| --- | --- | --- |
| `pytest -m 'not integration'` on current rebuild source | 74 passed, 59 deselected, 2 cache warnings, 13.89 s | Current non-integration backend suite passes; read-only mount prevents pytest cache writes |
| Current source Playwright suite on isolated disposable PostgreSQL stack | 59 passed, 2 skipped, 1.1 min | Browser acceptance suite results, including real live Persian and all-role dashboard paths |
| Live dashboard/editor viewport capture | API 200, RTL at 1440/820/390 | Dashboard document width fits tested widths; editor overflow at 390 (scroll width 559) |
| Fresh authenticated API probes | Job, governance submission, publication list all 200 | Seeded synthetic rows are readable through current API in isolated fixture |
| Solver to publication fixture | FEASIBLE/OPTIMAL evidence accepted by validator, composite, exact approval, publication | Full synthetic backend/service chain under controlled fixture settings |
| Original example structural inspection | 27 files, 20 XLSX, 3 DOCX, 4 PDF | Formats, sheets/sections, counts and quality aggregates summarized without names |
| Phase 23 history | 133 Pytest, 59 Playwright, 7 Vitest reported passed; security gate failed | Prior documented evidence only, not re-executed fully as Phase 26 |

The disposable browser stack used cached local build dependencies after the configured image registry returned HTTP 403. Therefore this audit proves current application behavior in the disposable stack, not a reproducible clean external image build. The current headless suite deselected 59 tests, including integration tests. No Phase 23 full release gate was rerun.

## Mocked and live evidence

Mock-intercepted Playwright specs include academic administration, diagnosis, governance, partial planning, publication, report workspace, scenarios and timetable editor. They verify rendering/actions against fixture responses. They do not prove that the UI action reached PostgreSQL.

Live suite specs include foundation, Persian UX and dashboards. This phase also used live browser calls to login, reject an invalid foreign-key edit, inspect the calendar preview and editor draft, logout/login as a student, view a report/export, and submit instructor availability with persisted dashboard count. The release fixture set up some records through test APIs before browser review. That is not equivalent to a clean-start user completing academic data entry.

Screenshots are retained outside the repository in `%TEMP%\schedora-phase26\`: dashboard and editor at desktop, tablet and mobile widths. The editor mobile screenshot visibly clips fields and content. They are audit artifacts, not committed product artifacts.

## Limits

No test was added or weakened. No clean external image build, full integration suite, hardware benchmark, performance target comparison, real institutional pilot or formal user acceptance was performed in this phase. Browser security coverage remains based on the dedicated Phase 23 report and current dashboard tests. A current runtime/CVE rescan was not performed. Historical release security findings remain open.
