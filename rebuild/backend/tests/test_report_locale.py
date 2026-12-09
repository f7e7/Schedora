import re
import unicodedata
from datetime import date
from io import BytesIO
from uuid import UUID

from openpyxl import load_workbook
from pypdf import PdfReader
from pypdf.generic import DictionaryObject

from schedora.academics.report_exports import pdf_export, visual, xlsx_export
from schedora.academics.report_locale import academic_date, present
from schedora.academics.reports import Report


def example(count: int) -> Report:
    return Report(
        UUID(int=1),
        UUID(int=2),
        "student",
        [
            {
                "course": "آزمایشگاه ABC-123 دانشگاه",
                "occurrence_id": str(UUID(int=3)),
                "academic_date": "2025-03-21",
                "starts_at": "2025-03-21T02:30:00Z",
                "campus_timezone": "Asia/Tehran",
                "minutes": 60,
            }
        ]
        * count,
        {"visible_meetings": count},
    )


def test_persian_date_only_and_campus_zones() -> None:
    assert academic_date(date(2025, 3, 20)) == "۱۴۰۳/۱۲/۳۰"
    assert academic_date(date(2025, 3, 21)) == "۱۴۰۴/۰۱/۰۱"
    assert present("academic_date", "2025-03-21", "Pacific/Honolulu") == "۱۴۰۴/۰۱/۰۱"
    assert present("starts_at", "2025-03-21T02:30:00Z", "Asia/Tehran") == (
        "۱۴۰۴/۰۱/۰۱ · ۰۶:۰۰ · UTC+03:30"
    )
    assert "۰۱:۵۹ · UTC-05:00" in str(
        present("starts_at", "2025-03-09T06:59:00Z", "America/New_York")
    )
    assert "۰۳:۰۰ · UTC-04:00" in str(
        present("starts_at", "2025-03-09T07:00:00Z", "America/New_York")
    )


def test_workbook_rtl_persian_display_and_canonical_sheet() -> None:
    workbook = load_workbook(BytesIO(xlsx_export(example(1))))
    try:
        sheet = workbook["گزارش"]
        assert workbook.active == sheet
        assert sheet.sheet_view.rightToLeft and sheet.print_title_rows == "$1:$2"
        assert sheet.page_setup.fitToWidth == 1 and sheet.page_setup.fitToHeight == 0
        assert [cell.value for cell in sheet[2]] == ["بخش", "ردیف", "عنوان", "مقدار"]
        rows = {str(row[2].value): row[3] for row in list(sheet.iter_rows())[2:]}
        assert rows["درس"].value == "آزمایشگاه ABC-123 دانشگاه"
        assert rows["تاریخ آموزشی"].value == "۱۴۰۴/۰۱/۰۱"
        assert rows["شروع"].value == "۱۴۰۴/۰۱/۰۱ · ۰۶:۰۰ · UTC+03:30"
        assert rows["مدت (دقیقه)"].value == "۶۰"
        assert rows["مدت (دقیقه)"].number_format == "@"
        assert rows["شناسهٔ جلسه"].alignment.readingOrder == 1
        assert workbook["Report"].sheet_state == "hidden"
        assert any(
            "2025-03-21T02:30:00Z" in str(cell) for row in workbook["Report"].values for cell in row
        )
    finally:
        workbook.close()


def test_pdf_embeds_font_joins_mixed_text_and_repeats_page_heading() -> None:
    text = "آزمایشگاه ABC-123 دانشگاه"
    shaped = visual(text)
    assert "ABC-123" in shaped
    assert shaped != unicodedata.normalize("NFKC", shaped)
    assert visual(str(UUID(int=3))) == str(UUID(int=3))
    pdf = PdfReader(BytesIO(pdf_export(example(12))))
    assert len(pdf.pages) > 1
    for page in pdf.pages:
        contents = page.get_contents()
        assert contents is not None
        logical = [
            bytes.fromhex(entry.decode()).decode("utf-16-be")
            for entry in re.findall(rb"/ActualText <FEFF([0-9A-F]+)>", contents.get_data())
        ]
        assert "برنامهٔ دانشجو" in logical and "مقدار" in logical
        resources = page["/Resources"]
        assert isinstance(resources, DictionaryObject)
        font_resources = resources["/Font"]
        assert isinstance(font_resources, DictionaryObject)
        assert any(
            "/FontDescriptor" in font.get_object()
            and "/FontFile2" in font.get_object()["/FontDescriptor"]
            for font in font_resources.values()
        )
