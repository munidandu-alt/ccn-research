# Cellular Cognitive Network (CCN)

Research implementation and reproducibility artifacts for heterogeneous, typed, locally adaptive cognitive architectures. M0–M5 are complete; M6 is closed at structured-law calibration and availability analysis; M7 is complete with a negative result on its main claim: the evaluation did not demonstrate a cellular advantage.

## Project status

**M5 — Evidence-gated associativity hypothesis tissue: complete.** The tissue accepts associativity from training evidence on associative worlds and rejects it on the non-associative random world R. It produced 0 wrong law-backed answers across the six M1.2 worlds, the random-table null upper bound was at most 0.025%, and continual old-task retention was 100%.

Registered findings and limits:

- At 24 observed pairs, M5 trails Constraint-majority on D4, C8 and Q8 because one seed in each world remains PENDING with fewer than three independent checks; accepted seeds match the prior-given comparator.
- One noisy, partly detectable D4 mutation stratum (k=2, 32 pairs) has 2 M5 wrong answers versus 0 for Constraint-majority.
- Accepted queries cost about 3.6× Constraint-majority at 24 pairs. On S at 32 pairs, 13/32 held-out queries exhaust the operation budget. Propagation-first pruning is not implemented.
- See [docs/M5_REPORT.md](docs/M5_REPORT.md) for the full registered analysis and CSVs.

**M6 — Structured law calibration and true-law availability: closed.** The post-hoc v2 calibration passed both registered gates: all 704/704 held-out source-condition rows passed the 1% family-wise bound, and the maximum per-law upper bound was 0.047430% against a 0.047619% limit. Commutativity is accepted in 2.4% of cases at r56 and 100% only at r64. Associativity is not reliably accepted at any coverage: 0–1.6% at r56, and even with all 64 pairs observed only 69.1–82.5% in group worlds and 12.0% in S, because the greedy independent-check count of the complete table (mean 14.1–15.4) is often below `k_L=15`. The v1 failure and v2 amendment are disclosed in [docs/M6_REPORT.md](docs/M6_REPORT.md); the [true-law availability CSV](results/m6_true_law_availability.csv) and full calibration CSVs are archived under `results/`.

M6 did **not** establish law discovery. The cellular hypothesis tissue and benchmark Steps 3–5 were not built because associativity is not reliably accepted even at full coverage, commutativity is accepted only at full coverage, and no measured cellular advantage was established. Benchmark seeds 0–9 remain unopened. M6 results are evidence about a fixed candidate grammar and its structured-null checks, not a completed CCN benchmark.

**M7 — HDFS invariant evaluation: complete; the main cellular-advantage claim was not demonstrated.** The evaluation found no demonstrated benefit for cellular execution over the matched flat system. The paper and full results are linked below.

**Perf sprint (merged in PR 2).** Cp's associative completion now uses incremental propagation and stops at the second supported value. On untouched confirmation seeds 7,000,000–7,000,099 (registered before running; 1,267,200 queries), every non-`BUDGET_EXHAUSTED` M5 prediction is hash-identical to the pre-sprint baseline and budget exhaustion falls from 5,009 to 555 queries, each resolved query matching exact Constraint-majority (0 wrong). The earlier held-out seeds 100–119 (847 → 87) were used to reject a heuristic, so they are not a clean confirmation. M5 is not materially cheaper (about 1.04× on accepted queries), because Ev/In evidence accounting dominates. Cellular candidate splitting tied a flat thread pool at 1.00×, so that claim is dropped. See [DISCOVERY_LOG.md](DISCOVERY_LOG.md).

## Paper and M7 results

- Paper (PDF): [paper/Muni_Dandu_2026_EGCRN_HDFS_Evaluation.pdf](paper/Muni_Dandu_2026_EGCRN_HDFS_Evaluation.pdf)
- Manuscript source: [paper/main.tex](paper/main.tex)
- M7 results, interpretation, and limitations: [docs/M7_REPORT.md](docs/M7_REPORT.md)

## Layout

```
ccn/          # typed cellular engine and cognitive primitives
experiments/  # mathematical worlds, M1/M1.2 baselines, and M5/M6 analyses
baselines/    # frequency, neural, bounded graph inference
tests/        # M0–M6 regression tests
docs/         # architecture, preregistered plans, and benchmark reports
.github/workflows/tests.yml
requirements.txt
pytest.ini
```

## Windows PowerShell (Python 3.11)

```powershell
git clone https://github.com/munidandu-alt/ccn-research.git
cd ccn-research
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install torch==2.7.1 --index-url https://download.pytorch.org/whl/cpu
python -m pip install pytest==8.3.5
python -m pip check
python -m pytest -v
python -m experiments.experiment_001 --seeds 1 --test-count 100 --output results/smoke.csv
python -m experiments.experiment_001 --seeds 10 --test-count 1000 --output results/experiment_001.csv
python -m pip freeze > results/environment.txt
```

If activation is blocked, use Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass.

## Experiment 001

Shuffled D4 labels per seed; 2,000 training and 500 validation examples. All models receive the same ordered examples. Entity pools: train 0–99, validation 100–199, test 200–299; distractors 10000+. Compare frequency and neural hidden sizes 16/32/64. Suites A–E cover unseen entities, 2–8 edges, paired dead-end distractors, label noise, and held-out pairs. Raw and aggregate CSV files are produced.

## Verification snapshot

- Full local suite after M6 true-law availability analysis: 1,326 tests passed.
- GitHub Actions CPU tests passed on the M5 merge commit.
- M5 ten-seed matrix, Monte Carlo null and continual-retention CSVs are committed under `results/`.

## Limitations

M5 tests one declared associativity law and does not establish general rule discovery. Law-backed completion remains an inductive bet; the noisy 5% allowance can accept partly detectable mutations. S can exhaust the bounded completion budget. Graph operations are not FLOPs, and tensor memory excludes Python overhead and peak RAM. See the M5 report for measured costs, error cases and benchmark scope.

## M1.1

Install NumPy 2.2.6 in the CPU environment. Run `python -m pytest -v`, then `python -m experiments.experiment_001_m11 --seeds 1 --test-count 100 --output results/m11_smoke.csv` and `python -m experiments.experiment_001_m11 --seeds 10 --test-count 1000 --output results/m11.csv`. Symbolic propagation is sound but incomplete, assumes clean associative observations, and does not certify all possible completions. Neural threshold is selected on seen-pair validation only and frozen during phase two. Forgetting is old accuracy before minus after, in the accuracy column of forgetting rows. No phase-one replay. Depth truncation conservatively returns BUDGET_EXHAUSTED.
