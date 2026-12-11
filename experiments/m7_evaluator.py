"""Offline truth-label evaluator; miner modules must never import this module."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from experiments.m7_constants import EPSILON
from experiments.m7_encoder import EncodedBlock
from experiments.m7_grammar import Candidate


@dataclass(frozen=True)
class CandidateTruth:
    candidate_id: str
    informative_count: int
    violation_count: int
    truth: str


def evaluate_population(
    candidates: Iterable[Candidate], population: Iterable[EncodedBlock], epsilon: float = EPSILON
) -> tuple[CandidateTruth, ...]:
    blocks = tuple(population)
    results: list[CandidateTruth] = []
    for candidate in candidates:
        informative = [block for block in blocks if candidate.informative(block)]
        count = len(informative)
        violations = sum(candidate.violates(block) for block in informative)
        if count == 0:
            truth = "UNDEFINED"
        elif violations / count <= epsilon:
            truth = "TRUE"
        else:
            truth = "FALSE"
        results.append(CandidateTruth(candidate.candidate_id, count, violations, truth))
    return tuple(results)
