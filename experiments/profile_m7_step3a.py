"""Profile one single-process M7 Step 3a run for four 64k conditions."""

from __future__ import annotations

import cProfile
import io
import os
import pstats

os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["OMP_NUM_THREADS"] = "1"

import numpy as np

from experiments.m7_calibration import (
    _eligibility_by_family,
    _population_for_run,
)
from experiments.m7_constants import EPSILON, RESULTS_ROOT, SMOKE_PURPOSE, derive_seed
from experiments.m7_conditions import build_conditions
from experiments.m7_data import DatasetLoader
from experiments.m7_encoder import encode_sample
from experiments.m7_evaluator import evaluate_population_arrays
from experiments.m7_grammar import generate_candidates
from experiments.m7_fast_flat import FastFlat
from experiments.m7_numpy_flat import NumpyFlat


PROFILE_OUTPUT = RESULTS_ROOT / "step3a_fast" / "profile.txt"


def main() -> None:
    blocks = DatasetLoader().load_normal_blocks("calibration")
    candidates = generate_candidates()
    encoded = encode_sample(blocks)
    base_counts, base_first = NumpyFlat.arrays_from_encoded(encoded)
    del encoded
    base_labels = evaluate_population_arrays(candidates, base_counts, base_first, EPSILON)
    eligible = _eligibility_by_family(base_labels, candidates)
    fast_flat = FastFlat(candidates)
    conditions = {
        (condition.kind, condition.family): condition
        for condition in build_conditions()
        if condition.sample_size == 64_000
    }
    cases = (("N1", ""), ("N2", ""), ("D", "equality"), ("N3", ""))
    output = io.StringIO()
    for kind, family in cases:
        condition = conditions[(kind, family)]
        seed = condition.dry_seed_start
        rng = np.random.default_rng(derive_seed(SMOKE_PURPOSE, seed))
        profiler = cProfile.Profile()

        def one_run() -> None:
            counts, first, _target, _status, _labels = _population_for_run(
                condition, rng, blocks, base_counts, base_first, base_labels,
                candidates, eligible, fast_flat
            )
            evaluate_population_arrays(candidates, counts, first, EPSILON)
            sample_indices = rng.choice(len(blocks), size=condition.sample_size, replace=False)
            NumpyFlat().mine(counts[sample_indices], first[sample_indices])

        profiler.runcall(one_run)
        output.write(f"=== {condition.condition_id}; seed={seed}; single-threaded ===\n")
        pstats.Stats(profiler, stream=output).strip_dirs().sort_stats("cumulative").print_stats(20)
        output.write("\n")
    PROFILE_OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    PROFILE_OUTPUT.write_text(output.getvalue(), encoding="utf-8", newline="\n")
    print(PROFILE_OUTPUT)


if __name__ == "__main__":
    main()
