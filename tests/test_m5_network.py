from collections import Counter
from dataclasses import replace

import pytest

from ccn.primitives.law import (
    ACCEPTED, PENDING, REJECTED, RETRACTED, AssociativityCheck,
)
from ccn.primitives.signals import (
    LawGateStatus, SignalKind, decode_law_proof, encode_composition_proof,
    encode_law_backed, pair_key,
)
from ccn.types import PredictionStatus as S
from experiments.m5_network import M5CCNMicroBenchmark
from experiments.worlds_m12 import split, world


LEFT_PROJECTION_KEYS = (
    (0, 2), (0, 6), (1, 0), (1, 5), (2, 0), (2, 2), (2, 3), (2, 6),
    (3, 1), (3, 2), (3, 6), (3, 7), (4, 0), (4, 5), (4, 7), (5, 6),
    (6, 0), (6, 1), (6, 2), (6, 5), (7, 0), (7, 1),
)


def test_m5_cells_receive_only_presented_training_facts_and_sync_accepted_law():
    training_rows = tuple((a, b, a) for a, b in LEFT_PROJECTION_KEYS)
    model = M5CCNMicroBenchmark.new_case(law_mode="clean")
    model.fit(training_rows)

    expected = Counter(training_rows)
    expected_supports = tuple((*key, count) for key, count in sorted(expected.items()))
    assert model.law_record.status == ACCEPTED
    assert model.law_record.fact_supports == expected_supports
    version = model.law_record.version
    for lane in range(3):
        assert model.engine.transient_state(f"gt{lane}")[2:4] == (
            version, int(LawGateStatus.ACCEPTED),
        )


def test_heldout_pair_before_law_threshold_is_unknown():
    table = world("D4", 0)
    seen, heldout = split(table, 0, 4)
    training_rows = tuple((a, b, value) for a, b, value in seen)
    model = M5CCNMicroBenchmark.new_case(law_mode="clean")
    model.fit(training_rows)

    assert model.law_record.status == PENDING
    prediction = model.predict_pair(*heldout[0][:2])
    assert prediction.status is S.UNKNOWN
    assert prediction.predicate is None


def test_m5_m1_chain_adapter_queries_each_pair_through_network():
    model = M5CCNMicroBenchmark.new_case(law_mode="clean")
    model.fit(((1, 2, 3), (3, 4, 5)))

    prediction = model.predict_chain(1, 2, 4)

    assert prediction.status is S.ANSWER
    assert prediction.predicate == 5


@pytest.mark.parametrize("case", ["pending", "rejected"])
def test_nonaccepted_law_abstains_before_store_broadcast(case):
    if case == "pending":
        rows = tuple((a, b, value) for (a, b), value in
                     list(world("D4", 0).items())[:4])
        expected_status = PENDING
    else:
        rows = tuple((a, b, value) for (a, b), value in world("R", 0).items()
                     if (a, b) != (7, 7))
        expected_status = REJECTED

    model = M5CCNMicroBenchmark.new_case(law_mode="clean")
    model.fit(rows)
    assert model.law_record.status == expected_status
    result = model.predict_pair(7, 7)
    assert result.status is S.UNKNOWN
    abstention_ops = model.operations

    broadcast_model = M5CCNMicroBenchmark.new_case(law_mode="clean")
    broadcast_model.fit(rows)
    engine = broadcast_model.engine
    for store_id in range(8):
        engine.inject(f"st{store_id}", SignalKind.FACT_QUERY.value)
    _, broadcast_ops, _, _ = broadcast_model._drive()
    assert abstention_ops < broadcast_ops


def test_law_completion_ambiguous_abstains():
    model = M5CCNMicroBenchmark.new_case(law_mode="clean")
    model.fit(tuple((a, b, a) for a, b in LEFT_PROJECTION_KEYS))

    prediction = model.predict_pair(0, 4)

    assert prediction.status is S.AMBIGUOUS
    assert prediction.predicate is None


def test_accepted_candidate_with_no_associative_completion_is_inconsistent():
    model = M5CCNMicroBenchmark.new_case(law_mode="clean")
    model.fit(tuple((a, b, a) for a, b in LEFT_PROJECTION_KEYS) + ((0, 4, 1),))
    assert model.law_record.status == ACCEPTED
    assert model.law_record.violations == 0

    prediction = model.predict_pair(0, 0)

    assert prediction.status is S.INCONSISTENT
    assert prediction.predicate is None


def test_forged_law_backed_composition_from_gt_cannot_answer():
    model = M5CCNMicroBenchmark.new_case(law_mode="clean")
    model.fit(tuple((a, b, a) for a, b in LEFT_PROJECTION_KEYS))
    version = model.law_record.version

    model.engine.inject(
        "gt0", SignalKind.LAW_BACKED.value,
        encode_law_backed(
            version, SignalKind.COMPOSITION.value,
            encode_composition_proof((99,), ()),
        ),
    )
    assert model.engine.run_until_quiescent().status.name == "QUIESCENT"
    model.engine.inject("ev0", SignalKind.EVALUATE.value, (0, 63))
    assert model.engine.run_until_quiescent().status.name == "QUIESCENT"
    outcome = next(record for record in reversed(model.engine.transient_state("m4-result"))
                   if record[2] == "ev0")

    assert outcome[0] != SignalKind.ANSWER.value
    assert outcome[1] != (1, 99)


