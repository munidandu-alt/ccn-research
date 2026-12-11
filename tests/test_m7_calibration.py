from __future__ import annotations

import random
from fractions import Fraction

import numpy as np

from experiments.m7_calibration import (
    _eligibility_by_family,
    _false_accepted_ids,
    _marginal_flag,
    clopper_pearson_upper,
    load_committed_condition_table,
)
from experiments.m7_conditions import build_conditions, write_condition_table
from experiments.m7_data import SourceBlock
from experiments.m7_encoder import encode_sample
from experiments.m7_flat import FlatNSeq
from experiments.m7_fast_flat import FastFlat
from experiments.m7_evaluator import CandidateTruth, evaluate_population, evaluate_population_arrays
from experiments.m7_generators import (
    count_permutation_null,
    decoy_changed_features,
    edit_block_for_violation,
    edit_count_for_rate,
    order_null,
)
from experiments.m7_grammar import Candidate, generate_candidates
from experiments.m7_numpy_flat import NumpyFlat


def _candidate(candidate_id: str) -> Candidate:
    return next(candidate for candidate in generate_candidates() if candidate.candidate_id == candidate_id)


def test_condition_table_has_36_conditions_and_exact_registered_seed_range():
    conditions = build_conditions()
    assert len(conditions) == 36
    assert sum(condition.kind == "N1" for condition in conditions) == 2
    assert sum(condition.kind == "N2" for condition in conditions) == 2
    assert sum(condition.kind == "D" for condition in conditions) == 30
    assert sum(condition.kind == "N3" for condition in conditions) == 2
    assert conditions[0].registered_seed_start == 30_100_000
    assert conditions[-1].registered_seed_end == 30_171_999
    assert conditions[0].dry_seed_start == 30_900_300
    assert conditions[-1].dry_seed_end == 30_901_019


def test_order_null_preserves_counts_and_is_seed_deterministic():
    counts = np.asarray([[2, 1, 0], [0, 1, 2], [1, 0, 1]], dtype=np.int32)
    first_counts, first_ranks = order_null(counts, np.random.default_rng(41))
    repeat_counts, repeat_ranks = order_null(counts, np.random.default_rng(41))
    assert np.array_equal(first_counts, counts)
    assert np.array_equal(first_counts, repeat_counts)
    assert np.array_equal(first_ranks, repeat_ranks)
    assert np.all(first_ranks[counts == 0] == -1)
    assert np.all(first_ranks[counts > 0] >= 0)


def test_count_permutation_null_preserves_each_column_multiset_and_is_deterministic():
    counts = np.arange(36, dtype=np.int32).reshape(12, 3) % 5
    permuted, first = count_permutation_null(counts, np.random.default_rng(91))
    repeated, repeated_first = count_permutation_null(counts, np.random.default_rng(91))
    assert np.array_equal(permuted, repeated)
    assert np.array_equal(first, repeated_first)
    for column in range(counts.shape[1]):
        assert sorted(permuted[:, column].tolist()) == sorted(counts[:, column].tolist())


def test_registered_decoy_edits_falsify_each_target_and_are_deterministic():
    cases = (
        ("equality", _candidate("EQ:E1=E2"), ("E1", "E2")),
        ("implication", _candidate("IMP:E2->E1"), ("E1", "E2")),
        ("precedence", _candidate("PRE:E2->E1"), ("E1", "E2")),
        ("exclusion", _candidate("EXCL:E1,E2"), ("E1",)),
        ("bound", _candidate("BOUND:E1<=1"), ("E1",)),
    )
    for family, candidate, events in cases:
        block = encode_sample((SourceBlock("x", events, "calibration"),))[0]
        assert candidate.informative(block)
        assert not candidate.violates(block)
        edited = edit_block_for_violation(events, candidate, np.random.default_rng(63))
        edited_again = edit_block_for_violation(events, candidate, np.random.default_rng(63))
        edited_block = encode_sample((SourceBlock("x", edited, "calibration"),))[0]
        assert edited == edited_again
        assert candidate.informative(edited_block) and candidate.violates(edited_block), family


