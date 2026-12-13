import pytest

from experiments.experiment_011_m7_step7 import (
    _cluster_bootstrap,
    _cluster_bootstrap_pooled,
    _cp_interval,
    _metrics,
    _predict_miner,
    open_holdout_evaluation,
)


def test_cluster_bootstrap_is_exact_and_deterministic_for_five_replicates():
    values = [0.2, 0.4, 0.6, 0.8, 1.0]
    first = _cluster_bootstrap(values)
    second = _cluster_bootstrap(values)
    assert first == second
    assert first[0] <= sum(values) / len(values) <= first[1]


def test_pooled_cluster_bootstrap_reports_valid_resample_count():
    low, high, valid = _cluster_bootstrap_pooled([(5, 5)] * 5)
    assert (low, high, valid) == (1.0, 1.0, 3125)
    assert _cluster_bootstrap_pooled([(0, 0)] * 5) == (None, None, 0)


def test_candidate_clopper_pearson_interval_handles_zero_violations():
    low, high = _cp_interval(0, 100)
    assert low == 0.0
    assert 0.0 < high < 0.05


def test_binary_metrics_return_exact_confusion_counts():
    result = _metrics([0, 0, 1, 1], [0, 1, 1, 0])
    assert (result["tp"], result["fp"], result["fn"], result["tn"]) == (1, 1, 1, 1)
    assert result["precision"] == result["recall"] == result["f1"] == 0.5
    assert result["false_positive_rate"] == 0.5


def test_step7_refuses_a_preopened_holdout(monkeypatch):
    monkeypatch.setenv("M7_OPEN_HOLDOUT", "1")
    with pytest.raises(RuntimeError, match="must be unset"):
        open_holdout_evaluation()


def test_serialized_invariant_miner_prediction_matches_linear_rule():
    import numpy as np

    counts = np.asarray([[2, 1], [1, 1], [0, 1]], dtype=np.int64)
    invariants = [{"cols": [0, 1], "theta": [1, -1]}]
    assert _predict_miner(invariants, counts).tolist() == [True, False, True]
