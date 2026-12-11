"""Frozen configuration and seed allocation for M7."""

from __future__ import annotations

import hashlib
from pathlib import Path
from types import MappingProxyType


REPO_ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = REPO_ROOT / "data" / "hdfs_v1"
RESULTS_ROOT = REPO_ROOT / "results" / "m7"
DEFAULT_OUTPUT_ROOT = RESULTS_ROOT

EPSILON = 0.001
ALPHA = 0.01
CANDIDATE_COUNT = 2523
DELTA = ALPHA / CANDIDATE_COUNT
REGIMES = (4_000, 16_000, 64_000)
REPLICATES = 10

EXPECTED_RAW_LINES = 11_175_629
EXPECTED_BLOCKS = 575_061
EXPECTED_NORMAL_BLOCKS = 558_223
EXPECTED_ANOMALY_BLOCKS = 16_838
CALIBRATION_NORMAL_BLOCKS = 111_645
EVENT_IDS = tuple(f"E{i}" for i in range(1, 30))
EVENT_ID_PATTERN = r"E\d+"
BLOCK_ID_PATTERN = r"\bblk_-?\d+\b"
ALLOWED_EVENT_WINDOWS = frozenset({"train", "calibration"})
ZENODO_ZIP_MD5 = "76a24b4d9a6164d543fb275f89773260"
SMOKE_SAMPLE_SIZE = 1_000
SMOKE_SEED = 30_900_000
SMOKE_PURPOSE = "smokes_and_timing_only"
BOUND_VALUES = (1, 2, 3)
DECOY_RHOS = (("2e", 2, 1000), ("5e", 5, 1000), ("20e", 20, 1000))
CALIBRATION_SAMPLE_SIZES = (16_000, 64_000)
RUNS_PER_CONDITION = 2_000
DRY_RUNS_PER_CONDITION = 20
EQUIVALENCE_RUNS_PER_TYPE = 20
EQUIVALENCE_SAMPLE_SIZE = 16_000
EQUIVALENCE_DECOY_RHO = (5, 1000)
FWER_CONFIDENCE = 0.95
FWER_LIMIT = 0.01
MIN_DECOY_TARGET_INFORMATIVE = 20_000
REGISTERED_CONDITION_SEED_START = 30_100_000
EQUIVALENCE_SEED_START = 30_900_100
DRY_RUN_SEED_START = 30_900_300
CONDITION_FAMILIES = ("equality", "implication", "precedence", "exclusion", "bound")

SEED_PURPOSE_RANGES = MappingProxyType({
    "training_subsample_replicates": (30_000_000, 30_000_009),
    "null_and_decoy_runs": (30_100_000, 30_199_999),
    "fault_injection_draws": (30_200_000, 30_200_099),
    "retraction_streams": (30_300_000, 30_300_099),
    "smokes_and_timing_only": (30_900_000, 30_999_999),
})
M7_SEED_RANGE = (30_000_000, 30_999_999)

FAMILY_CANDIDATE_COUNTS = MappingProxyType({
    "equality": 406,
    "implication": 812,
    "precedence": 812,
    "exclusion": 406,
    "bound": 87,
})


def derive_seed(purpose: str, seed: int) -> int:
    """Derive a deterministic integer seed, enforcing the registered subrange."""
    if purpose not in SEED_PURPOSE_RANGES:
        raise ValueError(f"Unregistered M7 seed purpose: {purpose!r}")
    low, high = SEED_PURPOSE_RANGES[purpose]
    if not low <= seed <= high:
        raise ValueError(f"Seed {seed} is outside {purpose} range [{low}, {high}]")
    digest = hashlib.sha256(f"m7|{purpose}|{seed}".encode("utf-8")).digest()
    return int.from_bytes(digest, "big")
