"""M5 Step 4 benchmark harness. Full execution is explicit via ``--full``."""
from __future__ import annotations

import argparse
import csv
import random
import statistics
import time
from collections import defaultdict
from pathlib import Path

import torch

from baselines.constraint import ConstraintBaseline, structure
from baselines.frequency import FrequencyBaseline
from baselines.neural import NeuralBaseline
from experiments.experiment_001_m12 import evaluate as m12_evaluate, memory as m12_memory
from experiments.experiment_003_m4_m1 import (
    evaluate as m1_evaluate, build_heldout_split, extract_training_pair,
    run_heldout_seed,
)
from experiments.experiment_004_m5_null import rows_for_report as null_rows_for_report
from experiments.experiment_004_m5_null import run_null
from experiments.m4_network import CCNMicroBenchmark
from experiments.m5_network import M5CCNMicroBenchmark
from experiments.worlds_m12 import REGIMES, WORLDS, observations, split, world

SEEDS = tuple(range(10))
NOISE_REGIMES = (32, 56, 64)
MUTATION_COUNTS = (1, 2, 4)
MODEL_NAMES = ("Frequency", "Neural-32", "Constraint-no-law",
               "Constraint-majority", "M4 CCN-µ", "M5 CCN-µ")


def _is_associative(table):
    return all(table[(table[(a, b)], c)] == table[(a, table[(b, c)])]
               for a in range(8) for b in range(8) for c in range(8))


def _mutated_table(source: dict[tuple[int, int], int], source_index: int,
                   seed: int, mutations: int):
    """Apply the preregistered exact-k mutations before splitting pairs."""
    rng = random.Random(500000 + 1000 * seed + 100 * source_index + mutations)
    keys = list(source)
    chosen = rng.sample(keys, mutations)
    table = dict(source)
    while True:
        table = dict(source)
        for key in chosen:
            table[key] = rng.choice([value for value in range(8)
                                     if value != source[key]])
        if not _is_associative(table):
            return table, tuple(chosen)


def _shuffle_labels(rows, seed: int):
    rng = random.Random(seed)
    labels = [row[2] for row in rows]
    rng.shuffle(labels)
    return tuple((row[0], row[1], label) for row, label in zip(rows, labels))


def _model(name: str, seed: int, budget: int, noise: float = 0.0):
    if name == "Frequency":
        return FrequencyBaseline()
    if name == "Neural-32":
        return NeuralBaseline(hidden=32, seed=seed)
    if name == "Constraint-no-law":
        return ConstraintBaseline(budget=budget, majority=True,
                                 assume_associative=False)
    if name == "Constraint-majority":
        return ConstraintBaseline(budget=budget, majority=True,
                                 assume_associative=True)
    if name == "M4 CCN-µ":
        return CCNMicroBenchmark(operation_budget=budget, retain_causal_log=False)
    if name == "M5 CCN-µ":
        return M5CCNMicroBenchmark.new_case(
            law_mode="noisy" if noise > 0 else "clean",
            operation_budget=budget,
            retain_causal_log=False,
        )
    raise ValueError(f"Unknown model {name}")


def _train(model, name, train_rows):
    started = time.perf_counter()
    if name in ("M4 CCN-µ", "M5 CCN-µ"):
        model.fit(train_rows)
    else:
        for row in train_rows:
            model.observe(*row)
    return (time.perf_counter() - started) * 1000


