import pytest

from ccn.engine import Engine, Packet, RunStatus
from ccn.primitives.signals import SignalKind
from ccn.primitives.st import St
from conftest import OverflowSource, assert_no_world_generator_access, primitive_engine


def test_st_preserves_conflicts_and_respects_capacity(probe):
    store = St("st", "probe", capacity=2)
    engine = primitive_engine(
        [store, probe],
        [(None, "st", SignalKind.FACT.value), (None, "st", SignalKind.FACT_QUERY.value),
         ("st", "probe", SignalKind.FACT.value),
         ("st", "probe", SignalKind.FACT_CONFLICT.value),
         ("st", "probe", SignalKind.STORE_FULL.value),
         ("st", "probe", SignalKind.NOT_FOUND.value),
         ("st", "probe", SignalKind.INCOMPLETE.value)],
    )
    engine.inject("st", SignalKind.FACT.value, (7, 4))
    engine.inject("st", SignalKind.FACT.value, (7, 5))
    engine.inject("st", SignalKind.FACT.value, (7, 6))
    engine.inject("st", SignalKind.FACT_QUERY.value, (7,))

    result = engine.run_until_quiescent()

    assert result.status is RunStatus.QUIESCENT
    assert engine.transient_state("st") == ((7, 4), (7, 5))
    observed = engine.transient_state("probe")
    assert [packet[3] for packet in observed if packet[2] == SignalKind.FACT.value] == [(7, 4), (7, 5)]
    assert any(packet[2] == SignalKind.FACT_CONFLICT.value and packet[3] == (7, 2) for packet in observed)
    assert any(packet[2] == SignalKind.STORE_FULL.value and packet[3] == (7, 6) for packet in observed)


def test_st_promotes_only_received_facts_through_feedback_and_retrieves_next_episode(probe):
    store = St("st", "probe", capacity=4)
    engine = primitive_engine(
        [store, probe],
        [(None, "st", SignalKind.FACT.value), (None, "st", SignalKind.FACT_PROMOTION.value),
         (None, "st", SignalKind.FACT_QUERY.value), ("st", "probe", SignalKind.FACT.value),
         ("st", "probe", SignalKind.NOT_FOUND.value), ("st", "probe", SignalKind.INCOMPLETE.value)],
    )
    engine.inject("st", SignalKind.FACT.value, (12, 34))
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    assert engine.persistent_state("st") == ()

    engine.end_episode([
        Packet(None, "st", SignalKind.FACT_PROMOTION.value, (12, 99)),
        Packet(None, "st", SignalKind.FACT_PROMOTION.value, (12, 34)),
    ])
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    assert engine.persistent_state("st") == ((12, 34),)

    engine.begin_episode()
    engine.inject("st", SignalKind.FACT_QUERY.value, (12,))
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    assert [packet[3] for packet in engine.transient_state("probe")] == [(12, 34)]


def test_st_does_not_access_world_generator():
    store = St("st")
    engine = primitive_engine([store], [])
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    assert_no_world_generator_access(store)


def test_st_missing_declared_incomplete_route_is_rejected_at_graph_build(probe):
    store = St("st", "probe")
    with pytest.raises(ValueError, match="Missing declared output routes"):
        Engine([store, probe], [(None, "st", SignalKind.FACT_QUERY.value),
                                ("st", "probe", SignalKind.FACT.value),
                                ("st", "probe", SignalKind.FACT_CONFLICT.value),
                                ("st", "probe", SignalKind.STORE_FULL.value),
                                ("st", "probe", SignalKind.NOT_FOUND.value)])


