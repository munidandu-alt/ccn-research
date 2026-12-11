"""Frozen Step 3a condition table and disjoint registered/dry seed blocks."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

from experiments.m7_constants import (
    CALIBRATION_SAMPLE_SIZES,
    CONDITION_FAMILIES,
    DECOY_RHOS,
    DRY_RUN_SEED_START,
    DRY_RUNS_PER_CONDITION,
    REGISTERED_CONDITION_SEED_START,
    RUNS_PER_CONDITION,
)


@dataclass(frozen=True)
class Condition:
    ordinal: int
    condition_id: str
    kind: str
    sample_size: int
    family: str = ""
    rho_label: str = ""
    rho_numerator: int = 0
    rho_denominator: int = 1
    registered_seed_start: int = 0
    registered_seed_end: int = 0
    dry_seed_start: int = 0
    dry_seed_end: int = 0


def build_conditions() -> tuple[Condition, ...]:
    specifications: list[tuple[str, str, int, str, str, int, int]] = []
    for kind in ("N1", "N2"):
        for n in CALIBRATION_SAMPLE_SIZES:
            specifications.append((f"{kind}_n{n}", kind, n, "", "", 0, 1))
    for family in CONDITION_FAMILIES:
        for rho_label, numerator, denominator in DECOY_RHOS:
            for n in CALIBRATION_SAMPLE_SIZES:
                condition_id = f"D_{family}_{rho_label}_n{n}"
                specifications.append((condition_id, "D", n, family, rho_label, numerator, denominator))
    for n in CALIBRATION_SAMPLE_SIZES:
        specifications.append((f"N3_n{n}", "N3", n, "", "", 0, 1))

    conditions: list[Condition] = []
    for ordinal, spec in enumerate(specifications):
        condition_id, kind, n, family, rho_label, rho_numerator, rho_denominator = spec
        registered_start = REGISTERED_CONDITION_SEED_START + ordinal * RUNS_PER_CONDITION
        dry_start = DRY_RUN_SEED_START + ordinal * DRY_RUNS_PER_CONDITION
        conditions.append(Condition(
            ordinal=ordinal,
            condition_id=condition_id,
            kind=kind,
            sample_size=n,
            family=family,
            rho_label=rho_label,
            rho_numerator=rho_numerator,
            rho_denominator=rho_denominator,
            registered_seed_start=registered_start,
            registered_seed_end=registered_start + RUNS_PER_CONDITION - 1,
            dry_seed_start=dry_start,
            dry_seed_end=dry_start + DRY_RUNS_PER_CONDITION - 1,
        ))
    return tuple(conditions)


def write_condition_table(path: Path, conditions: tuple[Condition, ...] | None = None) -> None:
    rows = conditions or build_conditions()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow((
            "ordinal", "condition_id", "kind", "family", "rho", "rho_numerator",
            "rho_denominator", "sample_size", "registered_runs", "registered_seed_start",
            "registered_seed_end", "dry_runs", "dry_seed_start", "dry_seed_end",
        ))
        for condition in rows:
            writer.writerow((
                condition.ordinal,
                condition.condition_id,
                condition.kind,
                condition.family,
                condition.rho_label,
                condition.rho_numerator,
                condition.rho_denominator,
                condition.sample_size,
                RUNS_PER_CONDITION,
                condition.registered_seed_start,
                condition.registered_seed_end,
                DRY_RUNS_PER_CONDITION,
                condition.dry_seed_start,
                condition.dry_seed_end,
            ))
