from dataclasses import dataclass
from datetime import date


class AcademicError(ValueError):
    """The academic command cannot be applied to the scoped records."""


class AcademicConflict(AcademicError):
    """The command conflicts with a more recent or existing revision."""


@dataclass(frozen=True)
class DateRange:
    starts_on: date
    ends_on: date | None

    def __post_init__(self) -> None:
        if self.ends_on is not None and self.starts_on > self.ends_on:
            raise AcademicError("start date must be on or before end date")

    def contains(self, day: date) -> bool:
        return self.starts_on <= day and (self.ends_on is None or day <= self.ends_on)


def covers_dates(qualifications: list[DateRange], dates: list[date]) -> bool:
    return all(any(interval.contains(day) for interval in qualifications) for day in dates)
