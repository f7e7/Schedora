import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from typing import Any
from uuid import UUID
from xml.etree.ElementTree import ParseError
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile

from defusedxml import ElementTree as SafeXml  # type: ignore[import-untyped]
from defusedxml.common import DefusedXmlException  # type: ignore[import-untyped]
from openpyxl import Workbook, load_workbook
from openpyxl.utils.cell import column_index_from_string
from openpyxl.utils.exceptions import InvalidFileException

from schedora.academics.excel import MAX_EXPANDED_BYTES, MAX_WORKBOOK_BYTES
from schedora.academics.management import MAX_BATCH
from schedora.academics.validation import Command, InputError, fields_for, model_for

EXCEL_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
VERSION = 1
MAX_EXPORT_ROWS = 2000
MAX_SHEET_COLUMNS = 32
MARKER = "schedora-template"
SHEET_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
EXCEL_MESSAGES = {
    "invalid_workbook_cell": "Formula or error cells are forbidden.",
    "invalid_field": "The field value does not match the catalog type.",
    "required_field": "The field requires a value.",
    "unknown_field": "The field is not defined by the catalog.",
    "invalid_reference": "The referenced record is inactive, unavailable, or outside this scope.",
    "duplicate_record": "The unique catalog key already exists or repeats inside this workbook.",
    "unqualified_assignment": "The appointment or qualification does not cover the teaching dates.",
    "constraint_violation": "The row violates a catalog constraint.",
    "invalid_timezone": "Enter a valid IANA timezone.",
    "not_found": "The resource is unavailable to the current account.",
    "stale_revision": "A record changed after the preview.",
}


@dataclass(frozen=True)
class Template:
    key: str
    catalog: str
    title: str
    filters: tuple[str, ...]
    fixed_kind: str | None = None

    @property
    def fields(self) -> dict[str, dict[str, object]]:
        return {
            key: value
            for key, value in fields_for(model_for(self.catalog)).items()
            if self.fixed_kind is None or key != "kind"
        }

    def describe(self) -> dict[str, object]:
        fields = self.fields
        return {
            "key": self.key,
            "catalog": self.catalog,
            "title": self.title,
            "version": VERSION,
            "filters": {key: fields[key] for key in self.filters},
        }


TEMPLATES = {
    template.key: template
    for template in (
        Template("courses", "courses", "دروس", ("department_id", "code")),
        Template("professors", "professors", "استادان", ("code",)),
        Template("students", "students", "دانشجویان", ("admission_cohort_id", "code")),
        Template(
            "student_groups",
            "student_groups",
            "گروه‌های دانشجویی",
            ("semester_id", "program_id", "admission_cohort_id", "code"),
        ),
        Template("classrooms", "teaching_spaces", "کلاس‌ها", ("campus_id", "code"), "classroom"),
        Template(
            "course_offerings",
            "offerings",
            "ارائه‌های درسی",
            ("semester_id", "department_id", "campus_id", "course_id", "code"),
        ),
        Template(
            "teaching_assignments",
            "teaching_assignments",
            "تخصیص استاد",
            ("semester_id", "component_id", "professor_id"),
        ),
        Template(
            "academic_calendars",
            "academic_calendars",
            "تقویم‌های آموزشی",
            ("semester_id", "campus_id", "sequence", "timezone"),
        ),
    )
}


@dataclass
class ParsedWorkbook:
    template: Template
    commands: list[tuple[int, Command]]
    issues: list[dict[str, object]]
    values: dict[int, dict[str, object]]


def template_for(key: str) -> Template:
    try:
        return TEMPLATES[key]
    except KeyError:
        raise InputError(404, "unknown_template") from None


