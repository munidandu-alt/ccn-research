"""M7 Step 6 smoke and preregistered 14-instance z3-check sample.

The holdout is never loaded. The z3 sample selection and limits are frozen in
docs/M7_PLAN.md Amendment A6.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import os
import random
import subprocess
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

from experiments.m7_calibration import (
    _eligibility_by_family,
    _population_for_run,
    load_committed_condition_table,
)
from experiments.m7_comparators import z3_check
from experiments.m7_constants import (
    CANDIDATE_COUNT,
    EVENT_IDS,
    RESULTS_ROOT,
    derive_seed,
)
from experiments.m7_data import DatasetLoader, sample_training_blocks
from experiments.m7_encoder import BlockObs, EncodedBlock, encode_sample
from experiments.m7_fast_flat import FastFlat
from experiments.m7_flat import FlatNSeq
from experiments.m7_grammar import generate_candidates
from experiments.m7_numpy_flat import NumpyFlat

SELECTION_SEED = 30_400_000
STEP7_Z3_TIMEOUT_MS = 1_000
Z3_CPU_CAP_SECONDS = 24 * 60 * 60
PRIMARY_SEEDS = tuple(range(30_000_000, 30_000_005))
SAMPLE_SIZES = (4_000, 16_000, 64_000)
OUTPUT_DIR = RESULTS_ROOT / "step6"


def _cpu_snapshot() -> tuple[float, float]:
    t = os.times()
    return time.process_time(), t.children_user + t.children_system


def _cpu_total(snapshot: tuple[float, float]) -> float:
    return snapshot[0] + max(0.0, snapshot[1])


def _rank(frame: str, regime: int, condition_id: str, seed: int) -> str:
    payload = (
        f"m7|z3_step7_sample|{SELECTION_SEED}|{frame}|{regime}|"
        f"{condition_id}|{seed}"
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def select_z3_instances() -> tuple[dict, ...]:
    """Apply Amendment A6's exact SHA-256 ranking rule."""
    selected = []
    for n in SAMPLE_SIZES:
        candidates = [
            {"frame": "primary", "regime": n, "condition_id": "primary", "seed": seed}
            for seed in PRIMARY_SEEDS
        ]
        selected.extend(sorted(
            candidates,
            key=lambda row: _rank("primary", n, "primary", row["seed"]),
        )[:4])

    conditions = load_committed_condition_table()
    for n in (16_000, 64_000):
        slots = []
        for condition in conditions:
            if condition.sample_size != n:
                continue
            for seed in range(condition.registered_seed_start,
                              condition.registered_seed_start + 50):
                slots.append({
                    "frame": "identity",
                    "regime": n,
                    "condition_id": condition.condition_id,
                    "seed": seed,
                })
        if len(slots) != 900:
            raise AssertionError(f"A6 expected 900 identity slots at n={n}, got {len(slots)}")
        selected.append(min(
            slots,
            key=lambda row: _rank("identity", n, row["condition_id"], row["seed"]),
        ))

    return tuple(sorted(
        selected,
        key=lambda row: (
            SAMPLE_SIZES.index(row["regime"]), row["frame"],
            row["condition_id"], row["seed"],
        ),
    ))


def _encode_arrays(counts, first) -> tuple[EncodedBlock, ...]:
    encoded = []
    for ref in range(counts.shape[0]):
        row = tuple(int(value) for value in counts[ref])
        present = [i for i, value in enumerate(row) if value > 0]
        ordered = sorted(present, key=lambda i: (float(first[ref, i]), i))
        rank = {event: pos for pos, event in enumerate(ordered)}
        observations = tuple(
            BlockObs(ref, EVENT_IDS[i], row[i], rank[i]) for i in present
        )
        encoded.append(EncodedBlock(
            ref, observations, row, tuple(rank.get(i) for i in range(len(EVENT_IDS)))
        ))
    return tuple(encoded)


def _make_identity_sample(selection: dict, calibration, candidates, fast):
    encoded_calibration = encode_sample(calibration)
    base_counts, base_first = NumpyFlat.arrays_from_encoded(encoded_calibration)
    base_labels = fast.label_population(base_counts, base_first)
    eligible = _eligibility_by_family(base_labels, candidates)
    condition = next(
        c for c in load_committed_condition_table()
        if c.condition_id == selection["condition_id"]
    )
    rng = np.random.default_rng(
        derive_seed("null_and_decoy_runs", int(selection["seed"]))
    )
    counts, first, _target, status, _labels = _population_for_run(
        condition, rng, calibration, base_counts, base_first, base_labels,
        candidates, eligible, fast,
    )
    if status != "OK":
        raise RuntimeError(f"Selected identity instance has status {status}")
    indices = rng.choice(len(calibration), size=condition.sample_size, replace=False)
    return _encode_arrays(counts[indices], first[indices])


