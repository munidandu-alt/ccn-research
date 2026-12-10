"""Registered M6 structured-null calibration (explicit ``--run`` only)."""
from __future__ import annotations

import argparse
import csv
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import statistics

from ccn.primitives.hypothesis import M6_CANDIDATES, independent_checks
from ccn.primitives.law import DEFAULT_EVIDENCE_POLICY, _resolved_facts
from ccn.primitives.m6_law import (
    M6_FAMILY_ALPHA, M6_MIN_CHECKS, M6_PER_LAW_ALPHA,
    CalibrationCell, FrozenKTable,
    clopper_pearson_upper, select_k_l_table,
)
from experiments.m6_structured_nulls import law_holds, structured_null_sources
from experiments.worlds_m12 import observations, split

CALIBRATION_SEED_START = 12_000
CALIBRATION_RUNS = 10_000
CALIBRATION_SEED_STOP = CALIBRATION_SEED_START + CALIBRATION_RUNS - 1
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


def _family_false_accepts(table, facts, thresholds: FrozenKTable) -> bool:
    """Whether any false law in the 21-candidate family passes its frozen k_L."""
    for candidate in M6_CANDIDATES:
        if law_holds(table, candidate):
            continue
        k_l = thresholds.get(candidate.law_id)
        if k_l is None:
            continue
        checks = candidate.enumerate_checks(facts, 8)
        if (len(independent_checks(checks)) >= max(M6_MIN_CHECKS, k_l)
                and not any(check.violates for check in checks)):
            return True
    return False


