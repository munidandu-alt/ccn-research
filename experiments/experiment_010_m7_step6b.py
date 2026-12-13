"""M7 Step 6b cell-metric smoke; train data only, never opens holdout."""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
import os
import random
import subprocess
import time

from ccn.engine import CellResult, Engine
from experiments.m7_constants import (
    CANDIDATE_COUNT, RESULTS_ROOT, SEED_PURPOSE_RANGES, SMOKE_PURPOSE, derive_seed,
)
from experiments.m7_data import DatasetLoader
from experiments.m7_encoder import encode_sample
from experiments.m7_tissue import (
    BLOCK_OBS, CHUNK_BLOCKS, M7En, M7Ev, M7Gt, M7In, M7Mx, M7Rg, M7St,
    run_m7_tissue,
)

OUTPUT = RESULTS_ROOT / "step6b"
SMOKE_SAMPLE_SIZE = 64_000
SMOKE_SEED = 30_900_002
FAULT_SEED_START = SEED_PURPOSE_RANGES["fault_injection_draws"][0]
CHECK_UNITS = tuple(
    [f"mx{i:02d}" for i in range(16)]
    + [f"in{i}" for i in range(8)]
    + [f"ev{i}" for i in range(4)]
)
FAULT_FRACTIONS = (0.05, 0.10, 0.20)
FAULT_REPLICATES_10_PERCENT = 10
STEP_CLASSES = (M7En, M7St, M7Mx, M7In, M7Ev, M7Gt, M7Rg)
FIELDS = (
    "kind", "sample_size", "sample_seed", "fault_seed", "fault_fraction",
    "faulted_unit_count", "faulted_units", "warmup_blocks", "run_status",
    "candidate_count", "baseline_accepted", "accepted", "lost_decisions",
    "unexpected_acceptances", "operations", "parallel_depth_operations",
    "ticks", "packets", "dropped_packets", "wall_seconds",
    "process_cpu_seconds", "child_cpu_seconds",
)


def fault_units(seed: int, fraction: float) -> tuple[str, ...]:
    """Select ceil(f*28) check-executing cells using the registered fault stream."""
    if fraction not in FAULT_FRACTIONS:
        raise ValueError("fraction must be one of the registered smoke fractions")
    rng = random.Random(derive_seed("fault_injection_draws", seed))
    order = rng.sample(CHECK_UNITS, k=len(CHECK_UNITS))
    return tuple(order[:math.ceil(fraction * len(CHECK_UNITS))])


def parallel_depth(per_tick_cell_ops: dict[int, dict[str, int]]) -> int:
    """Critical path: sum over ticks of maximum operations charged to one cell."""
    return sum(max(cell_ops.values(), default=0) for cell_ops in per_tick_cell_ops.values())


def wilson_interval(successes: int, trials: int, z: float = 1.959963984540054) -> tuple[float, float]:
    if trials <= 0 or not 0 <= successes <= trials:
        raise ValueError("invalid binomial counts")
    p = successes / trials
    den = 1 + z * z / trials
    center = (p + z * z / (2 * trials)) / den
    half = z * math.sqrt(p * (1 - p) / trials + z * z / (4 * trials * trials)) / den
    return max(0.0, center - half), min(1.0, center + half)


