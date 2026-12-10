"""Measure frozen M6 law-check availability on true M1.2 algebraic worlds.

This is an offline evaluation script, not a CCN cell or discovery benchmark.
Full tables are used only to identify which candidate laws are true for scoring;
law checks themselves receive only repeated training observations.
"""
from collections import defaultdict
import argparse
import csv
from pathlib import Path

from ccn.primitives.hypothesis import M6_CANDIDATES, independent_checks
from ccn.primitives.law import DEFAULT_EVIDENCE_POLICY, _resolved_facts
from ccn.primitives.m6_law import FrozenKTable
from experiments.experiment_006_m6_calibration import _support_rows
from experiments.m6_structured_nulls import law_holds
from experiments.worlds_m12 import observations, split, world


WORLDS = ("D4", "C8", "Q8", "Z2^3", "S")
REGIMES = (16, 24, 32, 48, 56, 64)
NOISY_REGIMES = (32, 56, 64)
SEED_START = 5_000_000
SEED_COUNT = 1_000
REPEATS = 16
DOMAIN_SIZE = 8
DEFAULT_K_L_PATH = Path("results/m6_calibration_v2/m6_k_l_v2.csv")
DEFAULT_OUTPUT_PATH = Path("results/m6_true_law_availability.csv")


def conditions():
    """Yield the registered clean and noisy availability conditions."""
    for regime in REGIMES:
        yield regime, 0.0, "clean"
    for regime in NOISY_REGIMES:
        yield regime, 0.20, "noisy"


def load_frozen_k_table(path: str | Path = DEFAULT_K_L_PATH) -> FrozenKTable:
    """Load and validate the exact 21-law threshold table from the v2 CSV."""
    with Path(path).open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    expected_ids = tuple(candidate.law_id for candidate in M6_CANDIDATES)
    if tuple(row.get("law_id") for row in rows) != expected_ids:
        raise ValueError("frozen k_L CSV must contain all 21 law IDs in canonical order")
    calibration_digests = {row.get("calibration_digest") for row in rows}
    threshold_digests = {row.get("threshold_digest") for row in rows}
    if len(calibration_digests) != 1 or len(threshold_digests) != 1:
        raise ValueError("frozen k_L CSV has inconsistent digests")
    try:
        values = {row["law_id"]: int(row["k_l"]) for row in rows}
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("frozen k_L CSV contains a missing threshold") from exc
    table = FrozenKTable.from_mapping(values, next(iter(calibration_digests)))
    if table.digest != next(iter(threshold_digests)):
        raise ValueError("frozen k_L table digest does not match the archived CSV")
    return table


def evaluate_law_checks(candidate, facts, k_l: int) -> tuple[int, int, int, bool]:
    """Return total checks, independent checks, violations, and acceptance."""
    checks = candidate.enumerate_checks(facts, DOMAIN_SIZE)
    independent = independent_checks(checks)
    violations = sum(check.violates for check in checks)
    accepted = len(independent) >= k_l and violations == 0
    return len(checks), len(independent), violations, accepted


def _collect_rows(
    thresholds: FrozenKTable, *, seed_start: int, seed_count: int,
    world_names=WORLDS, condition_rows=None,
) -> list[dict]:
    if (not isinstance(seed_start, int) or isinstance(seed_start, bool)
            or seed_start < SEED_START
            or not isinstance(seed_count, int) or isinstance(seed_count, bool)
            or seed_count < 1 or seed_start + seed_count > SEED_START + SEED_COUNT):
        raise ValueError("availability seeds must stay within 5,000,000–5,000,999")
    world_names = tuple(world_names)
    if not world_names or any(name not in WORLDS for name in world_names):
        raise ValueError("availability worlds must be drawn from the registered five worlds")
    condition_rows = tuple(conditions() if condition_rows is None else condition_rows)
    expected_conditions = set(conditions())
    if not condition_rows or any(tuple(row) not in expected_conditions for row in condition_rows):
        raise ValueError("availability condition is outside the registered matrix")

    totals = defaultdict(lambda: {"cases": 0, "accepted": 0,
                                  "independent_sum": 0, "checks_sum": 0,
                                  "violating_cases": 0})
    for world_name in world_names:
        for seed in range(seed_start, seed_start + seed_count):
            table = world(world_name, seed)
            true_candidates = tuple(
                candidate for candidate in M6_CANDIDATES
                if law_holds(table, candidate)
            )
            for regime, noise, mode in condition_rows:
                train, _held_out = split(table, seed, regime)
                sampled = observations(train, seed, repeats=REPEATS, noise=noise)
                fact_supports = _support_rows(sampled)
                facts = _resolved_facts(
                    fact_supports, mode, DEFAULT_EVIDENCE_POLICY,
                )
                for candidate in true_candidates:
                    total_checks, independent_count, violations, accepted = evaluate_law_checks(
                        candidate, facts, thresholds.get(candidate.law_id),
                    )
                    key = (world_name, candidate.law_id, regime, noise, mode)
                    row = totals[key]
                    row["cases"] += 1
                    row["accepted"] += int(accepted)
                    row["independent_sum"] += independent_count
                    row["checks_sum"] += total_checks
                    row["violating_cases"] += int(violations > 0)

    output = []
    for (world_name, law_id, regime, noise, mode), result in sorted(
        totals.items(), key=lambda item: (
            WORLDS.index(item[0][0]), item[0][1], item[0][2], item[0][3],
        ),
    ):
        cases = result["cases"]
        output.append({
            "world": world_name,
            "law_id": law_id,
            "regime": regime,
            "noise": f"{noise:.2f}",
            "mode": mode,
            "cases": cases,
            "accepted_cases": result["accepted"],
            "acceptance_fraction": result["accepted"] / cases,
            "mean_independent_checks": result["independent_sum"] / cases,
            "mean_total_checks": result["checks_sum"] / cases,
            "cases_with_violations": result["violating_cases"],
            "k_l": thresholds.get(law_id),
            "seed_start": seed_start,
            "seed_end": seed_start + seed_count - 1,
            "seed_count": seed_count,
            "repeats": REPEATS,
            "calibration_digest": thresholds.calibration_digest,
            "threshold_digest": thresholds.digest,
        })
    return output


def run_registered_availability(
    output_path: str | Path = DEFAULT_OUTPUT_PATH,
    k_l_path: str | Path = DEFAULT_K_L_PATH,
) -> list[dict]:
    thresholds = load_frozen_k_table(k_l_path)
    rows = _collect_rows(
        thresholds, seed_start=SEED_START, seed_count=SEED_COUNT,
        world_names=WORLDS, condition_rows=tuple(conditions()),
    )
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        raise RuntimeError("availability run produced no true-law rows")
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return rows


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT_PATH))
    parser.add_argument("--k-l", default=str(DEFAULT_K_L_PATH))
    args = parser.parse_args(argv)
    rows = run_registered_availability(args.output, args.k_l)
    print(f"Wrote {len(rows)} true-law availability rows to {args.output}")


if __name__ == "__main__":
    main()
