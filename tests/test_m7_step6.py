from collections import Counter
from inspect import signature

from experiments.experiment_009_m7_step6 import (
    CANDIDATE_COUNT,
    SAMPLE_SIZES,
    Z3_CPU_CAP_SECONDS,
    run_z3_sample,
    select_z3_instances,
)
from experiments.m7_comparators import z3_check


def test_a6_z3_selection_is_14_regime_stratified_instances_and_deterministic():
    first = select_z3_instances()
    second = select_z3_instances()
    assert first == second
    assert len(first) == 14
    primary = [row for row in first if row["frame"] == "primary"]
    identity = [row for row in first if row["frame"] == "identity"]
    assert Counter(row["regime"] for row in primary) == {n: 4 for n in SAMPLE_SIZES}
    assert Counter(row["regime"] for row in identity) == {16_000: 1, 64_000: 1}
    assert len({(row["frame"], row["regime"], row["condition_id"], row["seed"])
                for row in first}) == 14


def test_z3_timeout_is_configurable_and_cap_can_stop_before_first_candidate():
    assert signature(z3_check).parameters["timeout_ms"].default == 10_000
    result = z3_check((), timeout_ms=1_000, continue_check=lambda: False)
    assert result.interrupted
    assert result.attempted == 0
    assert result.timeouts == 0
    assert len(result.rows) == CANDIDATE_COUNT
    assert all(row.status == "PENDING" and not row.timed_out for row in result.rows)


def test_z3_sample_rejects_prior_attempt_time_at_or_above_cumulative_cap(tmp_path):
    try:
        run_z3_sample(tmp_path, prior_z3_cpu_seconds=Z3_CPU_CAP_SECONDS)
    except ValueError as exc:
        assert "remaining 24-hour cap" in str(exc)
    else:
        raise AssertionError("prior CPU time at the cap must be rejected")
