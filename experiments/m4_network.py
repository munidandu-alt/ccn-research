"""M4 CCN-µ benchmark adapter and four-lane engine graph.

This harness gives Store only presented observations. It passes a retrieved
fact to Cp with an explicit one-premise identity grammar; it does not infer
missing table entries or apply an algebraic prior.
"""
from dataclasses import dataclass, field, fields, is_dataclass
from collections import Counter
from hashlib import sha256
import json
from time import perf_counter

from ccn.engine import CellResult, Engine, Packet, RunStatus
from ccn.primitives import Cp, En, Ev, Gt, In, Mx, Rg, St
from ccn.primitives.signals import (
    Candidate, ComposeRequest, MatchRequest, Pattern, SignalErrorCode, SignalKind, Variable,
    decode_fact, encode_compose_request, encode_gate_request,
    encode_law_backed, encode_law_observation, encode_match_request,
    pair_key,
)
from ccn.types import PairPrediction, PredictionStatus as S


@dataclass(frozen=True, slots=True)
class _ResultSink:
    cell_id: str = "m4-result"
    initial_persistent_state: tuple = field(init=False, default=())
    initial_transient_state: tuple = field(init=False, default=())

    def step(self, packets, transient_state, persistent_state, operation_budget):
        records = tuple((p.kind, p.payload, p.source, p.source_tick) for p in packets)
        return CellResult((), max(1, len(packets)), transient_state + records)

    def learn(self, feedback, persistent_state, operation_budget):
        return CellResult((), max(1, len(feedback)), persistent_state)


