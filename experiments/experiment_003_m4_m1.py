"""M1 relation-query suites for CCN-µ and matched baselines.

All prediction inputs are generated from relation premises; models never
receive HiddenWorld or its composition table. The adapter orders the unique
premise path by query endpoints. Algebraic composition is performed by Cp from
Store-retrieved training facts.
"""
import argparse
import csv
import statistics
import time
import math
from collections import defaultdict
from pathlib import Path

import torch

from baselines.constraint import ConstraintBaseline
from baselines.frequency import FrequencyBaseline
from baselines.inference import infer
from baselines.neural import NeuralBaseline
from ccn.types import Prediction, PredictionStatus as S
from experiments.dataset import (
    NOISE_LEVELS, build_chain_suite, build_distractor_suite,
    build_heldout_split, build_standard_split, corrupt_labels,
    extract_training_pair,
)
from experiments.m4_network import CCNMicroBenchmark
from experiments.world import HiddenWorld
from experiments.worlds_m12 import WORLDS as M12_WORLDS
from experiments.worlds_m12 import observations as m12_observations
from experiments.worlds_m12 import split as m12_split
from experiments.worlds_m12 import world as m12_world


BASELINE_FACTORIES = (
    ("Frequency", lambda seed: FrequencyBaseline()),
    ("Neural-32", lambda seed: NeuralBaseline(hidden=32, seed=seed)),
    ("Constraint-no-law", lambda seed: ConstraintBaseline(
        budget=20_000, majority=True, assume_associative=False)),
    ("Constraint-majority", lambda seed: ConstraintBaseline(
        budget=20_000, majority=True, assume_associative=True)),
)


def path_predicates(example):
    """Return the unique premise path, ``None`` if absent, or ``()`` if many."""
    outgoing = defaultdict(list)
    for relation in example.premises:
        outgoing[relation.subject].append(relation)
    paths = []

    def visit(entity, seen, predicates):
        if entity == example.target.object:
            if predicates:
                paths.append(tuple(predicates))
            return
        for relation in outgoing[entity]:
            if relation.object not in seen:
                visit(relation.object, seen | {relation.object},
                      (*predicates, relation.predicate))

    visit(example.target.subject, {example.target.subject}, ())
    if not paths:
        return None
    if len(paths) > 1:
        return ()
    return paths[0]


def _predict(model, name, example):
    if name == "CCN-µ" or name.startswith("CCN-µ "):
        path = path_predicates(example)
        if path is None:
            return Prediction(None, 0.0, S.UNKNOWN)
        if not path:
            return Prediction(None, 0.0, S.AMBIGUOUS)
        if len(path) == 1:
            return Prediction(path[0], 1.0, S.ANSWER)
        return model.predict_chain(*path)
    if isinstance(model, ConstraintBaseline):
        return infer(example.to_query(), model.predict_pair)
    return model.predict(example.to_query())


def evaluate(model, name, examples):
    if name == "CCN-µ" or name.startswith("CCN-µ "):
        model.ticks = model.messages = model.drops = 0
        model.total_operations = 0
        model.evaluation_ms = 0.0
    start = time.perf_counter()
    n = len(examples)
    correct = answered = 0
    statuses = defaultdict(int)
    operations = 0
    for example in examples:
        prediction = _predict(model, name, example)
        statuses[prediction.status] += 1
        correct += int(prediction.status is S.ANSWER
                       and prediction.predicate == example.target.predicate)
        answered += int(prediction.status is S.ANSWER)
        operations += getattr(model, "operations", getattr(prediction, "operations", 0))
    elapsed = (time.perf_counter() - start) * 1000
    return {
        "example_count": n,
        "accuracy": correct / n if n else None,
        "coverage": answered / n if n else None,
        "selective_accuracy": correct / answered if answered else None,
        "unknown": statuses[S.UNKNOWN] / n if n else None,
        "ambiguous": statuses[S.AMBIGUOUS] / n if n else None,
        "inconsistent": statuses[S.INCONSISTENT] / n if n else None,
        "budget_exhausted": statuses[S.BUDGET_EXHAUSTED] / n if n else None,
        "incomplete": statuses[S.INCOMPLETE] / n if n else None,
        "error": statuses[S.ERROR] / n if n else None,
        "mean_operations": operations / n if n else None,
        "evaluation_ms": elapsed,
        "ticks": getattr(model, "ticks", None),
        "packets": getattr(model, "messages", None),
        "drops": getattr(model, "drops", None),
        "causal_trace_digest": getattr(model, "trace_digest", None),
    }


