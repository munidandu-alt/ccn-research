"""Flat-N-seq incremental candidate counting for fixed-size M7 samples."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from typing import Sequence

from experiments.m7_acceptance import acceptance_test
from experiments.m7_constants import CANDIDATE_COUNT, DELTA, EPSILON
from experiments.m7_encoder import EncodedBlock
from experiments.m7_grammar import Candidate, generate_candidates


@dataclass(frozen=True)
class ProofRecord:
    candidate_id: str
    n_L: int
    v_L: int
    informative_block_refs: tuple[int, ...]
    bound_value: float


@dataclass(frozen=True)
class CandidateRecord:
    candidate: Candidate
    status: str
    n_L: int
    v_L: int
    tail_probability: float | None
    log_tail_probability: float | None
    short_circuited: bool
    proof: ProofRecord | None


@dataclass(frozen=True)
class MiningResult:
    records: tuple[CandidateRecord, ...]
    index_lookups: int
    check_evaluations: int
    bound_computations: int
    proof_evaluations: int

    @property
    def logical_operations(self) -> int:
        return self.index_lookups + self.check_evaluations + self.bound_computations + self.proof_evaluations


class FlatNSeq:
    """One-pass indexed counts followed by fixed-n decisions and accepted proofs."""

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
        self.event_index: dict[str, list[int]] = {}
        for index, candidate in enumerate(self.candidates):
            for event_id in candidate.index_events:
                self.event_index.setdefault(event_id, []).append(index)

    def mine(self, sample: Sequence[EncodedBlock]) -> MiningResult:
        n_counts = [0] * len(self.candidates)
        v_counts = [0] * len(self.candidates)
        index_lookups = 0
        check_evaluations = 0

        for block in sample:
            possible: set[int] = set()
            for observation in block.observations:
                index_lookups += 1
                possible.update(self.event_index.get(observation.event_id, ()))
            for index in sorted(possible):
                check_evaluations += 1
                candidate = self.candidates[index]
                if candidate.informative(block):
                    n_counts[index] += 1
                    if candidate.violates(block):
                        v_counts[index] += 1

        interim = []
        bound_computations = 0
        accepted_indices: list[int] = []
        for index, candidate in enumerate(self.candidates):
            bound_computations += 1
            n_L, v_L = n_counts[index], v_counts[index]
            decision = acceptance_test(n_L, v_L, self.epsilon, self.delta)
            status = "ACCEPTED" if decision.accepted else "REJECTED" if n_L > 0 else "PENDING"
            if status == "ACCEPTED":
                accepted_indices.append(index)
            interim.append((candidate, status, n_L, v_L, decision))

        proof_refs: dict[int, list[int]] = {index: [] for index in accepted_indices}
        proof_evaluations = 0
        if accepted_indices:
            for block in sample:
                for index in accepted_indices:
                    proof_evaluations += 1
                    if self.candidates[index].informative(block):
                        proof_refs[index].append(block.block_ref)

        records: list[CandidateRecord] = []
        for index, (candidate, status, n_L, v_L, decision) in enumerate(interim):
            proof = None
            if status == "ACCEPTED":
                assert decision.tail_probability is not None
                proof = ProofRecord(
                    candidate_id=candidate.candidate_id,
                    n_L=n_L,
                    v_L=v_L,
                    informative_block_refs=tuple(proof_refs[index]),
                    bound_value=decision.tail_probability,
                )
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
        return MiningResult(tuple(records), index_lookups, check_evaluations, bound_computations, proof_evaluations)
