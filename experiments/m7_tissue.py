"""M7 evidence-gated invariant tissue on the M2 engine.

The immutable cell specs specialize the existing M3 primitive interfaces for the
fixed M7 candidate grammar. All sample decisions are produced inside Engine.
"""
from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass
from typing import Sequence

from ccn.engine import CellResult, Engine, MailboxFullError, Packet, RunStatus, TickStatus
from ccn.primitives import En as EnPrimitive, Ev as EvPrimitive, Gt as GtPrimitive
from ccn.primitives import In as InPrimitive, Mx as MxPrimitive, Rg as RgPrimitive, St as StPrimitive
from experiments.m7_acceptance import acceptance_test
from experiments.m7_constants import CANDIDATE_COUNT, EVENT_IDS, EPSILON, DELTA
from experiments.m7_encoder import BlockObs, EncodedBlock
from experiments.m7_grammar import Candidate, generate_candidates

BLOCK_OBS = "m7_block_obs"
BLOCK_FRAME = "m7_block_frame"
CANDIDATE_MASK = "m7_candidate_mask"
CANDIDATE_COUNTS = "m7_candidate_counts"
EV_PROPOSAL = "m7_ev_proposal"
COMMIT = "m7_commit"
ERROR = "m7_error"
INCOMPLETE = "m7_incomplete"
EVENT_INDEX = {event: i for i, event in enumerate(EVENT_IDS)}
# All Mx shards have at most 158 candidates, requiring three 64-bit words.
WORD_COUNT = 3
CHUNK_BLOCKS = 64
OPERATION_BUDGET = 2_000_000
MAILBOX_CAPACITY = 4_096
MAX_TICKS = 10_000
SAMPLE_OPERATION_BUDGET = 500_000_000


def _frame(block_ref: int, final: int, payload: tuple[int, ...]) -> tuple[int, tuple[int, ...]]:
    if len(payload) != 61:
        raise ValueError("M7 block frame has an invalid width")
    counts = payload[2:31]
    first = payload[31:60]
    observations = tuple(
        BlockObs(block_ref, EVENT_IDS[i], counts[i], None if first[i] < 0 else first[i])
        for i in range(len(EVENT_IDS)) if counts[i]
    )
    return block_ref, observations


def _m7_block_obs_packets(blocks: Sequence[EncodedBlock]) -> tuple[Packet, ...]:
    """Adapt encoded BlockObs facts to engine packets; does no candidate work."""
    packets: list[Packet] = []
    for block_pos, block in enumerate(blocks):
        if block.block_ref != block_pos:
            raise ValueError("Block refs must be contiguous sample-local indices")
        if not block.observations:
            raise ValueError("M7 blocks must contain at least one event observation")
        for observation_pos, observation in enumerate(block.observations):
            packets.append(Packet(
                None, "en0", BLOCK_OBS,
                (observation.block_ref, EVENT_INDEX[observation.event_id], observation.count,
                 -1 if observation.first_rank is None else observation.first_rank,
                 int(block_pos == len(blocks) - 1 and observation_pos == len(block.observations) - 1)),
            ))
    return tuple(packets)


