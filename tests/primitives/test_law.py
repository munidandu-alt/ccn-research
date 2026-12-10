from collections import Counter
from dataclasses import replace
from pathlib import Path

import pytest

from ccn.engine import Engine, Packet, RunStatus
from ccn.primitives.ev import Ev
from ccn.primitives.law import (
    ACCEPTED, DEFAULT_EVIDENCE_POLICY, EvidencePolicy, INCONSISTENT, REJECTED, RETRACTED, acceptance_status,
    evaluate_associativity, update_law_record,
)
from ccn.primitives.signals import SignalKind, encode_law_observation
from experiments.worlds_m12 import REGIMES, WORLDS, observations, split, world
from conftest import OverflowSource, ProbeCell, primitive_engine


def supports(rows):
    counts = Counter((a, b, value) for a, b, value in rows)
    return tuple((*key, count) for key, count in sorted(counts.items()))


def _stat(values):
    return f"{min(values)}/{sum(values) / len(values):.1f}/{max(values)}"


def _table_cell(records, mode):
    checks_name = "strict_checks" if mode == "strict" else "checks"
    independent_name = (
        "strict_independent_checks" if mode == "strict"
        else "independent_checks"
    )
    return (
        f"{_stat([len(getattr(row, checks_name)) for row in records])}; "
        f"{_stat([len(getattr(row, independent_name)) for row in records])}"
    )


def _metrics(rows, mode):
    return evaluate_associativity(supports(rows), domain_size=8, mode=mode)


def test_premise_determined_relaxed_check_is_not_counted():
    # f(0,1)=f(1,1)=1 makes K3=K2 and K4=K1, so the
    # comparison is already fixed by the premises.
    result = evaluate_associativity(
        ((0, 1, 1, 1), (1, 1, 1, 1)), domain_size=2, mode="clean",
    )
    assert result.checks == ()
    assert result.independent_checks == ()


def test_evidence_policy_field_changes_digest_and_is_recorded():
    policy = DEFAULT_EVIDENCE_POLICY
    changed = replace(policy, clean_min_independent_checks=4)
    assert changed.digest != policy.digest
    assert isinstance(policy, EvidencePolicy)
    record = update_law_record(
        None, (), mode="clean", domain_size=2, policy=changed,
    )
    assert record.policy == changed
    assert record.policy_digest == changed.digest
    assert record.law_id == "ASSOCIATIVITY"
    assert record.candidates_considered == 1
    assert type(record).from_state(record.to_state()) == record


def test_one_clean_violation_rejects_the_law():
    # For (0,0,1), the two sides are f(1,1)=0 and f(0,0)=1.
    result = evaluate_associativity(
        ((0, 0, 1, 1), (0, 1, 0, 1), (1, 1, 0, 1)),
        domain_size=2, mode="clean",
    )
    assert result.violations >= 1
    assert acceptance_status("clean", 1, 0, 1) == REJECTED
    assert acceptance_status("clean", len(result.checks),
                             result.independent_zero_violations,
                             result.violations) == REJECTED


@pytest.mark.parametrize("violations,expected", [(1, ACCEPTED), (2, REJECTED)])
def test_noisy_floor_five_percent_boundary(violations, expected):
    assert acceptance_status("noisy", 20, 3, violations) == expected


def test_noisy_resolution_threshold_scales_with_retained_repeats():
    unresolved = evaluate_associativity(
        ((0, 0, 0, 17), (0, 0, 1, 15)), domain_size=2, mode="noisy",
    )
    resolved = evaluate_associativity(
        ((0, 0, 0, 20), (0, 0, 1, 12)), domain_size=2, mode="noisy",
    )
    assert (0, 0, 0) not in unresolved.resolved_facts
    assert (0, 0, 0) in resolved.resolved_facts


