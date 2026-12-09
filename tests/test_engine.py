import pytest

from ccn.engine import (
    CellResult,
    Engine,
    MailboxFullError,
    Packet,
    PacketPhase,
    RunStatus,
    TickStatus,
)


class Forward:
    def __init__(self, cell_id, target, seen=None):
        self.cell_id = cell_id
        self.target = target
        self.seen = seen
        self.initial_persistent_state = None
        self.initial_transient_state = ()

    def step(self, packets, transient_state, operation_budget):
        if self.seen is not None:
            self.seen.extend(packets)
        output = tuple(
            Packet(self.cell_id, self.target, packet.kind, packet.payload,
                   packet.provenance + (self.cell_id,))
            for packet in packets
        )
        observed = tuple((packet.kind, packet.payload) for packet in packets)
        return CellResult(output, max(1, len(packets)), transient_state + observed)

    def learn(self, packets, persistent_state, operation_budget):
        if self.seen is not None:
            self.seen.extend(packets)
        return CellResult((), max(1, len(packets)), persistent_state)


def test_packets_are_delivered_on_the_following_tick():
    received = []
    engine = Engine(
        [Forward("a", "b"), Forward("b", "b", received)],
        [(None, "a", "rule"), ("a", "b", "rule"), ("b", "b", "rule")],
    )
    engine.inject("a", "rule", (2, 3), ("input",))

    first = engine.tick()
    assert first.tick == 1
    assert first.messages_processed == 1
    assert first.messages_emitted == 1
    assert received == []
    assert engine.pending_messages == 1

    second = engine.tick()
    assert second.messages_processed == 1
    assert received[0].provenance == ("input", "a")
    assert engine.pending_messages == 1
    assert engine.causal_log[0].tick == 1
    assert engine.causal_log[0].phase is PacketPhase.ACTIVITY
    assert engine.causal_log[0].received[0].target == "a"
    assert engine.causal_log[0].emitted[0].target == "b"
    assert engine.causal_log[1].received == engine.causal_log[0].emitted
    assert engine.causal_log[1].emitted[0].provenance == ("input", "a", "b")


def test_operation_budget_defers_unprocessed_packets():
    seen = []
    engine = Engine(
        [Forward("a", "a", seen), Forward("b", "b", seen)],
        [(None, "a", "x"), (None, "b", "x"), ("a", "a", "x"), ("b", "b", "x")],
        operation_budget=1,
    )
    engine.inject("a", "x")
    engine.inject("b", "x")

    first = engine.tick()
    assert first.status is TickStatus.BUDGET_EXHAUSTED
    assert first.messages_processed == 1
    assert first.pending_messages == 2
    assert len(seen) == 1

    second = engine.tick()
    assert second.status is TickStatus.BUDGET_EXHAUSTED
    assert second.messages_processed == 1
    assert len(seen) == 2


def test_operation_budget_splits_large_mailbox_without_dropping_messages():
    seen = []
    engine = Engine(
        [Forward("a", "a", seen)],
        [(None, "a", "x"), ("a", "a", "x")],
        operation_budget=1,
    )
    engine.inject("a", "x", (1,))
    engine.inject("a", "x", (2,))

    first = engine.tick()
    assert first.status is TickStatus.BUDGET_EXHAUSTED
    assert first.messages_processed == 1
    assert first.pending_messages == 2
    second = engine.tick()
    assert second.messages_processed == 1
    assert [packet.payload for packet in seen] == [(1,), (2,)]


def test_undeclared_routes_are_rejected():
    engine = Engine([Forward("a", "a")], [(None, "a", "known")])
    with pytest.raises(ValueError, match="Undeclared packet route"):
        engine.inject("a", "unknown")


def test_wrong_source_or_target_connection_is_rejected():
    engine = Engine(
        [Forward("a", "b"), Forward("b", "b")],
        [(None, "a", "x"), ("a", "b", "x"), ("b", "b", "x")],
    )
    with pytest.raises(ValueError, match="Undeclared packet route"):
        engine.submit(Packet("b", "a", "x"))
    with pytest.raises(ValueError, match="Undeclared packet route"):
        engine.submit(Packet("a", "a", "x"))


