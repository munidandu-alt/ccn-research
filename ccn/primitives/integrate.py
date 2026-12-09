"""Integrate typed evidence packets into a deterministic episode snapshot."""
from dataclasses import dataclass, field

from ccn.engine import CellResult, Packet
from .signals import SignalKind, _EVIDENCE_KINDS


@dataclass(frozen=True, slots=True)
class In:
    """Accumulate and bundle observed symbols, matches, facts and compositions."""

    output_kinds = frozenset({
        SignalKind.EVIDENCE.value, SignalKind.INCONSISTENT.value, SignalKind.INCOMPLETE.value,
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
        records = set(transient_state)
        for packet in packets:
            code = _EVIDENCE_KINDS.get(packet.kind)
            if code is not None:
                records.add((code, len(packet.payload), *packet.payload))
        ordered = tuple(sorted(records))
        required = max(1, len(packets) + sum(len(record) for record in ordered))
        if required > operation_budget:
            return CellResult((), max(1, len(packets)), transient_state,
                              budget_exhausted=True, required_operations=required)
        if ordered:
            payload = (len(ordered), *(value for record in ordered for value in record))
            output_packets = [Packet(self.cell_id, self.target, SignalKind.EVIDENCE.value, payload)]
            fact_values: dict[int, set[int]] = {}
            explicit_conflicts = set()
            for record in ordered:
                if record[0] == _EVIDENCE_KINDS[SignalKind.FACT.value] and record[1] == 2:
                    fact_values.setdefault(record[2], set()).add(record[3])
                elif record[0] == _EVIDENCE_KINDS[SignalKind.FACT_CONFLICT.value] and record[1] >= 1:
                    explicit_conflicts.add(record[2])
            inconsistent_keys = tuple(sorted(explicit_conflicts | {
                key for key, values in fact_values.items() if len(values) > 1
            }))
            if inconsistent_keys:
                output_packets.append(Packet(
                    self.cell_id, self.target, SignalKind.INCONSISTENT.value,
                    (len(inconsistent_keys), *inconsistent_keys),
                ))
            outputs = tuple(output_packets)
        else:
            outputs = ()
        operations = max(required, len(outputs))
        if operations > operation_budget:
            return CellResult((), max(1, len(packets)), transient_state,
                              budget_exhausted=True, required_operations=operations)
        return CellResult(outputs, operations, ordered)

    def learn(self, feedback, persistent_state, operation_budget):
        return CellResult((), max(1, len(feedback)), persistent_state)
