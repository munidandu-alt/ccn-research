import pytest

from ccn.primitives.hypothesis import M6_CANDIDATES, CommutativityLaw
from experiments.experiment_006_m6_calibration import (
    CALIBRATION_RUNS, CALIBRATION_SEED_START, CALIBRATION_SEED_STOP,
)
from experiments.m6_structured_nulls import law_holds, structured_null_sources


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
    )


def test_registered_calibration_uses_disjoint_10000_seed_range():
    assert CALIBRATION_RUNS == 10_000
    assert (CALIBRATION_SEED_START, CALIBRATION_SEED_STOP) == (12_000, 21_999)
