"""Registered M6 structured-null calibration (explicit ``--run`` only)."""
from __future__ import annotations

import argparse
import csv
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import statistics

from ccn.primitives.hypothesis import M6_CANDIDATES, independent_checks
from ccn.primitives.law import DEFAULT_EVIDENCE_POLICY, _resolved_facts
from ccn.primitives.m6_law import (
    M6_FAMILY_ALPHA, M6_MIN_CHECKS, M6_PER_LAW_ALPHA,
    CalibrationCell, FrozenKTable, calibration_estimand,
    clopper_pearson_upper, select_k_l_table,
)
from experiments.m6_structured_nulls import law_holds, structured_null_sources
from experiments.worlds_m12 import observations, split

CALIBRATION_SEED_START = 12_000
CALIBRATION_RUNS = 10_000
CALIBRATION_INITIAL_RANGE_STOP = CALIBRATION_SEED_START + CALIBRATION_RUNS - 1
CALIBRATION_ATTEMPT_CAP = 400_000
CLEAN_REGIMES = (4, 8, 16, 24, 32, 48, 56, 64)
NOISY_REGIMES = (32, 56, 64)
REPEATS = 16
NOISE_LEVEL = 0.20
V2_CALIBRATION_SEED_START = 1_000_000
V2_FAMILY_SEED_START = 2_000_000
V2_DRY_RUN_SEED_START = 900_000


def _conditions():
    for regime in CLEAN_REGIMES:
        yield regime, 0.0, "clean"
    for regime in NOISY_REGIMES:
        yield regime, NOISE_LEVEL, "noisy"


def _support_rows(rows):
    counts = Counter((a, b, value) for a, b, value in rows)
    return tuple((*key, count) for key, count in sorted(counts.items()))


def _mean(values):
    return statistics.fmean(values) if values else 0.0


def _candidate_is_detectable(candidate, changed_keys, table, facts) -> bool:
    """Whether an enumerated check for this law reads a resolved changed fact."""
    if not changed_keys:
        return True
    changed_keys = set(changed_keys)
    return any(
        key in changed_keys and facts.get(key) == table[key]
        for check in candidate.enumerate_checks(facts, 8)
        for key in check.fact_keys
    )


def _family_false_acceptance_strata(table, facts, changed_keys,
                                    thresholds: FrozenKTable) -> tuple[bool, bool, bool]:
    """Return (any-law-detectable, detectable false accept, untouched false accept)."""
    any_detectable = False
    detectable_hit = False
    undetectable_hit = False
    for candidate in M6_CANDIDATES:
        detectable = _candidate_is_detectable(candidate, changed_keys, table, facts)
        any_detectable |= detectable
        if law_holds(table, candidate):
            continue
        k_l = thresholds.get(candidate.law_id)
        if k_l is None:
            continue
        checks = candidate.enumerate_checks(facts, 8)
        if (len(independent_checks(checks)) >= max(M6_MIN_CHECKS, k_l)
                and not any(check.violates for check in checks)):
            if detectable:
                detectable_hit = True
            else:
                undetectable_hit = True
    return any_detectable, detectable_hit, undetectable_hit


def _run_source_main(task):
    """Worker: gather 10,000 detectable outcomes per source condition."""
    candidate, source = task
    condition_specs = tuple(_conditions())
    buffers = {
        condition: {"independent": [], "violations": [], "detectable": [], "seeds": []}
        for condition in condition_specs
    }
    detected = {condition: 0 for condition in condition_specs}
    attempts = {condition: 0 for condition in condition_specs}
    seed = CALIBRATION_SEED_START
    while any(count < CALIBRATION_RUNS and attempts[condition] < CALIBRATION_ATTEMPT_CAP
              for condition, count in detected.items()):
        generated = source.generate(candidate, seed)
        table = generated.as_mapping()
        if law_holds(table, candidate):
            raise AssertionError("structured-null generator produced a true target law")
        for condition in condition_specs:
            if (detected[condition] >= CALIBRATION_RUNS
                    or attempts[condition] >= CALIBRATION_ATTEMPT_CAP):
                continue
            regime, noise, mode = condition
            train, _held_out = split(table, seed, regime)
            observed = observations(train, seed, repeats=REPEATS, noise=noise)
            facts = _resolved_facts(
                _support_rows(observed), mode, DEFAULT_EVIDENCE_POLICY,
            )
            checks = candidate.enumerate_checks(facts, 8)
            independent = independent_checks(checks)
            detectable = _candidate_is_detectable(
                candidate, generated.changed_keys, table, facts,
            )
            bucket = buffers[condition]
            bucket["independent"].append(len(independent))
            bucket["violations"].append(sum(check.violates for check in checks))
            bucket["detectable"].append(detectable)
            bucket["seeds"].append(seed)
            detected[condition] += int(detectable)
            attempts[condition] += 1
        seed += 1

    cells = []
    rows = []
    for regime, noise, mode in condition_specs:
        condition = (regime, noise, mode)
        condition_id = f"{source.source_id}|r{regime}|noise-{noise:.2f}|{mode}"
        bucket = buffers[condition]
        cell = CalibrationCell(
            candidate.law_id, condition_id,
            tuple(bucket["independent"]), tuple(bucket["violations"]),
            tuple(bucket["detectable"]),
            attempt_cap_reached=(
                attempts[condition] >= CALIBRATION_ATTEMPT_CAP
                and detected[condition] < CALIBRATION_RUNS
            ),
        )
        cells.append(cell)
        estimand = calibration_estimand(
            sum(cell.detectable), attempts[condition], cell.attempt_cap_reached,
            minimum_runs=CALIBRATION_RUNS,
        )
        rows.append({
            "law_id": candidate.law_id,
            "source": source.source_id,
            "condition_id": condition_id,
            "regime": regime,
            "noise": noise,
            "mode": mode,
            "attempts": attempts[condition],
            "attempt_cap": CALIBRATION_ATTEMPT_CAP,
            "estimand": estimand,
            "attempt_cap_reached": cell.attempt_cap_reached,
            "detectable_runs": sum(cell.detectable),
            "undetectable_runs": len(cell.detectable) - sum(cell.detectable),
            "independent_min_detectable": min(
                (n for n, flag in zip(cell.independent_counts, cell.detectable) if flag),
                default=0,
            ),
            "independent_mean_detectable": _mean(
                [n for n, flag in zip(cell.independent_counts, cell.detectable) if flag]
            ),
            "independent_max_detectable": max(
                (n for n, flag in zip(cell.independent_counts, cell.detectable) if flag),
                default=0,
            ),
            "runs_with_violations_detectable": sum(
                v > 0 for v, flag in zip(cell.violations, cell.detectable) if flag
            ),
            "seed_start": bucket["seeds"][0],
            "seed_end": bucket["seeds"][-1],
        })
    return source.source_id, tuple(cells), tuple(rows)