def test_st_does_not_emit_confident_query_results_for_incomplete_episode(probe):
    store = St("st", "probe")
    overflow = OverflowSource("a-loss", "overflow")
    overflow_probe = type(probe)("overflow")
    engine = primitive_engine(
        [overflow, store, overflow_probe, probe],
        [(None, "a-loss", "start"), (None, "st", SignalKind.FACT.value),
         (None, "st", SignalKind.FACT_QUERY.value), ("a-loss", "overflow", "overflow"),
         ("st", "probe", SignalKind.FACT.value), ("st", "probe", SignalKind.FACT_CONFLICT.value),
         ("st", "probe", SignalKind.NOT_FOUND.value), ("st", "probe", SignalKind.INCOMPLETE.value)],
        operation_budget=3,
        mailbox_capacity=2,
        max_ticks=3,
    )
    engine.inject("a-loss", "start")
    engine.inject("st", SignalKind.FACT.value, (1, 2))
    engine.inject("st", SignalKind.FACT_QUERY.value, (1,))
    engine.tick()
    assert engine.episode_incomplete
    engine.tick()
    engine.tick()
    assert engine.transient_state("st") == ((1, 2),)
    assert engine.transient_state("probe")[0][2] == SignalKind.INCOMPLETE.value


def test_st_emits_not_found_for_missing_key(probe):
    store = St("st", "probe")
    engine = primitive_engine(
        [store, probe],
        [(None, "st", SignalKind.FACT_QUERY.value),
         ("st", "probe", SignalKind.NOT_FOUND.value)],
    )
    engine.inject("st", SignalKind.FACT_QUERY.value, (500,))
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    assert engine.transient_state("probe")[0][3] == (500,)


def test_st_budget_overrun_is_explicit_and_logged(probe):
    store = St("st", "probe")
    engine = primitive_engine(
        [store, probe],
        [(None, "st", SignalKind.FACT.value), (None, "st", SignalKind.FACT_QUERY.value),
         ("st", "probe", SignalKind.FACT.value)],
        operation_budget=2,
    )
    engine.inject("st", SignalKind.FACT.value, (1, 2))
    engine.inject("st", SignalKind.FACT.value, (3, 4))
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    engine.inject("st", SignalKind.FACT_QUERY.value, (1,))
    result = engine.run_until_quiescent()
    assert result.status is RunStatus.BUDGET_EXHAUSTED
    assert result.failed_messages == 1
    assert engine.transient_state("probe") == ()
    assert engine.causal_log[-1].budget_required == 3


def test_st_persistent_fact_and_new_conflicting_fact_are_both_preserved(probe):
    store = St("st", "probe", capacity=4)
    engine = primitive_engine(
        [store, probe],
        [(None, "st", SignalKind.FACT.value), (None, "st", SignalKind.FACT_QUERY.value),
         (None, "st", SignalKind.FACT_PROMOTION.value),
         ("st", "probe", SignalKind.FACT.value),
         ("st", "probe", SignalKind.FACT_CONFLICT.value)],
    )
    engine.inject("st", SignalKind.FACT.value, (9, 10))
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    engine.end_episode([Packet(None, "st", SignalKind.FACT_PROMOTION.value, (9, 10))])
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    engine.begin_episode()
    engine.inject("st", SignalKind.FACT.value, (9, 11))
    engine.inject("st", SignalKind.FACT_QUERY.value, (9,))
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    assert engine.transient_state("st") == ((9, 11),)
    observed = engine.transient_state("probe")
    assert {packet[3] for packet in observed if packet[2] == SignalKind.FACT.value} == {
        (9, 10), (9, 11),
    }
    assert any(packet[2] == SignalKind.FACT_CONFLICT.value for packet in observed)


def test_st_capacity_counts_persistent_facts(probe):
    store = St("st", "probe", capacity=1)
    engine = primitive_engine(
        [store, probe],
        [(None, "st", SignalKind.FACT.value), (None, "st", SignalKind.FACT_PROMOTION.value),
         (None, "st", SignalKind.FACT_QUERY.value),
         ("st", "probe", SignalKind.STORE_FULL.value)],
    )
    engine.inject("st", SignalKind.FACT.value, (1, 2))
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    engine.end_episode([Packet(None, "st", SignalKind.FACT_PROMOTION.value, (1, 2))])
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    engine.begin_episode()
    engine.inject("st", SignalKind.FACT.value, (3, 4))
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    assert engine.transient_state("st") == ()
    assert engine.persistent_state("st") == ((1, 2),)
    assert engine.transient_state("probe")[0][3] == (3, 4)
