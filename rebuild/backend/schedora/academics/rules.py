from datetime import date
from graphlib import CycleError, TopologicalSorter
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, JsonValue


class Record(BaseModel):
    model_config = ConfigDict(frozen=True)
    table: str
    id: UUID
    revision: int


class RuleScope(BaseModel):
    university_id: UUID
    faculty_id: UUID
    department_id: UUID
    program_id: UUID
    semester_id: UUID
    cohort_id: UUID


class CurriculumItem(BaseModel):
    record: Record
    course: Record | None
    kind: str


class Relationship(BaseModel):
    record: Record
    course_id: UUID
    related_course_id: UUID
    related_course: Record | None
    kind: Literal["prerequisite", "corequisite", "equivalency"]


class Component(BaseModel):
    record: Record
    offering: Record
    course: Record
    campus: Record
    kind: str
    required_minutes: int


class Qualification(BaseModel):
    record: Record
    starts_on: date
    ends_on: date | None

    def covers(self, on: date) -> bool:
        return self.starts_on <= on and (self.ends_on is None or on <= self.ends_on)


class Assignment(BaseModel):
    record: Record
    professor_id: UUID
    component: Record
    employment: Qualification | None
    qualifications: tuple[Qualification, ...]


class PolicyEvidence(BaseModel):
    id: UUID
    series_id: UUID
    version: int
    activation_id: UUID
    starts_on: date
    ends_before: date
    source: str
    payload: dict[str, JsonValue]
    priority: int
    scope: dict[str, UUID | None]


class PolicyInput(BaseModel):
    category: str
    status: Literal["resolved", "unresolved", "conflict"]
    selected: PolicyEvidence | None = None
    conflicts: tuple[PolicyEvidence, ...] = ()
    required: bool = True


class RuleInput(BaseModel):
    scope: RuleScope
    on: date
    hierarchy: tuple[Record, ...]
    term_dates: tuple[date, date]
    year_dates: tuple[date, date]
    entry_dates: tuple[date, date]
    curriculum_effective_on: date
    curriculum: Record
    courses: tuple[CurriculumItem, ...]
    relationships: tuple[Relationship, ...]
    components: tuple[Component, ...]
    assignments: tuple[Assignment, ...]
    group_configuration: Record | None
    desired_count: int | None
    groups: tuple[Record, ...]
    policies: tuple[PolicyInput, ...]


class Finding(BaseModel):
    rule_id: str
    rule_version: Literal[1] = 1
    effective_on: date
    scope: RuleScope
    records: tuple[Record, ...]
    policy: PolicyEvidence | None = None
    evidence: dict[str, JsonValue]
    result: str
    severity: Literal["info", "warning", "error"]
    blocking: bool
    explanation_fa: str


