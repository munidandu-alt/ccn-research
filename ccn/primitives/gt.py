"""Gate typed packets using an explicitly supplied per-episode allowlist."""
from dataclasses import dataclass, field

from ccn.engine import CellResult, Packet
from .signals import (
    LawGateStatus, SignalErrorCode, SignalKind, _SIGNAL_KIND_CODES,
    decode_gate_request, decode_law_backed, decode_law_gate_update,
)


_UNCERTAINTY_KINDS = frozenset({
    SignalKind.ERROR.value, SignalKind.NOT_FOUND.value,
    SignalKind.INCONSISTENT.value, SignalKind.INCOMPLETE.value,
})


@dataclass(frozen=True, slots=True)
class Gt:
    """Pass allowed packets unchanged and report one decision per packet.

    When several rules are active, a packet is open if any rule allows its
    kind. The lowest matching gate ID is reported as the decision source.
    Packets received before the first rule are held in transient state.
    """

    output_kinds = frozenset(
        kind.value for kind in SignalKind if kind is not SignalKind.GATE_REQUEST
    )

    cell_id: str
    output_target: str | None = None
    require_law_version: bool = False
    initial_persistent_state: tuple = field(init=False, default=())
    initial_transient_state: tuple = field(init=False, default=())

    def __post_init__(self) -> None:
        if not isinstance(self.cell_id, str) or not self.cell_id:
            raise ValueError("cell_id must be a non-empty string")
        if self.output_target is not None and (not isinstance(self.output_target, str) or not self.output_target):
            raise ValueError("output_target must be a non-empty string or None")
        if not isinstance(self.require_law_version, bool):
            raise ValueError("require_law_version must be a bool")

    @property
    def target(self) -> str:
        return self.output_target or self.cell_id

    def step(self, packets, transient_state, persistent_state, operation_budget):
        rules_state, pending_state = transient_state or ((), ())
        rules = dict(rules_state)
        requests = []
        malformed = []
        for packet in packets:
            if packet.kind != SignalKind.GATE_REQUEST.value:
                continue
            try:
                requests.append(decode_gate_request(packet.payload))
            except (TypeError, ValueError, IndexError):
                malformed.append(packet)
        rules.update((gate_id, _SIGNAL_KIND_CODES[kind]) for gate_id, kind in requests)

        data = tuple(packet for packet in packets if packet.kind != SignalKind.GATE_REQUEST.value)
        uncertainty = [packet for packet in data if packet.kind in _UNCERTAINTY_KINDS]
        incomplete_packets = [packet for packet in data if packet.episode_incomplete]
        incomplete_delivery = bool(incomplete_packets)
        if incomplete_delivery:
            outputs = [Packet(self.cell_id, self.target, packet.kind, packet.payload)
                       for packet in uncertainty]
            causes = [(packet,) for packet in uncertainty]
            outputs.append(Packet(self.cell_id, self.target, SignalKind.INCOMPLETE.value))
            causes.append((incomplete_packets[0],))
            operations = max(1, len(packets))
            if operations > operation_budget:
                return CellResult((), max(1, len(packets)), transient_state,
                                  budget_exhausted=True, required_operations=operations)
            return CellResult(tuple(outputs), max(operations, len(outputs)),
                              (tuple(sorted(rules.items())), tuple(pending_state)),
                              packet_causes=tuple(causes))

        pending = list(pending_state)
        pending.extend(packet for packet in data
                       if packet.kind not in _UNCERTAINTY_KINDS)
        active_rules = tuple(sorted(rules.items()))
        persistent = persistent_state or (0, int(LawGateStatus.UNAVAILABLE))
        current_law_version, current_law_status = persistent
        required = max(1, len(packets) + len(pending) * max(1, len(active_rules)) + len(malformed))
        if required > operation_budget:
            return CellResult((), max(1, len(packets)), transient_state,
                              budget_exhausted=True, required_operations=required)

        outputs = [Packet(self.cell_id, self.target, SignalKind.ERROR.value,
                          (SignalErrorCode.MALFORMED_GATE_REQUEST.value,))
                   for _ in malformed]
        causes = [(packet,) for packet in malformed]
        # Uncertainty bypasses gating so downstream cells can distinguish it
        # from an ordinary packet denied by an allowlist.
        for packet in uncertainty:
            outputs.append(Packet(self.cell_id, self.target, packet.kind, packet.payload))
            causes.append((packet,))
            outputs.append(Packet(self.cell_id, self.target, SignalKind.GATE_OPEN.value,
                                  (0, _SIGNAL_KIND_CODES[packet.kind])))
            causes.append((packet,))

        if not active_rules:
            if self.require_law_version:
                new_pending = tuple(packet for packet in pending
                                    if packet.kind != SignalKind.LAW_BACKED.value)
                for packet in pending:
                    if packet.kind != SignalKind.LAW_BACKED.value:
                        continue
                    try:
                        _, inner_kind, _ = decode_law_backed(packet.payload)
                        kind_code = _SIGNAL_KIND_CODES[inner_kind]
                    except (TypeError, ValueError, IndexError):
                        outputs.append(Packet(
                            self.cell_id, self.target, SignalKind.ERROR.value,
                            (SignalErrorCode.MALFORMED_LAW_BACKED.value,),
                        ))
                        causes.append((packet,))
                        continue
                    outputs.append(Packet(
                        self.cell_id, self.target, SignalKind.GATE_CLOSED.value,
                        (0, kind_code),
                    ))
                    causes.append((packet,))
            else:
                new_pending = tuple(pending)
        else:
            new_pending = ()
            # One decision per packet. Any matching rule opens; the lowest
            # matching gate ID gives the deterministic report label.
            for packet in pending:
                if self.require_law_version and packet.kind == SignalKind.LAW_BACKED.value:
                    try:
                        requested_version, inner_kind, inner_payload = decode_law_backed(packet.payload)
                    except (TypeError, ValueError, IndexError):
                        outputs.append(Packet(
                            self.cell_id, self.target, SignalKind.ERROR.value,
                            (SignalErrorCode.MALFORMED_LAW_BACKED.value,),
                        ))
                        causes.append((packet,))
                        continue
                    kind_code = _SIGNAL_KIND_CODES[inner_kind]
                    matches = [gate_id for gate_id, allowed in active_rules
                               if allowed == kind_code]
                    if (current_law_status == int(LawGateStatus.ACCEPTED)
                            and requested_version == current_law_version and matches):
                        outputs.append(Packet(
                            self.cell_id, self.target, inner_kind, inner_payload,
                        ))
                        causes.append((packet,))
                        outputs.append(Packet(
                            self.cell_id, self.target, SignalKind.GATE_OPEN.value,
                            (matches[0], kind_code),
                        ))
                    else:
                        gate_id = matches[0] if matches else active_rules[0][0]
                        outputs.append(Packet(
                            self.cell_id, self.target, SignalKind.GATE_CLOSED.value,
                            (gate_id, kind_code),
                        ))
                    causes.append((packet,))
                    continue
                kind_code = _SIGNAL_KIND_CODES.get(packet.kind, 0)
                matches = [gate_id for gate_id, allowed in active_rules if allowed == kind_code]
                if matches:
                    outputs.append(Packet(self.cell_id, self.target, packet.kind, packet.payload))
                    causes.append((packet,))
                    outputs.append(Packet(self.cell_id, self.target, SignalKind.GATE_OPEN.value,
                                          (matches[0], kind_code)))
                    causes.append((packet,))
                else:
                    outputs.append(Packet(self.cell_id, self.target, SignalKind.GATE_CLOSED.value,
                                          (active_rules[0][0], kind_code)))
                    causes.append((packet,))

        if len(outputs) > operation_budget:
            return CellResult((), max(1, len(packets)), transient_state,
                              budget_exhausted=True, required_operations=len(outputs))
        return CellResult(tuple(outputs), max(required, len(outputs)),
                          (active_rules, new_pending), packet_causes=tuple(causes))

    def learn(self, feedback, persistent_state, operation_budget):
        if not self.require_law_version or not feedback:
            return CellResult((), max(1, len(feedback)), persistent_state)
        version, status = persistent_state or (0, int(LawGateStatus.UNAVAILABLE))
        if any(packet.episode_incomplete for packet in feedback):
            updated = (version, int(LawGateStatus.UNAVAILABLE))
        else:
            updates = []
            for packet in feedback:
                if packet.kind != SignalKind.LAW_GATE_UPDATE.value:
                    continue
                try:
                    updates.append(decode_law_gate_update(packet.payload))
                except (TypeError, ValueError, IndexError):
                    continue
            for update_version, update_status in sorted(updates):
                if update_version >= version:
                    version, status = update_version, int(update_status)
            updated = (version, status)
        operations = max(1, len(feedback))
        if operations > operation_budget:
            return CellResult((), max(1, len(feedback)), persistent_state,
                              budget_exhausted=True, required_operations=operations)
        return CellResult((), operations, updated)
