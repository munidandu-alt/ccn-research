import pytest
import csv

from ccn.primitives.hypothesis import M6_CANDIDATES, CommutativityLaw
from ccn.primitives.hypothesis import AssociativityLaw, independent_checks
from experiments.experiment_006_m6_calibration import (
    CALIBRATION_ATTEMPT_CAP, CALIBRATION_INITIAL_RANGE_STOP,
    CALIBRATION_RUNS, CALIBRATION_SEED_START,
    _candidate_is_detectable, _family_false_acceptance_strata,
    _run_source_main, _write_csv, merge_source_results,
)
from experiments.m6_structured_nulls import (
    law_holds, structured_null_sources,
)
from experiments.worlds_m12 import split
from ccn.primitives.m6_law import CalibrationCell, FrozenKTable


@pytest.mark.parametrize("candidate", M6_CANDIDATES)
def test_each_structured_null_is_deterministic_near_law_and_target_false(candidate):
    sources = structured_null_sources(candidate)
    assert sources
    for source in sources:
        generated = source.generate(candidate, seed=12_345)
        repeated = source.generate(candidate, seed=12_345)
        table = generated.as_mapping()
        parent = generated.parent_mapping()

        assert len(table) == 64
        assert generated == repeated
        assert not law_holds(table, candidate)

        if source.family == "nonabelian-relabel":
            assert generated.changed_keys == ()
            passing = sum(table[(a, b)] == table[(b, a)]
                          for a in range(8) for b in range(a + 1, 8))
            assert 0.5 <= passing / 28 < 1.0
        else:
            assert law_holds(parent, candidate)
            assert len(generated.changed_keys) == source.mutation_count
            assert sum(table[key] != parent[key] for key in table) == source.mutation_count


def test_commutativity_structured_nulls_are_relabelled_nonabelian_groups():
    sources = structured_null_sources(CommutativityLaw())
    assert tuple(source.source_id for source in sources) == (
        "nonabelian-relabel:D4", "nonabelian-relabel:Q8",
        "abelian-group-one-entry:C8", "abelian-group-one-entry:Z2^3",
    )


def test_abelian_commutativity_controls_mutate_exactly_one_group_entry():
    sources = structured_null_sources(CommutativityLaw())
    for source in sources[2:]:
        generated = source.generate(CommutativityLaw(), seed=19)
        assert source.mutation_count == 1
        assert len(generated.changed_keys) == 1
        assert law_holds(generated.parent_mapping(), CommutativityLaw())
        assert not law_holds(generated.as_mapping(), CommutativityLaw())


def test_registered_calibration_uses_disjoint_10000_seed_range():
    assert CALIBRATION_RUNS == 10_000
    assert (CALIBRATION_SEED_START, CALIBRATION_INITIAL_RANGE_STOP) == (12_000, 21_999)
    assert CALIBRATION_ATTEMPT_CAP == 400_000


def test_source_csv_row_records_capped_estimand(monkeypatch, tmp_path):
    import experiments.experiment_006_m6_calibration as calibration

    monkeypatch.setattr(calibration, "CLEAN_REGIMES", (4,))
    monkeypatch.setattr(calibration, "NOISY_REGIMES", ())
    monkeypatch.setattr(calibration, "CALIBRATION_RUNS", 2)
    monkeypatch.setattr(calibration, "CALIBRATION_ATTEMPT_CAP", 1)
    candidate = AssociativityLaw()
    source = next(
        source for source in structured_null_sources(candidate)
        if source.parameter == "C8"
    )
    _source_id, _cells, rows = _run_source_main((candidate, source))
    assert rows[0]["estimand"] == "per-attempt-capped"
    assert rows[0]["attempts"] == 1
    path = tmp_path / "condition.csv"
    _write_csv(path, list(rows))
    with path.open(newline="", encoding="utf-8") as stream:
        written = next(csv.DictReader(stream))
    assert written["estimand"] == "per-attempt-capped"


