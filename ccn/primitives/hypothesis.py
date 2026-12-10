"""M6's fixed typed law grammar and evidence-only proposal cell.

Candidates are immutable specifications. This module intentionally imports no
world generator, benchmark, or answer-label code.
"""
from dataclasses import dataclass, field
from typing import ClassVar

from ccn.engine import CellResult, Packet
from .law import Candidate, LawCheck, ObservedFact
from .signals import SignalKind

FactKey = tuple[int, int]


def _unique_keys(*keys: FactKey) -> tuple[FactKey, ...]:
    return tuple(dict.fromkeys(keys))


def _check(
    law_id: str, assignment: tuple[int, ...], facts: dict[FactKey, int],
    fact_keys: tuple[FactKey, ...], premises: tuple[FactKey, ...],
    left_key: FactKey, right_value: int, right_key: FactKey | None,
) -> LawCheck:
    return LawCheck(
        law_id=law_id,
        assignment=assignment,
        premises=tuple(ObservedFact(key, facts[key]) for key in premises),
        conclusion=(facts[left_key], right_value),
        fact_keys=fact_keys,
        conclusion_sources=(left_key, right_key),
    )


def _premise_determined(check: LawCheck) -> bool:
    left_key, right_key = check.conclusion_sources
    if left_key == right_key:
        return True
    premise_keys = {fact.key for fact in check.premises}
    sources = (left_key, right_key)
    return all(source is None or source in premise_keys for source in sources)


class TypedLawCandidate:
    """Shared operations for frozen M6 law specifications."""

    law_id: str

    def premise_determined(self, *premises: object) -> bool:
        if len(premises) == 1 and isinstance(premises[0], LawCheck):
            return _premise_determined(premises[0])
        if len(premises) == 4:
            k1, k2, k3, k4 = premises
            premise_keys = {k1, k2}
            return k3 == k4 or (k3 in premise_keys and k4 in premise_keys)
        raise TypeError("premise_determined expects a LawCheck or four fact keys")


@dataclass(frozen=True, slots=True)
class AssociativityLaw(TypedLawCandidate):
    law_id: str = "ASSOCIATIVITY"

    def enumerate_checks(self, facts: dict[FactKey, int], domain_size: int) -> tuple[LawCheck, ...]:
        checks = []
        for a in range(domain_size):
            for b in range(domain_size):
                k1 = (a, b)
                if k1 not in facts:
                    continue
                ab = facts[k1]
                for c in range(domain_size):
                    k2 = (b, c)
                    if k2 not in facts:
                        continue
                    bc = facts[k2]
                    kl, kr = (ab, c), (a, bc)
                    keys = _unique_keys(k1, k2, kl, kr)
                    if not all(key in facts for key in keys):
                        continue
                    check = _check(self.law_id, (a, b, c), facts, keys,
                                   (k1, k2), kl, facts[kr], kr)
                    if not self.premise_determined(check):
                        checks.append(check)
        return tuple(checks)


@dataclass(frozen=True, slots=True)
class CommutativityLaw(TypedLawCandidate):
    law_id: str = "COMMUTATIVITY"

    def enumerate_checks(self, facts: dict[FactKey, int], domain_size: int) -> tuple[LawCheck, ...]:
        checks = []
        for a in range(domain_size):
            for b in range(a + 1, domain_size):
                left, right = (a, b), (b, a)
                keys = _unique_keys(left, right)
                if not all(key in facts for key in keys):
                    continue
                check = _check(self.law_id, (a, b), facts, keys, (), left,
                               facts[right], right)
                if not self.premise_determined(check):
                    checks.append(check)
        return tuple(checks)


@dataclass(frozen=True, slots=True)
class IdentityLaw(TypedLawCandidate):
    element: int

    @property
    def law_id(self) -> str:
        return f"IDENTITY:{self.element}"

    def enumerate_checks(self, facts: dict[FactKey, int], domain_size: int) -> tuple[LawCheck, ...]:
        if not 0 <= self.element < domain_size:
            return ()
        checks = []
        for x in range(domain_size):
            for key in _unique_keys((self.element, x), (x, self.element)):
                if key in facts:
                    checks.append(_check(self.law_id, (self.element, x), facts,
                                         (key,), (), key, x, None))
        return tuple(checks)


@dataclass(frozen=True, slots=True)
class IdempotenceLaw(TypedLawCandidate):
    law_id: str = "IDEMPOTENCE"

    def enumerate_checks(self, facts: dict[FactKey, int], domain_size: int) -> tuple[LawCheck, ...]:
        return tuple(
            _check(self.law_id, (x,), facts, ((x, x),), (), (x, x), x, None)
            for x in range(domain_size) if (x, x) in facts
        )


@dataclass(frozen=True, slots=True)
class ProjectionLaw(TypedLawCandidate):
    side: str

    def __post_init__(self) -> None:
        if self.side not in ("left", "right"):
            raise ValueError("projection side must be left or right")

    @property
    def law_id(self) -> str:
        return f"PROJECTION:{self.side.upper()}"

    def enumerate_checks(self, facts: dict[FactKey, int], domain_size: int) -> tuple[LawCheck, ...]:
        checks = []
        for a in range(domain_size):
            for b in range(domain_size):
                key = (a, b)
                if key in facts:
                    expected = a if self.side == "left" else b
                    checks.append(_check(self.law_id, (a, b), facts,
                                         (key,), (), key, expected, None))
        return tuple(checks)


