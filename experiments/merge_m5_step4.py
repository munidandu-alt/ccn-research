"""Merge per-seed M5 Step 4 CSVs and recompute aggregate outputs."""
from __future__ import annotations

import argparse
import csv
from pathlib import Path

from experiments.experiment_005_m5 import write_csv


def _value(text):
    if text == "":
        return None
    lower = text.lower()
    if lower == "true":
        return True
    if lower == "false":
        return False
    try:
        if text.strip() and all(char not in text.lower() for char in (".", "e")):
            return int(text)
        return float(text)
    except ValueError:
        return text


def read_seed_rows(paths):
    rows = []
    for path in paths:
        with Path(path).open(newline="", encoding="utf-8") as handle:
            rows.extend({key: _value(value) for key, value in row.items()}
                        for row in csv.DictReader(handle))
    return rows


def merge_seed_files(paths, output):
    if not paths:
        raise ValueError("At least one per-seed CSV is required")
    return write_csv(Path(output), read_seed_rows(paths))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", nargs="+", required=True,
                        help="per-seed CSV files, in seed order")
    parser.add_argument("--output", default="results/m5_step4.csv")
    args = parser.parse_args()
    summary = merge_seed_files(args.inputs, args.output)
    output = Path(args.output)
    print(f"Merged {len(args.inputs)} seed files into {output}")
    print(f"Recomputed {summary}, {output.with_name(output.stem + '_mutation_paired.csv')}, "
          f"and {output.with_name(output.stem + '_mutation_paired_summary.csv')}")


if __name__ == "__main__":
    main()