def _metrics_row(seed, kind, regime, noise, suite, model_name, model,
                 train_rows, test_rows, train_ms, labels):
    if model_name in ("M4 CCN-µ", "M5 CCN-µ"):
        model.ticks = model.messages = model.drops = 0
        model.total_operations = 0
        model.evaluation_ms = 0.0
    metrics = m12_evaluate(model, test_rows)
    if isinstance(model, ConstraintBaseline):
        shape, checks, violations = structure(model.evidence())
    else:
        shape = checks = violations = None
    law_record = getattr(model, "law_record", None)
    independent_count = len(getattr(law_record, "independent_triples", ()))
    eligible_count = len(getattr(law_record, "checks", ()))
    independent_zero_count = 0
    if law_record is not None:
        independent_set = set(law_record.independent_triples)
        independent_zero_count = sum(
            check.triple in independent_set and not check.violates
            for check in law_record.checks
        )
    law_evidence_sufficient = (
        independent_zero_count >= 3 if law_record is not None and law_record.mode == "clean"
        else (eligible_count >= 20 and independent_zero_count >= 3)
        if law_record is not None and law_record.mode == "noisy"
        else None
    )
    row = {
        "dataset": labels.get("dataset", "M1.2"), "control": labels.get("control", "none"),
        "source_world": labels.get("source_world"), "mutation_count": labels.get("mutation_count"),
        "mutation_detectable": labels.get("mutation_detectable"),
        "seed": seed, "world": kind, "model": model_name, "regime": regime,
        "noise": noise, "suite": suite, "structure": shape,
        "structure_checks": checks, "violations": violations,
        "train_ms": train_ms, "train_updates": len(train_rows), "replayed": 0,
        "memory_bytes": m12_memory(model), **metrics,
        "example_count": len(test_rows),
        "budget_exhausted": metrics.get("exhausted"),
        "mean_operations": ((metrics.get("search_operations") or 0) / len(test_rows)
                            if test_rows else None),
        "training_examples": None, "validation_examples": None,
        "network_cells": 32 if model_name in ("M4 CCN-µ", "M5 CCN-µ") else None,
        "operation_budget": getattr(model, "operation_budget",
                                     getattr(model, "budget", None)),
        "chain_length": None, "causal_trace_digest": getattr(model, "trace_digest", None),
        "ticks": getattr(model, "ticks", None),
        "operations": getattr(model, "total_operations", None),
        "packets": getattr(model, "messages", None), "drops": getattr(model, "drops", None),
        "network_spec_digest": getattr(model, "network_spec_digest", None),
        "law_status": getattr(law_record, "status", None),
        "law_version": getattr(law_record, "version", None),
        "independent_checks": independent_count,
        "independent_zero_checks": independent_zero_count,
        "eligible_checks": eligible_count,
        "law_evidence_sufficient": law_evidence_sufficient,
        "evaluation_wall_ms": getattr(model, "evaluation_ms", None),
    }
    if suite == "heldout":
        answered = round((metrics.get("coverage") or 0) * len(test_rows))
        correct = round((metrics.get("accuracy") or 0) * len(test_rows))
        row["wrong_answer_count"] = answered - correct
        is_mutation = labels.get("control", "none").startswith("mutation-")
        row["false_acceptance"] = (
            int(law_record.status == "ACCEPTED")
            if model_name == "M5 CCN-µ" and is_mutation and law_evidence_sufficient
            else None
        )
    return row


def run_m12_case(seed, kind, regime, noise, budget, *, control="none",
                 mutation_count=None, source_world=None):
    if control.startswith("mutation-"):
        base = world(source_world, seed)
        source_index = ("D4", "C8").index(source_world)
        table, mutated_keys = _mutated_table(base, source_index, seed, mutation_count)
        kind = f"{source_world}-mutated"
    else:
        table = world(kind, seed)
        mutated_keys = ()
    seen, held = split(table, seed, regime)
    train_base = tuple(seen)
    if control == "label-shuffled":
        train_base = _shuffle_labels(
            train_base, seed + 700000 + regime + int(noise * 100),
        )
    train_rows = tuple(observations(train_base, seed, repeats=16, noise=noise))
    labels = {"control": control, "source_world": source_world,
              "mutation_count": mutation_count,
              "mutation_detectable": (any(key in set((a, b) for a, b, _ in seen)
                                           for key in mutated_keys)
                                      if mutated_keys else None)}
    output = []
    for model_name in MODEL_NAMES:
        model = _model(model_name, seed, budget, noise)
        train_ms = _train(model, model_name, train_rows)
        for suite, rows in (("seen", seen), ("heldout", held)):
            output.append(_metrics_row(seed, kind, regime, noise, suite, model_name,
                                       model, train_rows, rows, train_ms, labels))
    return output


def _run_m1_heldout(seed, budget, test_count=1000):
    """Use M1's exact E_unseen_pairs split, query path, and scoring adapter."""
    from experiments.world import HiddenWorld
    heldout, _ = build_heldout_split(HiddenWorld(seed), seed + 3000,
                                     test_count=test_count)
    rows = run_heldout_seed(seed, test_count=test_count, operation_budget=budget)
    output = [{"dataset": "M1-E_unseen_pairs", **row} for row in rows]
    train_rows = tuple(extract_training_pair(example) for example in heldout.train)
    model = M5CCNMicroBenchmark.new_case(operation_budget=budget,
                                         retain_causal_log=False)
    started = time.perf_counter()
    model.fit(train_rows)
    train_ms = (time.perf_counter() - started) * 1000
    for suite, examples in (("validation_heldout_training", heldout.validation),
                            ("E_unseen_pairs", heldout.test)):
        metrics = m1_evaluate(model, "CCN-µ M5", examples)
        output.append({
            "dataset": "M1-E_unseen_pairs", "seed": seed, "world": "D4",
            "model": "M5 CCN-µ", "suite": suite, "training_examples": len(heldout.train),
            "validation_examples": len(heldout.validation),
            **metrics, "train_ms": train_ms,
            "training_examples": len(heldout.train),
            "network_cells": 32,
            "operation_budget": budget, "chain_length": None,
            "causal_trace_digest": model.trace_digest,
            "ticks": model.ticks, "operations": model.total_operations,
            "packets": model.messages, "drops": model.drops,
            "network_spec_digest": model.network_spec_digest,
            "law_status": model.law_record.status if model.law_record else None,
        })
    return output


