import pytest

from ccn.engine import Engine, Packet, RunStatus
from ccn.primitives.rg import Rg
from ccn.primitives.signals import SignalErrorCode, SignalKind
from conftest import OverflowSource, assert_no_world_generator_access, primitive_engine


def test_rg_moves_toward_target_by_at_most_requested_step(probe):
    regulator = Rg("rg", ((1, 0, 10),), ((1, 2),), "probe")
    engine = primitive_engine(
        [regulator, probe], [(None, "rg", SignalKind.REGULATE_REQUEST.value)],
    )
    engine.inject("rg", SignalKind.REGULATE_REQUEST.value, (1, 9, 3))
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    assert engine.persistent_state("rg") == (((1, 2),), ())
    assert engine.transient_state("rg") == ((1, 5),)
    assert engine.transient_state("probe")[0][3] == (1, 5)


def test_rg_clamps_target_to_declared_bounds(probe):
    regulator = Rg("rg", ((4, 2, 8),), ((4, 3),), "probe")
    engine = primitive_engine(
        [regulator, probe], [(None, "rg", SignalKind.REGULATE_REQUEST.value)],
    )
    engine.inject("rg", SignalKind.REGULATE_REQUEST.value, (4, 99, 20))
    engine.run_until_quiescent()
    assert engine.transient_state("probe")[0][3] == (4, 8)


def test_rg_persistent_level_changes_only_through_learning_feedback(probe):
    regulator = Rg("rg", ((1, 0, 10),), ((1, 2),), "probe")
    engine = primitive_engine(
        [regulator, probe],
        [(None, "rg", SignalKind.REGULATE_REQUEST.value),
         (None, "rg", SignalKind.REGULATE_LEARNING.value)],
    )
    engine.inject("rg", SignalKind.REGULATE_REQUEST.value, (1, 9, 2))
    engine.run_until_quiescent()
    assert engine.persistent_state("rg") == (((1, 2),), ())
    engine.end_episode([Packet(None, "rg", SignalKind.REGULATE_LEARNING.value, (1, 7))])
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    assert engine.persistent_state("rg") == (((1, 7),), ())
    engine.begin_episode()
    engine.inject("rg", SignalKind.REGULATE_REQUEST.value, (1, 9, 1))
    engine.run_until_quiescent()
    assert engine.transient_state("probe")[-1][3] == (1, 8)


def test_rg_records_malformed_learning_feedback_without_emitting(probe):
    regulator = Rg("rg", ((1, 0, 10),), ((1, 2),), "probe")
    engine = primitive_engine(
        [regulator, probe], [(None, "rg", SignalKind.REGULATE_LEARNING.value)],
    )
    engine.end_episode([Packet(None, "rg", SignalKind.REGULATE_LEARNING.value, (1, 99))])
    result = engine.run_until_quiescent()
    assert result.status is RunStatus.QUIESCENT
    assert result.pending_messages == 0
    assert engine.persistent_state("rg") == (((1, 2),), ((1, 99),))
    assert engine.transient_state("probe") == ()


def test_rg_malformed_and_unknown_requests_emit_error(probe):
    regulator = Rg("rg", ((1, 0, 10),), (), "probe")
    engine = primitive_engine(
        [regulator, probe], [(None, "rg", SignalKind.REGULATE_REQUEST.value)],
    )
    engine.inject("rg", SignalKind.REGULATE_REQUEST.value, (99, 3, 1))
    engine.inject("rg", SignalKind.REGULATE_REQUEST.value, (1, -2, 0))
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    observed = engine.transient_state("probe")
    assert len(observed) == 2
    assert all(packet[3] == (SignalErrorCode.MALFORMED_REGULATION.value,)
               for packet in observed)


def test_rg_budget_exhaustion_emits_no_partial_regulations(probe):
    regulator = Rg("rg", ((1, 0, 10),), (), "probe")
    engine = primitive_engine(
        [regulator, probe], [(None, "rg", SignalKind.REGULATE_REQUEST.value)],
        operation_budget=2,
    )
    engine.inject("rg", SignalKind.REGULATE_REQUEST.value, (1, 4, 1))
    engine.inject("rg", SignalKind.REGULATE_REQUEST.value, (1, 5, 1))
    result = engine.run_until_quiescent()
    assert result.status is RunStatus.BUDGET_EXHAUSTED
    assert engine.transient_state("probe") == ()


def test_rg_reports_incomplete_after_an_episode_drop(probe):
    regulator = Rg("rg", ((1, 0, 10),), (), "probe")
    overflow = OverflowSource("overflow", "loss")
    loss_probe = type(probe)("loss")
    engine = primitive_engine(
        [regulator, overflow, loss_probe, probe],
        [(None, "rg", SignalKind.REGULATE_REQUEST.value),
         (None, "overflow", "start"), ("overflow", "loss", "overflow")],
        mailbox_capacity=2,
    )
    engine.inject("overflow", "start")
    engine.tick()
    engine.inject("rg", SignalKind.REGULATE_REQUEST.value, (1, 10, 2))
    engine.tick()
    engine.tick()
    assert engine.transient_state("rg") == ()
    assert engine.transient_state("probe")[0][2] == SignalKind.INCOMPLETE.value


def test_rg_does_not_access_world_generator():
    regulator = Rg("rg", ((1, 0, 1),))
    primitive_engine([regulator], [])
    assert_no_world_generator_access(regulator)


def test_rg_missing_declared_routes_is_rejected_at_graph_build(probe):
    regulator = Rg("rg", ((1, 0, 10),), (), "probe")
    with pytest.raises(ValueError, match="Missing declared output routes"):
        Engine([regulator, probe], [(None, "rg", SignalKind.REGULATE_REQUEST.value)])
