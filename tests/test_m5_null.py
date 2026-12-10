import random

from experiments.experiment_004_m5_null import (
    cluster_bootstrap_interval, is_associative, sample_nonassociative_table,
    wilson_interval,
)


def test_null_sampler_returns_nonassociative_table():
    table = sample_nonassociative_table(random.Random(19))
    assert len(table) == 64
    assert not is_associative(table)


def test_null_confidence_intervals_are_bounded():
    low, high = wilson_interval(0, 2_000)
    assert 0.0 <= low <= high < 0.01
    cluster_low, cluster_high = cluster_bootstrap_interval(
        ((False, False), (False, True), (True, True)),
        resamples=200, seed=7,
    )
    assert 0.0 <= cluster_low <= cluster_high <= 1.0
