from collections import Counter

import pytest

from ccn.primitives.law import ACCEPTED, PENDING, REJECTED, RETRACTED
from ccn.primitives.signals import LawGateStatus
from ccn.types import PredictionStatus as S
from experiments.m5_network import M5CCNMicroBenchmark
from experiments.worlds_m12 import split, world


LEFT_PROJECTION_KEYS = (
    (0, 2), (0, 6), (1, 0), (1, 5), (2, 0), (2, 2), (2, 3), (2, 6),
    (3, 1), (3, 2), (3, 6), (3, 7), (4, 0), (4, 5), (4, 7), (5, 6),
    (6, 0), (6, 1), (6, 2), (6, 5), (7, 0), (7, 1),
)


def test_m5_cells_receive_only_presented_training_facts_and_sync_accepted_law():
    training_rows = tuple((a, b, a) for a, b in LEFT_PROJECTION_KEYS)
    model = M5CCNMicroBenchmark.new_case(law_mode="clean")
    model.fit(training_rows)

    expected = Counter(training_rows)
    expected_supports = tuple((*key, count) for key, count in sorted(expected.items()))
    assert model.law_record.status == ACCEPTED
    assert model.law_record.fact_supports == expected_supports
    version = model.law_record.version
    for lane in range(3):
        assert model.engine.transient_state(f"gt{lane}")[2:] == (
            version, int(LawGateStatus.ACCEPTED),
        )


def test_heldout_pair_before_law_threshold_is_unknown():
    table = world("D4", 0)
    seen, heldout = split(table, 0, 4)
    training_rows = tuple((a, b, value) for a, b, value in seen)
    model = M5CCNMicroBenchmark.new_case(law_mode="clean")
    model.fit(training_rows)

    assert model.law_record.status == PENDING
    prediction = model.predict_pair(*heldout[0][:2])
    assert prediction.status is S.UNKNOWN
    assert prediction.predicate is None


def test_retraction_invalidates_versioned_law_answer_cache():
    model = M5CCNMicroBenchmark.new_case(law_mode="clean")
    model.fit(tuple((a, b, a) for a, b in LEFT_PROJECTION_KEYS))
    assert model.law_record.status == ACCEPTED
    model.cache_law_answer(63, 5)
    assert model.cached_law_answer(63) == 5

    model.partial_fit(((0, 0, 1),))

    assert model.law_record.status == RETRACTED
    assert model.cached_law_answer(63) is None
    assert all(
        status != int(LawGateStatus.ACCEPTED)
        for _, status in (model.engine.transient_state(f"gt{lane}")[2:]
                          for lane in range(3))
    )


def test_rejected_case_record_cannot_reach_next_fresh_case():
    first = M5CCNMicroBenchmark.new_case(law_mode="clean")
    first.fit(tuple((a, b, value) for (a, b), value in world("R", 0).items()))
    assert first.law_record.status == REJECTED
    assert first.engine.transient_state("gt0")[3] == int(LawGateStatus.REJECTED)

    second = M5CCNMicroBenchmark.new_case(law_mode="clean")
    second.fit(((0, 1, 0),))
    assert second is not first
    assert second.engine is not first.engine
    assert second.law_record.status == PENDING
    assert second.engine.transient_state("gt0")[2:] == (
        second.law_record.version, int(LawGateStatus.UNAVAILABLE),
    )


def test_noisy_evidence_requires_exactly_sixteen_repeats_per_pair():
    model = M5CCNMicroBenchmark.new_case(law_mode="noisy")
    with pytest.raises(ValueError, match="exactly 16 observations per pair"):
        model.fit(((2, 3, 2),) * 15)

    model = M5CCNMicroBenchmark.new_case(law_mode="noisy")
    model.fit(((2, 3, 2),) * 16)
    assert model.law_record.fact_supports == ((2, 3, 2, 16),)
    assert model.law_record.status == PENDING
