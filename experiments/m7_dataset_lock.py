"""Create the preregistered M7 HDFS_v1 dataset lock (no mining or modeling)."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import re
import zipfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Iterable, Mapping

from experiments.m7_constants import (
    ALLOWED_EVENT_WINDOWS,
    BLOCK_ID_PATTERN,
    DATA_ROOT,
    DEFAULT_OUTPUT_ROOT,
    EVENT_IDS,
    EVENT_ID_PATTERN,
    EXPECTED_ANOMALY_BLOCKS,
    EXPECTED_BLOCKS,
    EXPECTED_NORMAL_BLOCKS,
    EXPECTED_RAW_LINES,
    REPO_ROOT,
    ZENODO_ZIP_MD5,
)

EVENT_ID_RE = re.compile(EVENT_ID_PATTERN)
BLOCK_ID_RE = re.compile(BLOCK_ID_PATTERN)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def hash_zip_member(archive: zipfile.ZipFile, info: zipfile.ZipInfo) -> str:
    digest = hashlib.sha256()
    with archive.open(info, "r") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_labels(path: Path) -> dict[str, str]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != ["BlockId", "Label"]:
            raise ValueError(f"Unexpected label columns: {reader.fieldnames!r}")
        labels = {row["BlockId"]: row["Label"] for row in reader}
    return labels


def read_templates(path: Path) -> list[tuple[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != ["EventId", "EventTemplate"]:
            raise ValueError(f"Unexpected template columns: {reader.fieldnames!r}")
        templates = [(row["EventId"], row["EventTemplate"]) for row in reader]
    return templates


def compile_template_matcher(templates: Iterable[tuple[str, str]]) -> re.Pattern[str]:
    """Compile the committed template strings into an anchored event matcher."""
    branches: list[str] = []
    seen: set[str] = set()
    for event_id, template in templates:
        if not re.fullmatch(r"E\d+", event_id) or event_id in seen:
            raise ValueError(f"Invalid or duplicate event ID: {event_id!r}")
        seen.add(event_id)
        fragments = template.split("[*]")
        pattern = ".*?".join(re.escape(part) for part in fragments)
        branches.append(f"(?P<{event_id}>{pattern})")
    return re.compile("(?:" + "|".join(branches) + ")")


def read_event_traces(path: Path) -> dict[str, list[str]]:
    traces: dict[str, list[str]] = {}
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        required = {"BlockId", "Features"}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError(f"Event traces lack required columns: {reader.fieldnames!r}")
        for row in reader:
            block_id = row["BlockId"]
            if block_id in traces:
                raise ValueError(f"Duplicate block in Event_traces.csv: {block_id}")
            traces[block_id] = EVENT_ID_RE.findall(row["Features"])
    return traces


def event_statistics(
    traces: Mapping[str, list[str]],
    windows: Mapping[str, str],
    requested_windows: Iterable[str],
) -> dict[str, dict[str, dict[str, int]]]:
    """Return event block-frequency and occurrence totals; holdout is forbidden."""
    requested = tuple(requested_windows)
    forbidden = set(requested) - ALLOWED_EVENT_WINDOWS
    if forbidden:
        raise ValueError(f"Per-event statistics are forbidden for windows: {sorted(forbidden)}")
    result: dict[str, dict[str, dict[str, int]]] = {}
    for window in requested:
        block_frequency: Counter[str] = Counter()
        occurrence_count: Counter[str] = Counter()
        for block_id, sequence in traces.items():
            if windows.get(block_id) != window:
                continue
            counts = Counter(sequence)
            block_frequency.update(counts.keys())
            occurrence_count.update(counts)
        result[window] = {
            event_id: {
                "block_frequency": block_frequency[event_id],
                "occurrence_count": occurrence_count[event_id],
            }
            for event_id in EVENT_IDS
        }
    return result


def write_manifest(rows: Iterable[tuple[str, str]], path: Path) -> str:
    """Write the byte-stable gzip CSV manifest and return its SHA-256."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = io.StringIO(newline="")
    writer = csv.writer(text, lineterminator="\n")
    writer.writerow(("block_id", "window"))
    for block_id, window in sorted(rows, key=lambda row: row[0]):
        writer.writerow((block_id, window))
    payload = text.getvalue().encode("utf-8")
    with path.open("wb") as raw:
        with gzip.GzipFile(
            filename="", fileobj=raw, mode="wb", compresslevel=9, mtime=0
        ) as compressed:
            compressed.write(payload)
    return sha256_file(path)