def _checked_package(content: bytes) -> None:
    if not content or len(content) > MAX_WORKBOOK_BYTES:
        raise InputError(413, "workbook_size")
    with ZipFile(BytesIO(content)) as archive:
        parts = archive.infolist()
        names = {part.filename for part in parts}
        if (
            len(parts) != len(names)
            or len(parts) > 100
            or "[Content_Types].xml" not in names
            or "xl/workbook.xml" not in names
        ):
            raise InputError(422, "invalid_workbook")
        if sum(part.file_size for part in parts) > MAX_EXPANDED_BYTES:
            raise InputError(413, "workbook_size")
        for part in parts:
            name = part.filename.casefold()
            if (
                part.flag_bits & 1
                or part.compress_type not in {ZIP_DEFLATED, ZIP_STORED}
                or ".." in name.split("/")
                or "\\" in name
                or name.endswith("vbaproject.bin")
                or name.startswith(("xl/externallinks/", "xl/embeddings/", "xl/activex/"))
            ):
                raise InputError(422, "unsafe_workbook")
            if not name.endswith((".xml", ".rels")):
                continue
            root = SafeXml.fromstring(
                archive.read(part), forbid_dtd=True, forbid_entities=True, forbid_external=True
            )
            if name == "[content_types].xml" and any(
                "macroenabled" in item.attrib.get("ContentType", "").casefold() for item in root
            ):
                raise InputError(422, "unsafe_workbook")
            if name.endswith(".rels") and any(
                item.attrib.get("TargetMode", "").casefold() == "external" for item in root
            ):
                raise InputError(422, "unsafe_workbook")
            if root.tag == f"{SHEET_NS}worksheet":
                _check_cells(root)


def _check_cells(root: Any) -> None:
    # Bound sparse coordinates before openpyxl expands gaps into empty cells.
    previous_row = 0
    for row in root.iter(f"{SHEET_NS}row"):
        row_text = row.attrib.get("r", "")
        if not re.fullmatch(r"[1-9][0-9]{0,6}", row_text):
            raise InputError(422, "invalid_workbook")
        row_number = int(row_text)
        if row_number <= previous_row:
            raise InputError(422, "invalid_workbook")
        previous_row = row_number
        if row_number > MAX_BATCH + 1:
            raise InputError(422, "invalid_batch_size")
        seen: set[str] = set()
        for cell in row.iter(f"{SHEET_NS}c"):
            coordinate = cell.attrib.get("r", "")
            match = re.fullmatch(r"([A-Z]{1,3})([1-9][0-9]{0,6})", coordinate)
            if not match or coordinate in seen or int(match[2]) != row_number:
                raise InputError(422, "invalid_workbook")
            if column_index_from_string(match[1]) > MAX_SHEET_COLUMNS:
                raise InputError(422, "invalid_workbook_headers")
            seen.add(coordinate)


def read_versioned_workbook(content: bytes, filename: str) -> ParsedWorkbook:
    if not filename or len(filename) > 255 or not filename.casefold().endswith(".xlsx"):
        raise InputError(422, "invalid_workbook_extension")
    try:
        _checked_package(content)
        workbook = load_workbook(
            BytesIO(content), read_only=True, data_only=False, keep_links=False
        )
        try:
            if workbook.sheetnames != ["Template", "Records"]:
                raise InputError(422, "invalid_template_layout")
            info = workbook["Template"]
            if (
                info["A1"].value != MARKER
                or info["A2"].value != "version"
                or info["A3"].value != "purpose"
                or info["B3"].value != "import"
                or not isinstance(info["B1"].value, str)
            ):
                raise InputError(422, "invalid_template_metadata")
            if type(info["B2"].value) is not int or info["B2"].value != VERSION:
                raise InputError(422, "unsupported_template_version")
            template = TEMPLATES.get(info["B1"].value)
            if template is None:
                raise InputError(422, "unknown_template")
            return _read_rows(workbook, template)
        finally:
            workbook.close()
    except (
        BadZipFile,
        InvalidFileException,
        DefusedXmlException,
        ParseError,
        KeyError,
        ValueError,
        OSError,
        TypeError,
        RuntimeError,
    ):
        raise InputError(422, "invalid_workbook") from None


