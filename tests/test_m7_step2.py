from __future__ import annotations

import csv
import ast
import gzip
import hashlib
import io
import inspect
import json
import math
import random
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

import pytest

from experiments.m7_acceptance import (
    acceptance_test,
    log_binomial_cdf,
    minimum_n_for_violations,
)
from experiments.m7_constants import (
    ALPHA,
    CANDIDATE_COUNT,
    DELTA,
    EPSILON,
    FAMILY_CANDIDATE_COUNTS,
    REGIMES,
    REPLICATES,
    SEED_PURPOSE_RANGES,
    derive_seed,
)
from experiments.m7_data import DatasetLoader, SourceBlock, sample_training_blocks
from experiments.m7_encoder import BlockObs, EncodedBlock, encode_sample
from experiments.m7_flat import FlatNSeq
from experiments.m7_grammar import Candidate, generate_candidates
from experiments.m7_dataset_lock import _ordered_block_ids, _window_for_position


def _encode(events: tuple[str, ...]) -> EncodedBlock:
    return encode_sample([SourceBlock("opaque-source-id", events, "train")])[0]


def _tiny_locked_dataset(root: Path) -> tuple[Path, Path]:
    data_root = root / "data"
    preprocessed = data_root / "extracted" / "preprocessed"
    results_root = root / "results"
    preprocessed.mkdir(parents=True)
    results_root.mkdir(parents=True)
    traces_path = preprocessed / "Event_traces.csv"
    labels_path = preprocessed / "anomaly_label.csv"
    with traces_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(("BlockId", "Label", "Type", "Features", "TimeInterval", "Latency"))
        writer.writerow(("blk_1", "Success", "", "[E1,E2]", "", ""))
        writer.writerow(("blk_2", "Success", "", "[E2]", "", ""))
        writer.writerow(("blk_3", "Success", "", "[E3]", "", ""))
        writer.writerow(("blk_4", "Fail", "", "[E4]", "", ""))
    with labels_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(("BlockId", "Label"))
        writer.writerows((("blk_1", "Normal"), ("blk_2", "Normal"), ("blk_3", "Normal"), ("blk_4", "Anomaly")))
    manifest_bytes = io.BytesIO()
    with gzip.GzipFile(filename="", fileobj=manifest_bytes, mode="wb", compresslevel=9, mtime=0) as stream:
        stream.write(b"block_id,window\nblk_1,train\nblk_2,calibration\nblk_3,holdout\nblk_4,holdout\n")
    manifest_path = results_root / "split_manifest.csv.gz"
    manifest_path.write_bytes(manifest_bytes.getvalue())

    def sha(path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()

    lock = {
        "status": "PASS",
        "source_files": {
            "Event_traces.csv": {"sha256": sha(traces_path)},
            "anomaly_label.csv": {"sha256": sha(labels_path)},
        },
        "manifest": {"sha256": sha(manifest_path)},
    }
    (results_root / "dataset_lock.json").write_text(json.dumps(lock), encoding="utf-8")
    return data_root, results_root


def test_all_m7_constants_are_frozen_in_one_module():
    assert EPSILON == 0.001
    assert ALPHA == 0.01
    assert CANDIDATE_COUNT == 2523
    assert DELTA == ALPHA / 2523
    assert REGIMES == (4000, 16000, 64000)
    assert REPLICATES == 10
    assert dict(FAMILY_CANDIDATE_COUNTS) == {
        "equality": 406,
        "implication": 812,
        "precedence": 812,
        "exclusion": 406,
        "bound": 87,
    }
    assert dict(SEED_PURPOSE_RANGES) == {
        "training_subsample_replicates": (30_000_000, 30_000_009),
        "null_and_decoy_runs": (30_100_000, 30_199_999),
        "fault_injection_draws": (30_200_000, 30_200_099),
        "retraction_streams": (30_300_000, 30_300_099),
        "smokes_and_timing_only": (30_900_000, 30_999_999),
    }


def test_seed_derivation_matches_registered_hash_and_rejects_out_of_range():
    expected = int.from_bytes(
        hashlib.sha256(b"m7|training_subsample_replicates|30000000").digest(), "big"
    )
    assert derive_seed("training_subsample_replicates", 30_000_000) == expected
    with pytest.raises(ValueError, match="outside"):
        derive_seed("training_subsample_replicates", 30_900_000)
    with pytest.raises(ValueError, match="Unregistered"):
        derive_seed("unregistered", 30_000_000)


def test_loader_verifies_hashes_filters_normal_blocks_and_seals_holdout(tmp_path, monkeypatch):
    data_root, results_root = _tiny_locked_dataset(tmp_path)
    loader = DatasetLoader(data_root, results_root)
    train = loader.load_normal_blocks("train")
    assert [(block.block_id, block.events) for block in train] == [("blk_1", ("E1", "E2"))]
    assert all(block.window == "train" for block in train)

    monkeypatch.delenv("M7_OPEN_HOLDOUT", raising=False)
    with pytest.raises(PermissionError, match="sealed"):
        loader.load_normal_blocks("holdout")
    monkeypatch.setenv("M7_OPEN_HOLDOUT", "1")
    holdout = loader.load_normal_blocks("holdout")
    assert [(block.block_id, block.events) for block in holdout] == [("blk_3", ("E3",))]


def test_loader_refuses_modified_input_hash(tmp_path):
    data_root, results_root = _tiny_locked_dataset(tmp_path)
    with (data_root / "extracted" / "preprocessed" / "Event_traces.csv").open("a", encoding="utf-8") as stream:
        stream.write("tampered\n")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        DatasetLoader(data_root, results_root)


def test_loader_refuses_failed_dataset_lock(tmp_path):
    data_root, results_root = _tiny_locked_dataset(tmp_path)
    lock_path = results_root / "dataset_lock.json"
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    lock["status"] = "FAIL"
    lock_path.write_text(json.dumps(lock), encoding="utf-8")
    with pytest.raises(ValueError, match="not PASS"):
        DatasetLoader(data_root, results_root)


def test_training_sample_is_reproducible_without_replacement():
    blocks = [SourceBlock(f"blk_{i}", ("E1",), "train") for i in range(20)]
    first = sample_training_blocks(blocks, 8, 30_000_000)
    second = sample_training_blocks(blocks, 8, 30_000_000)
    assert first == second
    assert len({block.block_id for block in first}) == 8
    with pytest.raises(ValueError, match="train-window"):
        sample_training_blocks([SourceBlock("blk_c", ("E1",), "calibration")], 1, 30_000_000)


def test_encoder_is_independent_of_other_blocks_and_drops_source_metadata():
    first = SourceBlock("blk_sensitive", ("E2", "E1", "E2"), "train")
    encoded_alone = encode_sample([first])[0]
    encoded_with_other = encode_sample([first, SourceBlock("other-id", ("E3",), "calibration")])[0]
    assert encoded_alone == encoded_with_other
    assert encoded_alone.observations == (
        BlockObs(block_ref=0, event_id="E1", count=1, first_rank=1),
        BlockObs(block_ref=0, event_id="E2", count=2, first_rank=0),
    )
    fields = set(encoded_alone.__dataclass_fields__)
    fact_fields = set(BlockObs.__dataclass_fields__)
    assert not (fields | fact_fields) & {"label", "block_id", "window", "seed"}
    assert "blk_sensitive" not in repr(encoded_alone)


def test_grammar_counts_and_canonical_family_order():
    candidates = generate_candidates()
    assert len(candidates) == CANDIDATE_COUNT
    assert [candidate.family for candidate in candidates[:3]] == ["equality"] * 3
    counts = {family: sum(candidate.family == family for candidate in candidates) for family in FAMILY_CANDIDATE_COUNTS}
    assert counts == dict(FAMILY_CANDIDATE_COUNTS)


def test_grammar_hand_cases_for_all_families_and_precedence_failures():
    candidates = {candidate.candidate_id: candidate for candidate in generate_candidates()}
    equality = candidates["EQ:E1=E2"]
    implication = candidates["IMP:E2->E1"]
    precedence = candidates["PRE:E2->E1"]
    exclusion = candidates["EXCL:E1,E2"]
    bound = candidates["BOUND:E1<=1"]

    only_i = _encode(("E1",))
    only_trigger = _encode(("E2",))
    both = _encode(("E1", "E2"))
    reverse_order = _encode(("E2", "E1"))
    repeated = _encode(("E1", "E1"))
    assert equality.informative(only_i) and equality.violates(only_i)
    assert implication.informative(only_trigger) and implication.violates(only_trigger)
    assert precedence.informative(only_trigger) and precedence.violates(only_trigger)  # c_i = 0
    assert precedence.informative(reverse_order) and precedence.violates(reverse_order)  # first_i > first_j
    assert exclusion.informative(both) and exclusion.violates(both)
    assert bound.informative(repeated) and bound.violates(repeated)


def test_noninformative_blocks_never_count():
    candidate = next(c for c in generate_candidates() if c.candidate_id == "IMP:E1->E2")
    no_trigger = _encode(("E2",))
    assert not candidate.informative(no_trigger)
    assert not candidate.violates(no_trigger)
    record = next(record for record in FlatNSeq().mine((no_trigger,)).records if record.candidate.candidate_id == "IMP:E1->E2")
    assert record.n_L == 0 and record.v_L == 0 and record.status == "PENDING"


def test_minimum_sample_sizes_for_zero_through_three_violations():
    expected = (12_433, 15_218, 17_586, 19_744)
    for violations, minimum in enumerate(expected):
        assert minimum_n_for_violations(violations) == minimum
        assert acceptance_test(minimum, violations).accepted
        assert not acceptance_test(minimum - 1, violations).accepted


def test_acceptance_probability_matches_exact_fraction_on_small_case():
    epsilon = Fraction(1, 4)
    delta = Fraction(1, 3)
    exact = sum(
        Fraction(math.comb(4, k)) * epsilon**k * (1 - epsilon) ** (4 - k)
        for k in range(1)
    )
    result = acceptance_test(4, 0, epsilon, delta)
    assert math.isclose(result.tail_probability, float(exact), rel_tol=1e-14)
    assert result.accepted is (exact <= delta)
    assert math.isclose(math.exp(log_binomial_cdf(4, 0, epsilon)), float(exact), rel_tol=1e-14)


def test_acceptance_is_monotone_and_large_violation_shortcut_is_safe():
    assert log_binomial_cdf(100, 0) < log_binomial_cdf(90, 0)
    assert log_binomial_cdf(100, 2) > log_binomial_cdf(100, 1)
    result = acceptance_test(100, 5, epsilon=0.05, delta=0.01)
    assert not result.accepted
    assert result.short_circuited
    assert result.tail_probability is None


def test_evaluator_labels_true_false_and_undefined():
    candidates = [
        Candidate("EQ:E1=E2", "equality", "E1", "E2"),
        Candidate("IMP:E1->E2", "implication", "E1", "E2"),
    ]
    from experiments.m7_evaluator import evaluate_population

    result = evaluate_population(candidates, (_encode(("E1", "E2")), _encode(("E1",))))
    assert result[0].truth == "FALSE"  # one informative agreement, one mismatch
    assert result[1].truth == "TRUE"
    undefined = evaluate_population((candidates[1],), (_encode(("E1",)),))
    assert undefined[0].truth == "UNDEFINED"


def test_flat_seq_matches_naive_rescan_on_random_fixture():
    rng = random.Random(18_431)
    source = [
        SourceBlock(
            f"blk_{index}",
            tuple(rng.choice(("E1", "E2", "E3", "E4", "E5")) for _ in range(rng.randrange(0, 12))),
            "train",
        )
        for index in range(30)
    ]
    encoded = encode_sample(source)
    candidates = generate_candidates()
    result = FlatNSeq(candidates).mine(encoded)
    by_id = {record.candidate.candidate_id: record for record in result.records}
    for candidate in candidates:
        informative = [block for block in encoded if candidate.informative(block)]
        n_L = len(informative)
        v_L = sum(candidate.violates(block) for block in informative)
        accepted = acceptance_test(n_L, v_L).accepted
        expected_status = "ACCEPTED" if accepted else "REJECTED" if n_L else "PENDING"
        actual = by_id[candidate.candidate_id]
        assert (actual.status, actual.n_L, actual.v_L) == (expected_status, n_L, v_L)


def test_flat_seq_proof_records_all_informative_block_refs():
    source = [SourceBlock(f"blk_{i}", ("E1",), "train") for i in range(12_433)]
    result = FlatNSeq().mine(encode_sample(source))
    record = next(row for row in result.records if row.candidate.candidate_id == "BOUND:E1<=1")
    assert record.status == "ACCEPTED"
    assert record.proof is not None
    assert record.proof.n_L == record.n_L == 12_433
    assert record.proof.v_L == record.v_L == 0
    assert len(record.proof.informative_block_refs) == record.n_L
    assert record.proof.bound_value <= DELTA


def test_flat_miner_does_not_import_truth_evaluator():
    code = (
        "import sys; import experiments.m7_flat; import experiments.m7_numpy_flat; "
        "assert 'experiments.m7_evaluator' not in sys.modules"
    )
    subprocess.run([sys.executable, "-B", "-c", code], check=True)


def test_toy_split_positions_and_same_line_tie_break():
    first_seen = {"blk_z": 10, "blk_b": 10, "blk_a": 10, "blk_c": 11}
    ordered = _ordered_block_ids(first_seen)
    assert ordered == ["blk_a", "blk_b", "blk_z", "blk_c"]
    assert [_window_for_position(i, 1, 3) for i in range(4)] == [
        "train", "calibration", "calibration", "holdout"
    ]


def test_acceptance_exact_fraction_sweep_n_zero_through_sixty():
    epsilons = (Fraction(1, 4), Fraction(1, 10), Fraction(1, 50))
    deltas = (Fraction(1, 3), Fraction(1, 100), Fraction(1, 1000))
    for epsilon in epsilons:
        for n in range(61):
            pmf = [
                Fraction(math.comb(n, k)) * epsilon**k * (1 - epsilon) ** (n - k)
                for k in range(n + 1)
            ]
            cumulative = Fraction(0, 1)
            exact_decisions = []
            for probability in pmf:
                cumulative += probability
                exact_decisions.append(cumulative)
            for delta in deltas:
                for v, exact_probability in enumerate(exact_decisions):
                    expected = exact_probability <= delta
                    actual = acceptance_test(n, v, epsilon, delta).accepted
                    assert actual is expected, (n, v, epsilon, delta, exact_probability)


def test_flat_n_seq_accepts_custom_thresholds_and_production_scripts_use_defaults():
    signature = inspect.signature(FlatNSeq)
    assert signature.parameters["epsilon"].default == EPSILON
    assert signature.parameters["delta"].default == DELTA
    custom = FlatNSeq(epsilon=Fraction(1, 4), delta=Fraction(1, 3))
    assert custom.epsilon == Fraction(1, 4)
    assert custom.delta == Fraction(1, 3)

    from experiments import m7_calibration, m7_smoke

    production_scripts = (Path(m7_smoke.__file__), Path(m7_calibration.__file__))
    for script_path in production_scripts:
        tree = ast.parse(script_path.read_text(encoding="utf-8"))
        calls = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in {"FlatNSeq", "NumpyFlat"}
        ]
        assert calls, script_path
        assert all(not call.args and not call.keywords for call in calls), script_path


