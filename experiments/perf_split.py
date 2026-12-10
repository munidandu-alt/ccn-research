"""H-split: resource-gated Cp candidate splitting, cells versus a flat thread pool.

Both versions use the identical splitting policy: the 8 candidate values of one
query are split into one slice per value, each slice gets ``total_budget // 8``
search operations, and the slice results are merged by the same rule:

* two or more supported values -> AMBIGUOUS (determined even if other slices ran out);
* exactly one supported value and every other value refuted -> ANSWER;
* no supported value and every value refuted -> INCONSISTENT;
* otherwise -> BUDGET_EXHAUSTED.

Cell version: a parent cell and 8 child cells in the real ``ccn.engine.Engine``.
The parent receives the query, emits one slice packet per child, the children
search in the same tick, and the parent merges their results. Flat version: the
same slice searches run in a ``ThreadPoolExecutor`` with one worker per slice and
the same merge. A third reference, "pooled", is the current single Cp search with
the whole budget (sequential over candidates, sharing leftover budget).

Metrics per query: outcome, total operations, and critical-path operations
(split work + the largest slice + merge work; for the engine version this is
measured per tick from the cells' reported operations).

Usage::

    python -m experiments.perf_split --input DEV.jsonl --select be --output OUT.csv
"""
from __future__ import annotations

import argparse
import csv
import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from ccn.engine import CellResult, Engine, Packet
from ccn.primitives.cp import _SearchBudgetExceeded, _associative_completions

DOMAIN = 8
VERDICTS = ("refuted", "supported", "exhausted")
STATUSES = ("ANSWER", "AMBIGUOUS", "INCONSISTENT", "BUDGET_EXHAUSTED")


def _flat(facts):
    return tuple(x for (a, b), c in sorted(facts.items()) for x in (a * DOMAIN + b, c))


def _unflat(values):
    return {divmod(values[i], DOMAIN): values[i + 1] for i in range(0, len(values), 2)}
SPLIT_QUERY, SLICE, SLICE_RESULT, SPLIT_RESULT = (
    "SPLIT_QUERY", "SLICE", "SLICE_RESULT", "SPLIT_RESULT")


def slice_search(facts, target, candidate, budget):
    """Search one candidate value within ``budget``; return (verdict, ops)."""
    try:
        values, _, ops = _associative_completions(
            dict(facts), DOMAIN, target, budget, candidates=(candidate,))
    except _SearchBudgetExceeded:
        return "exhausted", budget
    return ("supported" if values else "refuted"), max(1, ops)


def merge(verdicts):
    supported = [c for c, v in verdicts if v == "supported"]
    refuted = [c for c, v in verdicts if v == "refuted"]
    if len(supported) >= 2:
        return "AMBIGUOUS", None
    if len(supported) == 1 and len(refuted) == DOMAIN - 1:
        return "ANSWER", supported[0]
    if not supported and len(refuted) == DOMAIN:
        return "INCONSISTENT", None
    return "BUDGET_EXHAUSTED", None


# ----------------------------------------------------------------- cell version
@dataclass(frozen=True, slots=True)
class SplitParent:
    cell_id: str = "sp"
    children: tuple[str, ...] = tuple(f"sc{i}" for i in range(DOMAIN))
    initial_persistent_state: tuple = field(init=False, default=())
    initial_transient_state: tuple = field(init=False, default=())

    def step(self, packets, transient_state, persistent_state, operation_budget):
        outputs = []
        results = dict(transient_state)
        for packet in packets:
            if packet.kind == SPLIT_QUERY:
                ta, tb, slice_budget, *facts = packet.payload
                for candidate, child in enumerate(self.children):
                    outputs.append(Packet(self.cell_id, child, SLICE,
                                          (ta, tb, candidate, slice_budget, *facts)))
            elif packet.kind == SLICE_RESULT:
                candidate, verdict, ops = packet.payload
                results[candidate] = (VERDICTS[verdict], ops)
        state = tuple(sorted(results.items()))
        if len(results) == DOMAIN:
            status, value = merge((c, v) for c, (v, _) in results.items())
            outputs.append(Packet(self.cell_id, "sink", SPLIT_RESULT,
                                  (STATUSES.index(status), -1 if value is None else value)))
            state = ()
        return CellResult(tuple(outputs), max(1, len(packets), len(outputs)), state)

    def learn(self, feedback, persistent_state, operation_budget):
        return CellResult((), max(1, len(feedback)), persistent_state)


