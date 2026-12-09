import pytest

from ccn.engine import CellResult, Engine, RunStatus
from ccn.primitives.en import En
from ccn.primitives.signals import SignalErrorCode, SignalKind
from conftest import OverflowSource, assert_no_world_generator_access, primitive_engine


def test_en_canonicalizes_raw_entity_to_typed_symbol_with_engine_provenance(probe):
    encoder = En("en", "probe")
    engine = primitive_engine(
        [encoder, probe],
        [(None, "en", SignalKind.RAW_ENTITY.value), ("en", "probe", SignalKind.SYMBOL.value)],
    )
    engine.inject("en", SignalKind.RAW_ENTITY.value, (42,), ("sensor-7",))

    result = engine.run_until_quiescent()

    assert result.status is RunStatus.QUIESCENT
    assert engine.transient_state("probe") == (
        ("en", "probe", SignalKind.SYMBOL.value, (42,), ("sensor-7", "en"), 1, 0),
    )


def test_en_does_not_read_or_encode_relation_meaning(probe):
    encoder = En("en", "probe")
    engine = primitive_engine(
        [encoder, probe],
        [(None, "en", SignalKind.RAW_ENTITY.value), ("en", "probe", SignalKind.SYMBOL.value)],
    )
    engine.inject("en", SignalKind.RAW_ENTITY.value, (5,))
    engine.run_until_quiescent()

    observed = engine.transient_state("probe")[0]
    assert observed[2] == SignalKind.SYMBOL.value
    assert observed[3] == (5,)
    assert_no_world_generator_access(encoder)


def test_en_has_no_world_generator_access():
    encoder = En("en")
    engine = primitive_engine([encoder], [(None, "en", SignalKind.RAW_ENTITY.value),
                                ("en", "en", SignalKind.ERROR.value)])
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    assert_no_world_generator_access(encoder)


def test_en_suppresses_symbol_emission_for_incomplete_tick(probe):
    encoder = En("en", "probe")
    overflow = OverflowSource("a-loss", "overflow")
    overflow_probe = type(probe)("overflow")
    engine = primitive_engine(
        [overflow, encoder, overflow_probe, probe],
        [(None, "a-loss", "start"), (None, "en", SignalKind.RAW_ENTITY.value),
         ("a-loss", "overflow", "overflow"), ("en", "probe", SignalKind.SYMBOL.value),
         ("en", "probe", SignalKind.INCOMPLETE.value)],
        operation_budget=3,
        mailbox_capacity=2,
        max_ticks=3,
    )
    engine.inject("a-loss", "start")
    engine.inject("en", SignalKind.RAW_ENTITY.value, (8,))
    engine.tick()  # Overflow marks the tick incomplete and defers En's older input.
    assert engine.episode_incomplete
    engine.tick()  # En receives an incomplete tick and suppresses its symbol.
    engine.tick()  # Its explicit INCOMPLETE outcome reaches the sink next tick.

    assert engine.transient_state("probe")[0][2] == SignalKind.INCOMPLETE.value


def test_en_rejects_invalid_entity_with_error_packet(probe):
    encoder = En("en", "probe")
    engine = primitive_engine(
        [encoder, probe],
        [(None, "en", SignalKind.RAW_ENTITY.value),
         ("en", "probe", SignalKind.ERROR.value)],
    )
    engine.inject("en", SignalKind.RAW_ENTITY.value, (1, 2))
    result = engine.run_until_quiescent()
    assert result.status is RunStatus.QUIESCENT
    assert engine.transient_state("probe")[0][3] == (SignalErrorCode.INVALID_ENTITY.value,)


def test_en_missing_declared_error_route_is_rejected_at_graph_build():
    class Sink:
        cell_id = "sink"
        initial_persistent_state = ()
        initial_transient_state = ()

        def step(self, packets, transient_state, persistent_state, operation_budget):
            return CellResult((), max(1, len(packets)), transient_state)

        def learn(self, feedback, persistent_state, operation_budget):
            return CellResult((), max(1, len(feedback)), persistent_state)

    encoder = En("en", "sink")
    with pytest.raises(ValueError, match="Missing declared output routes"):
        Engine([encoder, Sink()], [(None, "en", SignalKind.RAW_ENTITY.value),
                                  ("en", "sink", SignalKind.SYMBOL.value)])