@dataclass(frozen=True, slots=True)
class M7En(EnPrimitive):
    output_kinds = frozenset({BLOCK_FRAME, ERROR, INCOMPLETE})

    def step(self, packets, transient_state, persistent_state, operation_budget):
        if any(p.episode_incomplete for p in packets):
            return CellResult((), max(1, len(packets)), transient_state)
        grouped: dict[int, tuple[list[int], list[int], bool, list[Packet]]] = {}
        invalid = []
        for packet in packets:
            if packet.kind != BLOCK_OBS or len(packet.payload) != 5:
                invalid.append(packet)
                continue
            ref, event, count, first, final = packet.payload
            if (ref < 0 or not 0 <= event < len(EVENT_IDS) or count <= 0 or first < 0
                    or final not in (0, 1)):
                invalid.append(packet)
                continue
            if ref not in grouped:
                grouped[ref] = ([0] * len(EVENT_IDS), [-1] * len(EVENT_IDS), False, [])
            counts, ranks, is_final, causes = grouped[ref]
            if counts[event] != 0:
                invalid.append(packet)
                continue
            counts[event], ranks[event] = count, first
            grouped[ref] = (counts, ranks, is_final or bool(final), causes + [packet])
        required = max(1, len(packets) + sum(2 * len(EVENT_IDS) + 2 for _ in grouped) + len(invalid))
        if required > operation_budget:
            return CellResult((), max(1, len(packets)), transient_state,
                              budget_exhausted=True, required_operations=required)
        outputs, causes_out = [], []
        prev = int(transient_state[0]) if transient_state else 0
        next_state = (prev + required,)
        for ref, (counts, ranks, final, causes) in sorted(grouped.items()):
            upstream_work = next_state[0] if final else 0
            payload = (ref, int(final), *counts, *ranks, upstream_work)
            outputs.append(Packet(self.cell_id, self.target, BLOCK_FRAME, payload))
            causes_out.append(tuple(causes))
        outputs.extend(Packet(self.cell_id, self.target, ERROR, (1,)) for _ in invalid)
        causes_out.extend((packet,) for packet in invalid)
        return CellResult(tuple(outputs), max(required, len(outputs)), next_state,
                          packet_causes=tuple(causes_out))

    def learn(self, feedback, persistent_state, operation_budget):
        return CellResult((), max(1, len(feedback)), persistent_state)


@dataclass(frozen=True, slots=True)
class M7St(StPrimitive):
    output_kinds = frozenset({BLOCK_FRAME, ERROR, INCOMPLETE})
    fanout_targets: tuple[str, ...] = ()

    def step(self, packets, transient_state, persistent_state, operation_budget):
        if any(p.episode_incomplete for p in packets):
            return CellResult((), max(1, len(packets)), transient_state)
        frames = []
        for packet in packets:
            if packet.kind != BLOCK_FRAME or len(packet.payload) != 61:
                continue
            frames.append(packet)
        if len(frames) > self.capacity:
            return CellResult((), max(1, len(packets)), transient_state,
                              budget_exhausted=True, required_operations=len(frames) + 1)
        current_work = int(transient_state[0]) if transient_state else 0
        cost = max(1, len(packets) + len(frames) * len(self.fanout_targets)
                   + sum(len(p.payload) for p in frames) * len(self.fanout_targets))
        if cost > operation_budget:
            return CellResult((), max(1, len(packets)), transient_state,
                              budget_exhausted=True, required_operations=cost)
        new_work = current_work + cost
        outputs, causes = [], []
        for packet in frames:
            payload = list(packet.payload)
            if payload[1]:
                payload[-1] += new_work
            for target in self.fanout_targets:
                outputs.append(Packet(self.cell_id, target, BLOCK_FRAME, tuple(payload)))
                causes.append((packet,))
        return CellResult(tuple(outputs), max(cost, len(outputs)), (new_work,),
                          packet_causes=tuple(causes))

    def learn(self, feedback, persistent_state, operation_budget):
        return CellResult((), max(1, len(feedback)), persistent_state)


