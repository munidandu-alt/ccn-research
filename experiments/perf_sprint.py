"""Perf sprint harness: per-query M5 predictions, invariant hashes and cost.

This harness is additive. It reuses the M1.2 worlds, the M5 Step 4 case grid
(worlds x regimes x noise x label-shuffle x D4/C8 mutations) and the existing
models unchanged. It records every M5 CCN-µ query (seen suite, then held-out
suite, on the same model instance, exactly as ``experiment_005_m5`` does), the
paired Constraint-majority prediction at the registered 20,000-operation budget,
and, for every M5 BUDGET_EXHAUSTED query, an exact Constraint-majority
reference computed with an effectively unbounded budget.

Usage::

    python -m experiments.perf_sprint --seeds 0-9 --workers 4 \
        --output results/perf/dev_cycle00.jsonl
"""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from baselines.constraint import ConstraintBaseline
from experiments.m5_network import M5CCNMicroBenchmark
from experiments.worlds_m12 import REGIMES, WORLDS, observations, split, world
from ccn.types import PredictionStatus as S

NOISE_REGIMES = (32, 56, 64)
MUTATION_COUNTS = (1, 2, 4)
BUDGET = 20_000
REFERENCE_BUDGET = 50_000_000


def _mutated_table(source, source_index, seed, mutations):
    # Imported lazily: experiment_005_m5 imports torch at module level.
    from experiments.experiment_005_m5 import _mutated_table as impl
    return impl(source, source_index, seed, mutations)


def _shuffle_labels(rows, seed):
    import random
    rng = random.Random(seed)
    labels = [row[2] for row in rows]
    rng.shuffle(labels)
    return tuple((row[0], row[1], label) for row, label in zip(rows, labels))


def case_grid(seed):
    """Yield the M5 Step 4 M1.2 case keys for one seed, in registered order."""
    for kind in WORLDS:
        for regime in REGIMES:
            for noise in ((0.0, 0.2) if regime in NOISE_REGIMES else (0.0,)):
                yield (seed, kind, regime, noise, "none", None, None)
                yield (seed, kind, regime, noise, "label-shuffled", None, None)
    for source_world in ("D4", "C8"):
        for mutations in MUTATION_COUNTS:
            for regime in REGIMES:
                for noise in ((0.0, 0.2) if regime in NOISE_REGIMES else (0.0,)):
                    yield (seed, source_world, regime, noise,
                           f"mutation-{mutations}", mutations, source_world)


def _case_rows(seed, kind, regime, noise, control, mutation_count, source_world):
    if control.startswith("mutation-"):
        base = world(source_world, seed)
        table, _ = _mutated_table(base, ("D4", "C8").index(source_world),
                                  seed, mutation_count)
    else:
        table = world(kind, seed)
    seen, held = split(table, seed, regime)
    train_base = tuple(seen)
    if control == "label-shuffled":
        train_base = _shuffle_labels(train_base, seed + 700000 + regime + int(noise * 100))
    train_rows = tuple(observations(train_base, seed, repeats=16, noise=noise))
    return seen, held, train_rows


def _pred(p):
    return [p.status.name, p.predicate]


_SEARCH = {"ops": 0}


def _instrument_cp():
    """Diagnostic only: count Cp associative-search operations per query."""
    import ccn.primitives.cp as cp
    if getattr(cp._associative_completions, "_perf_wrapped", False):
        return
    original = cp._associative_completions

    def wrapped(facts, domain_size, target, budget):
        try:
            result = original(facts, domain_size, target, budget)
        except cp._SearchBudgetExceeded:
            _SEARCH["ops"] += budget + 1
            raise
        _SEARCH["ops"] += result[2]
        return result
    wrapped._perf_wrapped = True
    cp._associative_completions = wrapped


def run_case(key):
    _instrument_cp()
    seed, kind, regime, noise, control, mutation_count, source_world = key
    seen, held, train_rows = _case_rows(*key)
    model = M5CCNMicroBenchmark.new_case(
        law_mode="noisy" if noise > 0 else "clean",
        operation_budget=BUDGET, retain_causal_log=False,
    )
    model.fit(train_rows)
    cm = ConstraintBaseline(budget=BUDGET, majority=True, assume_associative=True)
    for row in train_rows:
        cm.observe(*row)
    out = []
    for suite, rows in (("seen", seen), ("heldout", held)):
        for a, b, truth in rows:
            ticks0, msgs0 = model.ticks, model.messages
            _SEARCH["ops"] = 0
            started = time.perf_counter()
            p = model.predict_pair(a, b)
            wall = (time.perf_counter() - started) * 1000
            q = cm.predict_pair(a, b)
            record = {
                "seed": seed, "world": kind, "regime": regime, "noise": noise,
                "control": control, "suite": suite, "a": a, "b": b, "truth": truth,
                "m5": _pred(p), "m5_ops": model.operations,
                "m5_ticks": model.ticks - ticks0, "m5_packets": model.messages - msgs0,
                "m5_ms": round(wall, 3), "cp_search_ops": _SEARCH["ops"],
                "law_status": getattr(model.law_record, "status", None),
                "cm": _pred(q), "cm_ops": cm.operations,
            }
            if p.status is S.BUDGET_EXHAUSTED:
                ref = ConstraintBaseline(budget=REFERENCE_BUDGET, majority=True,
                                         assume_associative=True)
                for row in train_rows:
                    ref.observe(*row)
                r = ref.predict_pair(a, b)
                record["cm_exact"] = _pred(r)
            out.append(record)
    return out


def _parse_seeds(text):
    seeds = []
    for part in text.split(","):
        if "-" in part:
            lo, hi = part.split("-")
            seeds.extend(range(int(lo), int(hi) + 1))
        else:
            seeds.append(int(part))
    return seeds


def query_id(r):
    return (r["seed"], r["world"], r["regime"], r["noise"], r["control"],
            r["suite"], r["a"], r["b"])


def invariant_hash(records):
    """SHA-256 over sorted (query id, M5 prediction) for non-BE baseline rows."""
    items = sorted((list(query_id(r)), r["m5"]) for r in records
                   if r["m5"][0] != "BUDGET_EXHAUSTED")
    return hashlib.sha256(json.dumps(items, separators=(",", ":")).encode()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", required=True)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--worlds", default=",".join(WORLDS))
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    worlds = set(args.worlds.split(","))
    keys = [key for seed in _parse_seeds(args.seeds) for key in case_grid(seed)
            if key[1] in worlds]
    started = time.perf_counter()
    path = Path(args.output)
    path.parent.mkdir(parents=True, exist_ok=True)
    records = []
    with ProcessPoolExecutor(args.workers) as pool:
        for rows in pool.map(run_case, keys, chunksize=1):
            records.extend(rows)
    with path.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, separators=(",", ":")) + "\n")
    print(json.dumps({"cases": len(keys), "queries": len(records),
                      "wall_s": round(time.perf_counter() - started, 1),
                      "non_be_hash": invariant_hash(records)}))


if __name__ == "__main__":
    main()
