# M7 Step 5 comparator report

This report uses the committed train-only smoke outputs. The holdout stayed sealed (M7_OPEN_HOLDOUT unset). The 4,000-, 16,000- and 64,000-block samples used registered timing seeds 30,900,000–30,900,002.

## CPU logging and run duration

The original smoke metadata records 12,726.76 seconds (212.1 minutes) of wall time. It did not record process_time() or child-process CPU time, so the smoke's CPU minutes cannot be recovered from its logs. The comparator finished; no timeout or restart occurred. The smoke cap is therefore a protocol deviation: its 240 CPU-minute limit cannot be verified. Flat-N-par was among the smoke comparators and configured 16 Python workers; its three rows total 0.94 wall seconds. That worker count makes wall time an unsafe CPU proxy, but the short measured duration does not support claiming that total CPU likely exceeded 240 minutes. Native thread-pool counts were not captured on the original run.

The Step 5 runner now writes per-comparator and total wall time, process CPU time, child CPU time, total CPU time, configured Python worker count, and detected native thread-pool settings. process_time() includes CPU used by the runner's threads. Child CPU is collected from os.times() deltas. The original run's missing CPU measurements remain null in run_meta.json; no values have been estimated as if they were measured.

## Smoke timings

Wall seconds per input block are elapsed wall time divided by sample size. They are workload-normalized descriptions, not per-block marginal costs: each comparator evaluates the full candidate grammar for the whole sample.

| Comparator | 4,000 blocks ms/block | 16,000 blocks ms/block | 64,000 blocks ms/block | Configured Python workers |
|---|---:|---:|---:|---:|
| Flat-N-seq | 0.3493 | 0.3921 | 0.4109 | 1 |
| Flat-N-par | 0.0226 | 0.0093 | 0.0110 | 16 |
| z3-check | 145.4837 | 149.4042 | 147.6039 | 1 |
| z3-synth | 0.2161 | 0.0594 | 0.0250 | 1 |
| Invariant Miner | 2.0668 | 4.4233 | 2.6736 | 1 |

The full smoke took 212.1 wall minutes. At 4,000 blocks, all systems accepted zero candidates. Flat-N-par and z3-check matched Flat-N-seq at every size, with zero z3-check timeouts. Z3-synth returned its 500-solution cap at each size; its accepted counts were 0, 1 and 14. Invariant Miner returned 22, 21 and 22 invariants. These are timing and output counts, not a claim that the methods have equivalent accuracy.

The CSV has 18 data rows: six comparators at each of three sizes. The grammar has 2,523 candidates. Flat-N-seq, Flat-N-par and z3-check each processed 7,569 candidate/sample decisions across the three smoke samples; z3-check made 7,569 solver queries with zero timeouts. Z3-synth made 1,500 solver calls (500 per sample). Invariant Miner fit three samples. Separately, the Gate 1 log records 1,980 cases and 126,720 queries.

## Step 7 projected cost

The primary R=5 matrix projection multiplies each one-run smoke time by five. CPU time was not logged, so only wall projections can be reported from the archived run.

| Comparator | Projected wall minutes, R=5 and all three sizes | Projected CPU minutes |
|---|---:|---|
| Flat-N-seq | 2.83 | Not measured; historical smoke has no CPU counters |
| Flat-N-par | 0.08 | Not measured; 16 workers were configured |
| z3-check | 1,034.92 | Not measured; one Python worker configured |
| z3-synth | 0.28 | Not measured; one Python worker configured |
| Invariant Miner | 20.85 | Not measured; one Python worker configured |
| **Sum of measured comparator wall times** | **1,058.96** | **Unavailable** |

There is a larger cost in the Step 7 decision-identity subset. The plan requires 50 runs in each of 36 Step 3b conditions; 18 conditions use 16,000 blocks and 18 use 64,000. Extrapolating the z3-check smoke timings gives **177,556.8 wall minutes** for z3-check alone (900 runs at each size). This is roughly 123.3 days of serial elapsed time. Adding the primary z3-check matrix gives **178,591.7 wall minutes** (about 124 days), before other systems. The all-comparator primary matrix plus this z3 subset is at least **178,615.7 wall minutes**. The previously discussed roughly 142,500 minutes (99 days) is the reduced two-size estimate; it is not the full three-size projection. These extrapolations use one timing seed per size and are not CPU-time measurements.

Under Amendment A6, the sampled z3-check set is projected at about **1,025 wall minutes** (17.1 hours): four primary instances per size plus one decision-identity instance at each available size. This includes 35,322 candidate checks. A 1,000 ms solver timeout limits solver waiting to 9.81 CPU-hours in the worst case; formula construction and other overhead are additional. The cumulative hard stop is 24 CPU-hours. The actual CPU total and coverage will be measured and reported on the authorized sample run.

## Gate 1

The development-seed Gate 1 run processed 126,720 queries. It had 34 BUDGET_EXHAUSTED outcomes, the same count and share as the Step 4 baseline (0.0268308%). There were zero such outcomes outside regimes 24 and 32.

| Regime | Queries | BUDGET_EXHAUSTED | Share |
|---:|---:|---:|---:|
| 4 | 11,520 | 0 | 0% |
| 8 | 11,520 | 0 | 0% |
| 16 | 11,520 | 0 | 0% |
| 24 | 11,520 | 6 | 0.052083% |
| 32 | 23,040 | 28 | 0.121528% |
| 48 | 11,520 | 0 | 0% |
| 56 | 23,040 | 0 | 0% |
| 64 | 23,040 | 0 | 0% |

All 34 exhaustion outcomes were held-out queries in world S, control none. The aggregate share did not rise above Step 4's share, and exhaustion did not spread beyond regimes 24 and 32.
