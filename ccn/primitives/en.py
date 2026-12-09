"""Encode observed entity IDs as typed symbols without relation semantics."""
from dataclasses import dataclass, field

from ccn.engine import CellResult, Packet
from .signals import SignalErrorCode, SignalKind


@dataclass(frozen=True, slots=True)
class En:
    """Canonicalize raw non-negative entity IDs into ``symbol`` packets."""

    output_kinds = frozenset({
        SignalKind.SYMBOL.value, SignalKind.ERROR.value, SignalKind.INCOMPLETE.value,
    })

    cell_id: str
    output_target: str | None = None
    initial_persistent_state: tuple[()] = field(init=False, default=())
    initial_transient_state: tuple[()] = field(init=False, default=())

    def __post_init__(self) -> None:
        if not isinstance(self.cell_id, str) or not self.cell_id:
            raise ValueError("cell_id must be a non-empty string")
        if self.output_target is not None and (not isinstance(self.output_target, str) or not self.output_target):
            raise ValueError("output_target must be a non-empty string or None")

    @property
    def target(self) -> str:
        return self.output_target or self.cell_id

    def step(self, packets, transient_state, persistent_state, operation_budget):
        operations = max(1, len(packets))
        if any(packet.episode_incomplete for packet in packets):
            affected = tuple(packet for packet in packets if packet.episode_incomplete)
            outputs = (Packet(self.cell_id, self.target, SignalKind.INCOMPLETE.value),)
            causes = (affected,)
        else:
            outputs = []
            causes = []
            for packet in packets:
                if packet.kind != SignalKind.RAW_ENTITY.value:
                    continue
                if len(packet.payload) != 1 or packet.payload[0] < 0:
                    outputs.append(Packet(
                        self.cell_id, self.target, SignalKind.ERROR.value,
                        (SignalErrorCode.INVALID_ENTITY.value,),
                    ))
                    causes.append((packet,))
                else:
                    outputs.append(Packet(
                        self.cell_id, self.target, SignalKind.SYMBOL.value,
                        packet.payload, packet.provenance,
                    ))
                    causes.append((packet,))
        return CellResult(tuple(outputs), max(operations, len(outputs)), transient_state,
                          packet_causes=tuple(causes))

    def learn(self, feedback, persistent_state, operation_budget):
        return CellResult((), max(1, len(feedback)), persistent_state)