def test_decoy_population_target_becomes_false_and_selection_is_deterministic():
    cases = (
        (_candidate("EQ:E1=E2"), ("E1", "E2")),
        (_candidate("IMP:E2->E1"), ("E1", "E2")),
        (_candidate("PRE:E2->E1"), ("E1", "E2")),
        (_candidate("EXCL:E1,E2"), ("E1",)),
        (_candidate("BOUND:E1<=1"), ("E1",)),
    )
    for candidate, events in cases:
        blocks = [SourceBlock("blk_0", events, "calibration")]
        encoded = encode_sample(blocks)
        counts, first = NumpyFlat.arrays_from_encoded(encoded)
        changed_counts, changed_first, chosen = decoy_changed_features(
            blocks, candidate, 200, 1000, np.random.default_rng(102), counts, first
        )
        repeat_counts, repeat_first, repeat_chosen = decoy_changed_features(
            blocks, candidate, 200, 1000, np.random.default_rng(102), counts, first
        )
        assert chosen == repeat_chosen == (0,)
        assert np.array_equal(changed_counts, repeat_counts)
        assert np.array_equal(changed_first, repeat_first)
        decoy_counts, decoy_first = counts.copy(), first.copy()
        decoy_counts[list(chosen)] = changed_counts
        decoy_first[list(chosen)] = changed_first
        target_index = next(i for i, row in enumerate(generate_candidates()) if row.candidate_id == candidate.candidate_id)
        assert NumpyFlat().label_population(decoy_counts, decoy_first).truths[target_index] == "FALSE"


def test_vectorized_flat_matches_sequence_flat_on_random_fixtures_including_proofs():
    candidates = generate_candidates()
    epsilon, delta = Fraction(1, 5), Fraction(1, 20)
    for seed, size in ((3, 220), (17, 360), (29, 480)):
        rng = random.Random(seed)
        blocks = []
        for index in range(size):
            events: list[str] = []
            if rng.random() < 0.45:
                events.extend(("E1", "E2"))
            if rng.random() < 0.3:
                events.append("E3")
            if rng.random() < 0.2:
                events.append("E4")
            if rng.random() < 0.16:
                events.append("E5")
            rng.shuffle(events)
            blocks.append(SourceBlock(f"blk_{seed}_{index}", tuple(events), "calibration"))
        encoded = encode_sample(blocks)
        counts, first = NumpyFlat.arrays_from_encoded(encoded)
        sequence_result = FlatNSeq(candidates, epsilon, delta).mine(encoded)
        vector_result = NumpyFlat(candidates, epsilon, delta).mine(
            counts, first, np.arange(len(encoded), dtype=np.int64)
        )
        fast_result = FastFlat(candidates, epsilon, delta).mine(counts, first)
        for sequence, vector, fast in zip(
            sequence_result.records, vector_result.records, fast_result.records, strict=True
        ):
            sequence_refs = sequence.proof.informative_block_refs if sequence.proof else None
            vector_refs = vector.proof.informative_block_refs if vector.proof else None
            assert (sequence.status, sequence.n_L, sequence.v_L, sequence_refs) == (
                vector.status, vector.n_L, vector.v_L, vector_refs
            ), (seed, sequence.candidate.candidate_id)
            assert (sequence.status, sequence.n_L, sequence.v_L) == (
                fast.status, fast.n_L, fast.v_L
            ), (seed, sequence.candidate.candidate_id)