def evaluate(inputs: RuleInput) -> list[Finding]:
    findings: list[Finding] = []

    def emit(
        rule: str,
        result: str,
        message: str,
        records: tuple[Record, ...],
        evidence: dict[str, JsonValue],
        severity: Literal["info", "warning", "error"] = "info",
        policy: PolicyEvidence | None = None,
    ) -> None:
        findings.append(
            Finding(
                rule_id=rule,
                effective_on=inputs.on,
                scope=inputs.scope,
                records=records,
                policy=policy,
                evidence=evidence,
                result=result,
                severity=severity,
                blocking=severity == "error",
                explanation_fa=message,
            )
        )

    year_start, year_end = inputs.year_dates
    term_start, term_end = inputs.term_dates
    valid = year_start <= term_start <= inputs.on <= term_end <= year_end
    emit(
        "term.hierarchy",
        "valid" if valid else "invalid",
        "سلسله‌مراتب آموزشی معتبر است و تاریخ در نیم‌سال قرار دارد."
        if valid
        else "تاریخ ارزیابی خارج از نیم‌سال است یا نیم‌سال در سال تحصیلی قرار ندارد.",
        inputs.hierarchy,
        {
            "term_start": str(term_start),
            "term_end": str(term_end),
            "year_start": str(year_start),
            "year_end": str(year_end),
        },
        "info" if valid else "error",
    )

    entry_start, entry_end = inputs.entry_dates
    applicable = (
        valid
        and inputs.curriculum_effective_on <= min(entry_end, inputs.on)
        and entry_start <= inputs.on
    )
    emit(
        "curriculum.applicability",
        "applicable" if applicable else "inapplicable",
        "نسخهٔ تثبیت‌شدهٔ برنامهٔ درسی برای این ورودی در این تاریخ قابل اعمال است."
        if applicable
        else "تاریخ نیم‌سال، سال ورود یا تاریخ اثر نسخه اجازهٔ اعمال برنامهٔ درسی را نمی‌دهد.",
        (*inputs.hierarchy, inputs.curriculum),
        {
            "curriculum_effective_on": str(inputs.curriculum_effective_on),
            "entry_start": str(entry_start),
            "entry_end": str(entry_end),
        },
        "info" if applicable else "error",
    )
    courses = {item.course.id for item in inputs.courses if item.course is not None}
    for item in sorted(inputs.courses, key=lambda source: source.record.id):
        emit(
            "course.curriculum",
            item.kind if item.course else "missing_course",
            "درس در نسخهٔ برنامهٔ درسی ثبت شده است."
            if item.course
            else "درس ثبت‌شده در برنامهٔ درسی در فهرست فعال در دسترس نیست.",
            (inputs.curriculum, item.record, item.course)
            if item.course
            else (inputs.curriculum, item.record),
            {"requirement_kind": item.kind},
            "info" if item.course else "error",
        )
    graph: dict[UUID, set[UUID]] = {}
    labels = {"prerequisite": "پیش‌نیاز", "corequisite": "هم‌نیاز", "equivalency": "معادل"}
    for edge in sorted(inputs.relationships, key=lambda item: item.record.id):
        consistent = (
            edge.course_id in courses
            and edge.related_course is not None
            and edge.course_id != edge.related_course_id
        )
        active = applicable and consistent
        if active and edge.kind == "prerequisite":
            graph.setdefault(edge.course_id, set()).add(edge.related_course_id)
        emit(
            "curriculum.relationship",
            "applicable" if active else "inapplicable" if consistent else "invalid",
            f"رابطهٔ {labels[edge.kind]} در نسخهٔ تثبیت‌شده قابل اعمال است."
            if active
            else f"رابطهٔ {labels[edge.kind]} برای این ورودی قابل اعمال نیست.",
            (inputs.curriculum, edge.record, edge.related_course)
            if edge.related_course
            else (inputs.curriculum, edge.record),
            {
                "kind": edge.kind,
                "course_id": str(edge.course_id),
                "related_course_id": str(edge.related_course_id),
            },
            "info" if consistent else "error",
        )
    try:
        tuple(TopologicalSorter({key: sorted(graph[key]) for key in sorted(graph)}).static_order())
    except CycleError as error:
        cycle = error.args[1]
        affected = set(cycle)
        emit(
            "curriculum.prerequisite_cycle",
            "contradiction",
            "پیش‌نیازهای این نسخه چرخه دارند.",
            (
                inputs.curriculum,
                *(
                    edge.record
                    for edge in sorted(inputs.relationships, key=lambda item: item.record.id)
                    if edge.kind == "prerequisite"
                    and edge.course_id in affected
                    and edge.related_course_id in affected
                ),
            ),
            {"cycle": [str(item) for item in cycle]},
            "error",
        )

    for component in sorted(inputs.components, key=lambda source: source.record.id):
        emit(
            "course.component",
            "required_contact_time",
            "نوع جلسه و دقایق تماس آموزشی ثبت شده است.",
            (component.course, component.offering, component.record, component.campus),
            {"component_kind": component.kind, "required_minutes": component.required_minutes},
        )

    for assignment in sorted(inputs.assignments, key=lambda item: item.record.id):
        matching = tuple(
            q.record
            for q in sorted(assignment.qualifications, key=lambda item: item.record.id)
            if q.covers(inputs.on)
        )
        employment_valid = assignment.employment is not None and assignment.employment.covers(
            inputs.on
        )
        qualified = employment_valid and bool(matching)
        emit(
            "instructor.qualification",
            "qualified" if qualified else "unqualified",
            "انتصاب و صلاحیت مدرس در این تاریخ معتبر است."
            if qualified
            else "انتصاب یا صلاحیت مدرس در این تاریخ معتبر نیست.",
            (
                assignment.record,
                assignment.component,
                *((assignment.employment.record,) if assignment.employment else ()),
                *(
                    q.record
                    for q in sorted(assignment.qualifications, key=lambda item: item.record.id)
                ),
            ),
            {
                "professor_id": str(assignment.professor_id),
                "employment_valid": employment_valid,
                "matching_qualification_ids": [str(row.id) for row in matching],
            },
            "info" if qualified else "error",
        )

    actual = len(inputs.groups)
    group_status = (
        "unconfigured"
        if inputs.desired_count is None
        else ("matched" if inputs.desired_count == actual else "different")
    )
    emit(
        "groups.count",
        group_status,
        {
            "unconfigured": "تعداد گروه‌های موردنظر ثبت نشده است.",
            "matched": "تعداد گروه‌های فعال با تعداد ثبت‌شده برابر است.",
            "different": "تعداد گروه‌های فعال با تعداد ثبت‌شده تفاوت دارد.",
        }[group_status],
        (
            *(row for row in inputs.hierarchy if row.id == inputs.scope.program_id),
            *((inputs.group_configuration,) if inputs.group_configuration else ()),
            *sorted(inputs.groups, key=lambda item: item.id),
        ),
        {"desired_count": inputs.desired_count, "actual_count": actual},
        "info" if group_status == "matched" else "warning",
    )

    for policy in sorted(inputs.policies, key=lambda item: item.category):
        selected = policy.selected
        resolved = (
            policy.status == "resolved"
            and selected is not None
            and selected.starts_on <= inputs.on < selected.ends_before
        )
        status = (
            "resolved" if resolved else "conflict" if policy.status == "conflict" else "unresolved"
        )
        emit(
            "policy.effective",
            status,
            {
                "resolved": "نسخهٔ تصویب‌شده و مؤثر سیاست شناسایی شد.",
                "conflict": "سیاست‌های مؤثر هم‌رتبه با یکدیگر تعارض دارند.",
                "unresolved": "سیاست تصویب‌شده و مؤثر برای این دامنه یافت نشد.",
            }[status],
            inputs.hierarchy,
            {
                "category": policy.category,
                "conflicts": [
                    {
                        "id": str(item.id),
                        "version": item.version,
                        "activation_id": str(item.activation_id),
                        "priority": item.priority,
                    }
                    for item in policy.conflicts
                ],
            },
            "info"
            if resolved
            else "error"
            if status == "conflict" or policy.required
            else "warning",
            selected if resolved else None,
        )

    return findings
