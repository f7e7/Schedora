from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Fact:
    code: str
    subject_id: str
    value: str


@dataclass(frozen=True)
class Derivation:
    fact: Fact
    evidence: tuple[Fact, ...]


class Rule(Protocol):
    """A monotone rule whose conclusions remain valid as facts accumulate."""

    rule_id: str
    version: str

    def evaluate(self, facts: frozenset[Fact]) -> Iterable[Derivation]: ...


@dataclass(frozen=True)
class InferenceStep:
    rule_id: str
    rule_version: str
    derivation: Derivation


@dataclass(frozen=True)
class InferenceResult:
    facts: frozenset[Fact]
    steps: tuple[InferenceStep, ...]


def infer(seed: Iterable[Fact], rules: Iterable[Rule], *, max_passes: int = 20) -> InferenceResult:
    """Derive facts until convergence, recording the first derivation of each fact."""
    ordered = sorted(rules, key=lambda rule: rule.rule_id)
    if len({rule.rule_id for rule in ordered}) != len(ordered):
        raise ValueError("duplicate inference rule ID")
    facts = set(seed)
    trace: list[InferenceStep] = []
    for _ in range(max_passes):
        initial_count = len(facts)
        for rule in ordered:
            visible = frozenset(facts)
            for derivation in rule.evaluate(visible):
                if not visible.issuperset(derivation.evidence):
                    raise ValueError("rule cited evidence outside its inputs")
                if derivation.fact not in facts:
                    facts.add(derivation.fact)
                    trace.append(InferenceStep(rule.rule_id, rule.version, derivation))
        if initial_count == len(facts):
            return InferenceResult(frozenset(facts), tuple(trace))
    raise RuntimeError("inference exceeded its pass limit")
