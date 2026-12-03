from datetime import UTC, date, datetime, time
from typing import Literal
from zoneinfo import ZoneInfo


def academic_time_to_utc(
    academic_date: date, local_time: time, zone: ZoneInfo, *, fold: Literal[0, 1] | None = None
) -> datetime:
    if local_time.tzinfo is not None:
        raise ValueError("academic local time must not carry a time zone")
    local = datetime.combine(academic_date, local_time)
    valid = {}
    for candidate_fold in (0, 1):
        instant = local.replace(tzinfo=zone, fold=candidate_fold).astimezone(UTC)
        if instant.astimezone(zone).replace(tzinfo=None) == local:
            valid[candidate_fold] = instant
    candidates = set(valid.values())
    if not candidates:
        raise ValueError("academic local time does not exist")
    if len(candidates) == 1:
        return next(iter(candidates))
    if fold is None:
        raise ValueError("ambiguous academic local time requires an explicit fold")
    return valid[fold]
