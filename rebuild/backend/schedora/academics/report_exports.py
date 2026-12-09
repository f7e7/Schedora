import csv
import json
import os
import re
from collections.abc import Iterator
from datetime import UTC, datetime
from functools import lru_cache
from io import BytesIO, StringIO
from itertools import zip_longest
from pathlib import Path
from threading import Lock
from typing import Literal
from uuid import UUID

from arabic_reshaper import ArabicReshaper  # type: ignore[import-untyped]
from bidi import get_display  # type: ignore[import-untyped]
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.page import PageMargins
from openpyxl.worksheet.properties import PageSetupProperties
from openpyxl.worksheet.worksheet import Worksheet
from pydantic import JsonValue
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from schedora.academics.report_locale import TITLES, digits, direction, presentation
from schedora.academics.reports import CalendarChange, Report
from schedora.academics.validation import InputError
from schedora.academics.workbooks import EXCEL_TYPE, _cell

Format = Literal["json", "csv", "xlsx", "pdf", "ics"]
TYPES: dict[Format, str] = {
    "json": "application/json",
    "csv": "text/csv",
    "xlsx": EXCEL_TYPE,
    "pdf": "application/pdf",
    "ics": "text/calendar",
}
FONT_LOCK = Lock()
RESHAPER = ArabicReshaper(configuration={"delete_harakat": False, "shift_harakat_position": True})


def compact(value: JsonValue) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def entries(report: Report) -> Iterator[tuple[str, int, str, str]]:
    data = report.data()
    for key in ("revision_id", "publication_id", "kind", "summary"):
        yield ("report", 0, key, compact(data[key]))
    for index, row in enumerate(report.rows, 1):
        for key, value in row.items():
            yield ("rows", index, key, compact(value))


