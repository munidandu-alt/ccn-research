# M7 Step 4 Report

## Scope and setup

The locked 32-cell graph and candidate partition W are specified in [M7_STEP4_GRAPH.md](M7_STEP4_GRAPH.md). The network-spec digest was `70066ea07a43bbab0559f5e2a588f015fa87cf998853a50fc9e3499cea43f9db`. Measurements used source commit `54ab10acff7ab0f7bfba3275826084412156b68e`. `M7_OPEN_HOLDOUT` remained unset for all runs. No comparators, null calibration, anomaly metrics, or cell-specific metric harness were run.

## Decision identity

The train smoke used one sample at each size. The registered subset used 50 seeds for each of 36 Step 3b conditions (1,800 runs total): 900 samples of 16,000 blocks and 900 samples of 64,000 blocks. All 1,800 runs completed with status `OK`; every candidate state, n_L and v_L matched Flat-N-seq; accepted IDs matched the Step 3b reference in every row. There were zero mismatches and zero dropped packets. The n=4,000 smoke accepted zero candidates, as required by S0.

The deterministic replay and encoder-isolation checks are covered by the Step 4 test module. The full test suite passed: 1,469 tests in 26.35 seconds.

## Cost

The table reports per-sample means from the 900 registered runs at each size. The 4,000 row is the single train smoke. Operations, ticks and packets are engine measurements; tissue wall time is the measured per-sample `run_m7_tissue` time. Flat wall time is shown as a reference measurement, not a comparator result.

| Blocks | Runs | Tissue ops / sample | Ticks / sample | Packets / sample | Tissue wall / sample | Flat wall / sample |
|---:|---:|---:|---:|---:|---:|---:|
| 4,000 | 1 smoke | 11,741,266 | 256 | 295,510 | 6.635 s | 1.584 s |
| 16,000 | 900 | 43,438,911 | 1,004 | 1,165,770 | 29.672 s | 6.599 s |
| 64,000 | 900 | 173,698,036 | 4,004 | 4,662,830 | 193.105 s | 26.579 s |

The registered subset took 29,264.7 seconds (8.13 hours) wall time with 8 workers. Summing measured per-sample tissue wall times gives 55.69 hours across the 1,800 runs. The subset metadata's `process_cpu_seconds` is the launcher process's CPU time, not aggregate worker CPU time, and must not be interpreted as the total CPU cost.

## Step 7 projection

For ten 64,000-block EGCRN samples, the measured means project to about 1.74 billion operations, 40,040 ticks, 46.63 million packets, and 32.2 minutes of summed tissue wall time. With eight workers, ideal two-wave execution would take about 6.4 minutes for those ten samples; actual Step 7 timing must be measured.

The registered 1,800-run null/decoy identity subset has already taken 8.13 hours wall time on eight workers. If that workload is repeated alongside the ten primary samples, the EGCRN-only projection is roughly 8.2 hours wall time, before comparators, holdout evaluation, or the Step 7 cell-metric streams. Comparator and holdout costs are not estimated by this Step 4 run.

## Gate 1

On development seeds 0–9, the perf sprint produced 1,980 cases and 126,720 query rows in 58 seconds. It recorded 34 `BUDGET_EXHAUSTED` queries and zero wrong answers. Against the same-seed archived development baseline, `I1_changed_non_BE=0`, `I2_BE_to_non_reference=0`, and `I3_wrong_answers=0`; the matched non-BE hash was identical (`fbd9696c06815b2eb3ff75f1ff1e7ac13538046acfb0175e9ef0b9678541c53f`).

**Hash clarification for review:** the literal hash in M7_PLAN.md (`daced6b1650ab464a5bcffbdee4ebc025d79403f2c976150a07b5fbc4cdf28c9`) belongs to the 7,000,000–7,000,099 archive, not development seeds 0–9. Hashes include seed and query IDs, so that value cannot be compared directly with this seed-0–9 run. The same-seed reference is `results/perf/dev_baseline_ace824a.jsonl.gz`; its matched non-BE hash and the candidate's matched hash are both `fbd9696c06815b2eb3ff75f1ff1e7ac13538046acfb0175e9ef0b9678541c53f`. The observed G1 behavior checks pass; the plan's fixed hash needs independent review before interpreting the literal hash clause.

## Archived outputs

- `results/m7/step4/smokes_per_run.csv.gz` and `smokes_summary.csv.gz`
- `results/m7/step4/subset_per_run.csv.gz` and `subset_summary.csv.gz`
- `results/m7/step4/gate1_per_run.csv.gz` and `gate1_summary.csv.gz`
- Run metadata JSON files alongside those CSVs

All new tabular results are compressed CSVs. No Step 4 output was written to Git LFS.
