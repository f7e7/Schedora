from datetime import date, datetime, time
from decimal import Decimal
from functools import lru_cache
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    TypeAdapter,
    ValidationError,
    model_validator,
)
from sqlalchemy import Numeric, String, Table, inspect

from schedora.academics import catalog as c
from schedora.academics import teaching as t
from schedora.academics.base import VersionedRecord
from schedora.academics.calendar import (
    AcademicCalendar,
    AcademicWeek,
    CalendarDay,
    CalendarTimeSlot,
    CalendarWorkingDay,
    RecurringSession,
    RecurringSessionWeek,
    SessionException,
)
from schedora.academics.schedule_models import ComponentCapability, FacilityWindow, SpaceCapability
from schedora.identity.auth import IdentityError

CATALOGS: dict[str, tuple[type[VersionedRecord], str]] = {
    "space_capabilities": (SpaceCapability, "امکانات فضای آموزشی"),
    "component_capabilities": (ComponentCapability, "نیازهای امکانات جلسه"),
    "facility_windows": (FacilityWindow, "بازه‌های دسترسی فضا و منبع"),
    "universities": (c.University, "دانشگاه"),
    "campuses": (c.Campus, "پردیس‌ها"),
    "faculties": (c.Faculty, "دانشکده‌ها"),
    "departments": (c.Department, "گروه‌های آموزشی"),
    "educational_groups": (c.EducationalGroup, "واحدهای آموزشی"),
    "degree_levels": (c.DegreeLevel, "مقاطع تحصیلی"),
    "academic_programs": (c.AcademicProgram, "رشته‌های تحصیلی"),
    "academic_years": (c.AcademicYear, "سال‌های تحصیلی"),
    "semesters": (c.Semester, "نیم‌سال‌ها"),
    "curriculum_versions": (c.CurriculumVersion, "نسخه‌های برنامه درسی"),
    "curriculum_courses": (c.CurriculumCourse, "دروس برنامه درسی"),
    "admission_cohorts": (c.AdmissionCohort, "ورودی‌ها"),
    "courses": (c.Course, "دروس"),
    "course_relationships": (c.CourseRelationship, "روابط دروس"),
    "offerings": (t.Offering, "ارائه‌های درسی"),
    "sections": (t.Section, "کلاس‌های درسی"),
    "session_components": (t.SessionComponent, "اجزای آموزشی"),
    "professors": (c.Professor, "استادان"),
    "employment_types": (c.EmploymentType, "انواع استخدام"),
    "professor_employments": (c.ProfessorEmployment, "سوابق استخدام"),
    "professor_qualifications": (c.ProfessorQualification, "صلاحیت‌های تدریس"),
    "students": (c.Student, "دانشجویان"),
    "enrollments": (t.Enrollment, "ثبت‌نام‌ها"),
    "student_groups": (t.StudentGroup, "گروه‌های دانشجویی"),
    "student_subgroups": (t.StudentSubgroup, "زیرگروه‌ها"),
    "group_memberships": (t.GroupMembership, "عضویت در گروه"),
    "subgroup_memberships": (t.SubgroupMembership, "عضویت در زیرگروه"),
    "component_audiences": (t.ComponentAudience, "مخاطبان آموزشی"),
    "teaching_spaces": (c.TeachingSpace, "فضاهای آموزشی"),
    "shared_resources": (c.SharedResource, "منابع مشترک"),
    "component_resources": (t.ComponentResource, "منابع موردنیاز درس"),
    "teaching_assignments": (t.TeachingAssignment, "تخصیص استاد"),
    "workload_allocations": (t.WorkloadAllocation, "واحد موظفی"),
    "academic_calendars": (AcademicCalendar, "تقویم‌های آموزشی"),
    "academic_weeks": (AcademicWeek, "هفته‌های آموزشی"),
    "calendar_days": (CalendarDay, "تعطیلی‌ها و روزهای استثنا"),
    "calendar_working_days": (CalendarWorkingDay, "روزهای کاری"),
    "calendar_time_slots": (CalendarTimeSlot, "بازه‌های زمانی"),
    "recurring_sessions": (RecurringSession, "جلسات آموزشی"),
    "recurring_session_weeks": (RecurringSessionWeek, "هفته‌های انتخابی"),
    "session_exceptions": (SessionException, "استثناهای جلسات"),
}
SYSTEM_FIELDS = frozenset({"id", "tenant_id", "revision", "archived_at"})
Action = Literal["create", "update", "archive"]


