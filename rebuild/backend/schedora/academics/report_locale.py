import re
from collections.abc import Iterator
from datetime import date, datetime
from zoneinfo import ZoneInfo

from persiantools.jdatetime import JalaliDate
from pydantic import JsonValue

from schedora.academics.reports import Report

TITLES = {
    "student": "برنامهٔ دانشجو",
    "instructor": "برنامه و بار تدریس مدرس",
    "group": "برنامهٔ گروه دانشجویی",
    "course": "برنامهٔ درس",
    "section": "برنامهٔ کلاس درس",
    "department": "برنامهٔ گروه آموزشی",
    "faculty": "برنامهٔ دانشکده",
    "program": "برنامهٔ رشته",
    "room": "استفاده از اتاق‌ها",
    "resource": "استفاده از منابع",
    "workload": "بار تدریس",
    "coverage": "پوشش درس‌ها و گروه‌ها",
    "quality": "کیفیت برنامه و امتیاز تطابق",
    "history": "سابقهٔ انتشار و اصلاحیه‌ها",
    "evidence": "شواهد حل‌گر و اعتبارسنجی",
}
LABELS = {
    "revision_id": "شناسهٔ نسخه",
    "publication_id": "شناسهٔ انتشار",
    "occurrence_id": "شناسهٔ جلسه",
    "course": "درس",
    "course_id": "شناسهٔ درس",
    "section": "کلاس درس",
    "section_id": "شناسهٔ کلاس درس",
    "room": "اتاق",
    "space_id": "شناسهٔ اتاق",
    "academic_date": "تاریخ آموزشی",
    "campus_timezone": "منطقهٔ زمانی پردیس",
    "starts_at": "شروع",
    "ends_at": "پایان",
    "published_at": "زمان انتشار به وقت هماهنگ جهانی",
    "minutes": "مدت (دقیقه)",
    "component_kind": "نوع جلسه",
    "visible_meetings": "تعداد جلسات قابل مشاهده",
    "visible_contact_minutes": "دقیقه‌های آموزشی قابل مشاهده",
    "workload": "بار تدریس",
    "instructor_id": "شناسهٔ مدرس",
    "contact_minutes": "دقیقهٔ تدریس",
    "allocated_credits": "اعتبار تخصیص‌یافته",
    "academic_groups": "گروه‌های دانشجویی",
    "academic_programs": "رشته‌ها",
    "facility_id": "شناسهٔ فضا یا منبع",
    "facility": "فضا یا منبع",
    "units": "واحد",
    "capacity": "ظرفیت",
    "allocated_unit_minutes": "واحد-دقیقهٔ تخصیص‌یافته",
    "utilization": "میزان استفاده",
    "dimension": "بعد گزارش",
    "required_minutes": "دقیقهٔ الزامی",
    "placed_minutes": "دقیقهٔ برنامه‌ریزی‌شده",
    "reason": "دلیل",
    "affected_occurrences": "جلسات متأثر",
    "hard_valid": "اعتبار قیود قطعی",
    "complete": "کامل",
    "within_negotiable_budget": "در محدودهٔ تعارض مجاز",
    "visible_hard_violations": "نقض قطعی قابل مشاهده",
    "visible_negotiable_conflicts": "تعارض قابل مذاکرهٔ قابل مشاهده",
    "match_score": "امتیاز تطابق",
    "score_status": "وضعیت امتیاز",
    "validator_version": "نسخهٔ اعتبارسنج",
    "snapshot_digest": "اثر انگشت ورودی",
    "source_job_id": "شناسهٔ اجرای مبدأ",
    "source_job_outcome": "نتیجهٔ اجرای مبدأ",
    "source_solver_version": "نسخهٔ حل‌گر مبدأ",
    "id": "شناسه",
    "name": "نام",
    "overall": "امتیاز کل",
    "metrics": "شاخص‌ها",
    "code": "کد تشخیصی",
    "occurrences": "جلسات",
}
VALUES = {
    "theory": "نظری",
    "practical": "عملی",
    "laboratory": "آزمایشگاهی",
    "workshop": "کارگاهی",
    "hybrid": "ترکیبی",
    "course": "درس",
    "group": "گروه",
    "unavailable": "ناموجود",
    "scope_limited": "محدود به حوزهٔ دسترسی",
    "stored_exact_revision": "ثبت‌شده برای همان نسخه",
    "evaluated_exact_revision": "محاسبه‌شده برای همان نسخه",
    "OPTIMAL": "بهینه",
    "FEASIBLE": "دارای جواب شدنی",
    "UNKNOWN": "نامشخص",
    "PROVEN_INFEASIBLE": "ناممکن با اثبات",
    "TIME_LIMIT": "پایان مهلت",
}
ENUMS = {"component_kind", "dimension", "score_status", "source_job_outcome", "native_status"}
NUMERIC_STRINGS = {"allocated_credits", "overall", "normalized"}
DIGITS = str.maketrans("0123456789.", "۰۱۲۳۴۵۶۷۸۹٫")
LTR_VALUE = re.compile(r"[ -~]+")


def digits(value: object) -> str:
    return str(value).translate(DIGITS)


def academic_date(value: date) -> str:
    day = JalaliDate(value)  # type: ignore[no-untyped-call]
    return digits(f"{day.year:04d}/{day.month:02d}/{day.day:02d}")


def present(key: str, value: JsonValue, zone: str) -> str | int | float:
    if value is None:
        return "ناموجود"
    if isinstance(value, bool):
        return "بله" if value else "خیر"
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, list):
        return "، ".join(str(present(key, item, zone)) for item in value) or "خالی"
    if isinstance(value, dict):
        return (
            "، ".join(
                f"{LABELS.get(field, 'جزئیات')}: {present(field, item, zone)}"
                for field, item in value.items()
            )
            or "خالی"
        )
    if key == "academic_date":
        return academic_date(date.fromisoformat(value))
    if key in {"starts_at", "ends_at", "published_at"}:
        local = datetime.fromisoformat(value).astimezone(ZoneInfo(zone))
        offset = local.strftime("%z")
        timezone = f"UTC{offset[:3]}:{offset[3:5]}" if offset != "+0000" else "UTC"
        return f"{academic_date(local.date())} · {digits(local.strftime('%H:%M'))} · {timezone}"
    if key in ENUMS:
        return VALUES.get(value, "وضعیت دیگر")
    if key in NUMERIC_STRINGS:
        return digits(value)
    return value


def direction(value: object) -> str:
    return "ltr" if LTR_VALUE.fullmatch(str(value)) else "rtl"


def presentation(report: Report) -> Iterator[tuple[str, int, str, str | int | float]]:
    for key in ("revision_id", "publication_id"):
        yield ("خلاصه", 0, LABELS[key], present(key, report.data()[key], "UTC"))
    for key, value in report.summary.items():
        yield ("خلاصه", 0, LABELS.get(key, "جزئیات"), present(key, value, "UTC"))
    for index, row in enumerate(report.rows, 1):
        zone = str(row.get("campus_timezone") or "UTC")
        for key, value in row.items():
            yield ("ردیف", index, LABELS.get(key, "جزئیات"), present(key, value, zone))
