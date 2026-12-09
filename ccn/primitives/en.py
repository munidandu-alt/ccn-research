"""Encode observed entity IDs as typed symbols without relation semantics."""
from dataclasses import dataclass, field

from ccn.engine import CellResult, Packet
from .signals import SignalKind


@dataclass(frozen=True, slots=True)
class En:
    """Canonicalize raw non-negative entity IDs into ``symbol`` packets."""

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
        outputs = ()
        if not any(packet.episode_incomplete for packet in packets):
            outputs = tuple(
                Packet(self.cell_id, self.target, SignalKind.SYMBOL.value, packet.payload, packet.provenance)
                for packet in packets
                if packet.kind == SignalKind.RAW_ENTITY.value
                and len(packet.payload) == 1
                and packet.payload[0] >= 0
            )
        return CellResult(outputs, max(1, len(packets)), transient_state)

    def learn(self, feedback, persistent_state, operation_budget):
        return CellResult((), max(1, len(feedback)), persistent_state)
