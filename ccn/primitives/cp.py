"""Compose values by applying an explicitly supplied grammar."""
from dataclasses import dataclass, field

from ccn.engine import CellResult, Packet
from .signals import (
    ComposeRequest, SignalErrorCode, SignalKind, Variable,
    _EVIDENCE_KINDS, _EVIDENCE_KINDS_BY_ID, decode_compose_request,
    decode_law_completion_request, encode_compose_request,
    encode_composition_proof, encode_law_proof, fact_identifier, pair_key,
)
from .law import LAW_ID


class _SearchBudgetExceeded(Exception):
    pass


def _associative_completions(facts, domain_size, target, budget, candidates=None):
    """Return target values compatible with an associative completion.

    Stops after the second supported value (enough for AMBIGUOUS). ``candidates``
    restricts the values tried (default: all), for split-search runs.
    """
    operations = 0

    def charge(amount=1):
        nonlocal operations
        operations += amount
        if operations > budget:
            raise _SearchBudgetExceeded

    span = range(domain_size)
    all_triples = [(a, b, c) for a in span for b in span for c in span]

    def affected(key):
        # Every triple whose check reads ``key``: as (a, b), as (b, c), or as
        # the left (x, c) / right (a, y) cell it narrows. The two last groups
        # are enumerated in full; the check skips non-singleton premises.
        u, v = key
        found = {(u, v, c) for c in span}
        found.update((a, u, v) for a in span)
        found.update((a, b, v) for a in span for b in span)
        found.update((u, b, c) for b in span for c in span)
        return found

    def propagate(domains, dirty=None):
        """Incremental arc consistency to the same fixpoint as full sweeps.

        The narrowing operator is monotone, so re-checking only triples that
        read a changed domain reaches the same fixpoint (and the same
        contradiction verdict) as repeated sweeps over all triples. Each triple
        examined is charged one operation, as before.
        """
        pending = set(all_triples) if dirty is None else set().union(
            *(affected(key) for key in dirty))
        while pending:
            a, b, c = pending.pop()
            charge()
            if len(domains[a, b]) != 1 or len(domains[b, c]) != 1:
                continue
            x = next(iter(domains[a, b]))
            y = next(iter(domains[b, c]))
            left, right = (x, c), (a, y)
            common = domains[left] & domains[right]
            if not common:
                return False
            for key in (left, right):
                if domains[key] != common:
                    domains[key] = set(common)
                    pending |= affected(key)
        return True

    def witness(domains, dirty=None):
        charge()
        if not propagate(domains, dirty):
            return False
        choices = [key for key, values in domains.items() if len(values) > 1]
        if not choices:
            return True
        # Most constrained first; ties go to the key with the most fixed
        # entries in its row and column (search order only, not results).
        def degree(item):
            a, b = item
            return sum(len(domains[a, k]) == 1 for k in span) + sum(
                len(domains[k, b]) == 1 for k in span)
        key = min(choices, key=lambda item: (len(domains[item]), -degree(item), item))
        for value in sorted(domains[key]):
            child = {item: set(values) for item, values in domains.items()}
            child[key] = {value}
            # The parent is at a propagation fixpoint; only ``key`` changed.
            if witness(child, (key,)):
                return True
        return False

    completions = []
    trace = []
    base = {(a, b): set(range(domain_size))
            for a in range(domain_size) for b in range(domain_size)}
    for key, value in facts.items():
        base[key] = {value}
    for candidate in (range(domain_size) if candidates is None else candidates):
        before = operations
        domains = {key: set(values) for key, values in base.items()}
        domains[target] = {candidate}
        result = witness(domains)
        trace.append((candidate, operations - before, int(result)))
        if result:
            completions.append(candidate)
            if len(completions) > 1:
                # Two supported values already make the query AMBIGUOUS; Cp
                # emits no proof (and so no trace) for an ambiguous result.
                break
    return tuple(completions), tuple(trace), operations


