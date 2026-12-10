from dataclasses import FrozenInstanceError

import pytest

from ccn.primitives.hypothesis import (
    M6_CANDIDATES, AssociativityLaw, IdentityLaw, IdempotenceLaw,
)
from ccn.primitives.law import ACCEPTED, INCONSISTENT, PENDING, REJECTED, RETRACTED
from ccn.primitives.m6_law import (
    M6_PER_LAW_ALPHA, CalibrationCell, CandidateLawRecord, FrozenKTable,
    clopper_pearson_upper, select_k_l_table, update_candidate_record,
)


def _thresholds(k_l=4):
    return FrozenKTable.from_mapping(
        {candidate.law_id: k_l for candidate in M6_CANDIDATES},
        "synthetic-calibration",
    )


def _table_supports(operation, count=1):
    return tuple((a, b, operation(a, b), count)
                 for a in range(8) for b in range(8))


def _addition_supports(count=1):
    return _table_supports(lambda a, b: (a + b) % 8, count)


def test_frozen_k_table_is_complete_immutable_and_enforces_four_check_floor():
    table = _thresholds()
    assert len(table.entries) == 21
    assert table.get("ASSOCIATIVITY") == 4
    assert len(table.digest) == 64
    with pytest.raises(FrozenInstanceError):
        table.entries = ()
    too_low = {candidate.law_id: 4 for candidate in M6_CANDIDATES}
    too_low["ASSOCIATIVITY"] = 3
    with pytest.raises(ValueError):
        FrozenKTable.from_mapping(too_low, "calibration")


def test_candidate_record_clean_zero_violation_acceptance_and_state_round_trip():
    candidate = AssociativityLaw()
    record = update_candidate_record(
        None, _addition_supports(), candidate=candidate, mode="clean",
        domain_size=8, threshold_table=_thresholds(),
    )
    assert record.status == ACCEPTED
    assert record.k_l == 4
    assert record.independent_count >= 4
    assert CandidateLawRecord.from_state(record.to_state()) == record
    assert update_candidate_record(
        record, (), candidate=candidate, mode="clean", domain_size=8,
        threshold_table=_thresholds(),
    ) is record


def test_clean_counterexample_rejects_and_terminal_rejection_cannot_revive():
    candidate = AssociativityLaw()
    false_table = _table_supports(lambda a, b: (a * 7 + b * 3 + a * b) % 8)
    record = update_candidate_record(
        None, false_table, candidate=candidate, mode="clean", domain_size=8,
        threshold_table=_thresholds(),
    )
    assert record.status == REJECTED
    revived = update_candidate_record(
        record, _addition_supports(), candidate=candidate, mode="clean",
        domain_size=8, threshold_table=_thresholds(),
    )
    assert revived.status == REJECTED


def test_clean_conflict_is_inconsistent_and_terminal():
    candidate = AssociativityLaw()
    accepted = update_candidate_record(
        None, _addition_supports(), candidate=candidate, mode="clean",
        domain_size=8, threshold_table=_thresholds(),
    )
    conflict = update_candidate_record(
        accepted, ((0, 0, 1, 1),), candidate=candidate, mode="clean",
        domain_size=8, threshold_table=_thresholds(),
    )
    assert conflict.status == INCONSISTENT
    assert conflict.conflicting_keys == ((0, 0),)
    unchanged_status = update_candidate_record(
        conflict, _addition_supports(), candidate=candidate, mode="clean",
        domain_size=8, threshold_table=_thresholds(),
    )
    assert unchanged_status.status == INCONSISTENT


def test_noisy_counterevidence_retracts_accepted_record_and_never_reaccepts():
    candidate = AssociativityLaw()
    table = _thresholds()
    accepted = update_candidate_record(
        None, _addition_supports(16), candidate=candidate, mode="noisy",
        domain_size=8, threshold_table=table,
    )
    assert accepted.status == ACCEPTED
    retracted = update_candidate_record(
        accepted, ((0, 0, 1, 40),), candidate=candidate, mode="noisy",
        domain_size=8, threshold_table=table,
    )
    assert retracted.status == RETRACTED
    assert retracted.retractions == 1
    reinforced = update_candidate_record(
        retracted, ((0, 0, 0, 100),), candidate=candidate, mode="noisy",
        domain_size=8, threshold_table=table,
    )
    assert reinforced.status == RETRACTED


def test_noisy_mode_uses_zero_violation_rule():
    candidate = AssociativityLaw()
    record = update_candidate_record(
        None, _table_supports(lambda a, b: (a * 7 + b * 3 + a * b) % 8, 16),
        candidate=candidate, mode="noisy", domain_size=8,
        threshold_table=_thresholds(),
    )
    assert record.violations > 0
    assert record.status == REJECTED


def test_k_floor_blocks_acceptance_and_nonaccepting_law_threshold_stays_pending():
    candidate = IdempotenceLaw()
    supports = tuple((x, x, x, 1) for x in range(3))
    record = update_candidate_record(
        None, supports, candidate=candidate, mode="clean", domain_size=8,
        threshold_table=_thresholds(),
    )
    assert record.independent_count == 3
    assert record.status == PENDING

    identity = IdentityLaw(7)
    disabled = FrozenKTable.from_mapping(
        {law_id: (None if law_id == identity.law_id else 4)
         for law_id, _ in _thresholds().entries},
        "synthetic-nonaccepting",
    )
    full = _table_supports(lambda a, b: (a + b - 7) % 8)
    pending = update_candidate_record(
        None, full, candidate=identity, mode="clean", domain_size=8,
        threshold_table=disabled,
    )
    assert pending.independent_count >= 4
    assert pending.status == PENDING


