"""Seeded M7 null and decoy transformations."""

from __future__ import annotations

from typing import Sequence

import numpy as np

from experiments.m7_constants import EVENT_IDS
from experiments.m7_data import SourceBlock
from experiments.m7_encoder import encode_sample
from experiments.m7_grammar import Candidate
from experiments.m7_numpy_flat import NumpyFlat


EVENT_INDEX = {event_id: i for i, event_id in enumerate(EVENT_IDS)}


def randomized_first_priorities(counts: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Return coherent first-event order priorities equivalent in distribution to a shuffle."""
    priorities = np.full(counts.shape, -1.0, dtype=np.float64)
    positive = counts > 0
    rates = np.where(positive, counts, 1)
    draws = rng.exponential(scale=1.0, size=counts.shape) / rates
    priorities[positive] = draws[positive]
    return priorities


def order_null(counts: np.ndarray, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    """N1: preserve each block's counts and randomize within-block event order."""
    return counts, randomized_first_priorities(counts, rng)


def count_permutation_null(
    counts: np.ndarray, rng: np.random.Generator
) -> tuple[np.ndarray, np.ndarray]:
    """N2: independently permute each event count column, then randomize event order."""
    permuted = np.empty_like(counts)
    for column in range(counts.shape[1]):
        permuted[:, column] = counts[rng.permutation(counts.shape[0]), column]
    return permuted, randomized_first_priorities(permuted, rng)


def identity_population(counts: np.ndarray, first: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """N3: leave the calibration population untransformed."""
    return counts, first


def edit_block_for_violation(
    events: Sequence[str], candidate: Candidate, rng: np.random.Generator
) -> tuple[str, ...]:
    """Apply one registered edit to a block known informative and non-violating."""
    source = SourceBlock("decoy-block", tuple(events), "calibration")
    before = encode_sample((source,))[0]
    if not candidate.informative(before) or candidate.violates(before):
        raise ValueError("Decoy edits require an informative, non-violating premise block")
    sequence = list(events)
    i, j = candidate.i, candidate.j

    if candidate.family == "equality":
        assert j is not None
        if before.count(i) > 0:
            insert_at = max(index for index, event in enumerate(sequence) if event == i) + 1
        else:
            insert_at = max(index for index, event in enumerate(sequence) if event == j) + 1
        sequence.insert(insert_at, i)
    elif candidate.family == "implication":
        sequence = [event for event in sequence if event != i]
    elif candidate.family == "precedence":
        assert j is not None
        sequence.remove(j)  # first j
        first_i = sequence.index(i)
        sequence.insert(first_i, j)
    elif candidate.family == "exclusion":
        assert j is not None
        if before.count(i) > 0 and before.count(j) == 0:
            missing = j
        elif before.count(j) > 0 and before.count(i) == 0:
            missing = i
        else:
            raise ValueError("An informative, non-violating exclusion block must contain one event")
        sequence.insert(int(rng.integers(0, len(sequence) + 1)), missing)
    elif candidate.family == "bound":
        assert candidate.bound is not None
        while sequence.count(i) <= candidate.bound:
            last_i = max(index for index, event in enumerate(sequence) if event == i)
            sequence.insert(last_i + 1, i)
    else:
        raise ValueError(f"Unsupported decoy family: {candidate.family}")

    after = encode_sample((SourceBlock("decoy-block", tuple(sequence), "calibration"),))[0]
    if not candidate.informative(after) or not candidate.violates(after):
        raise AssertionError(f"Registered {candidate.family} edit did not falsify {candidate.candidate_id}")
    return tuple(sequence)


def edit_count_for_rate(n_informative: int, rho_numerator: int, rho_denominator: int) -> int:
    if n_informative < 0 or rho_numerator <= 0 or rho_denominator <= 0:
        raise ValueError("Counts and rho must be positive")
    return (rho_numerator * n_informative + rho_denominator - 1) // rho_denominator


def decoy_changed_features(
    blocks: Sequence[SourceBlock],
    candidate: Candidate,
    rho_numerator: int,
    rho_denominator: int,
    rng: np.random.Generator,
    base_counts: np.ndarray | None = None,
    base_first: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray, tuple[int, ...]]:
    """Return only changed features; caller patches them into a population copy."""
    if base_counts is None or base_first is None:
        encoded = encode_sample(blocks)
        base_counts, base_first = NumpyFlat.arrays_from_encoded(encoded)
    informative, violates = NumpyFlat._masks(candidate, base_counts, base_first)
    target_indices = np.flatnonzero(informative & ~violates)
    n_informative = int(np.count_nonzero(informative))
    k = edit_count_for_rate(n_informative, rho_numerator, rho_denominator)
    if k > len(target_indices):
        raise ValueError(f"Cannot select {k} non-violating blocks from {len(target_indices)}")
    chosen = tuple(sorted(int(x) for x in rng.choice(target_indices, size=k, replace=False)))
    changed_counts = []
    changed_first = []
    for index in chosen:
        edited = edit_block_for_violation(blocks[index].events, candidate, rng)
        encoded_edit = encode_sample((SourceBlock("decoy-block", edited, "calibration"),))[0]
        changed_counts.append(encoded_edit._counts)
        changed_first.append([-1 if value is None else value for value in encoded_edit._first_ranks])
    return np.asarray(changed_counts, dtype=np.int32), np.asarray(changed_first, dtype=np.float64), chosen
