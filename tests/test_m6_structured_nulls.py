import pytest

from ccn.primitives.hypothesis import M6_CANDIDATES, CommutativityLaw
from experiments.experiment_006_m6_calibration import (
    CALIBRATION_INITIAL_RANGE_STOP, CALIBRATION_RUNS, CALIBRATION_SEED_START,
    merge_source_results,
)
from experiments.m6_structured_nulls import law_holds, structured_null_sources
from experiments.worlds_m12 import split
from ccn.primitives.m6_law import CalibrationCell


@pytest.mark.parametrize("candidate", M6_CANDIDATES)
def test_each_structured_null_is_deterministic_near_law_and_target_false(candidate):
    sources = structured_null_sources(candidate)
    assert sources
    for source in sources:
        generated = source.generate(candidate, seed=12_345)
        repeated = source.generate(candidate, seed=12_345)
        table = generated.as_mapping()
        parent = generated.parent_mapping()

        assert len(table) == 64
        assert generated == repeated
        assert not law_holds(table, candidate)

        if source.family == "nonabelian-relabel":
            assert generated.changed_keys == ()
            passing = sum(table[(a, b)] == table[(b, a)]
                          for a in range(8) for b in range(a + 1, 8))
            assert 0.5 <= passing / 28 < 1.0
        else:
            assert law_holds(parent, candidate)
            assert len(generated.changed_keys) == source.mutation_count
            assert sum(table[key] != parent[key] for key in table) == source.mutation_count


def test_commutativity_structured_nulls_are_relabelled_nonabelian_groups():
    sources = structured_null_sources(CommutativityLaw())
    assert tuple(source.source_id for source in sources) == (
        "nonabelian-relabel:D4", "nonabelian-relabel:Q8",
        "abelian-group-one-entry:C8", "abelian-group-one-entry:Z2^3",
    )


def test_abelian_commutativity_controls_mutate_exactly_one_group_entry():
    sources = structured_null_sources(CommutativityLaw())
    for source in sources[2:]:
        generated = source.generate(CommutativityLaw(), seed=19)
        assert source.mutation_count == 1
        assert len(generated.changed_keys) == 1
        assert law_holds(generated.parent_mapping(), CommutativityLaw())
        assert not law_holds(generated.as_mapping(), CommutativityLaw())


def test_registered_calibration_uses_disjoint_10000_seed_range():
    assert CALIBRATION_RUNS == 10_000
    assert (CALIBRATION_SEED_START, CALIBRATION_INITIAL_RANGE_STOP) == (12_000, 21_999)


def test_source_worker_merge_is_deterministic_and_canonical():
    first = (
        "z-source",
        (CalibrationCell("COMMUTATIVITY", "z-condition", (4,), (1,)),),
        ({"law_id": "COMMUTATIVITY", "condition_id": "z-condition"},),
    )
    second = (
        "a-source",
        (CalibrationCell("ASSOCIATIVITY", "a-condition", (5,), (0,)),),
        ({"law_id": "ASSOCIATIVITY", "condition_id": "a-condition"},),
    )
    forward = merge_source_results((first, second))
    reverse = merge_source_results((second, first))
    assert forward == reverse
    assert tuple(cell.law_id for cell in forward[0]) == (
        "ASSOCIATIVITY", "COMMUTATIVITY",
    )


@pytest.mark.parametrize("candidate,source_index", [
    (M6_CANDIDATES[11], 0),  # near-left projection, one changed key
    (M6_CANDIDATES[13], 0),  # near-constant zero, one changed key
])
@pytest.mark.parametrize("regime", [32, 48])
def test_mutation_location_is_independent_of_split_seed(candidate, source_index, regime):
    source = structured_null_sources(candidate)[source_index]
    seeds = range(2_000)
    seen = 0
    for seed in seeds:
        generated = source.generate(candidate, seed)
        training, _ = split(generated.as_mapping(), seed, regime)
        train_keys = {(a, b) for a, b, _value in training}
        seen += any(key in train_keys for key in generated.changed_keys)
    trials = len(seeds)
    expected = regime / 64
    standard_error = (expected * (1 - expected) / trials) ** 0.5
    observed = seen / trials
    assert abs(observed - expected) <= 4 * standard_error