@dataclass(frozen=True, slots=True)
class M4Store(St):
    """M4 St adapter with observed-value support counts and query routing.

    It stores only presented FACT packets. On FACT_QUERY it resolves support
    from its immutable state and emits the fact, an explicit Cp request, and
    an Mx candidate request derived from that retrieved state.
    """

    output_kinds = frozenset({
        SignalKind.FACT.value, SignalKind.NOT_FOUND.value,
        SignalKind.AMBIGUOUS.value, SignalKind.ERROR.value,
        SignalKind.INCOMPLETE.value, SignalKind.COMPOSE_REQUEST.value,
        SignalKind.STORE_FULL.value, SignalKind.MATCH_REQUEST.value, SignalKind.CHAIN_REQUEST.value,
        SignalKind.FACT_QUERY.value,
    })

    matcher_target: str = ""
    direct_result_target: str = ""
    chain_target: str = "cp0"
    store_shards: tuple[str, ...] = tuple(f"st{i}" for i in range(8))
    law_evidence_resolution: bool = False
    initial_persistent_state: tuple = field(init=False, default=())
    initial_transient_state: tuple = field(init=False, default=())

    def __post_init__(self):
        St.__post_init__(self)
        if not isinstance(self.matcher_target, str) or not self.matcher_target:
            raise ValueError("matcher_target must be a non-empty cell ID")
        if not isinstance(self.direct_result_target, str) or not self.direct_result_target:
            raise ValueError("direct_result_target must be a non-empty cell ID")

    def step(self, packets, transient_state, persistent_state, operation_budget):
        transient = Counter({(key, value): count for key, value, count in transient_state})
        persistent = Counter({(key, value): count for key, value, count in persistent_state})
        facts = []
        queries = []
        errors = []
        for packet in packets:
            if packet.kind == SignalKind.FACT.value:
                try:
                    facts.append((decode_fact(packet.payload), packet))
                except (TypeError, ValueError, IndexError):
                    errors.append(packet)
            elif packet.kind == SignalKind.FACT_QUERY.value:
                if not packet.payload:
                    queries.append((None, 3, None, packet))
                elif len(packet.payload) == 1:
                    queries.append((packet.payload[0], 0, None, packet))
                elif len(packet.payload) == 3 and packet.payload[1] == 1:
                    queries.append((packet.payload[0], 1, packet.payload[2], packet))
                elif len(packet.payload) == 2 and packet.payload[1] == 2:
                    queries.append((packet.payload[0], 2, None, packet))
                else:
                    errors.append(packet)
        overflow = []
        for fact, source_packet in facts:
            if fact in transient or fact in persistent:
                transient[fact] += 1
            elif len(transient) + len(persistent) < self.capacity:
                transient[fact] += 1
            else:
                overflow.append((fact, source_packet))
        incomplete_packets = tuple(packet for packet in packets if packet.episode_incomplete)
        outputs = []
        causes = []
        for packet in errors:
            outputs.append(Packet(self.cell_id, self.target, SignalKind.ERROR.value,
                                 (SignalErrorCode.INVALID_ENTITY.value,)))
            causes.append((packet,))
        for fact, source_packet in overflow:
            outputs.append(Packet(self.cell_id, self.target, SignalKind.STORE_FULL.value, fact))
            causes.append((source_packet,))
        if incomplete_packets:
            outputs.append(Packet(self.cell_id, self.target, SignalKind.INCOMPLETE.value))
            causes.append((incomplete_packets[0],))
        else:
            support = persistent + transient
            for key, query_mode, next_operand, query_packet in queries:
                if query_mode == 3:
                    keys = sorted({fact_key for fact_key, _ in support})
                    for fact_key in keys:
                        candidates = sorted((value, count) for (stored_key, value), count
                                            in support.items() if stored_key == fact_key)
                        best = max(count for _, count in candidates)
                        winners = [value for value, count in candidates if count == best]
                        runner_up = max((count for value, count in candidates
                                         if value != winners[0]), default=0) if len(winners) == 1 else best
                        if self.law_evidence_resolution:
                            # M5 noisy completion receives only facts resolved
                            # by the law-evidence support and margin thresholds.
                            total = sum(count for _, count in candidates)
                            min_support = (total + 1) // 2
                            min_margin = (3 * total + 15) // 16
                            if (len(winners) != 1 or best < min_support
                                    or best - runner_up < min_margin):
                                continue
                        if len(winners) == 1:
                            outputs.append(Packet(self.cell_id, self.chain_target,
                                                  SignalKind.FACT.value,
                                                  (fact_key, winners[0])))
                        else:
                            outputs.append(Packet(self.cell_id, self.chain_target,
                                                  SignalKind.AMBIGUOUS.value,
                                                  (fact_key,)))
                        causes.append((query_packet,))
                    continue
                candidates = sorted((value, count) for (fact_key, value), count in support.items()
                                    if fact_key == key)
                if not candidates:
                    outputs.append(Packet(self.cell_id, self.target, SignalKind.NOT_FOUND.value, (key,)))
                    causes.append((query_packet,))
                    outputs.append(Packet(self.cell_id, self.direct_result_target,
                                          SignalKind.NOT_FOUND.value, (key,)))
                    causes.append((query_packet,))
                    continue
                best = max(count for _, count in candidates)
                winners = [value for value, count in candidates if count == best]
                if len(winners) != 1:
                    outputs.append(Packet(self.cell_id, self.target, SignalKind.AMBIGUOUS.value, (key,)))
                    causes.append((query_packet,))
                    outputs.append(Packet(self.cell_id, self.direct_result_target,
                                          SignalKind.AMBIGUOUS.value, (key,)))
                    causes.append((query_packet,))
                else:
                    value = winners[0]
                    fact = (key, value)
                    route_target = self.chain_target if query_mode else self.target
                    outputs.append(Packet(self.cell_id, route_target, SignalKind.FACT.value, fact))
                    causes.append((query_packet,))
                    if query_mode == 0:
                        outputs.append(Packet(
                            self.cell_id, self.target, SignalKind.COMPOSE_REQUEST.value,
                            encode_compose_request(ComposeRequest(
                                (Variable(0),), ((0, value),), ((3, fact),))),
                        ))
                        causes.append((query_packet,))
                        outputs.append(Packet(self.cell_id, self.direct_result_target,
                                              SignalKind.FACT.value, fact))
                        causes.append((query_packet,))
                    elif query_mode == 1:
                        outputs.append(Packet(self.cell_id, self.chain_target,
                                              SignalKind.CHAIN_REQUEST.value,
                                              (key, next_operand)))
                        causes.append((query_packet,))
                        next_key = pair_key(value, next_operand, 8)
                        next_store = self.store_shards[next_key % len(self.store_shards)]
                        outputs.append(Packet(self.cell_id, next_store,
                                              SignalKind.FACT_QUERY.value,
                                              (next_key, 2)))
                        causes.append((query_packet,))
                match_request = MatchRequest(
                    Pattern(0, (key, Variable(0))),
                    tuple(Candidate(value, (key, value)) for value, _ in candidates),
                )
                outputs.append(Packet(self.cell_id, self.matcher_target,
                                      SignalKind.MATCH_REQUEST.value,
                                      encode_match_request(match_request)))
                causes.append((query_packet,))
        required = max(1, len(packets) + len(facts) + len(queries) * max(1, len(persistent) + len(transient)))
        operations = max(required, len(outputs))
        if operations > operation_budget:
            return CellResult((), max(1, len(packets)), transient_state,
                              budget_exhausted=True, required_operations=operations)
        return CellResult(tuple(outputs), operations,
                          tuple((key, value, count) for (key, value), count in sorted(transient.items())),
                          packet_causes=tuple(causes))

    def learn(self, feedback, persistent_state, operation_budget):
        if any(packet.episode_incomplete for packet in feedback):
            return CellResult((), max(1, len(feedback)), persistent_state)
        eligibility = Counter({(key, value): count for key, value, count in
                               (feedback[0].eligibility_state if feedback else ())})
        promotions = Counter()
        for packet in feedback:
            if packet.kind == SignalKind.FACT_PROMOTION.value:
                try:
                    promotions[decode_fact(packet.payload)] += 1
                except (TypeError, ValueError, IndexError):
                    continue
        if any(count > eligibility.get(fact, 0) for fact, count in promotions.items()):
            return CellResult((), max(1, len(feedback)), persistent_state)
        learned = Counter({(key, value): count for key, value, count in persistent_state})
        learned.update(promotions)
        operations = max(1, len(feedback) + sum(promotions.values()))
        if operations > operation_budget:
            return CellResult((), max(1, len(feedback)), persistent_state,
                              budget_exhausted=True, required_operations=operations)
        return CellResult((), operations,
                          tuple((key, value, count) for (key, value), count in sorted(learned.items())))


