from experiments.experiment_005_m5 import (
    _is_associative, _mutated_table, _shuffle_labels, run_m12_case, write_csv,
)
from experiments.merge_m5_step4 import merge_seed_files
from experiments.worlds_m12 import observations, world


def test_mutation_control_is_seeded_and_changes_exactly_k_keys():
    base = world("D4", 0)
    first, first_keys = _mutated_table(base, 0, 0, 2)
    second, second_keys = _mutated_table(base, 0, 0, 2)

    assert first == second
    assert first_keys == second_keys
    assert len(first_keys) == 2
    assert {key for key in base if base[key] != first[key]} == set(first_keys)
    assert not _is_associative(first)


def test_label_shuffle_preserves_pair_multiset_and_label_multiset():
    rows = ((0, 1, 2), (0, 2, 4), (2, 3, 6), (7, 1, 5))
    shuffled = _shuffle_labels(rows, 123)

    assert sorted((a, b) for a, b, _ in shuffled) == sorted((a, b) for a, b, _ in rows)
    assert sorted(value for _, _, value in shuffled) == sorted(value for _, _, value in rows)
    assert shuffled == _shuffle_labels(rows, 123)
    repeated = observations(shuffled, 456, repeats=16, noise=0.0)
    assert all(len({value for row_a, row_b, value in repeated
                    if (row_a, row_b) == (a, b)}) == 1
               for a, b, _ in rows)


def test_step4_single_case_harness_emits_all_comparators_and_suites():
    rows = run_m12_case(0, "D4", 8, 0.0, 20_000)

    assert len(rows) == 12
    assert {row["model"] for row in rows} == {
        "Frequency", "Neural-32", "Constraint-no-law", "Constraint-majority",
        "M4 CCN-µ", "M5 CCN-µ",
    }
    assert {row["suite"] for row in rows} == {"seen", "heldout"}
    assert all(row["dataset"] == "M1.2" for row in rows)


def test_harness_writes_per_seed_paired_mutation_counts(tmp_path):
    common = {
        "dataset": "M1.2", "control": "mutation-1", "source_world": "D4",
        "mutation_count": 1, "mutation_detectable": False, "regime": 16,
        "noise": 0.0, "suite": "heldout", "seed": 0,
    }
    rows = [
        {**common, "model": "M5 CCN-µ", "wrong_answer_count": 2},
        {**common, "model": "Constraint-majority", "wrong_answer_count": 1},
    ]

    write_csv(tmp_path / "m5.csv", rows)
    paired = (tmp_path / "m5_mutation_paired.csv").read_text(encoding="utf-8")
    paired_summary = (tmp_path / "m5_mutation_paired_summary.csv").read_text(encoding="utf-8")

    assert "2,1,1,0" in paired
    assert ",2,1,0,1,0" in paired_summary


def test_noisy_d4_r32_harness_uses_noisy_law_mode():
    rows = run_m12_case(0, "D4", 32, 0.2, 20_000)
    m5_rows = [row for row in rows if row["model"] == "M5 CCN-µ"]

    assert len(m5_rows) == 2
    assert {row["law_status"] for row in m5_rows} == {"ACCEPTED"}


def test_k1_smoke_writes_detectable_and_undetectable_strata(tmp_path):
    rows = []
    for regime in (8, 24):
        rows.extend(run_m12_case(
            0, "D4", regime, 0.0, 20_000, control="mutation-1",
            mutation_count=1, source_world="D4",
        ))
    assert {row["mutation_detectable"] for row in rows} == {False, True}

    write_csv(tmp_path / "m5_k1.csv", rows)
    detail = (tmp_path / "m5_k1.csv").read_text(encoding="utf-8")
    summary = (tmp_path / "m5_k1_summary.csv").read_text(encoding="utf-8")
    paired = (tmp_path / "m5_k1_mutation_paired.csv").read_text(encoding="utf-8")
    paired_summary = (tmp_path / "m5_k1_mutation_paired_summary.csv").read_text(encoding="utf-8")

    for text in (detail, summary, paired, paired_summary):
        assert "False" in text
        assert "True" in text
    assert "mutation_detectable" in detail.splitlines()[0]


def test_label_shuffle_rejects_law_without_pair_conflicts():
    rows = run_m12_case(0, "D4", 32, 0.0, 20_000, control="label-shuffled")
    m5_rows = [row for row in rows if row["model"] == "M5 CCN-µ"]

    assert {row["law_status"] for row in m5_rows} == {"REJECTED"}


def test_merging_two_one_seed_runs_matches_combined_two_seed_run(tmp_path):
    seed_rows = [run_m12_case(seed, "D4", 8, 0.0, 20_000) for seed in (0, 1)]
    seed_paths = []
    for seed, rows in enumerate(seed_rows):
        seed_dir = tmp_path / f"seed{seed}"
        seed_dir.mkdir()
        path = seed_dir / f"seed{seed}.csv"
        write_csv(path, rows)
        seed_paths.append(path)

    merged_dir = tmp_path / "merged"
    merged_dir.mkdir()
    merged_path = merged_dir / "merged.csv"
    merge_seed_files(seed_paths, merged_path)
    combined_dir = tmp_path / "combined"
    combined_dir.mkdir()
    combined_path = combined_dir / "combined.csv"
    write_csv(combined_path, [row for rows in seed_rows for row in rows])

    for suffix in ("", "_summary"):
        assert (merged_dir / f"merged{suffix}.csv").read_bytes() == (
            combined_dir / f"combined{suffix}.csv"
        ).read_bytes()
    for suffix in ("_mutation_paired.csv", "_mutation_paired_summary.csv"):
        assert (merged_dir / f"merged{suffix}").read_bytes() == (
            combined_dir / f"combined{suffix}"
        ).read_bytes()
