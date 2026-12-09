"""Compose values by applying an explicitly supplied grammar."""
from dataclasses import dataclass, field

from ccn.engine import CellResult, Packet
from .signals import (
    ComposeRequest, SignalErrorCode, SignalKind, Variable,
    _EVIDENCE_KINDS, _EVIDENCE_KINDS_BY_ID, decode_compose_request,
    encode_compose_request, encode_composition_proof,
)


@dataclass(frozen=True, slots=True)
class Cp:
    """Substitute supplied bindings into supplied grammar terms; discover no rules."""

    output_kinds = frozenset({
        SignalKind.COMPOSITION.value, SignalKind.ERROR.value, SignalKind.INCOMPLETE.value,
        SignalKind.SYMBOL.value, SignalKind.MATCH.value, SignalKind.FACT.value,
        SignalKind.FACT_CONFLICT.value, SignalKind.NOT_FOUND.value,
        SignalKind.INCONSISTENT.value, SignalKind.AMBIGUOUS.value,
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
        # Transient state retains premises and pending supplied or chain
        # requests for this episode only.
        state = transient_state or ((), (), ())
        if len(state) == 2:  # snapshots created by the original M3 contract
            cached_premises, pending_requests = state
            pending_chains = ()
        else:
            cached_premises, pending_requests, pending_chains = state
        premise_packets = {
            (_EVIDENCE_KINDS[packet.kind], packet.payload): True
            for packet in packets if packet.kind in _EVIDENCE_KINDS
            and packet.kind in {
                SignalKind.SYMBOL.value, SignalKind.MATCH.value,
                SignalKind.FACT.value, SignalKind.FACT_CONFLICT.value,
                SignalKind.COMPOSITION.value,
            }
        }
        for record in cached_premises:
            premise_packets.setdefault((record[0], record[1]), True)
        requests = [decode_compose_request(payload) for payload in pending_requests]
        chain_requests = list(pending_chains)
        invalid = 0
        for packet in packets:
            if packet.kind != SignalKind.COMPOSE_REQUEST.value:
                if packet.kind == SignalKind.CHAIN_REQUEST.value:
                    # A chain request supplies its key stride and predicate
                    # sequence. Cp knows no alphabet size or key encoding.
                    if (3 <= len(packet.payload) <= 9
                            and all(isinstance(value, int) and not isinstance(value, bool)
                                    and value >= 0 for value in packet.payload)
                            and packet.payload[0] > 0):
                        chain_requests.append(packet.payload)
                    else:
                        invalid += 1
                continue
            try:
                requests.append(decode_compose_request(packet.payload))
            except (TypeError, ValueError, IndexError):
                invalid += 1
        chain_cost = sum((len(request) - 2) + len(premise_packets)
                         for request in chain_requests)
        required = max(1, len(packets) + len(premise_packets) + sum(
            len(request.terms) + len(request.bindings)
            + sum(1 + len(values) for _, values in request.premises)
            for request in requests
        ) + chain_cost + invalid)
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
            SignalKind.AMBIGUOUS.value,
        }
        outputs.extend(
            Packet(self.cell_id, self.target, packet.kind, packet.payload)
            for packet in packets
            if packet.kind in forward_kinds
        )
        cached_facts = {}
        for (kind_code, values), _ in premise_packets.items():
            if kind_code == _EVIDENCE_KINDS[SignalKind.FACT.value] and len(values) == 2:
                cached_facts.setdefault(values[0], set()).add(values[1])
        unresolved_chains = []
        chain_premises = []
        for chain_request in chain_requests:
            key_stride, *predicates = chain_request
            current = predicates[0]
            used_facts = []
            unresolved = False
            ambiguous = False
            for next_predicate in predicates[1:]:
                fact_key = current * key_stride + next_predicate
                values = cached_facts.get(fact_key, set())
                if len(values) != 1:
                    unresolved = True
                    ambiguous = len(values) > 1
                    break
                result = next(iter(values))
                used_facts.append((fact_key, result))
                current = result
            if unresolved:
                unresolved_chains.append(chain_request)
                if ambiguous:
                    outputs.append(Packet(self.cell_id, self.target,
                                          SignalKind.AMBIGUOUS.value))
                continue
            premises = tuple((3, fact) for fact in used_facts)
            outputs.append(Packet(
                self.cell_id, self.target, SignalKind.COMPOSITION.value,
                encode_composition_proof((current,), premises),
            ))
            chain_premises.extend(premises)
        completed = []
        deferred = []
        for request in requests:
            bindings = dict(request.bindings)
            premise_values = {value for _, values in request.premises for value in values}
            used_values = {
                bindings[term.index] for term in request.terms
                if isinstance(term, Variable) and term.index in bindings
            }
            if (any(isinstance(term, Variable) and term.index not in bindings
                    for term in request.terms)
                    or not used_values.issubset(premise_values)):
                outputs.append(Packet(self.cell_id, self.target, SignalKind.ERROR.value,
                                      (SignalErrorCode.MALFORMED_COMPOSE_REQUEST.value,)))
                continue
            if any(premise not in premise_packets for premise in request.premises):
                deferred.append(encode_compose_request(request))
                continue
            completed.extend(request.premises)
            values = tuple(bindings[term.index] if isinstance(term, Variable) else term
                           for term in request.terms)
            outputs.append(Packet(self.cell_id, self.target, SignalKind.COMPOSITION.value,
                                  encode_composition_proof(values, request.premises)))
        # Re-send prior episode premises when needed so In/Ev see the same
        # evidence that justified the proof, regardless of arrival order.
        emitted_evidence = {
            (packet.kind, packet.payload) for packet in packets
            if packet.kind in _EVIDENCE_KINDS
        }
        for premise in completed:
            key = (_EVIDENCE_KINDS_BY_ID[premise[0]], premise[1])
            if key not in emitted_evidence:
                outputs.append(Packet(self.cell_id, self.target, key[0], key[1]))
                emitted_evidence.add(key)
        for premise in chain_premises:
            key = (_EVIDENCE_KINDS_BY_ID[premise[0]], premise[1])
            if key not in emitted_evidence:
                outputs.append(Packet(self.cell_id, self.target, key[0], key[1]))
                emitted_evidence.add(key)
        operations = max(required, len(outputs))
        if operations > operation_budget:
            return CellResult((), max(1, len(packets)), transient_state,
                              budget_exhausted=True, required_operations=operations)
        new_premises = tuple(sorted(premise_packets))
        return CellResult(tuple(outputs), operations,
                          (new_premises, tuple(deferred), tuple(unresolved_chains)))

    def learn(self, feedback, persistent_state, operation_budget):
        return CellResult((), max(1, len(feedback)), persistent_state)