def test_commutativity_detectability_requires_both_sides_of_a_changed_key_check():
    target = AssociativityLaw()
    source = next(
        source for source in structured_null_sources(target)
        if source.family == "group-one-entry" and source.parameter == "C8"
    )
    generated = source.generate(target, seed=0)
    table = generated.as_mapping()
    changed = generated.changed_keys[0]
    facts = {changed: table[changed]}  # one orientation observed, reverse absent
    assert changed in facts
    assert (changed[1], changed[0]) not in facts
    assert not CommutativityLaw().enumerate_checks(facts, 8)
    assert not _candidate_is_detectable(
        CommutativityLaw(), generated.changed_keys, table, facts,
    )


def test_untouched_false_commutativity_acceptance_is_inductive_risk_not_fwer_hit():
    target = AssociativityLaw()
    source = next(
        source for source in structured_null_sources(target)
        if source.family == "group-one-entry" and source.parameter == "C8"
    )
    generated = source.generate(target, seed=0)
    table = generated.as_mapping()
    changed = generated.changed_keys[0]
    changed_unordered = frozenset(changed)
    facts = {changed: table[changed]}
    added_pairs = 0
    for a in range(8):
        for b in range(a + 1, 8):
            if frozenset((a, b)) == changed_unordered:
                continue
            facts[(a, b)] = table[(a, b)]
            facts[(b, a)] = table[(b, a)]
            added_pairs += 1
            if added_pairs == 4:
                break
        if added_pairs == 4:
            break

    commutativity = CommutativityLaw()
    checks = commutativity.enumerate_checks(facts, 8)
    assert len(independent_checks(checks)) == 4
    assert not law_holds(table, commutativity)
    values = {candidate.law_id: None for candidate in M6_CANDIDATES}
    values[commutativity.law_id] = 4
    thresholds = FrozenKTable.from_mapping(values, "test-calibration")
    any_detectable, detectable_hit, untouched_hit = _family_false_acceptance_strata(
        table, facts, generated.changed_keys, thresholds,
    )
    assert any_detectable
    assert not _candidate_is_detectable(
        commutativity, generated.changed_keys, table, facts,
    )
    assert not detectable_hit
    assert untouched_hit


def test_source_worker_merge_is_deterministic_and_canonical():
    first = (
        "z-source",
        (CalibrationCell("COMMUTATIVITY", "z-condition", (4,), (1,)),),
        ({"law_id": "COMMUTATIVITY", "condition_id": "z-condition"},),
    )
    second = (
        "a-source",
        (CalibrationCell("ASSOCIATIVITY", "a-condition", (5,), (0,)),),
        ({"law_id": "ASSOCIATIVITY", "condition_id": "a-condition"},),
    )
    forward = merge_source_results((first, second))
    reverse = merge_source_results((second, first))
    assert forward == reverse
    assert tuple(cell.law_id for cell in forward[0]) == (
        "ASSOCIATIVITY", "COMMUTATIVITY",
    )


@pytest.mark.parametrize("candidate,source_index", [
    (M6_CANDIDATES[11], 0),  # near-left projection, one changed key
    (M6_CANDIDATES[13], 0),  # near-constant zero, one changed key
])
@pytest.mark.parametrize("regime", [32, 48])
def test_mutation_location_is_independent_of_split_seed(candidate, source_index, regime):
    source = structured_null_sources(candidate)[source_index]
    seeds = range(2_000)
    seen = 0
    for seed in seeds:
        generated = source.generate(candidate, seed)
        training, _ = split(generated.as_mapping(), seed, regime)
        train_keys = {(a, b) for a, b, _value in training}
        seen += any(key in train_keys for key in generated.changed_keys)
    trials = len(seeds)
    expected = regime / 64
    standard_error = (expected * (1 - expected) / trials) ** 0.5
    observed = seen / trials
    assert abs(observed - expected) <= 4 * standard_error