def _train(model, name, examples):
    started = time.perf_counter()
    if name == "CCN-µ":
        model.fit(tuple(extract_training_pair(example) for example in examples))
    else:
        for example in examples:
            model.observe(*extract_training_pair(example))
    return (time.perf_counter() - started) * 1000


def _record(seed, model_name, suite, model, train_ms, examples, **labels):
    return {
        "seed": seed, "world": "D4", "model": model_name, "suite": suite,
        "training_examples": 2000, "validation_examples": 500,
        "operation_budget": getattr(model, "operation_budget", None),
        "network_cells": 32 if model_name.startswith("CCN-µ") else None,
        "network_spec_digest": getattr(model, "network_spec_digest", None),
        "train_ms": train_ms, **labels, **evaluate(model, model_name, examples),
    }


def run_m1_seed(seed, test_count=1000, operation_budget=20_000):
    world = HiddenWorld(seed)
    standard = build_standard_split(world, seed, train_count=2000,
                                   validation_count=500, test_count=test_count)
    chains = build_chain_suite(world, seed + 1000, test_count)
    distractors = build_distractor_suite(world, seed + 2000, test_count)
    rows = []
    factories = list(BASELINE_FACTORIES) + [("CCN-µ", lambda _seed:
                                             CCNMicroBenchmark(operation_budget=operation_budget,
                                                               retain_causal_log=False))]
    train_rows = tuple(extract_training_pair(example) for example in standard.train)

    for model_name, factory in factories:
        model = factory(seed)
        train_ms = _train(model, model_name, standard.train)
        rows.append(_record(seed, model_name, "validation_clean", model, train_ms,
                            standard.validation))
        rows.append(_record(seed, model_name, "M1_test_clean", model, train_ms,
                            standard.test))
        for length, examples in chains.items():
            rows.append(_record(seed, model_name, f"M1_chain_{length}", model,
                                train_ms, examples, chain_length=length))
        for distractor_count, examples in distractors.items():
            rows.append(_record(seed, model_name,
                                f"M1_distractors_{distractor_count}", model,
                                train_ms, examples, distractors=distractor_count))

    for noise_rate in NOISE_LEVELS:
        noisy_examples = corrupt_labels(standard.train, noise_rate, seed + 4000)
        noisy_data = tuple(extract_training_pair(example) for example in noisy_examples)
        for model_name, factory in factories:
            model = factory(seed)
            started = time.perf_counter()
            if model_name == "CCN-µ":
                model.fit(noisy_data)
            else:
                for observation in noisy_data:
                    model.observe(*observation)
            train_ms = (time.perf_counter() - started) * 1000
            rows.append(_record(seed, model_name, f"M1_noise_{int(noise_rate * 100)}",
                                model, train_ms, standard.test,
                                noise_rate=noise_rate))

    # Registered single-cell ablations, measured on the same chain examples.
    for ablation in ("Cp", "Mx", "Gt", "In"):
        model = CCNMicroBenchmark(operation_budget=operation_budget,
                                  ablate=(ablation,), retain_causal_log=False)
        train_ms = _train(model, "CCN-µ", standard.train)
        for length, examples in chains.items():
            rows.append(_record(seed, f"CCN-µ remove-{ablation}",
                                f"M1_ablation_{ablation}_chain_{length}",
                                model, train_ms, examples, chain_length=length,
                                ablation=ablation))

    rows.extend(run_heldout_seed(seed, test_count, operation_budget))

    return rows


def run_heldout_seed(seed, test_count=1000, operation_budget=20_000):
    """Run M1's held-out-pair split for the same five benchmark models."""
    world = HiddenWorld(seed)
    heldout, _ = build_heldout_split(world, seed + 3000, test_count=test_count)
    factories = list(BASELINE_FACTORIES) + [("CCN-µ", lambda _seed:
                                             CCNMicroBenchmark(operation_budget=operation_budget,
                                                               retain_causal_log=False))]
    rows = []
    for model_name, factory in factories:
        model = factory(seed)
        train_ms = _train(model, model_name, heldout.train)
        rows.append(_record(seed, model_name, "validation_heldout_training",
                            model, train_ms, heldout.validation))
        rows.append(_record(seed, model_name, "E_unseen_pairs",
                            model, train_ms, heldout.test))
    return rows


