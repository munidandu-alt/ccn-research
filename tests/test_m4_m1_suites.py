from ccn.types import Example, PredictionStatus as S, Relation
from experiments.experiment_003_m4_m1 import (
    _predict, path_predicates, run_heldout_seed,
)


def test_ccn_path_adapter_returns_unknown_when_no_path_exists():
    example = Example((Relation(1, 0, 2),), Relation(3, 4, 5))

    assert path_predicates(example) is None
    assert _predict(None, "CCN-µ", example).status is S.UNKNOWN


def test_ccn_path_adapter_returns_ambiguous_when_multiple_paths_exist():
    example = Example((
        Relation(0, 1, 1), Relation(1, 2, 3),
        Relation(0, 4, 2), Relation(2, 5, 3),
    ), Relation(0, 7, 3))

    assert path_predicates(example) == ()
    assert _predict(None, "CCN-µ", example).status is S.AMBIGUOUS


def test_ccn_path_adapter_orders_a_unique_path_by_query_endpoints():
    example = Example((
        Relation(2, 4, 3), Relation(0, 3, 1), Relation(1, 5, 2),
    ), Relation(0, 6, 3))

    assert path_predicates(example) == (3, 5, 4)


def test_m1_heldout_pair_suite_has_all_five_models_and_ccn_abstains():
    rows = run_heldout_seed(0, test_count=64)
    models = {row["model"] for row in rows}
    assert models == {
        "Frequency", "Neural-32", "Constraint-no-law",
        "Constraint-majority", "CCN-µ",
    }
    ccn = next(row for row in rows
               if row["model"] == "CCN-µ" and row["suite"] == "E_unseen_pairs")
    assert ccn["coverage"] == 0.0
    assert ccn["unknown"] == 1.0