def _read_rows(workbook: Workbook, template: Template) -> ParsedWorkbook:
    sheet = workbook["Records"]
    sheet.reset_dimensions()
    source = sheet.iter_rows(min_row=1, max_col=MAX_SHEET_COLUMNS)
    header = next(source, ())
    header_values = [cell.value for cell in header]
    while header_values and header_values[-1] is None:
        header_values.pop()
    fields = template.fields
    if (
        not header_values
        or any(not isinstance(key, str) or key not in fields for key in header_values)
        or len(set(header_values)) != len(header_values)
    ):
        raise InputError(422, "invalid_workbook_headers")
    columns = [str(key) for key in header_values]
    for key in fields:
        if fields[key]["required"] and key not in columns:
            raise InputError(422, "missing_workbook_column", key)
    result = ParsedWorkbook(template, [], [], {})
    for number, row in enumerate(source, start=2):
        if not any(cell.value is not None for cell in row):
            continue
        if number > MAX_BATCH + 1:
            raise InputError(422, "invalid_batch_size")
        if any(cell.value is not None for cell in row[len(columns) :]):
            raise InputError(422, "invalid_workbook_headers")
        values: dict[str, object] = {}
        rejected: str | None = None
        for key, cell in zip(columns, row, strict=False):
            value = cell.value
            if value is None:
                continue
            if cell.data_type in {"f", "e"}:
                rejected = rejected or key
                continue
            if isinstance(value, datetime) and fields[key]["type"] == "date":
                value = (
                    value.date()
                    if value == datetime.combine(value.date(), datetime.min.time())
                    else value
                )
            values[key] = value
        result.values[number] = {key: str(value) for key, value in values.items()}
        if rejected is not None:
            result.issues.append(
                {"row": number, "field": rejected, "code": "invalid_workbook_cell"}
            )
            continue
        command_values = dict(values)
        if template.fixed_kind is not None:
            command_values["kind"] = template.fixed_kind
        result.commands.append(
            (
                number,
                Command(
                    catalog=template.catalog,
                    action="create",
                    values=command_values,
                ),
            )
        )
    if not result.values:
        raise InputError(422, "empty_workbook")
    return result


def make_workbook(
    template: Template,
    *,
    exported: list[dict[str, object]] | None = None,
) -> bytes:
    workbook = Workbook()
    info = workbook.active
    assert info is not None
    info.title = "Template"
    info.append([MARKER, template.key])
    info.append(["version", VERSION])
    info.append(["purpose", "export" if exported is not None else "import"])
    sheet = workbook.create_sheet("Records")
    sheet.freeze_panes = "A2"
    columns = list(template.fields)
    if exported is not None:
        columns = ["id", "revision", *columns]
    sheet.append(columns)
    if exported is not None:
        for index, record in enumerate(exported, start=2):
            for col, key in enumerate(columns, start=1):
                _cell(sheet.cell(index, col), record.get(key))
        sheet.auto_filter.ref = sheet.dimensions
    return _save(workbook)


def make_report(issues: list[dict[str, object]]) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = "Errors"
    sheet.append(["row", "field", "code", "message"])
    sheet.freeze_panes = "A2"
    for index, issue in enumerate(issues, start=2):
        code = str(issue["code"])
        for col, value in enumerate(
            (
                issue["row"],
                issue.get("field"),
                code,
                EXCEL_MESSAGES.get(code, code),
            ),
            start=1,
        ):
            _cell(sheet.cell(index, col), value)
    return _save(workbook)


def _cell(cell: Any, value: object) -> None:
    if isinstance(value, (UUID, Decimal)):
        value = str(value)
    if isinstance(value, str):
        # Force OOXML string type even when openpyxl recognizes a formula.
        value = re.sub(
            r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]",
            lambda match: f"\\u{ord(match[0]):04X}",
            value,
        )
        cell.value = value
        cell.data_type = "s"
        if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n")):
            cell.quotePrefix = True
    elif value is None or isinstance(value, (int, float, date)):
        cell.value = value
    else:
        raise TypeError("unsupported spreadsheet cell")


def _save(workbook: Workbook) -> bytes:
    output = BytesIO()
    try:
        workbook.save(output)
        return output.getvalue()
    finally:
        workbook.close()