@dataclass(frozen=True, slots=True)
class ConstantLaw(TypedLawCandidate):
    value: int

    @property
    def law_id(self) -> str:
        return f"CONSTANT:{self.value}"

    def enumerate_checks(self, facts: dict[FactKey, int], domain_size: int) -> tuple[LawCheck, ...]:
        if not 0 <= self.value < domain_size:
            return ()
        return tuple(
            _check(self.law_id, (a, b), facts, ((a, b),), (), (a, b),
                   self.value, None)
            for a in range(domain_size) for b in range(domain_size)
            if (a, b) in facts
        )


def enumerate_candidates(domain_size: int = 8) -> tuple[Candidate, ...]:
    if not isinstance(domain_size, int) or isinstance(domain_size, bool) or domain_size < 1:
        raise ValueError("domain_size must be a positive integer")
    if domain_size != 8:
        raise ValueError("M6 v1 grammar is defined for the eight-value domain")
    return (
        AssociativityLaw(), CommutativityLaw(),
        *(IdentityLaw(value) for value in range(8)),
        IdempotenceLaw(), ProjectionLaw("left"), ProjectionLaw("right"),
        *(ConstantLaw(value) for value in range(8)),
    )


M6_CANDIDATES = enumerate_candidates()


def independent_checks(checks: tuple[LawCheck, ...]) -> tuple[LawCheck, ...]:
    """Greedy canonical selection with disjoint observed fact-key sets."""
    selected = []
    used: set[FactKey] = set()
    ordered = sorted(checks, key=lambda check: (check.assignment, check.fact_keys))
    for check in ordered:
        keys = set(check.fact_keys)
        if keys.isdisjoint(used):
            selected.append(check)
            used.update(keys)
    return tuple(selected)


@dataclass(frozen=True, slots=True)
class CandidateArchive:
    """Immutable, deduplicating archive with exactly 21 available slots."""

    candidates: tuple[Candidate, ...] = ()
    CAPACITY: ClassVar[int] = 21

    def __post_init__(self) -> None:
        if not isinstance(self.candidates, tuple):
            raise TypeError("archive candidates must be a tuple")
        ids = tuple(candidate.law_id for candidate in self.candidates)
        if (len(ids) > self.CAPACITY or len(set(ids)) != len(ids)
                or any(candidate not in M6_CANDIDATES for candidate in self.candidates)):
            raise ValueError("archive exceeds capacity, duplicates IDs, or leaves the grammar")

    def add(self, candidate: Candidate) -> "CandidateArchive":
        if not isinstance(getattr(candidate, "law_id", None), str):
            raise TypeError("archive entries must implement Candidate")
        if candidate not in M6_CANDIDATES:
            raise ValueError("candidate is outside the fixed M6 grammar")
        if any(existing.law_id == candidate.law_id for existing in self.candidates):
            return self
        if len(self.candidates) >= self.CAPACITY:
            raise OverflowError("candidate archive is full")
        return CandidateArchive(self.candidates + (candidate,))


@dataclass(frozen=True, slots=True)
class Hp:
    """Enumerate the fixed grammar as typed proposal packets on request."""

    cell_id: str
    output_target: str
    initial_persistent_state: tuple[()] = field(init=False, default=())
    initial_transient_state: tuple[()] = field(init=False, default=())
    output_kinds: ClassVar[frozenset[str]] = frozenset({
        SignalKind.CANDIDATE_PROPOSAL.value,
        SignalKind.INCOMPLETE.value,
        SignalKind.ERROR.value,
    })

    def __post_init__(self) -> None:
        if not self.cell_id or not self.output_target:
            raise ValueError("Hp requires cell_id and output_target")

    @property
    def target(self) -> str:
        return self.output_target

    def step(self, packets, transient_state, persistent_state, operation_budget):
        requests = tuple(packet for packet in packets
                         if packet.kind == SignalKind.HYPOTHESIS_ENUMERATE.value)
        if any(packet.episode_incomplete for packet in requests):
            return CellResult((Packet(self.cell_id, self.target,
                                      SignalKind.INCOMPLETE.value),),
                              max(1, len(packets)), transient_state)
        if not isinstance(transient_state, tuple) or any(
            not isinstance(index, int) or isinstance(index, bool)
            or not 0 <= index < len(M6_CANDIDATES) for index in transient_state
        ):
            return CellResult((Packet(self.cell_id, self.target,
                                      SignalKind.ERROR.value, (2,)),),
                              max(1, len(packets)), transient_state)
        archive = CandidateArchive(tuple(M6_CANDIDATES[index]
                                         for index in transient_state))
        new_candidates = tuple(candidate for candidate in M6_CANDIDATES
                                if candidate.law_id not in {
                                    entry.law_id for entry in archive.candidates
                                }) if requests else ()
        cost = len(new_candidates) + len(packets)
        if requests and operation_budget < cost:
            return CellResult(
                (Packet(self.cell_id, self.target, SignalKind.ERROR.value, (1,)),),
                max(1, operation_budget), transient_state,
                budget_exhausted=True, required_operations=cost,
            )
        outputs = tuple(
            Packet(self.cell_id, self.target, SignalKind.CANDIDATE_PROPOSAL.value,
                   (M6_CANDIDATES.index(candidate),))
            for candidate in new_candidates
        )
        next_archive = archive
        for candidate in new_candidates:
            next_archive = next_archive.add(candidate)
        next_state = tuple(M6_CANDIDATES.index(candidate)
                           for candidate in next_archive.candidates)
        return CellResult(outputs, max(1, cost), next_state)

    def learn(self, feedback, persistent_state, operation_budget):
        return CellResult((), max(1, len(feedback)), persistent_state)