def _run_source_family(task):
    """Worker: direct family-wise FWER on detectable and inductive-risk strata."""
    target_candidate, source, thresholds = task
    rows = []
    for regime, noise, mode in _conditions():
        detectable_runs = undetectable_runs = 0
        detectable_hits = undetectable_hits = attempts = 0
        seed = CALIBRATION_SEED_START
        while (detectable_runs < CALIBRATION_RUNS
               and attempts < CALIBRATION_ATTEMPT_CAP):
            generated = source.generate(target_candidate, seed)
            table = generated.as_mapping()
            train, _held_out = split(table, seed, regime)
            observed = observations(train, seed, repeats=REPEATS, noise=noise)
            facts = _resolved_facts(
                _support_rows(observed), mode, DEFAULT_EVIDENCE_POLICY,
            )
            is_detectable, detected_false, untouched_false = (
                _family_false_acceptance_strata(
                    table, facts, generated.changed_keys, thresholds,
                )
            )
            attempts += 1
            if is_detectable:
                detectable_runs += 1
                detectable_hits += int(detected_false)
            else:
                undetectable_runs += 1
            undetectable_hits += int(untouched_false)
            seed += 1
        capped = (attempts >= CALIBRATION_ATTEMPT_CAP
                  and detectable_runs < CALIBRATION_RUNS)
        estimand = calibration_estimand(
            detectable_runs, attempts, capped, minimum_runs=CALIBRATION_RUNS,
        )
        cp_n = (detectable_runs if estimand == "conditional" else attempts)
        upper = (clopper_pearson_upper(detectable_hits, cp_n)
                 if cp_n else None)
        rows.append({
            "target_law_id": target_candidate.law_id,
            "source": source.source_id,
            "regime": regime,
            "noise": noise,
            "mode": mode,
            "attempts": attempts,
            "attempt_cap": CALIBRATION_ATTEMPT_CAP,
            "estimand": estimand,
            "attempt_cap_reached": capped,
            "detectable_runs": detectable_runs,
            "undetectable_runs": undetectable_runs,
            "family_false_accepts_detectable": detectable_hits,
            "family_cp_upper_95_detectable": upper,
            "family_alpha": M6_FAMILY_ALPHA,
            "passes_detectable_fwer": (
                estimand is not None
                and upper is not None and upper <= M6_FAMILY_ALPHA
            ),
            "family_false_accepts_undetectable": undetectable_hits,
            "untouched_false_acceptance_runs": undetectable_hits,
            "untouched_false_acceptance_rate": (
                undetectable_hits / attempts if attempts else None
            ),
            "seed_start": CALIBRATION_SEED_START,
            "seed_end": seed - 1,
        })
    return source.source_id, tuple(rows)