@dataclass(frozen=True, slots=True)
class M7Mx(MxPrimitive):
    output_kinds = frozenset({CANDIDATE_MASK, ERROR, INCOMPLETE})
    shard_index: int = 0
    candidates: tuple[Candidate, ...] = ()

    def step(self, packets, transient_state, persistent_state, operation_budget):
        if any(p.episode_incomplete for p in packets):
            return CellResult((), max(1, len(packets)), transient_state)
        shard_candidates = tuple((i, self.candidates[i]) for i in range(self.shard_index, len(self.candidates), 16))
        local = {idx: pos for pos, (idx, _) in enumerate(shard_candidates)}
        event_index: dict[int, set[int]] = {}
        for candidate_idx, candidate in shard_candidates:
            for event in candidate.index_events:
                event_index.setdefault(EVENT_INDEX[event], set()).add(candidate_idx)
        words = (len(shard_candidates) + 63) // 64
        outputs, causes, work = [], [], 0
        for packet in packets:
            if packet.kind != BLOCK_FRAME or len(packet.payload) != 61:
                continue
            payload = packet.payload
            ref, final = payload[:2]
            counts = tuple(payload[2:31])
            ranks_raw = tuple(payload[31:60])
            upstream = payload[60] if self.shard_index == 0 and final else 0
            possible: set[int] = set()
            lookups = 0
            for event, count in enumerate(counts):
                if count:
                    possible.update(event_index.get(event, ()))
                    lookups += 1
            info_bits = [0] * words
            violation_bits = [0] * words
            for candidate_idx in possible:
                pos = local[candidate_idx]
                candidate = self.candidates[candidate_idx]
                ci = counts[EVENT_INDEX[candidate.i]]
                cj = counts[EVENT_INDEX[candidate.j]] if candidate.j is not None else 0
                if candidate.family in ("equality", "exclusion"):
                    informative = ci > 0 or cj > 0
                elif candidate.family in ("implication", "precedence"):
                    informative = cj > 0
                else:
                    informative = ci > 0
                if not informative:
                    continue
                info_bits[pos // 64] |= 1 << (pos % 64)
                if candidate.family == "equality":
                    violates = ci != cj
                elif candidate.family == "implication":
                    violates = cj > 0 and ci == 0
                elif candidate.family == "precedence":
                    first_i, first_j = ranks_raw[EVENT_INDEX[candidate.i]], ranks_raw[EVENT_INDEX[candidate.j]]
                    violates = cj > 0 and (ci == 0 or first_i > first_j)
                elif candidate.family == "exclusion":
                    violates = ci > 0 and cj > 0
                else:
                    violates = ci > candidate.bound
                if violates:
                    violation_bits[pos // 64] |= 1 << (pos % 64)
            ops = 1 + lookups + len(possible)
            work += ops
            outputs.append(Packet(
                self.cell_id, self.target, CANDIDATE_MASK,
                (self.shard_index, ref, final, ops, upstream, *info_bits, *violation_bits),
            ))
            causes.append((packet,))
        total_ops = max(1, len(packets) + work)
        if total_ops > operation_budget:
            return CellResult((), max(1, len(packets)), transient_state,
                              budget_exhausted=True, required_operations=total_ops)
        old_work = int(transient_state[0]) if transient_state else 0
        return CellResult(tuple(outputs), max(total_ops, len(outputs)), (old_work + total_ops,),
                          packet_causes=tuple(causes))

    def learn(self, feedback, persistent_state, operation_budget):
        return CellResult((), max(1, len(feedback)), persistent_state)


@dataclass(frozen=True, slots=True)
class M7In(InPrimitive):
    output_kinds = frozenset({CANDIDATE_COUNTS, ERROR, INCOMPLETE})
    in_index: int = 0
    candidates: tuple[Candidate, ...] = ()
    ev_targets: tuple[str, ...] = ()

    def step(self, packets, transient_state, persistent_state, operation_budget):
        if any(p.episode_incomplete for p in packets):
            return CellResult((), max(1, len(packets)), transient_state)
        saved_counts, saved_final, saved_work = transient_state if transient_state else ((), (), 0)
        counts = {idx: (n, v) for idx, n, v in saved_counts}
        final_shards = set(saved_final)
        work_total = int(saved_work)
        inputs_seen = set()
        operations = max(1, len(packets))
        for packet in packets:
            if packet.kind != CANDIDATE_MASK or len(packet.payload) != 11:
                continue
            shard, _ref, final, shard_ops, upstream, *bits = packet.payload
            if shard % 8 != self.in_index:
                continue
            inputs_seen.add(shard)
            work_total += shard_ops + upstream
            info_words, violation_words = bits[:3], bits[3:]
            for pos, candidate_idx in enumerate(range(shard, len(self.candidates), 16)):
                if pos // 64 >= 3 or not ((info_words[pos // 64] >> (pos % 64)) & 1):
                    continue
                n, v = counts.get(candidate_idx, (0, 0))
                counts[candidate_idx] = (n + 1, v + int(bool((violation_words[pos // 64] >> (pos % 64)) & 1)))
                operations += 1
            if final:
                final_shards.add(shard)
        operations += len(inputs_seen) * 2
        if operations > operation_budget:
            return CellResult((), max(1, len(packets)), transient_state,
                              budget_exhausted=True, required_operations=operations)
        expected_shards = {self.in_index, self.in_index + 8}
        outputs, causes = [], []
        if expected_shards.issubset(final_shards):
            for ev_index, target in enumerate(self.ev_targets):
                triplets = []
                for candidate_idx in range(self.in_index, len(self.candidates), 8):
                    if candidate_idx % 4 == ev_index:
                        n, v = counts.get(candidate_idx, (0, 0))
                        triplets.extend((candidate_idx, n, v))
                op_cost = work_total + operations if ev_index == 0 else 0
                outputs.append(Packet(
                    self.cell_id, target, CANDIDATE_COUNTS,
                    (self.in_index, ev_index, op_cost, len(triplets) // 3, *triplets),
                ))
                causes.append(tuple(p for p in packets if p.kind == CANDIDATE_MASK))
        new_state = (tuple((i, n, v) for i, (n, v) in sorted(counts.items())),
                     tuple(sorted(final_shards)), work_total + operations)
        return CellResult(tuple(outputs), max(operations, len(outputs)), new_state,
                          packet_causes=tuple(causes))

    def learn(self, feedback, persistent_state, operation_budget):
        return CellResult((), max(1, len(feedback)), persistent_state)


@dataclass(frozen=True, slots=True)
class M7Ev(EvPrimitive):
    output_kinds = frozenset({EV_PROPOSAL, ERROR, INCOMPLETE})
    ev_index: int = 0
    candidates: tuple[Candidate, ...] = ()

    def step(self, packets, transient_state, persistent_state, operation_budget):
        if any(p.episode_incomplete for p in packets):
            return CellResult((), max(1, len(packets)), transient_state)
        # State: seen input cells, candidate n/v pairs, proposed rows, committed, accumulated work.
        if transient_state:
            seen0, pairs0, proposed0, committed0, work0 = transient_state
        else:
            seen0, pairs0, proposed0, committed0, work0 = (), (), (), False, 0
        seen, pairs, proposed = set(seen0), dict((i, (n, v)) for i, n, v in pairs0), tuple(proposed0)
        work = int(work0)
        incoming_sources = set()
        commit_packets = []
        for packet in packets:
            if packet.kind == CANDIDATE_COUNTS:
                if len(packet.payload) < 4:
                    continue
                in_index, ev_index, op_cost, count, *triple_values = packet.payload
                if ev_index != self.ev_index or len(triple_values) != 3 * count:
                    continue
                seen.add(in_index); incoming_sources.add(packet)
                work += op_cost
                for offset in range(0, len(triple_values), 3):
                    idx, n, v = triple_values[offset:offset+3]
                    pairs[idx] = (n, v)
            elif packet.kind == COMMIT:
                commit_packets.append(packet)
        outputs, causes = [], []
        operations = max(1, len(packets))
        candidate_indices = tuple(i for i in range(self.ev_index, len(self.candidates), 4))
        expected = set(range(8))
        if not proposed and seen == expected and len(pairs) == len(candidate_indices):
            rows = []
            for idx in candidate_indices:
                n, v = pairs[idx]
                decision = acceptance_test(n, v, EPSILON, DELTA)
                status = "ACCEPTED" if decision.accepted else "REJECTED" if n else "PENDING"
                rows.append((idx, n, v, status))
            proposed = tuple(rows)
            operations += 8 * len(candidate_indices)
            op_summary = work + operations if self.ev_index == 0 else operations
            outputs.append(Packet(self.cell_id, self.target, EV_PROPOSAL,
                                  (self.ev_index, op_summary, len(rows),
                                   sum(row[3] == "ACCEPTED" for row in rows))))
            causes.append(tuple(incoming_sources))
        committed = bool(committed0)
        if proposed and commit_packets and not any(p.episode_incomplete for p in commit_packets):
            committed = True
        state = (tuple(sorted(seen)), tuple((idx, n, v) for idx, (n, v) in sorted(pairs.items())),
                 proposed, committed, work + operations)
        return CellResult(tuple(outputs), max(operations, len(outputs)), state,
                          packet_causes=tuple(causes))

    def learn(self, feedback, persistent_state, operation_budget):
        return CellResult((), max(1, len(feedback)), persistent_state)


@dataclass(frozen=True, slots=True)
class M7Gt(GtPrimitive):
    output_kinds = frozenset({EV_PROPOSAL, ERROR, INCOMPLETE})

    def step(self, packets, transient_state, persistent_state, operation_budget):
        if any(p.episode_incomplete for p in packets):
            return CellResult((), max(1, len(packets)), transient_state)
        proposals = [p for p in packets if p.kind == EV_PROPOSAL and len(p.payload) == 4]
        if {p.payload[0] for p in proposals} != {0, 1, 2, 3}:
            return CellResult((), max(1, len(packets)), transient_state)
        operations = max(1, len(packets) + 2 * len(proposals))
        if operations > operation_budget:
            return CellResult((), max(1, len(packets)), transient_state,
                              budget_exhausted=True, required_operations=operations)
        outputs = tuple(Packet(
            self.cell_id, self.target, EV_PROPOSAL,
            (p.payload[0], p.payload[1] + (operations if p.payload[0] == 0 else 0),
             p.payload[2], p.payload[3]),
        ) for p in proposals)
        return CellResult(outputs, max(operations, len(outputs)), transient_state,
                          packet_causes=tuple((p,) for p in proposals))

    def learn(self, feedback, persistent_state, operation_budget):
        return CellResult((), max(1, len(feedback)), persistent_state)


@dataclass(frozen=True, slots=True)
class M7Rg(RgPrimitive):
    output_kinds = frozenset({COMMIT, ERROR, INCOMPLETE})
    sample_operation_budget: int = SAMPLE_OPERATION_BUDGET
    expected_evs: tuple[int, ...] = (0, 1, 2, 3)

    def step(self, packets, transient_state, persistent_state, operation_budget):
        if any(p.episode_incomplete for p in packets):
            return CellResult((), max(1, len(packets)), transient_state)
        proposals = [p for p in packets if p.kind == EV_PROPOSAL and len(p.payload) == 4]
        if {p.payload[0] for p in proposals} != set(self.expected_evs):
            return CellResult((), max(1, len(packets)), transient_state)
        record_count = sum(p.payload[2] for p in proposals)
        total_work = sum(p.payload[1] for p in proposals)
        if record_count != CANDIDATE_COUNT:
            return CellResult((), max(1, len(packets)), transient_state)
        if total_work > self.sample_operation_budget:
            error = Packet(self.cell_id, self.target, ERROR, (2, total_work))
            return CellResult((error,), max(1, len(packets)), transient_state,
                              packet_causes=(tuple(proposals),))
        operations = max(1, len(packets) + len(self.expected_evs))
        if operations > operation_budget:
            return CellResult((), max(1, len(packets)), transient_state,
                              budget_exhausted=True, required_operations=operations)
        total_accepted = sum(p.payload[3] for p in proposals)
        outputs, causes = [], []
        for ev_index in self.expected_evs:
            target = f"ev{ev_index}"
            outputs.append(Packet(self.cell_id, target, COMMIT,
                                  (record_count, total_accepted, total_work)))
            causes.append(tuple(proposals))
        return CellResult(tuple(outputs), max(operations, len(outputs)),
                          (True, total_work), packet_causes=tuple(causes))

    def learn(self, feedback, persistent_state, operation_budget):
        return CellResult((), max(1, len(feedback)), persistent_state)


@dataclass(frozen=True, slots=True)
class M7Tissue:
    engine: Engine
    candidates: tuple[Candidate, ...]
    network_spec_digest: str
    cell_ids: tuple[str, ...]
    operation_budget: int = OPERATION_BUDGET
    mailbox_capacity: int = MAILBOX_CAPACITY
    max_ticks: int = MAX_TICKS


def build_m7_tissue(
    *, operation_budget: int = OPERATION_BUDGET,
    mailbox_capacity: int = MAILBOX_CAPACITY,
    max_ticks: int = MAX_TICKS,
    sample_operation_budget: int = SAMPLE_OPERATION_BUDGET,
) -> M7Tissue:
    candidates = generate_candidates()
    mx_specs = [tuple(range(shard, CANDIDATE_COUNT, 16)) for shard in range(16)]
    cells = [M7En("en0", "st0")]
    cells.append(M7St("st0", "mx00", capacity=CHUNK_BLOCKS,
                      fanout_targets=tuple(f"mx{i:02d}" for i in range(16))))
    for shard in range(16):
        cells.append(M7Mx(f"mx{shard:02d}", f"in{shard % 8}", shard, candidates))
    for in_index in range(8):
        cells.append(M7In(f"in{in_index}", "ev0", in_index, candidates,
                          tuple(f"ev{e}" for e in range(4))))
    for ev_index in range(4):
        cells.append(M7Ev(cell_id=f"ev{ev_index}", output_target="gt0", ev_index=ev_index, candidates=candidates))
    cells.append(M7Gt("gt0", "rg0"))
    cells.append(M7Rg("rg0", ((0, 0, 1),), ((0, 0),), "ev0", sample_operation_budget))

    routes: set[tuple[str | None, str, str]] = {(None, "en0", BLOCK_OBS)}
    routes.update({("en0", "st0", kind) for kind in (BLOCK_FRAME, ERROR, INCOMPLETE)})
    for mx in range(16):
        routes.update({("st0", f"mx{mx:02d}", kind) for kind in (BLOCK_FRAME, ERROR, INCOMPLETE)})
        routes.update({(f"mx{mx:02d}", f"in{mx % 8}", kind)
                       for kind in (CANDIDATE_MASK, ERROR, INCOMPLETE)})
    for in_index in range(8):
        for ev in range(4):
            routes.update({(f"in{in_index}", f"ev{ev}", kind)
                           for kind in (CANDIDATE_COUNTS, ERROR, INCOMPLETE)})
    for ev in range(4):
        routes.update({(f"ev{ev}", "gt0", kind) for kind in (EV_PROPOSAL, ERROR, INCOMPLETE)})
        routes.update({("rg0", f"ev{ev}", kind) for kind in (COMMIT, ERROR, INCOMPLETE)})
    routes.update({("gt0", "rg0", kind) for kind in (EV_PROPOSAL, ERROR, INCOMPLETE)})

    graph = {
        "version": "M7-step4-graph-v1",
        "cells": [cell.cell_id for cell in cells],
        "roles": {"En": 1, "Mx": 16, "In": 8, "Ev": 4, "St": 1, "Gt": 1, "Rg": 1},
        "W": [list(indices) for indices in mx_specs],
        "In_Mx": [[r, r + 8] for r in range(8)],
        "Ev_candidates": [[i for i in range(CANDIDATE_COUNT) if i % 4 == e] for e in range(4)],
        "routes": sorted([list(r) for r in routes], key=repr),
        "runtime": {"operation_budget": operation_budget, "mailbox_capacity": mailbox_capacity,
                    "max_ticks": max_ticks, "sample_operation_budget": sample_operation_budget,
                    "chunk_blocks": CHUNK_BLOCKS},
    }
    digest = hashlib.sha256(json.dumps(graph, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    engine = Engine(cells, routes, operation_budget=operation_budget,
                    mailbox_capacity=mailbox_capacity, max_ticks=max_ticks,
                    provenance_capacity=100_000)
    return M7Tissue(engine, candidates, digest, tuple(cell.cell_id for cell in cells),
                    operation_budget, mailbox_capacity, max_ticks)


@dataclass(frozen=True, slots=True)
class TissueRun:
    status: str
    records: tuple[tuple[str, str, int, int], ...]
    ticks: int
    operations: int
    packets: int
    dropped_packets: int
    wall_seconds: float
    network_spec_digest: str


def run_m7_tissue(
    blocks: Sequence[EncodedBlock],
    *, operation_budget: int = OPERATION_BUDGET,
    mailbox_capacity: int = MAILBOX_CAPACITY,
    max_ticks: int = MAX_TICKS,
    sample_operation_budget: int = SAMPLE_OPERATION_BUDGET,
) -> TissueRun:
    tissue = build_m7_tissue(operation_budget=operation_budget,
                             mailbox_capacity=mailbox_capacity, max_ticks=max_ticks,
                             sample_operation_budget=sample_operation_budget)
    engine = tissue.engine
    started = time.perf_counter()
    total_ticks = total_ops = total_packets = 0
    failure = "OK"
    for offset in range(0, len(blocks), CHUNK_BLOCKS):
        chunk_blocks = blocks[offset:offset + CHUNK_BLOCKS]
        # Chunks contain complete blocks; only BlockObs packets cross the harness boundary.
        chunk_packets: list[Packet] = []
        for local, block in enumerate(chunk_blocks):
            block_ref = offset + local
            if block.block_ref != block_ref or not block.observations:
                raise ValueError("Blocks require contiguous sample-local refs and observations")
            for observation_pos, observation in enumerate(block.observations):
                chunk_packets.append(Packet(
                    None, "en0", BLOCK_OBS,
                    (block_ref, EVENT_INDEX[observation.event_id], observation.count,
                     -1 if observation.first_rank is None else observation.first_rank,
                     int(block_ref == len(blocks) - 1 and observation_pos == len(block.observations) - 1)),
                ))
        try:
            for packet in chunk_packets:
                engine.submit(packet)
        except MailboxFullError:
            failure = "INCOMPLETE"
            break
        while engine.pending_messages:
            if total_ticks >= max_ticks:
                failure = "MAX_TICKS"
                break
            tick = engine.tick()
            total_ticks += 1
            total_ops += tick.operations
            total_packets += tick.messages_processed + tick.messages_emitted
            if tick.status is TickStatus.BUDGET_EXHAUSTED:
                failure = "BUDGET_EXHAUSTED"
            if tick.messages_dropped:
                failure = "INCOMPLETE"
        if failure != "OK":
            break
    if engine.episode_incomplete and failure == "OK":
        failure = "INCOMPLETE"
    if engine.dropped_messages and failure == "OK":
        failure = "INCOMPLETE"
    if failure == "OK" and any(
        packet.kind == ERROR
        for record in engine.causal_log for packet in record.emitted
    ):
        failure = "BUDGET_EXHAUSTED"
    final_records = []
    for ev_index in range(4):
        state = engine.transient_state(f"ev{ev_index}")
        if not state:
            continue
        _seen, _pairs, proposed, committed, _work = state
        for candidate_idx, n, v, status in proposed:
            final_records.append((tissue.candidates[candidate_idx].candidate_id,
                                  status if committed else "PENDING", n, v))
    # Any missing records stay explicitly PENDING; no harness-side acceptance decision is made.
    if len(final_records) != CANDIDATE_COUNT:
        existing = {r[0] for r in final_records}
        final_records.extend((candidate.candidate_id, "PENDING", 0, 0)
                             for candidate in tissue.candidates if candidate.candidate_id not in existing)
    canonical_index = {candidate.candidate_id: i for i, candidate in enumerate(tissue.candidates)}
    final_records.sort(key=lambda record: canonical_index[record[0]])
    return TissueRun(failure, tuple(final_records), total_ticks, total_ops, total_packets,
                     engine.dropped_messages, time.perf_counter() - started, tissue.network_spec_digest)
