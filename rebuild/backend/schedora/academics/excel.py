from datetime import datetime
from io import BytesIO
from zipfile import BadZipFile, ZipFile

from defusedxml.common import DefusedXmlException  # type: ignore[import-untyped]
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from pydantic import ValidationError

from schedora.academics.management import MAX_BATCH
from schedora.academics.validation import Command, InputError, fields_for, model_for

MAX_WORKBOOK_BYTES = 1024 * 1024
MAX_EXPANDED_BYTES = 8 * MAX_WORKBOOK_BYTES
META = {"action", "id", "revision"}


def workbook_commands(content: bytes, catalog: str) -> list[Command]:
    fields = fields_for(model_for(catalog))
    if not content or len(content) > MAX_WORKBOOK_BYTES:
        raise InputError(413, "workbook_size")
    try:
        with ZipFile(BytesIO(content)) as archive:
            if sum(item.file_size for item in archive.infolist()) > MAX_EXPANDED_BYTES:
                raise InputError(413, "workbook_size")
            if any(name.casefold().endswith("vbaproject.bin") for name in archive.namelist()):
                raise InputError(422, "invalid_workbook")
        workbook = load_workbook(
            BytesIO(content), read_only=True, data_only=False, keep_links=False
        )
        try:
            if len(workbook.worksheets) != 1:
                raise InputError(422, "workbook_requires_one_sheet")
            sheet = workbook.worksheets[0]
            if sheet.max_column is not None and sheet.max_column > len(fields) + len(META):
                raise InputError(422, "invalid_workbook_headers")
            sheet.reset_dimensions()
            source = sheet.iter_rows(min_row=1)
            header_cells = next(source, ())
            headers = [
                str(cell.value).strip() if cell.value is not None else "" for cell in header_cells
            ]
            keys = [key for key in headers if key]
            if not keys or len(set(keys)) != len(keys) or set(keys) - (fields.keys() | META):
                raise InputError(422, "invalid_workbook_headers")
            commands: list[Command] = []
            for row_number, row in enumerate(source, start=2):
                if row_number > MAX_BATCH + 1:
                    raise InputError(422, "invalid_batch_size")
                if any(cell.value is not None for cell in row[len(headers) :]):
                    raise InputError(422, "invalid_workbook_headers")
                data: dict[str, object] = {}
                for key, cell in zip(headers, row, strict=False):
                    if cell.value is None:
                        continue
                    if cell.data_type in {"f", "e"}:
                        raise InputError(422, "invalid_workbook_cell", f"{row_number}:{key}")
                    if not key:
                        raise InputError(422, "invalid_workbook_headers")
                    value = cell.value
                    if isinstance(value, datetime) and fields.get(key, {}).get("type") == "date":
                        value = value.date()
                    data[key] = value
                if data:
                    try:
                        commands.append(
                            Command.model_validate(
                                {
                                    "catalog": catalog,
                                    "action": data.pop("action", "create"),
                                    "id": data.pop("id", None),
                                    "revision": data.pop("revision", None),
                                    "values": data,
                                }
                            )
                        )
                    except ValidationError:
                        raise InputError(422, "invalid_workbook_command", str(row_number)) from None
            return commands
        finally:
            workbook.close()
    except (BadZipFile, InvalidFileException, DefusedXmlException, KeyError, ValueError, OSError):
        raise InputError(422, "invalid_workbook") from None
