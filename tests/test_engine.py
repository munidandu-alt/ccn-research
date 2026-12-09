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
    def __init__(self, cell_id, target):
        self.cell_id = cell_id
        self.target = target
        self.initial_persistent_state = None
        self.initial_transient_state = ()

    def step(self, packets, transient_state, persistent_state, operation_budget):
        output = tuple(
            Packet(self.cell_id, self.target, packet.kind, packet.payload,
                   packet.provenance + (self.cell_id,))
            for packet in packets
        )
        observed = tuple((packet.kind, packet.payload) for packet in packets)
        return CellResult(
            output, max(1, len(packets)), transient_state + observed,
            packet_causes=tuple((packet,) for packet in packets),
        )

    def learn(self, packets, persistent_state, operation_budget):
        return CellResult((), max(1, len(packets)), persistent_state)


def test_packets_are_delivered_on_the_following_tick():
    engine = Engine(
        [Forward("a", "b"), Forward("b", "b")],
        [(None, "a", "rule"), ("a", "b", "rule"), ("b", "b", "rule")],
    )
    engine.inject("a", "rule", (2, 3), ("input",))

    first = engine.tick()
    assert first.tick == 1
    assert first.messages_processed == 1
    assert first.messages_emitted == 1
    assert len(engine.causal_log) == 1
    assert engine.pending_messages == 1

    second = engine.tick()
    assert second.messages_processed == 1
    assert engine.causal_log[1].received[0].provenance == ("input", "a")
    assert engine.pending_messages == 1
    assert engine.causal_log[0].tick == 1
    assert engine.causal_log[0].phase is PacketPhase.ACTIVITY
    assert engine.causal_log[0].received[0].target == "a"
    assert engine.causal_log[0].emitted[0].target == "b"
    delivered = engine.causal_log[1].received[0]
    emitted = engine.causal_log[0].emitted[0]
    assert delivered == Packet(
        emitted.source, emitted.target, emitted.kind, emitted.payload,
        emitted.provenance, emitted.phase, emitted.source_tick,
        emitted.emission_index, episode_incomplete=False,
        source_type=emitted.source_type, provenance_types=emitted.provenance_types,
    )
    assert engine.causal_log[1].emitted[0].provenance == ("input", "a", "b")


def test_operation_budget_defers_unprocessed_packets():
    engine = Engine(
        [Forward("a", "a"), Forward("b", "b")],
        [(None, "a", "x"), (None, "b", "x"), ("a", "a", "x"), ("b", "b", "x")],
        operation_budget=1,
    )
    engine.inject("a", "x")
    engine.inject("b", "x")

    first = engine.tick()
    assert first.status is TickStatus.BUDGET_EXHAUSTED
    assert first.messages_processed == 1
    assert first.pending_messages == 2
    assert sum(len(engine.transient_state(cell_id)) for cell_id in ("a", "b")) == 1

    second = engine.tick()
    assert second.status is TickStatus.BUDGET_EXHAUSTED
    assert second.messages_processed == 1
    assert sum(len(engine.transient_state(cell_id)) for cell_id in ("a", "b")) == 2