@dataclass(frozen=True, slots=True)
class SplitChild:
    cell_id: str
    initial_persistent_state: tuple = field(init=False, default=())
    initial_transient_state: tuple = field(init=False, default=())

    def step(self, packets, transient_state, persistent_state, operation_budget):
        outputs = []
        operations = len(packets)
        for packet in packets:
            ta, tb, candidate, slice_budget, *facts = packet.payload
            verdict, ops = slice_search(_unflat(facts), (ta, tb), candidate,
                                        min(slice_budget, operation_budget - operations))
            operations += ops
            outputs.append(Packet(self.cell_id, "sp", SLICE_RESULT,
                                  (candidate, VERDICTS.index(verdict), ops)))
        return CellResult(tuple(outputs), max(1, operations), transient_state)

    def learn(self, feedback, persistent_state, operation_budget):
        return CellResult((), max(1, len(feedback)), persistent_state)


@dataclass(frozen=True, slots=True)
class Sink:
    cell_id: str = "sink"
    initial_persistent_state: tuple = field(init=False, default=())
    initial_transient_state: tuple = field(init=False, default=())

    def step(self, packets, transient_state, persistent_state, operation_budget):
        return CellResult((), max(1, len(packets)),
                          transient_state + tuple(p.payload for p in packets))

    def learn(self, feedback, persistent_state, operation_budget):
        return CellResult((), max(1, len(feedback)), persistent_state)


def run_cells(facts, target, total_budget, tick_budget=10_000_000):
    slice_budget = total_budget // DOMAIN
    children = [SplitChild(f"sc{i}") for i in range(DOMAIN)]
    cells = [SplitParent(), *children, Sink()]
    routes = {(None, "sp", SPLIT_QUERY), ("sp", "sink", SPLIT_RESULT)}
    routes |= {("sp", child.cell_id, SLICE) for child in children}
    routes |= {(child.cell_id, "sp", SLICE_RESULT) for child in children}
    engine = Engine(cells, routes, operation_budget=tick_budget,
                    mailbox_capacity=64, max_ticks=16)
    engine.inject("sp", SPLIT_QUERY, (*target, slice_budget, *_flat(facts)))
    total = critical = ticks = 0
    while engine.pending_messages:
        before = len(engine.causal_log)
        result = engine.tick()
        ticks += 1
        total += result.operations
        # Per-tick critical path: the most expensive single cell in the tick.
        # Child costs come from their SLICE_RESULT payloads (+1 per input packet).
        tick_max = 1
        for record in engine.causal_log[before:]:
            cost = len(record.received)
            cost += sum(p.payload[2] for p in record.emitted if p.kind == SLICE_RESULT)
            cost = max(cost, len(record.emitted))
            tick_max = max(tick_max, cost)
        critical += tick_max
    code, raw = engine.transient_state("sink")[-1]
    status, value = STATUSES[code], (None if raw < 0 else raw)
    engine.end_episode()
    return status, value, total, critical, ticks


# ----------------------------------------------------------------- flat version
def run_flat(facts, target, total_budget):
    slice_budget = total_budget // DOMAIN
    frozen = tuple(sorted(facts.items()))
    with ThreadPoolExecutor(max_workers=DOMAIN) as pool:
        results = list(pool.map(
            lambda c: (c, *slice_search(frozen, target, c, slice_budget)), range(DOMAIN)))
    status, value = merge((c, v) for c, v, _ in results)
    split_ops = merge_ops = DOMAIN  # same bookkeeping as the parent cell
    slice_ops = [ops for _, _, ops in results]
    total = split_ops + sum(slice_ops) + merge_ops
    critical = split_ops + max(slice_ops) + merge_ops
    return status, value, total, critical