def cells(report: Report) -> Iterator[tuple[str, int, str, int, str]]:
    for table, index, key, value in entries(report):
        for offset in range(0, len(value), 8000):
            # JSON string quoting protects both formula-like values and continuation fragments.
            yield (table, index, key, offset // 8000, compact(value[offset : offset + 8000]))


def csv_export(report: Report) -> bytes:
    stream = StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(("table", "row", "field", "part", "json_fragment"))
    writer.writerows(cells(report))
    return stream.getvalue().encode("utf-8-sig")


def xlsx_export(report: Report) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = "گزارش"
    localized_sheet(report, sheet)
    canonical = workbook.create_sheet("Report")
    canonical.sheet_state = "hidden"
    canonical.append(["table", "row", "field", "part", "json_fragment"])
    for index, values in enumerate(cells(report), 2):
        for column, value in enumerate(values, 1):
            _cell(canonical.cell(index, column), value)
    stream = BytesIO()
    workbook.save(stream)
    return stream.getvalue()


def localized_sheet(report: Report, sheet: Worksheet) -> None:
    sheet.sheet_view.rightToLeft = True
    sheet.freeze_panes = "C3"
    sheet.merge_cells("A1:D1")
    sheet["A1"] = TITLES[report.kind]
    sheet["A1"].font = Font(name="DejaVu Sans", bold=True, size=16, color="174558")
    sheet["A1"].alignment = Alignment(horizontal="right", readingOrder=2)
    sheet.row_dimensions[1].height = 30
    sheet.append(["بخش", "ردیف", "عنوان", "مقدار"])
    for cell in sheet[2]:
        cell.font = Font(name="DejaVu Sans", size=12, bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="174558")
        cell.alignment = Alignment(horizontal="right", readingOrder=2)
    stripe = PatternFill("solid", fgColor="EFF5F6")
    for letter, width in zip("ABCD", (10, 7, 28, 62), strict=True):
        sheet.column_dimensions[letter].width = width
    for section, index, label, value in presentation(report):
        fragments = (
            [value[offset : offset + 760] for offset in range(0, len(value), 760)] or [""]
            if isinstance(value, str)
            else [value]
        )
        for fragment in fragments:
            row = sheet.max_row + 1
            for col, field in enumerate((section, index or "", label, fragment), 1):
                cell = sheet.cell(row, col)
                # The canonical sheet retains the numeric value. Use literal text here
                # because print engines can ignore a workbook's numeral locale.
                shown = digits(field) if isinstance(field, (int, float)) else field
                _cell(cell, shown)
                cell.font = Font(name="DejaVu Sans", size=12)
                if row % 2:
                    cell.fill = stripe
                cell.alignment = Alignment(
                    horizontal="right",
                    vertical="top",
                    wrapText=True,
                    readingOrder=1 if direction(field) == "ltr" else 2,
                )
                if isinstance(field, (int, float)):
                    cell.number_format = "@"
            lines = max((len(str(fragment)) + 42) // 43, (len(label) + 20) // 21)
            sheet.row_dimensions[row].height = max(21, 17 * lines)
    sheet.auto_filter.ref = f"A2:D{sheet.max_row}"
    sheet.print_title_rows = "1:2"
    sheet.print_options.horizontalCentered = True
    sheet.page_margins = PageMargins(left=0.3, right=0.3, top=0.45, bottom=0.45)
    sheet.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0


@lru_cache(maxsize=1)
def pdf_font() -> str:
    bundled = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    custom = os.environ.get("SCHEDORA_REPORT_FONT")
    paths = (Path(custom), bundled) if custom else (bundled,)
    for path in paths:
        if path.is_file():
            pdfmetrics.registerFont(TTFont("SchedoraUnicode", str(path), shapable=True))
            return "SchedoraUnicode"
    raise InputError(503, "report_pdf_font_unavailable")


def visual(value: str) -> str:
    return str(
        get_display(RESHAPER.reshape(value), base_dir="L" if direction(value) == "ltr" else "R")
    )


def pdf_lines(value: str, font: str, available: float) -> Iterator[str]:
    parts = re.sub(r"\s+", " ", value).strip().split(" ")
    line = ""
    for word in parts:
        proposed = f"{line} {word}" if line else word
        if pdfmetrics.stringWidth(visual(proposed), font, 10) <= available:
            line = proposed
            continue
        if line:
            yield line
        line = ""
        for letter in word:
            candidate = line + letter
            if line and pdfmetrics.stringWidth(visual(candidate), font, 10) > available:
                yield line
                line = letter
            else:
                line = candidate
    if line:
        yield line


def pdf_export(report: Report) -> bytes:
    # A ReportLab TTFont object shares document-specific font state.
    with FONT_LOCK:
        output = BytesIO()
        font = pdf_font()
        width, height = A4
        title = TITLES[report.kind]
        canvas = Canvas(output, pagesize=A4, pageCompression=1)
        canvas.setTitle(title)
        left, right = 42, width - 42
        label_edge, value_edge = right - 75, right - 220

        def line(text: str, x: float, y: float, size: int = 10) -> None:
            shaped = visual(text)
            code = text.encode("utf-16-be").hex().upper()
            canvas.addLiteral(f"/Span << /ActualText <FEFF{code}> >> BDC")
            canvas.setFont(font, size)
            canvas.drawRightString(x, y, shaped)
            canvas.addLiteral("EMC")

        def heading() -> float:
            canvas.setFillColor(colors.HexColor("#174558"))
            line(title, right, height - 42, 16)
            line(digits(canvas.getPageNumber()), right, 25, 9)
            canvas.rect(left, height - 80, right - left, 24, fill=1, stroke=0)
            canvas.setFillColor(colors.white)
            for x, name in ((right - 9, "بخش"), (label_edge, "عنوان"), (value_edge, "مقدار")):
                line(name, x, height - 72)
            canvas.setFillColor(colors.HexColor("#172635"))
            return height - 98

        y = heading()
        for row_number, (section, index, label, value) in enumerate(presentation(report)):
            position = f"{section} {digits(index)}" if index else section
            text = digits(value) if isinstance(value, (int, float)) else value
            columns = zip_longest(
                pdf_lines(position, font, right - label_edge - 20),
                pdf_lines(label, font, label_edge - value_edge - 10),
                pdf_lines(text, font, value_edge - left - 12),
                fillvalue="",
            )
            for entry_position, entry_label, item in columns:
                if y < 46:
                    canvas.showPage()
                    y = heading()
                if row_number % 2:
                    canvas.setFillColor(colors.HexColor("#EFF5F6"))
                    canvas.rect(left, y - 5, right - left, 16, fill=1, stroke=0)
                    canvas.setFillColor(colors.HexColor("#172635"))
                if entry_position:
                    line(entry_position, right - 9, y)
                if entry_label:
                    line(entry_label, label_edge, y)
                line(item, value_edge, y)
                y -= 16
        canvas.save()
        return output.getvalue()


def stamp(value: datetime) -> str:
    return value.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def ics_escape(value: object) -> str:
    return (
        str(value)
        .replace("\\", "\\\\")
        .replace("\r", "")
        .replace("\n", "\\n")
        .replace(";", "\\;")
        .replace(",", "\\,")
    )


def folded(line: str) -> str:
    chunks: list[str] = []
    current: list[str] = []
    size = 0
    for character in line:
        length = len(character.encode())
        if size + length > 75:
            chunks.append("".join(current))
            current, size = [" "], 1
        current.append(character)
        size += length
    chunks.append("".join(current))
    return "\r\n".join(chunks)


def calendar_export(tenant: UUID, report: Report, changes: list[CalendarChange]) -> bytes:
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Schedora//Timetable//EN",
        f"X-SCHEDORA-REVISION:{report.revision_id}",
    ]
    for event in changes:
        row = event.row
        lines.extend(
            [
                "BEGIN:VEVENT",
                f"UID:{tenant}.{row['occurrence_id']}@schedora",
                f"SEQUENCE:{event.sequence}",
                f"DTSTAMP:{stamp(event.stamp)}",
                f"DTSTART:{stamp(datetime.fromisoformat(str(row['starts_at'])))}",
                f"DTEND:{stamp(datetime.fromisoformat(str(row['ends_at'])))}",
                f"SUMMARY:{ics_escape(row['course'])}",
                f"LOCATION:{ics_escape(row['room'])}",
                f"DESCRIPTION:{ics_escape(compact(row))}",
                "STATUS:CANCELLED" if event.cancelled else "STATUS:CONFIRMED",
                "END:VEVENT",
            ]
        )
    lines.append("END:VCALENDAR")
    return ("\r\n".join(map(folded, lines)) + "\r\n").encode()


def render(report: Report, kind: Format, tenant: UUID, changes: list[CalendarChange]) -> bytes:
    if max(len(report.rows), len(changes)) > 10000:
        raise InputError(422, "report_export_too_large")
    if kind == "json":
        return compact(report.data()).encode()
    if kind == "csv":
        return csv_export(report)
    if kind == "xlsx":
        return xlsx_export(report)
    if kind == "pdf":
        return pdf_export(report)
    return calendar_export(tenant, report, changes)
