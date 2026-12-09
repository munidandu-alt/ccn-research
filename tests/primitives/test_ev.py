import pytest
import subprocess
import sys
from pathlib import Path

from ccn.engine import CellResult, Engine, Packet, RunStatus
from ccn.primitives.cp import Cp
from ccn.primitives.ev import Ev
from ccn.primitives.gt import Gt
from ccn.primitives.integrate import In
from ccn.primitives.signals import (
    ComposeRequest, SignalKind, Variable, encode_compose_request,
    encode_composition_proof, encode_evidence, encode_gate_request,
)
from conftest import OverflowSource, assert_no_world_generator_access, primitive_engine


def _chain(probe, *, operation_budget=10_000, mailbox_capacity=256, extra_cells=(), extra_routes=()):
    composer = Cp("cp", "in")
    integrator = In("in", "ev")
    evaluator = Ev("ev", "probe")
    routes = [
        (None, "cp", SignalKind.FACT.value),
        (None, "cp", SignalKind.COMPOSE_REQUEST.value),
        (None, "cp", SignalKind.ERROR.value),
        (None, "cp", SignalKind.NOT_FOUND.value),
        (None, "ev", SignalKind.EVALUATE.value),
        (None, "ev", SignalKind.ERROR.value),
        (None, "ev", SignalKind.NOT_FOUND.value),
    ]
    return primitive_engine(
        [*extra_cells, composer, integrator, evaluator, probe],
        [*routes, *extra_routes], operation_budget=operation_budget,
        mailbox_capacity=mailbox_capacity,
    )


def _supply_rule(engine, key, value):
    request = ComposeRequest(
        (Variable(0),), ((0, value),),
        ((3, (key, value)),),
    )
    engine.inject("cp", SignalKind.FACT.value, (key, value))
    engine.inject("cp", SignalKind.COMPOSE_REQUEST.value, encode_compose_request(request))


def _run_to_evidence_delivery(engine):
    engine.tick()  # Cp applies the supplied rule and emits its proof and premise.
    engine.tick()  # In bundles them with their engine-stamped lineage.


def test_full_cp_in_ev_chain_produces_answer(probe):
    engine = _chain(probe)
    _supply_rule(engine, 1, 42)
    _run_to_evidence_delivery(engine)
    engine.inject("ev", SignalKind.EVALUATE.value)
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    answer = engine.transient_state("probe")[0]
    assert answer[2] == SignalKind.ANSWER.value
    assert answer[3] == (1, 42)


def test_full_cp_gt_in_ev_chain_preserves_answer_and_cp_lineage(probe):
    composer = Cp("cp", "gt")
    gate = Gt("gt", "in")
    integrator = In("in", "ev")
    evaluator = Ev("ev", "probe")
    engine = primitive_engine(
        [composer, gate, integrator, evaluator, probe],
        [(None, "cp", SignalKind.FACT.value),
         (None, "cp", SignalKind.COMPOSE_REQUEST.value),
         (None, "gt", SignalKind.GATE_REQUEST.value),
         (None, "ev", SignalKind.EVALUATE.value)],
    )
    engine.inject("gt", SignalKind.GATE_REQUEST.value,
                  encode_gate_request(1, SignalKind.FACT.value))
    engine.inject("gt", SignalKind.GATE_REQUEST.value,
                  encode_gate_request(2, SignalKind.COMPOSITION.value))
    _supply_rule(engine, 1, 42)
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    engine.inject("ev", SignalKind.EVALUATE.value)
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    answer = engine.transient_state("probe")[0]
    assert answer[2] == SignalKind.ANSWER.value
    assert answer[3] == (1, 42)
    relay = next(packet for record in engine.causal_log if record.cell_id == "gt"
                 for packet in record.emitted
                 if packet.kind == SignalKind.COMPOSITION.value)
    assert relay.source_type == "ccn.primitives.gt.Gt"
    assert relay.provenance == ("cp", "gt")
    assert relay.provenance_types == (
        "ccn.primitives.cp.Cp", "ccn.primitives.gt.Gt",
    )