def test_unknown_nodes_in_route_table_are_rejected():
    with pytest.raises(ValueError, match="Unknown route source"):
        Engine([Forward("a", "a")], [("missing", "a", "x")])
    with pytest.raises(ValueError, match="Unknown route target"):
        Engine([Forward("a", "a")], [(None, "missing", "x")])
    with pytest.raises(ValueError, match="Route kind must be a non-empty string"):
        Engine([Forward("a", "a")], [(None, "a", 7)])


def test_cell_cannot_emit_an_unauthorized_signal_type():
    class BadEmitter(Forward):
        def step(self, packets, transient_state, operation_budget):
            return CellResult((Packet("a", "b", "forged"),), 1)

    engine = Engine(
        [BadEmitter("a", "b"), Forward("b", "b")],
        [(None, "a", "start"), ("a", "b", "allowed"), ("b", "b", "allowed")],
    )
    engine.inject("a", "start")
    with pytest.raises(ValueError, match="Undeclared packet route"):
        engine.tick()


def test_cells_must_declare_lifecycle_and_separated_state_contract():
    class Incomplete:
        cell_id = "a"
        initial_persistent_state = None
        initial_transient_state = None

        def step(self, packets, transient_state, operation_budget):
            return CellResult()

    with pytest.raises(TypeError, match="separate step and learn"):
        Engine([Incomplete()], [])


def test_mailbox_capacity_is_enforced_for_external_inputs():
    engine = Engine([Forward("a", "a")], [(None, "a", "x"), ("a", "a", "x")], mailbox_capacity=1)
    engine.inject("a", "x")
    with pytest.raises(MailboxFullError, match="Mailbox for 'a' is full"):
        engine.inject("a", "x")
    assert engine.pending_messages == 1


def test_mailbox_capacity_is_enforced_for_cell_outputs():
    class FanOut:
        cell_id = "a"
        initial_persistent_state = None
        initial_transient_state = ()

        def step(self, packets, transient_state, operation_budget):
            return CellResult((Packet("a", "b", "x"), Packet("a", "b", "x")), 2, transient_state)

        def learn(self, packets, persistent_state, operation_budget):
            return CellResult(state=persistent_state)

    engine = Engine(
        [Forward("b", "b"), FanOut()],
        [(None, "a", "start"), ("a", "b", "x"), ("b", "b", "x")],
        mailbox_capacity=1,
    )
    engine.inject("a", "start")
    with pytest.raises(MailboxFullError):
        engine.tick()
    assert engine.pending_messages == 1
    assert engine.transient_state("a") == ()
    assert engine.causal_log == ()


def test_invalid_cell_operation_cost_is_rejected():
    class OverBudget:
        cell_id = "a"
        initial_persistent_state = None
        initial_transient_state = ()

        def step(self, packets, transient_state, operation_budget):
            return CellResult(operations=operation_budget + 1, state=transient_state)

        def learn(self, packets, persistent_state, operation_budget):
            return CellResult(state=persistent_state)

    engine = Engine([OverBudget()], [(None, "a", "x")], operation_budget=1)
    engine.inject("a", "x")
    with pytest.raises(ValueError, match="invalid operation cost"):
        engine.tick()


def test_cell_cannot_underreport_minimum_input_operation_cost():
    class UnderReports(Forward):
        def step(self, packets, transient_state, operation_budget):
            return CellResult((), 1, transient_state)

    engine = Engine([UnderReports("a", "a")], [(None, "a", "x")], operation_budget=2)
    engine.inject("a", "x")
    engine.inject("a", "x")
    with pytest.raises(ValueError, match="undercounted the cost"):
        engine.tick()
    assert engine.pending_messages == 2
    assert engine.transient_state("a") == ()


def test_packet_contract_rejects_mutable_or_untyped_values():
    with pytest.raises(ValueError, match="integers"):
        Packet(None, "a", "rule", (True,))
    with pytest.raises(ValueError, match="immutable tuple"):
        Packet(None, "a", "rule", [1])


def test_run_stops_at_max_ticks_and_reports_pending_work():
    engine = Engine(
        [Forward("a", "a")],
        [(None, "a", "loop"), ("a", "a", "loop")],
        max_ticks=2,
    )
    engine.inject("a", "loop")
    result = engine.run_until_quiescent()
    assert result.status is RunStatus.MAX_TICKS
    assert result.ticks == 2
    assert result.pending_messages == 1
    with pytest.raises(RuntimeError, match="Maximum episode tick count reached"):
        engine.tick()