def run_pooled(facts, target, total_budget):
    try:
        values, _, ops = _associative_completions(dict(facts), DOMAIN, target, total_budget)
    except _SearchBudgetExceeded:
        return "BUDGET_EXHAUSTED", None, total_budget, total_budget
    if len(values) > 1:
        return "AMBIGUOUS", None, ops, ops
    if len(values) == 1:
        return "ANSWER", values[0], ops, ops
    return "INCONSISTENT", None, ops, ops


def main():
    from experiments.perf_sprint import _case_rows
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", help="perf_sprint JSONL (selects queries)")
    parser.add_argument("--baseline", help="baseline JSONL[.gz] for --select baseline-be")
    parser.add_argument("--select", choices=("be", "baseline-be"), default="be")
    parser.add_argument("--total-budget", type=int, default=20_000)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    from experiments.perf_compare import load
    from experiments.perf_sprint import query_id
    rows = load(args.input) if args.input else []
    if args.select == "be":
        chosen = [r for r in rows if r["m5"][0] == "BUDGET_EXHAUSTED"]
    else:
        chosen = [r for r in load(args.baseline) if r["m5"][0] == "BUDGET_EXHAUSTED"]
    out = []
    cache = {}
    for r in chosen:
        key = (r["seed"], r["world"], r["regime"], r["noise"], r["control"], None, None)
        if key not in cache:
            cache[key] = _case_rows(*key)[0]
        facts = {(a, b): c for a, b, c in cache[key]}
        target = (r["a"], r["b"])
        cs, cv, ctot, ccrit, cticks = run_cells(facts, target, args.total_budget)
        fs, fv, ftot, fcrit = run_flat(facts, target, args.total_budget)
        ps, pv, ptot, pcrit = run_pooled(facts, target, args.total_budget)
        exact = r.get("cm_exact")
        out.append({
            "seed": r["seed"], "regime": r["regime"], "a": r["a"], "b": r["b"],
            "cm_exact": f"{exact[0]}:{exact[1]}" if exact else "",
            "cell_status": cs, "cell_value": cv, "cell_total_ops": ctot,
            "cell_critical_ops": ccrit, "cell_ticks": cticks,
            "flat_status": fs, "flat_value": fv, "flat_total_ops": ftot,
            "flat_critical_ops": fcrit,
            "pooled_status": ps, "pooled_value": pv, "pooled_total_ops": ptot,
            "pooled_critical_ops": pcrit,
        })
    with open(args.output, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(out[0]))
        writer.writeheader()
        writer.writerows(out)
    def resolved(prefix):
        return sum(row[f"{prefix}_status"] != "BUDGET_EXHAUSTED" for row in out)
    def mean(col):
        return round(sum(row[col] for row in out) / len(out), 1)
    wrong = sum(
        bool(row[f"{p}_status"] != "BUDGET_EXHAUSTED" and row["cm_exact"]
             and f"{row[f'{p}_status']}:{row[f'{p}_value']}" != row["cm_exact"])
        for row in out for p in ("cell", "flat", "pooled"))
    print(json.dumps({
        "queries": len(out),
        "resolved": {p: resolved(p) for p in ("cell", "flat", "pooled")},
        "mean_total_ops": {p: mean(f"{p}_total_ops") for p in ("cell", "flat", "pooled")},
        "mean_critical_ops": {p: mean(f"{p}_critical_ops") for p in ("cell", "flat", "pooled")},
        "outcomes_differing_from_cm_exact": wrong,
    }, indent=1))


if __name__ == "__main__":
    main()