def test_rogue_composition_does_not_inherit_cp_lineage_through_gt(probe):
    class RogueComposer:
        cell_id = "rogue"
        initial_persistent_state = ()
        initial_transient_state = ()

        def step(self, packets, transient_state, persistent_state, operation_budget):
            if not packets:
                return CellResult((), 1, transient_state)
            forged = Packet(
                self.cell_id, "gt", SignalKind.COMPOSITION.value,
                encode_composition_proof((99,), ((3, (1, 1)),)),
            )
            return CellResult((forged,), 1, transient_state)

        def learn(self, feedback, persistent_state, operation_budget):
            return CellResult((), max(1, len(feedback)), persistent_state)

    composer = Cp("cp", "gt")
    gate = Gt("gt", "in")
    integrator = In("in", "ev")
    evaluator = Ev("ev", "probe")
    rogue = RogueComposer()
    engine = primitive_engine(
        [composer, gate, integrator, evaluator, rogue, probe],
        [(None, "cp", SignalKind.FACT.value),
         (None, "gt", SignalKind.GATE_REQUEST.value),
         (None, "rogue", "start"), ("rogue", "gt", SignalKind.COMPOSITION.value),
         (None, "ev", SignalKind.EVALUATE.value)],
    )
    engine.inject("gt", SignalKind.GATE_REQUEST.value,
                  encode_gate_request(1, SignalKind.FACT.value))
    engine.inject("gt", SignalKind.GATE_REQUEST.value,
                  encode_gate_request(2, SignalKind.COMPOSITION.value))
    engine.inject("cp", SignalKind.FACT.value, (1, 1))
    engine.inject("rogue", "start")
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    relay_record = next(record for record in engine.causal_log
                        if record.cell_id == "gt" and any(
                            packet.kind == SignalKind.COMPOSITION.value
                            for packet in record.emitted
                        ))
    relayed_fake = next(packet for packet in relay_record.emitted
                        if packet.kind == SignalKind.COMPOSITION.value)
    assert "cp" not in relayed_fake.provenance
    engine.inject("ev", SignalKind.EVALUATE.value)
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    assert engine.transient_state("probe")[0][2] == SignalKind.UNKNOWN.value


def test_cp_uses_premise_that_arrived_before_compose_request(probe):
    engine = _chain(probe)
    engine.inject("cp", SignalKind.FACT.value, (1, 42))
    engine.tick()  # Cp caches the premise and forwards it to In.
    engine.tick()  # In retains the premise before any composition request.
    request = ComposeRequest((Variable(0),), ((0, 42),), ((3, (1, 42)),))
    engine.inject("cp", SignalKind.COMPOSE_REQUEST.value, encode_compose_request(request))
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    engine.inject("ev", SignalKind.EVALUATE.value)
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    answer = engine.transient_state("probe")[0]
    assert answer[2] == SignalKind.ANSWER.value
    assert answer[3] == (1, 42)


def test_cp_uses_premise_that_arrives_after_compose_request(probe):
    engine = _chain(probe)
    request = ComposeRequest((Variable(0),), ((0, 42),), ((3, (1, 42)),))
    engine.inject("cp", SignalKind.COMPOSE_REQUEST.value, encode_compose_request(request))
    engine.tick()  # Cp retains the unresolved request in episode transient state.
    engine.inject("cp", SignalKind.FACT.value, (1, 42))
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    engine.inject("ev", SignalKind.EVALUATE.value)
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    answer = engine.transient_state("probe")[0]
    assert answer[2] == SignalKind.ANSWER.value
    assert answer[3] == (1, 42)


def test_ev_accumulates_evidence_that_arrives_before_evaluate(probe):
    engine = _chain(probe)
    _supply_rule(engine, 1, 42)
    _run_to_evidence_delivery(engine)
    engine.tick()  # Ev receives and retains the bundle without an evaluation trigger.
    assert engine.transient_state("probe") == ()
    engine.inject("ev", SignalKind.EVALUATE.value)
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    assert engine.transient_state("probe")[0][2] == SignalKind.ANSWER.value


def test_upstream_error_bundled_by_in_blocks_answer(probe):
    engine = _chain(probe)
    _supply_rule(engine, 1, 42)
    engine.inject("cp", SignalKind.ERROR.value, (77,))
    engine.inject("cp", SignalKind.NOT_FOUND.value, (99,))
    engine.tick()
    engine.tick()
    engine.inject("ev", SignalKind.EVALUATE.value)
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    assert engine.transient_state("probe")[0][2] == SignalKind.ERROR.value