def _observe_rows(model, rows):
    for row in rows:
        model.observe(*row)


def _pair_score(model, rows):
    outcomes = [model.predict_pair(a, b) for a, b, _ in rows]
    correct = sum(p.status is S.ANSWER and p.predicate == row[2]
                  for p, row in zip(outcomes, rows))
    return correct / len(rows) if rows else None


def run_continual(seed, operation_budget=20_000):
    rows = []
    for world_name in M12_WORLDS:
        table = m12_world(world_name, seed)
        old_pairs, new_pairs = m12_split(table, seed, 32)
        old_data = m12_observations(old_pairs, seed + 1, repeats=32)
        new_data = m12_observations(new_pairs, seed + 2, repeats=32)
        factories = list(BASELINE_FACTORIES) + [("CCN-µ", lambda _seed:
                                                 CCNMicroBenchmark(operation_budget=operation_budget,
                                                                   retain_causal_log=False))]
        for model_name, factory in factories:
            model = factory(seed)
            phase1_start = time.perf_counter()
            if model_name == "CCN-µ":
                model.fit(old_data)
            else:
                _observe_rows(model, old_data)
            phase1_train_ms = (time.perf_counter() - phase1_start) * 1000
            before_eval_start = time.perf_counter()
            before = _pair_score(model, old_pairs)
            before_eval_ms = (time.perf_counter() - before_eval_start) * 1000
            phase2_start = time.perf_counter()
            if model_name == "CCN-µ":
                model.partial_fit(new_data)
            else:
                _observe_rows(model, new_data)
            phase2_train_ms = (time.perf_counter() - phase2_start) * 1000
            after_eval_start = time.perf_counter()
            after_results = [model.predict_pair(a, b) for a, b, _ in old_pairs]
            after_correct = sum(
                prediction.status is S.ANSWER and prediction.predicate == row[2]
                for prediction, row in zip(after_results, old_pairs)
            )
            after = after_correct / len(old_pairs)
            new_score = _pair_score(model, new_pairs)
            after_eval_ms = (time.perf_counter() - after_eval_start) * 1000
            rows.append({
                "seed": seed, "world": world_name, "model": model_name,
                "operation_budget": getattr(model, "operation_budget", None),
                "network_cells": 32 if model_name == "CCN-µ" else None,
                "network_spec_digest": getattr(model, "network_spec_digest", None),
                "phase_observations": 32,
                "phase1_train_ms": phase1_train_ms,
                "phase2_train_ms": phase2_train_ms,
                "evaluation_ms": before_eval_ms + after_eval_ms,
                "ticks": getattr(model, "ticks", None),
                "operations": getattr(model, "total_operations", None),
                "packets": getattr(model, "messages", None),
                "drops": getattr(model, "drops", None),
                "causal_trace_digest": getattr(model, "trace_digest", None),
                "old_accuracy_before": before, "old_accuracy_after": after,
                "retention": after / before if before else None,
                "new_accuracy_after": new_score,
                "retained_old_outcomes": after_correct / len(old_pairs),
                "expected_old_pairs": len(old_pairs),
            })
    return rows


