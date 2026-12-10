"""Gate typed packets using an explicitly supplied per-episode allowlist."""
from dataclasses import dataclass, field

from ccn.engine import CellResult, Packet
from .signals import (
    LawGateStatus, SignalErrorCode, SignalKind, _SIGNAL_KIND_CODES,
    decode_gate_request, decode_law_backed, decode_law_completion_request,
    decode_law_proof, decode_law_status_context, encode_law_completion_request,
)


_UNCERTAINTY_KINDS = frozenset({
    SignalKind.ERROR.value, SignalKind.NOT_FOUND.value,
    SignalKind.INCONSISTENT.value, SignalKind.INCOMPLETE.value,
    SignalKind.UNKNOWN.value, SignalKind.AMBIGUOUS.value,
})
_EV_CELL_TYPE = "ccn.primitives.ev.Ev"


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
    trusted_law_status_source_id: str | None = None
    law_request_target: str | None = None
    initial_persistent_state: tuple = field(init=False, default=())
    initial_transient_state: tuple = field(init=False, default=())

    def __post_init__(self) -> None:
        if not isinstance(self.cell_id, str) or not self.cell_id:
            raise ValueError("cell_id must be a non-empty string")
        if self.output_target is not None and (not isinstance(self.output_target, str) or not self.output_target):
            raise ValueError("output_target must be a non-empty string or None")
        if not isinstance(self.require_law_version, bool):
            raise ValueError("require_law_version must be a bool")
        if self.require_law_version and (
                not isinstance(self.trusted_law_status_source_id, str)
                or not self.trusted_law_status_source_id):
            raise ValueError("Law-version gates require a trusted status source cell ID")
        if self.law_request_target is not None and (
                not isinstance(self.law_request_target, str) or not self.law_request_target):
            raise ValueError("law_request_target must be a non-empty cell ID or None")

    @property
    def target(self) -> str:
        return self.output_target or self.cell_id

    def step(self, packets, transient_state, persistent_state, operation_budget):
        state = transient_state or ((), (), -1, int(LawGateStatus.UNAVAILABLE), "", "", ())
        if len(state) == 2:
            rules_state, pending_state = state
            current_law_version = -1
            current_law_status = int(LawGateStatus.UNAVAILABLE)
            law_id, policy_digest, excluded_keys = "", "", ()
        elif len(state) == 4:
            rules_state, pending_state, current_law_version, current_law_status = state
            law_id, policy_digest, excluded_keys = "", "", ()
        else:
            (rules_state, pending_state, current_law_version, current_law_status,
             law_id, policy_digest, excluded_keys) = state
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

        status_packets = [packet for packet in packets
                          if packet.kind == SignalKind.LAW_STATUS.value]
        invalid_statuses = []
        if self.require_law_version:
            for packet in status_packets:
                try:
                    (update_version, update_status, update_law_id,
                     update_digest, update_excluded) = decode_law_status_context(packet.payload)
                except (TypeError, ValueError, IndexError):
                    invalid_statuses.append(packet)
                    continue
                trusted = (
                    packet.source == self.trusted_law_status_source_id
                    and packet.source_type == _EV_CELL_TYPE
                    and packet.source is not None
                    and packet.source_tick is not None
                    and packet.emission_index is not None
                    and packet.provenance
                    and packet.provenance[-1] == packet.source
                    and _EV_CELL_TYPE in packet.provenance_types
                )
                if not trusted:
                    invalid_statuses.append(packet)
                elif not packet.episode_incomplete and update_version > current_law_version:
                    current_law_version = update_version
                    current_law_status = int(update_status)
                    law_id, policy_digest, excluded_keys = (
                        update_law_id, update_digest, update_excluded,
                    )

        data = tuple(packet for packet in packets if packet.kind not in (
            SignalKind.GATE_REQUEST.value, SignalKind.LAW_STATUS.value,
        ))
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
                              (tuple(sorted(rules.items())), tuple(pending_state),
                               current_law_version, current_law_status, law_id,
                               policy_digest, excluded_keys),
                              packet_causes=tuple(causes))

        pending = list(pending_state)
        pending.extend(packet for packet in data
                       if packet.kind not in _UNCERTAINTY_KINDS)
        active_rules = tuple(sorted(rules.items()))
        required = max(1, len(packets) + len(pending) * max(1, len(active_rules)) + len(malformed))
        if required > operation_budget:
            return CellResult((), max(1, len(packets)), transient_state,
                              budget_exhausted=True, required_operations=required)

        outputs = [Packet(self.cell_id, self.target, SignalKind.ERROR.value,
                          (SignalErrorCode.MALFORMED_GATE_REQUEST.value,))
                   for _ in malformed]
        outputs.extend(Packet(
            self.cell_id, self.target, SignalKind.ERROR.value,
            (SignalErrorCode.MALFORMED_LAW_STATUS.value,),
        ) for _ in invalid_statuses)
        causes = [(packet,) for packet in malformed]
        causes.extend((packet,) for packet in invalid_statuses)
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
                    if inner_kind == SignalKind.LAW_COMPLETE_REQUEST.value:
                        valid_request = (
                            current_law_status == int(LawGateStatus.ACCEPTED)
                            and requested_version in (0, current_law_version)
                            and self.law_request_target is not None
                            and len(inner_payload) == 3
                        )
                        if valid_request:
                            try:
                                payload = encode_law_completion_request(
                                    current_law_version, law_id, policy_digest,
                                    excluded_keys, *inner_payload,
                                )
                            except (TypeError, ValueError, IndexError):
                                valid_request = False
                        if valid_request and matches:
                            outputs.append(Packet(
                                self.cell_id, self.law_request_target,
                                SignalKind.LAW_COMPLETE_REQUEST.value, payload,
                            ))
                            causes.append((packet,))
                        else:
                            gate_id = matches[0] if matches else (active_rules[0][0] if active_rules else 0)
                            outputs.append(Packet(
                                self.cell_id, self.target, SignalKind.GATE_CLOSED.value,
                                (gate_id, kind_code),
                            ))
                            causes.append((packet,))
                        continue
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
                if self.require_law_version and packet.kind == SignalKind.LAW_PROOF.value:
                    try:
                        proof_law_id, proof_version, proof_digest, *_ = decode_law_proof(packet.payload)
                    except (TypeError, ValueError, IndexError):
                        proof_law_id, proof_version, proof_digest = "", -1, ""
                    kind_code = _SIGNAL_KIND_CODES[SignalKind.LAW_PROOF.value]
                    matches = [gate_id for gate_id, allowed in active_rules
                               if allowed == kind_code]
                    if (current_law_status == int(LawGateStatus.ACCEPTED)
                            and proof_version == current_law_version
                            and proof_law_id == law_id
                            and proof_digest == policy_digest and matches):
                        outputs.append(Packet(self.cell_id, self.target, packet.kind, packet.payload))
                        causes.append((packet,))
                        outputs.append(Packet(self.cell_id, self.target,
                                              SignalKind.GATE_OPEN.value,
                                              (matches[0], kind_code)))
                        causes.append((packet,))
                    else:
                        outputs.append(Packet(self.cell_id, self.target,
                                              SignalKind.GATE_CLOSED.value,
                                              (matches[0] if matches else 0, kind_code)))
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
                          (active_rules, new_pending, current_law_version,
                           current_law_status, law_id, policy_digest,
                           excluded_keys), packet_causes=tuple(causes))

    def learn(self, feedback, persistent_state, operation_budget):
        return CellResult((), max(1, len(feedback)), persistent_state)