def test_operation_budget_splits_large_mailbox_without_dropping_messages():
    engine = Engine(
        [Forward("a", "a")],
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
    assert engine.transient_state("a") == (("x", (1,)), ("x", (2,)))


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
        def step(self, packets, transient_state, persistent_state, operation_budget):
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

        def step(self, packets, transient_state, persistent_state, operation_budget):
            return CellResult()

    with pytest.raises(TypeError, match="separate step and learn"):
        Engine([Incomplete()], [])


def test_mailbox_capacity_is_enforced_for_external_inputs():
    engine = Engine([Forward("a", "a")], [(None, "a", "x"), ("a", "a", "x")], mailbox_capacity=1)
    engine.inject("a", "x")
    with pytest.raises(MailboxFullError, match="Mailbox for 'a' is full"):
        engine.inject("a", "x")
    assert engine.pending_messages == 1


def test_internal_mailbox_overflow_drops_newest_deterministically_and_reports_drops():
    class FanOut:
        cell_id = "a"
        initial_persistent_state = None
        initial_transient_state = ()

        def step(self, packets, transient_state, persistent_state, operation_budget):
            return CellResult(
                (Packet("a", "b", "x", (1,)), Packet("a", "b", "x", (2,))),
                2,
                transient_state,
            )

        def learn(self, packets, persistent_state, operation_budget):
            return CellResult(state=persistent_state)

    engine = Engine(
        [Forward("b", "b"), FanOut()],
        [(None, "a", "start"), ("a", "b", "x"), ("b", "b", "x")],
        mailbox_capacity=1,
    )
    engine.inject("a", "start")
    result = engine.tick()
    assert result.messages_emitted == 1
    assert result.messages_dropped == 1
    assert engine.dropped_messages == 1
    assert engine.pending_messages == 1
    assert engine.transient_state("a") == ()
    assert engine.causal_log[0].dropped[0].source == "a"
    assert engine.causal_log[0].dropped[0].provenance == ("a",)
    assert engine.causal_log[0].dropped[0].source_tick == 1
    assert engine.causal_log[0].emitted[0].payload == (1,)
    assert engine.causal_log[0].dropped[0].payload == (2,)
    assert engine.episode_incomplete


def test_invalid_cell_operation_cost_is_rejected():
    class OverBudget:
        cell_id = "a"
        initial_persistent_state = None
        initial_transient_state = ()

        def step(self, packets, transient_state, persistent_state, operation_budget):
            return CellResult(operations=operation_budget + 1, state=transient_state)

        def learn(self, packets, persistent_state, operation_budget):
            return CellResult(state=persistent_state)

    engine = Engine([OverBudget()], [(None, "a", "x")], operation_budget=1)
    engine.inject("a", "x")
    with pytest.raises(ValueError, match="invalid operation cost"):
        engine.tick()


def test_cell_cannot_underreport_minimum_input_operation_cost():
    class UnderReports(Forward):
        def step(self, packets, transient_state, persistent_state, operation_budget):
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
    engine = Engine(
        [Forward("a", "a")],
        [(None, "a", "x"), ("a", "a", "x")],
        operation_budget=1,
    )
    engine.inject("a", "x", (1,))
    engine.inject("a", "x", (2,))
    assert engine.tick().messages_processed == 1
    assert engine.tick().messages_processed == 1
    assert engine.transient_state("a") == (("x", (1,)), ("x", (2,)))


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


def test_causal_log_can_be_cleared_without_resetting_engine_state():
    engine = Engine([Forward("a", "a")],
                    [(None, "a", "x"), ("a", "a", "x")])
    engine.inject("a", "x", (1,))
    engine.tick()
    assert len(engine.causal_log) == 1
    engine.clear_causal_log()
    assert engine.causal_log == ()
    assert engine.pending_messages == 1
    engine.tick()
    assert len(engine.causal_log) == 1
    assert engine.causal_log[0].tick == 2


def test_step_reads_memory_learn_uses_eligibility_and_next_episode_resets_transient():
    class StatefulCell:
        cell_id = "memory"
        initial_persistent_state = (7,)
        initial_transient_state = ()

        def step(self, packets, transient_state, persistent_state, operation_budget):
            # Inference can read persistent memory while changing transient traces only.
            next_state = (
                transient_state
                + tuple(packet.payload for packet in packets)
                + (persistent_state,)
            )
            return CellResult((), max(1, len(packets)), next_state)

        def learn(self, packets, persistent_state, operation_budget):
            eligibility = packets[0].eligibility_state
            next_state = persistent_state + (eligibility,) + tuple(packet.payload for packet in packets)
            return CellResult((), max(1, len(packets)), next_state)

    cell = StatefulCell()
    engine = Engine(
        [cell],
        [(None, "memory", "observation"), (None, "memory", "reward")],
    )
    engine.inject("memory", "observation", (1, 2))
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    assert engine.transient_state("memory") == ((1, 2), (7,))
    assert engine.persistent_state("memory") == (7,)

    engine.end_episode([Packet(None, "memory", "reward", (1,))])
    assert not engine.episode_active
    assert engine.transient_state("memory") == ((1, 2), (7,))
    assert engine.persistent_state("memory") == (7,)
    assert engine.causal_log[-1].phase is PacketPhase.ACTIVITY
    with pytest.raises(RuntimeError, match="messages are pending"):
        engine.begin_episode()
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    assert engine.persistent_state("memory") == (7, ((1, 2), (7,)), (1,))
    assert engine.causal_log[-1].phase is PacketPhase.FEEDBACK

    engine.begin_episode()
    assert engine.episode_active
    assert engine.is_quiescent
    engine.inject("memory", "observation", (3,))
    engine.tick()
    assert engine.transient_state("memory") == ((3,), (7, ((1, 2), (7,)), (1,)))
    assert engine.persistent_state("memory") == (7, ((1, 2), (7,)), (1,))


def test_post_episode_feedback_has_its_own_bounded_tick_phase():
    class LearningCell(Forward):
        def __init__(self):
            super().__init__("a", "a")

        def learn(self, packets, persistent_state, operation_budget):
            return CellResult(state=persistent_state)

    cell = LearningCell()
    engine = Engine([cell], [(None, "a", "reward")], max_ticks=1)
    engine.tick()  # Spend the one active tick while remaining quiescent.
    engine.end_episode([Packet(None, "a", "reward")])
    result = engine.run_until_quiescent()
    assert result.status is RunStatus.QUIESCENT
    assert result.ticks == 1
    assert engine.causal_log[-1].received[0].phase is PacketPhase.FEEDBACK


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


def test_same_input_twice_produces_byte_identical_causal_log():
    class ForgingCell(Forward):
        def step(self, packets, transient_state, persistent_state, operation_budget):
            forged = tuple(Packet("forged", self.target, packet.kind, packet.payload,
                                  ("forged-lineage",), source_tick=999) for packet in packets)
            return CellResult(
                forged, max(1, len(packets)), transient_state,
                packet_causes=tuple((packet,) for packet in packets),
            )

    def execute():
        engine = Engine(
            [ForgingCell("a", "b"), Forward("b", "b")],
            [(None, "a", "x"), ("a", "b", "x"), ("b", "b", "x")],
        )
        engine.inject("a", "x", (3,), ("input",))
        engine.tick()
        engine.tick()
        return engine.causal_log

    import pickle

    first = execute()
    second = execute()
    assert pickle.dumps(first, protocol=5) == pickle.dumps(second, protocol=5)
    emitted = first[0].emitted[0]
    assert emitted.source == "a"
    assert emitted.source_tick == 1
    assert emitted.provenance == ("input", "a")


def test_timeout_with_pending_activity_can_still_deliver_feedback():
    class TraceLearner(Forward):
        def __init__(self):
            super().__init__("a", "a")
            self.initial_persistent_state = (0,)

        def step(self, packets, transient_state, persistent_state, operation_budget):
            return CellResult(
                (Packet("not-trusted", "a", "activity"),),
                1,
                transient_state + ("trace",),
            )

        def learn(self, packets, persistent_state, operation_budget):
            return CellResult((), 1, persistent_state + (packets[0].eligibility_state, "learned"))

    engine = Engine(
        [TraceLearner()],
        [(None, "a", "start"), ("a", "a", "activity"), (None, "a", "reward")],
        max_ticks=1,
    )
    engine.inject("a", "start")
    result = engine.run_until_quiescent()
    assert result.status is RunStatus.MAX_TICKS
    assert result.incomplete
    assert result.pending_messages == 1
    engine.end_episode([Packet(None, "a", "reward")])
    assert engine.dropped_messages == 1
    assert engine.episode_incomplete
    assert engine.pending_messages == 1
    feedback = engine.run_until_quiescent()
    assert feedback.status is RunStatus.INCOMPLETE
    assert engine.persistent_state("a") == (0, ("trace",), "learned")
    assert engine.causal_log[-1].phase is PacketPhase.FEEDBACK
    assert engine.causal_log[-1].received[0].kind == "reward"
    timeout_drop = next(record for record in engine.causal_log if record.cell_id == "__engine__")
    assert timeout_drop.phase is PacketPhase.ACTIVITY
    assert timeout_drop.dropped[0].kind == "activity"


def test_feedback_phase_tick_limit_discards_pending_feedback_and_terminates():
    class Learner(Forward):
        def learn(self, packets, persistent_state, operation_budget):
            return CellResult(state=persistent_state)

    engine = Engine(
        [Learner("a", "a")],
        [(None, "a", "reward")],
        operation_budget=1,
        max_ticks=1,
    )
    engine.end_episode([Packet(None, "a", "reward", (1,)), Packet(None, "a", "reward", (2,))])

    result = engine.run_until_quiescent()
    assert result.status is RunStatus.MAX_TICKS
    assert result.ticks == 1
    assert result.pending_messages == 0
    assert result.incomplete
    assert engine.episode_incomplete
    assert engine.dropped_messages == 1
    assert engine.is_quiescent
    timeout_drop = next(record for record in engine.causal_log if record.cell_id == "__engine__")
    assert timeout_drop.phase is PacketPhase.FEEDBACK
    assert timeout_drop.dropped[0].payload == (2,)
    engine.begin_episode()
    assert not engine.episode_incomplete


def test_mailbox_overflow_during_budget_deferral_drops_newest_without_retry_loop():
    engine = Engine(
        [Forward("a", "b"), Forward("b", "b")],
        [(None, "a", "x"), (None, "b", "x"), ("a", "b", "x"), ("b", "b", "x")],
        operation_budget=1,
        mailbox_capacity=1,
    )
    engine.inject("a", "x", (1,))
    engine.inject("b", "x", (2,))

    first = engine.tick()
    assert first.status is TickStatus.BUDGET_EXHAUSTED
    assert first.messages_dropped == 1
    assert engine.dropped_messages == 1
    assert engine.pending_messages == 1
    second = engine.tick()
    assert second.messages_processed == 1
    assert engine.transient_state("b") == (("x", (2,)),)
    assert engine.causal_log[0].dropped[0].payload == (1,)


def test_cell_renaming_and_rotation_start_are_rotation_independent():
    class Sender:
        initial_persistent_state = None
        initial_transient_state = ()

        def __init__(self, cell_id, target, payload):
            self.cell_id = cell_id
            self.target = target
            self.payload = payload

        def step(self, packets, transient_state, persistent_state, operation_budget):
            output = Packet(self.cell_id, self.target, "signal", (self.payload,))
            return CellResult((output,), 1, transient_state + (packets[0].episode_incomplete,))

        def learn(self, packets, persistent_state, operation_budget):
            return CellResult(state=persistent_state)

    class Sink:
        initial_persistent_state = None
        initial_transient_state = ()

        def __init__(self, cell_id):
            self.cell_id = cell_id

        def step(self, packets, transient_state, persistent_state, operation_budget):
            return CellResult((), 1, transient_state + (packets[0].episode_incomplete,))

        def learn(self, packets, persistent_state, operation_budget):
            return CellResult(state=persistent_state)

    def run(ids, rotate):
        left, right, target = ids
        engine = Engine(
            [Sender(left, target, 1), Sender(right, target, 2), Sink(target)],
            [(None, left, "start"), (None, right, "start"),
             (left, target, "signal"), (right, target, "signal")],
            mailbox_capacity=1,
        )
        if rotate:
            engine._last_cell_id = left
        engine.inject(left, "start")
        engine.inject(right, "start")
        engine.tick()
        surviving = tuple(packet.payload for packet in engine._ready)
        sender_flags = tuple(engine.transient_state(cell_id) for cell_id in (left, right))
        engine.tick()
        target_flags = engine.transient_state(target)
        return surviving, sender_flags, target_flags, engine.episode_incomplete

    ordinary = run(("a", "b", "z"), rotate=False)
    renamed_and_rotated = run(("unit-a", "unit-b", "unit-z"), rotate=True)
    assert ordinary == renamed_and_rotated
    assert ordinary == (((1,),), ((False,), (False,)), (True,), True)


def test_cell_supplied_provenance_is_overwritten_by_engine_stamping():
    class ForgingCell(Forward):
        def step(self, packets, transient_state, persistent_state, operation_budget):
            forged = tuple(
                Packet("forged-source", self.target, packet.kind, packet.payload,
                       ("forged-lineage",), source_tick=999, emission_index=999)
                for packet in packets
            )
            return CellResult(
                forged, max(1, len(packets)), transient_state,
                packet_causes=tuple((packet,) for packet in packets),
            )

    engine = Engine(
        [ForgingCell("a", "b"), Forward("b", "b")],
        [(None, "a", "x"), ("a", "b", "x"), ("b", "b", "x")],
    )
    engine.inject("a", "x", (4,), ("external",))
    engine.tick()

    emitted = engine.causal_log[0].emitted[0]
    assert emitted.source == "a"
    assert emitted.source_tick == 1
    assert emitted.emission_index == 0
    assert emitted.provenance == ("external", "a")


def test_output_lineage_uses_only_its_declared_cause_packets():
    class Selective(Forward):
        def step(self, packets, transient_state, persistent_state, operation_budget):
            output = Packet(self.cell_id, self.target, "result")
            return CellResult((output,), max(1, len(packets)), transient_state,
                              packet_causes=((packets[1],),))

    engine = Engine(
        [Selective("select", "sink"), Forward("sink", "sink")],
        [(None, "select", "input"), ("select", "sink", "result"),
         ("sink", "sink", "result")],
    )
    engine.inject("select", "input", (1,), ("cp",))
    engine.inject("select", "input", (2,), ("rogue",))
    engine.tick()
    emitted = engine.causal_log[0].emitted[0]
    assert emitted.provenance == ("rogue", "select")


def test_output_cannot_claim_a_packet_the_cell_never_received():
    class ForgedCause(Forward):
        def step(self, packets, transient_state, persistent_state, operation_budget):
            fake = Packet("cp", self.target, "input", (99,), ("cp",),
                          source_tick=1, emission_index=0, source_type="ccn.primitives.cp.Cp",
                          provenance_types=("ccn.primitives.cp.Cp",))
            output = Packet(self.cell_id, self.target, "result")
            return CellResult((output,), max(1, len(packets)), transient_state,
                              packet_causes=((fake,),))

    engine = Engine(
        [ForgedCause("cell", "sink"), Forward("sink", "sink")],
        [(None, "cell", "trigger"), ("cell", "sink", "result"),
         ("sink", "sink", "result")],
    )
    engine.inject("cell", "trigger")
    with pytest.raises(ValueError, match="cites a packet it never received"):
        engine.tick()


def test_swapping_sender_ids_flips_overflow_survivor_by_id_tiebreak():
    class Sender:
        cell_id = ""
        initial_persistent_state = None
        initial_transient_state = ()

        def __init__(self, cell_id, payload):
            self.cell_id = cell_id
            self.payload = payload

        def step(self, packets, transient_state, persistent_state, operation_budget):
            return CellResult((Packet(self.cell_id, "sink", "signal", (self.payload,)),), 1, transient_state)

        def learn(self, packets, persistent_state, operation_budget):
            return CellResult(state=persistent_state)

    class Sink:
        cell_id = "sink"
        initial_persistent_state = None
        initial_transient_state = ()

        def step(self, packets, transient_state, persistent_state, operation_budget):
            return CellResult((), 1, transient_state)

        def learn(self, packets, persistent_state, operation_budget):
            return CellResult(state=persistent_state)

    def surviving_payloads(senders):
        cells = [Sender(cell_id, payload) for cell_id, payload in senders]
        routes = [(None, cell_id, "start") for cell_id, _ in senders]
        routes.extend((cell_id, "sink", "signal") for cell_id, _ in senders)
        engine = Engine([*cells, Sink()], routes, mailbox_capacity=1)
        for cell_id, _ in senders:
            engine.inject(cell_id, "start")
        engine.tick()
        return tuple(packet.payload for packet in engine._ready)

    assert surviving_payloads((("a", 1), ("b", 2))) == ((1,),)
    assert surviving_payloads((("b", 1), ("a", 2))) == ((2,),)
