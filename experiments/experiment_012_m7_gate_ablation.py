"""Registered M7 gate ablation on train and calibration windows only."""

from __future__ import annotations

import csv
import hashlib
import gzip
import itertools
import json
import os
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from experiments.m7_acceptance import acceptance_test, minimum_n_for_violations
from experiments.m7_constants import DELTA, EPSILON, RESULTS_ROOT
from experiments.m7_data import DatasetLoader, SourceBlock, sample_training_blocks
from experiments.m7_encoder import encode_sample
from experiments.m7_fast_flat import FastFlat
from experiments.m7_grammar import generate_candidates
from experiments.m7_numpy_flat import NumpyFlat


SEEDS = tuple(range(30_000_000, 30_000_005))
TRAIN_SIZE = 64_000
ARMS = (
    "exact_gate",
    "ungated_exact_rules",
    "support_98",
    "support_98_plus_gate_minimum_n",
)
OUT_DIR = RESULTS_ROOT / "gate_ablation"


def load_calibration_blocks(loader: DatasetLoader) -> tuple[list[SourceBlock], list[bool]]:
    """Load calibration rows only; do not retain or evaluate holdout rows."""
    assignments: dict[str, str] = {}
    with gzip.open(loader.manifest_path, "rt", encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            window = row["window"]
            if window in {"train", "calibration"}:
                assignments[row["block_id"]] = window

    calibration_labels: dict[str, str] = {}
    with loader.labels_path.open("r", encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            block_id = row["BlockId"]
            if assignments.get(block_id) == "calibration":
                calibration_labels[block_id] = row["Label"]

    blocks: list[SourceBlock] = []
    with loader.traces_path.open("r", encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            block_id = row["BlockId"]
            label = calibration_labels.get(block_id)
            if label is None:
                continue
            events = tuple(part for part in row["Features"].strip("[]").split(",") if part)
            blocks.append(SourceBlock(block_id, events, "calibration"))

    found = {block.block_id for block in blocks}
    if found != set(calibration_labels):
        raise ValueError("Calibration labels and traces do not contain the same block IDs")
    labels = [calibration_labels[block.block_id] == "Anomaly" for block in blocks]
    if sum(labels) != 4_062 or len(labels) - sum(labels) != 111_645:
        raise ValueError("Calibration window counts differ from the frozen dataset lock")
    return blocks, labels


def accepted_by_arm(records) -> dict[str, set[int]]:
    accepted = {arm: set() for arm in ARMS}
    min_n_cache: dict[int, int] = {}
    for index, record in enumerate(records):
        n, v = record.n_L, record.v_L
        if n == 0:
            continue
        if acceptance_test(n, v, EPSILON, DELTA).accepted:
            accepted["exact_gate"].add(index)
        if v == 0:
            accepted["ungated_exact_rules"].add(index)
        if 1.0 - v / n >= 0.98:
            accepted["support_98"].add(index)
            if v not in min_n_cache:
                min_n_cache[v] = minimum_n_for_violations(v, EPSILON, DELTA)
            if n >= min_n_cache[v]:
                accepted["support_98_plus_gate_minimum_n"].add(index)
    return accepted


def score_replicate(records, candidates, calibration_encoded, labels: list[bool], seed: int) -> list[dict]:
    accepted = accepted_by_arm(records)
    counts, first = NumpyFlat.arrays_from_encoded(calibration_encoded)
    y_true = np.asarray(labels, dtype=bool)
    normal = ~y_true
    pred = {arm: np.zeros(len(labels), dtype=bool) for arm in ARMS}
    rule_valid: dict[str, int] = {arm: 0 for arm in ARMS}
    rule_defined: dict[str, int] = {arm: 0 for arm in ARMS}

    # Evaluate each candidate's validation violation mask once and reuse it
    # across the four arms. No world labels enter this path.
    for index, candidate in enumerate(candidates):
        active = [arm for arm in ARMS if index in accepted[arm]]
        if not active:
            continue
        informative, violates = FastFlat._masks(candidate, counts, first)
        bad = informative & violates
        n_normal = int(np.count_nonzero(informative & normal))
        v_normal = int(np.count_nonzero(bad & normal))
        for arm in active:
            if n_normal:
                rule_defined[arm] += 1
                if v_normal / n_normal <= EPSILON:
                    rule_valid[arm] += 1
            pred[arm] |= bad

    rows: list[dict] = []
    for arm in ARMS:
        p = pred[arm]
        tp = int(np.count_nonzero(p & y_true))
        fp = int(np.count_nonzero(p & ~y_true))
        fn = int(np.count_nonzero(~p & y_true))
        tn = int(np.count_nonzero(~p & ~y_true))
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        rows.append({
            "seed": seed,
            "arm": arm,
            "rules_accepted": len(accepted[arm]),
            "rule_precision": rule_valid[arm] / rule_defined[arm] if rule_defined[arm] else None,
            "rules_defined": rule_defined[arm],
            "rules_valid": rule_valid[arm],
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "tn": tn,
            "precision": precision,
            "recall": recall,
            "f1": f1,
        })
    return rows


def _mean(rows: list[dict], column: str) -> float | None:
    values = [float(row[column]) for row in rows if row[column] is not None]
    return float(np.mean(values)) if values else None


def _bootstrap_interval(rows: list[dict], column: str) -> tuple[float | None, float | None]:
    values = [row[column] for row in rows]
    if any(value is None for value in values):
        return None, None
    samples = []
    for indices in itertools.product(range(len(rows)), repeat=len(rows)):
        samples.append(float(np.mean([values[index] for index in indices])))
    lower, upper = np.quantile(np.asarray(samples), [0.025, 0.975], method="linear")
    return float(lower), float(upper)


def summarize(rows: list[dict]) -> tuple[list[dict], dict]:
    per_arm = {arm: [row for row in rows if row["arm"] == arm] for arm in ARMS}
    summary: list[dict] = []
    columns = ("rules_accepted", "rule_precision", "tp", "fp", "fn", "tn", "precision", "recall", "f1")
    for arm in ARMS:
        item = {"arm": arm}
        for column in columns:
            item[column + "_mean"] = _mean(per_arm[arm], column)
            lo, hi = _bootstrap_interval(per_arm[arm], column)
            item[column + "_ci95_low"] = lo
            item[column + "_ci95_high"] = hi
        summary.append(item)

    non_gate = ARMS[1:]
    best = max(non_gate, key=lambda arm: _mean(per_arm[arm], "f1") or 0.0)
    difference_rows = []
    for seed in SEEDS:
        gate_row = next(row for row in per_arm["exact_gate"] if row["seed"] == seed)
        best_row = next(row for row in per_arm[best] if row["seed"] == seed)
        difference_rows.append({
            "rule_precision": (
                gate_row["rule_precision"] - best_row["rule_precision"]
                if gate_row["rule_precision"] is not None and best_row["rule_precision"] is not None
                else None
            ),
            "precision": gate_row["precision"] - best_row["precision"],
            "f1": gate_row["f1"] - best_row["f1"],
        })
    differences = {}
    for metric in ("rule_precision", "precision", "f1"):
        differences[metric] = {
            "mean": _mean(difference_rows, metric),
            "ci95": _bootstrap_interval(difference_rows, metric),
        }
    rule_delta = differences["rule_precision"]
    precision_delta = differences["precision"]
    f1_delta = differences["f1"]
    if (rule_delta["mean"] is not None and f1_delta["mean"] is not None
            and rule_delta["mean"] >= 0.05 and f1_delta["mean"] >= -0.01):
        verdict = "HELPFUL"
    elif (rule_delta["ci95"][1] is not None and precision_delta["ci95"][1] is not None
          and f1_delta["ci95"][1] is not None and rule_delta["ci95"][1] < 0.05
          and precision_delta["ci95"][1] <= 0.0 and f1_delta["ci95"][1] <= 0.0):
        verdict = "NOT_HELPFUL"
    else:
        verdict = "INCONCLUSIVE"
    return summary, {"best_non_gate_arm_by_mean_f1": best, "paired_differences": differences,
                     "preregistered_verdict": verdict}


def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        raise ValueError(f"No rows to write to {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    if os.environ.get("M7_OPEN_HOLDOUT") == "1":
        raise RuntimeError("Refusing to run while the holdout-open flag is set")
    loader = DatasetLoader()
    train_blocks = loader.load_normal_blocks("train")
    calibration_blocks, calibration_labels = load_calibration_blocks(loader)
    calibration_encoded = encode_sample(calibration_blocks)
    candidates = generate_candidates()
    fast = FastFlat(candidates)
    replicate_rows: list[dict] = []
    start_wall = time.perf_counter()
    start_cpu = time.process_time()

    for seed in SEEDS:
        sample = sample_training_blocks(train_blocks, TRAIN_SIZE, seed)
        encoded = encode_sample(sample)
        counts, first = NumpyFlat.arrays_from_encoded(encoded)
        fitted = fast.mine(counts, first)
        replicate_rows.extend(score_replicate(
            fitted.records, candidates, calibration_encoded, calibration_labels, seed
        ))

    wall_seconds = time.perf_counter() - start_wall
    process_cpu_seconds = time.process_time() - start_cpu
    summary_rows, decision = summarize(replicate_rows)
    write_csv(OUT_DIR / "replicates.csv", replicate_rows)
    write_csv(OUT_DIR / "summary.csv", summary_rows)
    metadata = {
        "status": "COMPLETE",
        "preregistration_commit": "1afe9661605faa393d26826b23717f90be116a80",
        "source_commit": subprocess.run(["git", "rev-parse", "HEAD"], check=True,
                                         capture_output=True, text=True).stdout.strip(),
        "runner_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "start_utc": datetime.fromtimestamp(time.time() - wall_seconds, timezone.utc).isoformat(),
        "end_utc": datetime.now(timezone.utc).isoformat(),
        "training_size": TRAIN_SIZE,
        "training_seeds": list(SEEDS),
        "training_normal_blocks_per_replicate": TRAIN_SIZE,
        "calibration_blocks": len(calibration_labels),
        "calibration_anomalies": int(sum(calibration_labels)),
        "calibration_normals": len(calibration_labels) - int(sum(calibration_labels)),
        "candidate_count": len(candidates),
        "holdout_loaded": False,
        "holdout_environment_variable_set": False,
        "wall_seconds": wall_seconds,
        "process_cpu_seconds": process_cpu_seconds,
        "decision": decision,
    }
    (OUT_DIR / "run_meta.json").write_text(json.dumps(metadata, indent=2, sort_keys=True) + "\n",
                                           encoding="utf-8")
    print(json.dumps(metadata, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
