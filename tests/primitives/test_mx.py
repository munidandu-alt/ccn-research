import pytest

from ccn.engine import CellResult, Engine, Packet, RunStatus, TickStatus
from ccn.primitives.en import En
from ccn.primitives.mx import Mx
from ccn.primitives.signals import (
    Candidate, MatchRequest, Pattern, SignalKind, Variable,
    SignalErrorCode, decode_match, encode_match_request,
)
from conftest import OverflowSource, assert_no_world_generator_access, primitive_engine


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
    engine = primitive_engine(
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
    engine = primitive_engine([matcher], [])
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    assert_no_world_generator_access(matcher)


def test_mx_missing_declared_error_route_is_rejected_at_graph_build(probe):
    matcher = Mx("mx", "probe")
    with pytest.raises(ValueError, match="Missing declared output routes"):
        Engine([matcher, probe], [(None, "mx", SignalKind.MATCH_REQUEST.value),
                                 ("mx", "probe", SignalKind.MATCH.value)])


def test_mx_budget_exhaustion_defers_request_without_partial_matches(probe):
    matcher = Mx("mx", "probe")
    request = MatchRequest(
        Pattern(1, (Variable(0),)),
        (Candidate(1, (10,)), Candidate(2, (20,)), Candidate(3, (30,))),
    )
    engine = primitive_engine(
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
    engine = primitive_engine(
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
    engine = primitive_engine(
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
    engine = primitive_engine(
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


def test_deferred_fitting_mx_job_gets_priority_and_runs_by_tick_two(probe):
    class BusyCell:
        cell_id = "a-busy"
        initial_persistent_state = ()
        initial_transient_state = ()

        def step(self, packets, transient_state, persistent_state, operation_budget):
            if operation_budget < 3:
                return CellResult((), 1, transient_state, budget_exhausted=True,
                                  required_operations=3)
            return CellResult((Packet(self.cell_id, self.cell_id, "busy"),), 3, transient_state)

        def learn(self, feedback, persistent_state, operation_budget):
            return CellResult((), max(1, len(feedback)), persistent_state)

    matcher = Mx("z-mx", "probe")
    request = MatchRequest(
        Pattern(1, (Variable(0),)),
        (Candidate(1, (7,)), Candidate(2, (8,))),
    )
    engine = primitive_engine(
        [BusyCell(), matcher, probe],
        [(None, "a-busy", "start"), ("a-busy", "a-busy", "busy"),
         (None, "z-mx", SignalKind.MATCH_REQUEST.value)],
        operation_budget=5,
    )
    engine.inject("a-busy", "start")
    engine.inject("z-mx", SignalKind.MATCH_REQUEST.value, encode_match_request(request))

    engine.tick()
    assert not any(record.cell_id == "z-mx" and record.emitted for record in engine.causal_log)
    second_tick = engine.tick()

    match_record = next(record for record in engine.causal_log
                        if record.tick == 2 and record.cell_id == "z-mx")
    assert second_tick.tick == 2
    assert len(match_record.emitted) == 2


def test_two_deferred_cells_keep_first_deferral_as_next_tick_priority(probe):
    class BusyCell:
        cell_id = "a-busy"
        initial_persistent_state = ()
        initial_transient_state = ()

        def step(self, packets, transient_state, persistent_state, operation_budget):
            if operation_budget < 3:
                return CellResult((), 1, transient_state, budget_exhausted=True,
                                  required_operations=3)
            return CellResult((Packet(self.cell_id, self.cell_id, "busy"),), 3, transient_state)

        def learn(self, feedback, persistent_state, operation_budget):
            return CellResult((), max(1, len(feedback)), persistent_state)

    one = Mx("m-one", "probe")
    two = Mx("z-two", "probe")
    request = MatchRequest(Pattern(1, (Variable(0),)), (Candidate(1, (7,)), Candidate(2, (8,))))
    routes = [
        (None, "a-busy", "start"), ("a-busy", "a-busy", "busy"),
        (None, "m-one", SignalKind.MATCH_REQUEST.value),
        (None, "z-two", SignalKind.MATCH_REQUEST.value),
    ]
    engine = primitive_engine([BusyCell(), one, two, probe], routes, operation_budget=5)
    engine.inject("a-busy", "start")
    engine.inject("m-one", SignalKind.MATCH_REQUEST.value, encode_match_request(request))
    engine.inject("z-two", SignalKind.MATCH_REQUEST.value, encode_match_request(request))

    engine.tick()
    first_tick_failures = [record.cell_id for record in engine.causal_log
                           if record.tick == 1 and record.budget_required == 3]
    assert first_tick_failures == ["m-one", "z-two"]
    engine.tick()

    first = next(record for record in engine.causal_log if record.tick == 2 and record.cell_id == "m-one")
    second = next(record for record in engine.causal_log if record.tick == 2 and record.cell_id == "z-two")
    assert len(first.emitted) == 2
    assert second.budget_required == 3
    assert not second.emitted
