"""M4 CCN-µ benchmark runner; Step 1 supports a single smoke configuration."""
import argparse
import csv
from pathlib import Path
import time

import torch

from baselines.frequency import FrequencyBaseline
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
        "evaluation_wall_ms": ccn.evaluation_ms,
        "train_ticks": ccn.train_ticks, "train_operations": ccn.train_operations,
        "train_packets": ccn.train_packets,
    })
    return outputs


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--world", choices=WORLDS, default="D4")
    parser.add_argument("--regime", type=int, choices=REGIMES, default=64)
    parser.add_argument("--noise", type=float, choices=(0.0, 0.2), default=0.0)
    parser.add_argument("--suite", choices=("seen", "heldout"), default="seen")
    parser.add_argument("--budget", type=int, default=20_000)
    parser.add_argument("--output", default="results/m4_step1.csv")
    args = parser.parse_args()
    if args.seed < 0 or args.budget < 1:
        parser.error("seed must be non-negative and budget positive")
    if args.noise and args.regime not in (32, 56, 64):
        parser.error("M1.2 noise is defined only for regimes 32, 56 and 64")
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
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
