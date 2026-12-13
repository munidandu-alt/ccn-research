"""Post-hoc calibration-only diagnostic for a fixed evidence floor.

This reads the frozen 64k training candidate counts and scores the original
exact gate beside a fixed 12,433-block + 98%-support rule on calibration only.
It deliberately never requests or evaluates the sealed holdout.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import itertools
import json
import os
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from experiments.experiment_012_m7_gate_ablation import load_calibration_blocks
from experiments.m7_acceptance import acceptance_test
from experiments.m7_constants import DELTA, EPSILON, RESULTS_ROOT
from experiments.m7_data import DatasetLoader
from experiments.m7_encoder import encode_sample
from experiments.m7_fast_flat import FastFlat
from experiments.m7_grammar import generate_candidates
from experiments.m7_numpy_flat import NumpyFlat


TRAINING_CANDIDATES = RESULTS_ROOT / "step7" / "training_candidates.csv.gz"
OUTPUT_DIR = RESULTS_ROOT / "gate_ablation" / "posthoc_fixed_floor"
SEEDS = tuple(range(30_000_000, 30_000_005))
TRAIN_SIZE = 64_000
FIXED_FLOOR = 12_433
ARMS = ("exact_gate_reference", "support_98_plus_fixed_n_12433")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _load_frozen_records(candidates) -> dict[int, list[dict]]:
    by_seed: dict[int, list[dict]] = {seed: [] for seed in SEEDS}
    with gzip.open(TRAINING_CANDIDATES, "rt", encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            if int(row["n"]) != TRAIN_SIZE:
                continue
            seed = int(row["seed"])
            if seed not in by_seed:
                continue
            by_seed[seed].append(row)
    expected_ids = [candidate.candidate_id for candidate in candidates]
    for seed, rows in by_seed.items():
        rows.sort(key=lambda row: expected_ids.index(row["candidate_id"]))
        if [row["candidate_id"] for row in rows] != expected_ids:
            raise ValueError(f"Frozen candidate rows do not match the grammar for seed {seed}")
    return by_seed


def _accepted_sets(rows: list[dict]) -> dict[str, set[int]]:
    exact: set[int] = set()
    fixed: set[int] = set()
    for index, row in enumerate(rows):
        n, v = int(row["n_L"]), int(row["v_L"])
        if n == 0:
            continue
        if acceptance_test(n, v, EPSILON, DELTA).accepted:
            exact.add(index)
        if n >= FIXED_FLOOR and 1.0 - v / n >= 0.98:
            fixed.add(index)
    return {ARMS[0]: exact, ARMS[1]: fixed}


def _score_seed(records, candidates, counts, first, labels: list[bool], seed: int) -> list[dict]:
    accepted = _accepted_sets(records)
    y_true = np.asarray(labels, dtype=bool)
    normal = ~y_true
    predictions = {arm: np.zeros(len(labels), dtype=bool) for arm in ARMS}
    valid = {arm: 0 for arm in ARMS}
    defined = {arm: 0 for arm in ARMS}

    for index, candidate in enumerate(candidates):
        active_arms = [arm for arm in ARMS if index in accepted[arm]]
        if not active_arms:
            continue
        informative, violates = FastFlat._masks(candidate, counts, first)
        invalid = informative & violates
        n_normal = int(np.count_nonzero(informative & normal))
        v_normal = int(np.count_nonzero(invalid & normal))
        for arm in active_arms:
            if n_normal:
                defined[arm] += 1
                if v_normal / n_normal <= EPSILON:
                    valid[arm] += 1
            predictions[arm] |= invalid

    output: list[dict] = []
    for arm in ARMS:
        pred = predictions[arm]
        tp = int(np.count_nonzero(pred & y_true))
        fp = int(np.count_nonzero(pred & ~y_true))
        fn = int(np.count_nonzero(~pred & y_true))
        tn = int(np.count_nonzero(~pred & ~y_true))
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        output.append({
            "seed": seed,
            "arm": arm,
            "rules_accepted": len(accepted[arm]),
            "rules_defined": defined[arm],
            "rules_valid": valid[arm],
            "rule_precision": valid[arm] / defined[arm] if defined[arm] else None,
            "tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "precision": precision, "recall": recall, "f1": f1,
        })
    return output


def _bootstrap(values: list[float | None]) -> tuple[float | None, float | None]:
    if any(value is None for value in values):
        return None, None
    means = [float(np.mean([values[i] for i in indices]))
             for indices in itertools.product(range(len(values)), repeat=len(values))]
    lo, hi = np.quantile(np.asarray(means), [0.025, 0.975], method="linear")
    return float(lo), float(hi)


def _summary(rows: list[dict]) -> tuple[list[dict], list[dict]]:
    metric_columns = ("rules_accepted", "rule_precision", "tp", "fp", "fn", "tn",
                      "precision", "recall", "f1")
    output: list[dict] = []
    per_arm = {arm: [row for row in rows if row["arm"] == arm] for arm in ARMS}
    for arm in ARMS:
        record = {"arm": arm}
        for metric in metric_columns:
            vals = [row[metric] for row in per_arm[arm]]
            record[metric + "_mean"] = (
                float(np.mean([v for v in vals if v is not None]))
                if any(v is not None for v in vals) else None
            )
            low, high = _bootstrap(vals)
            record[metric + "_ci95_low"] = low
            record[metric + "_ci95_high"] = high
        output.append(record)

    paired: list[dict] = []
    for seed in SEEDS:
        gate = next(r for r in per_arm[ARMS[0]] if r["seed"] == seed)
        fixed = next(r for r in per_arm[ARMS[1]] if r["seed"] == seed)
        paired.append({"seed": seed, **{
            metric + "_difference_fixed_minus_exact": (
                fixed[metric] - gate[metric]
                if fixed[metric] is not None and gate[metric] is not None else None
            )
            for metric in ("rules_accepted", "rule_precision", "precision", "recall", "f1")
        }})
    paired_replicates = paired.copy()
    for metric in ("rules_accepted", "rule_precision", "precision", "recall", "f1"):
        values = [row[metric + "_difference_fixed_minus_exact"] for row in paired_replicates]
        low, high = _bootstrap(values)
        paired.append({
            "seed": "MEAN_AND_CI95",
            "metric": metric,
            "difference_fixed_minus_exact_mean": float(np.mean([v for v in values if v is not None]))
                if any(v is not None for v in values) else None,
            "ci95_low": low,
            "ci95_high": high,
        })
    return output, paired


def _write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        raise ValueError(f"No rows to write to {path}")
    keys = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=keys)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    if os.environ.get("M7_OPEN_HOLDOUT") == "1":
        raise RuntimeError("Refusing to run while the holdout-open flag is set")
    candidates = generate_candidates()
    frozen = _load_frozen_records(candidates)
    loader = DatasetLoader()
    calibration_blocks, labels = load_calibration_blocks(loader)
    calibration_encoded = encode_sample(calibration_blocks)
    counts, first = NumpyFlat.arrays_from_encoded(calibration_encoded)
    if sum(labels) != 4_062 or len(labels) - sum(labels) != 111_645:
        raise ValueError("Calibration count differs from the locked dataset")

    wall_start = time.perf_counter()
    cpu_start = time.process_time()
    rows: list[dict] = []
    for seed in SEEDS:
        records = frozen[seed]
        rows.extend(_score_seed(records, candidates, counts, first, labels, seed))
    wall_seconds = time.perf_counter() - wall_start
    process_cpu_seconds = time.process_time() - cpu_start
    summary, paired = _summary(rows)
    _write_csv(OUTPUT_DIR / "replicates.csv", rows)
    _write_csv(OUTPUT_DIR / "summary.csv", summary)
    _write_csv(OUTPUT_DIR / "paired_differences.csv", paired)

    metadata = {
        "status": "COMPLETE",
        "analysis_label": "post-hoc calibration-only fixed-floor diagnostic",
        "training_candidate_source": "results/m7/step7/training_candidates.csv.gz",
        "training_candidate_sha256": _sha256(TRAINING_CANDIDATES),
        "training_size": TRAIN_SIZE,
        "training_seeds": list(SEEDS),
        "fixed_floor": FIXED_FLOOR,
        "support_threshold": 0.98,
        "epsilon": EPSILON,
        "delta": DELTA,
        "calibration_blocks": len(labels),
        "calibration_anomalies": int(sum(labels)),
        "calibration_normals": int(len(labels) - sum(labels)),
        "holdout_loaded": False,
        "holdout_environment_variable_set": False,
        "wall_seconds_scoring": wall_seconds,
        "process_cpu_seconds_scoring": process_cpu_seconds,
        "source_commit": subprocess.run(["git", "rev-parse", "HEAD"], check=True,
                                         capture_output=True, text=True).stdout.strip(),
        "runner_sha256": _sha256(Path(__file__)),
        "start_utc": datetime.fromtimestamp(time.time() - wall_seconds, timezone.utc).isoformat(),
        "end_utc": datetime.now(timezone.utc).isoformat(),
    }
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUTPUT_DIR / "run_meta.json").write_text(
        json.dumps(metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps({"summary": summary, "paired": paired[-5:], "metadata": metadata}, indent=2))


if __name__ == "__main__":
    main()
