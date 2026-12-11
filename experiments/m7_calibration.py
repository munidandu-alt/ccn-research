"""M7 Step 3a null/decoy dry-run harness. Registered calibration is opt-in only."""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any

# Keep each spawned worker's BLAS single-threaded; the outer process pool owns parallelism.
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["OMP_NUM_THREADS"] = "1"

import numpy as np

from experiments.m7_acceptance import log_binomial_cdf
from experiments.m7_conditions import Condition, build_conditions, write_condition_table
from experiments.m7_constants import (
    CALIBRATION_NORMAL_BLOCKS,
    CONDITION_FAMILIES,
    DRY_RUNS_PER_CONDITION,
    DRY_RUN_SEED_START,
    EQUIVALENCE_DECOY_RHO,
    EQUIVALENCE_RUNS_PER_TYPE,
    EQUIVALENCE_SAMPLE_SIZE,
    EQUIVALENCE_SEED_START,
    EPSILON,
    FWER_CONFIDENCE,
    FWER_LIMIT,
    MIN_DECOY_TARGET_INFORMATIVE,
    RESULTS_ROOT,
    RUNS_PER_CONDITION,
    SMOKE_PURPOSE,
    EVENT_IDS,
    derive_seed,
)
from experiments.m7_data import DatasetLoader, SourceBlock
from experiments.m7_encoder import EncodedBlock, encode_sample
from experiments.m7_evaluator import evaluate_population_arrays
from experiments.m7_flat import FlatNSeq
from experiments.m7_fast_flat import FastFlat
from experiments.m7_generators import (
    count_permutation_null,
    decoy_changed_features,
    edit_block_for_violation,
    order_null,
)
from experiments.m7_grammar import Candidate, generate_candidates
from experiments.m7_numpy_flat import NumpyFlat


CONDITION_TABLE_PATH = RESULTS_ROOT / "step3a_conditions.csv"
OUTPUT_ROOT = RESULTS_ROOT / "step3a_fast"
REFERENCE_DRY_RUN = RESULTS_ROOT / "step3a" / "dry_run_per_run.csv"
PER_RUN_FIELDS = (
    "condition_ordinal", "condition_id", "kind", "family", "rho", "sample_size",
    "seed", "run_status", "target_candidate", "target_accepted", "accepted_count",
    "accepted_ids", "false_accepted_count", "false_accepted_ids", "marginal_accepted_ids",
    "non_marginal_accepted_ids", "logical_operations", "index_lookups",
    "check_evaluations", "bound_computations", "proof_evaluations", "elapsed_seconds",
)


def default_worker_count() -> int:
    return min(8, max(1, (os.cpu_count() or 2) - 1))


