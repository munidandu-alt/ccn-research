import pytest

from ccn.engine import CellResult, Engine, Packet, RunStatus
from ccn.primitives.ev import Ev
from ccn.primitives.signals import SignalKind, encode_values
from conftest import OverflowSource, assert_no_world_generator_access, primitive_engine


class SuppliedProof:
    """Test source: engine must overwrite this cell's forged packet stamps."""

    cell_id = "proof-source"
    initial_persistent_state = ()
    initial_transient_state = ()

    def step(self, packets, transient_state, persistent_state, operation_budget):
        outputs = []
        for packet in packets:
            outputs.append(Packet(
                "forged-source", "ev", SignalKind.COMPOSITION.value, packet.payload,
                ("forged-lineage",), source_tick=999, emission_index=999,
            ))
            outputs.append(Packet(
                "forged-source", "ev", SignalKind.EVALUATE.value, (),
                ("fake-proof",), source_tick=999, emission_index=999,
            ))
            if packet.kind == "inconsistent-supply":
                outputs.append(Packet(
                    "forged-source", "ev", SignalKind.EVIDENCE.value,
                    (2, 3, 2, 5, 10, 3, 2, 5, 11),
                    ("forged-conflict",), source_tick=999, emission_index=999,
                ))
        return CellResult(tuple(outputs), max(len(packets), len(outputs), 1), transient_state)

    def learn(self, feedback, persistent_state, operation_budget):
        return CellResult((), max(1, len(feedback)), persistent_state)


def _graph(evaluator, probe, **options):
    return primitive_engine(
        [SuppliedProof(), evaluator, probe],
        [(None, "proof-source", "supply"),
         (None, "proof-source", "inconsistent-supply"),
         ("proof-source", "ev", SignalKind.COMPOSITION.value),
         ("proof-source", "ev", SignalKind.EVALUATE.value),
         ("proof-source", "ev", SignalKind.EVIDENCE.value),
         (None, "ev", SignalKind.EVALUATE.value),
         (None, "ev", SignalKind.COMPOSITION.value),
         (None, "ev", SignalKind.ERROR.value),
         (None, "ev", SignalKind.NOT_FOUND.value),
         (None, "ev", SignalKind.INCONSISTENT.value)], **options,
    )


def _supply(engine, values):
    engine.inject("proof-source", "supply", encode_values(values))


def test_ev_answers_only_a_unique_supplied_candidate(probe):
    evaluator = Ev("ev", "probe")
    engine = _graph(evaluator, probe)
    _supply(engine, (42,))
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    observed = engine.transient_state("probe")[0]
    assert observed[2] == SignalKind.ANSWER.value
    assert observed[3] == (1, 42)
    proof = next(packet for record in engine.causal_log for packet in record.received
                 if packet.kind == SignalKind.COMPOSITION.value)
    assert proof.source == "proof-source"
    assert proof.source_tick == 1
    assert proof.emission_index == 0
    assert proof.provenance == ("proof-source",)


def test_ev_abstains_when_supplied_candidates_conflict(probe):
    evaluator = Ev("ev", "probe")
    engine = _graph(evaluator, probe)
    _supply(engine, (1,))
    _supply(engine, (2,))
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    observed = engine.transient_state("probe")[0]
    assert observed[2] == SignalKind.AMBIGUOUS.value
    assert observed[3] == (2, 1, 1, 1, 2)


def test_ev_reports_not_found_without_candidate_evidence(probe):
    evaluator = Ev("ev", "probe")
    engine = _graph(evaluator, probe)
    engine.inject("ev", SignalKind.EVALUATE.value)
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    assert engine.transient_state("probe")[0][2] == SignalKind.UNKNOWN.value


def test_ev_inputs_only_error_and_not_found_remain_unknown(probe):
    evaluator = Ev("ev", "probe")
    engine = _graph(evaluator, probe)
    engine.inject("ev", SignalKind.ERROR.value, (8,))
    engine.inject("ev", SignalKind.NOT_FOUND.value, (4,))
    engine.inject("ev", SignalKind.EVALUATE.value)
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    assert engine.transient_state("probe")[0][2] == SignalKind.UNKNOWN.value


def test_ev_incomplete_evidence_never_becomes_answer(probe):
    evaluator = Ev("ev", "probe")
    overflow = OverflowSource("a-loss", "loss")
    loss_probe = type(probe)("loss")
    engine = primitive_engine(
        [overflow, SuppliedProof(), evaluator, loss_probe, probe],
        [(None, "a-loss", "start"), ("a-loss", "loss", "overflow"),
         (None, "proof-source", "supply"),
         (None, "proof-source", "inconsistent-supply"),
         ("proof-source", "ev", SignalKind.COMPOSITION.value),
         ("proof-source", "ev", SignalKind.EVALUATE.value),
         ("proof-source", "ev", SignalKind.INCONSISTENT.value),
         (None, "ev", SignalKind.EVALUATE.value),
         (None, "ev", SignalKind.COMPOSITION.value)],
        operation_budget=10, mailbox_capacity=2,
    )
    engine.inject("a-loss", "start")
    _supply(engine, (42,))
    engine.tick()
    assert engine.episode_incomplete
    _supply(engine, (43,))
    engine.tick()
    engine.tick()
    assert engine.transient_state("probe")[-1][2] == SignalKind.INCOMPLETE.value


def test_ev_has_no_world_generator_access():
    evaluator = Ev("ev")
    engine = primitive_engine([evaluator], [])
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    assert_no_world_generator_access(evaluator)
def test_ev_budget_exhaustion_has_no_partial_answer(probe):
    evaluator = Ev("ev", "probe")
    engine = _graph(evaluator, probe, operation_budget=3)
    _supply(engine, (42,))
    result = engine.run_until_quiescent()
    assert result.status is RunStatus.BUDGET_EXHAUSTED
    assert engine.transient_state("probe") == ()
    assert engine.causal_log[-1].budget_required == 4


def test_ev_missing_declared_incomplete_route_is_rejected_at_graph_build(probe):
    evaluator = Ev("ev", "probe")
    with pytest.raises(ValueError, match="Missing declared output routes"):
        Engine([evaluator, probe], [(None, "ev", SignalKind.EVALUATE.value),
                                   ("ev", "probe", SignalKind.ANSWER.value),
                                   ("ev", "probe", SignalKind.AMBIGUOUS.value),
                                   ("ev", "probe", SignalKind.UNKNOWN.value),
                                   ("ev", "probe", SignalKind.INCONSISTENT.value),
                                   ("ev", "probe", SignalKind.ERROR.value)])


def test_ev_inconsistent_evidence_blocks_answer(probe):
    evaluator = Ev("ev", "probe")
    engine = _graph(evaluator, probe)
    engine.inject("proof-source", "inconsistent-supply", encode_values((42,)))
    engine.run_until_quiescent()
    outcomes = engine.transient_state("probe")
    assert any(record[2] == SignalKind.INCONSISTENT.value for record in outcomes)
    assert not any(record[2] == SignalKind.ANSWER.value for record in outcomes)


def test_ev_unstamped_external_composition_is_not_a_proof(probe):
    evaluator = Ev("ev", "probe")
    engine = _graph(evaluator, probe)
    engine.inject("ev", SignalKind.COMPOSITION.value, encode_values((42,)))
    engine.inject("ev", SignalKind.EVALUATE.value)
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    assert engine.transient_state("probe")[0][2] == SignalKind.UNKNOWN.value
