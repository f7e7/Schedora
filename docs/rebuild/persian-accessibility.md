# Persian localization and accessibility

The web document declares `fa-IR` and RTL. The product display locale explicitly requests the Solar Hijri calendar and Persian digits with `fa-IR-u-ca-persian-nu-arabext`. This presentation follows the [Unicode CLDR Persian locale](https://cldr.unicode.org/translation/language-specific/persian). It does not change semester, recurrence, holiday or scheduling policy.

## Date, time and mixed text

- APIs retain Gregorian ISO date-only strings and timezone-aware instants. Date-only values format as calendar dates on a UTC day, without converting them through a browser or campus offset.
- Academic calendar previews and authorized published timetable rows display the frozen calendar's IANA zone. The offset is visible with local times, including repeated wall times around DST. UTC remains explicit for solver evidence, scenario controls and revision operations without one display campus.
- Date-only catalog inputs accept Persian or Latin digits in Solar Hijri year/month/day. The conversion checks round-trip equality so invalid leap dates fail before submission. Timetable and scenario edits accept separate Persian date and 24-hour time controls, then send a canonical UTC instant.
- Intrinsically directional identifiers use isolation. API problem codes map to Persian messages. Unknown problems receive a Persian fallback. Structured field errors have a matching accessible description and focus goes to the first known invalid field.

## Accessible navigation and controls

Each screen has a focusable main landmark with a keyboard skip link. Navigation, primary controls, details, data tables and the archive dialog use native elements. Dialogs open with focus on the cancel control and close with Escape. Outline styles apply to links, buttons, form controls and keyboard-focusable scrolling regions. Report tables keep their own horizontal scroll region on narrow displays. Status and error messages use live semantic roles. Timetable edits remain possible through a keyboard form.

## PDF and XLSX

The report renderers use [DejaVu Sans](https://dejavu-fonts.github.io/) from Debian's `fonts-dejavu-core` package and follow the [upstream font license](https://github.com/dejavu-fonts/dejavu-fonts/blob/master/LICENSE). The Docker image installs the font. A non-container PDF installation can point `SCHEDORA_REPORT_FONT` at a licensed compatible TrueType font. XLSX uses DejaVu Sans when installed on the reader's machine and relies on the reader's available fallback otherwise.

PDF applies Persian joining and Unicode bidi ordering per wrapped line, embeds the font and records logical `ActualText` for compatible readers. A4 pages repeat the Persian heading and column labels. XLSX opens on the localized RTL report sheet with directional cell alignment, literal Persian numerals, wrapped values, frozen headers and one-page-wide A4 printing. Canonical numeric types and report values remain on the hidden `Report` sheet. CSV and JSON keep their machine contracts, and ICS keeps canonical UTC instants and stable event identity.

The localized report tests check font embedding, joining, mixed-direction text, logical content, page breaks, XLSX print settings and canonical data. The live browser journey signs in to the disposable API stack, exercises keyboard navigation and a localized field error, checks calendar display and draft conversion, and downloads the authorized report. The Chromium desktop, tablet and mobile variants run axe on the home screen, administration error state and published report.

Manual validation with assistive technologies and additional browser/operating-system combinations remains outside the automated evidence. The PDF has logical text spans. Full PDF/UA structure and conformance are unverified. Spreadsheet font fallback depends on the viewer. Phase 25 will verify the new dashboards once available.
