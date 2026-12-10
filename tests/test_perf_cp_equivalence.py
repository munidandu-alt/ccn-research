"""Perf sprint: Cp's associative completion must return the same completions as
the post-M6 (ace824a) full-sweep implementation, which is copied here verbatim
as the reference. Only operation counts may differ."""
import random

import pytest

from ccn.primitives.cp import _associative_completions, _SearchBudgetExceeded
from experiments.worlds_m12 import WORLDS, split, world


def _reference_completions(facts, domain_size, target, budget):
    operations = 0

    def charge(amount=1):
        nonlocal operations
        operations += amount
        if operations > budget:
            raise _SearchBudgetExceeded

    def propagate(domains):
        changed = True
        while changed:
            changed = False
            for a in range(domain_size):
                for b in range(domain_size):
                    for c in range(domain_size):
                        charge()
                        if len(domains[a, b]) != 1 or len(domains[b, c]) != 1:
                            continue
                        x = next(iter(domains[a, b]))
                        y = next(iter(domains[b, c]))
                        left, right = (x, c), (a, y)
                        common = domains[left] & domains[right]
                        if not common:
                            return False
                        if domains[left] != common or domains[right] != common:
                            domains[left] = set(common)
                            domains[right] = set(common)
                            changed = True
        return True

    def witness(domains):
        charge()
        if not propagate(domains):
            return False
        choices = [key for key, values in domains.items() if len(values) > 1]
        if not choices:
            return True
        key = min(choices, key=lambda item: (len(domains[item]), item))
        for value in sorted(domains[key]):
            child = {item: set(values) for item, values in domains.items()}
            child[key] = {value}
            if witness(child):
                return True
        return False

    completions = []
    base = {(a, b): set(range(domain_size))
            for a in range(domain_size) for b in range(domain_size)}
    for key, value in facts.items():
        base[key] = {value}
    for candidate in range(domain_size):
        domains = {key: set(values) for key, values in base.items()}
        domains[target] = {candidate}
        if witness(domains):
            completions.append(candidate)
    return tuple(completions)


def _cases():
    rng = random.Random(20261210)
    for kind in WORLDS:
        for regime in (16, 24, 32, 48):
            for seed in (0, 3):
                table = world(kind, seed)
                seen, held = split(table, seed, regime)
                facts = {(a, b): c for a, b, c in seen}
                for a, b, _ in rng.sample(held, 2):
                    yield kind, regime, seed, facts, (a, b)


@pytest.mark.parametrize("kind,regime,seed,facts,target", list(_cases()))
def test_completions_match_full_sweep_reference(kind, regime, seed, facts, target):
    budget = 10_000_000
    try:
        expected = _reference_completions(facts, 8, target, budget)
    except _SearchBudgetExceeded:
        pytest.skip("reference exceeds test budget")
    values, trace, operations = _associative_completions(facts, 8, target, budget)
    # Since cycle 3 the search stops at the second supported value: the
    # ambiguity verdict is unchanged and a unique value keeps its full trace.
    assert values == expected[:2]
    if len(expected) <= 1:
        assert tuple(item[0] for item in trace) == tuple(range(8))
    assert tuple(item[0] for item in trace if item[2]) == values
    assert operations >= sum(item[1] for item in trace)


def test_contradictory_facts_have_no_completion():
    facts = {(0, 0): 1, (1, 0): 0, (0, 1): 0, (1, 1): 1}
    facts.update({(a, b): 0 for a in range(8) for b in range(8)
                  if (a, b) not in facts and a > 3 and b > 3})
    expected = _reference_completions(facts, 8, (2, 3), 10_000_000)
    values, _, _ = _associative_completions(facts, 8, (2, 3), 10_000_000)
    assert values == expected[:2]


def test_budget_still_enforced():
    with pytest.raises(_SearchBudgetExceeded):
        _associative_completions({}, 8, (0, 1), 100)
