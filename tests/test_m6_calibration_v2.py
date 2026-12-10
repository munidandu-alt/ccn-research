from ccn.primitives.hypothesis import (
    M6_CANDIDATES, AssociativityLaw, CommutativityLaw, ConstantLaw,
    IdentityLaw, ProjectionLaw, independent_checks,
)
from ccn.primitives.m6_law import M6_PER_LAW_ALPHA
from experiments.experiment_006_m6_calibration import (
    V2CalibrationCell, _select_v2_k_l_table, _v2_cell_metrics_row,
    _v2_estimand, _v2_law_detectable, _v2_source_specs,
)
from experiments.m6_structured_nulls import law_holds, structured_null_sources


def _cell(law_id, source, histogram, *, attempts=100, applicable=None,
          not_applicable=0, capped=False):
    detectable_runs = sum(count for _checks, _violations, count in histogram)
    if applicable is None:
        applicable = detectable_runs
    return V2CalibrationCell(
        law_id=law_id,
        source_id=source,
        condition_id=f"{source}|r64|noise-0.00|clean",
        attempts=attempts,
        applicable_runs=applicable,
        not_applicable_runs=not_applicable,
        detectable_histogram=histogram,
        undetectable_histogram=(),
        attempt_cap_reached=capped,
        seed_start=1_000_000,
        seed_end=1_000_000 + attempts - 1,
    )


def test_v2_has_all_64_structured_source_instances():
    assert len(_v2_source_specs()) == 64


def test_identity_on_right_projection_row_facts_is_detectable_false_accept():
    identity = IdentityLaw(4)
    projection = ProjectionLaw("right")
    source = next(s for s in structured_null_sources(projection)
                  if s.mutation_count == 1)
    generated = source.generate(projection, seed=0)
    table = generated.as_mapping()
    parent = generated.parent_mapping()
    facts = {(4, x): table[(4, x)] for x in range(8)}
    checks = identity.enumerate_checks(facts, 8)

    assert not law_holds(table, identity)
    assert not law_holds(parent, identity)
    assert checks and all(not check.violates for check in checks)
    assert len(independent_checks(checks)) >= 4
    assert _v2_law_detectable(
        identity, law_holds(parent, identity), generated.changed_keys, table, facts,
    )


def test_v2_associativity_near_projection_touched_satisfied_check_is_detectable():
    associativity = AssociativityLaw()
    projection = ProjectionLaw("right")
    source = next(s for s in structured_null_sources(projection)
                  if s.mutation_count == 1)
    generated = source.generate(projection, seed=0)
    table = generated.as_mapping()
    parent = generated.parent_mapping()
    checks = associativity.enumerate_checks(table, 8)
    touched_satisfied = tuple(
        check for check in checks
        if set(check.fact_keys).intersection(generated.changed_keys) and not check.violates
    )

    assert law_holds(parent, associativity)
    assert not law_holds(table, associativity)
    assert touched_satisfied
    assert _v2_law_detectable(
        associativity, law_holds(parent, associativity), generated.changed_keys,
        table, table,
    )


def test_v2_commutativity_near_constant_equal_symmetric_mutations_are_detectable():
    constant = ConstantLaw(0)
    commutativity = CommutativityLaw()
    source = next(s for s in structured_null_sources(constant)
                  if s.mutation_count == 4)
    generated = source.generate(constant, seed=196)
    table = generated.as_mapping()
    parent = generated.parent_mapping()
    changed = set(generated.changed_keys)
    pair = next(
        (a, b) for a, b in generated.changed_keys
        if a < b and (b, a) in changed and table[(a, b)] == table[(b, a)]
    )
    facts = {(pair[0], pair[1]): table[(pair[0], pair[1])],
             (pair[1], pair[0]): table[(pair[1], pair[0])]}
    checks = commutativity.enumerate_checks(facts, 8)

    assert law_holds(parent, commutativity)
    assert not law_holds(table, commutativity)
    assert len(checks) == 1 and not checks[0].violates
    assert _v2_law_detectable(
        commutativity, law_holds(parent, commutativity), generated.changed_keys,
        table, facts,
    )


def test_v2_not_applicable_cell_is_recorded_and_excluded_from_binding():
    not_applicable = _cell(
        "ASSOCIATIVITY", "always-associative-source", (),
        attempts=20, applicable=0, not_applicable=20, capped=True,
    )
    cells = [
        _cell(candidate.law_id, "applicable-source", ((4, 1, 100),), attempts=100)
        for candidate in M6_CANDIDATES
    ]
    cells.append(not_applicable)
    thresholds, bindings = _select_v2_k_l_table(
        cells, detectable_target=100, per_law_alpha=0.5,
    )

    assert not_applicable.is_not_applicable
    assert _v2_estimand(not_applicable, detectable_target=100) == "not-applicable"
    row = _v2_cell_metrics_row(
        not_applicable, thresholds.get("ASSOCIATIVITY"),
        bindings["ASSOCIATIVITY"], detectable_target=100,
    )
    assert row["cell_status"] == "not-applicable"
    assert bindings["ASSOCIATIVITY"][0] == "applicable-source"


def test_v2_selects_single_key_threshold_empirically_not_at_fixed_floor():
    identity = IdentityLaw(4)
    cells = []
    for candidate in M6_CANDIDATES:
        histogram = (
            ((4, 0, 100), (5, 1, 100))
            if candidate.law_id == identity.law_id
            else ((4, 1, 200),)
        )
        cells.append(_cell(candidate.law_id, f"source-{candidate.law_id}",
                            histogram, attempts=200))

    thresholds, _bindings = _select_v2_k_l_table(
        cells, detectable_target=200, per_law_alpha=0.5,
    )
    assert thresholds.get(identity.law_id) == 5
    assert thresholds.get(identity.law_id) > 4
    assert M6_PER_LAW_ALPHA == 0.01 / 21
