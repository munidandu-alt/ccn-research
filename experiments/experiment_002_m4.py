"""M4 CCN-µ benchmark runner, reusing the M1.2 task and metric definitions."""
import argparse
import csv
from pathlib import Path
import time
import statistics
from collections import defaultdict

import torch

from baselines.constraint import ConstraintBaseline, structure
from baselines.frequency import FrequencyBaseline
from baselines.neural import NeuralBaseline
from experiments.experiment_001_m12 import evaluate
from experiments.worlds_m12 import WORLDS, REGIMES, world, split, observations
from experiments.m4_network import CCNMicroBenchmark


def run_case(seed, kind, regime, noise, budget, suite="seen"):
    table = world(kind, seed)
    seen, held = split(table, seed, regime)
    train_rows = observations(seen, seed, repeats=16, noise=noise)
    test_rows = seen if suite == "seen" else held[:1]
    outputs = []

    frequency = FrequencyBaseline()
    started = time.perf_counter()
    for row in train_rows:
        frequency.observe(*row)
    frequency_train_ms = (time.perf_counter() - started) * 1000
    frequency_metrics = evaluate(frequency, test_rows)
    outputs.append({
        "seed": seed, "world": kind, "model": "Frequency", "regime": regime,
        "noise": noise, "suite": suite, "structure": None,
        "structure_checks": None, "violations": None,
        "train_ms": frequency_train_ms, "train_updates": len(train_rows), "replayed": 0,
        "memory_bytes": frequency.memory_bytes(), **frequency_metrics,
        "network_spec_digest": None,
        "ticks": None, "operations": None, "packets": None, "drops": None,
    })

    ccn = CCNMicroBenchmark(operation_budget=budget)
    ccn.fit(train_rows)
    ccn_metrics = evaluate(ccn, test_rows)
    outputs.append({
        "seed": seed, "world": kind, "model": "CCN-µ", "regime": regime,
        "noise": noise, "suite": suite, "structure": None,
        "structure_checks": None, "violations": None,
        "train_ms": ccn.train_ms, "train_updates": len(train_rows), "replayed": 0,
        "memory_bytes": ccn.memory_bytes(), **ccn_metrics,
        "ticks": ccn.ticks, "operations": ccn.total_operations,
        "packets": ccn.messages, "drops": ccn.drops,
        "network_spec_digest": ccn.network_spec_digest,
        "evaluation_wall_ms": ccn.evaluation_ms,
        "train_ticks": ccn.train_ticks, "train_operations": ccn.train_operations,
        "train_packets": ccn.train_packets,
    })
    return outputs


def run_full_case(seed, kind, regime, noise, budget):
    """Run all approved comparators on one M1.2 world/regime/noise setting."""
    table = world(kind, seed)
    seen, held = split(table, seed, regime)
    train_rows = observations(seen, seed, repeats=16, noise=noise)
    models = (
        ("Frequency", FrequencyBaseline()),
        ("Neural-32", NeuralBaseline(hidden=32, seed=seed)),
        ("Constraint-no-law", ConstraintBaseline(
            budget=budget, majority=True, assume_associative=False)),
        ("Constraint-majority", ConstraintBaseline(
            budget=budget, majority=True, assume_associative=True)),
        ("CCN-µ", CCNMicroBenchmark(operation_budget=budget)),
    )
    rows = []
    for name, model in models:
        start = time.perf_counter()
        if name == "CCN-µ":
            model.fit(train_rows)
            train_ms = model.train_ms
            train_compute = {
                "train_ticks": model.train_ticks,
                "train_operations": model.train_operations,
                "train_packets": model.train_packets,
            }
        else:
            for sample in train_rows:
                model.observe(*sample)
            train_ms = (time.perf_counter() - start) * 1000
            train_compute = {"train_ticks": None, "train_operations": None,
                             "train_packets": None}
        if isinstance(model, ConstraintBaseline):
            shape, checks, violations = structure(model.evidence())
        else:
            shape, checks, violations = None, None, None
        for suite, test_rows in (("seen", seen), ("heldout", held)):
            if name == "CCN-µ":
                model.ticks = model.messages = model.drops = 0
                model.total_operations = 0
                model.evaluation_ms = 0.0
            metrics = evaluate(model, test_rows)
            row = {
                "seed": seed, "world": kind, "model": name, "regime": regime,
                "noise": noise, "suite": suite, "structure": shape,
                "structure_checks": checks, "violations": violations,
                "train_ms": train_ms, "train_updates": len(train_rows),
                "network_spec_digest": getattr(model, "network_spec_digest", None),
                "replayed": 0,
                "memory_bytes": (model.memory_bytes() if name == "CCN-µ"
                                 else _baseline_memory(model)),
                **metrics,
                **train_compute,
                "ticks": model.ticks if name == "CCN-µ" else None,
                "operations": model.total_operations if name == "CCN-µ" else None,
                "packets": model.messages if name == "CCN-µ" else None,
                "drops": model.drops if name == "CCN-µ" else None,
                "evaluation_wall_ms": model.evaluation_ms if name == "CCN-µ" else metrics["evaluation_ms"],
            }
            rows.append(row)
    return rows


