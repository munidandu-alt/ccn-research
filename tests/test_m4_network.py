from baselines.frequency import FrequencyBaseline
from ccn.primitives.signals import SignalKind, pair_key
from ccn.types import PredictionStatus as S
from experiments.experiment_002_m4 import run_case
from experiments.m4_network import CCNMicroBenchmark
from experiments.worlds_m12 import observations, split, world


def test_pair_key_uses_supplied_alphabet_size():
    assert pair_key(3, 5, 8) == 29
    assert pair_key(3, 5, 10) == 35


def test_network_spec_digest_is_stable_and_configuration_sensitive():
    first = CCNMicroBenchmark()
    same = CCNMicroBenchmark()
    changed = CCNMicroBenchmark(store_capacity=128)

    assert first.network_spec_digest == same.network_spec_digest
    assert first.network_spec_digest != changed.network_spec_digest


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
    assert by_model["CCN-µ"]["network_spec_digest"]
    assert by_model["Frequency"]["network_spec_digest"] is None


def test_m4_equal_support_returns_ambiguous():
    model = CCNMicroBenchmark()
    model.fit(((1, 1, 2), (1, 1, 3)))

    prediction = model.predict_pair(1, 1)

    assert prediction.status is S.AMBIGUOUS
    assert prediction.predicate is None


def test_m4_chain_composes_two_retrieved_facts_inside_cp_and_cp_ablation_breaks_it():
    observations = ((1, 2, 3), (3, 4, 5))
    model = CCNMicroBenchmark()
    model.fit(observations)

    prediction = model.predict_chain(1, 2, 4)

    assert prediction.status is S.ANSWER
    assert prediction.predicate == 5
    composed = [packet for record in model.engine.causal_log
                for packet in record.emitted if packet.kind == SignalKind.COMPOSITION.value]
    assert composed
    composition_records = [(record.cell_id, packet)
                           for record in model.engine.causal_log
                           for packet in record.emitted
                           if packet.kind == SignalKind.COMPOSITION.value]
    assert any(cell_id == "cp0" and packet.source_type == "ccn.primitives.cp.Cp"
               for cell_id, packet in composition_records)
    assert all(packet.provenance_types[0] == "ccn.primitives.cp.Cp"
               for _, packet in composition_records)
    store_facts = {packet.payload for record in model.engine.causal_log
                   if record.cell_id.startswith("st") for packet in record.emitted
                   if packet.kind == SignalKind.FACT.value}
    assert (10, 3) in store_facts
    assert (28, 5) in store_facts
    assert not any(packet.kind == SignalKind.COMPOSE_REQUEST.value
                   for record in model.engine.causal_log if record.cell_id.startswith("st")
                   for packet in record.emitted)

    without_cp = CCNMicroBenchmark(remove_cp=True)
    without_cp.fit(observations)
    assert without_cp.predict_chain(1, 2, 4).status is S.UNKNOWN


def test_m4_partial_fit_retains_episode_one_facts_and_adds_episode_two_facts():
    model = CCNMicroBenchmark()
    model.fit(((1, 2, 3),))
    model.partial_fit(((3, 4, 5),))

    assert model.predict_pair(1, 2).predicate == 3
    assert model.predict_pair(3, 4).predicate == 5
    assert model.predict_chain(1, 2, 4).predicate == 5


def test_m4_store_emits_store_full_when_capacity_is_reached():
    model = CCNMicroBenchmark(store_capacity=1)
    model.fit(((0, 0, 1), (1, 0, 2), (2, 0, 3)))

    dropped = [packet for record in model.engine.causal_log
               for packet in record.emitted if packet.kind == SignalKind.STORE_FULL.value]

    assert dropped


def test_m4_single_pair_lookup_is_unchanged_when_cp_mx_gt_or_in_is_ablated():
    table = world("D4", 0)
    seen, _ = split(table, 0, 64)
    train_rows = observations(seen, 0, repeats=16, noise=0.0)
    baseline = CCNMicroBenchmark()
    baseline.fit(train_rows)
    expected = baseline.predict_pair(*seen[0][:2])

    for primitive in ("Cp", "Mx", "Gt", "In"):
        ablated = CCNMicroBenchmark(ablate=(primitive,))
        ablated.fit(train_rows)
        observed = ablated.predict_pair(*seen[0][:2])
        assert observed == expected