def _instrumented_run(blocks, drop_ids: tuple[str, ...] = ()):
    """Run the unchanged M7 tissue with external per-cell op and dropout instrumentation.

    Dropout activates after the first full CHUNK_BLOCKS input batch has drained.
    Monkeypatches are restored before returning and do not mutate cell instances.
    """
    context = {
        "engine": None,
        "drop_ids": frozenset(drop_ids),
        "drop_active": False,
        "per_tick_cell_ops": {},
    }
    original_init = Engine.__init__

    def tracked_init(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        context["engine"] = self

    originals = {cls: cls.step for cls in STEP_CLASSES}

    def wrap_step(original):
        def step(self, packets, transient_state, persistent_state, operation_budget):
            if self.cell_id == "en0" and not context["drop_active"]:
                if any(p.kind == BLOCK_OBS and p.payload[0] >= CHUNK_BLOCKS for p in packets):
                    context["drop_active"] = True
            if context["drop_active"] and self.cell_id in context["drop_ids"]:
                result = CellResult((), max(1, len(packets)), transient_state)
            else:
                result = original(self, packets, transient_state, persistent_state, operation_budget)
            tick_id = context["engine"].tick_number + 1
            by_cell = context["per_tick_cell_ops"].setdefault(tick_id, {})
            by_cell[self.cell_id] = by_cell.get(self.cell_id, 0) + result.operations
            return result
        return step

    Engine.__init__ = tracked_init
    try:
        for cls, method in originals.items():
            cls.step = wrap_step(method)
        result = run_m7_tissue(blocks)
    finally:
        Engine.__init__ = original_init
        for cls, method in originals.items():
            cls.step = method

    charged = sum(sum(by_cell.values()) for by_cell in context["per_tick_cell_ops"].values())
    if charged != result.operations:
        raise AssertionError(f"per-cell operation trace {charged} != engine total {result.operations}")
    if drop_ids and not context["drop_active"]:
        raise AssertionError("fault did not activate after warm-up")
    return result, parallel_depth(context["per_tick_cell_ops"]), context["drop_active"]


def _accepted_ids(result) -> set[str]:
    return {cid for cid, state, _n, _v in result.records if state == "ACCEPTED"}


def _run_one(blocks, *, sample_seed: int, fault_seed: int,
             fraction: float, fault_ids: tuple[str, ...], baseline_ids: set[str]) -> dict:
    process0 = time.process_time()
    child0 = os.times().children_user + os.times().children_system
    started = time.perf_counter()
    result, depth, _warmed = _instrumented_run(blocks, fault_ids)
    wall = time.perf_counter() - started
    child = os.times().children_user + os.times().children_system - child0
    process = time.process_time() - process0
    accepted = _accepted_ids(result)
    return {
        "kind": "dropout", "sample_size": len(blocks), "sample_seed": sample_seed,
        "fault_seed": fault_seed, "fault_fraction": fraction,
        "faulted_unit_count": len(fault_ids), "faulted_units": ";".join(fault_ids),
        "warmup_blocks": CHUNK_BLOCKS, "run_status": result.status,
        "candidate_count": CANDIDATE_COUNT, "baseline_accepted": len(baseline_ids),
        "accepted": len(accepted), "lost_decisions": len(baseline_ids - accepted),
        "unexpected_acceptances": len(accepted - baseline_ids),
        "operations": result.operations, "parallel_depth_operations": depth,
        "ticks": result.ticks, "packets": result.packets,
        "dropped_packets": result.dropped_packets, "wall_seconds": wall,
        "process_cpu_seconds": process, "child_cpu_seconds": max(0.0, child),
    }


def run_smoke() -> int:
    if os.environ.get("M7_OPEN_HOLDOUT") is not None:
        raise RuntimeError("M7_OPEN_HOLDOUT must remain unset")
    train = DatasetLoader().load_normal_blocks("train")
    rng = random.Random(derive_seed(SMOKE_PURPOSE, SMOKE_SEED))
    blocks = encode_sample(rng.sample(train, SMOKE_SAMPLE_SIZE))

    process0 = time.process_time()
    child0 = os.times().children_user + os.times().children_system
    start = time.perf_counter()
    base_result, base_depth, _ = _instrumented_run(blocks)
    baseline_ids = _accepted_ids(base_result)
    base_row = {
        "kind": "fault_free", "sample_size": len(blocks), "sample_seed": SMOKE_SEED,
        "fault_seed": "", "fault_fraction": 0.0, "faulted_unit_count": 0,
        "faulted_units": "", "warmup_blocks": 0, "run_status": base_result.status,
        "candidate_count": CANDIDATE_COUNT, "baseline_accepted": len(baseline_ids),
        "accepted": len(baseline_ids), "lost_decisions": 0,
        "unexpected_acceptances": 0, "operations": base_result.operations,
        "parallel_depth_operations": base_depth, "ticks": base_result.ticks,
        "packets": base_result.packets, "dropped_packets": base_result.dropped_packets,
        "wall_seconds": time.perf_counter() - start,
        "process_cpu_seconds": time.process_time() - process0,
        "child_cpu_seconds": max(0.0, os.times().children_user + os.times().children_system - child0),
    }
    rows = [base_row]
    # The registered primary fault metric is f=10%; use ten registered draws.
    # f=5% and f=20% are one-draw smoke checks only.
    for fraction, seeds in (
        (0.05, (FAULT_SEED_START,)),
        (0.10, tuple(range(FAULT_SEED_START, FAULT_SEED_START + FAULT_REPLICATES_10_PERCENT))),
        (0.20, (FAULT_SEED_START,)),
    ):
        for seed in seeds:
            rows.append(_run_one(
                blocks, sample_seed=SMOKE_SEED, fault_seed=seed, fraction=fraction,
                fault_ids=fault_units(seed, fraction), baseline_ids=baseline_ids,
            ))

    OUTPUT.mkdir(parents=True, exist_ok=True)
    csv_path = OUTPUT / "cell_metrics_smoke.csv.gz"
    with csv_path.open("wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, compresslevel=9, mtime=0) as gz:
            import io
            text = io.TextIOWrapper(gz, encoding="utf-8", newline="")
            writer = csv.DictWriter(text, fieldnames=FIELDS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
            text.flush()
            text.detach()

    meta = {
        "status": "PASS" if all(r["unexpected_acceptances"] == 0 for r in rows) else "FAIL",
        "command": "python -m experiments.experiment_010_m7_step6b --run-smoke",
        "source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "sample": "existing Step 4 primary smoke: train, 64,000 blocks, seed 30,900,002",
        "fault_units": list(CHECK_UNITS),
        "fault_unit_count": len(CHECK_UNITS),
        "warmup_blocks": CHUNK_BLOCKS,
        "holdout_open": False,
        "holdout_environment_variable_set": False,
        "registered_fault_seed_range": [FAULT_SEED_START, SEED_PURPOSE_RANGES["fault_injection_draws"][1]],
        "f10_fault_replicates": FAULT_REPLICATES_10_PERCENT,
        "f5_and_f20_replicates": 1,
        "elapsed_wall_seconds": time.perf_counter() - start,
        "process_cpu_seconds": time.process_time() - process0,
        "child_cpu_seconds": max(0.0, os.times().children_user + os.times().children_system - child0),
        "parallel_depth_definition": "sum over engine ticks of max per-cell charged operations",
        "retraction_metric_status": "NOT_MEASURABLE: fixed-n tissue exposes no streaming retraction API",
        "ci_scope": "f10 intervals vary the registered fault seed on one fixed training sample; exploratory smoke, not population-level inference",
    }
    (OUTPUT / "cell_metrics_smoke_meta.json").write_text(
        json.dumps(meta, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(meta, indent=2))
    return 0 if meta["status"] == "PASS" else 2


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-smoke", action="store_true")
    args = parser.parse_args()
    if not args.run_smoke:
        parser.error("Select --run-smoke")
    return run_smoke()


if __name__ == "__main__":
    raise SystemExit(main())