from datetime import date
from uuid import UUID

from schedora.academics.rules import (
    CurriculumItem,
    PolicyEvidence,
    PolicyInput,
    Record,
    Relationship,
    RuleInput,
    RuleScope,
    evaluate,
)


def ref(key: int, table: str = "courses") -> Record:
    return Record(id=UUID(int=key), revision=1, table=table)


def test_pinned_rule_replay_explains_cycle_and_rejects_expired_policy() -> None:
    first, second = ref(1), ref(2)
    effective = date(2026, 9, 1)
    on = date(2026, 10, 1)
    source = RuleInput(
        scope=RuleScope(
            university_id=UUID(int=9),
            faculty_id=UUID(int=10),
            department_id=UUID(int=11),
            program_id=UUID(int=12),
            semester_id=UUID(int=13),
            cohort_id=UUID(int=14),
        ),
        on=on,
        hierarchy=(ref(12, "academic_programs"),),
        term_dates=(effective, on),
        year_dates=(effective, on),
        entry_dates=(effective, on),
        curriculum_effective_on=effective,
        curriculum=ref(4, "curriculum_versions"),
        courses=(
            CurriculumItem(record=ref(5, "curriculum_courses"), course=first, kind="required"),
            CurriculumItem(record=ref(6, "curriculum_courses"), course=second, kind="required"),
        ),
        relationships=(
            Relationship(
                record=ref(7, "course_relationships"),
                course_id=first.id,
                related_course_id=second.id,
                related_course=second,
                kind="prerequisite",
            ),
            Relationship(
                record=ref(8, "course_relationships"),
                course_id=second.id,
                related_course_id=first.id,
                related_course=first,
                kind="prerequisite",
            ),
        ),
        components=(),
        assignments=(),
        group_configuration=None,
        desired_count=None,
        groups=(),
        policies=(
            PolicyInput(
                category="workload",
                status="resolved",
                selected=PolicyEvidence(
                    id=UUID(int=15),
                    series_id=UUID(int=15),
                    version=1,
                    activation_id=UUID(int=16),
                    starts_on=effective,
                    ends_before=on,
                    source="Synthetic",
                    payload={},
                    priority=1,
                    scope={},
                ),
            ),
            PolicyInput(category="academic_constraints", status="conflict"),
        ),
    )
    findings = evaluate(source)
    assert findings == evaluate(RuleInput.model_validate_json(source.model_dump_json()))
    assert findings == evaluate(
        source.model_copy(update={"relationships": source.relationships[::-1]})
    )
    cycle = next(row for row in findings if row.rule_id == "curriculum.prerequisite_cycle")
    assert cycle.blocking and cycle.result == "contradiction"
    assert len(cycle.records) == 3
    assert {row.result for row in findings if row.rule_id == "policy.effective"} == {
        "conflict",
        "unresolved",
    }
    assert all(row.records and row.explanation_fa and row.rule_version == 1 for row in findings)
