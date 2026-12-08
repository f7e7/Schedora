import csv
import json
from collections.abc import Iterator
from datetime import UTC, datetime
from functools import lru_cache
from io import BytesIO, StringIO
from pathlib import Path
from textwrap import wrap
from threading import Lock
from typing import Literal
from uuid import UUID

from openpyxl import Workbook
from pydantic import JsonValue
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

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
    sheet.title = "Report"
    sheet.append(["table", "row", "field", "part", "json_fragment"])
    for index, values in enumerate(cells(report), 2):
        for column, value in enumerate(values, 1):
            _cell(sheet.cell(index, column), value)
    sheet.freeze_panes = "D2"
    stream = BytesIO()
    workbook.save(stream)
    return stream.getvalue()


@lru_cache(maxsize=1)
def pdf_font() -> str:
    paths = (
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
    )
    for path in paths:
        if path.is_file():
            pdfmetrics.registerFont(TTFont("SchedoraUnicode", str(path)))
            return "SchedoraUnicode"
    raise InputError(503, "report_pdf_font_unavailable")


def pdf_export(report: Report) -> bytes:
    # A ReportLab TTFont object shares document-specific font state.
    with FONT_LOCK:
        output = BytesIO()
        font = pdf_font()
        width, height = A4
        canvas = Canvas(output, pagesize=A4, pageCompression=1)
        canvas.setTitle(f"Schedora | {report.kind} | {report.revision_id}")

        def heading() -> float:
            canvas.setFont(font, 15)
            canvas.drawString(44, height - 45, f"Schedora · {report.kind}")
            canvas.setFont(font, 9)
            canvas.drawString(44, height - 63, str(report.revision_id))
            canvas.drawRightString(width - 44, 27, str(canvas.getPageNumber()))
            return height - 86

        y = heading()
        for table, index, key, value in entries(report):
            text = f"{table} {index} · {key} {value}"
            for block in wrap(text, width=88, replace_whitespace=False, drop_whitespace=False):
                for line in simpleSplit(block, font, 9, width - 88):
                    if y < 46:
                        canvas.showPage()
                        y = heading()
                    canvas.drawString(44, y, line)
                    y -= 13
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
