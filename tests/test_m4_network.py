from baselines.frequency import FrequencyBaseline
from ccn.primitives.signals import SignalKind
from ccn.types import PredictionStatus as S
from experiments.experiment_002_m4 import run_case
from experiments.m4_network import CCNMicroBenchmark
from experiments.worlds_m12 import observations, split, world


def test_m4_heldout_pair_returns_unknown_and_never_crashes():
    table = world("D4", 0)
    seen, held = split(table, 0, 4)
    model = CCNMicroBenchmark()
    model.fit(observations(seen, 0, repeats=16, noise=0.0))

    prediction = model.predict_pair(*held[0][:2])

    assert prediction.status is S.UNKNOWN
    assert prediction.predicate is None


def test_m4_query_chain_is_built_by_store_and_mx_uses_store_candidates():
    table = world("D4", 0)
    seen, _ = split(table, 0, 64)
    model = CCNMicroBenchmark()
    model.fit(observations(seen, 0, repeats=16, noise=0.0))

    prediction = model.predict_pair(*seen[0][:2])

    assert prediction.status is S.ANSWER
    query_records = [record for record in model.engine.causal_log
                     if record.cell_id.startswith("st")
                     and any(packet.kind == SignalKind.FACT_QUERY.value
                             for packet in record.received)]
    assert any(packet.kind == SignalKind.COMPOSE_REQUEST.value
               and packet.target.startswith("cp")
               for record in query_records for packet in record.emitted)
    assert any(packet.kind == SignalKind.MATCH_REQUEST.value
               and packet.target.startswith("mx")
               for record in query_records for packet in record.emitted)
    assert not hasattr(model, "observations")


def test_m4_d4_seed0_noise_majority_matches_frequency():
    rows = run_case(0, "D4", 64, 0.2, 20_000)
    by_model = {row["model"]: row for row in rows}

    assert by_model["CCN-µ"]["accuracy"] == by_model["Frequency"]["accuracy"]
    assert by_model["CCN-µ"]["accuracy"] == 1.0
    assert by_model["CCN-µ"]["ambiguous"] == 0.0
    assert by_model["CCN-µ"]["error"] == 0.0
    assert by_model["CCN-µ"]["incomplete"] == 0.0


def test_m4_equal_support_returns_ambiguous():
    model = CCNMicroBenchmark()
    model.fit(((1, 1, 2), (1, 1, 3)))

    prediction = model.predict_pair(1, 1)

    assert prediction.status is S.AMBIGUOUS
    assert prediction.predicate is None