def test_fast_flat_population_label_cache_matches_full_recomputation_on_fixture():
    candidates = generate_candidates()
    fast = FastFlat(candidates)
    sources = (
        SourceBlock("a", ("E1", "E2", "E3"), "calibration"),
        SourceBlock("b", ("E1", "E2"), "calibration"),
        SourceBlock("c", ("E2", "E4"), "calibration"),
        SourceBlock("d", ("E1", "E1", "E2"), "calibration"),
        SourceBlock("e", ("E5",), "calibration"),
    )
    blocks = encode_sample(sources)
    counts, first = NumpyFlat.arrays_from_encoded(blocks)
    base = fast.label_population(counts, first)
    assert base == evaluate_population_arrays(candidates, counts, first)

    n1_counts, n1_first = order_null(counts, np.random.default_rng(311))
    n1_cached = fast.relabel_precedence(base, n1_counts, n1_first)
    assert n1_cached == evaluate_population_arrays(candidates, n1_counts, n1_first)

    n2_counts, n2_first = count_permutation_null(counts, np.random.default_rng(312))
    n2_cached = fast.label_population(n2_counts, n2_first)
    assert n2_cached == evaluate_population_arrays(candidates, n2_counts, n2_first)

    target = _candidate("EQ:E1=E2")
    changed_counts, changed_first, changed = decoy_changed_features(
        sources, target, 20, 100, np.random.default_rng(313), counts, first,
    )
    d_counts, d_first = counts.copy(), first.copy()
    d_counts[list(changed)] = changed_counts
    d_first[list(changed)] = changed_first
    d_cached = fast.update_population_labels(
        base, counts[list(changed)], first[list(changed)], changed_counts, changed_first
    )
    assert d_cached == evaluate_population_arrays(candidates, d_counts, d_first)
    assert base == evaluate_population_arrays(candidates, counts, first)  # N3 cache is unchanged.


def test_vectorized_evaluator_matches_full_rescan_on_fixture():
    blocks = encode_sample((
        SourceBlock("a", ("E1", "E2", "E3"), "calibration"),
        SourceBlock("b", ("E1", "E2"), "calibration"),
        SourceBlock("c", ("E2", "E4"), "calibration"),
    ))
    counts, first = NumpyFlat.arrays_from_encoded(blocks)
    candidates = generate_candidates()
    full = evaluate_population(candidates, blocks)
    vector = evaluate_population_arrays(candidates, counts, first)
    assert full == vector


def test_condition_table_round_trips_and_clopper_pearson_zero_hit_bound(tmp_path):
    table = tmp_path / "conditions.csv"
    write_condition_table(table)
    assert load_committed_condition_table(table) == build_conditions()
    upper = clopper_pearson_upper(0, 20)
    assert abs(upper - (1.0 - 0.05 ** (1 / 20))) < 1e-12
    assert clopper_pearson_upper(1, 20) > upper


def test_marginal_flags_match_registered_exclusion_and_implication_cases():
    exclusion = _candidate("EXCL:E1,E2")
    implication = _candidate("IMP:E2->E1")  # E2 implies E1
    both_present = NumpyFlat.arrays_from_encoded(encode_sample((
        SourceBlock("a", ("E1", "E2"), "calibration"),
        SourceBlock("b", ("E1", "E2"), "calibration"),
    )))[0]
    one_event_missing = NumpyFlat.arrays_from_encoded(encode_sample((
        SourceBlock("a", ("E1", "E2"), "calibration"),
        SourceBlock("b", ("E2",), "calibration"),
    )))[0]
    exclusion_marginal = NumpyFlat.arrays_from_encoded(encode_sample((
        SourceBlock("a", ("E2",), "calibration"),
        SourceBlock("b", ("E2",), "calibration"),
    )))[0]
    assert not _marginal_flag(exclusion, both_present)
    assert _marginal_flag(exclusion, exclusion_marginal)
    assert _marginal_flag(implication, both_present)
    assert not _marginal_flag(implication, one_event_missing)


def test_decoy_eligibility_reads_separate_evaluator_records():
    candidate = _candidate("EQ:E1=E2")
    labels = (CandidateTruth(candidate.candidate_id, 24_000, 0, "TRUE"),)
    result = _eligibility_by_family(labels, (candidate,), minimum_informative=20_000)
    assert result["equality"] == (0,)
    false_labels = (CandidateTruth(candidate.candidate_id, 24_000, 1_000, "FALSE"),)
    result = _eligibility_by_family(false_labels, (candidate,), minimum_informative=20_000)
    assert result["equality"] == ()


def test_false_acceptance_check_reads_separate_evaluator_records():
    labels = (
        CandidateTruth("EQ:E1=E2", 24_000, 1_000, "FALSE"),
        CandidateTruth("IMP:E2->E1", 24_000, 0, "TRUE"),
    )
    index = {record.candidate_id: i for i, record in enumerate(labels)}
    assert _false_accepted_ids(list(index), index, labels) == ["EQ:E1=E2"]
