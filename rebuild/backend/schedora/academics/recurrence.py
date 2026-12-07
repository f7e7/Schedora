from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

DAY = timedelta(days=1)
OPEN_OVERRIDES = frozenset({"instruction", "makeup"})
CLOSED_OVERRIDES = frozenset({"holiday", "closure"})


@dataclass(frozen=True)
class Week:
    id: UUID
    starts_on: date
    ends_on: date
    parity: str
    is_teaching: bool = True


@dataclass(frozen=True)
class SessionRule:
    id: UUID
    component_id: UUID
    pattern: str
    weekday: int | None
    specific_date: date | None
    start: time
    minutes: int
    fold: int | None = None
    slot_end: time | None = None
    selected_weeks: frozenset[UUID] = frozenset()


@dataclass(frozen=True)
class Override:
    session_id: UUID
    source_date: date
    action: str
    replacement_date: date | None = None
    replacement_start: time | None = None
    replacement_minutes: int | None = None
    fold: int | None = None


@dataclass(frozen=True)
class Problem:
    code: str
    session_id: UUID | None = None
    source_date: date | None = None
    related_id: UUID | None = None


@dataclass(frozen=True)
class Occurrence:
    session_id: UUID
    component_id: UUID
    source_date: date
    academic_date: date
    starts_at: datetime
    ends_at: datetime
    week_id: UUID | None


@dataclass
class Expansion:
    occurrences: list[Occurrence] = field(default_factory=list)
    omitted: list[Problem] = field(default_factory=list)
    problems: list[Problem] = field(default_factory=list)


@dataclass(frozen=True)
class CalendarRules:
    starts_on: date
    ends_on: date
    zone: ZoneInfo
    working_days: frozenset[int]
    weeks: tuple[Week, ...]
    days: dict[date, str]


class InvalidWallTime(ValueError):
    pass


def wall_to_utc(day: date, clock: time, zone: ZoneInfo, fold: int | None = None) -> datetime:
    if clock.tzinfo is not None:
        raise InvalidWallTime("wall_time_must_be_local")
    wall = datetime.combine(day, clock)
    candidates: dict[int, datetime] = {}
    for candidate in (0, 1):
        instant = wall.replace(tzinfo=zone, fold=candidate).astimezone(UTC)
        if instant.astimezone(zone).replace(tzinfo=None) == wall:
            candidates[candidate] = instant
    if not candidates:
        raise InvalidWallTime("nonexistent_local_time")
    if len(set(candidates.values())) == 1:
        return next(iter(candidates.values()))
    if fold is None:
        raise InvalidWallTime("ambiguous_local_time")
    return candidates[fold]


def _week_index(calendar: CalendarRules, result: Expansion) -> dict[date, Week]:
    index: dict[date, Week] = {}
    for week in sorted(calendar.weeks, key=lambda item: (item.starts_on, item.id)):
        if (
            not calendar.starts_on <= week.starts_on <= week.ends_on <= calendar.ends_on
            or (week.ends_on - week.starts_on).days > 6
        ):
            result.problems.append(Problem("invalid_teaching_week", related_id=week.id))
            continue
        for offset in range((week.ends_on - week.starts_on).days + 1):
            day = week.starts_on + offset * DAY
            if day in index:
                result.problems.append(
                    Problem("overlapping_teaching_weeks", source_date=day, related_id=week.id)
                )
            index[day] = week
    for day, kind in sorted(calendar.days.items()):
        if kind != "derived" and not calendar.starts_on <= day <= calendar.ends_on:
            result.problems.append(Problem("calendar_exception_outside_term", source_date=day))
    return index


def _closed_reason(calendar: CalendarRules, index: dict[date, Week], day: date) -> str | None:
    if not calendar.starts_on <= day <= calendar.ends_on:
        return "occurrence_outside_term"
    kind = calendar.days.get(day)
    if kind in CLOSED_OVERRIDES:
        return kind
    if kind in OPEN_OVERRIDES:
        return None
    week = index.get(day)
    if week is None or not week.is_teaching:
        return "nonteaching_date"
    return None if day.isoweekday() in calendar.working_days else "nonworking_day"