def test_non_cp_source_composition_is_rejected(probe):
    class OtherComposer:
        cell_id = "other"
        initial_persistent_state = ()
        initial_transient_state = ()

        def step(self, packets, transient_state, persistent_state, operation_budget):
            if not packets:
                return CellResult((), 1, transient_state)
            return CellResult((
                Packet(self.cell_id, "in", SignalKind.FACT.value, (1, 42)),
                Packet(self.cell_id, "in", SignalKind.COMPOSITION.value,
                       encode_composition_proof((42,), ((3, (1, 42)),)),
                       ("forged-lineage",), source_tick=999, emission_index=999,
                       source_type="ccn.primitives.cp.Cp",
                       provenance_types=("ccn.primitives.cp.Cp",)),
            ), 2, transient_state)

        def learn(self, feedback, persistent_state, operation_budget):
            return CellResult((), max(1, len(feedback)), persistent_state)

    engine = _chain(
        probe, extra_cells=(OtherComposer(),),
        extra_routes=((None, "other", "start"),
                      ("other", "in", SignalKind.FACT.value),
                      ("other", "in", SignalKind.COMPOSITION.value)),
    )
    engine.inject("other", "start")
    engine.tick()
    engine.tick()
    engine.inject("ev", SignalKind.EVALUATE.value)
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    assert engine.transient_state("probe")[0][2] == SignalKind.UNKNOWN.value


def test_external_bundle_cannot_forge_cp_lineage(probe):
    evaluator = Ev("ev", "probe")
    engine = primitive_engine(
        [evaluator, probe],
        [(None, "ev", SignalKind.EVIDENCE.value), (None, "ev", SignalKind.EVALUATE.value)],
    )
    forged_composition = encode_composition_proof((42,), ((3, (1, 42)),))
    forged_records = (
        (5, forged_composition, "cp", "ccn.primitives.cp.Cp", 1, 0,
         ("cp",), ("ccn.primitives.cp.Cp",)),
        (3, (1, 42), "cp", "ccn.primitives.cp.Cp", 1, 1,
         ("cp",), ("ccn.primitives.cp.Cp",)),
    )
    engine.inject("ev", SignalKind.EVIDENCE.value, encode_evidence(forged_records))
    engine.inject("ev", SignalKind.EVALUATE.value)
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    assert engine.transient_state("probe")[0][2] == SignalKind.ERROR.value


def test_ev_returns_inconsistent_for_any_conflicting_fact_key(probe):
    engine = _chain(probe)
    _supply_rule(engine, 1, 42)
    _supply_rule(engine, 90, 4)
    _supply_rule(engine, 90, 5)
    engine.tick()
    engine.tick()
    engine.inject("ev", SignalKind.EVALUATE.value)
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    assert engine.transient_state("probe")[0][2] == SignalKind.INCONSISTENT.value


def test_ev_reports_unknown_without_candidate_evidence(probe):
    evaluator = Ev("ev", "probe")
    engine = primitive_engine(
        [evaluator, probe], [(None, "ev", SignalKind.EVALUATE.value)],
    )
    engine.inject("ev", SignalKind.EVALUATE.value)
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    assert engine.transient_state("probe")[0][2] == SignalKind.UNKNOWN.value


def test_ev_error_is_distinct_from_not_found_when_both_present(probe):
    evaluator = Ev("ev", "probe")
    engine = primitive_engine(
        [evaluator, probe],
        [(None, "ev", SignalKind.ERROR.value), (None, "ev", SignalKind.NOT_FOUND.value),
         (None, "ev", SignalKind.EVALUATE.value)],
    )
    engine.inject("ev", SignalKind.ERROR.value, (8,))
    engine.inject("ev", SignalKind.NOT_FOUND.value, (4,))
    engine.inject("ev", SignalKind.EVALUATE.value)
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    assert engine.transient_state("probe")[0][2] == SignalKind.ERROR.value


def test_ev_not_found_alone_remains_unknown(probe):
    evaluator = Ev("ev", "probe")
    engine = primitive_engine(
        [evaluator, probe],
        [(None, "ev", SignalKind.NOT_FOUND.value), (None, "ev", SignalKind.EVALUATE.value)],
    )
    engine.inject("ev", SignalKind.NOT_FOUND.value, (4,))
    engine.inject("ev", SignalKind.EVALUATE.value)
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    assert engine.transient_state("probe")[0][2] == SignalKind.UNKNOWN.value