def run_registered_calibration(output_dir: str | Path) -> tuple[FrozenKTable, tuple[dict, ...]]:
    """Run the preregistered 10,000-seed structured-null calibration.

    This deliberately has no run-count or seed override: registered execution
    always uses seeds 12000..21999 and all clean/noisy conditions.
    """
    condition_specs = tuple(_conditions())
    all_cells: list[CalibrationCell] = []
    metrics: list[dict] = []
    for candidate in M6_CANDIDATES:
        for source in structured_null_sources(candidate):
            buffers = {
                (regime, noise, mode): {"independent": [], "violations": []}
                for regime, noise, mode in condition_specs
            }
            for seed in range(CALIBRATION_SEED_START, CALIBRATION_SEED_STOP + 1):
                generated = source.generate(candidate, seed)
                table = generated.as_mapping()
                if law_holds(table, candidate):
                    raise AssertionError("structured-null generator produced a true target law")
                for regime, noise, mode in condition_specs:
                    train, _held_out = split(table, seed, regime)
                    observed = observations(train, seed, repeats=REPEATS, noise=noise)
                    supports = _support_rows(observed)
                    facts = _resolved_facts(supports, mode, DEFAULT_EVIDENCE_POLICY)
                    checks = candidate.enumerate_checks(facts, 8)
                    independent = independent_checks(checks)
                    bucket = buffers[(regime, noise, mode)]
                    bucket["independent"].append(len(independent))
                    bucket["violations"].append(sum(check.violates for check in checks))

            for regime, noise, mode in condition_specs:
                condition_id = f"{source.source_id}|r{regime}|noise-{noise:.2f}|{mode}"
                bucket = buffers[(regime, noise, mode)]
                cell = CalibrationCell(
                    candidate.law_id, condition_id,
                    tuple(bucket["independent"]), tuple(bucket["violations"]),
                )
                all_cells.append(cell)
                metrics.append({
                    "law_id": candidate.law_id,
                    "source": source.source_id,
                    "regime": regime,
                    "noise": noise,
                    "mode": mode,
                    "runs": len(cell.independent_counts),
                    "independent_min": min(cell.independent_counts),
                    "independent_mean": _mean(cell.independent_counts),
                    "independent_max": max(cell.independent_counts),
                    "runs_with_violations": sum(v > 0 for v in cell.violations),
                })
        print(f"Collected structured-null outcomes for {candidate.law_id}")

    thresholds = select_k_l_table(all_cells, minimum_runs=CALIBRATION_RUNS)
    threshold_rows = []
    for row, cell in zip(metrics, all_cells):
        k_l = thresholds.get(cell.law_id)
        hits = (sum(count >= k_l and violations == 0 for count, violations in zip(
            cell.independent_counts, cell.violations,
        )) if k_l is not None else None)
        row["outcome_digest"] = sha256(json.dumps(
            (cell.independent_counts, cell.violations), separators=(",", ":"),
        ).encode("utf-8")).hexdigest()
        row.update({
            "k_l": k_l,
            "false_accepts_at_k_l": hits,
            "cp_upper_at_k_l": (
                clopper_pearson_upper(hits, len(cell.independent_counts))
                if hits is not None else None
            ),
            "threshold_digest": thresholds.digest,
            "calibration_digest": thresholds.calibration_digest,
        })
        maximum_count = max(cell.independent_counts)
        candidate_ks = {4}
        candidate_ks.update(
            count + 1 for count in cell.independent_counts
            if 4 <= count < maximum_count
        )
        for tested_k in sorted(candidate_ks):
            false_accepts = sum(
                count >= tested_k and violations == 0
                for count, violations in zip(cell.independent_counts, cell.violations)
            )
            upper = clopper_pearson_upper(
                false_accepts, len(cell.independent_counts),
            )
            threshold_rows.append({
                "law_id": cell.law_id,
                "condition_id": cell.condition_id,
                "k_tested": tested_k,
                "runs": len(cell.independent_counts),
                "false_accepts": false_accepts,
                "cp_upper_95": upper,
                "per_law_alpha": M6_PER_LAW_ALPHA,
                "passes": upper <= M6_PER_LAW_ALPHA,
            })

    # The direct per-run FWER criterion evaluates the whole 21-law family on
    # every structured-null table after the per-law thresholds are frozen.
    familywise_rows = []
    for target_candidate in M6_CANDIDATES:
        for source in structured_null_sources(target_candidate):
            for regime, noise, mode in condition_specs:
                false_accepts = 0
                for seed in range(CALIBRATION_SEED_START, CALIBRATION_SEED_STOP + 1):
                    generated = source.generate(target_candidate, seed)
                    table = generated.as_mapping()
                    train, _held_out = split(table, seed, regime)
                    observed = observations(train, seed, repeats=REPEATS, noise=noise)
                    facts = _resolved_facts(
                        _support_rows(observed), mode, DEFAULT_EVIDENCE_POLICY,
                    )
                    false_accepts += _family_false_accepts(table, facts, thresholds)
                upper = clopper_pearson_upper(false_accepts, CALIBRATION_RUNS)
                familywise_rows.append({
                    "target_law_id": target_candidate.law_id,
                    "source": source.source_id,
                    "regime": regime,
                    "noise": noise,
                    "mode": mode,
                    "runs": CALIBRATION_RUNS,
                    "family_false_accepts": false_accepts,
                    "family_cp_upper_95": upper,
                    "family_alpha": M6_FAMILY_ALPHA,
                    "passes": upper <= M6_FAMILY_ALPHA,
                })
            print(f"Checked full-family FWER on {target_candidate.law_id}/{source.source_id}")

    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    if metrics:
        with (output_path / "m6_structured_calibration.csv").open(
            "w", newline="", encoding="utf-8",
        ) as stream:
            writer = csv.DictWriter(stream, fieldnames=tuple(metrics[0]))
            writer.writeheader()
            writer.writerows(metrics)
    if threshold_rows:
        with (output_path / "m6_calibration_thresholds.csv").open(
            "w", newline="", encoding="utf-8",
        ) as stream:
            writer = csv.DictWriter(stream, fieldnames=tuple(threshold_rows[0]))
            writer.writeheader()
            writer.writerows(threshold_rows)
    if familywise_rows:
        with (output_path / "m6_structured_fwer.csv").open(
            "w", newline="", encoding="utf-8",
        ) as stream:
            writer = csv.DictWriter(stream, fieldnames=tuple(familywise_rows[0]))
            writer.writeheader()
            writer.writerows(familywise_rows)
    with (output_path / "m6_k_l.csv").open(
        "w", newline="", encoding="utf-8",
    ) as stream:
        writer = csv.writer(stream)
        writer.writerow(("law_id", "k_l", "calibration_digest", "threshold_digest"))
        for law_id, k_l in thresholds.entries:
            writer.writerow((law_id, "" if k_l is None else k_l,
                             thresholds.calibration_digest, thresholds.digest))
    return thresholds, tuple(metrics)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true",
                        help="run all registered structured-null conditions (10,000 seeds each)")
    parser.add_argument("--output-dir", default="results/m6_calibration")
    args = parser.parse_args()
    if not args.run:
        parser.error("pass --run to execute the registered 10,000-seed calibration")
    run_registered_calibration(args.output_dir)


if __name__ == "__main__":
    main()
