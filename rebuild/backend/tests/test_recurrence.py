from datetime import UTC, date, datetime, time
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from schedora.academics.calendar_service import Interval, overlaps
from schedora.academics.recurrence import (
    CalendarRules,
    InvalidWallTime,
    Occurrence,
    Override,
    SessionRule,
    Week,
    expand,
    wall_to_utc,
)


def september(day: int) -> date:
    return date(2026, 9, day)


def test_full_term_expansion_uses_configured_week_parity_overrides_and_makeup() -> None:
    first, second, third = uuid4(), uuid4(), uuid4()
    calendar = CalendarRules(
        september(7),
        september(27),
        ZoneInfo("Asia/Tehran"),
        frozenset({1, 2}),
        (
            Week(first, september(7), september(13), "even"),
            Week(second, september(14), september(20), "odd"),
            Week(third, september(21), september(27), "even"),
        ),
        {september(14): "holiday", september(21): "closure", september(19): "makeup"},
    )
    weekly = SessionRule(uuid4(), uuid4(), "weekly", 1, None, time(10, 30), 90)
    odd = SessionRule(uuid4(), uuid4(), "odd", 2, None, time(11), 45)
    even = SessionRule(uuid4(), uuid4(), "even", 2, None, time(11), 45)
    custom = SessionRule(
        uuid4(), uuid4(), "custom", 2, None, time(12), 60, selected_weeks=frozenset({first, third})
    )
    once = SessionRule(uuid4(), uuid4(), "once", None, september(19), time(14), 90)
    plan = expand(
        calendar,
        [weekly, odd, even, custom, once],
        [
            Override(weekly.id, september(14), "reschedule", september(19), time(10), 50),
            Override(custom.id, september(22), "cancel"),
        ],
    )
    assert plan.problems == []
    assert [
        (row.source_date, row.academic_date)
        for row in plan.occurrences
        if row.session_id == weekly.id
    ] == [
        (september(7), september(7)),
        (september(14), september(19)),
    ]
    assert [row.academic_date for row in plan.occurrences if row.session_id == odd.id] == [
        september(15)
    ]
    assert [row.academic_date for row in plan.occurrences if row.session_id == even.id] == [
        september(8),
        september(22),
    ]
    assert [row.academic_date for row in plan.occurrences if row.session_id == custom.id] == [
        september(8)
    ]
    assert [row.academic_date for row in plan.occurrences if row.session_id == once.id] == [
        september(19)
    ]
    assert {issue.code for issue in plan.omitted} == {"closure", "cancelled"}
    assert plan.occurrences[0].starts_at == datetime(2026, 9, 7, 7, tzinfo=UTC)
    moved = next(
        row
        for row in plan.occurrences
        if row.session_id == weekly.id and row.source_date == september(14)
    )
    assert (moved.ends_at - moved.starts_at).total_seconds() == 50 * 60


def test_nonworking_dates_term_boundaries_and_slot_duration() -> None:
    start, end = september(7), september(13)
    calendar = CalendarRules(
        start,
        end,
        ZoneInfo("UTC"),
        frozenset({1, 7}),
        (Week(uuid4(), start, end, "odd"),),
        {start: "holiday"},
    )
    closed = SessionRule(uuid4(), uuid4(), "weekly", 1, None, time(9), 60)
    outside = SessionRule(uuid4(), uuid4(), "once", None, september(14), time(9), 60)
    overflow = SessionRule(uuid4(), uuid4(), "once", None, end, time(23), 90)
    slot = SessionRule(uuid4(), uuid4(), "once", None, end, time(9), 90, slot_end=time(10))
    fits = SessionRule(uuid4(), uuid4(), "once", None, end, time(23), 60)
    weekend = SessionRule(uuid4(), uuid4(), "weekly", 6, None, time(10), 60)
    plan = expand(calendar, [closed, outside, overflow, slot, fits, weekend], [])
    assert {item.code for item in plan.omitted} == {"holiday", "nonworking_day"}
    assert [item.session_id for item in plan.occurrences] == [fits.id]
    assert {(item.session_id, item.code) for item in plan.problems} == {
        (outside.id, "occurrence_outside_term"),
        (overflow.id, "occurrence_outside_term"),
        (slot.id, "session_exceeds_slot"),
    }


def test_timezone_rejects_gap_and_requires_fold_for_ambiguous_time() -> None:
    zone = ZoneInfo("America/New_York")
    with pytest.raises(InvalidWallTime, match="nonexistent_local_time"):
        wall_to_utc(date(2026, 3, 8), time(2, 30), zone)
    with pytest.raises(InvalidWallTime, match="ambiguous_local_time"):
        wall_to_utc(date(2026, 11, 1), time(1, 30), zone)
    assert wall_to_utc(date(2026, 11, 1), time(1, 30), zone, 0) == datetime(
        2026, 11, 1, 5, 30, tzinfo=UTC
    )
    assert wall_to_utc(date(2026, 11, 1), time(1, 30), zone, 1) == datetime(
        2026, 11, 1, 6, 30, tzinfo=UTC
    )


def test_overlaps_across_campuses_use_utc_and_shared_professor() -> None:
    professor, a, b = uuid4(), uuid4(), uuid4()
    first = Occurrence(
        uuid4(),
        a,
        september(7),
        september(7),
        datetime(2026, 9, 7, 7, tzinfo=UTC),
        datetime(2026, 9, 7, 8, tzinfo=UTC),
        None,
    )
    cross = Interval(
        uuid4(), b, datetime(2026, 9, 7, 7, 59, tzinfo=UTC), datetime(2026, 9, 7, 9, tzinfo=UTC)
    )
    adjacent = Interval(uuid4(), a, first.ends_at, datetime(2026, 9, 7, 9, tzinfo=UTC))
    problems = overlaps([first], [cross, adjacent], {a: {professor}, b: {professor}})
    assert [(problem.code, problem.related_id) for problem in problems] == [
        ("overlapping_professor", cross.id)
    ]
