from __future__ import annotations

from experiments.m7_data import SourceBlock
from experiments.m7_encoder import encode_sample
from experiments.m7_flat import FlatNSeq
from experiments.m7_tissue import (
    BLOCK_FRAME, M7Mx, build_m7_tissue, run_m7_tissue, _m7_block_obs_packets,
)


def _blocks():
    return encode_sample((
        SourceBlock("a", ("E1", "E1", "E2"), "train"),
        SourceBlock("b", ("E1", "E3", "E4", "E4"), "train"),
        SourceBlock("c", ("E2", "E3"), "train"),
    ))


def _pending(result):
    assert len(result.records) == 2523
    assert all(status == "PENDING" for _, status, _, _ in result.records)


def test_fixed_graph_has_32_cells_and_disjoint_candidate_partition():
    tissue = build_m7_tissue()
    assert len(tissue.cell_ids) == 32
    assert len(set(tissue.cell_ids)) == 32
    mx = [cell for cell in tissue.engine._cells.values() if isinstance(cell, M7Mx)]
    shards = [set(range(cell.shard_index, 2523, 16)) for cell in mx]
    assert len(mx) == 16
    assert set.union(*shards) == set(range(2523))
    assert sum(len(shard) for shard in shards) == 2523
    assert all(not (shards[i] & shards[j]) for i in range(16) for j in range(i))


def test_engine_tissue_matches_flat_n_on_all_candidate_records():
    blocks = _blocks()
    tissue_result = run_m7_tissue(blocks)
    flat = FlatNSeq().mine(blocks)
    expected = {r.candidate.candidate_id: (r.status, r.n_L, r.v_L) for r in flat.records}
    observed = {candidate_id: (status, n, v) for candidate_id, status, n, v in tissue_result.records}
    assert tissue_result.status == "OK"
    assert observed == expected


def test_same_sample_twice_has_identical_states_and_operation_counts():
    blocks = _blocks()
    a, b = run_m7_tissue(blocks), run_m7_tissue(blocks)
    assert a.status == b.status == "OK"
    assert a.records == b.records
    assert (a.ticks, a.operations, a.packets, a.dropped_packets,
            a.network_spec_digest) == (b.ticks, b.operations, b.packets,
                                       b.dropped_packets, b.network_spec_digest)


def test_encoder_cell_isolates_each_block_from_other_blocks():
    def encoded_frame(blocks):
        tissue = build_m7_tissue()
        for packet in _m7_block_obs_packets(blocks):
            tissue.engine.submit(packet)
        tissue.engine.tick()  # En executes inside the engine.
        records = [r for r in tissue.engine.causal_log if r.cell_id == "en0"]
        return {p.payload[0]: p.payload[2:60] for r in records for p in r.emitted if p.kind == BLOCK_FRAME}

    first = encode_sample((SourceBlock("a", ("E1", "E1", "E2"), "train"),))
    pair = encode_sample((
        SourceBlock("a", ("E1", "E1", "E2"), "train"),
        SourceBlock("b", ("E9", "E9", "E8", "E8", "E8"), "train"),
    ))
    assert encoded_frame(first)[0] == encoded_frame(pair)[0]


def test_budget_exhaustion_leaves_every_candidate_pending():
    result = run_m7_tissue(_blocks()[:1], operation_budget=10)
    assert result.status == "BUDGET_EXHAUSTED"
    _pending(result)


def test_max_ticks_leaves_every_candidate_pending():
    result = run_m7_tissue(_blocks()[:1], max_ticks=1)
    assert result.status == "MAX_TICKS"
    _pending(result)


def test_external_mailbox_overflow_leaves_every_candidate_pending():
    result = run_m7_tissue(_blocks()[:1], mailbox_capacity=1)
    assert result.status == "INCOMPLETE"
    _pending(result)


def test_internal_packet_drop_leaves_every_candidate_pending():
    result = run_m7_tissue(_blocks()[:1], mailbox_capacity=2)
    assert result.status == "INCOMPLETE"
    assert result.dropped_packets > 0
    _pending(result)


def test_sample_budget_rejection_leaves_every_candidate_pending():
    result = run_m7_tissue(_blocks(), sample_operation_budget=1)
    assert result.status == "BUDGET_EXHAUSTED"
    _pending(result)
