from test_schedule_validator import baseline, uid

from schedora.academics.governance_contract import assemble
from schedora.academics.schedule_contract import Candidate
from schedora.academics.schedule_validator import validate


def test_mix_of_valid_alternatives_can_have_cross_department_collisions() -> None:
    snapshot, candidate = baseline()
    first, second = candidate.placements
    a, b = uid(201), uid(202)
    owners = {first.occurrence_id: a, second.occurrence_id: b}
    other = [
        first.model_copy(update={"starts_at": second.starts_at, "ends_at": second.ends_at}),
        second.model_copy(update={"starts_at": first.starts_at, "ends_at": first.ends_at}),
    ]
    assert validate(snapshot, candidate).valid
    assert validate(snapshot, Candidate(placements=other)).valid
    mixed = assemble(snapshot, owners, {a: candidate.placements, b: other})
    assert not mixed.eligible
    assert not mixed.coverage.missing_occurrences
    assert not mixed.coverage.duplicate_occurrences
    assert {
        "instructor_collision",
        "group_collision",
        "student_collision",
        "room_collision",
        "resource_capacity",
    } <= {row.code for row in mixed.validation.hard_violations}


def test_missing_and_duplicate_obligations_block_a_composite() -> None:
    snapshot, candidate = baseline()
    one, two = candidate.placements
    a, b = uid(201), uid(202)
    result = assemble(snapshot, {one.occurrence_id: a, two.occurrence_id: b}, {a: [one, one]})
    assert result.coverage.missing_departments == [b]
    assert result.coverage.missing_occurrences == [two.occurrence_id]
    assert result.coverage.duplicate_occurrences == [one.occurrence_id]
    assert not result.eligible