def test_quiescence_is_reported_without_spending_a_tick():
    engine = Engine([Forward("a", "a")], [(None, "a", "x")])
    result = engine.run_until_quiescent()
    assert engine.is_quiescent
    assert result.status is RunStatus.QUIESCENT
    assert result.ticks == 0


def test_per_tick_budget_accounts_for_each_input_packet():
    seen = []
    engine = Engine(
        [Forward("a", "a", seen)],
        [(None, "a", "x"), ("a", "a", "x")],
        operation_budget=1,
    )
    engine.inject("a", "x", (1,))
    engine.inject("a", "x", (2,))
    assert engine.tick().messages_processed == 1
    assert engine.tick().messages_processed == 1
    assert [packet.payload for packet in seen] == [(1,), (2,)]


def test_causal_log_has_a_bounded_retention_window_and_drop_count():
    engine = Engine(
        [Forward("a", "a")],
        [(None, "a", "x"), ("a", "a", "x")],
        provenance_capacity=2,
    )
    engine.inject("a", "x")
    engine.tick()
    engine.tick()
    engine.tick()
    assert [record.tick for record in engine.causal_log] == [2, 3]
    assert engine.dropped_causal_records == 1


def test_episode_transient_state_resets_before_feedback_updates_persistent_state():
    class StatefulCell:
        cell_id = "memory"
        initial_persistent_state = (7,)
        initial_transient_state = ()

        def step(self, packets, transient_state, operation_budget):
            next_state = transient_state + tuple(packet.payload for packet in packets)
            return CellResult((), max(1, len(packets)), next_state)

        def learn(self, packets, persistent_state, operation_budget):
            next_state = persistent_state + tuple(packet.payload for packet in packets)
            return CellResult((), max(1, len(packets)), next_state)

    cell = StatefulCell()
    engine = Engine(
        [cell],
        [(None, "memory", "observation"), (None, "memory", "reward")],
    )
    engine.inject("memory", "observation", (1, 2))
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    assert engine.transient_state("memory") == ((1, 2),)
    assert engine.persistent_state("memory") == (7,)

    engine.end_episode([Packet(None, "memory", "reward", (1,))])
    assert not engine.episode_active
    assert engine.transient_state("memory") == ()
    assert engine.persistent_state("memory") == (7,)
    assert engine.causal_log[-1].phase is PacketPhase.ACTIVITY
    with pytest.raises(RuntimeError, match="messages are pending"):
        engine.begin_episode()
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    assert engine.persistent_state("memory") == (7, (1,))
    assert engine.causal_log[-1].phase is PacketPhase.FEEDBACK

    engine.begin_episode()
    assert engine.episode_active
    assert engine.is_quiescent
    engine.inject("memory", "observation", (3,))
    engine.tick()
    assert engine.transient_state("memory") == ((3,),)
    assert engine.persistent_state("memory") == (7, (1,))


def test_post_episode_feedback_has_its_own_bounded_tick_phase():
    learned = []

    class LearningCell(Forward):
        def __init__(self):
            super().__init__("a", "a")

        def learn(self, packets, persistent_state, operation_budget):
            learned.extend(packets)
            return CellResult(state=persistent_state)

    cell = LearningCell()
    engine = Engine([cell], [(None, "a", "reward")], max_ticks=1)
    engine.tick()  # Spend the one active tick while remaining quiescent.
    engine.end_episode([Packet(None, "a", "reward")])
    result = engine.run_until_quiescent()
    assert result.status is RunStatus.QUIESCENT
    assert result.ticks == 1
    assert len(learned) == 1


def test_feedback_cannot_be_injected_during_activity_or_end_with_pending_work():
    engine = Engine(
        [Forward("a", "a")],
        [(None, "a", "x"), ("a", "a", "x"), (None, "a", "feedback")],
    )
    with pytest.raises(ValueError, match="only by end_episode"):
        engine.submit(Packet(None, "a", "feedback", phase=PacketPhase.FEEDBACK))
    engine.inject("a", "x")
    with pytest.raises(RuntimeError, match="to quiescence"):
        engine.end_episode([Packet(None, "a", "feedback")])


def test_activity_cannot_be_submitted_after_episode_end():
    engine = Engine([Forward("a", "a")], [(None, "a", "x")])
    engine.end_episode()
    with pytest.raises(RuntimeError, match="only be submitted during an episode"):
        engine.inject("a", "x")
