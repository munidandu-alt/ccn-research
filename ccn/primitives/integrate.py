"""Integrate typed evidence packets into a deterministic episode snapshot."""
from dataclasses import dataclass, field

from ccn.engine import CellResult, Packet
from .signals import SignalKind, _EVIDENCE_KINDS, encode_evidence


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
        if any(packet.episode_incomplete or packet.kind == SignalKind.INCOMPLETE.value
               for packet in packets):
            return CellResult(
                (Packet(self.cell_id, self.target, SignalKind.INCOMPLETE.value),),
                max(1, len(packets)), transient_state,
            )
        records = set(transient_state)
        for packet in packets:
            code = _EVIDENCE_KINDS.get(packet.kind)
            if code is not None:
                records.add((code, packet.payload, packet.source, packet.source_type,
                             packet.source_tick, packet.emission_index,
                             packet.provenance, packet.provenance_types))
        ordered = tuple(sorted(records, key=lambda record: (
            record[0], record[1], record[2] or "", record[3] or "", record[4] or 0,
            -1 if record[5] is None else record[5], record[6], record[7],
        )))
        payload = encode_evidence(ordered)
        required = max(1, len(packets) + len(payload))
        if required > operation_budget:
            return CellResult((), max(1, len(packets)), transient_state,
                              budget_exhausted=True, required_operations=required)
        if ordered:
            output_packets = [Packet(self.cell_id, self.target, SignalKind.EVIDENCE.value, payload)]
            fact_values: dict[int, set[int]] = {}
            explicit_conflicts = set()
            has_explicit_conflict = False
            for record in ordered:
                kind_code, values = record[:2]
                if kind_code == _EVIDENCE_KINDS[SignalKind.FACT.value] and len(values) == 2:
                    fact_values.setdefault(values[0], set()).add(values[1])
                elif kind_code in (
                    _EVIDENCE_KINDS[SignalKind.FACT_CONFLICT.value],
                    _EVIDENCE_KINDS[SignalKind.INCONSISTENT.value],
                ):
                    has_explicit_conflict = True
                    if values:
                        explicit_conflicts.add(values[0])
            inconsistent_keys = tuple(sorted(explicit_conflicts | {
                key for key, values in fact_values.items() if len(values) > 1
            }))
            if inconsistent_keys or has_explicit_conflict:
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
