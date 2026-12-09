from collections import defaultdict
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from pydantic import JsonValue

from schedora.academics.schedule_contract import ComponentInput, Obligation, Placement, Snapshot
from schedora.identity.policy import Scope

Kind = Literal[
    "student",
    "instructor",
    "group",
    "course",
    "section",
    "department",
    "faculty",
    "program",
    "room",
    "resource",
    "workload",
    "coverage",
    "quality",
    "history",
    "evidence",
]
ScheduleKind = frozenset(
    {
        "student",
        "instructor",
        "group",
        "course",
        "section",
        "department",
        "faculty",
        "program",
        "room",
        "resource",
    }
)
PERSONAL = frozenset({"student", "instructor"})
TARGETS = ScheduleKind - PERSONAL


@dataclass(frozen=True)
class Visit:
    placement: Placement
    obligation: Obligation
    component: ComponentInput
    scope: Scope
    section_id: UUID
    course: str
    section: str
    room: str
    room_capacity: int
    timezone: str
    group_ids: frozenset[UUID]
    program_ids: frozenset[UUID]

    def matches(self, kind: Kind, target: UUID | None) -> bool:
        if target is None:
            return True
        if kind == "group":
            return target in self.group_ids
        if kind == "program":
            return target in self.program_ids
        if kind == "resource":
            return any(row.id == target for row in self.component.resources)
        return target == {
            "course": self.component.course_id,
            "section": self.section_id,
            "department": self.scope.department_id,
            "faculty": self.scope.faculty_id,
            "room": self.placement.space_id,
        }.get(kind)

    def row(self) -> dict[str, JsonValue]:
        return {
            **self.placement.model_dump(mode="json"),
            "course_id": str(self.component.course_id),
            "course": self.course,
            "section_id": str(self.section_id),
            "section": self.section,
            "room": self.room,
            "academic_date": self.obligation.academic_date.isoformat(),
            "campus_timezone": self.timezone,
            "component_kind": self.component.kind,
            "minutes": int(
                (self.placement.ends_at - self.placement.starts_at).total_seconds() // 60
            ),
        }


class Facts:
    def __init__(self, snapshot: Snapshot) -> None:
        self.records = {
            table: {UUID(str(row["id"])): row for row in items if "id" in row}
            for table, items in snapshot.records.items()
        }
        self.groups: dict[UUID, set[UUID]] = defaultdict(set)
        for row in snapshot.records.get("group_memberships", []):
            self.groups[UUID(str(row["student_id"]))].add(UUID(str(row["student_group_id"])))
        self.subgroups = self.records.get("student_subgroups", {})
        self.student_programs = {}
        for student, row in self.records.get("students", {}).items():
            cohort = self.get("admission_cohorts", row["admission_cohort_id"])
            if cohort:
                self.student_programs[student] = UUID(str(cohort["program_id"]))
        self.components = {row.id: row for row in snapshot.components}
        self.obligations = {row.id: row for row in snapshot.obligations}
        self.capacities = {row.id: row.capacity for row in snapshot.spaces}
        self.resource_labels = {
            row.id: str(self.get("shared_resources", row.id).get("code", row.id))
            for row in snapshot.resources
        }
        self.resource_capacities = {row.id: row.capacity for row in snapshot.resources}

    def get(self, table: str, key: JsonValue | UUID) -> dict[str, JsonValue]:
        return self.records.get(table, {}).get(UUID(str(key)), {}) if key else {}

    def academic_scope(self, table: str, key: UUID) -> Scope | None:
        row = self.get(table, key)
        if not row:
            return None
        if table == "student_groups":
            row = self.get("academic_programs", row["program_id"])
        if not row.get("department_id"):
            return None
        department_id = UUID(str(row["department_id"]))
        department = self.get("departments", department_id)
        return Scope(faculty_id=UUID(str(department["faculty_id"])), department_id=department_id)

    def visit(self, placement: Placement) -> Visit:
        obligation = self.obligations[placement.occurrence_id]
        component = self.components[obligation.component_id]
        item = self.get("session_components", component.id)
        section_id = UUID(str(item["section_id"]))
        section = self.get("sections", section_id)
        offering = self.get("offerings", section["offering_id"])
        dept = UUID(str(offering["department_id"]))
        faculty = UUID(str(self.get("departments", dept)["faculty_id"]))
        groups = (
            {group for student in component.students for group in self.groups[student]}
            if not component.populations
            else {
                UUID(str(self.subgroups[token]["student_group_id"]))
                if token in self.subgroups
                else token
                for token in component.populations
            }
        )
        programs = {
            self.student_programs[student]
            for student in component.students
            if student in self.student_programs
        } | {UUID(str(self.get("student_groups", group)["program_id"])) for group in groups}
        return Visit(
            placement,
            obligation,
            component,
            Scope(component.campus_id, faculty, dept),
            section_id,
            str(self.get("courses", component.course_id).get("title", component.course_id)),
            str(section.get("code", section_id)),
            str(self.get("teaching_spaces", placement.space_id).get("code", placement.space_id)),
            self.capacities[placement.space_id],
            str(self.get("academic_calendars", obligation.calendar_id).get("timezone", "UTC")),
            frozenset(groups),
            frozenset(programs),
        )