def all_m12_cases(seeds, budget):
    for seed in seeds:
        for kind in WORLDS:
            for regime in REGIMES:
                noises = (0.0, 0.2) if regime in NOISE_REGIMES else (0.0,)
                for noise in noises:
                    yield from run_m12_case(seed, kind, regime, noise, budget)
                    yield from run_m12_case(seed, kind, regime, noise, budget,
                                            control="label-shuffled")
        for source_world in ("D4", "C8"):
            for mutations in MUTATION_COUNTS:
                for regime in REGIMES:
                    noises = (0.0, 0.2) if regime in NOISE_REGIMES else (0.0,)
                    for noise in noises:
                        yield from run_m12_case(
                            seed, source_world, regime, noise, budget,
                            control=f"mutation-{mutations}",
                            mutation_count=mutations, source_world=source_world,
                        )
        yield from _run_m1_heldout(seed, budget)


def write_csv(path: Path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = list(rows)
    groups = defaultdict(list)
    paired_wrong = defaultdict(dict)
    fieldnames = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
            group_key = tuple(row.get(key) for key in
                              ("dataset", "control", "source_world", "mutation_count",
                               "mutation_detectable", "world", "model", "regime",
                               "noise", "suite"))
            groups[group_key].append(row)
            if (row.get("dataset") == "M1.2"
                    and str(row.get("control", "")).startswith("mutation-")
                    and row.get("suite") == "heldout"
                    and row.get("model") in ("M5 CCN-µ", "Constraint-majority")):
                pair_key = tuple(row.get(key) for key in
                                 ("source_world", "mutation_count", "mutation_detectable",
                                  "regime", "noise", "seed"))
                paired_wrong[pair_key][row["model"]] = row.get("wrong_answer_count", 0)
        handle.flush()
    summary_path = path.with_name(path.stem + "_summary.csv")
    summary_metrics = ("accuracy", "coverage", "selective_accuracy", "unknown", "ambiguous",
                       "inconsistent", "budget_exhausted", "incomplete", "error",
                       "search_operations", "mean_operations", "evaluation_ms", "train_ms",
                       "memory_bytes", "ticks", "operations", "packets", "drops",
                       "wrong_answer_count", "false_acceptance", "independent_checks",
                       "independent_zero_checks", "eligible_checks")
    fields = ("dataset", "control", "source_world", "mutation_count",
              "mutation_detectable", "world", "model", "regime", "noise", "suite",
              "metric", "mean", "std", "ci95_low", "ci95_high", "n")
    with summary_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for key, group in groups.items():
            for metric in summary_metrics:
                values = [row[metric] for row in group if isinstance(row.get(metric), (int, float))]
                if values:
                    mean = statistics.mean(values)
                    if len(values) > 1:
                        half = 1.96 * statistics.stdev(values) / (len(values) ** 0.5)
                        low, high = mean - half, mean + half
                    else:
                        low = high = None
                    writer.writerow(dict(zip(fields[:10], key), metric=metric,
                                         mean=mean,
                                         std=statistics.stdev(values) if len(values) > 1 else None,
                                         ci95_low=low, ci95_high=high,
                                         n=len(values)))
    pair_rows = []
    for key, models in sorted(paired_wrong.items(), key=lambda item: repr(item[0])):
        if set(models) != {"M5 CCN-µ", "Constraint-majority"}:
            continue
        m5_wrong = models["M5 CCN-µ"] or 0
        baseline_wrong = models["Constraint-majority"] or 0
        pair_rows.append({
            "source_world": key[0], "mutation_count": key[1],
            "mutation_detectable": key[2], "regime": key[3], "noise": key[4],
            "seed": key[5], "m5_wrong_answer_count": m5_wrong,
            "constraint_majority_wrong_answer_count": baseline_wrong,
            "difference_m5_minus_constraint": m5_wrong - baseline_wrong,
            "criterion_pass": int(m5_wrong <= baseline_wrong),
        })
    paired_path = path.with_name("m5_mutation_paired.csv")
    with paired_path.open("w", newline="", encoding="utf-8") as handle:
        fields = ("source_world", "mutation_count", "mutation_detectable", "regime",
                  "noise", "seed", "m5_wrong_answer_count",
                  "constraint_majority_wrong_answer_count",
                  "difference_m5_minus_constraint", "criterion_pass")
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(pair_rows)
    paired_groups = defaultdict(list)
    for row in pair_rows:
        key = (row["source_world"], row["mutation_count"],
               row["mutation_detectable"], row["regime"], row["noise"])
        paired_groups[key].append(row)
    paired_summary_path = path.with_name("m5_mutation_paired_summary.csv")
    with paired_summary_path.open("w", newline="", encoding="utf-8") as handle:
        fields = ("source_world", "mutation_count", "mutation_detectable", "regime",
                  "noise", "mean_difference", "ci95_low", "ci95_high", "n",
                  "sum_m5_wrong_answers", "sum_constraint_majority_wrong_answers",
                  "criterion_pass", "criterion_violations", "all_seeds_pass")
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for key, group in sorted(paired_groups.items(), key=lambda item: repr(item[0])):
            values = [row["difference_m5_minus_constraint"] for row in group]
            mean = statistics.mean(values)
            half = (1.96 * statistics.stdev(values) / (len(values) ** 0.5)
                    if len(values) > 1 else None)
            sum_m5 = sum(row["m5_wrong_answer_count"] for row in group)
            sum_constraint = sum(
                row["constraint_majority_wrong_answer_count"] for row in group
            )
            writer.writerow(dict(zip(fields[:5], key), mean_difference=mean,
                                 ci95_low=mean - half if half is not None else None,
                                 ci95_high=mean + half if half is not None else None,
                                 n=len(values),
                                 sum_m5_wrong_answers=sum_m5,
                                 sum_constraint_majority_wrong_answers=sum_constraint,
                                 criterion_pass=int(sum_m5 <= sum_constraint),
                                 criterion_violations=sum(value > 0 for value in values),
                                 all_seeds_pass=int(all(value <= 0 for value in values))))
    return summary_path


def _smoke_rows(seed, world_name, regime, noise, budget, control,
                mutation_count, source_world):
    if control == "mutation":
        mutation_label = f"mutation-{mutation_count}"
        return run_m12_case(seed, source_world, regime, noise, budget,
                            control=mutation_label, mutation_count=mutation_count,
                            source_world=source_world)
    return run_m12_case(seed, world_name, regime, noise, budget, control=control)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", action="store_true",
                        help="run the preregistered full matrix (not for review smoke runs)")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--world", choices=WORLDS, default="D4")
    parser.add_argument("--regime", choices=REGIMES, type=int, default=8)
    parser.add_argument("--noise", choices=(0.0, 0.2), type=float, default=0.0)
    parser.add_argument("--control", choices=("none", "label-shuffled", "mutation"), default="none")
    parser.add_argument("--mutation-count", choices=MUTATION_COUNTS, type=int, default=1)
    parser.add_argument("--source-world", choices=("D4", "C8"), default="D4")
    parser.add_argument("--budget", type=int, default=20_000)
    parser.add_argument("--output", default="results/m5_step4.csv")
    args = parser.parse_args()
    if args.seed < 0 or args.budget < 1:
        parser.error("seed must be non-negative and budget positive")
    if args.noise and args.regime not in NOISE_REGIMES:
        parser.error("20% noise is registered only for regimes 32, 56, and 64")
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    path = Path(args.output)
    if args.full:
        rows = all_m12_cases(SEEDS, args.budget)
    else:
        rows = _smoke_rows(args.seed, args.world, args.regime, args.noise,
                            args.budget, args.control, args.mutation_count,
                            args.source_world)
    summary = write_csv(path, rows)
    print(f"Wrote {path}, {summary}, and mutation paired detail/summary CSVs")
    if args.full:
        null_rows, samples, bootstrap_resamples = run_null(
            samples=2_000, seed=20_261_210, bootstrap_resamples=10_000,
        )
        null_path = path.with_name("m5_null.csv")
        with null_path.open("w", newline="", encoding="utf-8") as handle:
            fields = ("regime", "noise", "split_seed", "accepted", "trials",
                      "rate", "ci95_low", "ci95_high", "interval")
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            writer.writerows(null_rows_for_report(
                null_rows, samples, bootstrap_resamples, 20_261_210,
            ))
        print(f"Wrote {null_path}")


if __name__ == "__main__":
    main()
