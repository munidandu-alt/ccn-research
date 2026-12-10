from dataclasses import FrozenInstanceError, dataclass, fields
import subprocess
import sys
from pathlib import Path

import pytest

from ccn.engine import CellResult, Engine, Packet
from ccn.primitives.hypothesis import (
    M6_CANDIDATES, AssociativityLaw, CandidateArchive, CommutativityLaw,
    ConstantLaw, Hp, IdentityLaw, IdempotenceLaw, ProjectionLaw,
    independent_checks,
)
from ccn.primitives.law import LawCheck, ViolationPredicate
from ccn.primitives.signals import SignalKind
from experiments.worlds_m12 import split, world


@dataclass(frozen=True, slots=True)
class ProposalSink:
    cell_id: str = "sink"
    initial_persistent_state: tuple = ()
    initial_transient_state: tuple = ()
    output_kinds = frozenset()

    def step(self, packets, transient_state, persistent_state, operation_budget):
        indexes = tuple(packet.payload[0] for packet in packets
                        if packet.kind == SignalKind.CANDIDATE_PROPOSAL.value)
        return CellResult((), max(1, len(packets)), transient_state + indexes)

    def learn(self, feedback, persistent_state, operation_budget):
        return CellResult((), max(1, len(feedback)), persistent_state)


def test_grammar_has_exactly_21_candidates_in_canonical_order():
    ids = tuple(candidate.law_id for candidate in M6_CANDIDATES)
    assert len(M6_CANDIDATES) == 21
    assert ids == (
        "ASSOCIATIVITY", "COMMUTATIVITY",
        *(f"IDENTITY:{value}" for value in range(8)),
        "IDEMPOTENCE", "PROJECTION:LEFT", "PROJECTION:RIGHT",
        *(f"CONSTANT:{value}" for value in range(8)),
    )
    assert len(set(ids)) == 21


def test_hp_enumerates_candidates_through_engine_in_canonical_order():
    hp = Hp("hp", "sink")
    sink = ProposalSink()
    routes = {
        (None, "hp", SignalKind.HYPOTHESIS_ENUMERATE.value),
        *(("hp", "sink", kind) for kind in Hp.output_kinds),
    }
    engine = Engine([hp, sink], routes)
    engine.inject("hp", SignalKind.HYPOTHESIS_ENUMERATE.value)
    result = engine.run_until_quiescent()
    assert result.status.name == "QUIESCENT"
    assert engine.transient_state("sink") == tuple(range(21))
    assert engine.transient_state("hp") == tuple(range(21))
    engine.inject("hp", SignalKind.HYPOTHESIS_ENUMERATE.value)
    engine.run_until_quiescent()
    assert engine.transient_state("sink") == tuple(range(21))


def test_candidate_archive_is_immutable_deduplicated_and_bounded_at_21():
    archive = CandidateArchive()
    for candidate in M6_CANDIDATES:
        archive = archive.add(candidate)
    assert len(archive.candidates) == 21
    assert archive.add(M6_CANDIDATES[0]) is archive
    with pytest.raises(FrozenInstanceError):
        archive.candidates = ()
    with pytest.raises(ValueError):
        CandidateArchive(M6_CANDIDATES + (M6_CANDIDATES[0],))


@pytest.mark.parametrize("candidate", [
    *(IdentityLaw(value) for value in range(8)),
    IdempotenceLaw(), ProjectionLaw("left"), ProjectionLaw("right"),
    *(ConstantLaw(value) for value in range(8)),
])
def test_single_fact_check_eligibility_is_value_independent(candidate):
    keys = {(a, b) for a in range(8) for b in range(8)}
    facts_a = {key: (key[0] + key[1]) % 8 for key in keys}
    facts_b = {key: (key[0] * 3 + key[1] * 5 + 1) % 8 for key in keys}
    checks_a = candidate.enumerate_checks(facts_a, 8)
    checks_b = candidate.enumerate_checks(facts_b, 8)
    assert tuple((check.assignment, check.fact_keys) for check in checks_a) == tuple(
        (check.assignment, check.fact_keys) for check in checks_b
    )
    assert all(len(check.fact_keys) == 1 for check in checks_a)


