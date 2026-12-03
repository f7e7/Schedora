from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest

from schedora.domains.academic.rules import AcademicError, DateRange, covers_dates
from schedora.domains.workload.shares import InstructorShare, validate_team


def test_qualification_checks_each_dated_occurrence_inclusively() -> None:
    ranges = [
        DateRange(date(2026, 9, 1), date(2026, 9, 8)),
        DateRange(date(2026, 9, 10), None),
    ]
    assert covers_dates(ranges, [date(2026, 9, 8), date(2026, 9, 10)])
    assert not covers_dates(ranges, [date(2026, 9, 8), date(2026, 9, 9)])


def test_co_teaching_uses_exact_shares_and_rejects_duplicate_members() -> None:
    lead = uuid4()
    co_teacher = uuid4()
    validate_team(
        [
            InstructorShare(lead, "lead", Decimal("0.300000")),
            InstructorShare(co_teacher, "co_teacher", Decimal("0.700000")),
        ]
    )
    with pytest.raises(AcademicError, match="unique"):
        validate_team(
            [
                InstructorShare(lead, "lead", Decimal("0.5")),
                InstructorShare(lead, "co_teacher", Decimal("0.5")),
            ]
        )
    with pytest.raises(AcademicError, match="total one"):
        validate_team([InstructorShare(lead, "lead", Decimal("0.1"))])
    with pytest.raises(AcademicError, match="fractional"):
        validate_team([InstructorShare(lead, "lead", Decimal("0.0000001"))])
