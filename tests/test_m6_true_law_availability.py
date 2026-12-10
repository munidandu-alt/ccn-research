import pytest

from ccn.primitives.hypothesis import ConstantLaw, M6_CANDIDATES
from experiments.m6_true_law_availability import (
    REGIMES, SEED_COUNT, SEED_START, WORLDS, _collect_rows, conditions,
    evaluate_law_checks, load_frozen_k_table,
)
from experiments.m6_structured_nulls import law_holds
from experiments.worlds_m12 import world


def test_availability_matrix_is_registered_and_uses_reserved_seeds():
    assert WORLDS == ("D4", "C8", "Q8", "Z2^3", "S")
    assert REGIMES == (16, 24, 32, 48, 56, 64)
    assert tuple(conditions()) == (
        (16, 0.0, "clean"), (24, 0.0, "clean"), (32, 0.0, "clean"),
        (48, 0.0, "clean"), (56, 0.0, "clean"), (64, 0.0, "clean"),
        (32, 0.20, "noisy"), (56, 0.20, "noisy"), (64, 0.20, "noisy"),
    )
    assert SEED_START == 5_000_000
    assert SEED_COUNT == 1_000


def test_availability_loader_uses_the_frozen_archived_thresholds():
    table = load_frozen_k_table()
    assert tuple(law_id for law_id, _k in table.entries) == tuple(
        candidate.law_id for candidate in M6_CANDIDATES
    )
    assert table.calibration_digest == (
        "16885c2e9795e82b7677289d5ca887c8b2f5e53bf845a3443107f74e576b5d53"
    )
    assert table.digest == (
        "de16585b4bf7aba070771c4351849713d69fcbdf0bb852d2240667088a5219a9"
    )


def test_acceptance_requires_enough_independent_checks_and_zero_violations():
    candidate = ConstantLaw(0)
    facts = {(a, b): 0 for a, b in ((0, 0), (0, 1), (1, 0), (1, 1))}
    total, independent, violations, accepted = evaluate_law_checks(candidate, facts, 4)
    assert total == independent == 4
    assert violations == 0
    assert accepted

    facts[(1, 1)] = 2
    total, independent, violations, accepted = evaluate_law_checks(candidate, facts, 4)
    assert total == independent == 4
    assert violations == 1
    assert not accepted


def test_availability_smoke_reports_only_ground_truth_laws_and_blocks_old_seeds():
    thresholds = load_frozen_k_table()
    rows = _collect_rows(
        thresholds, seed_start=SEED_START, seed_count=1, world_names=("D4",),
        condition_rows=((64, 0.0, "clean"),),
    )
    assert rows
    assert all(row["world"] == "D4" for row in rows)
    assert all(row["cases"] == 1 for row in rows)
    assert any(row["law_id"] == "ASSOCIATIVITY" for row in rows)
    table = world("D4", SEED_START)
    candidates = {candidate.law_id: candidate for candidate in M6_CANDIDATES}
    assert all(law_holds(table, candidates[row["law_id"]]) for row in rows)
    assert not any(row["law_id"] == "COMMUTATIVITY" for row in rows)
    assert all(row["seed_start"] == SEED_START for row in rows)
    with pytest.raises(ValueError, match="5,000,000–5,000,999"):
        _collect_rows(
            thresholds, seed_start=0, seed_count=10, world_names=("D4",),
            condition_rows=((64, 0.0, "clean"),),
        )