def _nominal_dates(rule: SessionRule, index: dict[date, Week], result: Expansion) -> list[date]:
    if rule.pattern == "once":
        if rule.specific_date is None or rule.selected_weeks:
            result.problems.append(Problem("invalid_one_time_rule", rule.id))
            return []
        return [rule.specific_date]
    if rule.pattern not in {"weekly", "odd", "even", "custom"} or rule.weekday not in range(1, 8):
        result.problems.append(Problem("invalid_recurrence_rule", rule.id))
        return []
    if not any(week.is_teaching for week in index.values()):
        result.problems.append(Problem("missing_teaching_weeks", rule.id))
        return []
    if rule.pattern == "custom":
        applicable_weeks = {
            week.id
            for day, week in index.items()
            if week.is_teaching and day.isoweekday() == rule.weekday
        }
        if not rule.selected_weeks or not rule.selected_weeks <= applicable_weeks:
            result.problems.append(Problem("invalid_custom_weeks", rule.id))
            return []
    elif rule.selected_weeks:
        result.problems.append(Problem("unexpected_custom_weeks", rule.id))
        return []
    return [
        day
        for day, week in sorted(index.items())
        if week.is_teaching
        and day.isoweekday() == rule.weekday
        and (rule.pattern not in {"odd", "even"} or rule.pattern == week.parity)
        and (rule.pattern != "custom" or week.id in rule.selected_weeks)
    ]


def _expand_date(
    calendar: CalendarRules,
    index: dict[date, Week],
    rule: SessionRule,
    source: date,
    exception: Override | None,
    result: Expansion,
) -> None:
    if not calendar.starts_on <= source <= calendar.ends_on:
        result.problems.append(Problem("occurrence_outside_term", rule.id, source))
        return
    if exception is not None and exception.action == "cancel":
        result.omitted.append(Problem("cancelled", rule.id, source))
        return
    target, clock, duration, fold, slot_end = (
        source,
        rule.start,
        rule.minutes,
        rule.fold,
        rule.slot_end,
    )
    if exception is not None:
        if exception.replacement_date is None or exception.replacement_start is None:
            result.problems.append(Problem("invalid_reschedule", rule.id, source))
            return
        target, clock = exception.replacement_date, exception.replacement_start
        duration = exception.replacement_minutes or duration
        fold, slot_end = (
            exception.fold,
            None,
        )  # The explicit replacement is not bound to the old slot.
    closed = _closed_reason(calendar, index, target)
    if closed is not None:
        issues = result.problems if exception or rule.pattern == "once" else result.omitted
        issues.append(Problem(closed, rule.id, source))
        return
    if duration <= 0:
        result.problems.append(Problem("invalid_session_duration", rule.id, source))
        return
    try:
        start = wall_to_utc(target, clock, calendar.zone, fold)
        end = start + timedelta(minutes=duration)
        if slot_end is not None and end > wall_to_utc(target, slot_end, calendar.zone, fold):
            result.problems.append(Problem("session_exceeds_slot", rule.id, source))
            return
        last_day = (end - timedelta(microseconds=1)).astimezone(calendar.zone).date()
    except InvalidWallTime as error:
        result.problems.append(Problem(str(error), rule.id, source))
        return
    except OverflowError:
        result.problems.append(Problem("invalid_session_duration", rule.id, source))
        return
    if last_day > calendar.ends_on:
        result.problems.append(Problem("occurrence_outside_term", rule.id, source))
        return
    for offset in range(1, (last_day - target).days + 1):
        if _closed_reason(calendar, index, target + offset * DAY) is not None:
            result.problems.append(Problem("session_crosses_closed_date", rule.id, source))
            return
    week = index.get(target)
    result.occurrences.append(
        Occurrence(
            rule.id, rule.component_id, source, target, start, end, week.id if week else None
        )
    )


def expand(
    calendar: CalendarRules, rules: list[SessionRule], overrides: list[Override]
) -> Expansion:
    result = Expansion()
    index = _week_index(calendar, result)
    exceptions = {(item.session_id, item.source_date): item for item in overrides}
    for rule in sorted(rules, key=lambda item: item.id):
        for source in _nominal_dates(rule, index, result):
            exception = exceptions.pop((rule.id, source), None)
            _expand_date(calendar, index, rule, source, exception, result)
    for session, source in sorted(exceptions):
        result.problems.append(Problem("exception_without_occurrence", session, source))
    result.occurrences.sort(key=lambda item: (item.starts_at, item.session_id, item.source_date))
    return result