class CCNMicroBenchmark:
    """Run observation-backed pair lookups through the M2.1 engine."""

    def __init__(self, *, operation_budget=20_000, mailbox_capacity=256,
                 max_ticks=64, store_capacity=256, remove_cp=False, ablate=(),
                 retain_causal_log=True, law_mode=None):
        if operation_budget < 1 or mailbox_capacity < 1 or max_ticks < 1:
            raise ValueError("Engine limits must be positive")
        if law_mode not in (None, "clean", "noisy"):
            raise ValueError("law_mode must be None, 'clean', or 'noisy'")
        self.law_mode = law_mode
        self.operation_budget = operation_budget
        self.mailbox_capacity = mailbox_capacity
        self.max_ticks = max_ticks
        self.store_capacity = store_capacity
        self.retain_causal_log = retain_causal_log
        self.trace_digest = sha256(b"").hexdigest()
        self.latest_trace_digest = None
        self._query_log_start = 0
        self.ablations = frozenset(ablate) | ({"Cp"} if remove_cp else set())
        invalid = self.ablations - {"Cp", "Mx", "Gt", "In"}
        if invalid:
            raise ValueError(f"Unknown M4 ablations: {sorted(invalid)}")
        self.engine = None
        self.operations = 0
        self.ticks = 0
        self.messages = 0
        self.drops = 0
        self.total_operations = 0
        self.train_ms = 0.0
        self.evaluation_ms = 0.0
        self._build_engine()

    @staticmethod
    def _spec_value(value):
        if value is None or isinstance(value, (str, int, float, bool)):
            return value
        if hasattr(value, "value"):
            return value.value
        if is_dataclass(value):
            return {
                field.name: CCNMicroBenchmark._spec_value(getattr(value, field.name))
                for field in fields(value)
                if field.init and not field.name.startswith("initial_")
            }
        if isinstance(value, (tuple, list)):
            return [CCNMicroBenchmark._spec_value(item) for item in value]
        if isinstance(value, (set, frozenset)):
            return sorted((CCNMicroBenchmark._spec_value(item) for item in value), key=repr)
        if isinstance(value, dict):
            return {
                str(key): CCNMicroBenchmark._spec_value(item)
                for key, item in sorted(value.items(), key=lambda pair: repr(pair[0]))
            }
        kind = type(value)
        return {"type": f"{kind.__module__}.{kind.__qualname__}"}

    @staticmethod
    def _lane_for_store(store_index):
        return store_index // 2

    @staticmethod
    def _composer_for_store(store_index):
        lane = store_index // 2
        return store_index if lane < 2 else (4 if lane == 2 else 5)

    def _use(self, primitive):
        return primitive not in self.ablations

    def _integrator_target(self, lane):
        return f"in{lane}" if self._use("In") else f"ev{lane}"

    def _composer_target(self, index):
        lane = index if index < 4 else (2 if index == 4 else 3)
        if not self._use("In"):
            return f"ev{lane}"
        if lane < 3 and self._use("Gt"):
            return f"gt{lane}"
        return f"in{lane}"

    def _store_target(self, index):
        lane = self._lane_for_store(index)
        return f"cp{self._composer_for_store(index)}" if self._use("Cp") else self._integrator_target(lane)

    def _build_engine(self):
        cells = []
        routes = set()
        def add(cell):
            cells.append(cell)
            target = getattr(cell, "target", cell.cell_id)
            for kind in getattr(cell, "output_kinds", ()):
                routes.add((cell.cell_id, target, kind))

        add(En("en0", self._integrator_target(0)))
        add(En("en1", self._integrator_target(1)))
        if self._use("Mx"):
            for lane in range(4):
                add(Mx(f"mx{lane}", self._integrator_target(lane)))
        for i in range(8):
            lane = self._lane_for_store(i)
            composer = self._store_target(i)
            chain_target = "cp0" if self._use("Cp") else self._integrator_target(0)
            matcher = f"mx{lane}" if self._use("Mx") else f"ev{lane}"
            add(M4Store(
                f"st{i}", composer, capacity=self.store_capacity,
                matcher_target=matcher, direct_result_target=f"ev{lane}",
                chain_target=chain_target,
                law_evidence_resolution=self.law_mode == "noisy",
            ))
        if self._use("Cp"):
            for i in range(6):
                add(Cp(f"cp{i}", self._composer_target(i)))
        if self._use("In"):
            for lane in range(4):
                add(In(f"in{lane}", f"ev{lane}"))
        for lane in range(4):
            add(Ev(
                f"ev{lane}", "m4-result", accept_direct_facts=True,
                law_mode=self.law_mode if lane == 0 else None,
                law_domain_size=8,
                law_status_targets=(tuple(f"gt{i}" for i in range(3))
                                    if self.law_mode is not None and self._use("Gt")
                                    and lane == 0 else ()),
            ))
        gate_kinds = (SignalKind.FACT.value, SignalKind.FACT_CONFLICT.value,
                      SignalKind.COMPOSE_REQUEST.value,
                      SignalKind.COMPOSITION.value, SignalKind.ERROR.value,
                      SignalKind.NOT_FOUND.value, SignalKind.INCOMPLETE.value,
                      SignalKind.INCONSISTENT.value, SignalKind.AMBIGUOUS.value,
                      SignalKind.UNKNOWN.value, SignalKind.LAW_COMPLETE_REQUEST.value,
                      SignalKind.LAW_PROOF.value)
        if self._use("Gt"):
            for lane in range(3):
                gate = Gt(
                    f"gt{lane}", self._integrator_target(lane),
                    require_law_version=self.law_mode is not None,
                    trusted_law_status_source_id="ev0" if self.law_mode is not None else None,
                    law_request_target="cp0" if self.law_mode is not None and self._use("Cp") else None,
                )
                configured_rules = tuple(
                    (gate_id, encode_gate_request(gate_id, kind)[1])
                    for gate_id, kind in enumerate(gate_kinds)
                )
                object.__setattr__(gate, "initial_transient_state", (configured_rules, ()))
                add(gate)
        add(Rg("rg0", bounds=((0, 1, 20_000),), initial_levels=((0, 20_000),)))
        add(_ResultSink())

        # Ingress: training facts/promotions, lookups, matcher candidates,
        # gate allowlists, raw symbols, and evaluator triggers.
        for i in range(8):
            routes.update({(None, f"st{i}", SignalKind.FACT.value),
                           (None, f"st{i}", SignalKind.FACT_PROMOTION.value),
                           (None, f"st{i}", SignalKind.FACT_QUERY.value)})
        if self._use("Cp"):
            for i in range(6):
                routes.add((None, f"cp{i}", SignalKind.COMPOSE_REQUEST.value))
            routes.add((None, "cp0", SignalKind.CHAIN_REQUEST.value))
        for lane in range(4):
            routes.add((None, f"ev{lane}", SignalKind.EVALUATE.value))
        if self.law_mode is not None:
            routes.add((None, "ev0", SignalKind.LAW_OBSERVATION.value))
            routes.add((None, "ev0", SignalKind.LAW_STATUS_REQUEST.value))
            if self._use("Gt"):
                routes.add((None, "gt0", SignalKind.LAW_BACKED.value))
                routes.add(("gt0", "cp0", SignalKind.LAW_COMPLETE_REQUEST.value))
                for lane in range(3):
                    routes.add(("ev0", f"gt{lane}", SignalKind.LAW_STATUS.value))
        for i in range(2):
            routes.add((None, f"en{i}", SignalKind.RAW_ENTITY.value))
        routes.update({(None, "rg0", SignalKind.REGULATE_REQUEST.value),
                       (None, "rg0", SignalKind.REGULATE_LEARNING.value)})

        # Store shards route to one composer per lane. Lane 0/1 have two
        # composers; lane 2/3 use one each.
        for i in range(8):
            lane = self._lane_for_store(i)
            composer = self._store_target(i)
            for kind in (SignalKind.FACT.value, SignalKind.FACT_CONFLICT.value,
                         SignalKind.STORE_FULL.value, SignalKind.NOT_FOUND.value,
                         SignalKind.INCOMPLETE.value, SignalKind.AMBIGUOUS.value,
                         SignalKind.ERROR.value, SignalKind.COMPOSE_REQUEST.value,
                         SignalKind.CHAIN_REQUEST.value, SignalKind.FACT_QUERY.value):
                routes.add((f"st{i}", composer, kind))
            direct = f"ev{lane}"
            for kind in (SignalKind.FACT.value, SignalKind.NOT_FOUND.value,
                         SignalKind.AMBIGUOUS.value, SignalKind.ERROR.value,
                         SignalKind.INCOMPLETE.value):
                routes.add((f"st{i}", direct, kind))
            for target in (f"st{j}" for j in range(8)):
                routes.add((f"st{i}", target, SignalKind.FACT_QUERY.value))
            chain_target = "cp0" if self._use("Cp") else self._integrator_target(0)
            routes.add((f"st{i}", chain_target, SignalKind.FACT.value))
            routes.add((f"st{i}", chain_target, SignalKind.CHAIN_REQUEST.value))
            routes.add((f"st{i}", chain_target, SignalKind.AMBIGUOUS.value))
        # Store builds Mx candidates solely from its retrieved observations.
        for i in range(8):
            lane = self._lane_for_store(i)
            matcher = f"mx{lane}" if self._use("Mx") else f"ev{lane}"
            routes.add((f"st{i}", matcher, SignalKind.MATCH_REQUEST.value))
        # Mx and En feed their lane integrators.
        if self._use("Mx"):
            for lane in range(4):
                for kind in (SignalKind.MATCH.value, SignalKind.ERROR.value,
                             SignalKind.INCOMPLETE.value):
                    routes.add((f"mx{lane}", self._integrator_target(lane), kind))
        for i in range(2):
            for kind in (SignalKind.SYMBOL.value, SignalKind.ERROR.value,
                         SignalKind.INCOMPLETE.value, SignalKind.UNKNOWN.value,
                         SignalKind.AMBIGUOUS.value):
                routes.add((f"en{i}", self._integrator_target(i), kind))
        # The three gates explicitly allow evidence/uncertainty kinds; all
        # declared Gt outputs have their typed route to In.
        if self._use("Gt"):
            for lane in range(3):
                gate = f"gt{lane}"
                for kind in getattr(next(cell for cell in cells if cell.cell_id == gate), "output_kinds"):
                    routes.add((gate, self._integrator_target(lane), kind))
        # Every composer has declared output routes, even when its target is a
        # gate; gates forward through their lane's In cell.
        # Ev outputs share a read-only sink for metric extraction.
        for lane in range(4):
            ev = f"ev{lane}"
            for kind in getattr(next(cell for cell in cells if cell.cell_id == ev), "output_kinds"):
                routes.add((ev, "m4-result", kind))

        self.engine = Engine(cells, routes, operation_budget=self.operation_budget,
                             mailbox_capacity=self.mailbox_capacity, max_ticks=self.max_ticks,
                             provenance_capacity=200_000)
        spec = {
            "limits": {
                "operation_budget": self.operation_budget,
                "mailbox_capacity": self.mailbox_capacity,
                "max_ticks": self.max_ticks,
                "provenance_capacity": 200_000,
            },
            "store_capacity": self.store_capacity,
            "law_mode": self.law_mode,
            "ablations": sorted(self.ablations),
            "cells": [
                (cell.cell_id, self._spec_value(cell))
                for cell in sorted(cells, key=lambda item: item.cell_id)
            ],
            "routes": sorted(routes, key=repr),
        }
        canonical = json.dumps(spec, sort_keys=True, separators=(",", ":"),
                               ensure_ascii=True, default=str).encode("utf-8")
        self.network_spec_digest = sha256(canonical).hexdigest()

    def _drive(self):
        operations = messages = ticks = 0
        while self.engine.pending_messages and ticks < self.max_ticks:
            result = self.engine.tick()
            ticks += 1
            operations += result.operations
            # Count delivered packets once at receipt; include packets dropped
            # before delivery so this stays a packet count rather than hops
            # plus sends.
            messages += result.messages_processed + result.messages_dropped
        if self.engine.pending_messages:
            result = self.engine.run_until_quiescent(max_ticks=0)
        else:
            result = self.engine.run_until_quiescent()
        return result, operations, messages, ticks

    def _learn_feedback_phase(self, packets, description):
        if not self.engine.episode_active:
            self.engine.begin_episode()
        self.engine.end_episode(packets)
        result, operations, messages, ticks = self._drive()
        if result.status is not RunStatus.QUIESCENT:
            raise RuntimeError(f"{description} did not quiesce: {result}")
        self.engine.begin_episode()
        return operations, messages, ticks

    def _request_law_status(self):
        if self.law_mode is None or not self._use("Gt"):
            return 0, 0, 0
        self.engine.inject("ev0", SignalKind.LAW_STATUS_REQUEST.value)
        result, operations, messages, ticks = self._drive()
        if result.status is not RunStatus.QUIESCENT:
            raise RuntimeError(f"M5 law-status network route did not quiesce: {result}")
        return operations, messages, ticks

    def _train_episode(self, observations):
        started = perf_counter()
        presented = tuple((a, b, c) for a, b, c in observations)
        if self.law_mode == "noisy":
            repeats_per_pair = Counter((a, b) for a, b, _ in presented)
            if any(count != 16 for count in repeats_per_pair.values()):
                raise ValueError(
                    "noisy law evidence requires exactly 16 observations per pair"
                )
        if not self.engine.episode_active:
            self.engine.begin_episode()
        by_shard = [[] for _ in range(8)]
        for a, b, c in presented:
            key = pair_key(a, b, 8)
            by_shard[key % 8].append((key, c))
        train_ops = train_packets = train_ticks = 0
        feedback_ops = feedback_packets = feedback_ticks = 0
        max_shard_size = max((len(shard_rows) for shard_rows in by_shard), default=0)
        for start in range(0, max_shard_size, self.mailbox_capacity):
            batch_rows = []
            for shard, shard_rows in enumerate(by_shard):
                shard_batch = shard_rows[start:start + self.mailbox_capacity]
                batch_rows.extend((shard, fact) for fact in shard_batch)
                for fact in shard_batch:
                    self.engine.inject(f"st{shard}", SignalKind.FACT.value, fact)
            train_run, batch_ops, batch_packets, batch_ticks = self._drive()
            train_ops += batch_ops
            train_packets += batch_packets
            train_ticks += batch_ticks
            if train_run.status is not RunStatus.QUIESCENT:
                raise RuntimeError(f"M4 training episode did not quiesce: {train_run}")
            promotions = [Packet(None, f"st{shard}",
                                 SignalKind.FACT_PROMOTION.value, fact)
                          for shard, fact in batch_rows]
            self.engine.end_episode(promotions)
            feedback_run, ops, packets, ticks = self._drive()
            feedback_ops += ops
            feedback_packets += packets
            feedback_ticks += ticks
            if feedback_run.status is not RunStatus.QUIESCENT:
                raise RuntimeError(f"M4 training feedback did not quiesce: {feedback_run}")
            self.engine.begin_episode()
        if max_shard_size == 0:
            self.engine.end_episode()
            feedback_run, feedback_ops, feedback_packets, feedback_ticks = self._drive()
            if feedback_run.status is not RunStatus.QUIESCENT:
                raise RuntimeError(f"M4 empty training feedback did not quiesce: {feedback_run}")
        if not self.engine.episode_active:
            self.engine.begin_episode()
        if self.law_mode is not None:
            law_supports = Counter(presented)
            law_feedback = tuple(
                Packet(None, "ev0", SignalKind.LAW_OBSERVATION.value,
                       encode_law_observation(a, b, value, count))
                for (a, b, value), count in sorted(law_supports.items())
            )
            if law_feedback:
                ops, packets, ticks = self._learn_feedback_phase(
                    law_feedback, "M5 law learning",
                )
                feedback_ops += ops
                feedback_packets += packets
                feedback_ticks += ticks

            if self._use("Gt"):
                ops, packets, ticks = self._request_law_status()
                feedback_ops += ops
                feedback_packets += packets
                feedback_ticks += ticks
        return {
            "train_ms": (perf_counter() - started) * 1000,
            "train_operations": train_ops + feedback_ops,
            "train_packets": train_packets + feedback_packets,
            "train_ticks": train_ticks + feedback_ticks,
        }

    def fit(self, observations):
        metrics = self._train_episode(observations)
        self.train_ms = metrics["train_ms"]
        self.train_operations = metrics["train_operations"]
        self.train_packets = metrics["train_packets"]
        self.train_ticks = metrics["train_ticks"]
        self.total_operations = 0
        self.ticks = self.messages = self.drops = 0
        return self

    def partial_fit(self, observations):
        """Learn another observation episode without discarding St memory."""
        metrics = self._train_episode(observations)
        self.train_ms += metrics["train_ms"]
        self.train_operations += metrics["train_operations"]
        self.train_packets += metrics["train_packets"]
        self.train_ticks += metrics["train_ticks"]
        return self

    def predict_pair(self, a, b):
        started = perf_counter()
        key = pair_key(a, b, 8)
        lane = (key % 8) // 2
        store = key % 8
        engine = self.engine
        if not engine.episode_active:
            engine.begin_episode()
        if not self.retain_causal_log:
            engine.clear_causal_log()
        self._query_log_start = len(engine.causal_log)
        drops_before = engine.dropped_messages
        status_ops, status_packets, status_ticks = self._request_law_status()
        engine.inject(f"st{store}", SignalKind.FACT_QUERY.value, (key,))
        if lane < 2:
            engine.inject(f"en{lane}", SignalKind.RAW_ENTITY.value, (a,))
            engine.inject(f"en{lane}", SignalKind.RAW_ENTITY.value, (b,))
        activity, activity_ops, activity_packets, activity_ticks = self._drive()
        activity_ops += status_ops
        activity_packets += status_packets
        activity_ticks += status_ticks
        engine.inject(f"ev{lane}", SignalKind.EVALUATE.value, (0, key))
        evaluation, eval_ops, eval_packets, eval_ticks = self._drive()
        sink = engine.transient_state("m4-result")
        outcome = next((record for record in reversed(sink)
                        if record[2] == f"ev{lane}"), None)
        if outcome is None:
            status = S.UNKNOWN
            value = None
        else:
            kind, payload = outcome[0], outcome[1]
            status = {
                SignalKind.ANSWER.value: S.ANSWER,
                SignalKind.UNKNOWN.value: S.UNKNOWN,
                SignalKind.AMBIGUOUS.value: S.AMBIGUOUS,
                SignalKind.INCONSISTENT.value: S.INCONSISTENT,
                SignalKind.ERROR.value: S.ERROR,
                SignalKind.INCOMPLETE.value: S.INCOMPLETE,
            }.get(kind, S.UNKNOWN)
            value = payload[1] if status is S.ANSWER and len(payload) == 2 else None
        episode_incomplete = engine.episode_incomplete
        self._record_trace_digest()
        query_operations = activity_ops + eval_ops
        query_ticks = activity_ticks + eval_ticks
        query_messages = activity_packets + eval_packets
        query_drops = engine.dropped_messages - drops_before
        self.operations = query_operations
        self.total_operations += query_operations
        self.ticks += query_ticks
        self.messages += query_messages
        self.drops += query_drops
        self.evaluation_ms += (perf_counter() - started) * 1000
        engine.end_episode()
        engine.run_until_quiescent()
        engine.begin_episode()
        if any(result.status is RunStatus.BUDGET_EXHAUSTED
               for result in (activity, evaluation)):
            return PairPrediction(None, 0.0, S.BUDGET_EXHAUSTED)
        if activity.incomplete or evaluation.incomplete or episode_incomplete:
            return PairPrediction(None, 0.0, S.INCOMPLETE)
        return PairPrediction(value, 1.0 if value is not None else 0.0, status)

    def predict_chain(self, *predicates, key_stride=8):
        """Compose a 2–8 predicate query from separately retrieved facts."""
        if not 2 <= len(predicates) <= 8:
            raise ValueError("A chain query must contain 2–8 predicates")
        if key_stride < 1 or any(not isinstance(value, int) or isinstance(value, bool)
                                 or value < 0 for value in predicates):
            raise ValueError("Invalid chain query encoding")
        started = perf_counter()
        engine = self.engine
        if not engine.episode_active:
            engine.begin_episode()
        if not self.retain_causal_log:
            engine.clear_causal_log()
        self._query_log_start = len(engine.causal_log)
        drops_before = engine.dropped_messages
        status_ops, status_packets, status_ticks = self._request_law_status()
        for store_id in range(8):
            engine.inject(f"st{store_id}", SignalKind.FACT_QUERY.value, ())
        if self._use("Cp"):
            engine.inject("cp0", SignalKind.CHAIN_REQUEST.value,
                          (key_stride, *predicates))
        activity, activity_ops, activity_packets, activity_ticks = self._drive()
        activity_ops += status_ops
        activity_packets += status_packets
        activity_ticks += status_ticks
        engine.inject("ev0", SignalKind.EVALUATE.value, (1, 0, 0))
        evaluation, eval_ops, eval_packets, eval_ticks = self._drive()
        sink = engine.transient_state("m4-result")
        outcome = next((record for record in reversed(sink) if record[2] == "ev0"), None)
        value = None
        status = S.UNKNOWN
        if outcome is not None:
            kind, payload = outcome[0], outcome[1]
            status = {
                SignalKind.ANSWER.value: S.ANSWER,
                SignalKind.UNKNOWN.value: S.UNKNOWN,
                SignalKind.AMBIGUOUS.value: S.AMBIGUOUS,
                SignalKind.INCONSISTENT.value: S.INCONSISTENT,
                SignalKind.ERROR.value: S.ERROR,
                SignalKind.INCOMPLETE.value: S.INCOMPLETE,
            }.get(kind, S.UNKNOWN)
            value = payload[1] if status is S.ANSWER and len(payload) == 2 else None
        episode_incomplete = engine.episode_incomplete
        self._record_trace_digest()
        query_operations = activity_ops + eval_ops
        self.operations = query_operations
        self.total_operations += query_operations
        self.ticks += activity_ticks + eval_ticks
        self.messages += activity_packets + eval_packets
        self.drops += engine.dropped_messages - drops_before
        self.evaluation_ms += (perf_counter() - started) * 1000
        engine.end_episode()
        engine.run_until_quiescent()
        engine.begin_episode()
        if activity.status is RunStatus.BUDGET_EXHAUSTED or evaluation.status is RunStatus.BUDGET_EXHAUSTED:
            return PairPrediction(None, 0.0, S.BUDGET_EXHAUSTED)
        if activity.incomplete or evaluation.incomplete or episode_incomplete:
            return PairPrediction(None, 0.0, S.INCOMPLETE)
        return PairPrediction(value, 1.0 if value is not None else 0.0, status)

    def _record_trace_digest(self):
        trace = repr(tuple(self.engine.causal_log[self._query_log_start:])).encode("utf-8")
        self.latest_trace_digest = sha256(trace).hexdigest()
        self.trace_digest = sha256(
            (self.trace_digest + self.latest_trace_digest).encode("ascii")
        ).hexdigest()

    def memory_bytes(self):
        count = sum(len(self.engine.persistent_state(f"st{i}")) for i in range(8))
        # Each logical stored (key, value, support) triple uses three
        # eight-byte integers; this is payload size, not Python heap use.
        return count * 24

    def optimizer_memory_bytes(self):
        return 0

    def extra_bytes(self):
        return 0

