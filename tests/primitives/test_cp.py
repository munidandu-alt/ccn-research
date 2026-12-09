import pytest

from ccn.engine import Engine, RunStatus
from ccn.primitives.cp import Cp
from ccn.primitives.signals import (
    ComposeRequest, SignalErrorCode, SignalKind, Variable, decode_composition_proof,
    encode_compose_request,
)
from conftest import OverflowSource, assert_no_world_generator_access, primitive_engine


def test_cp_applies_only_the_supplied_composition_grammar(probe):
    composer = Cp("cp", "probe")
    request = ComposeRequest(
        (Variable(0), 99, Variable(1)), ((0, 4), (1, 5)),
        ((3, (1, 4)), (3, (2, 5))),
    )
    engine = primitive_engine(
        [composer, probe], [(None, "cp", SignalKind.COMPOSE_REQUEST.value),
                            (None, "cp", SignalKind.FACT.value)],
    )
    engine.inject("cp", SignalKind.FACT.value, (1, 4))
    engine.inject("cp", SignalKind.FACT.value, (2, 5))
    engine.inject("cp", SignalKind.COMPOSE_REQUEST.value, encode_compose_request(request))

    result = engine.run_until_quiescent()

    assert result.status is RunStatus.QUIESCENT
    observed = next(packet for packet in engine.transient_state("probe")
                    if packet[2] == SignalKind.COMPOSITION.value)
    assert observed[2] == SignalKind.COMPOSITION.value
    assert observed[3] == (3, 4, 99, 5, 2, 3, 2, 1, 4, 3, 2, 2, 5)


def test_cp_does_not_compose_without_a_supplied_request(probe):
    composer = Cp("cp", "probe")
    engine = primitive_engine(
        [composer, probe], [(None, "cp", SignalKind.COMPOSE_REQUEST.value),
                            (None, "cp", SignalKind.FACT.value)],
    )
    engine.inject("cp", SignalKind.FACT.value, (2, 3))
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    assert not any(packet[2] == SignalKind.COMPOSITION.value
                   for packet in engine.transient_state("probe"))


def test_cp_rejects_missing_binding_without_partial_composition(probe):
    composer = Cp("cp", "probe")
    request = ComposeRequest((Variable(0), Variable(1)), ((0, 4),))
    engine = primitive_engine(
        [composer, probe], [(None, "cp", SignalKind.COMPOSE_REQUEST.value)],
    )
    engine.inject("cp", SignalKind.COMPOSE_REQUEST.value, encode_compose_request(request))
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    observed = engine.transient_state("probe")[0]
    assert observed[2] == SignalKind.ERROR.value
    assert observed[3] == (SignalErrorCode.MALFORMED_COMPOSE_REQUEST.value,)


def test_cp_rejects_bindings_without_matching_supplied_premises(probe):
    composer = Cp("cp", "probe")
    request = ComposeRequest((Variable(0),), ((0, 42),), ((3, (1, 99)),))
    engine = primitive_engine(
        [composer, probe],
        [(None, "cp", SignalKind.COMPOSE_REQUEST.value), (None, "cp", SignalKind.FACT.value)],
    )
    engine.inject("cp", SignalKind.FACT.value, (1, 99))
    engine.inject("cp", SignalKind.COMPOSE_REQUEST.value, encode_compose_request(request))
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    assert not any(packet[2] == SignalKind.COMPOSITION.value
                   for packet in engine.transient_state("probe"))


def test_cp_budget_exhaustion_does_not_emit_partial_composition(probe):
    composer = Cp("cp", "probe")
    request = ComposeRequest((Variable(0), 99, Variable(1)), ((0, 4), (1, 5)))
    engine = primitive_engine(
        [composer, probe], [(None, "cp", SignalKind.COMPOSE_REQUEST.value)], operation_budget=3,
    )
    engine.inject("cp", SignalKind.COMPOSE_REQUEST.value, encode_compose_request(request))
    result = engine.run_until_quiescent()
    assert result.status is RunStatus.BUDGET_EXHAUSTED
    assert engine.transient_state("probe") == ()
    assert engine.causal_log[-1].budget_required == 6


@pytest.mark.parametrize("payload", [
    (257, *range(257), 0),
    (0, 257, *(value for index in range(257) for value in (index, index))),
])
def test_cp_rejects_grammar_and_substitution_bounds_in_engine(probe, payload):
    composer = Cp("cp", "probe")
    engine = primitive_engine(
        [composer, probe], [(None, "cp", SignalKind.COMPOSE_REQUEST.value)],
    )
    engine.inject("cp", SignalKind.COMPOSE_REQUEST.value, payload)
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    assert engine.transient_state("probe")[0][2] == SignalKind.ERROR.value


def test_cp_incomplete_input_emits_no_composition(probe):
    composer = Cp("cp", "probe")
    overflow = OverflowSource("a-loss", "loss")
    loss_probe = type(probe)("loss")
    request = ComposeRequest((Variable(0),), ((0, 7),))
    engine = primitive_engine(
        [overflow, composer, loss_probe, probe],
        [(None, "a-loss", "start"), ("a-loss", "loss", "overflow"),
         (None, "cp", SignalKind.COMPOSE_REQUEST.value)],
        operation_budget=10, mailbox_capacity=2,
    )
    engine.inject("a-loss", "start")
    engine.inject("cp", SignalKind.COMPOSE_REQUEST.value, encode_compose_request(request))
    engine.tick()
    assert engine.episode_incomplete
    engine.inject("cp", SignalKind.COMPOSE_REQUEST.value, encode_compose_request(request))
    engine.tick()
    engine.tick()
    assert engine.transient_state("probe")[-1][2] == SignalKind.INCOMPLETE.value


def test_cp_has_no_world_generator_access():
    composer = Cp("cp")
    engine = primitive_engine([composer], [])
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    assert_no_world_generator_access(composer)


def test_cp_chain_join_uses_the_key_stride_supplied_by_request(probe):
    composer = Cp("cp", "probe")
    engine = primitive_engine(
        [composer, probe],
        [(None, "cp", SignalKind.FACT.value),
         (None, "cp", SignalKind.CHAIN_REQUEST.value)],
    )
    # With stride 10, these facts encode (2,3)->5 and (5,4)->6.
    engine.inject("cp", SignalKind.FACT.value, (23, 5))
    engine.inject("cp", SignalKind.FACT.value, (54, 6))
    engine.inject("cp", SignalKind.CHAIN_REQUEST.value, (10, 2, 3, 4))

    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    composition = next(packet for packet in engine.transient_state("probe")
                      if packet[2] == SignalKind.COMPOSITION.value)
    values, premises = decode_composition_proof(composition[3])
    assert values == (6,)
    assert premises == ((3, (23, 5)), (3, (54, 6)))
def test_cp_missing_declared_error_route_is_rejected_at_graph_build(probe):
    composer = Cp("cp", "probe")
    with pytest.raises(ValueError, match="Missing declared output routes"):
        Engine([composer, probe], [(None, "cp", SignalKind.COMPOSE_REQUEST.value),
                                  ("cp", "probe", SignalKind.COMPOSITION.value)])
