"""Registered Step 2 Flat-N-seq training smoke; no holdout is opened."""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

from experiments.m7_constants import (
    RESULTS_ROOT,
    SMOKE_PURPOSE,
    SMOKE_SAMPLE_SIZE,
    SMOKE_SEED,
)
from experiments.m7_data import DatasetLoader, sample_training_blocks
from experiments.m7_encoder import encode_sample
from experiments.m7_flat import FlatNSeq


def run_smoke(output_path: Path | None = None) -> dict[str, int | str]:
    loader = DatasetLoader()
    training = loader.load_normal_blocks("train")
    sample = sample_training_blocks(training, SMOKE_SAMPLE_SIZE, SMOKE_SEED, SMOKE_PURPOSE)
    encoded = encode_sample(sample)
    result = FlatNSeq().mine(encoded)
    accepted = sum(record.status == "ACCEPTED" for record in result.records)
    if accepted != 0:
        raise AssertionError(f"M7 n=1,000 smoke unexpectedly accepted {accepted} candidates")

    destination = output_path or RESULTS_ROOT / "smoke" / "flat_n_seq_train_n1000_seed30900000.csv"
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow((
            "candidate_id", "family", "status", "n_L", "v_L",
            "tail_probability", "log_tail_probability", "short_circuited",
            "logical_operations", "index_lookups", "check_evaluations",
            "bound_computations", "proof_evaluations",
        ))
        for record in result.records:
            writer.writerow((
                record.candidate.candidate_id,
                record.candidate.family,
                record.status,
                record.n_L,
                record.v_L,
                "" if record.tail_probability is None else f"{record.tail_probability:.17g}",
                "" if record.log_tail_probability is None else f"{record.log_tail_probability:.17g}",
                int(record.short_circuited),
                result.logical_operations,
                result.index_lookups,
                result.check_evaluations,
                result.bound_computations,
                result.proof_evaluations,
            ))
    statuses: dict[str, int] = {}
    for record in result.records:
        statuses[record.status] = statuses.get(record.status, 0) + 1
    return {
        "path": str(destination),
        "sample_n": len(sample),
        "seed": SMOKE_SEED,
        "candidate_count": len(result.records),
        "accepted": accepted,
        "logical_operations": result.logical_operations,
        "rejected": statuses.get("REJECTED", 0),
        "pending": statuses.get("PENDING", 0),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    print(run_smoke(args.output))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
