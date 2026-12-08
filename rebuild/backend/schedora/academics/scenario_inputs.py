from datetime import datetime
from uuid import UUID, uuid5

from pydantic import Field

from schedora.academics.schedule_contract import (
    Contract,
    Facility,
    FacilityPeriod,
    InstructorPeriod,
    Placement,
    Snapshot,
)


class AvailabilityChange(Contract):
    instructor_id: UUID
    periods: tuple[InstructorPeriod, ...] = Field(min_length=1, max_length=50)


class FacilityChange(Contract):
    facility_id: UUID
    periods: tuple[FacilityPeriod, ...] = Field(min_length=1, max_length=50)


class InstructorChange(Contract):
    component_id: UUID
    assignment_id: UUID
    replacement_assignment_id: UUID


class CalendarChange(Contract):
    occurrence_id: UUID
    use_approved_window_from: UUID


class RoomChange(Contract):
    occurrence_id: UUID
    space_id: UUID


class ScenarioRequest(Contract):
    label: str = Field(min_length=1, max_length=120, pattern=r"\S")
    prepared_snapshot_id: UUID | None = None
    availability: tuple[AvailabilityChange, ...] = Field(default=(), max_length=100)
    closures: tuple[FacilityChange, ...] = Field(default=(), max_length=100)
    instructors: tuple[InstructorChange, ...] = Field(default=(), max_length=100)
    calendar: tuple[CalendarChange, ...] = Field(default=(), max_length=100)
    rooms: tuple[RoomChange, ...] = Field(default=(), max_length=100)
    exclude_section_ids: tuple[UUID, ...] = Field(default=(), max_length=100)
    retention_hours: int = Field(default=168, strict=True, ge=1, le=720)
    grid_minutes: int = Field(default=15, strict=True, ge=1, le=120)
    time_limit_seconds: float = Field(default=8, gt=0, le=30, allow_inf_nan=False)


class ScenarioInputError(ValueError):
    pass