def test_flat_seq_naive_crosscheck_with_custom_threshold_and_acceptances():
    candidates = generate_candidates()
    epsilon, delta = Fraction(1, 5), Fraction(1, 20)
    observed_statuses: set[str] = set()
    for seed, size in ((71, 200), (83, 300), (97, 400), (109, 500)):
        rng = random.Random(seed)
        source: list[SourceBlock] = []
        for index in range(size):
            events: list[str] = []
            if rng.random() < 0.45:
                events.extend(("E1", "E2"))  # a correlated pair with a known invariant
            if rng.random() < 0.32:
                events.append("E3")
            if rng.random() < 0.22:
                events.append("E4")
            if rng.random() < 0.15:
                events.append("E5")
            rng.shuffle(events)
            source.append(SourceBlock(f"blk_{seed}_{index}", tuple(events), "train"))

        encoded = encode_sample(source)
        result = FlatNSeq(candidates, epsilon=epsilon, delta=delta).mine(encoded)
        actual = {record.candidate.candidate_id: record for record in result.records}
        for candidate in candidates:
            informative = [block for block in encoded if candidate.informative(block)]
            n_L = len(informative)
            v_L = sum(candidate.violates(block) for block in informative)
            decision = acceptance_test(n_L, v_L, epsilon, delta)
            expected_status = "ACCEPTED" if decision.accepted else "REJECTED" if n_L else "PENDING"
            expected_refs = tuple(block.block_ref for block in informative) if expected_status == "ACCEPTED" else None
            row = actual[candidate.candidate_id]
            actual_refs = row.proof.informative_block_refs if row.proof is not None else None
            assert (row.status, row.n_L, row.v_L, actual_refs) == (
                expected_status, n_L, v_L, expected_refs
            ), (seed, candidate.candidate_id)
            observed_statuses.add(row.status)

    assert observed_statuses == {"ACCEPTED", "REJECTED", "PENDING"}
