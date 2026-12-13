"""Post-hoc rule attribution on M7 calibration data; never reads holdout data."""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import os
from collections import defaultdict
from pathlib import Path

import numpy as np

from experiments.experiment_012_m7_gate_ablation import load_calibration_blocks
from experiments.m7_constants import EPSILON, RESULTS_ROOT
from experiments.m7_data import DatasetLoader
from experiments.m7_encoder import encode_sample
from experiments.m7_fast_flat import FastFlat
from experiments.m7_grammar import generate_candidates
from experiments.m7_numpy_flat import NumpyFlat


SEEDS = tuple(range(30_000_000, 30_000_005))
ROOT = Path(__file__).resolve().parents[1]
ABLA = RESULTS_ROOT / "gate_ablation"
TRAIN_CANDIDATES = RESULTS_ROOT / "step7" / "training_candidates.csv.gz"
HOLDOUT_CANDIDATES = RESULTS_ROOT / "step7" / "holdout_candidate_soundness.csv.gz"


def _load_training_candidate_counts() -> dict[int, dict[str, tuple[int, int, str]]]:
    result: dict[int, dict[str, tuple[int, int, str]]] = {seed: {} for seed in SEEDS}
    with gzip.open(TRAIN_CANDIDATES, "rt", encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            if int(row["n"]) != 64_000 or int(row["seed"]) not in result:
                continue
            seed = int(row["seed"])
            candidate_id = row["candidate_id"]
            if candidate_id in result[seed]:
                raise ValueError(f"Duplicate saved training candidate: {seed}/{candidate_id}")
            result[seed][candidate_id] = (int(row["n_L"]), int(row["v_L"]), row["status"])
    if any(len(rows) != 2_523 for rows in result.values()):
        raise ValueError("Saved Step 7 train candidate table is incomplete")
    return result


def _write_fired_blocks(path: Path, blocks, labels, fired: dict[int, list[list[str]]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", compresslevel=9, mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                writer = csv.writer(text, lineterminator="\n")
                writer.writerow(("seed", "block_id", "label", "fired_rule_ids"))
                for seed in SEEDS:
                    for index, block in enumerate(blocks):
                        writer.writerow((seed, block.block_id,
                                         "Anomaly" if labels[index] else "Normal",
                                         json.dumps(sorted(fired[seed][index]), separators=(",", ":"))))


def _write_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    if os.environ.get("M7_OPEN_HOLDOUT") == "1":
        raise RuntimeError("Refusing to run diagnostics while M7_OPEN_HOLDOUT=1")

    loader = DatasetLoader()
    blocks, labels = load_calibration_blocks(loader)
    encoded = encode_sample(blocks)
    counts, first = NumpyFlat.arrays_from_encoded(encoded)
    candidates = generate_candidates()
    candidate_index = {candidate.candidate_id: index for index, candidate in enumerate(candidates)}
    train = _load_training_candidate_counts()

    support_ids: dict[int, set[str]] = {}
    exact_ids: dict[int, set[str]] = {}
    for seed in SEEDS:
        support_ids[seed] = {
            cid for cid, (n, v, _status) in train[seed].items()
            if n >= 1 and 1.0 - v / n >= 0.98
        }
        exact_ids[seed] = {
            cid for cid, (_n, _v, status) in train[seed].items() if status == "ACCEPTED"
        }

    normal = ~np.asarray(labels, dtype=bool)
    anomaly = ~normal
    fired: dict[int, list[list[str]]] = {
        seed: [[] for _ in blocks] for seed in SEEDS
    }
    support_anomaly_counts: dict[int, dict[str, int]] = {seed: {} for seed in SEEDS}
    support_normal_counts: dict[int, dict[str, int]] = {seed: {} for seed in SEEDS}
    gate_invalid: list[dict] = []
    gate_defined_by_seed = {seed: 0 for seed in SEEDS}
    gate_valid_by_seed = {seed: 0 for seed in SEEDS}

    for candidate in candidates:
        cid = candidate.candidate_id
        idx = candidate_index[cid]
        support_seeds = [seed for seed in SEEDS if cid in support_ids[seed]]
        exact_seeds = [seed for seed in SEEDS if cid in exact_ids[seed]]
        if not support_seeds and not exact_seeds:
            continue
        informative, violates = FastFlat._masks(candidate, counts, first)
        bad = informative & violates
        n_normal = int(np.count_nonzero(informative & normal))
        v_normal = int(np.count_nonzero(bad & normal))
        if n_normal:
            rate = v_normal / n_normal
            for seed in exact_seeds:
                gate_defined_by_seed[seed] += 1
                if rate <= EPSILON:
                    gate_valid_by_seed[seed] += 1
                else:
                    gate_invalid.append({
                        "seed": seed,
                        "candidate_id": cid,
                        "events": ",".join(x for x in (candidate.i, candidate.j) if x),
                        "calibration_normal_informative": n_normal,
                        "calibration_normal_violations": v_normal,
                        "violation_rate": rate,
                    })
        anomaly_fires = int(np.count_nonzero(bad & anomaly))
        normal_fires = int(np.count_nonzero(bad & normal))
        for seed in support_seeds:
            support_anomaly_counts[seed][cid] = anomaly_fires
            support_normal_counts[seed][cid] = normal_fires
            for block_index in np.flatnonzero(bad):
                fired[seed][int(block_index)].append(cid)

    # The per-candidate calibration truth tallies must match the saved ablation
    # aggregates; this verifies the attribution pass used the exact saved fit.
    with (ABLA / "replicates.csv").open("r", encoding="utf-8", newline="") as stream:
        saved_replicates = {
            (int(row["seed"]), row["arm"]): row
            for row in csv.DictReader(stream)
        }
    for seed in SEEDS:
        row = saved_replicates[(seed, "exact_gate")]
        if (gate_defined_by_seed[seed] != int(row["rules_defined"])
                or gate_valid_by_seed[seed] != int(row["rules_valid"])):
            raise AssertionError(f"Exact-gate calibration rule tallies differ for seed {seed}")

    all_anomaly_by_seed = {
        seed: sorted(cid for cid, count in support_anomaly_counts[seed].items()
                     if count == int(np.count_nonzero(anomaly)))
        for seed in SEEDS
    }
    union_all_anomaly_ids = sorted(set().union(*(set(ids) for ids in all_anomaly_by_seed.values())))
    intersection_all_anomaly_ids = sorted(set.intersection(*(set(ids) for ids in all_anomaly_by_seed.values())))

    support_rule_ids = sorted(set().union(*(set(ids) for ids in support_ids.values())))
    support_rule_summary: list[dict] = []
    for cid in support_rule_ids:
        candidate = candidates[candidate_index[cid]]
        counts_by_seed = [support_anomaly_counts[seed].get(cid, 0) for seed in SEEDS]
        normal_by_seed = [support_normal_counts[seed].get(cid, 0) for seed in SEEDS]
        support_rule_summary.append({
            "candidate_id": cid,
            "events": ",".join(x for x in (candidate.i, candidate.j) if x),
            "accepted_replicates": sum(cid in support_ids[seed] for seed in SEEDS),
            "anomalies_flagged_by_seed": json.dumps(counts_by_seed, separators=(",", ":")),
            "mean_anomalies_flagged_over_five_replicates": float(np.mean(counts_by_seed)),
            "max_anomalies_flagged": max(counts_by_seed),
            "normals_flagged_by_seed": json.dumps(normal_by_seed, separators=(",", ":")),
        })
    support_rule_summary.sort(key=lambda row: (-row["mean_anomalies_flagged_over_five_replicates"],
                                               row["candidate_id"]))

    holdout_invalid: list[dict] = []
    with gzip.open(HOLDOUT_CANDIDATES, "rt", encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            if int(row["n"]) == 64_000 and row["truth_state"] == "FALSE":
                holdout_invalid.append({
                    "seed": int(row["seed"]),
                    "candidate_id": row["candidate_id"],
                    "holdout_n": int(row["holdout_n"]),
                    "holdout_v": int(row["holdout_v"]),
                    "truth_state": row["truth_state"],
                })
    holdout_invalid.sort(key=lambda row: (row["seed"], row["candidate_id"]))
    if len(gate_invalid) != 10 or len(holdout_invalid) != 10:
        raise AssertionError(f"Expected 10 invalid rows per source; got {len(gate_invalid)} and {len(holdout_invalid)}")

    _write_fired_blocks(ABLA / "posthoc_calibration_rule_fires.csv.gz", blocks, labels, fired)
    _write_csv(ABLA / "posthoc_support_rule_counts.csv",
               ["candidate_id", "events", "accepted_replicates", "anomalies_flagged_by_seed",
                "mean_anomalies_flagged_over_five_replicates", "max_anomalies_flagged",
                "normals_flagged_by_seed"], support_rule_summary)
    _write_csv(ABLA / "posthoc_exact_gate_invalid_calibration.csv",
               ["seed", "candidate_id", "events", "calibration_normal_informative",
                "calibration_normal_violations", "violation_rate"], gate_invalid)
    _write_csv(ABLA / "posthoc_exact_gate_invalid_holdout_from_committed_file.csv",
               ["seed", "candidate_id", "holdout_n", "holdout_v", "truth_state"], holdout_invalid)

    gate_ids = {row["candidate_id"] for row in gate_invalid}
    holdout_ids = {row["candidate_id"] for row in holdout_invalid}
    top5 = support_rule_summary[:5]
    diagnostic = {
        "label": "post-hoc diagnostic",
        "calibration_only_scoring": True,
        "holdout_loaded": False,
        "holdout_use": "invalid candidate IDs read only from committed holdout_candidate_soundness.csv.gz",
        "calibration_blocks": len(blocks),
        "calibration_anomalies": int(np.count_nonzero(anomaly)),
        "calibration_normals": int(np.count_nonzero(normal)),
        "training_candidate_source": "results/m7/step7/training_candidates.csv.gz, n=64000, seeds 30000000-30000004",
        "support_98_rules_flagging_all_anomalies": {
            "per_seed_count": {str(seed): len(ids) for seed, ids in all_anomaly_by_seed.items()},
            "unique_ids_any_replicate": union_all_anomaly_ids,
            "unique_ids_in_all_five_replicates": intersection_all_anomaly_ids,
        },
        "top_five_support_98_rules_by_mean_anomalies_flagged": top5,
        "exact_gate_invalid_calibration_rows": gate_invalid,
        "exact_gate_invalid_holdout_rows_from_committed_file": holdout_invalid,
        "same_invalid_candidate_ids": sorted(gate_ids & holdout_ids),
        "calibration_only_invalid_candidate_ids": sorted(gate_ids - holdout_ids),
        "holdout_only_invalid_candidate_ids": sorted(holdout_ids - gate_ids),
        "exact_gate_tallies_match_saved_replicates": True,
        "training_label_use": "train labels select normal-only fit rows; calibration labels are used only for scoring",
        "diagnostic_script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    }
    (ABLA / "posthoc_diagnostic.json").write_text(
        json.dumps(diagnostic, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(diagnostic, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