def load_committed_condition_table(path: Path = CONDITION_TABLE_PATH) -> tuple[Condition, ...]:
    expected = build_conditions()
    if not path.is_file():
        raise FileNotFoundError(f"Commit the condition table before running: {path}")
    with path.open("r", encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if len(rows) != len(expected):
        raise ValueError(f"Condition table has {len(rows)} rows; expected {len(expected)}")
    for row, condition in zip(rows, expected, strict=True):
        observed = (
            int(row["ordinal"]), row["condition_id"], row["kind"], row["family"],
            row["rho"], int(row["sample_size"]), int(row["registered_seed_start"]),
            int(row["registered_seed_end"]), int(row["dry_seed_start"]), int(row["dry_seed_end"]),
        )
        registered = (
            condition.ordinal, condition.condition_id, condition.kind, condition.family,
            condition.rho_label, condition.sample_size, condition.registered_seed_start,
            condition.registered_seed_end, condition.dry_seed_start, condition.dry_seed_end,
        )
        if observed != registered:
            raise ValueError(f"Committed condition table differs at row {condition.ordinal}")
    return expected


def clopper_pearson_upper(false_runs: int, total_runs: int, confidence: float = FWER_CONFIDENCE) -> float:
    if total_runs <= 0 or false_runs < 0 or false_runs > total_runs:
        raise ValueError("Require 0 <= false_runs <= total_runs and total_runs > 0")
    if not 0.0 < confidence < 1.0:
        raise ValueError("confidence must be between zero and one")
    if false_runs == total_runs:
        return 1.0
    target_log = math.log1p(-confidence)
    low, high = 0.0, 1.0
    for _ in range(80):
        middle = (low + high) / 2.0
        if middle <= 0.0:
            low = middle
            continue
        if middle >= 1.0:
            high = middle
            continue
        log_cdf = log_binomial_cdf(total_runs, false_runs, middle)
        if log_cdf > target_log:
            low = middle
        else:
            high = middle
    return high


def _eligibility_by_family(
    labels: Any,
    candidates: tuple[Candidate, ...],
    minimum_informative: int = MIN_DECOY_TARGET_INFORMATIVE,
) -> dict[str, tuple[int, ...]]:
    eligible: dict[str, list[int]] = {family: [] for family in CONDITION_FAMILIES}
    for index, candidate in enumerate(candidates):
        if (
            labels[index].truth == "TRUE"
            and labels[index].informative_count >= minimum_informative
        ):
            eligible[candidate.family].append(index)
    return {family: tuple(indices) for family, indices in eligible.items()}


def _candidate_truth_index(candidates: tuple[Candidate, ...]) -> dict[str, int]:
    return {candidate.candidate_id: index for index, candidate in enumerate(candidates)}


def _false_accepted_ids(
    accepted_ids: list[str], truth_index: dict[str, int], population_labels: tuple[Any, ...]
) -> list[str]:
    return [
        candidate_id
        for candidate_id in accepted_ids
        if population_labels[truth_index[candidate_id]].truth == "FALSE"
    ]


def _marginal_flag(candidate: Candidate, sample_counts: np.ndarray) -> bool:
    i = sample_counts[:, EVENT_IDS.index(candidate.i)]
    if candidate.family == "exclusion":
        assert candidate.j is not None
        j = sample_counts[:, EVENT_IDS.index(candidate.j)]
        return not bool(np.any(i > 0)) or not bool(np.any(j > 0))
    if candidate.family == "implication":
        return bool(np.all(i > 0))
    return False


def _population_for_run(
    condition: Condition,
    rng: np.random.Generator,
    blocks: list[SourceBlock],
    base_counts: np.ndarray,
    base_first: np.ndarray,
    base_labels: tuple[Any, ...],
    candidates: tuple[Candidate, ...],
    eligible: dict[str, tuple[int, ...]],
    fast_flat: FastFlat,
) -> tuple[np.ndarray, np.ndarray, int | None, str, tuple[Any, ...]]:
    target_index: int | None = None
    run_status = "OK"
    if condition.kind == "N1":
        counts, first = order_null(base_counts, rng)
        labels = fast_flat.relabel_precedence(base_labels, counts, first)
    elif condition.kind == "N2":
        counts, first = count_permutation_null(base_counts, rng)
        labels = fast_flat.label_population(counts, first)
    elif condition.kind == "N3":
        counts, first = base_counts, base_first
        labels = base_labels
    elif condition.kind == "D":
        family_targets = eligible[condition.family]
        if not family_targets:
            return base_counts, base_first, None, "NO_ELIGIBLE_TARGET", base_labels
        target_index = family_targets[int(rng.integers(0, len(family_targets)))]
        target = candidates[target_index]
        changed_counts, changed_first, changed_indices = decoy_changed_features(
            blocks,
            target,
            condition.rho_numerator,
            condition.rho_denominator,
            rng,
            base_counts,
            base_first,
        )
        counts = base_counts.copy()
        first = base_first.copy()
        counts[list(changed_indices)] = changed_counts
        first[list(changed_indices)] = changed_first
        labels = fast_flat.update_population_labels(
            base_labels,
            base_counts[list(changed_indices)],
            base_first[list(changed_indices)],
            changed_counts,
            changed_first,
        )
        target_label = labels[target_index]
        target_n = target_label.informative_count
        target_v = target_label.violation_count
        target_truth = "UNDEFINED" if target_n == 0 else "TRUE" if target_v / target_n <= EPSILON else "FALSE"
        if target_truth != "FALSE":
            raise AssertionError(f"Decoy failed to falsify target {target.candidate_id}")
    else:
        raise ValueError(f"Unknown M7 condition kind: {condition.kind}")
    return counts, first, target_index, run_status, labels


def _run_one_condition(
    condition: Condition,
    blocks: list[SourceBlock],
    base_counts: np.ndarray,
    base_first: np.ndarray,
    base_labels: tuple[Any, ...],
    candidates: tuple[Candidate, ...],
    eligible: dict[str, tuple[int, ...]],
    dry_run: bool,
    fast_flat: FastFlat,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    condition_start = time.perf_counter()
    runs = DRY_RUNS_PER_CONDITION if dry_run else RUNS_PER_CONDITION
    seed_start = condition.dry_seed_start if dry_run else condition.registered_seed_start
    seed_purpose = SMOKE_PURPOSE if dry_run else "null_and_decoy_runs"
    numpy_flat = fast_flat
    truth_index = _candidate_truth_index(candidates)
    rows: list[dict[str, Any]] = []
    elapsed_sum = 0.0

    for run_index in range(runs):
        seed = seed_start + run_index
        rng = np.random.default_rng(derive_seed(seed_purpose, seed))
        run_start = time.perf_counter()
        counts, first, target_index, run_status, population_labels = _population_for_run(
            condition, rng, blocks, base_counts, base_first, base_labels, candidates, eligible, fast_flat
        )
        if run_status == "NO_ELIGIBLE_TARGET":
            elapsed = time.perf_counter() - run_start
            elapsed_sum += elapsed
            rows.append({
                "condition_ordinal": condition.ordinal,
                "condition_id": condition.condition_id,
                "kind": condition.kind,
                "family": condition.family,
                "rho": condition.rho_label,
                "sample_size": condition.sample_size,
                "seed": seed,
                "run_status": run_status,
                "target_candidate": "",
                "target_accepted": "",
                "accepted_count": 0,
                "accepted_ids": "[]",
                "false_accepted_count": 0,
                "false_accepted_ids": "[]",
                "marginal_accepted_ids": "[]",
                "non_marginal_accepted_ids": "[]",
                "logical_operations": 0,
                "index_lookups": 0,
                "check_evaluations": 0,
                "bound_computations": 0,
                "proof_evaluations": 0,
                "elapsed_seconds": f"{elapsed:.6f}",
            })
            continue

        sample_indices = rng.choice(len(blocks), size=condition.sample_size, replace=False)
        sample_counts = counts[sample_indices]
        sample_first = first[sample_indices]
        mined = numpy_flat.mine(sample_counts, sample_first)
        accepted_records = [record for record in mined.records if record.status == "ACCEPTED"]
        accepted_ids = [record.candidate.candidate_id for record in accepted_records]
        false_ids = _false_accepted_ids(accepted_ids, truth_index, population_labels)
        marginal_ids = [record.candidate.candidate_id for record in accepted_records if _marginal_flag(record.candidate, sample_counts)]
        non_marginal_ids = [record.candidate.candidate_id for record in accepted_records if record.candidate.candidate_id not in set(marginal_ids)]
        target_id = candidates[target_index].candidate_id if target_index is not None else ""
        target_accepted: bool | str = ""
        if target_index is not None:
            target_accepted = candidates[target_index].candidate_id in set(accepted_ids)
        elapsed = time.perf_counter() - run_start
        elapsed_sum += elapsed
        rows.append({
            "condition_ordinal": condition.ordinal,
            "condition_id": condition.condition_id,
            "kind": condition.kind,
            "family": condition.family,
            "rho": condition.rho_label,
            "sample_size": condition.sample_size,
            "seed": seed,
            "run_status": run_status,
            "target_candidate": target_id,
            "target_accepted": target_accepted,
            "accepted_count": len(accepted_ids),
            "accepted_ids": json.dumps(accepted_ids, separators=(",", ":")),
            "false_accepted_count": len(false_ids),
            "false_accepted_ids": json.dumps(false_ids, separators=(",", ":")),
            "marginal_accepted_ids": json.dumps(marginal_ids, separators=(",", ":")),
            "non_marginal_accepted_ids": json.dumps(non_marginal_ids, separators=(",", ":")),
            "logical_operations": mined.logical_operations,
            "index_lookups": mined.index_lookups,
            "check_evaluations": mined.check_evaluations,
            "bound_computations": mined.bound_computations,
            "proof_evaluations": 0,
            "elapsed_seconds": f"{elapsed:.6f}",
        })

    condition_wall = time.perf_counter() - condition_start
    valid_rows = [row for row in rows if row["run_status"] == "OK"]
    false_runs = sum(int(row["false_accepted_count"]) > 0 for row in valid_rows)
    accepted_candidate_counts: Counter[str] = Counter()
    false_candidate_counts: Counter[str] = Counter()
    for row in valid_rows:
        accepted_candidate_counts.update(json.loads(row["accepted_ids"]))
        false_candidate_counts.update(json.loads(row["false_accepted_ids"]))
    target_rows = [row for row in valid_rows if row["target_candidate"]]
    target_accepted = sum(row["target_accepted"] is True for row in target_rows)
    marginal_decisions = sum(len(json.loads(row["marginal_accepted_ids"])) for row in valid_rows)
    non_marginal_decisions = sum(len(json.loads(row["non_marginal_accepted_ids"])) for row in valid_rows)
    cp_upper = clopper_pearson_upper(false_runs, len(valid_rows)) if valid_rows else ""
    gate_applicable = condition.kind in {"N1", "N2", "D"}
    summary = {
        "condition_ordinal": condition.ordinal,
        "condition_id": condition.condition_id,
        "kind": condition.kind,
        "family": condition.family,
        "rho": condition.rho_label,
        "sample_size": condition.sample_size,
        "requested_runs": runs,
        "valid_runs": len(valid_rows),
        "no_eligible_target_runs": sum(row["run_status"] == "NO_ELIGIBLE_TARGET" for row in rows),
        "false_accept_runs": false_runs,
        "false_accept_rate": false_runs / len(valid_rows) if valid_rows else "",
        "fwer_cp_upper_95": cp_upper,
        "fwer_gate_applies": gate_applicable,
        "fwer_gate_result": (
            "NOT_GATED_DRY_RUN" if dry_run and gate_applicable
            else "NOT_GATED_DESCRIPTIVE" if not gate_applicable
            else "NO_ELIGIBLE_TARGET" if not valid_rows
            else "PASS" if cp_upper <= FWER_LIMIT else "FAIL"
        ),
        "target_acceptance_runs": target_accepted,
        "target_acceptance_rate": target_accepted / len(target_rows) if target_rows else "",
        "per_candidate_false_accept_counts": json.dumps(dict(sorted(false_candidate_counts.items())), separators=(",", ":")),
        "per_candidate_accept_counts": json.dumps(dict(sorted(accepted_candidate_counts.items())), separators=(",", ":")),
        "marginal_accepted_decisions": marginal_decisions,
        "non_marginal_accepted_decisions": non_marginal_decisions,
        "condition_wall_seconds": f"{condition_wall:.6f}",
        "sum_run_elapsed_seconds": f"{elapsed_sum:.6f}",
        "mean_run_seconds": f"{elapsed_sum / runs:.6f}",
    }
    return rows, summary


def _write_csv(path: Path, fields: tuple[str, ...], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


DECISION_FIELDS = (
    "target_candidate", "target_accepted", "accepted_count", "accepted_ids",
    "false_accepted_count", "false_accepted_ids", "marginal_accepted_ids",
    "non_marginal_accepted_ids",
)


def compare_dry_run_to_reference(
    fast_rows: list[dict[str, Any]], reference_path: Path = REFERENCE_DRY_RUN
) -> list[dict[str, Any]]:
    """Compare all registered decision columns to the immutable Step 3a reference."""
    if not reference_path.is_file():
        raise FileNotFoundError(f"Committed Step 3a reference is required: {reference_path}")
    with reference_path.open("r", encoding="utf-8", newline="") as stream:
        reference_rows = list(csv.DictReader(stream))
    key = lambda row: (row["condition_id"], str(row["seed"]))
    reference = {key(row): row for row in reference_rows}
    if len(reference) != len(reference_rows):
        raise ValueError("Step 3a reference contains duplicate condition/seed rows")
    fast = {key(row): row for row in fast_rows}
    if len(fast) != len(fast_rows):
        raise ValueError("Fast dry run contains duplicate condition/seed rows")
    if set(reference) != set(fast):
        raise ValueError("Fast dry-run condition/seed keys differ from Step 3a reference")
    per_condition: dict[str, dict[str, Any]] = {}
    for row_key in sorted(reference):
        ref_row, fast_row = reference[row_key], fast[row_key]
        condition_id = row_key[0]
        summary = per_condition.setdefault(condition_id, {
            "condition_id": condition_id,
            "reference_rows": 0,
            "fast_rows": 0,
            "decision_mismatch_rows": 0,
            **{f"{field}_mismatches": 0 for field in DECISION_FIELDS},
        })
        summary["reference_rows"] += 1
        summary["fast_rows"] += 1
        row_mismatch = False
        for field in DECISION_FIELDS:
            if ref_row[field] != str(fast_row[field]):
                summary[f"{field}_mismatches"] += 1
                row_mismatch = True
        summary["decision_mismatch_rows"] += int(row_mismatch)
    summaries = [per_condition[key] for key in sorted(per_condition)]
    overall = {
        "condition_id": "ALL",
        "reference_rows": sum(row["reference_rows"] for row in summaries),
        "fast_rows": sum(row["fast_rows"] for row in summaries),
        "decision_mismatch_rows": sum(row["decision_mismatch_rows"] for row in summaries),
        **{
            f"{field}_mismatches": sum(row[f"{field}_mismatches"] for row in summaries)
            for field in DECISION_FIELDS
        },
    }
    summaries.append(overall)
    return summaries


def run_real_vector_equivalence(
    blocks: list[SourceBlock],
    base_counts: np.ndarray,
    candidates: tuple[Candidate, ...],
    eligible: dict[str, tuple[int, ...]],
) -> list[dict[str, Any]]:
    """Compare FastFlat, NumpyFlat and sequence mining on the fixed real samples."""
    candidate_by_index = candidates
    numpy_flat = NumpyFlat()
    fast_flat = FastFlat(candidates)
    seq_flat = FlatNSeq()
    specs = [("N1", "")] + [("D", family) for family in CONDITION_FAMILIES] + [("N2", ""), ("N3", "")]
    rows: list[dict[str, Any]] = []
    for type_index, (kind, family) in enumerate(specs):
        for repetition in range(EQUIVALENCE_RUNS_PER_TYPE):
            seed = EQUIVALENCE_SEED_START + type_index * EQUIVALENCE_RUNS_PER_TYPE + repetition
            rng = np.random.default_rng(derive_seed(SMOKE_PURPOSE, seed))
            chosen_indices = rng.choice(len(blocks), size=EQUIVALENCE_SAMPLE_SIZE, replace=False)
            sample = [blocks[int(index)] for index in chosen_indices]
            target_id = ""

            if kind == "N1":
                transformed = []
                for block in sample:
                    events = list(block.events)
                    rng.shuffle(events)
                    transformed.append(SourceBlock(block.block_id, tuple(events), block.window))
                sample = transformed
            elif kind == "N2":
                sample_encoded = encode_sample(sample)
                sample_counts, _ = NumpyFlat.arrays_from_encoded(sample_encoded)
                permuted, _ = count_permutation_null(sample_counts, rng)
                transformed = []
                for row, old in zip(permuted, sample, strict=True):
                    events = [event for index, event in enumerate(EVENT_IDS) for _ in range(int(row[index]))]
                    rng.shuffle(events)
                    transformed.append(SourceBlock(old.block_id, tuple(events), old.window))
                sample = transformed
            elif kind == "D":
                family_targets = eligible[family]
                if not family_targets:
                    rows.append({"kind": kind, "family": family, "seed": seed, "sample_size": EQUIVALENCE_SAMPLE_SIZE, "status": "NO_ELIGIBLE_TARGET", "mismatches": 0})
                    continue
                sample_encoded = encode_sample(sample)
                sample_counts, sample_first = NumpyFlat.arrays_from_encoded(sample_encoded)
                sample_targets = []
                for candidate_index in family_targets:
                    info, violations = NumpyFlat._masks(candidates[candidate_index], sample_counts, sample_first)
                    n_inf = int(np.count_nonzero(info))
                    non_violating = int(np.count_nonzero(info & ~violations))
                    required = (5 * n_inf + 999) // 1000
                    if n_inf > 0 and required <= non_violating:
                        sample_targets.append(candidate_index)
                if not sample_targets:
                    rows.append({"kind": kind, "family": family, "seed": seed, "sample_size": EQUIVALENCE_SAMPLE_SIZE, "status": "NO_SAMPLE_TARGET", "mismatches": 0})
                    continue
                target_index = sample_targets[int(rng.integers(0, len(sample_targets)))]
                target = candidate_by_index[target_index]
                target_id = target.candidate_id
                changed_counts, changed_first, changed = decoy_changed_features(
                    sample, target, EQUIVALENCE_DECOY_RHO[0], EQUIVALENCE_DECOY_RHO[1], rng, sample_counts, sample_first
                )
                transformed = list(sample)
                for index in changed:
                    edited = edit_block_for_violation(sample[index].events, target, rng)
                    transformed[index] = SourceBlock(sample[index].block_id, edited, sample[index].window)
                sample = transformed

            encoded = encode_sample(sample)
            counts, first = NumpyFlat.arrays_from_encoded(encoded)
            seq_result = seq_flat.mine(encoded)
            vec_result = numpy_flat.mine(counts, first, np.arange(len(encoded), dtype=np.int64))
            fast_result = fast_flat.mine(counts, first)
            mismatch_ids = []
            for seq_record, vec_record, fast_record in zip(
                seq_result.records, vec_result.records, fast_result.records, strict=True
            ):
                seq_refs = seq_record.proof.informative_block_refs if seq_record.proof else None
                vec_refs = vec_record.proof.informative_block_refs if vec_record.proof else None
                if (seq_record.status, seq_record.n_L, seq_record.v_L, seq_refs) != (
                    vec_record.status, vec_record.n_L, vec_record.v_L, vec_refs
                ):
                    mismatch_ids.append(seq_record.candidate.candidate_id)
                if (seq_record.status, seq_record.n_L, seq_record.v_L) != (
                    fast_record.status, fast_record.n_L, fast_record.v_L
                ):
                    mismatch_ids.append(seq_record.candidate.candidate_id)
            rows.append({
                "kind": kind,
                "family": family,
                "seed": seed,
                "target_candidate": target_id,
                "sample_size": len(encoded),
                "status": "PASS" if not mismatch_ids else "FAIL",
                "mismatches": len(mismatch_ids),
                "mismatch_candidate_ids": json.dumps(mismatch_ids, separators=(",", ":")),
            })
            if mismatch_ids:
                raise AssertionError(f"FastFlat/NumPy/sequence M7 disagreement: {kind}/{family}/{seed}: {mismatch_ids[:5]}")
    return rows


def run_real_population_cache_equivalence(
    blocks: list[SourceBlock],
    base_counts: np.ndarray,
    base_first: np.ndarray,
    candidates: tuple[Candidate, ...],
    base_labels: tuple[Any, ...],
    eligible: dict[str, tuple[int, ...]],
) -> list[dict[str, Any]]:
    """Check cached labels against full evaluator recomputation on real rows."""
    fast_flat = FastFlat(candidates)
    condition_by_case = {
        (condition.kind, condition.family, condition.rho_label): condition
        for condition in build_conditions()
        if condition.sample_size == 64_000
    }
    cases = [("N1", "", ""), ("N2", "", ""), ("N3", "", "")]
    cases.extend(("D", family, "20e") for family in CONDITION_FAMILIES)
    rows: list[dict[str, Any]] = []
    for kind, family, rho in cases:
        condition = condition_by_case[(kind, family, rho)]
        for repetition in range(5):
            seed = condition.dry_seed_start + repetition
            rng = np.random.default_rng(derive_seed(SMOKE_PURPOSE, seed))
            counts, first, _target, run_status, cached = _population_for_run(
                condition, rng, blocks, base_counts, base_first, base_labels,
                candidates, eligible, fast_flat
            )
            if run_status != "OK":
                raise AssertionError(f"Cache equivalence had no valid population: {condition.condition_id}/{seed}")
            full = evaluate_population_arrays(candidates, counts, first, EPSILON)
            mismatch_indices = [
                index for index, (cached_label, full_label) in enumerate(zip(cached, full, strict=True))
                if cached_label != full_label
            ]
            rows.append({
                "condition_id": condition.condition_id,
                "kind": kind,
                "family": family,
                "seed": seed,
                "status": "PASS" if not mismatch_indices else "FAIL",
                "mismatch_count": len(mismatch_indices),
                "mismatch_candidate_ids": json.dumps(
                    [candidates[index].candidate_id for index in mismatch_indices[:20]], separators=(",", ":")
                ),
            })
            if mismatch_indices:
                raise AssertionError(
                    f"Cached population labels differ from full recomputation for "
                    f"{condition.condition_id}/{seed}: {[candidates[i].candidate_id for i in mismatch_indices[:5]]}"
                )
    return rows


_WORKER_CONTEXT: dict[str, Any] = {}


def _initialize_condition_worker(
    blocks: list[SourceBlock],
    base_counts: np.ndarray,
    base_first: np.ndarray,
    base_labels: tuple[Any, ...],
    candidates: tuple[Candidate, ...],
    eligible: dict[str, tuple[int, ...]],
    dry_run: bool,
) -> None:
    _WORKER_CONTEXT.clear()
    _WORKER_CONTEXT.update({
        "blocks": blocks,
        "base_counts": base_counts,
        "base_first": base_first,
        "base_labels": base_labels,
        "candidates": candidates,
        "eligible": eligible,
        "dry_run": dry_run,
        "fast_flat": FastFlat(candidates),
    })


def _process_condition(condition: Condition) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if not _WORKER_CONTEXT:
        raise RuntimeError("M7 condition worker was not initialized")
    return _run_one_condition(
        condition,
        _WORKER_CONTEXT["blocks"],
        _WORKER_CONTEXT["base_counts"],
        _WORKER_CONTEXT["base_first"],
        _WORKER_CONTEXT["base_labels"],
        _WORKER_CONTEXT["candidates"],
        _WORKER_CONTEXT["eligible"],
        _WORKER_CONTEXT["dry_run"],
        _WORKER_CONTEXT["fast_flat"],
    )


def run_dry_or_registered(
    conditions: tuple[Condition, ...],
    workers: int,
    dry_run: bool,
    output_root: Path = OUTPUT_ROOT,
) -> dict[str, Any]:
    load_start = time.perf_counter()
    loader = DatasetLoader()
    blocks = loader.load_normal_blocks("calibration")
    if len(blocks) != CALIBRATION_NORMAL_BLOCKS:
        raise ValueError(f"Expected {CALIBRATION_NORMAL_BLOCKS} calibration normal blocks, got {len(blocks)}")
    candidates = generate_candidates()
    encoded = encode_sample(blocks)
    base_counts, base_first = NumpyFlat.arrays_from_encoded(encoded)
    del encoded
    fast_flat = FastFlat(candidates)
    base_labels = fast_flat.label_population(base_counts, base_first)
    eligible = _eligibility_by_family(base_labels, candidates)
    prep_seconds = time.perf_counter() - load_start

    equivalence_start = time.perf_counter()
    equivalence_rows = run_real_vector_equivalence(blocks, base_counts, candidates, eligible)
    equivalence_seconds = time.perf_counter() - equivalence_start
    _write_csv(
        output_root / "fast_vector_equivalence.csv",
        ("kind", "family", "seed", "target_candidate", "sample_size", "status", "mismatches", "mismatch_candidate_ids"),
        equivalence_rows,
    )
    cache_equivalence_rows: list[dict[str, Any]] = []
    if dry_run:
        cache_equivalence_rows = run_real_population_cache_equivalence(
            blocks, base_counts, base_first, candidates, base_labels, eligible
        )
        _write_csv(
            output_root / "population_cache_equivalence.csv",
            ("condition_id", "kind", "family", "seed", "status", "mismatch_count", "mismatch_candidate_ids"),
            cache_equivalence_rows,
        )

    run_start_wall = time.perf_counter()
    gathered: list[tuple[list[dict[str, Any]], dict[str, Any]]] = []
    with ProcessPoolExecutor(
        max_workers=workers,
        initializer=_initialize_condition_worker,
        initargs=(blocks, base_counts, base_first, base_labels, candidates, eligible, dry_run),
    ) as pool:
        futures = [
            pool.submit(_process_condition, condition)
            for condition in conditions
        ]
        for future in as_completed(futures):
            gathered.append(future.result())
    run_wall_seconds = time.perf_counter() - run_start_wall

    per_run = [row for rows, _summary in gathered for row in rows]
    summaries = [summary for _rows, summary in gathered]
    per_run.sort(key=lambda row: (int(row["condition_ordinal"]), int(row["seed"])))
    summaries.sort(key=lambda row: int(row["condition_ordinal"]))
    mode = "dry_run" if dry_run else "registered"
    _write_csv(output_root / f"{mode}_per_run.csv", PER_RUN_FIELDS, per_run)
    summary_fields = tuple(summaries[0].keys()) if summaries else ()
    _write_csv(output_root / f"{mode}_summary.csv", summary_fields, summaries)
    comparison_rows: list[dict[str, Any]] = []
    if dry_run:
        comparison_rows = compare_dry_run_to_reference(per_run)
        _write_csv(
            output_root / "dry_run_comparison.csv",
            tuple(comparison_rows[0].keys()) if comparison_rows else (),
            comparison_rows,
        )

    total_runs = len(per_run)
    condition_cpu_seconds = sum(float(summary["condition_wall_seconds"]) for summary in summaries)
    projected_cpu_hours = condition_cpu_seconds * (RUNS_PER_CONDITION / DRY_RUNS_PER_CONDITION) / 3600.0 if dry_run else condition_cpu_seconds / 3600.0
    projected_wall_hours = run_wall_seconds * (RUNS_PER_CONDITION / DRY_RUNS_PER_CONDITION) / 3600.0 if dry_run else run_wall_seconds / 3600.0
    meta = {
        "mode": mode,
        "condition_count": len(conditions),
        "requested_runs_per_condition": DRY_RUNS_PER_CONDITION if dry_run else RUNS_PER_CONDITION,
        "total_run_rows": total_runs,
        "workers": workers,
        "data_prep_seconds": prep_seconds,
        "vector_equivalence_runs": len(equivalence_rows),
        "vector_equivalence_seconds": equivalence_seconds,
        "population_cache_equivalence_runs": len(cache_equivalence_rows),
        "population_cache_equivalence_failures": sum(row["status"] != "PASS" for row in cache_equivalence_rows),
        "dry_run_decision_mismatch_rows": (
            comparison_rows[-1]["decision_mismatch_rows"] if comparison_rows else None
        ),
        "condition_execution_wall_seconds": run_wall_seconds,
        "condition_execution_process_cpu_seconds": condition_cpu_seconds,
        "full_registered_runs": len(conditions) * RUNS_PER_CONDITION,
        "projected_full_cpu_hours": projected_cpu_hours,
        "projected_full_wall_hours": projected_wall_hours,
        "run_seed_range": [min(int(row["seed"]) for row in per_run), max(int(row["seed"]) for row in per_run)],
        "registered_seed_range": [conditions[0].registered_seed_start, conditions[-1].registered_seed_end],
    }
    output_root.mkdir(parents=True, exist_ok=True)
    (output_root / f"{mode}_meta.json").write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return meta


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--write-condition-table", action="store_true")
    group.add_argument("--dry-run", action="store_true")
    group.add_argument("--registered", action="store_true", help="Run the frozen 72,000-run calibration")
    parser.add_argument("--workers", type=int, default=default_worker_count())
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("--workers must be at least 1")
    if args.write_condition_table:
        write_condition_table(CONDITION_TABLE_PATH)
        print(CONDITION_TABLE_PATH)
        return 0
    conditions = load_committed_condition_table()
    meta = run_dry_or_registered(conditions, args.workers, args.dry_run)
    print(json.dumps(meta, sort_keys=True, indent=2))
    if args.dry_run and meta["projected_full_cpu_hours"] > 12.0:
        print("Projected full registered calibration exceeds 12 CPU-hours; stop for review.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
