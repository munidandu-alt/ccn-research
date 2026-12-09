from ccn.engine import Engine, Packet, RunStatus, TickStatus
from ccn.primitives.en import En
from ccn.primitives.mx import Mx
from ccn.primitives.signals import (
    Candidate, MatchRequest, Pattern, SignalKind, Variable,
    SignalErrorCode, decode_match, encode_match_request,
)
from conftest import OverflowSource, assert_no_world_generator_access


def test_mx_returns_all_bindings_without_selecting_a_winner(probe):
    matcher = Mx("mx", "probe")
    request = MatchRequest(
        Pattern(3, (Variable(0), 9, Variable(0))),
        (
            Candidate(10, (4, 9, 4)),
            Candidate(11, (5, 9, 5)),
            Candidate(12, (6, 9, 7)),
            Candidate(13, (8, 8, 8)),
        ),
    )
    engine = Engine(
        [matcher, probe],
        [(None, "mx", SignalKind.MATCH_REQUEST.value), ("mx", "probe", SignalKind.MATCH.value)],
    )
    engine.inject("mx", SignalKind.MATCH_REQUEST.value, encode_match_request(request), ("observation",))

    result = engine.run_until_quiescent()

    assert result.status is RunStatus.QUIESCENT
    packets = engine.transient_state("probe")
    assert [decode_match(packet[3]) for packet in packets] == [
        (10, ((0, 4),)),
        (11, ((0, 5),)),
    ]


def test_mx_does_not_access_world_generator():
    matcher = Mx("mx")
    engine = Engine([matcher], [])
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    assert_no_world_generator_access(matcher)


def test_mx_budget_exhaustion_defers_request_without_partial_matches(probe):
    matcher = Mx("mx", "probe")
    request = MatchRequest(
        Pattern(1, (Variable(0),)),
        (Candidate(1, (10,)), Candidate(2, (20,)), Candidate(3, (30,))),
    )
    engine = Engine(
        [matcher, probe],
        [(None, "mx", SignalKind.MATCH_REQUEST.value), ("mx", "probe", SignalKind.MATCH.value),
         ("mx", "probe", SignalKind.ERROR.value)],
        operation_budget=2,
    )
    engine.inject("mx", SignalKind.MATCH_REQUEST.value, encode_match_request(request))

    result = engine.tick()

    assert result.status is TickStatus.BUDGET_EXHAUSTED
    assert result.messages_emitted == 0
    assert engine.transient_state("probe") == ()
    assert engine.pending_messages == 0
    assert result.failed_messages == 1
    assert engine.causal_log[0].budget_required == 4


def test_mx_suppresses_matches_for_incomplete_tick(probe):
    matcher = Mx("mx", "probe")
    overflow = OverflowSource("a-loss", "overflow")
    overflow_probe = type(probe)("overflow")
    request = MatchRequest(Pattern(1, (Variable(0),)), (Candidate(1, (10,)),))
    engine = Engine(
        [overflow, matcher, overflow_probe, probe],
        [(None, "a-loss", "start"), (None, "mx", SignalKind.MATCH_REQUEST.value),
         ("a-loss", "overflow", "overflow"), ("mx", "probe", SignalKind.MATCH.value),
         ("mx", "probe", SignalKind.INCOMPLETE.value)],
        operation_budget=3,
        mailbox_capacity=2,
        max_ticks=3,
    )
    engine.inject("a-loss", "start")
    engine.inject("mx", SignalKind.MATCH_REQUEST.value, encode_match_request(request))
    engine.tick()
    assert engine.episode_incomplete
    engine.tick()
    engine.tick()
    assert engine.transient_state("probe")[0][2] == SignalKind.INCOMPLETE.value


def test_malformed_match_request_emits_error_instead_of_retrying(probe):
    matcher = Mx("mx", "probe")
    engine = Engine(
        [matcher, probe],
        [(None, "mx", SignalKind.MATCH_REQUEST.value),
         ("mx", "probe", SignalKind.ERROR.value)],
    )
    engine.inject("mx", SignalKind.MATCH_REQUEST.value, (1, 2))
    result = engine.run_until_quiescent()
    assert result.status is RunStatus.QUIESCENT
    assert engine.pending_messages == 0
    assert engine.transient_state("probe")[0][3] == (
        SignalErrorCode.MALFORMED_MATCH_REQUEST.value,
    )


def test_oversized_request_fails_without_starving_innocent_cell(probe):
    matcher = Mx("mx", "probe")
    encoder = En("en", "probe")
    request = MatchRequest(
        Pattern(1, (Variable(0),)),
        tuple(Candidate(i, (i,)) for i in range(10)),
    )
    sink = type(probe)("probe")
    engine = Engine(
        [matcher, encoder, sink],
        [(None, "mx", SignalKind.MATCH_REQUEST.value),
         (None, "en", SignalKind.RAW_ENTITY.value),
         ("mx", "probe", SignalKind.MATCH.value),
         ("mx", "probe", SignalKind.ERROR.value),
         ("en", "probe", SignalKind.SYMBOL.value)],
        operation_budget=5,
    )
    engine.inject("mx", SignalKind.MATCH_REQUEST.value, encode_match_request(request))
    engine.inject("en", SignalKind.RAW_ENTITY.value, (77,))
    result = engine.run_until_quiescent()
    assert result.status is RunStatus.BUDGET_EXHAUSTED
    assert result.failed_messages == 1
    failed_attempt = next(record for record in engine.causal_log if record.cell_id == "mx")
    assert failed_attempt.budget_required == 11
    assert failed_attempt.received
    assert engine.transient_state("probe")[0][3] == (77,)
    assert engine.pending_messages == 0