@dataclass(frozen=True, slots=True)
class Cp:
    """Substitute supplied bindings into supplied grammar terms; discover no rules."""

    output_kinds = frozenset({
        SignalKind.COMPOSITION.value, SignalKind.ERROR.value, SignalKind.INCOMPLETE.value,
        SignalKind.SYMBOL.value, SignalKind.MATCH.value, SignalKind.FACT.value,
        SignalKind.FACT_CONFLICT.value, SignalKind.NOT_FOUND.value,
        SignalKind.INCONSISTENT.value, SignalKind.AMBIGUOUS.value,
        SignalKind.LAW_PROOF.value, SignalKind.UNKNOWN.value,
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
        state = transient_state or ((), (), (), ())
        if len(state) == 2:  # snapshots created by the original M3 contract
            cached_premises, pending_requests = state
            pending_chains = ()
            cached_fact_packets = ()
        elif len(state) == 3:
            cached_premises, pending_requests, pending_chains = state
            cached_fact_packets = ()
        else:
            cached_premises, pending_requests, pending_chains, cached_fact_packets = state
        fact_packets = list(cached_fact_packets)
        fact_packets.extend(packet for packet in packets
                            if packet.kind == SignalKind.FACT.value
                            and len(packet.payload) == 2)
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
        law_requests = [packet for packet in packets
                        if packet.kind == SignalKind.LAW_COMPLETE_REQUEST.value]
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
        specific_causes = {}
        # Carry all observed evidence and upstream failures into In.
        forward_kinds = {
            SignalKind.SYMBOL.value, SignalKind.MATCH.value, SignalKind.FACT.value,
            SignalKind.FACT_CONFLICT.value, SignalKind.INCONSISTENT.value,
            SignalKind.ERROR.value, SignalKind.NOT_FOUND.value,
            SignalKind.AMBIGUOUS.value,
        }
        for packet in packets:
            if packet.kind in forward_kinds:
                forwarded = Packet(self.cell_id, self.target, packet.kind, packet.payload)
                outputs.append(forwarded)
                specific_causes[id(forwarded)] = (packet,)
        search_operations_total = 0
        if law_requests:
            if any(packet.kind == SignalKind.AMBIGUOUS.value for packet in packets):
                outcome = Packet(self.cell_id, self.target, SignalKind.AMBIGUOUS.value)
                outputs.append(outcome)
                specific_causes[id(outcome)] = tuple((*fact_packets, *law_requests))
            else:
                for request_packet in law_requests:
                    try:
                        (version, law_id, policy_digest, excluded_keys,
                         domain_size, query_a, query_b) = decode_law_completion_request(
                             request_packet.payload,
                         )
                    except (TypeError, ValueError, IndexError):
                        outcome = Packet(self.cell_id, self.target, SignalKind.ERROR.value,
                                         (SignalErrorCode.MALFORMED_LAW_BACKED.value,))
                        outputs.append(outcome)
                        specific_causes[id(outcome)] = (request_packet,)
                        continue
                    if law_id != LAW_ID:
                        outcome = Packet(self.cell_id, self.target, SignalKind.UNKNOWN.value)
                        outputs.append(outcome)
                        specific_causes[id(outcome)] = (request_packet,)
                        continue
                    excluded = set(excluded_keys)
                    table = {}
                    table_identifiers = {}
                    invalid_keys = set()
                    excluded_encoded = {
                        pair_key(a, b, domain_size) for a, b in excluded
                    }
                    for fact_packet in fact_packets:
                        key, value = fact_packet.payload
                        if key in excluded_encoded:
                            continue
                        if (fact_packet.source is None or fact_packet.source_type is None
                                or fact_packet.source_tick is None
                                or fact_packet.emission_index is None
                                or not fact_packet.provenance
                                or not fact_packet.provenance_types
                                or fact_packet.provenance[-1] != fact_packet.source
                                or fact_packet.provenance_types[-1] != fact_packet.source_type):
                            continue
                        pair = divmod(key, domain_size)
                        if any(part >= domain_size for part in pair) or value >= domain_size:
                            continue
                        if pair in invalid_keys:
                            continue
                        if pair in table and table[pair] != value:
                            table.pop(pair, None)
                            table_identifiers.pop(pair, None)
                            invalid_keys.add(pair)
                            continue
                        table[pair] = value
                        root_id = fact_packet.provenance[0]
                        root_type = fact_packet.provenance_types[0]
                        table_identifiers.setdefault(pair, set()).add(
                            fact_identifier(key, value, root_id, root_type)
                        )
                    identifiers = set().union(*table_identifiers.values()) if table_identifiers else set()
                    if len(table) == 0:
                        outcome = Packet(self.cell_id, self.target, SignalKind.UNKNOWN.value)
                        outputs.append(outcome)
                        specific_causes[id(outcome)] = tuple((*fact_packets, request_packet))
                        continue
                    base_operations = required + len(table)
                    budget = max(
                        0, operation_budget - base_operations - search_operations_total,
                    )
                    try:
                        values, trace, search_operations = _associative_completions(
                            table, domain_size, (query_a, query_b), budget,
                        )
                    except _SearchBudgetExceeded:
                        return CellResult((), max(1, len(packets)), transient_state,
                                          budget_exhausted=True,
                                          required_operations=operation_budget + 1)
                    if base_operations + search_operations > operation_budget:
                        return CellResult((), max(1, len(packets)), transient_state,
                                          budget_exhausted=True,
                                          required_operations=base_operations + search_operations)
                    search_operations_total += search_operations
                    if len(values) == 0:
                        outcome = Packet(self.cell_id, self.target,
                                         SignalKind.INCONSISTENT.value)
                        outputs.append(outcome)
                        specific_causes[id(outcome)] = tuple((*fact_packets, request_packet))
                    elif len(values) > 1:
                        outcome = Packet(self.cell_id, self.target,
                                         SignalKind.AMBIGUOUS.value)
                        outputs.append(outcome)
                        specific_causes[id(outcome)] = tuple((*fact_packets, request_packet))
                    else:
                        proof = encode_law_proof(
                            law_id, version, policy_digest, values[0],
                            tuple(sorted(identifiers)), trace,
                        )
                        outcome = Packet(self.cell_id, self.target,
                                         SignalKind.LAW_PROOF.value, proof)
                        outputs.append(outcome)
                        specific_causes[id(outcome)] = tuple((*fact_packets, request_packet))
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
        operations = max(required + search_operations_total, len(outputs))
        if operations > operation_budget:
            return CellResult((), max(1, len(packets)), transient_state,
                              budget_exhausted=True, required_operations=operations)
        new_premises = tuple(sorted(premise_packets))
        new_fact_packets = tuple({
            (packet.source, packet.source_type, packet.source_tick,
             packet.emission_index, packet.payload): packet
            for packet in fact_packets
        }.values())
        packet_causes = tuple(
            specific_causes.get(id(packet), ()) for packet in outputs
        )
        return CellResult(tuple(outputs), operations,
                          (new_premises, tuple(deferred), tuple(unresolved_chains),
                          new_fact_packets), packet_causes=packet_causes)

    def learn(self, feedback, persistent_state, operation_budget):
        return CellResult((), max(1, len(feedback)), persistent_state)
