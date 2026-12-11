"""Vectorized NumPy implementation used by the M7 calibration harness."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from typing import Sequence

import numpy as np

from experiments.m7_acceptance import acceptance_test
from experiments.m7_constants import CANDIDATE_COUNT, DELTA, EPSILON, EVENT_IDS
from experiments.m7_encoder import EncodedBlock
from experiments.m7_flat import CandidateRecord, MiningResult, ProofRecord
from experiments.m7_grammar import Candidate, generate_candidates


EVENT_INDEX = {event_id: i for i, event_id in enumerate(EVENT_IDS)}


@dataclass(frozen=True)
class PopulationLabels:
    informative_counts: tuple[int, ...]
    violation_counts: tuple[int, ...]
    truths: tuple[str, ...]


class NumpyFlat:
    def __init__(
        self,
        candidates: Sequence[Candidate] | None = None,
        epsilon: float | Fraction = EPSILON,
        delta: float | Fraction = DELTA,
    ):
        self.candidates = tuple(candidates) if candidates is not None else generate_candidates()
        if len(self.candidates) != CANDIDATE_COUNT:
            raise ValueError(f"Expected {CANDIDATE_COUNT} candidates; received {len(self.candidates)}")
        self.epsilon = epsilon
        self.delta = delta

    @staticmethod
    def arrays_from_encoded(blocks: Sequence[EncodedBlock]) -> tuple[np.ndarray, np.ndarray]:
        counts = np.asarray([block._counts for block in blocks], dtype=np.int32)
        first = np.asarray([
            [-1 if value is None else value for value in block._first_ranks]
            for block in blocks
        ], dtype=np.float64)
        if not blocks:
            return np.empty((0, len(EVENT_IDS)), dtype=np.int32), np.empty((0, len(EVENT_IDS)), dtype=np.float64)
        return counts, first

    @staticmethod
    def _masks(candidate: Candidate, counts: np.ndarray, first: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        ci = counts[:, EVENT_INDEX[candidate.i]]
        cj = counts[:, EVENT_INDEX[candidate.j]] if candidate.j is not None else np.zeros_like(ci)
        if candidate.family == "equality":
            informative = (ci > 0) | (cj > 0)
            violates = ci != cj
        elif candidate.family == "implication":
            informative = cj > 0
            violates = informative & (ci == 0)
        elif candidate.family == "precedence":
            informative = cj > 0
            violates = informative & ((ci == 0) | (first[:, EVENT_INDEX[candidate.i]] > first[:, EVENT_INDEX[candidate.j]]))
        elif candidate.family == "exclusion":
            informative = (ci > 0) | (cj > 0)
            violates = (ci > 0) & (cj > 0)
        elif candidate.family == "bound":
            informative = ci > 0
            assert candidate.bound is not None
            violates = ci > candidate.bound
        else:
            raise ValueError(f"Unknown candidate family: {candidate.family}")
        return informative, violates

    def label_population(self, counts: np.ndarray, first: np.ndarray) -> PopulationLabels:
        informative_counts: list[int] = []
        violation_counts: list[int] = []
        truths: list[str] = []
        for candidate in self.candidates:
            informative, violates = self._masks(candidate, counts, first)
            n_inf = int(np.count_nonzero(informative))
            n_viol = int(np.count_nonzero(informative & violates))
            informative_counts.append(n_inf)
            violation_counts.append(n_viol)
            if n_inf == 0:
                truths.append("UNDEFINED")
            elif n_viol / n_inf <= float(self.epsilon):
                truths.append("TRUE")
            else:
                truths.append("FALSE")
        return PopulationLabels(tuple(informative_counts), tuple(violation_counts), tuple(truths))

    def mine(
        self,
        counts: np.ndarray,
        first: np.ndarray,
        block_refs: np.ndarray | None = None,
    ) -> MiningResult:
        if counts.ndim != 2 or counts.shape[1] != len(EVENT_IDS):
            raise ValueError("counts must have shape (blocks, 29)")
        if first.shape != counts.shape:
            raise ValueError("first-rank matrix must match counts shape")
        if block_refs is None:
            block_refs = np.arange(counts.shape[0], dtype=np.int64)
        if len(block_refs) != counts.shape[0]:
            raise ValueError("block_refs length must match sample size")

        records: list[CandidateRecord] = []
        check_evaluations = 0
        proof_evaluations = 0
        for candidate in self.candidates:
            informative, violates = self._masks(candidate, counts, first)
            n_L = int(np.count_nonzero(informative))
            v_L = int(np.count_nonzero(informative & violates))
            check_evaluations += n_L
            decision = acceptance_test(n_L, v_L, self.epsilon, self.delta)
            status = "ACCEPTED" if decision.accepted else "REJECTED" if n_L else "PENDING"
            proof = None
            if status == "ACCEPTED":
                refs = tuple(int(x) for x in block_refs[informative])
                proof_evaluations += n_L
                assert decision.tail_probability is not None
                proof = ProofRecord(candidate.candidate_id, n_L, v_L, refs, decision.tail_probability)
            records.append(CandidateRecord(
                candidate=candidate,
                status=status,
                n_L=n_L,
                v_L=v_L,
                tail_probability=decision.tail_probability,
                log_tail_probability=decision.log_tail_probability,
                short_circuited=decision.short_circuited,
                proof=proof,
            ))
        index_lookups = int(np.count_nonzero(counts))
        return MiningResult(
            tuple(records),
            index_lookups,
            check_evaluations,
            len(self.candidates),
            proof_evaluations,
        )
