"""Compose values by applying an explicitly supplied grammar."""
from dataclasses import dataclass, field

from ccn.engine import CellResult, Packet
from .signals import (
    ComposeRequest, SignalErrorCode, SignalKind, Variable,
    _EVIDENCE_KINDS, decode_compose_request, encode_composition_proof,
)


@dataclass(frozen=True, slots=True)
class Cp:
    """Substitute supplied bindings into supplied grammar terms; discover no rules."""

    output_kinds = frozenset({
        SignalKind.COMPOSITION.value, SignalKind.ERROR.value, SignalKind.INCOMPLETE.value,
        SignalKind.SYMBOL.value, SignalKind.MATCH.value, SignalKind.FACT.value,
        SignalKind.FACT_CONFLICT.value, SignalKind.NOT_FOUND.value,
        SignalKind.INCONSISTENT.value,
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
        requests: list[ComposeRequest] = []
        available_premises = {
            (_EVIDENCE_KINDS[packet.kind], packet.payload)
            for packet in packets if packet.kind in _EVIDENCE_KINDS
        }
        invalid = 0
        for packet in packets:
            if packet.kind != SignalKind.COMPOSE_REQUEST.value:
                continue
            try:
                requests.append(decode_compose_request(packet.payload))
            except (TypeError, ValueError, IndexError):
                invalid += 1
        required = max(1, len(packets) + sum(
            len(request.terms) + len(request.bindings)
            + sum(1 + len(values) for _, values in request.premises)
            for request in requests
        ) + invalid)
        if required > operation_budget:
            return CellResult((), max(1, len(packets)), transient_state,
                              budget_exhausted=True, required_operations=required)
        outputs = [Packet(self.cell_id, self.target, SignalKind.ERROR.value,
                          (SignalErrorCode.MALFORMED_COMPOSE_REQUEST.value,))
                   for _ in range(invalid)]
        # Carry all observed evidence and upstream failures into In.
        forward_kinds = {
            SignalKind.SYMBOL.value, SignalKind.MATCH.value, SignalKind.FACT.value,
            SignalKind.FACT_CONFLICT.value, SignalKind.INCONSISTENT.value,
            SignalKind.ERROR.value, SignalKind.NOT_FOUND.value,
        }
        outputs.extend(
            Packet(self.cell_id, self.target, packet.kind, packet.payload)
            for packet in packets
            if packet.kind in forward_kinds
        )
        for request in requests:
            bindings = dict(request.bindings)
            premise_values = {value for _, values in request.premises for value in values}
            used_values = {
                bindings[term.index] for term in request.terms
                if isinstance(term, Variable) and term.index in bindings
            }
            if (any(isinstance(term, Variable) and term.index not in bindings
                    for term in request.terms)
                    or any(premise not in available_premises for premise in request.premises)
                    or not used_values.issubset(premise_values)):
                outputs.append(Packet(self.cell_id, self.target, SignalKind.ERROR.value,
                                      (SignalErrorCode.MALFORMED_COMPOSE_REQUEST.value,)))
                continue
            values = tuple(bindings[term.index] if isinstance(term, Variable) else term
                           for term in request.terms)
            outputs.append(Packet(self.cell_id, self.target, SignalKind.COMPOSITION.value,
                                  encode_composition_proof(values, request.premises)))
        operations = max(required, len(outputs))
        if operations > operation_budget:
            return CellResult((), max(1, len(packets)), transient_state,
                              budget_exhausted=True, required_operations=operations)
        return CellResult(tuple(outputs), operations, transient_state)

    def learn(self, feedback, persistent_state, operation_budget):
        return CellResult((), max(1, len(feedback)), persistent_state)
