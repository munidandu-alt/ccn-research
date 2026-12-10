"""Registered M6 structured-null calibration (explicit ``--run`` only)."""
from __future__ import annotations

import argparse
import csv
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true",
                        help="run all conditions until each has 10,000 detectable trials")
    parser.add_argument("--output-dir", default="results/m6_calibration")
    parser.add_argument("--workers", type=int, default=None,
                        help="source workers (default: half of reported logical CPUs)")
    args = parser.parse_args()
    if not args.run:
        parser.error("pass --run to execute the registered 10,000-seed calibration")
    run_registered_calibration(args.output_dir, workers=args.workers)


if __name__ == "__main__":
    main()
