from __future__ import annotations

import gzip

import pytest

from experiments.m7_dataset_lock import event_statistics, write_manifest


def test_split_manifest_rerun_reproduces_hash(tmp_path):
    rows = [("blk_3", "holdout"), ("blk_1", "train"), ("blk_2", "calibration")]
    first = tmp_path / "first.csv.gz"
    second = tmp_path / "second.csv.gz"

    first_hash = write_manifest(rows, first)
    second_hash = write_manifest(rows, second)

    assert first_hash == second_hash
    assert first.read_bytes() == second.read_bytes()
    with gzip.open(first, "rt", encoding="utf-8", newline="") as stream:
        assert stream.read() == (
            "block_id,window\n"
            "blk_1,train\n"
            "blk_2,calibration\n"
            "blk_3,holdout\n"
        )


def test_event_statistics_refuses_holdout_window():
    traces = {"blk_1": ["E1", "E1"], "blk_2": ["E2"]}
    windows = {"blk_1": "train", "blk_2": "holdout"}

    with pytest.raises(ValueError, match="forbidden"):
        event_statistics(traces, windows, ("holdout",))


def test_event_statistics_reports_only_training_and_calibration():
    traces = {"blk_1": ["E1", "E1"], "blk_2": ["E1", "E2"], "blk_3": ["E2"]}
    windows = {"blk_1": "train", "blk_2": "calibration", "blk_3": "holdout"}

    stats = event_statistics(traces, windows, ("train", "calibration"))

    assert stats["train"]["E1"] == {"block_frequency": 1, "occurrence_count": 2}
    assert stats["calibration"]["E1"] == {"block_frequency": 1, "occurrence_count": 1}
    assert stats["calibration"]["E2"] == {"block_frequency": 1, "occurrence_count": 1}
