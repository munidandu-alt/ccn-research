"""Vectorized exact M7 candidate counts without proof materialization."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from typing import Sequence

import numpy as np

from experiments.m7_acceptance import acceptance_test
from experiments.m7_constants import CANDIDATE_COUNT, DELTA, EPSILON, EVENT_IDS
from experiments.m7_evaluator import CandidateTruth
from experiments.m7_grammar import Candidate, generate_candidates


EVENT_INDEX = {event_id: index for index, event_id in enumerate(EVENT_IDS)}


@dataclass(frozen=True)
class FastCandidateRecord:
    candidate: Candidate
    status: str
    n_L: int
    v_L: int


@dataclass(frozen=True)
class FastMiningResult:
    records: tuple[FastCandidateRecord, ...]
    index_lookups: int
    check_evaluations: int
    bound_computations: int

    @property
    def logical_operations(self) -> int:
        return self.index_lookups + self.check_evaluations + self.bound_computations


class FastFlat:
    """Pairwise matrix counting that preserves the M7 predicates exactly."""

    def __init__(
        self,
        candidates: Sequence[Candidate] | None = None,
        epsilon: float | Fraction = EPSILON,
        delta: float | Fraction = DELTA,
    ) -> None:
        self.candidates = tuple(candidates) if candidates is not None else generate_candidates()
        if len(self.candidates) != CANDIDATE_COUNT:
            raise ValueError(f"Expected {CANDIDATE_COUNT} candidates; received {len(self.candidates)}")
        self.epsilon = epsilon
        self.delta = delta
        self._families: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
        for family in ("equality", "implication", "precedence", "exclusion", "bound"):
            indices = [i for i, candidate in enumerate(self.candidates) if candidate.family == family]
            i_indices = np.asarray([EVENT_INDEX[self.candidates[i].i] for i in indices], dtype=np.intp)
            j_indices = np.asarray([
                EVENT_INDEX[self.candidates[i].j] if self.candidates[i].j is not None else -1
                for i in indices
            ], dtype=np.intp)
            bounds = np.asarray([
                self.candidates[i].bound if self.candidates[i].bound is not None else -1
                for i in indices
            ], dtype=np.int64)
            self._families[family] = (np.asarray(indices, dtype=np.intp), i_indices, j_indices)
            if family == "bound":
                self._bound_values = bounds

    @staticmethod
    def _masks(candidate: Candidate, counts: np.ndarray, first: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        i = EVENT_INDEX[candidate.i]
        ci = counts[:, i]
        if candidate.family == "bound":
            assert candidate.bound is not None
            informative = ci > 0
            return informative, ci > candidate.bound
        assert candidate.j is not None
        j = EVENT_INDEX[candidate.j]
        cj = counts[:, j]
        if candidate.family == "equality":
            return (ci > 0) | (cj > 0), ci != cj
        if candidate.family == "implication":
            informative = cj > 0
            return informative, informative & (ci == 0)
        if candidate.family == "precedence":
            informative = cj > 0
            violates = informative & ((ci == 0) | (first[:, i] > first[:, j]))
            return informative, violates
        if candidate.family == "exclusion":
            return (ci > 0) | (cj > 0), (ci > 0) & (cj > 0)
        raise ValueError(f"Unknown M7 candidate family: {candidate.family}")

    @staticmethod
    def _truth(candidate_id: str, n: int, v: int, epsilon: float | Fraction) -> CandidateTruth:
        truth = "UNDEFINED" if n == 0 else "TRUE" if v / n <= float(epsilon) else "FALSE"
        return CandidateTruth(candidate_id, n, v, truth)

    def _counts(self, counts: np.ndarray, first: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        if counts.ndim != 2 or counts.shape[1] != len(EVENT_IDS) or first.shape != counts.shape:
            raise ValueError("counts and first must have matching shape (blocks, 29)")
        presence = counts > 0
        presence_i64 = presence.astype(np.int64, copy=False)
        cooccurrence = presence_i64.T @ presence_i64
        n_event = presence_i64.sum(axis=0, dtype=np.int64)
        n_values = np.zeros(len(self.candidates), dtype=np.int64)
        v_values = np.zeros(len(self.candidates), dtype=np.int64)

        for family in ("equality", "implication", "precedence", "exclusion"):
            positions, i_idx, j_idx = self._families[family]
            ci_present = presence[:, i_idx]
            cj_present = presence[:, j_idx]
            together = cooccurrence[i_idx, j_idx]
            if family == "equality":
                n_values[positions] = n_event[i_idx] + n_event[j_idx] - together
                v_values[positions] = np.count_nonzero(counts[:, i_idx] != counts[:, j_idx], axis=0)
            elif family == "implication":
                n_values[positions] = n_event[j_idx]
                v_values[positions] = n_values[positions] - together
            elif family == "exclusion":
                n_values[positions] = n_event[i_idx] + n_event[j_idx] - together
                v_values[positions] = together
            else:
                n_values[positions] = n_event[j_idx]
                first_i = first[:, i_idx]
                first_j = first[:, j_idx]
                violations = cj_present & ((~ci_present) | (first_i > first_j))
                v_values[positions] = np.count_nonzero(violations, axis=0)

        positions, i_idx, _ = self._families["bound"]
        bounds = self._bound_values
        ci_present = presence[:, i_idx]
        n_values[positions] = n_event[i_idx]
        v_values[positions] = np.count_nonzero(counts[:, i_idx] > bounds, axis=0)
        return n_values, v_values

    def label_population(self, counts: np.ndarray, first: np.ndarray) -> tuple[CandidateTruth, ...]:
        n_values, v_values = self._counts(counts, first)
        return tuple(
            self._truth(candidate.candidate_id, int(n), int(v), self.epsilon)
            for candidate, n, v in zip(self.candidates, n_values, v_values, strict=True)
        )

    def relabel_precedence(
        self, base_labels: tuple[CandidateTruth, ...], counts: np.ndarray, first: np.ndarray
    ) -> tuple[CandidateTruth, ...]:
        """Reuse count-only labels for N1 and recompute the order-dependent family."""
        if len(base_labels) != len(self.candidates):
            raise ValueError("base labels must cover every candidate")
        labels = list(base_labels)
        positions, i_idx, j_idx = self._families["precedence"]
        presence = counts > 0
        n_values = presence[:, j_idx].sum(axis=0, dtype=np.int64)
        violations = presence[:, j_idx] & (
            (~presence[:, i_idx]) | (first[:, i_idx] > first[:, j_idx])
        )
        v_values = np.count_nonzero(violations, axis=0)
        for position, n, v in zip(positions, n_values, v_values, strict=True):
            candidate = self.candidates[int(position)]
            labels[int(position)] = self._truth(candidate.candidate_id, int(n), int(v), self.epsilon)
        return tuple(labels)

    def update_population_labels(
        self,
        base_labels: tuple[CandidateTruth, ...],
        old_counts: np.ndarray,
        old_first: np.ndarray,
        new_counts: np.ndarray,
        new_first: np.ndarray,
    ) -> tuple[CandidateTruth, ...]:
        """Apply row-local fact edits to cached population labels."""
        if len(base_labels) != len(self.candidates):
            raise ValueError("base labels must cover every candidate")
        if old_counts.shape != new_counts.shape or old_first.shape != new_first.shape:
            raise ValueError("old and new changed-row feature arrays must match")
        labels: list[CandidateTruth] = []
        for candidate, base in zip(self.candidates, base_labels, strict=True):
            old_info, old_bad = self._masks(candidate, old_counts, old_first)
            new_info, new_bad = self._masks(candidate, new_counts, new_first)
            n = base.informative_count - int(np.count_nonzero(old_info)) + int(np.count_nonzero(new_info))
            v = (
                base.violation_count
                - int(np.count_nonzero(old_info & old_bad))
                + int(np.count_nonzero(new_info & new_bad))
            )
            labels.append(self._truth(candidate.candidate_id, n, v, self.epsilon))
        return tuple(labels)

    def mine(self, counts: np.ndarray, first: np.ndarray) -> FastMiningResult:
        n_values, v_values = self._counts(counts, first)
        records: list[FastCandidateRecord] = []
        for candidate, n_value, v_value in zip(self.candidates, n_values, v_values, strict=True):
            n, v = int(n_value), int(v_value)
            accepted = acceptance_test(n, v, self.epsilon, self.delta).accepted if n else False
            status = "ACCEPTED" if accepted else "REJECTED" if n else "PENDING"
            records.append(FastCandidateRecord(candidate, status, n, v))
        return FastMiningResult(
            tuple(records),
            index_lookups=int(np.count_nonzero(counts)),
            check_evaluations=int(n_values.sum()),
            bound_computations=len(self.candidates),
        )
