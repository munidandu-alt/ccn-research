"""The immutable 2,523-candidate event-count invariant grammar."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations

from experiments.m7_constants import BOUND_VALUES, EVENT_IDS, FAMILY_CANDIDATE_COUNTS
from experiments.m7_encoder import EncodedBlock


@dataclass(frozen=True)
class Candidate:
    candidate_id: str
    family: str
    i: str
    j: str | None = None
    bound: int | None = None

    def informative(self, block: EncodedBlock) -> bool:
        ci = block.count(self.i)
        cj = block.count(self.j) if self.j is not None else 0
        if self.family == "equality":
            return ci > 0 or cj > 0
        if self.family in {"implication", "precedence"}:
            return cj > 0
        if self.family == "exclusion":
            return ci > 0 or cj > 0
        if self.family == "bound":
            return ci > 0
        raise ValueError(f"Unknown candidate family: {self.family}")

    def violates(self, block: EncodedBlock) -> bool:
        ci = block.count(self.i)
        cj = block.count(self.j) if self.j is not None else 0
        if self.family == "equality":
            return ci != cj
        if self.family == "implication":
            return cj > 0 and ci == 0
        if self.family == "precedence":
            return cj > 0 and (ci == 0 or block.first_rank(self.i) > block.first_rank(self.j))
        if self.family == "exclusion":
            return ci > 0 and cj > 0
        if self.family == "bound":
            assert self.bound is not None
            return ci > self.bound
        raise ValueError(f"Unknown candidate family: {self.family}")

    @property
    def index_events(self) -> tuple[str, ...]:
        if self.family in {"equality", "exclusion"}:
            assert self.j is not None
            return (self.i, self.j)
        if self.family in {"implication", "precedence"}:
            assert self.j is not None
            return (self.j,)
        if self.family == "bound":
            return (self.i,)
        raise ValueError(f"Unknown candidate family: {self.family}")


def generate_candidates() -> tuple[Candidate, ...]:
    candidates: list[Candidate] = []
    for i, j in combinations(EVENT_IDS, 2):
        candidates.append(Candidate(f"EQ:{i}={j}", "equality", i, j))
    for i in EVENT_IDS:
        for j in EVENT_IDS:
            if i != j:
                candidates.append(Candidate(f"IMP:{j}->{i}", "implication", i, j))
    for i in EVENT_IDS:
        for j in EVENT_IDS:
            if i != j:
                candidates.append(Candidate(f"PRE:{j}->{i}", "precedence", i, j))
    for i, j in combinations(EVENT_IDS, 2):
        candidates.append(Candidate(f"EXCL:{i},{j}", "exclusion", i, j))
    for i in EVENT_IDS:
        for bound in BOUND_VALUES:
            candidates.append(Candidate(f"BOUND:{i}<={bound}", "bound", i, bound=bound))
    result = tuple(candidates)
    counts = {family: sum(c.family == family for c in result) for family in FAMILY_CANDIDATE_COUNTS}
    if counts != dict(FAMILY_CANDIDATE_COUNTS):
        raise AssertionError(f"Candidate family counts differ from preregistration: {counts}")
    return result
