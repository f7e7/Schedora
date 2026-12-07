from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from openpyxl import load_workbook

from schedora.academics.excel import MAX_EXPANDED_BYTES, MAX_WORKBOOK_BYTES
from schedora.academics.management import MAX_BATCH
from schedora.academics.validation import InputError
from schedora.academics.workbooks import (
    TEMPLATES,
    VERSION,
    make_workbook,
    read_versioned_workbook,
)


def fill_template(
    payload: bytes,
    rows: list[list[object]],
    *,
    drop: str = "",
    version: int = VERSION,
    hyperlink: bool = False,
) -> bytes:
    book = load_workbook(BytesIO(payload))
    try:
        sheet = book["Records"]
        if drop:
            column = next(col for col, cell in enumerate(sheet[1], 1) if cell.value == drop)
            sheet.delete_cols(column)
        for row in rows:
            sheet.append(row)
        if hyperlink:
            sheet.cell(2, 1).hyperlink = "https://example.test/"
        book["Template"]["B2"] = version
        result = BytesIO()
        book.save(result)
        return result.getvalue()
    finally:
        book.close()


@pytest.mark.parametrize("key", list(TEMPLATES))
def test_templates_expose_version_and_exact_headers(key: str) -> None:
    template = TEMPLATES[key]
    book = load_workbook(BytesIO(make_workbook(template)), read_only=True)
    try:
        assert book.sheetnames == ["Template", "Records"]
        assert book["Template"]["B1"].value == key
        assert book["Template"]["B2"].value == VERSION
        assert list(next(book["Records"].values)) == list(template.fields)
    finally:
        book.close()


@pytest.mark.parametrize(
    ("content", "filename", "code"),
    [
        (b"not a workbook", "broken.xlsx", "invalid_workbook"),
        (b"not a workbook", "broken.xls", "invalid_workbook_extension"),
        (b"x" * (MAX_WORKBOOK_BYTES + 1), "large.xlsx", "workbook_size"),
    ],
)
def test_rejects_malformed_extension_and_compressed_size(
    content: bytes, filename: str, code: str
) -> None:
    with pytest.raises(InputError, match=code):
        read_versioned_workbook(content, filename)


def test_rejects_oversized_expanded_package() -> None:
    output = BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", b"<Types/>")
        archive.writestr("xl/workbook.xml", b" " * (MAX_EXPANDED_BYTES + 1))
    with pytest.raises(InputError, match="workbook_size"):
        read_versioned_workbook(output.getvalue(), "large.xlsx")


def test_rejects_missing_columns_unsupported_versions_external_links_and_excess_rows() -> None:
    blank = make_workbook(TEMPLATES["professors"])
    cases = [
        (fill_template(blank, [["P1"]], drop="display_name"), "missing_workbook_column"),
        (
            fill_template(blank, [["P1", "Synthetic"]], version=VERSION + 1),
            "unsupported_template_version",
        ),
        (fill_template(blank, [["P1", "Synthetic"]], hyperlink=True), "unsafe_workbook"),
        (fill_template(blank, [["P1", "Synthetic"]] * (MAX_BATCH + 1)), "invalid_batch_size"),
    ]
    for contents, error in cases:
        with pytest.raises(InputError, match=error):
            read_versioned_workbook(contents, "professors.xlsx")


def test_export_writes_formula_like_values_as_strings() -> None:
    payload = make_workbook(
        TEMPLATES["professors"],
        exported=[
            {
                "id": "test",
                "revision": 1,
                "code": "+1+1",
                "display_name": '=HYPERLINK("https://example.test")',
            },
            {"id": "test-2", "revision": 1, "code": "-8+1", "display_name": "\t@SUM(1,2)"},
        ],
    )
    workbook = load_workbook(BytesIO(payload), read_only=True, data_only=False)
    try:
        for row in workbook["Records"].iter_rows(min_row=2, min_col=3, max_col=4):
            for cell in row:
                assert cell.data_type == "s"
        assert workbook["Records"]["D2"].value == '=HYPERLINK("https://example.test")'
    finally:
        workbook.close()