@pytest.mark.parametrize("seed", range(10))
@pytest.mark.parametrize("regime", (32, 56, 64))
def test_noisy_r_world_rejects_excess_violations_before_independence_gate(seed, regime):
    table = world("R", seed)
    train, _ = split(table, seed, regime)
    noisy_rows = observations(train, seed, noise=0.2)
    record = update_law_record(
        None, supports(noisy_rows), mode="noisy", domain_size=8,
    )
    eligible = len(record.checks)
    if eligible >= 20:
        assert record.status == REJECTED
    else:
        assert record.status == "PENDING"


def _learn_feedback(engine, facts):
    if not engine._episode_active:
        engine.begin_episode()
    engine.end_episode([
        Packet(None, "ev", SignalKind.LAW_OBSERVATION.value,
               encode_law_observation(a, b, value, support))
        for a, b, value, support in facts
    ])
    result = engine.run_until_quiescent()
    assert result.status is RunStatus.QUIESCENT


def test_ev_law_record_retraction_increments_version():
    # This partial left-projection table supports five independent clean checks.
    # The later (0,0)->1 fact creates a visible associativity violation.
    observed_keys = (
        (0, 2), (0, 6), (1, 0), (1, 5), (2, 0), (2, 2), (2, 3), (2, 6),
        (3, 1), (3, 2), (3, 6), (3, 7), (4, 0), (4, 5), (4, 7), (5, 6),
        (6, 0), (6, 1), (6, 2), (6, 5), (7, 0), (7, 1),
    )
    evaluator = Ev("ev", law_mode="clean", law_domain_size=8)
    engine = primitive_engine(
        [evaluator], [(None, "ev", SignalKind.LAW_OBSERVATION.value)],
    )
    _learn_feedback(engine, tuple((a, b, a, 1) for a, b in observed_keys))
    accepted = evaluator.get_law_record(engine.persistent_state("ev"))
    assert accepted is not None and accepted.status == ACCEPTED
    assert len(accepted.independent_triples) >= 3

    _learn_feedback(engine, ((0, 0, 1, 1),))
    retracted = evaluator.get_law_record(engine.persistent_state("ev"))
    assert retracted is not None and retracted.status == RETRACTED
    assert retracted.version == accepted.version + 1
    assert retracted.retractions == 1
    assert retracted.violations > 0

    # Adding the original value makes (0, 0) conflicting and can remove that
    # violating check. The terminal retraction must not be undone.
    _learn_feedback(engine, ((0, 0, 0, 1),))
    still_retracted = evaluator.get_law_record(engine.persistent_state("ev"))
    assert still_retracted.status == RETRACTED
    assert still_retracted.version == retracted.version + 1
    assert (0, 0) in still_retracted.conflicting_keys


def test_clean_conflicting_key_is_inconsistent_and_noop_does_not_version():
    record = update_law_record(
        None, ((0, 0, 0, 1), (0, 0, 1, 1)), mode="clean", domain_size=2,
    )
    assert record.status == INCONSISTENT
    assert record.conflicting_keys == ((0, 0),)
    assert update_law_record(
        record, (), mode="clean", domain_size=2,
    ) is record


def test_noisy_terminal_retraction_cannot_be_reaccepted_in_same_run():
    evaluator = Ev("ev", law_mode="noisy", law_domain_size=8)
    engine = primitive_engine(
        [evaluator], [(None, "ev", SignalKind.LAW_OBSERVATION.value)],
    )
    correct = tuple((a, b, a, 16) for a in range(8) for b in range(8))
    _learn_feedback(engine, correct)
    accepted = evaluator.get_law_record(engine.persistent_state("ev"))
    assert accepted.status == ACCEPTED
    assert len(accepted.checks) >= 20

    # Equal conflicting support makes every key unresolved, retracting the
    # previously accepted law. More correct support resolves them again, but
    # terminal decisions cannot be reversed within this engine run.
    contradictory = tuple((a, b, (a + 1) % 8, 16) for a in range(8) for b in range(8))
    _learn_feedback(engine, contradictory)
    retracted = evaluator.get_law_record(engine.persistent_state("ev"))
    assert retracted.status == RETRACTED
    assert len(retracted.conflicting_keys) == 64

    reinforcement = tuple((a, b, a, 64) for a in range(8) for b in range(8))
    _learn_feedback(engine, reinforcement)
    remains_retracted = evaluator.get_law_record(engine.persistent_state("ev"))
    assert remains_retracted.status == RETRACTED
    assert remains_retracted.version > retracted.version
    assert len(remains_retracted.checks) >= 20


