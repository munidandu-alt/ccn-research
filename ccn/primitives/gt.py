"""Gate typed packets using an explicitly supplied per-episode allowlist."""
from dataclasses import dataclass, field

from ccn.engine import CellResult, Packet
from .signals import (
    SignalErrorCode, SignalKind, _SIGNAL_KIND_CODES, decode_gate_request,
)


@dataclass(frozen=True, slots=True)
class Gt:
    """Pass packets of configured kinds; report every closed packet explicitly."""

    output_kinds = frozenset({
        SignalKind.GATE_OPEN.value, SignalKind.GATE_CLOSED.value,
        SignalKind.ERROR.value, SignalKind.INCOMPLETE.value,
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
            return CellResult((Packet(self.cell_id, self.target, SignalKind.INCOMPLETE.value),),
                              max(1, len(packets)), transient_state)

        rules = dict(transient_state)
        decoded = []
        malformed = 0
        for packet in packets:
            if packet.kind != SignalKind.GATE_REQUEST.value:
                continue
            try:
                gate_id, allowed_kind = decode_gate_request(packet.payload)
                decoded.append((gate_id, _SIGNAL_KIND_CODES[allowed_kind]))
            except (TypeError, ValueError, IndexError):
                malformed += 1
        rules.update(decoded)
        data = [packet for packet in packets if packet.kind != SignalKind.GATE_REQUEST.value]
        required = max(1, len(packets) + len(rules) * len(data) + malformed)
        if required > operation_budget:
            return CellResult((), max(1, len(packets)), transient_state,
                              budget_exhausted=True, required_operations=required)

        outputs = [Packet(self.cell_id, self.target, SignalKind.ERROR.value,
                          (SignalErrorCode.MALFORMED_GATE_REQUEST.value,))
                   for _ in range(malformed)]
        active_rules = sorted(rules.items()) or [(0, -1)]
        for packet in data:
            kind_code = _SIGNAL_KIND_CODES.get(packet.kind, 0)
            for gate_id, allowed_code in active_rules:
                if kind_code == allowed_code:
                    outputs.append(Packet(
                        self.cell_id, self.target, SignalKind.GATE_OPEN.value,
                        (gate_id, kind_code, len(packet.payload), *packet.payload),
                    ))
                else:
                    outputs.append(Packet(
                        self.cell_id, self.target, SignalKind.GATE_CLOSED.value,
                        (gate_id, kind_code),
                    ))
        if len(outputs) > operation_budget:
            return CellResult((), max(1, len(packets)), transient_state,
                              budget_exhausted=True, required_operations=len(outputs))
        return CellResult(tuple(outputs), max(required, len(outputs)), tuple(sorted(rules.items())))

    def learn(self, feedback, persistent_state, operation_budget):
        return CellResult((), max(1, len(feedback)), persistent_state)
