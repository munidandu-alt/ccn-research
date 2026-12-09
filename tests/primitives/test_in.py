import pytest

from ccn.engine import Engine, RunStatus
from ccn.primitives.integrate import In
from ccn.primitives.signals import SignalKind
from conftest import OverflowSource, assert_no_world_generator_access, primitive_engine


def test_in_bundles_typed_evidence_without_changing_payloads(probe):
    integrator = In("in", "probe")
    engine = primitive_engine(
        [integrator, probe],
        [(None, "in", SignalKind.SYMBOL.value), (None, "in", SignalKind.FACT.value)],
    )
    engine.inject("in", SignalKind.SYMBOL.value, (12,))
    engine.inject("in", SignalKind.FACT.value, (3, 12))

    result = engine.run_until_quiescent()

    assert result.status is RunStatus.QUIESCENT
    bundled = engine.transient_state("probe")[0]
    assert bundled[2] == SignalKind.EVIDENCE.value
    assert bundled[3][0] == 2
    assert {(record[0], record[1]) for record in engine.transient_state("in")} == {
        (1, (12,)), (3, (3, 12)),
    }


def test_in_marks_conflicting_facts_inconsistent_and_preserves_both(probe):
    integrator = In("in", "probe")
    engine = primitive_engine(
        [integrator, probe], [(None, "in", SignalKind.FACT.value)],
    )
    engine.inject("in", SignalKind.FACT.value, (5, 10))
    engine.inject("in", SignalKind.FACT.value, (5, 11))
    engine.inject("in", SignalKind.FACT.value, (5, 11))  # Duplicate support cannot vote away conflict.
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    assert {(record[0], record[1]) for record in engine.transient_state("in")} == {
        (3, (5, 10)), (3, (5, 11)),
    }
    emitted = engine.transient_state("probe")
    evidence = next(packet for packet in emitted if packet[2] == SignalKind.EVIDENCE.value)
    inconsistent = next(packet for packet in emitted if packet[2] == SignalKind.INCONSISTENT.value)
    assert evidence[3][0] == 2
    assert inconsistent[3] == (1, 5)


def test_in_emits_incomplete_instead_of_bundling_incomplete_evidence(probe):
    integrator = In("in", "probe")
    overflow = OverflowSource("a-loss", "loss")
    loss_probe = type(probe)("loss")
    engine = primitive_engine(
        [overflow, integrator, loss_probe, probe],
        [(None, "a-loss", "start"), ("a-loss", "loss", "overflow"),
         (None, "in", SignalKind.SYMBOL.value)],
        operation_budget=10, mailbox_capacity=2,
    )
    engine.inject("a-loss", "start")
    engine.inject("in", SignalKind.SYMBOL.value, (8,))
    engine.tick()
    assert engine.episode_incomplete
    engine.inject("in", SignalKind.SYMBOL.value, (9,))
    engine.tick()
    engine.tick()

    assert engine.transient_state("probe")[-1][2] == SignalKind.INCOMPLETE.value


def test_in_budget_exhaustion_has_no_partial_evidence(probe):
    integrator = In("in", "probe")
    engine = primitive_engine(
        [integrator, probe], [(None, "in", SignalKind.SYMBOL.value)], operation_budget=3,
    )
    engine.inject("in", SignalKind.SYMBOL.value, (12,))
    result = engine.run_until_quiescent()
    assert result.status is RunStatus.BUDGET_EXHAUSTED
    assert engine.causal_log[-1].budget_required == 11
    assert engine.transient_state("probe") == ()


def test_in_has_no_world_generator_access():
    integrator = In("in")
    engine = primitive_engine([integrator], [])
    assert engine.run_until_quiescent().status is RunStatus.QUIESCENT
    assert_no_world_generator_access(integrator)


def test_in_missing_declared_incomplete_route_is_rejected_at_graph_build(probe):
    integrator = In("in", "probe")
    with pytest.raises(ValueError, match="Missing declared output routes"):
        Engine([integrator, probe], [(None, "in", SignalKind.SYMBOL.value),
                                    ("in", "probe", SignalKind.EVIDENCE.value)])