def _write_rows(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        fieldnames = list(dict.fromkeys(key for row in rows for key in row))
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _write_summary(path, rows, group_keys):
    groups = defaultdict(list)
    for row in rows:
        groups[tuple(row.get(key) for key in group_keys)].append(row)
    metrics = sorted({key for row in rows for key, value in row.items()
                      if isinstance(value, (int, float))
                      and key not in (*group_keys, "seed")})
    fields = [*group_keys, "metric", "mean", "std", "n"]
    output = []
    for group, group_rows in groups.items():
        for metric in metrics:
            values = [row[metric] for row in group_rows if row.get(metric) is not None]
            if values:
                output.append(dict(zip(group_keys, group), metric=metric,
                                   mean=statistics.mean(values),
                                   std=statistics.stdev(values) if len(values) > 1 else None,
                                   n=len(values)))
    _write_rows(path, output)


def _write_csv_summary(path, rows, group_keys):
    """Summarize existing CSV rows whose numeric fields were parsed as text."""
    groups = defaultdict(list)
    for row in rows:
        groups[tuple(row.get(key) for key in group_keys)].append(row)
    metrics = ("accuracy", "coverage", "selective_accuracy", "unknown", "ambiguous",
               "inconsistent", "budget_exhausted", "incomplete", "error",
               "mean_operations", "evaluation_ms", "train_ms", "ticks", "packets", "drops")
    fields = [*group_keys, "metric", "mean", "std", "n"]
    output = []
    for group, group_rows in groups.items():
        for metric in metrics:
            values = []
            for row in group_rows:
                try:
                    if row.get(metric, "") != "":
                        values.append(float(row[metric]))
                except (TypeError, ValueError):
                    continue
            if values:
                output.append(dict(zip(group_keys, group), metric=metric,
                                   mean=statistics.mean(values),
                                   std=statistics.stdev(values) if len(values) > 1 else None,
                                   n=len(values)))
    _write_rows(path, output)


def evaluate_failure_criteria(suite_rows, continual_rows, pair_csv):
    checks = []

    def record(name, passed, detail):
        checks.append({"criterion": name, "result": "PASS" if passed else "FAIL",
                       "detail": detail})

    chain_comparisons = []
    for row in suite_rows:
        if row["model"] != "CCN-µ" or not row["suite"].startswith("M1_chain_"):
            continue
        reference = next(other for other in suite_rows
                         if other["seed"] == row["seed"]
                         and other["suite"] == row["suite"]
                         and other["model"] == "Frequency")
        chain_comparisons.append(float(row["accuracy"]) >= float(reference["accuracy"]))
    record("CCN chain accuracy >= Frequency at each seed and length",
           bool(chain_comparisons) and all(chain_comparisons),
           f"paired checks={len(chain_comparisons)}; min accuracy difference="
           f"{min((float(row['accuracy']) - float(next(other['accuracy'] for other in suite_rows if other['seed'] == row['seed'] and other['suite'] == row['suite'] and other['model'] == 'Frequency')) for row in suite_rows if row['model'] == 'CCN-µ' and row['suite'].startswith('M1_chain_')), default=math.nan):.6f}")

    noise_comparisons = []
    for row in suite_rows:
        if row["model"] != "CCN-µ" or not row["suite"].startswith("M1_noise_"):
            continue
        reference = next(other for other in suite_rows
                         if other["seed"] == row["seed"]
                         and other["suite"] == row["suite"]
                         and other["model"] == "Frequency")
        noise_comparisons.append(float(row["accuracy"]) >= float(reference["accuracy"]))
    record("CCN noise accuracy >= Frequency at each seed and level",
           bool(noise_comparisons) and all(noise_comparisons),
           f"paired checks={len(noise_comparisons)}")

    ccn_retention = [row for row in continual_rows if row["model"] == "CCN-µ"]
    record("CCN continual retention is 100%",
           bool(ccn_retention) and all(float(row["retention"]) >= 1.0
                                       and float(row["retained_old_outcomes"]) == 1.0
                                       for row in ccn_retention),
           f"world/seed checks={len(ccn_retention)}; minimum retention="
           f"{min((float(row['retention']) for row in ccn_retention), default=math.nan):.6f}")

    ablation_ccn = [row for row in suite_rows if row["model"] == "CCN-µ"
                    and row["suite"].startswith("M1_chain_")]
    ablation_checks = {}
    for ablation in ("Cp", "Mx", "Gt", "In"):
        ablated = [row for row in suite_rows
                   if row["model"] == f"CCN-µ remove-{ablation}"
                   and row["suite"].startswith(f"M1_ablation_{ablation}_chain_")]
        pairs = []
        for row in ablated:
            length = row["chain_length"]
            baseline = next(other for other in ablation_ccn
                            if other["seed"] == row["seed"]
                            and other["chain_length"] == length)
            pairs.append((float(baseline["accuracy"]), float(row["accuracy"]),
                          float(row["coverage"])))
        if ablation == "Cp":
            passed = bool(pairs) and all(base > ablated_acc and coverage == 0.0
                                         for base, ablated_acc, coverage in pairs)
            detail = (f"paired checks={len(pairs)}; Cp removal abstention="
                      f"{sum(cov == 0.0 for _, _, cov in pairs)}/{len(pairs)}")
        else:
            passed = bool(pairs) and all(base == ablated_acc for base, ablated_acc, _ in pairs)
            detail = (f"paired checks={len(pairs)}; exact score matches="
                      f"{sum(base == ablated_acc for base, ablated_acc, _ in pairs)}/{len(pairs)}")
        record(f"Ablation {ablation}: expected chain role", passed, detail)

    pair_rows = list(csv.DictReader(open(pair_csv, newline="", encoding="utf-8")))
    ccn_seen = [row for row in pair_rows if row["model"] == "CCN-µ" and row["suite"] == "seen"]
    freq_seen = {(row["seed"], row["world"], row["regime"], row["noise"]): row
                 for row in pair_rows if row["model"] == "Frequency" and row["suite"] == "seen"}
    seen_pass = bool(ccn_seen) and all(
        float(row["accuracy"]) >= float(freq_seen[(row["seed"], row["world"],
                                                   row["regime"], row["noise"])]["accuracy"])
        for row in ccn_seen)
    record("CCN seen-pair accuracy >= Frequency", seen_pass,
           f"paired settings={len(ccn_seen)}")
    ccn_heldout = [row for row in pair_rows
                   if row["model"] == "CCN-µ" and row["suite"] == "heldout"
                   and int(row.get("test_count") or 0) > 0]
    record("CCN does not answer unsupported unseen pairs",
           bool(ccn_heldout) and all(float(row["coverage"] or 0) == 0.0
                                     and float(row["accuracy"] or 0) == 0.0
                                     for row in ccn_heldout),
           f"held-out settings={len(ccn_heldout)}; answered coverage=0")

    primitive_dir = Path(__file__).resolve().parents[1] / "ccn" / "primitives"
    references = [path.name for path in primitive_dir.glob("*.py")
                  if "experiments." in path.read_text(encoding="utf-8")]
    record("Primitive modules have no experiments references", not references,
           f"references={references}")
    return checks


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds", type=int, default=10)
    parser.add_argument("--test-count", type=int, default=1000)
    parser.add_argument("--budget", type=int, default=20_000)
    parser.add_argument("--output", default="results/m4_m1_suites.csv")
    parser.add_argument("--continual-output", default="results/m4_continual.csv")
    parser.add_argument("--criteria-output", default="results/m4_failure_criteria.csv")
    parser.add_argument("--pair-results", default="results/m4_step2.csv")
    parser.add_argument("--heldout-only", action="store_true",
                        help="append only the M1 held-out-pair suites to an existing suite CSV")
    args = parser.parse_args()
    if args.seeds < 1 or args.test_count < 64 or args.budget < 1:
        parser.error("Require positive seeds/budget and test-count >= 64")
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    if args.heldout_only:
        suite_path = Path(args.output)
        existing = list(csv.DictReader(suite_path.open(newline="", encoding="utf-8")))
        existing = [row for row in existing
                    if row.get("suite") not in ("validation_heldout_training", "E_unseen_pairs")]
        new_rows = []
        for seed in range(args.seeds):
            new_rows.extend(run_heldout_seed(seed, args.test_count, args.budget))
            print(f"Completed held-out M1 seed {seed}", flush=True)
        all_rows = existing + new_rows
        _write_rows(suite_path, all_rows)
        _write_csv_summary(suite_path.with_name(suite_path.stem + "_summary.csv"),
                           all_rows, ("model", "suite"))
        return
    suite_rows = []
    continual_rows = []
    for seed in range(args.seeds):
        suite_rows.extend(run_m1_seed(seed, args.test_count, args.budget))
        continual_rows.extend(run_continual(seed, args.budget))
        suite_path = Path(args.output)
        continual_path = Path(args.continual_output)
        _write_rows(suite_path, suite_rows)
        _write_summary(suite_path.with_name(suite_path.stem + "_summary.csv"),
                       suite_rows, ("model", "suite"))
        _write_rows(continual_path, continual_rows)
        _write_summary(continual_path.with_name(continual_path.stem + "_summary.csv"),
                       continual_rows, ("model",))
        print(f"Completed M1 relation suites and M1.2 retention seed {seed}", flush=True)
    suite_path = Path(args.output)
    _write_rows(suite_path, suite_rows)
    _write_summary(suite_path.with_name(suite_path.stem + "_summary.csv"),
                   suite_rows, ("model", "suite"))
    continual_path = Path(args.continual_output)
    _write_rows(continual_path, continual_rows)
    _write_summary(continual_path.with_name(continual_path.stem + "_summary.csv"),
                   continual_rows, ("model",))
    criteria = evaluate_failure_criteria(suite_rows, continual_rows, args.pair_results)
    _write_rows(args.criteria_output, criteria)
    for check in criteria:
        print(f"{check['result']}: {check['criterion']} ({check['detail']})")
    print(f"Wrote {suite_path} and {continual_path}")


if __name__ == "__main__":
    main()
