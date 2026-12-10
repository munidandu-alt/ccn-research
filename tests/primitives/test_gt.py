import pytest

from ccn.engine import Engine, Packet, RunStatus
from ccn.primitives.gt import Gt
from ccn.primitives.signals import (
    LawGateStatus, SignalErrorCode, SignalKind, encode_gate_request,
    encode_law_backed, encode_law_gate_update,
)
from conftest import OverflowSource, assert_no_world_generator_access, primitive_engine


def test_gt_opens_only_the_explicitly_allowed_kind(probe):
    gate = Gt("gt", "probe")
    engine = primitive_engine(
        [gate, probe],
        [(None, "gt", SignalKind.GATE_REQUEST.value),
         (None, "gt", SignalKind.RAW_ENTITY.value),
         (None, "gt", SignalKind.FACT.value)],
    )
    engine.inject("gt", SignalKind.GATE_REQUEST.value,
                  encode_gate_request(7, SignalKind.RAW_ENTITY.value))
    engine.inject("gt", SignalKind.RAW_ENTITY.value, (12,))
    engine.inject("gt", SignalKind.FACT.value, (1, 12))
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    observed = engine.transient_state("probe")
    assert any(p[2] == SignalKind.RAW_ENTITY.value and p[3] == (12,)
               for p in observed)
    assert any(p[2] == SignalKind.GATE_OPEN.value and p[3] == (7, 1)
               for p in observed)
    assert any(p[2] == SignalKind.GATE_CLOSED.value and p[3] == (7, 5)
               for p in observed)


def test_gt_rule_is_episode_local_and_absent_rule_holds_data(probe):
    gate = Gt("gt", "probe")
    engine = primitive_engine(
        [gate, probe],
        [(None, "gt", SignalKind.GATE_REQUEST.value),
         (None, "gt", SignalKind.RAW_ENTITY.value),
         (None, "gt", SignalKind.FACT.value)],
    )
    engine.inject("gt", SignalKind.GATE_REQUEST.value,
                  encode_gate_request(2, SignalKind.RAW_ENTITY.value))
    engine.inject("gt", SignalKind.RAW_ENTITY.value, (4,))
    engine.run_until_quiescent()
    engine.end_episode()
    engine.run_until_quiescent()
    engine.begin_episode()
    engine.inject("gt", SignalKind.RAW_ENTITY.value, (4,))
    engine.run_until_quiescent()
    assert len(engine.transient_state("gt")[1]) == 1
    assert engine.transient_state("gt")[1][0].kind == SignalKind.RAW_ENTITY.value
    assert engine.transient_state("gt")[1][0].payload == (4,)
    assert engine.transient_state("probe") == ()


def test_gt_rechecks_data_when_rule_arrives_later(probe):
    gate = Gt("gt", "probe")
    engine = primitive_engine(
        [gate, probe],
        [(None, "gt", SignalKind.GATE_REQUEST.value),
         (None, "gt", SignalKind.FACT.value)],
    )
    engine.inject("gt", SignalKind.FACT.value, (3, 4), ("sensor-9",))
    engine.run_until_quiescent()
    assert engine.transient_state("probe") == ()
    engine.inject("gt", SignalKind.GATE_REQUEST.value,
                  encode_gate_request(5, SignalKind.FACT.value))
    engine.run_until_quiescent()
    observed = engine.transient_state("probe")
    assert [packet[2] for packet in observed] == [
        SignalKind.FACT.value, SignalKind.GATE_OPEN.value,
    ]
    assert observed[0][3] == (3, 4)
    assert observed[1][3] == (5, 5)
    assert observed[0][4] == ("sensor-9", "gt")


def test_gt_combines_multiple_rules_into_one_decision_per_packet(probe):
    gate = Gt("gt", "probe")
    engine = primitive_engine(
        [gate, probe],
        [(None, "gt", SignalKind.GATE_REQUEST.value),
         (None, "gt", SignalKind.FACT.value),
         (None, "gt", SignalKind.COMPOSITION.value)],
    )
    engine.inject("gt", SignalKind.GATE_REQUEST.value,
                  encode_gate_request(1, SignalKind.FACT.value))
    engine.inject("gt", SignalKind.GATE_REQUEST.value,
                  encode_gate_request(2, SignalKind.COMPOSITION.value))
    engine.inject("gt", SignalKind.FACT.value, (3, 4))
    engine.inject("gt", SignalKind.COMPOSITION.value, (1, 42))
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    observed = engine.transient_state("probe")
    decisions = [packet for packet in observed
                 if packet[2] in {SignalKind.GATE_OPEN.value, SignalKind.GATE_CLOSED.value}]
    assert len(decisions) == 2
    assert [packet[2] for packet in decisions] == [
        SignalKind.GATE_OPEN.value, SignalKind.GATE_OPEN.value,
    ]
    assert [packet[3] for packet in decisions] == [(1, 5), (2, 15)]
    assert sum(packet[2] == SignalKind.FACT.value for packet in observed) == 1


@pytest.mark.parametrize("kind", [
    SignalKind.ERROR.value, SignalKind.NOT_FOUND.value,
    SignalKind.INCONSISTENT.value, SignalKind.INCOMPLETE.value,
])
def test_gt_passes_uncertainty_signals_through_unchanged(probe, kind):
    gate = Gt("gt", "probe")
    engine = primitive_engine([gate, probe], [(None, "gt", kind)])
    engine.inject("gt", kind, (7, 9))
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    forwarded = next(packet for packet in engine.transient_state("probe")
                     if packet[2] == kind)
    assert forwarded[3] == (7, 9)


