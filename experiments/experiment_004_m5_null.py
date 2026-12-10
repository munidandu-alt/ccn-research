"""Monte Carlo null for M5's observation-conditioned law acceptance rule.

This research script is intentionally separate from the primitive modules. It
samples random non-associative operation tables, applies the real M1.2 pair
splits/noise generator, and reports acceptance uncertainty. It is not run by
unit tests or imported by CCN cells.
"""
from __future__ import annotations

import argparse
import csv
import math
import random
from pathlib import Path

from ccn.primitives.law import ACCEPTED, update_law_record
from experiments.worlds_m12 import REGIMES, observations, split

SEEDS = tuple(range(10))
NOISE_REGIMES = (32, 56, 64)


def is_associative(table: dict[tuple[int, int], int], domain_size: int = 8) -> bool:
    return all(
        table[(table[(a, b)], c)] == table[(a, table[(b, c)])]
        for a in range(domain_size)
        for b in range(domain_size)
        for c in range(domain_size)
    )


def sample_nonassociative_table(rng: random.Random, domain_size: int = 8) -> dict[tuple[int, int], int]:
    while True:
        table = {
            (a, b): rng.randrange(domain_size)
            for a in range(domain_size)
            for b in range(domain_size)
        }
        if not is_associative(table, domain_size):
            return table


def support_rows(observations_for_pairs) -> tuple[tuple[int, int, int, int], ...]:
    counts: dict[tuple[int, int, int], int] = {}
    for left, right, value in observations_for_pairs:
        key = (left, right, value)
        counts[key] = counts.get(key, 0) + 1
    return tuple((*key, count) for key, count in sorted(counts.items()))


def wilson_interval(successes: int, trials: int, z: float = 1.959963984540054) -> tuple[float, float]:
    if trials < 1 or not 0 <= successes <= trials:
        raise ValueError("Wilson interval needs 0 <= successes <= trials and trials > 0")
    p = successes / trials
    z2 = z * z
    denominator = 1 + z2 / trials
    center = (p + z2 / (2 * trials)) / denominator
    half = (z * math.sqrt(p * (1 - p) / trials + z2 / (4 * trials * trials))) / denominator
    return max(0.0, center - half), min(1.0, center + half)


def cluster_bootstrap_interval(
    table_outcomes: tuple[tuple[bool, ...], ...], *, resamples: int = 10_000,
    seed: int = 20_261_210,
) -> tuple[float, float]:
    """Resample tables, keeping each table's ten split-seed outcomes together."""
    if not table_outcomes or resamples < 1:
        raise ValueError("table_outcomes and positive resamples are required")
    rng = random.Random(seed)
    table_count = len(table_outcomes)
    seed_count = len(table_outcomes[0])
    estimates = []
    for _ in range(resamples):
        accepted = sum(
            sum(table_outcomes[rng.randrange(table_count)])
            for _ in range(table_count)
        )
        estimates.append(accepted / (table_count * seed_count))
    estimates.sort()
    low = estimates[max(0, int(0.025 * resamples))]
    high = estimates[min(resamples - 1, int(0.975 * resamples))]
    return low, high


def run_null(samples: int, seed: int, bootstrap_resamples: int):
    if samples < 2_000:
        raise ValueError("The preregistered null requires at least 2,000 tables per regime")
    table_rng = random.Random(seed)
    conditions = {
        (regime, noise): [[False for _ in SEEDS] for _ in range(samples)]
        for regime in REGIMES
        for noise in ((0.0, 0.2) if regime in NOISE_REGIMES else (0.0,))
    }
    for table_index in range(samples):
        table = sample_nonassociative_table(table_rng)
        for regime in REGIMES:
            for seed_index, split_seed in enumerate(SEEDS):
                train_rows, _ = split(table, split_seed, regime)
                for noise in ((0.0, 0.2) if regime in NOISE_REGIMES else (0.0,)):
                    noisy_rows = observations(train_rows, split_seed, noise=noise)
                    supports = support_rows(noisy_rows)
                    record = update_law_record(
                        None, supports, mode="clean" if noise == 0.0 else "noisy",
                        domain_size=8,
                    )
                    conditions[(regime, noise)][table_index][seed_index] = (
                        record.status == ACCEPTED
                    )
    return conditions, samples, bootstrap_resamples


def rows_for_report(conditions, samples: int, bootstrap_resamples: int, seed: int):
    output = []
    for (regime, noise), table_outcomes in sorted(conditions.items()):
        for seed_index, split_seed in enumerate(SEEDS):
            successes = sum(row[seed_index] for row in table_outcomes)
            low, high = wilson_interval(successes, samples)
            output.append({
                "regime": regime, "noise": noise, "split_seed": split_seed,
                "accepted": successes, "trials": samples,
                "rate": successes / samples, "ci95_low": low, "ci95_high": high,
                "interval": "wilson",
            })
        low, high = cluster_bootstrap_interval(
            tuple(tuple(row) for row in table_outcomes),
            resamples=bootstrap_resamples, seed=seed + regime + int(noise * 100),
        )
        successes = sum(sum(row) for row in table_outcomes)
        total = samples * len(SEEDS)
        output.append({
            "regime": regime, "noise": noise, "split_seed": "pooled",
            "accepted": successes, "trials": total,
            "rate": successes / total, "ci95_low": low, "ci95_high": high,
            "interval": "table_cluster_bootstrap",
        })
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=2_000,
                        help="non-associative tables per regime (minimum 2000)")
    parser.add_argument("--seed", type=int, default=20_261_210)
    parser.add_argument("--bootstrap-resamples", type=int, default=10_000)
    parser.add_argument("--output", type=Path, default=Path("results/m5_null.csv"))
    args = parser.parse_args()
    if args.samples < 2_000:
        parser.error("--samples must be at least 2000 per regime")
    conditions, samples, bootstrap_resamples = run_null(
        args.samples, args.seed, args.bootstrap_resamples,
    )
    rows = rows_for_report(conditions, samples, bootstrap_resamples, args.seed)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=(
            "regime", "noise", "split_seed", "accepted", "trials", "rate",
            "ci95_low", "ci95_high", "interval",
        ))
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} null estimates to {args.output}")


if __name__ == "__main__":
    main()
