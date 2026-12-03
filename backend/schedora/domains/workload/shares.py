from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal
from uuid import UUID

from schedora.domains.academic.rules import AcademicError

TeachingRole = Literal["lead", "co_teacher"]


@dataclass(frozen=True)
class InstructorShare:
    professor_id: UUID
    role: TeachingRole
    share: Decimal


def validate_team(team: Sequence[InstructorShare]) -> None:
    if not team or len({member.professor_id for member in team}) != len(team):
        raise AcademicError("provide a nonempty team with unique professors")
    for member in team:
        if member.role not in {"lead", "co_teacher"}:
            raise AcademicError("invalid teaching role")
        share = member.share
        if (
            not share.is_finite()
            or not 0 < share <= 1
            or share != share.quantize(Decimal("0.000001"))
        ):
            raise AcademicError(
                "teaching share must be positive with at most six fractional digits"
            )
    if sum(member.share for member in team) != Decimal(1):
        raise AcademicError("teaching shares must total one")