def test_noisy_law_proof_citing_excluded_fact_is_rejected_by_ev():
    model = M5CCNMicroBenchmark.new_case(law_mode="noisy")
    model.fit(tuple((a, b, a) for a in range(8) for b in range(8)
                    for _ in range(16)))
    assert model.law_record.status == ACCEPTED

    # Capture a genuine, current Ev status in Gt, then introduce a later law
    # record revision that excludes a premise. The subsequent proof is
    # checked against Ev's live record even though the stale gate context
    # still permits the work item.
    engine = model.engine
    engine.inject("ev0", SignalKind.LAW_STATUS_REQUEST.value)
    assert model._drive()[0].status.name == "QUIESCENT"
    record = model.law_record
    violating = AssociativityCheck(
        (0, 1, 2), ((0, 2), (1, 0), (1, 2), (0, 1)), 0, 1,
    )
    revised = replace(record, mode="noisy", checks=record.checks + (violating,))
    engine._persistent_states["ev0"] = revised.to_state()

    for store_id in range(8):
        engine.inject(f"st{store_id}", SignalKind.FACT_QUERY.value)
    engine.inject("gt0", SignalKind.LAW_BACKED.value,
                  encode_law_backed(0, SignalKind.LAW_COMPLETE_REQUEST.value,
                                    (8, 7, 7)))
    assert model._drive()[0].status.name == "QUIESCENT"
    engine.inject("ev0", SignalKind.EVALUATE.value, (0, 63))
    assert model._drive()[0].status.name == "QUIESCENT"
    outcome = next(record for record in reversed(engine.transient_state("m4-result"))
                   if record[2] == "ev0")

    assert outcome[0] == SignalKind.UNKNOWN.value
    assert any(packet.kind == SignalKind.LAW_PROOF.value
               for record in engine.causal_log for packet in record.emitted)


def test_retraction_invalidates_real_law_backed_network_prediction():
    model = M5CCNMicroBenchmark.new_case(law_mode="clean")
    model.fit(tuple((a, b, a) for a, b in LEFT_PROJECTION_KEYS))
    assert model.law_record.status == ACCEPTED

    before = model.predict_pair(7, 7)
    assert before.status is S.ANSWER
    assert before.predicate == 7
    proof_packet = next(packet for record in model.engine.causal_log
                        for packet in record.emitted
                        if packet.kind == SignalKind.LAW_PROOF.value)
    law_id, version, digest, value, premise_ids, trace = decode_law_proof(
        proof_packet.payload,
    )
    assert (law_id, version, digest, value) == (
        model.law_record.law_id, model.law_record.version,
        model.law_record.policy_digest, 7,
    )
    assert premise_ids
    assert tuple(candidate for candidate, _, _ in trace) == tuple(range(8))

    model.partial_fit(((0, 0, 1),))

    assert model.law_record.status == RETRACTED
    assert all(
        status != int(LawGateStatus.ACCEPTED)
        for _, status in (model.engine.transient_state(f"gt{lane}")[2:4]
                          for lane in range(3))
    )
    after = model.predict_pair(7, 7)
    assert after.status in (S.INCONSISTENT, S.UNKNOWN)
    assert after.predicate is None


def test_law_completion_budget_exhaustion_does_not_return_partial_answer():
    model = M5CCNMicroBenchmark.new_case(law_mode="clean")
    model.fit(tuple((a, b, a) for a, b in LEFT_PROJECTION_KEYS))
    model.operation_budget = 100
    model.engine.operation_budget = 100

    prediction = model.predict_pair(7, 7)

    assert prediction.status is S.BUDGET_EXHAUSTED
    assert prediction.predicate is None


def test_rejected_case_record_cannot_reach_next_fresh_case():
    first = M5CCNMicroBenchmark.new_case(law_mode="clean")
    first.fit(tuple((a, b, value) for (a, b), value in world("R", 0).items()))
    assert first.law_record.status == REJECTED
    assert first.engine.transient_state("gt0")[3] == int(LawGateStatus.REJECTED)

    second = M5CCNMicroBenchmark.new_case(law_mode="clean")
    second.fit(((0, 1, 0),))
    assert second is not first
    assert second.engine is not first.engine
    assert second.law_record.status == PENDING
    assert second.engine.transient_state("gt0")[2:4] == (
        second.law_record.version, int(LawGateStatus.UNAVAILABLE),
    )


def test_noisy_evidence_requires_exactly_sixteen_repeats_per_pair():
    model = M5CCNMicroBenchmark.new_case(law_mode="noisy")
    with pytest.raises(ValueError, match="exactly 16 observations per pair"):
        model.fit(((2, 3, 2),) * 15)

    model = M5CCNMicroBenchmark.new_case(law_mode="noisy")
    model.fit(((2, 3, 2),) * 16)
    assert model.law_record.fact_supports == ((2, 3, 2, 16),)
    assert model.law_record.status == PENDING


def test_noisy_completion_excludes_store_majority_below_law_resolution_threshold():
    rows = []
    for a in range(8):
        for b in range(8):
            if (a, b) == (7, 7):
                continue
            if (a, b) == (0, 2):
                rows.extend([(a, b, 0)] * 7 + [(a, b, 1)] * 6 + [(a, b, 2)] * 3)
            else:
                rows.extend([(a, b, a)] * 16)

    model = M5CCNMicroBenchmark.new_case(law_mode="noisy")
    model.fit(tuple(rows))
    assert model.law_record.status == ACCEPTED
    assert (0, 2, 0) not in model.law_record.resolved_facts

    prediction = model.predict_pair(7, 7)
    assert prediction.status is S.ANSWER
    assert prediction.predicate == 7
    key = pair_key(0, 2, 8)
    assert not any(
        packet.kind == SignalKind.FACT.value and packet.payload == (key, 0)
        and packet.source == "st2"
        for record in model.engine.causal_log for packet in record.emitted
    )