def test_gt_malformed_request_is_reported(probe):
    gate = Gt("gt", "probe")
    engine = primitive_engine(
        [gate, probe], [(None, "gt", SignalKind.GATE_REQUEST.value)],
    )
    engine.inject("gt", SignalKind.GATE_REQUEST.value, (1,))
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    assert engine.transient_state("probe")[0][3] == (
        SignalErrorCode.MALFORMED_GATE_REQUEST.value,
    )


def _set_law_gate_state(engine, version, status):
    if not engine.episode_active:
        engine.begin_episode()
    engine.end_episode([Packet(
        None, "gt", SignalKind.LAW_GATE_UPDATE.value,
        encode_law_gate_update(version, status),
    )])
    result = engine.run_until_quiescent()
    assert result.status is RunStatus.QUIESCENT


def test_gt_opens_only_current_accepted_law_version_and_blocks_retraction(probe):
    gate = Gt("gt", "probe", require_law_version=True)
    engine = primitive_engine(
        [gate, probe],
        [(None, "gt", SignalKind.GATE_REQUEST.value),
         (None, "gt", SignalKind.LAW_BACKED.value),
         (None, "gt", SignalKind.LAW_GATE_UPDATE.value),
         (None, "gt", SignalKind.COMPOSITION.value)],
    )
    _set_law_gate_state(engine, 3, LawGateStatus.ACCEPTED)
    engine.begin_episode()
    engine.inject("gt", SignalKind.GATE_REQUEST.value,
                  encode_gate_request(4, SignalKind.COMPOSITION.value))
    engine.inject("gt", SignalKind.LAW_BACKED.value,
                  encode_law_backed(3, SignalKind.COMPOSITION.value, (7, 42)))
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    observed = engine.transient_state("probe")
    assert any(row[2] == SignalKind.COMPOSITION.value and row[3] == (7, 42)
               for row in observed)

    engine.end_episode()
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    _set_law_gate_state(engine, 4, LawGateStatus.ACCEPTED)
    engine.begin_episode()
    engine.inject("gt", SignalKind.GATE_REQUEST.value,
                  encode_gate_request(4, SignalKind.COMPOSITION.value))
    engine.inject("gt", SignalKind.LAW_BACKED.value,
                  encode_law_backed(3, SignalKind.COMPOSITION.value, (7, 99)))
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    observed = engine.transient_state("probe")
    assert not any(row[2] == SignalKind.COMPOSITION.value and row[3] == (7, 99)
                   for row in observed)
    assert any(row[2] == SignalKind.GATE_CLOSED.value and row[3] == (4, 15)
               for row in observed)

    engine.end_episode()
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    _set_law_gate_state(engine, 5, LawGateStatus.RETRACTED)
    engine.begin_episode()
    engine.inject("gt", SignalKind.GATE_REQUEST.value,
                  encode_gate_request(4, SignalKind.COMPOSITION.value))
    engine.inject("gt", SignalKind.LAW_BACKED.value,
                  encode_law_backed(4, SignalKind.COMPOSITION.value, (7, 100)))
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    observed = engine.transient_state("probe")
    assert not any(row[2] == SignalKind.COMPOSITION.value and row[3] == (7, 100)
                   for row in observed)
    assert any(row[2] == SignalKind.GATE_CLOSED.value and row[3] == (4, 15)
               for row in observed)


def test_gt_budget_exhaustion_emits_no_partial_gate_results(probe):
    gate = Gt("gt", "probe")
    engine = primitive_engine(
        [gate, probe],
        [(None, "gt", SignalKind.GATE_REQUEST.value),
         (None, "gt", SignalKind.RAW_ENTITY.value)],
        operation_budget=2,
    )
    engine.inject("gt", SignalKind.GATE_REQUEST.value,
                  encode_gate_request(1, SignalKind.RAW_ENTITY.value))
    engine.inject("gt", SignalKind.RAW_ENTITY.value, (1,))
    engine.inject("gt", SignalKind.RAW_ENTITY.value, (2,))
    result = engine.run_until_quiescent()
    assert result.status is RunStatus.BUDGET_EXHAUSTED
    assert all(packet[2] not in {SignalKind.GATE_OPEN.value, SignalKind.GATE_CLOSED.value}
               for packet in engine.transient_state("probe"))


def test_gt_reports_incomplete_after_an_episode_drop(probe):
    gate = Gt("gt", "probe")
    overflow = OverflowSource("overflow", "loss")
    loss_probe = type(probe)("loss")
    engine = primitive_engine(
        [gate, overflow, loss_probe, probe],
        [(None, "gt", SignalKind.RAW_ENTITY.value),
         (None, "overflow", "start"), ("overflow", "loss", "overflow")],
        mailbox_capacity=2,
    )
    engine.inject("overflow", "start")
    engine.tick()
    engine.inject("gt", SignalKind.RAW_ENTITY.value, (5,))
    engine.tick()
    engine.tick()
    assert engine.transient_state("probe")[0][2] == SignalKind.INCOMPLETE.value


def test_gt_does_not_access_world_generator():
    gate = Gt("gt")
    primitive_engine([gate], [])
    assert_no_world_generator_access(gate)


def test_gt_missing_declared_routes_is_rejected_at_graph_build(probe):
    gate = Gt("gt", "probe")
    with pytest.raises(ValueError, match="Missing declared output routes"):
        Engine([gate, probe], [])