def test_a_record_cannot_be_reused_for_a_different_law_id():
    table = _thresholds()
    associative = update_candidate_record(
        None, _addition_supports(), candidate=AssociativityLaw(), mode="clean",
        domain_size=8, threshold_table=table,
    )
    fresh_identity = update_candidate_record(
        None, _addition_supports(), candidate=IdentityLaw(0), mode="clean",
        domain_size=8, threshold_table=table,
    )
    assert associative.status == ACCEPTED
    assert fresh_identity.status == ACCEPTED
    assert fresh_identity.version == 1
    with pytest.raises(ValueError, match="different candidate"):
        update_candidate_record(
            associative, _addition_supports(), candidate=IdentityLaw(0),
            mode="clean", domain_size=8, threshold_table=table,
        )


def test_clopper_pearson_zero_hit_bounds_match_registered_calculation():
    assert clopper_pearson_upper(0, 2_000) == pytest.approx(0.001497, abs=1e-6)
    assert clopper_pearson_upper(0, 10_000) == pytest.approx(0.0002995, abs=1e-7)
    assert clopper_pearson_upper(1, 10_000) < 0.001


def test_k_l_selection_uses_smallest_passing_threshold_across_all_conditions():
    cells = []
    for candidate in M6_CANDIDATES:
        if candidate.law_id == "ASSOCIATIVITY":
            counts, violations = (4, 4, 4, 4, 5), (0, 0, 0, 0, 1)
        else:
            counts, violations = (5, 5, 5, 5, 5), (1, 1, 1, 1, 1)
        cells.append(CalibrationCell(
            candidate.law_id, "synthetic-null", counts, violations,
        ))
    thresholds = select_k_l_table(
        cells, minimum_runs=5, per_law_alpha=0.5,
    )
    assert thresholds.get("ASSOCIATIVITY") == 5
    assert thresholds.get("COMMUTATIVITY") == 4
    assert all(thresholds.get(candidate.law_id) == 4 for candidate in M6_CANDIDATES
               if candidate.law_id.startswith(("IDENTITY:", "IDEMPOTENCE",
                                                "PROJECTION:", "CONSTANT:")))
    assert len(thresholds.digest) == 64


def test_k_l_uses_only_detectable_trials_and_reports_separate_undetectable_outcomes():
    cells = []
    for candidate in M6_CANDIDATES:
        if candidate.law_id == "ASSOCIATIVITY":
            counts = (4, 4, 4, 4, 4, 4, 4, 4)
            violations = (1, 1, 1, 1, 0, 0, 0, 0)
        elif candidate.law_id.startswith(("IDENTITY:", "IDEMPOTENCE",
                                          "PROJECTION:", "CONSTANT:")):
            counts = (4, 4, 4, 4, 4, 4, 4, 4)
            violations = (1, 1, 1, 1, 0, 0, 0, 0)
        else:
            counts, violations = (5, 5, 5, 5), (1, 1, 1, 1)
        detectable = (
            (True,) * len(counts) if candidate.law_id == "COMMUTATIVITY"
            else (True,) * (len(counts) // 2) + (False,) * (len(counts) // 2)
        )
        cells.append(CalibrationCell(
            candidate.law_id, "detectability-control", counts, violations, detectable,
        ))
    thresholds = select_k_l_table(
        cells, minimum_runs=4, per_law_alpha=0.6,
    )
    assert thresholds.get("ASSOCIATIVITY") == 4


def test_k_l_selector_marks_insufficient_calibration_runs_nonaccepting():
    cells = tuple(CalibrationCell(
        candidate.law_id, "short", (4,), (0,),
    ) for candidate in M6_CANDIDATES)
    thresholds = select_k_l_table(cells, minimum_runs=10)
    assert all(thresholds.get(candidate.law_id) is None
               for candidate in M6_CANDIDATES)


@pytest.mark.parametrize("detectable_hits,expected_k", [(0, 4), (200, None)])
def test_capped_cell_uses_per_attempt_cp_fallback(detectable_hits, expected_k):
    attempts = 400_000
    detectable_runs = 500
    cells = []
    for candidate in M6_CANDIDATES:
        if candidate.law_id == "ASSOCIATIVITY":
            counts = (4,) * attempts
            violations = (
                (0,) * detectable_hits
                + (1,) * (detectable_runs - detectable_hits)
                + (0,) * (attempts - detectable_runs)
            )
            detectable = (True,) * detectable_runs + (False,) * (attempts - detectable_runs)
            cells.append(CalibrationCell(
                candidate.law_id, "capped", counts, violations, detectable,
                attempt_cap_reached=True,
            ))
        else:
            cells.append(CalibrationCell(
                candidate.law_id, "capped", (4,) * 10_000, (1,) * 10_000,
            ))
    thresholds = select_k_l_table(cells, minimum_runs=10_000)
    assert thresholds.get("ASSOCIATIVITY") == expected_k
    if detectable_hits:
        assert clopper_pearson_upper(detectable_hits, attempts) > M6_PER_LAW_ALPHA


def test_k_l_selector_marks_candidate_nonaccepting_when_no_attainable_k_passes():
    cells = []
    for candidate in M6_CANDIDATES:
        if candidate.law_id == "ASSOCIATIVITY":
            counts, violations = (4, 4, 4, 4, 4), (0, 0, 0, 0, 0)
        else:
            counts, violations = (5, 5, 5, 5, 5), (1, 1, 1, 1, 1)
        cells.append(CalibrationCell(
            candidate.law_id, "synthetic-null", counts, violations,
        ))
    thresholds = select_k_l_table(cells, minimum_runs=5, per_law_alpha=0.5)
    assert thresholds.get("ASSOCIATIVITY") is None