def _window_for_position(position: int, cut1_position: int, cut2_position: int) -> str:
    if position < cut1_position:
        return "train"
    if position < cut2_position:
        return "calibration"
    return "holdout"


def _ordered_block_ids(first_seen: Mapping[str, int]) -> list[str]:
    return sorted(first_seen, key=lambda block_id: (first_seen[block_id], block_id))


def _parse_raw_log(
    raw_path: Path, matcher: re.Pattern[str]
) -> tuple[int, dict[str, int], dict[str, int], dict[str, list[str]], Counter[str]]:
    first_seen: dict[str, int] = {}
    last_seen: dict[str, int] = {}
    sequences: dict[str, list[str]] = defaultdict(list)
    unmatched_by_block: Counter[str] = Counter()
    line_count = 0
    with raw_path.open("r", encoding="utf-8", errors="replace", newline="") as stream:
        for line_count, raw_line in enumerate(stream, start=1):
            line = raw_line.rstrip("\r\n")
            block_ids = set(BLOCK_ID_RE.findall(line))
            for block_id in block_ids:
                first_seen.setdefault(block_id, line_count)
                last_seen[block_id] = line_count
            if not block_ids:
                continue
            match = matcher.fullmatch(line)
            if match is None:
                for block_id in block_ids:
                    unmatched_by_block[block_id] += 1
                continue
            event_id = match.lastgroup
            if event_id is None:
                raise AssertionError("Template matcher did not identify an event group")
            for block_id in block_ids:
                sequences[block_id].append(event_id)
    return line_count, first_seen, last_seen, sequences, unmatched_by_block


def _cross_boundary(
    first_seen: Mapping[str, int],
    last_seen: Mapping[str, int],
    boundary_block: str,
    boundary_line: int,
) -> dict[str, float | int]:
    # A block crosses when it starts earlier in the total order and has a raw line
    # on or after the boundary line. The denominator is the complete block set.
    before = [
        block_id
        for block_id, line in first_seen.items()
        if (line, block_id) < (boundary_line, boundary_block)
    ]
    crossing = sum(last_seen[block_id] >= boundary_line for block_id in before)
    total = len(first_seen)
    return {
        "crossing_blocks": crossing,
        "all_blocks": total,
        "fraction_of_all_blocks": crossing / total if total else 0.0,
        "starts_before_boundary": len(before),
        "fraction_of_pre_boundary_starts": crossing / len(before) if before else 0.0,
        "boundary_block_id": boundary_block,
        "boundary_first_seen_line": boundary_line,
    }