def apply_proposals(
    base: Snapshot, prepared: Snapshot, command: ScenarioRequest, cutoff: datetime
) -> Snapshot:
    if (base.university_id, base.semester_id) != (
        prepared.university_id,
        prepared.semester_id,
    ) or base.locks != prepared.locks:
        raise ScenarioInputError("scenario_scope_or_locks_changed")
    if len({r.occurrence_id for r in command.rooms}) != len(command.rooms):
        raise ScenarioInputError("duplicate_scenario_room")
    if len({r.occurrence_id for r in command.calendar}) != len(command.calendar):
        raise ScenarioInputError("duplicate_scenario_calendar_change")

    components = {row.id: row for row in prepared.components}
    teachers = {
        instructor.assignment_id: (component, instructor)
        for component in prepared.components
        for instructor in component.instructors
    }
    for change in command.instructors:
        assigned = teachers.get(change.assignment_id)
        replacement = teachers.get(change.replacement_assignment_id)
        component = components.get(change.component_id)
        if (
            assigned is None
            or replacement is None
            or component is None
            or assigned[0].id != component.id
            or (replacement[0].course_id, replacement[0].kind)
            != (component.course_id, component.kind)
            or not any(row.assignment_id == change.assignment_id for row in component.instructors)
            or any(row.id == replacement[1].id for row in component.instructors)
        ):
            raise ScenarioInputError("scenario_instructor_reference")
        teacher = replacement[1].model_copy(
            update={
                "assignment_id": uuid5(component.id, str(replacement[1].assignment_id)),
                "credits": assigned[1].credits,
            }
        )
        components[component.id] = component.model_copy(
            update={
                "instructors": tuple(
                    teacher if row.assignment_id == change.assignment_id else row
                    for row in component.instructors
                ),
            }
        )
    availability = dict(prepared.instructor_windows)
    for availability_change in command.availability:
        if availability_change.instructor_id not in {row.id for _, row in teachers.values()} or any(
            window.starts_at <= cutoff for window in availability_change.periods
        ):
            raise ScenarioInputError("scenario_availability_reference_or_elapsed")
        availability[availability_change.instructor_id] = (
            *availability.get(availability_change.instructor_id, ()),
            *availability_change.periods,
        )

    spaces = {row.id: row for row in prepared.spaces}
    resources = {row.id: row for row in prepared.resources}
    for facility_change in command.closures:
        facilities: dict[UUID, Facility] = (
            spaces if facility_change.facility_id in spaces else resources
        )
        facility = facilities.get(facility_change.facility_id)
        if facility is None or any(
            row.kind != "closed" or row.starts_at <= cutoff for row in facility_change.periods
        ):
            raise ScenarioInputError("scenario_closure_reference_or_elapsed")
        facilities[facility.id] = facility.model_copy(
            update={
                "windows": (*facility.windows, *facility_change.periods),
            }
        )

    original_obligations = {row.id: row for row in prepared.obligations}
    obligations = dict(original_obligations)
    for calendar_change in command.calendar:
        occurrence = original_obligations.get(calendar_change.occurrence_id)
        source = original_obligations.get(calendar_change.use_approved_window_from)
        if (
            occurrence is None
            or source is None
            or occurrence.calendar_id != source.calendar_id
            or occurrence.policy_ids != source.policy_ids
            or occurrence.policy_scopes != source.policy_scopes
            or occurrence.starts_at <= cutoff
            or source.starts_at <= cutoff
        ):
            raise ScenarioInputError("scenario_calendar_reference_or_elapsed")
        ends = source.starts_at + (occurrence.ends_at - occurrence.starts_at)
        if not any(
            window.starts_at <= source.starts_at and ends <= window.ends_at
            for window in source.windows
        ) or (ends > source.starts_before and ends > source.ends_at):
            raise ScenarioInputError("scenario_calendar_window_too_short")
        obligations[occurrence.id] = occurrence.model_copy(
            update={
                "academic_date": source.academic_date,
                "starts_at": source.starts_at,
                "ends_at": ends,
                "starts_before": source.starts_before,
                "windows": source.windows,
                "later_days": source.later_days,
            }
        )

    section_ids = set(command.exclude_section_ids)
    known_sections = {str(row["id"]) for row in prepared.records.get("sections", [])}
    if not {str(key) for key in section_ids} <= known_sections:
        raise ScenarioInputError("scenario_section_reference")
    excluded = {
        str(row["id"])
        for row in prepared.records.get("session_components", [])
        if any(str(key) == row["section_id"] for key in section_ids)
    }
    components = {key: row for key, row in components.items() if str(key) not in excluded}
    kept = tuple(row for row in obligations.values() if row.component_id in components)
    if not kept or any(
        item.occurrence_id not in {row.id for row in kept} or item.space_id not in spaces
        for item in command.rooms
    ):
        raise ScenarioInputError("scenario_empty_or_room_reference")
    return prepared.model_copy(
        update={
            "components": tuple(components.values()),
            "obligations": kept,
            "spaces": tuple(spaces.values()),
            "resources": tuple(resources.values()),
            "instructor_windows": availability,
        }
    )


def protected_placements(
    base: Snapshot, scenario: Snapshot, baseline: list[Placement], cutoff: datetime
) -> dict[UUID, Placement]:
    before = {row.id: row for row in base.obligations}
    after = {row.id: row for row in scenario.obligations}
    previous = {row.id: row for row in base.components}
    proposed = {row.id: row for row in scenario.components}
    protected = {row.occurrence_id: row for row in baseline if row.starts_at <= cutoff}
    if (
        not (protected.keys() | {lock.placement.occurrence_id for lock in base.locks})
        <= after.keys()
    ):
        raise ScenarioInputError("scenario_removed_elapsed_or_locked_occurrence")
    for key in protected:
        original, changed = before[key], after[key]
        if original != changed or previous[original.component_id] != proposed[changed.component_id]:
            raise ScenarioInputError("scenario_changed_elapsed_occurrence")
    for key in before.keys() & after.keys():
        former, latter = before[key], after[key]
        if (
            former.component_id != latter.component_id
            or former.ends_at - former.starts_at != latter.ends_at - latter.starts_at
        ):
            raise ScenarioInputError("scenario_changed_existing_contact_obligation")
    return protected
