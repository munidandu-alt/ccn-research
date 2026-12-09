"""Bounded fact store with explicit conflicts and feedback-only promotion."""
from dataclasses import dataclass, field

from ccn.engine import CellResult, Packet
from .signals import SignalKind, decode_fact

FactState = tuple[tuple[int, int], ...]


@dataclass(frozen=True, slots=True)
class St:
    output_kinds = frozenset({
        SignalKind.FACT.value, SignalKind.FACT_CONFLICT.value, SignalKind.STORE_FULL.value,
        SignalKind.NOT_FOUND.value, SignalKind.INCOMPLETE.value,
    })

    cell_id: str
    output_target: str | None = None
    capacity: int = 256
    initial_persistent_state: FactState = field(init=False, default=())
    initial_transient_state: FactState = field(init=False, default=())

    def __post_init__(self) -> None:
        if not isinstance(self.cell_id, str) or not self.cell_id:
            raise ValueError("cell_id must be a non-empty string")
        if self.output_target is not None and (not isinstance(self.output_target, str) or not self.output_target):
            raise ValueError("output_target must be a non-empty string or None")
        if not isinstance(self.capacity, int) or isinstance(self.capacity, bool) or self.capacity < 1:
            raise ValueError("capacity must be a positive integer")

    @property
    def target(self) -> str:
        return self.output_target or self.cell_id

    def step(self, packets, transient_state, persistent_state, operation_budget):
        facts = set(transient_state)
        persistent = set(persistent_state)
        incoming_facts = sorted({
            decode_fact(packet.payload)
            for packet in packets
            if packet.kind == SignalKind.FACT.value
        })
        incomplete = any(packet.episode_incomplete for packet in packets)
        outputs = []
        for fact in incoming_facts:
            if fact in facts or fact in persistent:
                continue
            if len(facts | persistent) >= self.capacity:
                if not incomplete:
                    outputs.append(Packet(
                        self.cell_id, self.target, SignalKind.STORE_FULL.value, fact
                    ))
            else:
                facts.add(fact)

        query_keys = [
            packet.payload[0]
            for packet in packets
            if packet.kind == SignalKind.FACT_QUERY.value
            and len(packet.payload) == 1
            and packet.payload[0] >= 0
        ]
        available = sorted(facts | persistent)
        scan_operations = len(available) * len(query_keys)
        operations = max(1, len(packets) + scan_operations)
        if operations > operation_budget:
            return CellResult(
                (), max(1, len(packets)), transient_state,
                budget_exhausted=True, required_operations=operations,
            )

        if incomplete:
            outputs = [Packet(self.cell_id, self.target, SignalKind.INCOMPLETE.value)]
        else:
            for key in query_keys:
                matches = tuple((fact_key, value) for fact_key, value in available if fact_key == key)
                outputs.extend(
                    Packet(self.cell_id, self.target, SignalKind.FACT.value, fact)
                    for fact in matches
                )
                distinct_values = {value for _, value in matches}
                if len(distinct_values) > 1:
                    outputs.append(Packet(
                        self.cell_id, self.target, SignalKind.FACT_CONFLICT.value,
                        (key, len(distinct_values)),
                    ))
                elif not matches:
                    outputs.append(Packet(
                        self.cell_id, self.target, SignalKind.NOT_FOUND.value, (key,),
                    ))
        operations = max(operations, len(outputs))
        if operations > operation_budget:
            return CellResult((), max(1, len(packets)), transient_state,
                              budget_exhausted=True, required_operations=operations)
        return CellResult(
            tuple(outputs), operations, tuple(sorted(facts))
        )

    def learn(self, feedback, persistent_state, operation_budget):
        if any(packet.episode_incomplete for packet in feedback):
            return CellResult((), max(1, len(feedback)), persistent_state)
        eligibility = feedback[0].eligibility_state if feedback else ()
        received = set(eligibility)
        persistent = set(persistent_state)
        promotions = sorted({
            decode_fact(packet.payload)
            for packet in feedback
            if packet.kind == SignalKind.FACT_PROMOTION.value
        })
        for fact in promotions:
            if fact in received and fact not in persistent and len(persistent | received) <= self.capacity:
                persistent.add(fact)
        return CellResult((), max(1, len(feedback)), tuple(sorted(persistent)))
