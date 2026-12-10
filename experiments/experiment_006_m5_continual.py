"""M5 continual-retention comparison using the existing M1 two-phase split."""
from __future__ import annotations

import argparse
import csv
import time
from pathlib import Path

import torch

from experiments.experiment_003_m4_m1 import M12_WORLDS
from experiments.m4_network import CCNMicroBenchmark
from experiments.m5_network import M5CCNMicroBenchmark
from experiments.worlds_m12 import observations, split, world


def pair_accuracy(model, rows):
    if not rows:
        return None
    correct = 0
    for a, b, expected in rows:
        prediction = model.predict_pair(a, b)
        correct += prediction.status.name == "ANSWER" and prediction.predicate == expected
    return correct / len(rows)


def run_case(seed: int, world_name: str, operation_budget: int = 20_000):
    """Run one fresh M4 and M5 model through the M1 phase protocol."""
    table = world(world_name, seed)
    phase1_pairs, phase2_pairs = split(table, seed, 32)
    phase1_data = observations(phase1_pairs, seed + 1, repeats=32)
    phase2_data = observations(phase2_pairs, seed + 2, repeats=32)
    results = []

    for model_name, factory in (
        ("M4 CCN-µ", lambda: CCNMicroBenchmark(
            operation_budget=operation_budget, retain_causal_log=False)),
        ("M5 CCN-µ", lambda: M5CCNMicroBenchmark.new_case(
            law_mode="clean", operation_budget=operation_budget,
            retain_causal_log=False)),
    ):
        model = factory()
        phase1_started = time.perf_counter()
        model.fit(phase1_data)
        phase1_train_ms = (time.perf_counter() - phase1_started) * 1000

        old_before = pair_accuracy(model, phase1_pairs)
        phase2_unseen_before = pair_accuracy(model, phase2_pairs)

        phase2_started = time.perf_counter()
        model.partial_fit(phase2_data)
        phase2_train_ms = (time.perf_counter() - phase2_started) * 1000
        old_after = pair_accuracy(model, phase1_pairs)
        phase2_pairs_after = pair_accuracy(model, phase2_pairs)

        results.append({
            "seed": seed,
            "world": world_name,
            "model": model_name,
            "operation_budget": operation_budget,
            "repeats_per_pair": 32,
            "phase1_pair_count": len(phase1_pairs),
            "phase2_pair_count": len(phase2_pairs),
            "phase1_train_ms": phase1_train_ms,
            "phase2_train_ms": phase2_train_ms,
            "old_accuracy_before": old_before,
            "old_accuracy_after": old_after,
            "old_task_retention": old_after / old_before if old_before else None,
            "phase2_unseen_accuracy_before_training": phase2_unseen_before,
            "phase2_pair_accuracy_after_training": phase2_pairs_after,
            "ticks": model.ticks,
            "operations": model.total_operations,
            "packets": model.messages,
            "drops": model.drops,
            "law_status": getattr(getattr(model, "law_record", None), "status", None),
        })
    return results


def write_csv(path: Path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def write_summary(path: Path, rows):
    metrics = (
        "old_accuracy_before", "old_accuracy_after", "old_task_retention",
        "phase2_unseen_accuracy_before_training",
        "phase2_pair_accuracy_after_training", "phase1_train_ms",
        "phase2_train_ms", "ticks", "operations", "packets", "drops",
    )
    summary = []
    for model_name in ("M4 CCN-µ", "M5 CCN-µ"):
        selected = [row for row in rows if row["model"] == model_name]
        for metric in metrics:
            values = [row[metric] for row in selected if row.get(metric) is not None]
            if values:
                summary.append({
                    "model": model_name,
                    "metric": metric,
                    "mean": sum(values) / len(values),
                    "n": len(values),
                })
    write_csv(path, summary)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", default="0,1,2,3,4,5,6,7,8,9")
    parser.add_argument("--budget", type=int, default=20_000)
    parser.add_argument("--output", type=Path, default=Path("results/m5_continual.csv"))
    args = parser.parse_args(argv)
    seeds = tuple(int(item) for item in args.seeds.split(",") if item.strip())
    if not seeds:
        parser.error("--seeds must contain at least one seed")
    torch.set_num_threads(1)

    rows = []
    for seed in seeds:
        for world_name in M12_WORLDS:
            rows.extend(run_case(seed, world_name, args.budget))
        print(f"Completed seed {seed}", flush=True)
    write_csv(args.output, rows)
    write_summary(args.output.with_name(args.output.stem + "_summary.csv"), rows)
    print(f"Wrote {args.output}", flush=True)


if __name__ == "__main__":
    main()