def test_premise_determined_checks_are_excluded():
    facts = {(a, b): (a + b) % 8 for a in range(8) for b in range(8)}
    commutative = CommutativityLaw().enumerate_checks(facts, 8)
    assert all(check.assignment[0] != check.assignment[1] for check in commutative)
    assert all(check.conclusion_sources[0] != check.conclusion_sources[1]
               for check in commutative)

    # K3=(f(a,b),c)=K2 and K4=(a,f(b,c))=K1: the conclusion is already
    # fixed by the two premise facts and must not count as evidence.
    facts = {(0, 1): 1, (1, 2): 1}
    candidate = AssociativityLaw()
    assert candidate.enumerate_checks(facts, 3) == ()
    assert candidate.premise_determined((0, 1), (1, 2), (1, 2), (0, 1))


def test_commutativity_enumerates_each_unordered_pair_once():
    facts = {(a, b): (a + b) % 8 for a in range(8) for b in range(8)}
    checks = CommutativityLaw().enumerate_checks(facts, 8)
    assert len(checks) == 28
    assert tuple(check.assignment for check in checks) == tuple(
        (a, b) for a in range(8) for b in range(a + 1, 8)
    )
    assert len({frozenset(check.fact_keys) for check in checks}) == 28


def test_generic_check_carries_premises_conclusion_keys_and_violation_rule():
    check = IdempotenceLaw().enumerate_checks({(2, 2): 3}, 4)[0]
    assert isinstance(check, LawCheck)
    assert check.premises == ()
    assert check.conclusion == (3, 2)
    assert check.fact_keys == ((2, 2),)
    assert check.violation_predicate is ViolationPredicate.EQUALITY
    assert check.violates


@pytest.mark.parametrize("candidate", M6_CANDIDATES)
def test_each_candidate_enumerates_passing_checks_for_a_satisfying_table(candidate):
    if candidate.law_id in ("ASSOCIATIVITY", "COMMUTATIVITY"):
        operation = lambda a, b: (a + b) % 8
    elif candidate.law_id.startswith("IDENTITY:"):
        element = int(candidate.law_id.split(":")[1])
        operation = lambda a, b: (a + b - element) % 8
    elif candidate.law_id == "IDEMPOTENCE" or candidate.law_id == "PROJECTION:LEFT":
        operation = lambda a, b: a
    elif candidate.law_id == "PROJECTION:RIGHT":
        operation = lambda a, b: b
    else:
        constant = int(candidate.law_id.split(":")[1])
        operation = lambda a, b: constant
    facts = {(a, b): operation(a, b) for a in range(8) for b in range(8)}
    checks = candidate.enumerate_checks(facts, 8)
    assert checks
    assert all(not check.violates for check in checks)


def test_independent_check_availability_matches_plan_at_32_pairs():
    assoc_d4 = assoc_s = idem_s = 0
    for seed in range(10):
        d4_train, _ = split(world("D4", seed), seed, 32)
        s_train, _ = split(world("S", seed), seed, 32)
        d4_facts = {(a, b): value for a, b, value in d4_train}
        s_facts = {(a, b): value for a, b, value in s_train}
        if len(independent_checks(AssociativityLaw().enumerate_checks(d4_facts, 8))) >= 6:
            assoc_d4 += 1
        if len(independent_checks(AssociativityLaw().enumerate_checks(s_facts, 8))) >= 6:
            assoc_s += 1
        if len(independent_checks(IdempotenceLaw().enumerate_checks(s_facts, 8))) >= 4:
            idem_s += 1
    assert (assoc_d4, assoc_s, idem_s) == (6, 3, 7)


def test_candidates_have_no_world_or_label_access_in_fresh_import():
    repo_root = Path(__file__).resolve().parents[2]
    code = (
        "import sys; import ccn.primitives.hypothesis; "
        "bad=[name for name in sys.modules if name == 'experiments' "
        "or name.startswith('experiments.')]; assert not bad, bad"
    )
    subprocess.run([sys.executable, "-c", code], cwd=repo_root,
                   check=True, capture_output=True, text=True)
    for candidate in M6_CANDIDATES:
        names = tuple(field.name.lower() for field in fields(candidate))
        assert not any(token in name for name in names
                       for token in ("world", "table", "label", "oracle", "generator"))