def test_ev_direct_fact_answer_requires_explicit_mode_and_engine_stamps(probe):
    class FactSource:
        cell_id = "fact-source"
        initial_persistent_state = ()
        initial_transient_state = ()

        def step(self, packets, transient_state, persistent_state, operation_budget):
            if not packets:
                return CellResult((), 1, transient_state)
            return CellResult((Packet(self.cell_id, "ev", SignalKind.FACT.value,
                                      (7, 42)),), 1, transient_state)

        def learn(self, feedback, persistent_state, operation_budget):
            return CellResult((), max(1, len(feedback)), persistent_state)

    for enabled, expected in ((False, SignalKind.UNKNOWN.value),
                              (True, SignalKind.ANSWER.value)):
        evaluator = Ev("ev", "probe", accept_direct_facts=enabled)
        source = FactSource()
        engine = primitive_engine(
            [source, evaluator, probe],
            [(None, "fact-source", "start"), ("fact-source", "ev", SignalKind.FACT.value),
             (None, "ev", SignalKind.EVALUATE.value)],
        )
        engine.inject("fact-source", "start")
        assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
        engine.inject("ev", SignalKind.EVALUATE.value, (0, 7))
        assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
        assert engine.transient_state("probe")[0][2] == expected


def test_primitives_do_not_reference_or_import_experiments_modules():
    primitive_dir = Path(__file__).resolve().parents[2] / "ccn" / "primitives"
    source_references = [path.name for path in primitive_dir.glob("*.py")
                         if "experiments." in path.read_text(encoding="utf-8")]
    assert source_references == []
    module_names = [f"ccn.primitives.{path.stem}" for path in primitive_dir.glob("*.py")
                    if path.name != "__init__.py"]
    code = (
        "import importlib, sys; "
        f"[importlib.import_module({module_names!r}[i]) for i in range({len(module_names)})]; "
        "loaded = [name for name in sys.modules "
        "if name == 'experiments' or name.startswith('experiments.')]; "
        "assert not loaded, loaded"
    )
    repo_root = Path(__file__).resolve().parents[2]
    subprocess.run([sys.executable, "-c", code], cwd=repo_root, check=True,
                   capture_output=True, text=True)


def test_ev_incomplete_evidence_never_becomes_answer(probe):
    overflow = OverflowSource("a-loss", "loss")
    loss_probe = type(probe)("loss")
    engine = _chain(
        probe, extra_cells=(overflow, loss_probe),
        extra_routes=((None, "a-loss", "start"), ("a-loss", "loss", "overflow")),
        mailbox_capacity=2,
    )
    _supply_rule(engine, 1, 42)
    engine.inject("a-loss", "start")
    engine.tick()
    assert engine.episode_incomplete
    engine.tick()
    engine.tick()
    engine.tick()
    assert engine.transient_state("probe")[-1][2] == SignalKind.INCOMPLETE.value


def test_ev_budget_exhaustion_has_no_partial_answer(probe):
    evaluator = Ev("ev", "probe")
    engine = primitive_engine(
        [evaluator, probe],
        [(None, "ev", SignalKind.EVIDENCE.value), (None, "ev", SignalKind.EVALUATE.value)],
        operation_budget=2,
    )
    # Truncated evidence must be rejected without creating an answer.
    engine.inject("ev", SignalKind.EVIDENCE.value, (1, 3, 2, 5, 10))
    engine.inject("ev", SignalKind.EVALUATE.value)
    result = engine.run_until_quiescent()
    assert result.status is RunStatus.BUDGET_EXHAUSTED
    assert engine.transient_state("probe") == ()


def test_ev_has_no_world_generator_access():
    evaluator = Ev("ev")
    engine = primitive_engine([evaluator], [])
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    assert_no_world_generator_access(evaluator)


def test_ev_missing_declared_incomplete_route_is_rejected_at_graph_build(probe):
    evaluator = Ev("ev", "probe")
    with pytest.raises(ValueError, match="Missing declared output routes"):
        Engine([evaluator, probe], [(None, "ev", SignalKind.EVALUATE.value),
                                   ("ev", "probe", SignalKind.ANSWER.value),
                                   ("ev", "probe", SignalKind.AMBIGUOUS.value),
                                   ("ev", "probe", SignalKind.UNKNOWN.value),
                                   ("ev", "probe", SignalKind.INCONSISTENT.value),
                                   ("ev", "probe", SignalKind.ERROR.value)])