def _baseline_memory(model):
    if isinstance(model, ConstraintBaseline):
        return 32 * len(model.counts) + 32 * len(model.cache)
    return (model.memory_bytes()
            + getattr(model, "optimizer_memory_bytes", lambda: 0)()
            + getattr(model, "extra_bytes", lambda: 0)())


def run_full(seeds, budget, output):
    """Run M1.2's complete world/regime/noise matrix and emit mean/std table."""
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    groups = defaultdict(list)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = None
        for seed in range(seeds):
            for kind in WORLDS:
                for regime in REGIMES:
                    noise_levels = (0.0, 0.2) if regime in (32, 56, 64) else (0.0,)
                    for noise in noise_levels:
                        for row in run_full_case(seed, kind, regime, noise, budget):
                            if writer is None:
                                writer = csv.DictWriter(handle, fieldnames=list(row))
                                writer.writeheader()
                            writer.writerow(row)
                            key = tuple(row[k] for k in
                                        ("world", "model", "regime", "noise", "suite",
                                         "network_spec_digest"))
                            groups[key].append(row)
            handle.flush()
            print(f"Completed full M4 seed {seed}", flush=True)
    summary_path = path.with_name(path.stem + "_summary.csv")
    metrics = ("accuracy", "coverage", "selective_accuracy", "unknown", "ambiguous",
               "inconsistent", "exhausted", "incomplete", "error", "search_operations",
               "evaluation_ms", "evaluation_wall_ms", "train_ms", "train_updates",
               "memory_bytes", "ticks", "operations", "packets", "drops",
               "train_ticks", "train_operations", "train_packets")
    fields = ["world", "model", "regime", "noise", "suite",
              "network_spec_digest", "metric", "mean", "std", "seeds"]
    with summary_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for key, group in groups.items():
            for metric in metrics:
                values = [row[metric] for row in group if row.get(metric) is not None]
                if values:
                    writer.writerow(dict(zip(fields[:6], key), metric=metric,
                                         mean=statistics.mean(values),
                                         std=statistics.stdev(values) if len(values) > 1 else None,
                                         seeds=len(values)))
    print(f"Wrote {path} and {summary_path}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--full", action="store_true",
                        help="run the complete M1.2 comparator matrix")
    parser.add_argument("--seeds", type=int, default=10)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--world", choices=WORLDS, default="D4")
    parser.add_argument("--regime", type=int, choices=REGIMES, default=64)
    parser.add_argument("--noise", type=float, choices=(0.0, 0.2), default=0.0)
    parser.add_argument("--suite", choices=("seen", "heldout"), default="seen")
    parser.add_argument("--budget", type=int, default=20_000)
    parser.add_argument("--output", default="results/m4_step1.csv")
    args = parser.parse_args()
    if args.seed < 0 or args.seeds < 1 or args.budget < 1:
        parser.error("seed must be non-negative, seeds and budget positive")
    if args.noise and args.regime not in (32, 56, 64):
        parser.error("M1.2 noise is defined only for regimes 32, 56 and 64")
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    if args.full:
        run_full(args.seeds, args.budget, args.output)
        return
    if args.suite == "heldout" and args.regime == 64:
        parser.error("heldout smoke requires a partial regime")
    rows = run_case(args.seed, args.world, args.regime, args.noise, args.budget, args.suite)
    path = Path(args.output)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        fields = list(dict.fromkeys(key for row in rows for key in row))
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    for row in rows:
        print(f"{row['model']} {row['world']} seed={row['seed']} regime={row['regime']} "
              f"noise={row['noise']}: accuracy={row['accuracy']:.3f} "
              f"coverage={row['coverage']:.3f} selective={row['selective_accuracy']} "
              f"unknown={row['unknown']:.3f} ambiguous={row['ambiguous']:.3f} "
              f"inconsistent={row['inconsistent']:.3f} incomplete={row['incomplete']:.3f} "
              f"error={row['error']:.3f}")
    print(f"Wrote {path}")


if __name__ == "__main__":
    main()
