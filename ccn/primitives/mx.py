"""Pattern matcher that returns every candidate binding without selecting one."""
from dataclasses import dataclass, field

from ccn.engine import CellResult, Packet
from .signals import (
    MatchRequest,
    SignalErrorCode,
    SignalKind,
    Variable,
    decode_match_request,
    encode_match,
)


@dataclass(frozen=True, slots=True)
class Mx:
    output_kinds = frozenset({
        SignalKind.MATCH.value, SignalKind.ERROR.value, SignalKind.INCOMPLETE.value,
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
        requests = []
        invalid_packets = []
        for packet in packets:
            if packet.kind != SignalKind.MATCH_REQUEST.value:
                continue
            try:
                requests.append((decode_match_request(packet.payload), packet))
            except (TypeError, ValueError, IndexError):
                invalid_packets.append(packet)
        required_operations = len(packets) + sum(
            len(request.candidates) * max(1, len(request.pattern.terms))
            for request, _ in requests
        )
        required_operations += len(invalid_packets)
        required_operations = max(1, required_operations)
        if required_operations > operation_budget:
            return CellResult(
                (), max(1, len(packets)), transient_state,
                budget_exhausted=True, required_operations=required_operations,
            )
        if any(packet.episode_incomplete for packet in packets):
            affected = tuple(packet for packet in packets if packet.episode_incomplete)
            return CellResult((Packet(self.cell_id, self.target, SignalKind.INCOMPLETE.value),),
                              max(required_operations, 1), transient_state,
                              packet_causes=(affected,))

        outputs = []
        outputs.extend(
            Packet(self.cell_id, self.target, SignalKind.ERROR.value,
                   (SignalErrorCode.MALFORMED_MATCH_REQUEST.value,))
            for _ in invalid_packets
        )
        causes = [(packet,) for packet in invalid_packets]
        for request, source_packet in requests:
            matches = self._match_request(request)
            outputs.extend(matches)
            causes.extend((source_packet,) for _ in matches)
        operations = max(required_operations, len(outputs))
        if operations > operation_budget:
            return CellResult((), max(1, len(packets)), transient_state,
                              budget_exhausted=True, required_operations=operations)
        return CellResult(tuple(outputs), operations, transient_state,
                          packet_causes=tuple(causes))

    def _match_request(self, request: MatchRequest) -> tuple[Packet, ...]:
        matches = []
        for candidate in request.candidates:
            if len(candidate.values) != len(request.pattern.terms):
                continue
            bindings: dict[int, int] = {}
            matched = True
            for term, value in zip(request.pattern.terms, candidate.values):
                if isinstance(term, Variable):
                    previous = bindings.get(term.index)
                    if previous is not None and previous != value:
                        matched = False
                        break
                    bindings[term.index] = value
                elif term != value:
                    matched = False
                    break
            if matched:
                encoded = encode_match(candidate.candidate_id, tuple(sorted(bindings.items())))
                matches.append(Packet(
                    self.cell_id, self.target, SignalKind.MATCH.value, encoded
                ))
        return tuple(matches)

    def learn(self, feedback, persistent_state, operation_budget):
        return CellResult((), max(1, len(feedback)), persistent_state)
