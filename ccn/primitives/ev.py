"""Evaluate supplied candidate evidence with explicit abstention outcomes."""
from dataclasses import dataclass, field

from ccn.engine import CellResult, Packet
from .signals import (
    SignalErrorCode, SignalKind, _EVIDENCE_KINDS, decode_evidence, decode_values,
)


@dataclass(frozen=True, slots=True)
class Ev:
    """Return a unique supplied composition, or abstain for missing/ambiguous data."""

    output_kinds = frozenset({
        SignalKind.ANSWER.value, SignalKind.UNKNOWN.value, SignalKind.AMBIGUOUS.value,
        SignalKind.INCONSISTENT.value, SignalKind.ERROR.value, SignalKind.INCOMPLETE.value,
    })

    cell_id: str
    output_target: str | None = None
    initial_persistent_state: tuple = field(init=False, default=())
    initial_transient_state: tuple = field(init=False, default=())

    def __post_init__(self) -> None:
        if not isinstance(self.cell_id, str) or not self.cell_id:
            raise ValueError("cell_id must be a non-empty string")
        if self.output_target is not None and (not isinstance(self.output_target, str) or not self.output_target):
            raise ValueError("output_target must be a non-empty string or None")

    @property
    def target(self) -> str:
        return self.output_target or self.cell_id

    def step(self, packets, transient_state, persistent_state, operation_budget):
        if any(packet.episode_incomplete for packet in packets):
            return CellResult(
                (Packet(self.cell_id, self.target, SignalKind.INCOMPLETE.value),),
                max(1, len(packets)), transient_state,
            )
        requests = [packet for packet in packets if packet.kind == SignalKind.EVALUATE.value]
        invalid_requests = sum(bool(packet.payload) for packet in requests)
        candidates = []
        invalid = 0
        untrusted = 0
        evidence_records = []
        invalid_evidence = 0
        for packet in packets:
            if packet.kind == SignalKind.EVIDENCE.value:
                try:
                    evidence_records.extend(decode_evidence(packet.payload))
                except (TypeError, ValueError, IndexError):
                    invalid_evidence += 1
                continue
            if packet.kind != SignalKind.COMPOSITION.value:
                continue
            try:
                value = decode_values(packet.payload)
                if self._has_engine_provenance(packet):
                    candidates.append(value)
                else:
                    untrusted += 1
            except (TypeError, ValueError, IndexError):
                invalid += 1
        unique = tuple(sorted(set(candidates)))
        required = max(1, len(packets) + sum(1 + len(value) for value in candidates)
                       + invalid_requests + untrusted + invalid
                       + sum(1 + len(values) for _, values in evidence_records))
        if required > operation_budget:
            return CellResult((), max(1, len(packets)), transient_state,
                              budget_exhausted=True, required_operations=required)
        outputs = []
        inconsistent = any(packet.kind in (
            SignalKind.INCONSISTENT.value, SignalKind.FACT_CONFLICT.value,
        ) for packet in packets)
        fact_values: dict[int, set[int]] = {}
        explicit_conflicts = set()
        for kind_code, values in evidence_records:
            if kind_code == _EVIDENCE_KINDS[SignalKind.FACT.value] and len(values) == 2:
                fact_values.setdefault(values[0], set()).add(values[1])
            elif kind_code == _EVIDENCE_KINDS[SignalKind.FACT_CONFLICT.value] and values:
                explicit_conflicts.add(values[0])
        inconsistent = inconsistent or bool(explicit_conflicts) or any(
            len(values) > 1 for values in fact_values.values()
        )
        has_unusable_input = any(packet.kind in (
            SignalKind.ERROR.value, SignalKind.NOT_FOUND.value,
        ) for packet in packets) or invalid or invalid_requests or untrusted or invalid_evidence
        if requests and inconsistent:
            outputs.append(Packet(self.cell_id, self.target, SignalKind.INCONSISTENT.value))
        elif requests and has_unusable_input:
            if invalid_requests:
                outputs.append(Packet(self.cell_id, self.target, SignalKind.ERROR.value,
                                      (SignalErrorCode.MALFORMED_EVALUATION.value,)))
            outputs.append(Packet(self.cell_id, self.target, SignalKind.UNKNOWN.value))
        elif requests:
            if not unique:
                outputs.append(Packet(self.cell_id, self.target, SignalKind.UNKNOWN.value))
            elif len(unique) == 1:
                outputs.append(Packet(self.cell_id, self.target, SignalKind.ANSWER.value,
                                      (len(unique[0]), *unique[0])))
            else:
                payload = (len(unique), *(value for row in unique for value in (len(row), *row)))
                outputs.append(Packet(self.cell_id, self.target, SignalKind.AMBIGUOUS.value,
                                      payload))
        operations = max(required, len(outputs))
        if operations > operation_budget:
            return CellResult((), max(1, len(packets)), transient_state,
                              budget_exhausted=True, required_operations=operations)
        return CellResult(tuple(outputs), operations, transient_state)

    @staticmethod
    def _has_engine_provenance(packet: Packet) -> bool:
        """Require the engine's tick/emission stamps and source lineage marker."""
        return (
            packet.source is not None
            and packet.source_tick is not None
            and packet.emission_index is not None
            and bool(packet.provenance)
            and packet.provenance[-1] == packet.source
        )

    def learn(self, feedback, persistent_state, operation_budget):
        return CellResult((), max(1, len(feedback)), persistent_state)
