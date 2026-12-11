"""Offline truth-label evaluator; miner modules must never import this module."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

import numpy as np

from experiments.m7_constants import EPSILON, EVENT_IDS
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


def evaluate_population_arrays(
    candidates: Iterable[Candidate],
    counts: np.ndarray,
    first_ranks: np.ndarray,
    epsilon: float = EPSILON,
) -> tuple[CandidateTruth, ...]:
    """Vectorized full-population evaluator, independent of either miner."""
    if counts.ndim != 2 or first_ranks.shape != counts.shape:
        raise ValueError("counts and first_ranks must be matching two-dimensional arrays")
    results: list[CandidateTruth] = []
    for candidate in candidates:
        ci = counts[:, EVENT_IDS.index(candidate.i)]
        cj = counts[:, EVENT_IDS.index(candidate.j)] if candidate.j is not None else np.zeros_like(ci)
        if candidate.family == "equality":
            informative = (ci > 0) | (cj > 0)
            violations = ci != cj
        elif candidate.family == "implication":
            informative = cj > 0
            violations = informative & (ci == 0)
        elif candidate.family == "precedence":
            informative = cj > 0
            violations = informative & (
                (ci == 0)
                | (first_ranks[:, EVENT_IDS.index(candidate.i)] > first_ranks[:, EVENT_IDS.index(candidate.j)])
            )
        elif candidate.family == "exclusion":
            informative = (ci > 0) | (cj > 0)
            violations = (ci > 0) & (cj > 0)
        elif candidate.family == "bound":
            assert candidate.bound is not None
            informative = ci > 0
            violations = ci > candidate.bound
        else:
            raise ValueError(f"Unknown candidate family: {candidate.family}")
        n_inf = int(np.count_nonzero(informative))
        n_viol = int(np.count_nonzero(informative & violations))
        if n_inf == 0:
            truth = "UNDEFINED"
        elif n_viol / n_inf <= epsilon:
            truth = "TRUE"
        else:
            truth = "FALSE"
        results.append(CandidateTruth(candidate.candidate_id, n_inf, n_viol, truth))
    return tuple(results)