class InputError(IdentityError):
    def __init__(self, status: int, code: str, field: str | None = None) -> None:
        super().__init__(status, code)
        self.field = field


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid")

    catalog: str = Field(max_length=48)
    action: Action
    id: UUID | None = None
    revision: int | None = Field(default=None, ge=1)
    values: dict[str, Any] = Field(default_factory=dict, max_length=24)

    @model_validator(mode="after")
    def validate_shape(self) -> "Command":
        if self.action == "create":
            if self.id is not None or self.revision is not None:
                raise ValueError("create does not accept id or revision")
        elif self.id is None or self.revision is None:
            raise ValueError("update and archive require id and revision")
        if self.action == "archive" and self.values:
            raise ValueError("archive does not accept values")
        return self


def table_for(model: type[VersionedRecord]) -> Table:
    table = inspect(model).local_table
    assert isinstance(table, Table)
    return table


def model_for(key: str) -> type[VersionedRecord]:
    if key not in CATALOGS:
        raise InputError(404, "unknown_catalog")
    return CATALOGS[key][0]


def fields_for(model: type[VersionedRecord]) -> dict[str, dict[str, object]]:
    table = table_for(model)
    fields: dict[str, dict[str, object]] = {}
    for column in table.columns:
        if column.key in SYSTEM_FIELDS:
            continue
        reference = next(
            (
                fk.column.table.name
                for fk in column.foreign_keys
                if fk.column.name == "id" and fk.column.table.name in CATALOGS
            ),
            None,
        )
        fields[column.key] = {
            "type": column.type.python_type.__name__,
            "required": not column.nullable and column.server_default is None,
            "reference": reference,
        }
    return fields


@lru_cache
def field_adapter(model: type[VersionedRecord], name: str) -> TypeAdapter[Any]:
    column = table_for(model).c[name]
    if isinstance(column.type, String):
        return TypeAdapter(
            Annotated[
                str,
                StringConstraints(
                    strip_whitespace=True, min_length=1, max_length=column.type.length
                ),
            ]
        )
    if isinstance(column.type, Numeric):
        return TypeAdapter(
            Annotated[
                Decimal,
                Field(
                    ge=0,
                    max_digits=column.type.precision,
                    decimal_places=column.type.scale,
                    allow_inf_nan=False,
                ),
            ]
        )
    if column.type.python_type is int:
        if name == "fold":
            return TypeAdapter(Annotated[int, Field(ge=0, le=1)])
        return TypeAdapter(Annotated[int, Field(gt=0, le=2147483647)])
    if column.type.python_type is bool:
        return TypeAdapter(bool)
    if column.type.python_type is date:
        return TypeAdapter(date)
    if column.type.python_type is datetime:
        return TypeAdapter(AwareDatetime)
    if column.type.python_type is time:
        return TypeAdapter(time)
    return TypeAdapter(UUID)


def normalized_values(
    model: type[VersionedRecord], payload: dict[str, Any], *, create: bool
) -> dict[str, Any]:
    columns = table_for(model).c
    normalized: dict[str, Any] = {}
    for key, raw in payload.items():
        if key in SYSTEM_FIELDS or key not in columns:
            raise InputError(422, "unknown_field", key)
        if raw is None and columns[key].nullable:
            normalized[key] = None
            continue
        try:
            if isinstance(raw, bool) and columns[key].type.python_type is not bool:
                raise ValueError("boolean input is unsupported")
            value = field_adapter(model, key).validate_python(raw)
            if isinstance(value, time) and value.tzinfo is not None:
                raise ValueError("calendar clock times must be local")
            normalized[key] = value
        except (ValidationError, ValueError):
            raise InputError(422, "invalid_field", key) from None
    if create:
        for column in columns:
            if (
                column.key not in SYSTEM_FIELDS
                and not column.nullable
                and column.server_default is None
                and column.key not in normalized
            ):
                raise InputError(422, "required_field", column.key)
    return normalized