def test_incomplete_law_feedback_is_dropped_and_counted():
    evaluator = Ev("ev", output_target="sink", law_mode="clean", law_domain_size=2)
    source = OverflowSource(
        "source", "ev", kind=SignalKind.LAW_OBSERVATION.value,
    )
    sink = ProbeCell("sink")
    engine = primitive_engine(
        [source, evaluator, sink],
        [(None, "source", "start"),
         (None, "ev", SignalKind.LAW_OBSERVATION.value),
         ("source", "ev", SignalKind.LAW_OBSERVATION.value)],
        mailbox_capacity=1,
    )
    engine.inject("source", "start")
    activity = engine.run_until_quiescent()
    assert activity.status is RunStatus.INCOMPLETE
    assert engine.episode_incomplete

    engine.end_episode([Packet(
        None, "ev", SignalKind.LAW_OBSERVATION.value,
        encode_law_observation(0, 1, 0),
    )])
    feedback = engine.run_until_quiescent()
    assert feedback.status is RunStatus.INCOMPLETE
    record = evaluator.get_law_record(engine.persistent_state("ev"))
    assert record.incomplete_feedback_drops == 1
    assert record.fact_supports == ()


def test_law_observation_codec_round_trips_support():
    assert encode_law_observation(2, 4, 1, 13) == (2, 4, 1, 13)


def test_ev_accumulates_each_law_observation_support_once_across_episodes():
    evaluator = Ev("ev", law_mode="noisy", law_domain_size=2)
    engine = primitive_engine(
        [evaluator], [(None, "ev", SignalKind.LAW_OBSERVATION.value)],
    )
    _learn_feedback(engine, ((0, 0, 0, 8),))
    first = evaluator.get_law_record(engine.persistent_state("ev"))
    assert first.fact_supports == ((0, 0, 0, 8),)

    _learn_feedback(engine, ((0, 0, 0, 2),))
    second = evaluator.get_law_record(engine.persistent_state("ev"))
    assert second.fact_supports == ((0, 0, 0, 10),)


def test_m5_plan_count_table_matches_seeded_world_splits():
    repo_root = Path(__file__).resolve().parents[2]
    plan = (repo_root / "docs" / "M5_PLAN.md").read_text(encoding="utf-8-sig")
    plan_rows = {}
    for line in plan.splitlines():
        if not line.startswith("| "):
            continue
        columns = [column.strip() for column in line.strip().strip("|").split("|")]
        if len(columns) == 6 and columns[0].isdigit():
            plan_rows[(int(columns[0]), columns[1])] = columns[2:]

    assert len(plan_rows) == len(REGIMES) * len(WORLDS)
    for regime in REGIMES:
        for kind in WORLDS:
            per_mode = {"clean": [], "noisy": []}
            for seed in range(10):
                table = world(kind, seed)
                train, _ = split(table, seed, regime)
                for mode, noise in (("clean", 0.0), ("noisy", 0.2)):
                    rows = observations(train, seed, noise=noise)
                    per_mode[mode].append(_metrics(rows, mode))
            expected = [
                _table_cell(per_mode["clean"], "strict"),
                _table_cell(per_mode["clean"], "relaxed"),
                _table_cell(per_mode["noisy"], "strict"),
                _table_cell(per_mode["noisy"], "relaxed"),
            ]
            assert plan_rows[(regime, kind)] == expected