def _write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=tuple(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def merge_source_results(main_results):
    """Merge independent source-worker results in canonical, input-order-free order."""
    ordered = sorted(main_results, key=lambda result: result[0])
    cells = sorted(
        (cell for _source_id, source_cells, _rows in ordered for cell in source_cells),
        key=lambda cell: (cell.law_id, cell.condition_id),
    )
    rows = sorted(
        (row for _source_id, _source_cells, source_rows in ordered for row in source_rows),
        key=lambda row: (row["law_id"], row["condition_id"]),
    )
    return cells, rows


def run_registered_calibration(
    output_dir: str | Path, *, workers: int | None = None,
) -> tuple[FrozenKTable, tuple[dict, ...]]:
    """Run registered structured-null calibration, parallelized by source.

    Each condition collects 10,000 *detectable* trials; skipped undetectable
    trials are retained as a separate inductive-risk stratum. Source task order,
    worker result merge, and CSV row order are deterministic.
    """
    if workers is None:
        workers = max(1, (os.cpu_count() or 1) // 2)
    if not isinstance(workers, int) or isinstance(workers, bool) or workers < 1:
        raise ValueError("workers must be a positive integer")
    tasks = sorted(
        ((candidate, source) for candidate in M6_CANDIDATES
         for source in structured_null_sources(candidate)),
        key=lambda item: (item[1].source_id, item[0].law_id),
    )
    if len({source.source_id for _candidate, source in tasks}) != len(tasks):
        raise ValueError("structured-null source IDs must be unique across candidates")
    with ProcessPoolExecutor(max_workers=min(workers, len(tasks))) as pool:
        main_results = list(pool.map(_run_source_main, tasks))
    all_cells, base_metrics = merge_source_results(main_results)
    thresholds = select_k_l_table(all_cells, minimum_runs=CALIBRATION_RUNS)

    thresholds_by_condition = {
        (cell.law_id, cell.condition_id): (thresholds.get(cell.law_id), cell)
        for cell in all_cells
    }
    metrics = []
    threshold_rows = []
    for row in base_metrics:
        k_l, cell = thresholds_by_condition[(row["law_id"], row["condition_id"])]
        detectable = [
            (count, violations) for count, violations, flag in zip(
                cell.independent_counts, cell.violations, cell.detectable,
            ) if flag
        ]
        undetectable = [
            (count, violations) for count, violations, flag in zip(
                cell.independent_counts, cell.violations, cell.detectable,
            ) if not flag
        ]
        detectable_hits = (
            sum(count >= k_l and violations == 0 for count, violations in detectable)
            if k_l is not None else None
        )
        undetectable_hits = (
            sum(count >= k_l and violations == 0 for count, violations in undetectable)
            if k_l is not None else None
        )
        outcome_digest = sha256(json.dumps(
            (cell.independent_counts, cell.violations, cell.detectable,
             cell.attempt_cap_reached),
            separators=(",", ":"),
        ).encode("utf-8")).hexdigest()
        estimand = calibration_estimand(
            len(detectable), len(cell.independent_counts),
            cell.attempt_cap_reached, minimum_runs=CALIBRATION_RUNS,
        )
        cp_n = (len(detectable) if estimand == "conditional"
                else len(cell.independent_counts))
        metrics.append({
            **row,
            "k_l": k_l,
            "estimand": estimand,
            "attempt_cap_reached": cell.attempt_cap_reached,
            "detectable_false_accepts_at_k_l": detectable_hits,
            "detectable_cp_upper_95_at_k_l": (
                clopper_pearson_upper(detectable_hits, cp_n)
                if detectable_hits is not None and estimand is not None and cp_n else None
            ),
            "undetectable_acceptances_at_k_l": undetectable_hits,
            "undetectable_acceptance_rate_at_k_l": (
                undetectable_hits / len(undetectable)
                if undetectable_hits is not None and undetectable else None
            ),
            "outcome_digest": outcome_digest,
            "threshold_digest": thresholds.digest,
            "calibration_digest": thresholds.calibration_digest,
        })
        detected_counts = [count for count, _violations in detectable]
        possible_ks = {M6_MIN_CHECKS}
        maximum_count = max(detected_counts, default=0)
        possible_ks.update(count + 1 for count in detected_counts
                           if M6_MIN_CHECKS <= count < maximum_count)
        for tested_k in sorted(possible_ks):
            false_accepts = sum(
                count >= tested_k and violations == 0
                for count, violations in detectable
            )
            upper = (clopper_pearson_upper(false_accepts, cp_n)
                     if estimand is not None and cp_n else None)
            threshold_rows.append({
                "law_id": cell.law_id,
                "condition_id": cell.condition_id,
                "k_tested": tested_k,
                "estimand": estimand,
                "attempt_cap_reached": cell.attempt_cap_reached,
                "attempts": len(cell.independent_counts),
                "detectable_runs": len(detectable),
                "false_accepts": false_accepts,
                "cp_upper_95": upper,
                "per_law_alpha": M6_PER_LAW_ALPHA,
                "passes": upper is not None and upper <= M6_PER_LAW_ALPHA,
            })

    family_tasks = sorted(
        ((candidate, source, thresholds) for candidate in M6_CANDIDATES
         for source in structured_null_sources(candidate)),
        key=lambda item: (item[1].source_id, item[0].law_id),
    )
    with ProcessPoolExecutor(max_workers=min(workers, len(family_tasks))) as pool:
        family_results = list(pool.map(_run_source_family, family_tasks))
    familywise_rows = sorted(
        (row for _source_id, rows in family_results for row in rows),
        key=lambda row: (row["target_law_id"], row["source"], row["regime"], row["noise"]),
    )

    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    _write_csv(output_path / "m6_structured_calibration.csv", metrics)
    _write_csv(output_path / "m6_calibration_thresholds.csv", threshold_rows)
    _write_csv(output_path / "m6_structured_fwer.csv", familywise_rows)
    with (output_path / "m6_k_l.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("law_id", "k_l", "calibration_digest", "threshold_digest"))
        for law_id, k_l in thresholds.entries:
            writer.writerow((law_id, "" if k_l is None else k_l,
                             thresholds.calibration_digest, thresholds.digest))
    return thresholds, tuple(metrics)


@dataclass(frozen=True, slots=True)
class V2CalibrationCell:
    """Compact v2 outcomes for one law/source/condition cell."""

    law_id: str
    source_id: str
    condition_id: str
    attempts: int
    applicable_runs: int
    not_applicable_runs: int
    detectable_histogram: tuple[tuple[int, int, int], ...]
    undetectable_histogram: tuple[tuple[int, int, int], ...]
    attempt_cap_reached: bool
    seed_start: int
    seed_end: int

    @property
    def detectable_runs(self) -> int:
        return sum(n for _checks, _violations, n in self.detectable_histogram)

    @property
    def undetectable_runs(self) -> int:
        return sum(n for _checks, _violations, n in self.undetectable_histogram)

    @property
    def is_not_applicable(self) -> bool:
        return self.applicable_runs == 0


def _v2_source_specs():
    """Return the 64 unique source instances with their generating laws."""
    specs = tuple(
        (candidate, source)
        for candidate in M6_CANDIDATES
        for source in structured_null_sources(candidate)
    )
    ids = tuple(source.source_id for _candidate, source in specs)
    if len(specs) != 64 or len(set(ids)) != 64:
        raise ValueError("M6 v2 expects exactly 64 uniquely named structured sources")
    return tuple(sorted(specs, key=lambda item: item[1].source_id))


def _v2_law_detectable(candidate, parent_law_holds, changed_keys, table, facts):
    """Apply v2's parent-aware, law-specific observability rule."""
    if not parent_law_holds:
        return True
    changed_keys = set(changed_keys)
    return any(
        key in changed_keys and facts.get(key) == table[key]
        for check in candidate.enumerate_checks(facts, 8)
        for key in check.fact_keys
    )


def _v2_estimand(cell: V2CalibrationCell, *, detectable_target: int):
    if cell.is_not_applicable:
        return "not-applicable"
    return calibration_estimand(
        cell.detectable_runs, cell.attempts, cell.attempt_cap_reached,
        minimum_runs=detectable_target,
    )


def _run_source_v2(task):
    """Generate one table per seed and evaluate all 21 laws on that table."""
    generator_candidate, source, detectable_target, attempt_cap, seed_start, conditions = task
    states = {
        (candidate.law_id, condition): {
            "attempts": 0,
            "applicable": 0,
            "not_applicable": 0,
            "detectable": Counter(),
            "undetectable": Counter(),
        }
        for candidate in M6_CANDIDATES for condition in conditions
    }

    for seed in range(seed_start, seed_start + attempt_cap):
        active_conditions = tuple(
            condition for condition in conditions
            if any(
                states[(candidate.law_id, condition)]["attempts"] < attempt_cap
                and sum(states[(candidate.law_id, condition)]["detectable"].values())
                < detectable_target
                for candidate in M6_CANDIDATES
            )
        )
        if not active_conditions:
            break

        generated = source.generate(generator_candidate, seed)
        table = generated.as_mapping()
        parent = generated.parent_mapping()
        table_truth = {candidate.law_id: law_holds(table, candidate)
                       for candidate in M6_CANDIDATES}
        parent_truth = {candidate.law_id: law_holds(parent, candidate)
                        for candidate in M6_CANDIDATES}

        for condition in active_conditions:
            regime, noise, mode = condition
            train, _held_out = split(table, seed, regime)
            observed = observations(train, seed, repeats=REPEATS, noise=noise)
            facts = _resolved_facts(
                _support_rows(observed), mode, DEFAULT_EVIDENCE_POLICY,
            )
            for candidate in M6_CANDIDATES:
                state = states[(candidate.law_id, condition)]
                detected_so_far = sum(state["detectable"].values())
                if state["attempts"] >= attempt_cap or detected_so_far >= detectable_target:
                    continue
                state["attempts"] += 1
                if table_truth[candidate.law_id]:
                    state["not_applicable"] += 1
                    continue

                state["applicable"] += 1
                checks = candidate.enumerate_checks(facts, 8)
                independent_count = len(independent_checks(checks))
                violation_count = sum(check.violates for check in checks)
                detectable = _v2_law_detectable(
                    candidate, parent_truth[candidate.law_id],
                    generated.changed_keys, table, facts,
                )
                histogram = state["detectable" if detectable else "undetectable"]
                histogram[(independent_count, violation_count)] += 1

    cells = []
    rows = []
    for candidate in M6_CANDIDATES:
        for condition in conditions:
            regime, noise, mode = condition
            state = states[(candidate.law_id, condition)]
            attempts = state["attempts"]
            detectable_runs = sum(state["detectable"].values())
            cells.append(V2CalibrationCell(
                law_id=candidate.law_id,
                source_id=source.source_id,
                condition_id=f"{source.source_id}|r{regime}|noise-{noise:.2f}|{mode}",
                attempts=attempts,
                applicable_runs=state["applicable"],
                not_applicable_runs=state["not_applicable"],
                detectable_histogram=tuple(
                    (*key, count) for key, count in sorted(state["detectable"].items())
                ),
                undetectable_histogram=tuple(
                    (*key, count) for key, count in sorted(state["undetectable"].items())
                ),
                attempt_cap_reached=(attempts >= attempt_cap
                                     and detectable_runs < detectable_target),
                seed_start=seed_start,
                seed_end=seed_start + attempts - 1,
            ))
    return source.source_id, tuple(cells)


def _v2_cell_false_accepts(cell: V2CalibrationCell, k_l: int, *, detectable=True):
    histogram = (cell.detectable_histogram if detectable
                 else cell.undetectable_histogram)
    return sum(count for independent_count, violations, count in histogram
               if independent_count >= k_l and violations == 0)


def _select_v2_k_l_table(cells, *, detectable_target=CALIBRATION_RUNS,
                         per_law_alpha=M6_PER_LAW_ALPHA):
    """Select each law's empirical threshold over every applicable source cell."""
    by_law = {candidate.law_id: [] for candidate in M6_CANDIDATES}
    for cell in cells:
        by_law[cell.law_id].append(cell)

    selected = {}
    bindings = {}
    digest_rows = []
    for candidate in M6_CANDIDATES:
        law_cells = sorted(by_law[candidate.law_id],
                           key=lambda cell: (cell.source_id, cell.condition_id))
        applicable = [cell for cell in law_cells if not cell.is_not_applicable]
        for cell in law_cells:
            digest_rows.append((
                cell.law_id, cell.source_id, cell.condition_id, cell.attempts,
                cell.applicable_runs, cell.not_applicable_runs,
                cell.detectable_histogram, cell.undetectable_histogram,
                cell.attempt_cap_reached,
            ))
        if not applicable:
            selected[candidate.law_id] = None
            bindings[candidate.law_id] = {
                "source": "", "condition": "", "reason": "no-applicable-cells",
                "k_failed": "", "hits": "", "denominator": "", "upper": "",
            }
            continue
        if any(_v2_estimand(cell, detectable_target=detectable_target) is None
               for cell in applicable):
            selected[candidate.law_id] = None
            bindings[candidate.law_id] = {
                "source": "", "condition": "", "reason": "unestimable-cell",
                "k_failed": "", "hits": "", "denominator": "", "upper": "",
            }
            continue

        max_checks = max(
            (n_checks for cell in applicable
             for n_checks, _violations, _count in cell.detectable_histogram),
            default=0,
        )
        tested_ks = {M6_MIN_CHECKS, max_checks + 1}
        for cell in applicable:
            tested_ks.update(
                n_checks + delta
                for n_checks, _violations, _count in cell.detectable_histogram
                if n_checks >= M6_MIN_CHECKS
                for delta in (0, 1)
            )

        chosen = None
        for k_l in sorted(tested_ks):
            if k_l < M6_MIN_CHECKS:
                continue
            passes = True
            for cell in applicable:
                hits = _v2_cell_false_accepts(cell, k_l, detectable=True)
                estimand = _v2_estimand(cell, detectable_target=detectable_target)
                denominator = (cell.detectable_runs if estimand == "conditional"
                              else cell.attempts)
                if not denominator or clopper_pearson_upper(hits, denominator) > per_law_alpha:
                    passes = False
                    break
            if passes:
                chosen = k_l
                break
        selected[candidate.law_id] = chosen
        if chosen == M6_MIN_CHECKS:
            bindings[candidate.law_id] = {
                "source": "", "condition": "", "reason": "floor",
                "k_failed": "", "hits": "", "denominator": "", "upper": "",
            }
        elif chosen is None:
            bindings[candidate.law_id] = {
                "source": "", "condition": "", "reason": "no-passing-k",
                "k_failed": "", "hits": "", "denominator": "", "upper": "",
            }
        else:
            failed_ks = [k for k in tested_ks if k < chosen]
            k_failed = max(failed_ks)

            def cell_stats(cell):
                hits = _v2_cell_false_accepts(cell, k_failed, detectable=True)
                estimand = _v2_estimand(cell, detectable_target=detectable_target)
                denominator = (cell.detectable_runs if estimand == "conditional"
                              else cell.attempts)
                upper = clopper_pearson_upper(hits, denominator) if denominator else 0.0
                return hits, denominator, upper

            failing_cells = [
                cell for cell in applicable
                if cell_stats(cell)[2] > per_law_alpha
            ]
            if not failing_cells:
                raise AssertionError("selected k_L has no failing predecessor cell")
            binding_cell = min(
                failing_cells,
                key=lambda cell: (-cell_stats(cell)[2], cell.source_id, cell.condition_id),
            )
            hits, denominator, upper = cell_stats(binding_cell)
            bindings[candidate.law_id] = {
                "source": binding_cell.source_id,
                "condition": binding_cell.condition_id,
                "reason": "largest-failing-k-below-threshold",
                "k_failed": k_failed,
                "hits": hits,
                "denominator": denominator,
                "upper": upper,
            }

    calibration_digest = sha256(json.dumps(digest_rows, separators=(",", ":"))
                                 .encode("utf-8")).hexdigest()
    return FrozenKTable.from_mapping(selected, calibration_digest), bindings


def _v2_cell_metrics_row(cell, k_l, binding, *, detectable_target):
    estimand = _v2_estimand(cell, detectable_target=detectable_target)
    detected_counts = [
        (checks, count) for checks, _violations, count in cell.detectable_histogram
    ]
    if detected_counts:
        n_detect = sum(count for _checks, count in detected_counts)
        min_checks = min(checks for checks, _count in detected_counts)
        max_checks = max(checks for checks, _count in detected_counts)
        mean_checks = sum(checks * count for checks, count in detected_counts) / n_detect
    else:
        min_checks = mean_checks = max_checks = 0
    if k_l is None:
        detect_hits = undetect_hits = upper = None
    else:
        detect_hits = _v2_cell_false_accepts(cell, k_l, detectable=True)
        undetect_hits = _v2_cell_false_accepts(cell, k_l, detectable=False)
        denominator = (cell.detectable_runs if estimand == "conditional"
                       else cell.attempts)
        upper = clopper_pearson_upper(detect_hits, denominator) if denominator else None
    parts = cell.condition_id.split("|")
    return {
        "law_id": cell.law_id,
        "source": cell.source_id,
        "condition_id": cell.condition_id,
        "regime": parts[1][1:],
        "noise": parts[2].split("-", 1)[1],
        "mode": parts[3],
        "attempts": cell.attempts,
        "attempt_cap_reached": cell.attempt_cap_reached,
        "cell_status": "not-applicable" if cell.is_not_applicable else "applicable",
        "estimand": estimand,
        "applicable_runs": cell.applicable_runs,
        "not_applicable_runs": cell.not_applicable_runs,
        "detectable_runs": cell.detectable_runs,
        "undetectable_runs": cell.undetectable_runs,
        "independent_min_detectable": min_checks,
        "independent_mean_detectable": mean_checks,
        "independent_max_detectable": max_checks,
        "detectable_false_accepts_at_k_l": detect_hits,
        "detectable_cp_upper_95_at_k_l": upper,
        "undetectable_acceptances_at_k_l": undetect_hits,
        "k_l": k_l,
        "binding_source": binding["source"],
        "binding_condition": binding["condition"],
        "binding_reason": binding["reason"],
        "binding_k_failed": binding["k_failed"],
        "binding_hits": binding["hits"],
        "binding_denominator": binding["denominator"],
        "binding_upper_95": binding["upper"],
        "seed_start": cell.seed_start,
        "seed_end": cell.seed_end,
    }


def _run_source_family_v2(task):
    """Measure cross-law family error using v2's per-law detectability."""
    generator_candidate, source, thresholds, detectable_target, attempt_cap, seed_start, conditions = task
    rows = []
    for condition in conditions:
        regime, noise, mode = condition
        attempts = detectable_runs = undetectable_runs = 0
        detectable_hits = untouched_hits = 0
        seed = seed_start
        while detectable_runs < detectable_target and attempts < attempt_cap:
            generated = source.generate(generator_candidate, seed)
            table = generated.as_mapping()
            parent = generated.parent_mapping()
            table_truth = {candidate.law_id: law_holds(table, candidate)
                           for candidate in M6_CANDIDATES}
            parent_truth = {candidate.law_id: law_holds(parent, candidate)
                            for candidate in M6_CANDIDATES}
            train, _held_out = split(table, seed, regime)
            observed = observations(train, seed, repeats=REPEATS, noise=noise)
            facts = _resolved_facts(
                _support_rows(observed), mode, DEFAULT_EVIDENCE_POLICY,
            )
            family_detectable = family_hit = untouched_hit = False
            for candidate in M6_CANDIDATES:
                if table_truth[candidate.law_id]:
                    continue
                detectable = _v2_law_detectable(
                    candidate, parent_truth[candidate.law_id],
                    generated.changed_keys, table, facts,
                )
                family_detectable |= detectable
                k_l = thresholds.get(candidate.law_id)
                if k_l is None:
                    continue
                checks = candidate.enumerate_checks(facts, 8)
                accepted = (
                    len(independent_checks(checks)) >= max(M6_MIN_CHECKS, k_l)
                    and not any(check.violates for check in checks)
                )
                if accepted and detectable:
                    family_hit = True
                elif accepted:
                    untouched_hit = True
            attempts += 1
            if family_detectable:
                detectable_runs += 1
                detectable_hits += int(family_hit)
            else:
                undetectable_runs += 1
            untouched_hits += int(untouched_hit)
            seed += 1

        capped = attempts >= attempt_cap and detectable_runs < detectable_target
        if detectable_runs >= detectable_target:
            estimand = "conditional"
            denominator = detectable_runs
        elif capped:
            estimand = "per-attempt-capped"
            denominator = attempts
        else:
            estimand = None
            denominator = attempts
        upper = (clopper_pearson_upper(detectable_hits, denominator)
                 if denominator else None)
        rows.append({
            "source": source.source_id,
            "regime": regime,
            "noise": noise,
            "mode": mode,
            "attempts": attempts,
            "attempt_cap": attempt_cap,
            "attempt_cap_reached": capped,
            "estimand": estimand,
            "detectable_runs": detectable_runs,
            "undetectable_runs": undetectable_runs,
            "family_false_accepts_detectable": detectable_hits,
            "family_cp_upper_95": upper,
            "family_alpha": M6_FAMILY_ALPHA,
            "passes_fwer": estimand is not None and upper is not None
                           and upper <= M6_FAMILY_ALPHA,
            "untouched_family_false_accepts": untouched_hits,
            "untouched_family_acceptance_rate_per_attempt": (
                untouched_hits / attempts if attempts else None
            ),
            "seed_start": seed_start,
            "seed_end": seed - 1,
            "family_seed_start": seed_start,
            "family_seed_end": seed - 1,
        })
    return source.source_id, tuple(rows)


def _v2_k_l_rows(thresholds, bindings):
    rows = []
    for candidate in M6_CANDIDATES:
        binding = bindings[candidate.law_id]
        rows.append({
            "law_id": candidate.law_id,
            "k_l": thresholds.get(candidate.law_id),
            "binding_source": binding["source"],
            "binding_condition": binding["condition"],
            "binding_reason": binding["reason"],
            "binding_k_failed": binding["k_failed"],
            "binding_hits": binding["hits"],
            "binding_denominator": binding["denominator"],
            "binding_upper_95": binding["upper"],
            "registered_detectable_runs": CALIBRATION_RUNS,
            "registered_attempt_cap": CALIBRATION_ATTEMPT_CAP,
            "registered_selection_seed_start": V2_CALIBRATION_SEED_START,
            "registered_selection_seed_end_exclusive": (
                V2_CALIBRATION_SEED_START + CALIBRATION_ATTEMPT_CAP
            ),
            "registered_family_seed_start": V2_FAMILY_SEED_START,
            "registered_family_seed_end_exclusive": (
                V2_FAMILY_SEED_START + CALIBRATION_ATTEMPT_CAP
            ),
            "registered_family_attempt_cap": CALIBRATION_ATTEMPT_CAP,
            "calibration_digest": thresholds.calibration_digest,
            "threshold_digest": thresholds.digest,
        })
    return rows


def run_v2_calibration(
    output_dir: str | Path | None = "results/m6_calibration_v2", *,
    workers: int | None = None, detectable_target: int = CALIBRATION_RUNS,
    attempt_cap: int = CALIBRATION_ATTEMPT_CAP,
    seed_start: int = V2_CALIBRATION_SEED_START,
    family_seed_start: int = V2_FAMILY_SEED_START,
):
    """Run cross-law v2 calibration; ``output_dir=None`` discards dry-run outputs."""
    if workers is None:
        workers = max(1, (os.cpu_count() or 1) // 2)
    if (not isinstance(workers, int) or isinstance(workers, bool) or workers < 1
            or not isinstance(detectable_target, int) or isinstance(detectable_target, bool)
            or detectable_target < 1 or not isinstance(attempt_cap, int)
            or isinstance(attempt_cap, bool) or attempt_cap < 1
            or not isinstance(seed_start, int) or isinstance(seed_start, bool)
            or seed_start < 0 or not isinstance(family_seed_start, int)
            or isinstance(family_seed_start, bool) or family_seed_start < 0):
        raise ValueError("invalid v2 calibration parameters")
    conditions = tuple(_conditions())
    specs = _v2_source_specs()
    main_tasks = tuple(
        (candidate, source, detectable_target, attempt_cap, seed_start, conditions)
        for candidate, source in specs
    )
    with ProcessPoolExecutor(max_workers=min(workers, len(main_tasks))) as pool:
        main_results = list(pool.map(_run_source_v2, main_tasks))
    cells = sorted(
        (cell for _source_id, source_cells in main_results for cell in source_cells),
        key=lambda cell: (cell.law_id, cell.source_id, cell.condition_id),
    )
    thresholds, bindings = _select_v2_k_l_table(
        cells, detectable_target=detectable_target,
    )

    metric_rows = []
    threshold_rows = []
    for cell in cells:
        k_l = thresholds.get(cell.law_id)
        binding = bindings[cell.law_id]
        metric_rows.append(_v2_cell_metrics_row(
            cell, k_l, binding, detectable_target=detectable_target,
        ))
        if cell.is_not_applicable:
            threshold_rows.append({
                "law_id": cell.law_id,
                "source": cell.source_id,
                "condition_id": cell.condition_id,
                "estimand": "not-applicable",
                "k_tested": "",
                "attempts": cell.attempts,
                "detectable_runs": 0,
                "false_accepts": 0,
                "cp_upper_95": "",
                "per_law_alpha": M6_PER_LAW_ALPHA,
                "passes": "excluded",
            })
            continue
        estimand = _v2_estimand(cell, detectable_target=detectable_target)
        denominator = (cell.detectable_runs if estimand == "conditional"
                       else cell.attempts)
        tested_ks = {M6_MIN_CHECKS}
        max_checks = max((n for n, _v, _count in cell.detectable_histogram), default=0)
        tested_ks.add(max_checks + 1)
        tested_ks.update(n + d for n, _v, _count in cell.detectable_histogram
                         if n >= M6_MIN_CHECKS for d in (0, 1))
        for k_tested in sorted(tested_ks):
            hits = _v2_cell_false_accepts(cell, k_tested, detectable=True)
            upper = clopper_pearson_upper(hits, denominator) if denominator else None
            threshold_rows.append({
                "law_id": cell.law_id,
                "source": cell.source_id,
                "condition_id": cell.condition_id,
                "estimand": estimand,
                "k_tested": k_tested,
                "attempts": cell.attempts,
                "detectable_runs": cell.detectable_runs,
                "false_accepts": hits,
                "cp_upper_95": upper,
                "per_law_alpha": M6_PER_LAW_ALPHA,
                "passes": upper is not None and upper <= M6_PER_LAW_ALPHA,
            })

    family_tasks = tuple(
        (candidate, source, thresholds, detectable_target, attempt_cap,
         family_seed_start, conditions)
        for candidate, source in specs
    )
    with ProcessPoolExecutor(max_workers=min(workers, len(family_tasks))) as pool:
        family_results = list(pool.map(_run_source_family_v2, family_tasks))
    family_rows = sorted(
        (row for _source_id, rows in family_results for row in rows),
        key=lambda row: (row["source"], row["regime"], row["noise"]),
    )

    k_rows = _v2_k_l_rows(thresholds, bindings)
    if output_dir is not None:
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)
        _write_csv(output_path / "m6_structured_calibration_v2.csv", metric_rows)
        _write_csv(output_path / "m6_calibration_thresholds_v2.csv", threshold_rows)
        _write_csv(output_path / "m6_structured_fwer_v2.csv", family_rows)
        _write_csv(output_path / "m6_k_l_v2.csv", k_rows)
    return thresholds, tuple(metric_rows), tuple(family_rows)


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--run", action="store_true",
                        help="run all conditions until each has 10,000 detectable trials")
    parser.add_argument("--run-v2", action="store_true",
                        help="run registered cross-law v2 calibration")
    parser.add_argument("--dry-run-v2", action="store_true",
                        help="run v2 timing-only calibration without writing outputs")
    parser.add_argument("--output-dir", default="results/m6_calibration")
    parser.add_argument("--v2-output-dir", default="results/m6_calibration_v2")
    parser.add_argument("--workers", type=int, default=None,
                        help="source workers (default: half of reported logical CPUs)")
    parser.add_argument("--runs", type=int, default=CALIBRATION_RUNS,
                        help="detectable runs per v2 cell (default: registered 10,000)")
    parser.add_argument("--attempt-cap", type=int, default=CALIBRATION_ATTEMPT_CAP,
                        help="per-cell attempt cap for v2")
    parser.add_argument("--seed-start", type=int, default=V2_CALIBRATION_SEED_START,
                        help="first seed for v2 (timing dry-run uses 900,000+)")
    supplied_args = list(sys.argv[1:] if argv is None else argv)
    args = parser.parse_args(supplied_args)
    modes = sum((args.run, args.run_v2, args.dry_run_v2))
    if modes != 1:
        parser.error("pass exactly one of --run, --run-v2, or --dry-run-v2")
    registered_overrides = ("--runs", "--attempt-cap", "--seed-start")
    if args.run_v2 and any(
        token == option or token.startswith(option + "=")
        for token in supplied_args for option in registered_overrides
    ):
        parser.error("--run-v2 uses registered runs, cap, and seed ranges; overrides are not allowed")
    if (args.dry_run_v2
            and (args.seed_start < V2_DRY_RUN_SEED_START
                 or args.seed_start + args.attempt_cap > V2_CALIBRATION_SEED_START)):
        parser.error("v2 timing dry-run seeds must stay in [900000, 1000000)")
    if args.run:
        run_registered_calibration(args.output_dir, workers=args.workers)
    elif args.run_v2:
        run_v2_calibration(
            args.v2_output_dir, workers=args.workers,
            detectable_target=args.runs, attempt_cap=args.attempt_cap,
            seed_start=args.seed_start,
        )
    else:
        run_v2_calibration(
            None, workers=args.workers, detectable_target=args.runs,
            attempt_cap=args.attempt_cap, seed_start=args.seed_start,
        )


if __name__ == "__main__":
    main()
