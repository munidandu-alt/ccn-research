"""Verified data loading, holdout sealing and training sampling for M7."""

from __future__ import annotations

import csv
import gzip
import hashlib
import json
import os
import random
from dataclasses import dataclass
from pathlib import Path

from experiments.m7_constants import DATA_ROOT, RESULTS_ROOT, derive_seed


@dataclass(frozen=True)
class SourceBlock:
    """Loader-side block; identifiers are stripped by the encoder."""

    block_id: str
    events: tuple[str, ...]
    window: str


class DatasetLoader:
    def __init__(self, data_root: Path = DATA_ROOT, results_root: Path = RESULTS_ROOT):
        self.data_root = Path(data_root)
        self.results_root = Path(results_root)
        self.lock_path = self.results_root / "dataset_lock.json"
        self.manifest_path = self.results_root / "split_manifest.csv.gz"
        self.traces_path = self.data_root / "extracted" / "preprocessed" / "Event_traces.csv"
        self.labels_path = self.data_root / "extracted" / "preprocessed" / "anomaly_label.csv"
        self.lock = json.loads(self.lock_path.read_text(encoding="utf-8"))
        if self.lock.get("status") != "PASS":
            raise ValueError("M7 dataset lock is not PASS; refusing to load data")
        self._verify_inputs()

    @staticmethod
    def _sha256(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    def _verify_inputs(self) -> None:
        expected_sources = self.lock["source_files"]
        for key, path in (("Event_traces.csv", self.traces_path),
                          ("anomaly_label.csv", self.labels_path)):
            expected = expected_sources[key]["sha256"]
            observed = self._sha256(path)
            if observed != expected:
                raise ValueError(f"SHA-256 mismatch for {path.name}: {observed} != {expected}")
        observed_manifest = self._sha256(self.manifest_path)
        expected_manifest = self.lock["manifest"]["sha256"]
        if observed_manifest != expected_manifest:
            raise ValueError(
                f"SHA-256 mismatch for {self.manifest_path.name}: "
                f"{observed_manifest} != {expected_manifest}"
            )

    def load_normal_blocks(self, window: str) -> list[SourceBlock]:
        if window not in {"train", "calibration", "holdout"}:
            raise ValueError(f"Unknown M7 data window: {window!r}")
        if window == "holdout" and os.environ.get("M7_OPEN_HOLDOUT") != "1":
            raise PermissionError("Holdout is sealed until M7_OPEN_HOLDOUT=1")
        self._verify_inputs()

        assignments: dict[str, str] = {}
        with gzip.open(self.manifest_path, "rt", encoding="utf-8", newline="") as stream:
            for row in csv.DictReader(stream):
                if row["block_id"] in assignments:
                    raise ValueError(f"Duplicate block in split manifest: {row['block_id']}")
                assignments[row["block_id"]] = row["window"]

        normal_ids: set[str] = set()
        with self.labels_path.open("r", encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                if row["Label"] == "Normal" and assignments.get(row["BlockId"]) == window:
                    normal_ids.add(row["BlockId"])

        blocks: list[SourceBlock] = []
        with self.traces_path.open("r", encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                block_id = row["BlockId"]
                if block_id not in normal_ids:
                    continue
                events = tuple(part for part in row["Features"].strip("[]").split(",") if part)
                blocks.append(SourceBlock(block_id=block_id, events=events, window=window))
        found_ids = {block.block_id for block in blocks}
        if found_ids != normal_ids:
            missing = len(normal_ids - found_ids)
            raise ValueError(f"Event trace/label mismatch in {window}: {missing} normal blocks missing")
        return blocks


def sample_training_blocks(
    blocks: list[SourceBlock],
    n: int,
    seed: int,
    purpose: str = "training_subsample_replicates",
) -> list[SourceBlock]:
    if n < 0:
        raise ValueError("Sample size must be non-negative")
    if n > len(blocks):
        raise ValueError(f"Cannot sample {n} blocks from a population of {len(blocks)}")
    if any(block.window != "train" for block in blocks):
        raise ValueError("M7 training samples may contain only train-window blocks")
    rng = random.Random(derive_seed(purpose, seed))
    return rng.sample(blocks, n)