def _wilson(successes: int, trials: int, z: float = 1.959963984540054):
    if trials <= 0:
        return None, None
    p = successes / trials
    den = 1 + z * z / trials
    center = (p + z * z / (2 * trials)) / den
    radius = z * math.sqrt(p * (1 - p) / trials + z * z / (4 * trials * trials)) / den
    return max(0.0, center - radius), min(1.0, center + radius)


def _cluster_bootstrap(rows, field: str, seed: int, reps: int = 10_000):
    """Percentile interval, resampling whole instances within frame × size."""
    groups = defaultdict(list)
    for row in rows:
        value = row.get(field)
        if value is not None:
            groups[(row["frame"], int(row["regime"]))].append(float(value))
    if not groups:
        return None, None
    rng = np.random.default_rng(seed)
    keys = sorted(groups)
    samples = np.empty(reps, dtype=float)
    for b in range(reps):
        values = []
        for key in keys:
            group = np.asarray(groups[key], dtype=float)
            values.extend(rng.choice(group, size=len(group), replace=True).tolist())
        samples[b] = float(np.mean(values))
    return tuple(float(x) for x in np.quantile(samples, (0.025, 0.975)))


def _write_gzip_csv(path: Path, rows: list[dict], columns: tuple[str, ...]):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, compresslevel=9, mtime=0) as gz:
            import io
            text = io.TextIOWrapper(gz, encoding="utf-8", newline="")
            writer = csv.DictWriter(text, fieldnames=columns, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
            text.flush()
            text.detach()


def run_z3_sample(
    output_dir: Path = OUTPUT_DIR, *, prior_z3_cpu_seconds: float = 0.0
) -> dict:
    if os.environ.get("M7_OPEN_HOLDOUT") is not None:
        raise RuntimeError("M7_OPEN_HOLDOUT must remain unset")
    if prior_z3_cpu_seconds < 0 or prior_z3_cpu_seconds >= Z3_CPU_CAP_SECONDS:
        raise ValueError("prior Z3 CPU time must be within the remaining 24-hour cap")
    selected = select_z3_instances()
    if len(selected) != 14:
        raise AssertionError(f"A6 sample must contain 14 instances, got {len(selected)}")
    candidates = generate_candidates()
    if len(candidates) != CANDIDATE_COUNT:
        raise AssertionError("Candidate grammar differs from the locked 2,523 candidates")

    loader = DatasetLoader()
    train = loader.load_normal_blocks("train")
    calibration = loader.load_normal_blocks("calibration")
    fast = FastFlat(candidates)
    source_commit = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], text=True
    ).strip()
    cpu_start = _cpu_snapshot()
    wall_start = time.perf_counter()
    start_utc = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    per_instance = []
    candidate_rows = []
    progress_path = output_dir / "z3_sample_progress.jsonl"
    output_dir.mkdir(parents=True, exist_ok=True)
    cap_reached = False

    with progress_path.open("w", encoding="utf-8", newline="\n") as progress:
        z3_cpu_seconds_spent = prior_z3_cpu_seconds
        for ordinal, selection in enumerate(selected):
            instance_cpu_start = _cpu_snapshot()
            instance_wall_start = time.perf_counter()
            if selection["frame"] == "primary":
                raw = sample_training_blocks(
                    train, int(selection["regime"]), int(selection["seed"]),
                    "training_subsample_replicates",
                )
                sample = encode_sample(raw)
            else:
                sample = _make_identity_sample(
                    selection, calibration, candidates, fast
                )

            flat_start_cpu = _cpu_snapshot()
            flat_start_wall = time.perf_counter()
            flat = FlatNSeq().mine(sample)
            flat_wall = time.perf_counter() - flat_start_wall
            flat_cpu_end = _cpu_snapshot()
            flat_process_cpu = flat_cpu_end[0] - flat_start_cpu[0]
            flat_child_cpu = max(0.0, flat_cpu_end[1] - flat_start_cpu[1])

            z3_start_cpu = _cpu_snapshot()
            z3_start_wall = time.perf_counter()
            def within_cap():
                now = _cpu_snapshot()
                process_used = now[0] - z3_start_cpu[0]
                child_used = max(0.0, now[1] - z3_start_cpu[1])
                used = z3_cpu_seconds_spent + process_used + child_used
                return used < Z3_CPU_CAP_SECONDS
            z3 = z3_check(
                sample, timeout_ms=STEP7_Z3_TIMEOUT_MS,
                continue_check=within_cap,
            )
            z3_wall = time.perf_counter() - z3_start_wall
            z3_cpu_end = _cpu_snapshot()
            z3_process_cpu = z3_cpu_end[0] - z3_start_cpu[0]
            z3_child_cpu = max(0.0, z3_cpu_end[1] - z3_start_cpu[1])
            z3_cpu_seconds_spent += z3_process_cpu + z3_child_cpu
            instance_cpu_end = _cpu_snapshot()
            instance_wall = time.perf_counter() - instance_wall_start
            instance_process_cpu = instance_cpu_end[0] - instance_cpu_start[0]
            instance_child_cpu = max(0.0, instance_cpu_end[1] - instance_cpu_start[1])

            flat_by_id = {
                row.candidate.candidate_id: (row.status, row.n_L, row.v_L)
                for row in flat.records
            }
            z3_by_id = {
                row.candidate_id: (row.status, row.n_L, row.v_L)
                for row in z3.rows
            }
            z3_details = {row.candidate_id: row for row in z3.rows}
            resolved = [
                candidate.candidate_id
                for candidate_index, candidate in enumerate(candidates)
                if candidate_index < z3.attempted
                and not z3_details[candidate.candidate_id].timed_out
            ]
            matches = sum(flat_by_id[cid] == z3_by_id[cid] for cid in resolved)
            mismatches = len(resolved) - matches
            instance_id = (
                f"{ordinal:02d}-{selection['frame']}-n{selection['regime']}-"
                f"{selection['condition_id']}-s{selection['seed']}"
            )
            row = {
                **selection,
                "instance_id": instance_id,
                "candidate_count": CANDIDATE_COUNT,
                "attempted_candidates": z3.attempted,
                "resolved_candidates": len(resolved),
                "timeouts": z3.timeouts,
                "unattempted_candidates": CANDIDATE_COUNT - z3.attempted,
                "matches": matches,
                "mismatches": mismatches,
                "coverage": len(resolved) / CANDIDATE_COUNT,
                "conditional_accuracy": matches / len(resolved) if resolved else None,
                "instance_exact_match": int(
                    mismatches == 0 and z3.timeouts == 0
                    and z3.attempted == CANDIDATE_COUNT and not z3.interrupted
                ),
                "z3_interrupted": int(z3.interrupted),
                "flat_wall_seconds": flat_wall,
                "flat_process_cpu_seconds": flat_process_cpu,
                "flat_child_cpu_seconds": flat_child_cpu,
                "z3_wall_seconds": z3_wall,
                "z3_process_cpu_seconds": z3_process_cpu,
                "z3_child_cpu_seconds": z3_child_cpu,
                "z3_total_cpu_seconds": z3_process_cpu + z3_child_cpu,
                "instance_wall_seconds": instance_wall,
                "instance_process_cpu_seconds": instance_process_cpu,
                "instance_child_cpu_seconds": instance_child_cpu,
                "instance_total_cpu_seconds": instance_process_cpu + instance_child_cpu,
                "flat_total_cpu_seconds": flat_process_cpu + flat_child_cpu,
                "z3_python_workers": 1,
                "z3_timeout_ms": STEP7_Z3_TIMEOUT_MS,
            }
            per_instance.append(row)
            for candidate_index, candidate in enumerate(candidates):
                z3_row = z3_by_id[candidate.candidate_id]
                flat_row = flat_by_id[candidate.candidate_id]
                attempted = candidate_index < z3.attempted
                timed_out = z3_details[candidate.candidate_id].timed_out
                candidate_rows.append({
                    "instance_id": instance_id,
                    "frame": selection["frame"],
                    "regime": selection["regime"],
                    "condition_id": selection["condition_id"],
                    "seed": selection["seed"],
                    "candidate_id": candidate.candidate_id,
                    "attempted": int(attempted),
                    "timeout": int(timed_out),
                    "flat_status": flat_row[0],
                    "flat_n_L": flat_row[1],
                    "flat_v_L": flat_row[2],
                    "z3_status": z3_row[0],
                    "z3_n_L": z3_row[1],
                    "z3_v_L": z3_row[2],
                    "exact_match": int(attempted and not timed_out and flat_row == z3_row),
                })

            progress.write(json.dumps(row, sort_keys=True) + "\n")
            progress.flush()
            used_cpu = z3_cpu_seconds_spent
            print(
                f"Z3 sample {ordinal + 1}/14 {instance_id}: "
                f"attempted={z3.attempted} timeouts={z3.timeouts} "
                f"coverage={row['coverage']:.6f} wall={z3_wall:.1f}s "
                f"cpu_total={used_cpu / 60:.1f}min",
                flush=True,
            )
            if z3.interrupted or used_cpu >= Z3_CPU_CAP_SECONDS:
                cap_reached = True
                break

    plan_total = 14 * CANDIDATE_COUNT
    attempted_total = sum(row["attempted_candidates"] for row in per_instance)
    resolved_total = sum(row["resolved_candidates"] for row in per_instance)
    matches_total = sum(row["matches"] for row in per_instance)
    timeouts_total = sum(row["timeouts"] for row in per_instance)
    mismatch_total = sum(row["mismatches"] for row in per_instance)
    bootstrap_seed = int.from_bytes(
        hashlib.sha256(b"m7|z3_step7_sample|30400000|ci").digest()[:8], "big"
    )
    coverage_ci = _cluster_bootstrap(per_instance, "coverage", bootstrap_seed)
    acc_ci = _cluster_bootstrap(per_instance, "conditional_accuracy", bootstrap_seed + 1)
    candidate_acc_ci = _wilson(matches_total, resolved_total)
    instance_matches = sum(row["instance_exact_match"] for row in per_instance)
    instance_match_ci = _wilson(instance_matches, len(per_instance))
    cpu_end = _cpu_snapshot()
    meta = {
        "status": "CPU_CAP_STOP" if cap_reached else "COMPLETE",
        "source_commit": source_commit,
        "holdout_open": False,
        "holdout_environment_variable_set": False,
        "selection_seed": SELECTION_SEED,
        "selection_instance_count": len(selected),
        "completed_instances": len(per_instance),
        "candidate_count_per_instance": CANDIDATE_COUNT,
        "planned_candidate_checks": plan_total,
        "attempted_candidate_checks": attempted_total,
        "resolved_candidate_checks": resolved_total,
        "unattempted_candidate_checks": plan_total - attempted_total,
        "timeout_count": timeouts_total,
        "mismatch_count": mismatch_total,
        "coverage": resolved_total / plan_total,
        "conditional_accuracy": matches_total / resolved_total if resolved_total else None,
        "candidate_wilson_95_accuracy_ci": candidate_acc_ci,
        "instance_exact_match_rate": instance_matches / len(per_instance) if per_instance else None,
        "instance_wilson_95_ci": instance_match_ci,
        "cluster_bootstrap_95_coverage_ci": coverage_ci,
        "cluster_bootstrap_95_accuracy_ci": acc_ci,
        "cluster_bootstrap_note": (
            "Resamples whole instances within frame × regime. Identity frame has one "
            "instance per size, so its stratum-specific uncertainty is not estimable."
        ),
        "wall_seconds": time.perf_counter() - wall_start,
        "process_cpu_seconds": cpu_end[0] - cpu_start[0],
        "child_cpu_seconds": max(0.0, cpu_end[1] - cpu_start[1]),
        "total_cpu_seconds": _cpu_total(cpu_end) - _cpu_total(cpu_start),
        "cpu_cap_seconds": Z3_CPU_CAP_SECONDS,
        "prior_attempt_z3_cpu_seconds": prior_z3_cpu_seconds,
        "cumulative_z3_cpu_seconds": z3_cpu_seconds_spent,
        "z3_timeout_ms": STEP7_Z3_TIMEOUT_MS,
        "start_time_utc": start_utc,
        "end_time_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    instance_columns = tuple(per_instance[0]) if per_instance else ()
    _write_gzip_csv(output_dir / "z3_sample_instances.csv.gz", per_instance, instance_columns)
    candidate_columns = tuple(candidate_rows[0]) if candidate_rows else ()
    _write_gzip_csv(output_dir / "z3_sample_candidates.csv.gz", candidate_rows, candidate_columns)
    (output_dir / "z3_sample_meta.json").write_text(
        json.dumps(meta, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )
    return meta


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--z3-sample", action="store_true")
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    parser.add_argument("--prior-z3-cpu-seconds", type=float, default=0.0)
    args = parser.parse_args()
    if not args.z3_sample:
        parser.error("Select --z3-sample")
    meta = run_z3_sample(
        args.output_dir, prior_z3_cpu_seconds=args.prior_z3_cpu_seconds
    )
    print(json.dumps(meta, sort_keys=True, indent=2))
    return 2 if meta["status"] == "CPU_CAP_STOP" else 0


if __name__ == "__main__":
    raise SystemExit(main())