def run_lock(
    data_root: Path = DATA_ROOT,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
) -> dict[str, object]:
    extracted = data_root / "extracted"
    zip_path = data_root / "HDFS_v1.zip"
    raw_path = extracted / "HDFS.log"
    labels_path = extracted / "preprocessed" / "anomaly_label.csv"
    traces_path = extracted / "preprocessed" / "Event_traces.csv"
    templates_path = extracted / "preprocessed" / "HDFS.log_templates.csv"

    for required_path in (zip_path, raw_path, labels_path, traces_path, templates_path):
        if not required_path.is_file():
            raise FileNotFoundError(required_path)

    archive_digest = hashlib.sha256()
    archive_md5 = hashlib.md5()
    with zip_path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            archive_digest.update(chunk)
            archive_md5.update(chunk)

    members: list[dict[str, object]] = []
    with zipfile.ZipFile(zip_path) as archive:
        for info in archive.infolist():
            members.append({
                "name": info.filename,
                "uncompressed_size_bytes": info.file_size,
                "compressed_size_bytes": info.compress_size,
                "sha256": hash_zip_member(archive, info) if not info.is_dir() else hashlib.sha256(b"").hexdigest(),
                "is_directory": info.is_dir(),
            })
        archive_listing = [
            {"name": info.filename, "uncompressed_size_bytes": info.file_size,
             "compressed_size_bytes": info.compress_size}
            for info in archive.infolist()
        ]

    labels = read_labels(labels_path)
    templates = read_templates(templates_path)
    event_ids = [event_id for event_id, _ in templates]
    matcher = compile_template_matcher(templates)
    traces = read_event_traces(traces_path)
    line_count, first_seen, last_seen, raw_traces, unmatched_by_block = _parse_raw_log(raw_path, matcher)

    all_ids = set(labels) | set(traces) | set(first_seen)
    ordered_blocks = _ordered_block_ids(first_seen)
    normal_blocks = [block_id for block_id in ordered_blocks if labels.get(block_id) == "Normal"]
    n_normal = len(normal_blocks)
    if n_normal:
        cut1_block = normal_blocks[int(0.6 * n_normal)]
        cut2_block = normal_blocks[int(0.8 * n_normal)]
        cut1_position = ordered_blocks.index(cut1_block)
        cut2_position = ordered_blocks.index(cut2_block)
        windows = {
            block_id: _window_for_position(index, cut1_position, cut2_position)
            for index, block_id in enumerate(ordered_blocks)
        }
    else:
        cut1_block = cut2_block = ""
        cut1_position = cut2_position = 0
        windows = {}

    window_counts: dict[str, dict[str, int]] = {}
    for window in ("train", "calibration", "holdout"):
        window_counts[window] = {
            "normal": sum(windows.get(block_id) == window and labels.get(block_id) == "Normal" for block_id in all_ids),
            "anomalous": sum(windows.get(block_id) == window and labels.get(block_id) == "Anomaly" for block_id in all_ids),
        }

    categories: dict[str, dict[str, object]] = {
        window: defaultdict(lambda: {"count": 0, "block_ids": []})
        for window in ("train", "calibration")
    }
    holdout_mismatch_count = 0
    parity_agree = 0
    parity_mismatch = 0
    for block_id in sorted(all_ids):
        window = windows.get(block_id, "unassigned")
        raw_sequence = raw_traces.get(block_id, [])
        preprocessed_sequence = traces.get(block_id, [])
        block_categories: list[str] = []
        if block_id not in traces:
            block_categories.append("missing_preprocessed_block")
        if block_id not in first_seen:
            block_categories.append("missing_raw_block")
        if raw_sequence != preprocessed_sequence:
            block_categories.append("event_sequence_mismatch")
            if unmatched_by_block.get(block_id):
                block_categories.append("raw_line_without_template_match")
        if not block_categories:
            parity_agree += 1
            continue
        parity_mismatch += 1
        if window == "holdout":
            holdout_mismatch_count += 1
        elif window in categories:
            for category in sorted(set(block_categories)):
                entry = categories[window][category]
                entry["count"] += 1
                entry["block_ids"].append(block_id)

    # Only train and calibration are ever passed to the event-statistics writer.
    per_event = event_statistics(traces, windows, ("train", "calibration"))
    cut1_line = first_seen[cut1_block] if cut1_block else 0
    cut2_line = first_seen[cut2_block] if cut2_block else 0
    cross_boundaries = {
        "train_calibration": _cross_boundary(first_seen, last_seen, cut1_block, cut1_line),
        "calibration_holdout": _cross_boundary(first_seen, last_seen, cut2_block, cut2_line),
    }
    train_ids = [block_id for block_id, window in windows.items() if window == "train"]
    time_leakage = {
        "train_blocks_last_line_after_cut1": sum(last_seen[block_id] > cut1_line for block_id in train_ids),
        "train_blocks": len(train_ids),
        "fraction": (sum(last_seen[block_id] > cut1_line for block_id in train_ids) / len(train_ids)) if train_ids else 0.0,
    }

    label_counts = Counter(labels.values())
    checks = {
        "raw_line_count": {"observed": line_count, "expected": EXPECTED_RAW_LINES, "pass": line_count == EXPECTED_RAW_LINES},
        "block_id_count": {"observed": len(labels), "expected": EXPECTED_BLOCKS, "pass": len(labels) == EXPECTED_BLOCKS},
        "label_counts": {
            "observed": dict(sorted(label_counts.items())),
            "expected": {"Anomaly": EXPECTED_ANOMALY_BLOCKS, "Normal": EXPECTED_NORMAL_BLOCKS},
            "pass": label_counts == {"Anomaly": EXPECTED_ANOMALY_BLOCKS, "Normal": EXPECTED_NORMAL_BLOCKS},
        },
        "templates": {"observed": event_ids, "expected": list(EVENT_IDS), "pass": event_ids == list(EVENT_IDS)},
        "block_id_sets_match": {
            "labels_equals_raw_and_preprocessed": set(labels) == set(first_seen) == set(traces),
            "label_ids": len(labels), "raw_ids": len(first_seen), "preprocessed_ids": len(traces),
            "pass": set(labels) == set(first_seen) == set(traces),
        },
        "zenodo_zip_md5": {
            "observed": archive_md5.hexdigest(), "expected": ZENODO_ZIP_MD5,
            "pass": archive_md5.hexdigest() == ZENODO_ZIP_MD5,
        },
        "overall_parity": {
            "agree_blocks": parity_agree,
            "mismatch_blocks": parity_mismatch,
            "total_blocks": len(all_ids),
            "agreement_fraction": parity_agree / len(all_ids) if all_ids else 0.0,
            "minimum_fraction": 0.999,
            "pass": bool(all_ids) and parity_agree / len(all_ids) >= 0.999,
        },
    }
    checks_pass = all(bool(value["pass"]) for value in checks.values())

    output_root.mkdir(parents=True, exist_ok=True)
    manifest_path = output_root / "split_manifest.csv.gz"
    manifest_sha256 = write_manifest(windows.items(), manifest_path)
    source_files = {
        "HDFS_v1.zip": {"size_bytes": zip_path.stat().st_size, "sha256": archive_digest.hexdigest(), "md5": archive_md5.hexdigest()},
        "HDFS.log": {"size_bytes": raw_path.stat().st_size, "sha256": sha256_file(raw_path)},
        "anomaly_label.csv": {"size_bytes": labels_path.stat().st_size, "sha256": sha256_file(labels_path)},
        "Event_traces.csv": {"size_bytes": traces_path.stat().st_size, "sha256": sha256_file(traces_path)},
        "HDFS.log_templates.csv": {"size_bytes": templates_path.stat().st_size, "sha256": sha256_file(templates_path)},
    }
    lock: dict[str, object] = {
        "dataset": "Loghub HDFS_v1",
        "zenodo_record": "8196385",
        "zenodo_zip_md5": ZENODO_ZIP_MD5,
        "status": "PASS" if checks_pass else "FAIL",
        "checks": checks,
        "source_files": source_files,
        "zip_listing": archive_listing,
        "zip_members": members,
        "split": {
            "method": "label-informed block-start-order split; sort by (first_seen_line, block_id)",
            "normal_block_count": n_normal,
            "cut1_normal_index": int(0.6 * n_normal),
            "cut2_normal_index": int(0.8 * n_normal),
            "cut1_block_id": cut1_block,
            "cut2_block_id": cut2_block,
            "cut1_total_order_position": cut1_position,
            "cut2_total_order_position": cut2_position,
            "window_counts": window_counts,
            "cross_boundary": cross_boundaries,
            "train_time_leakage": time_leakage,
            "blocks_excluded": 0,
            "unassigned_blocks": len(all_ids - set(windows)),
        },
        "per_event_statistics": per_event,
        "parity": {
            "definition": "exact equality of the per-block event-ID sequence",
            "scope": "all blocks; holdout mismatch details are suppressed",
            "regex_source": "HDFS.log_templates.csv",
            "overall_agree_blocks": parity_agree,
            "overall_mismatch_blocks": parity_mismatch,
            "overall_blocks": len(all_ids),
            "holdout": {
                "agree_blocks": window_counts["holdout"]["normal"] + window_counts["holdout"]["anomalous"] - holdout_mismatch_count,
                "mismatch_blocks": holdout_mismatch_count,
                "total_blocks": window_counts["holdout"]["normal"] + window_counts["holdout"]["anomalous"],
            },
            "mismatch_categories_train_calibration_only": {
                window: {key: value for key, value in sorted(category_map.items())}
                for window, category_map in categories.items()
            },
        },
        "manifest": {
            "path": str(manifest_path.relative_to(REPO_ROOT)).replace("\\", "/") if manifest_path.is_relative_to(REPO_ROOT) else str(manifest_path),
            "sha256": manifest_sha256,
            "encoding": "UTF-8",
            "line_ending": "LF",
            "gzip_mtime": 0,
            "gzip_compresslevel": 9,
            "columns": ["block_id", "window"],
        },
    }
    lock_path = output_root / "dataset_lock.json"
    with lock_path.open("w", encoding="utf-8", newline="\n") as stream:
        json.dump(lock, stream, sort_keys=True, indent=2, ensure_ascii=False)
        stream.write("\n")
    return lock


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=DATA_ROOT)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    args = parser.parse_args()
    lock = run_lock(args.data_root, args.output_root)
    print(json.dumps({"status": lock["status"], "checks": lock["checks"]}, sort_keys=True, indent=2))
    return 0 if lock["status"] == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
