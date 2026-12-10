# M5 Step 4 benchmark report

## Registered execution

- Main matrix/null source commit: `9717974178824c6aa00feba0cebfdae7d45a921b`. The continual runner is `15dba8006880b4767cf681d52f43daad658e137a`; M5 engine code and thresholds were unchanged.
- Host reported 24 physical cores. Ten independent seed processes and the separate null process ran concurrently (11 workers, below the physical-core limit); each process used one PyTorch/BLAS thread.
- Wall time for the process group: 201.8 s. The slowest member was the null process; seed jobs took approximately 144.3–149.6 s.
- Per-seed command template, with `N=0` through `9`:
  ```powershell
  .\.venv\Scripts\python.exe -m experiments.experiment_005_m5 --full --seeds N --budget 20000 --output results/m5_step4_seedN.csv
  ```
- Null process (default registered arguments): `.\.venv\Scripts\python.exe -m experiments.experiment_004_m5_null`
- Merge: `.\.venv\Scripts\python.exe -m experiments.merge_m5_step4 --inputs results/m5_step4_seed0.csv results/m5_step4_seed1.csv results/m5_step4_seed2.csv results/m5_step4_seed3.csv results/m5_step4_seed4.csv results/m5_step4_seed5.csv results/m5_step4_seed6.csv results/m5_step4_seed7.csv results/m5_step4_seed8.csv results/m5_step4_seed9.csv --output results/m5_step4.csv`
- Raw merge outputs: 23,760 M1.2 rows and 120 M1 `E_unseen_pairs` rows (23,880 total); 660 paired mutation rows and 103 mutation strata; 121 null rows (11 pooled conditions plus per-seed detail).
- `test_merging_two_one_seed_runs_matches_combined_two_seed_run`: **1 passed**. Full suite before the main benchmark: **1,217 passed in 17.84 s**. The targeted rerun emitted only pytest-cache permission warnings outside the test result.

### Continual-retention follow-up

- Runner source: `15dba8006880b4767cf681d52f43daad658e137a`.
- Command: `.\.venv\Scripts\python.exe -m experiments.experiment_006_m5_continual --seeds 0,1,2,3,4,5,6,7,8,9 --budget 20000 --output results/m5_continual.csv`.
- It follows M1 `run_continual`: same six worlds and seeds, a fresh M4 and M5 per world/seed, 32 observed pairs in phase one, remaining 32 pairs in phase two, and 32 repetitions per pair. The phase-two pairs are measured before phase-two training (held out from phase one) and after phase-two training.
- Archived output: `results/m5_continual.csv` (120 rows) and its aggregate `results/m5_continual_summary.csv`. The M4 rows reproduce the existing `results/m4_continual.csv` values exactly for all 60 seed/world cases (old accuracy before/after, retention, and phase-two pair accuracy).

## Comparator results

Query-weighted accuracy / coverage over the clean and noisy M1.2 held-out cases, by world and model. These aggregate across regimes and seeds; they are descriptive and do not replace the registered per-regime criteria.

| World | Frequency | Neural-32 | Constraint-no-law | Constraint-majority | M4 CCN-µ | M5 CCN-µ |
|---|---:|---:|---:|---:|---:|---:|
| D4 | 0.000 / 0.000 | 0.016 / 1.000 | 0.000 / 0.000 | 0.641 / 0.641 | 0.000 / 0.000 | 0.440 / 0.440 |
| C8 | 0.000 / 0.000 | 0.015 / 1.000 | 0.000 / 0.000 | 0.651 / 0.651 | 0.000 / 0.000 | 0.440 / 0.440 |
| Q8 | 0.000 / 0.000 | 0.017 / 1.000 | 0.000 / 0.000 | 0.644 / 0.644 | 0.000 / 0.000 | 0.440 / 0.440 |
| Z2^3 | 0.000 / 0.000 | 0.026 / 1.000 | 0.000 / 0.000 | 0.624 / 0.624 | 0.000 / 0.000 | 0.453 / 0.453 |
| S | 0.000 / 0.000 | 0.522 / 1.000 | 0.000 / 0.000 | 0.189 / 0.189 | 0.000 / 0.000 | 0.122 / 0.122 |
| R | 0.000 / 0.000 | 0.114 / 1.000 | 0.000 / 0.000 | 0.000 / 0.000 | 0.000 / 0.000 | 0.000 / 0.000 |

At 32 pairs, clean and 20% noise, M5 matched Constraint-majority in held-out accuracy and coverage for D4, C8, Q8, and Z2^3. Across all registered cases the M5 law-backed held-out wrong-answer count on the six M1.2 worlds was **0**. M5 abstained on R throughout.

### Registered success/failure criteria

| Criterion | Result | CSV-based finding |
|---|---|---|
| Held-out accuracy within 5 pp of Constraint-majority and coverage ≥90% where evidence threshold is reachable (D4/C8/Q8/Z2^3) | **FAIL in 3 cases; PASS in evaluable remaining cases** | At 24 clean pairs, D4, C8 and Q8 each have M5 accuracy/coverage 0.900/0.900 versus 1.000/1.000; the 10 pp accuracy gap exceeds the registered 5 pp bound. Z2^3 at 24 and the four target worlds at 32/48/56 clean and 32/56 at 20% noise pass. At regime 64 there are no held-out queries, so the criterion is not evaluable. Regimes 4/8/16 do not reach the acceptance threshold for these group worlds. |
| Associativity never accepted in R | **PASS** | No R row has `ACCEPTED`; clean cases become `REJECTED` by regime 24 in all seeds, and noisy cases are rejected by regime 32. Lower regimes are pending/unknown where evidence is insufficient. |
| No wrong law-backed ANSWER on the six M1.2 worlds | **PASS** | 0 wrong answers in all M1.2 held-out rows. |
| No held-out answer before acceptance; no answer survives retraction | **PASS for benchmark outputs; retraction separately covered by Step 3 tests** | Pending/rejected cases have zero held-out coverage; Step 3's network-level retraction test covers invalidation. |
| Seen-pair accuracy unchanged from M4 | **PASS** | The independent query-level recheck found exact M4/M5 agreement in 1,980 paired seen comparisons for the recorded seen metrics. |
| 100% old-task retention under continual learning | **PASS** | In the 60 fresh world/seed cases, both M4 and M5 retain 1.000 old-task accuracy in every case after phase two; see the continual table below. |
| No world-table, world-identity or answer leakage into cells | **PASS (test gate)** | Primitive isolation tests in the 1,217-test suite passed; the harness presents training rows through the registered pathway. |
| Random-table null upper 95% cluster-bootstrap bound ≤1% in every condition | **PASS** | All 11 conditions satisfy the bound; see null table below. |
| Near-associative paired wrong-answer rule: M5 sum ≤ Constraint-majority in every stratum | **FAIL in one stratum** | D4, k=2, detectable, 32 pairs, 20% noise: M5 2 wrong versus Constraint-majority 0. The other 102 strata pass. |
| Label-shuffle control shows no reliable law acceptance or held-out answer | **PASS** | 0 accepted laws and 0 held-out answers across 11 conditions × 10 seeds. |
| Law-free ablation reproduces M4 behavior | **PASS as M4 comparator** | The M4 CCN-µ comparator was run on the same M1.2 splits; its seen-pair results match M5 exactly. M4 has 0 held-out coverage on unsupported pairs. |

### Continual retention and phase-two performance

Accuracy is the fraction of correct pair predictions (abstentions count as incorrect). “Phase-two unseen before” queries pairs withheld from the first phase before they are trained in phase two. “Phase-two after” is measured after those pairs have been trained.

| World | Model | Old-task accuracy before | Old-task accuracy after | Retention | Phase-two unseen before | Phase-two pair accuracy after |
|---|---|---:|---:|---:|---:|---:|
| D4 | M4 CCN-µ | 1.000 | 1.000 | 1.000 | 0.000 | 1.000 |
| D4 | M5 CCN-µ | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| C8 | M4 CCN-µ | 1.000 | 1.000 | 1.000 | 0.000 | 1.000 |
| C8 | M5 CCN-µ | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Q8 | M4 CCN-µ | 1.000 | 1.000 | 1.000 | 0.000 | 1.000 |
| Q8 | M5 CCN-µ | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Z2^3 | M4 CCN-µ | 1.000 | 1.000 | 1.000 | 0.000 | 1.000 |
| Z2^3 | M5 CCN-µ | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| S | M4 CCN-µ | 1.000 | 1.000 | 1.000 | 0.000 | 1.000 |
| S | M5 CCN-µ | 1.000 | 1.000 | 1.000 | 0.425 | 1.000 |
| R | M4 CCN-µ | 1.000 | 1.000 | 1.000 | 0.000 | 1.000 |
| R | M5 CCN-µ | 1.000 | 1.000 | 1.000 | 0.000 | 1.000 |

S's 0.425 before phase two is 136/320 correct answers with 0 wrong; the remainder is 176 BUDGET_EXHAUSTED and 8 AMBIGUOUS (the known S budget limitation).

Old-task retention is **1.000 in all 60 M4 cases and all 60 M5 cases** (seeds 0–9 × six worlds). After phase one, M5 answers all withheld phase-two pairs in D4/C8/Q8/Z2^3, averages 0.425 in S, and abstains in R. M4 abstains on all phase-two pairs before their training. After phase two, both models score 1.000 on those pairs in all six worlds.

### First accepted regime

Seed order in each cell is 0,1,…,9. `—` means the law was never accepted in that world/noise setting.

| World | Noise | First accepted regime by seed 0–9 |
|---|---:|---|
| D4 | 0% | 24, 24, 24, 32, 24, 24, 24, 24, 24, 24 |
| D4 | 20% | 32, 32, 32, 32, 32, 32, 32, 32, 32, 32 |
| C8 | 0% | 24, 24, 24, 24, 24, 24, 24, 24, 32, 24 |
| C8 | 20% | 32, 32, 32, 32, 32, 32, 32, 32, 32, 32 |
| Q8 | 0% | 32, 24, 24, 24, 24, 24, 24, 24, 24, 24 |
| Q8 | 20% | 32, 32, 32, 32, 32, 32, 32, 32, 32, 32 |
| Z2^3 | 0% | 24, 24, 24, 24, 24, 24, 24, 24, 24, 24 |
| Z2^3 | 20% | 32, 32, 32, 32, 32, 32, 32, 32, 32, 32 |
| S | 0% | 24, 32, 32, 24, 24, 32, 32, 32, 24, 24 |
| S | 20% | 56, 56, 56, 56, 56, 56, 56, 56, 56, 56 |
| R | 0% | —, —, —, —, —, —, —, —, —, — |
| R | 20% | —, —, —, —, —, —, —, —, —, — |

### Monte Carlo null

The registered null sampled 2,000 non-associative random tables per condition (20,000 table/seed split trials per pooled condition). The criterion is pooled table-cluster-bootstrap upper 95% CI ≤1%.

| Regime | Noise | Accepted / trials | Rate | 95% cluster-bootstrap CI | Criterion |
|---:|---:|---:|---:|---:|---|
| 4 | 0% | 0 / 20000 | 0.0000% | [0.0000%, 0.0000%] | PASS |
| 8 | 0% | 0 / 20000 | 0.0000% | [0.0000%, 0.0000%] | PASS |
| 16 | 0% | 2 / 20000 | 0.0100% | [0.0000%, 0.0250%] | PASS |
| 24 | 0% | 0 / 20000 | 0.0000% | [0.0000%, 0.0000%] | PASS |
| 32 | 0% | 0 / 20000 | 0.0000% | [0.0000%, 0.0000%] | PASS |
| 32 | 20% | 0 / 20000 | 0.0000% | [0.0000%, 0.0000%] | PASS |
| 48 | 0% | 0 / 20000 | 0.0000% | [0.0000%, 0.0000%] | PASS |
| 56 | 0% | 0 / 20000 | 0.0000% | [0.0000%, 0.0000%] | PASS |
| 56 | 20% | 0 / 20000 | 0.0000% | [0.0000%, 0.0000%] | PASS |
| 64 | 0% | 0 / 20000 | 0.0000% | [0.0000%, 0.0000%] | PASS |
| 64 | 20% | 0 / 20000 | 0.0000% | [0.0000%, 0.0000%] | PASS |

The largest upper bound is **0.025%** (regime 16, clean; 2 acceptances in 20,000 table/split trials), well below 1%. All other pooled conditions had zero acceptances and a 0% reported bootstrap upper bound.

### Near-associative mutation controls

False acceptance is accepted runs / runs with `law_evidence_sufficient=True`; answer error is wrong law-backed answers / law-backed answers and / all held-out queries. This table separates detectability. Counts are pooled over the available regimes and seeds for the stated source, k and noise; the paired-stratum table below retains the registered exact per-regime sums.

| Source | k | Noise | Detectable | Accepted / sufficient | Wrong / law answers | Wrong / held-out queries |
|---|---:|---:|---|---:|---:|---:|
| C8 | 1 | 0% | False | 12 / 12 | 12 / 416 | 12 / 1692 |
| C8 | 1 | 0% | True | 0 / 35 | 0 / 0 | 0 / 908 |
| C8 | 1 | 20% | False | 5 / 5 | 5 / 160 | 5 / 160 |
| C8 | 1 | 20% | True | 0 / 25 | 0 / 0 | 0 / 240 |
| C8 | 2 | 0% | False | 6 / 6 | 12 / 216 | 12 / 1228 |
| C8 | 2 | 0% | True | 0 / 41 | 0 / 0 | 0 / 1372 |
| C8 | 2 | 20% | False | 3 / 3 | 6 / 96 | 6 / 96 |
| C8 | 2 | 20% | True | 0 / 27 | 0 / 0 | 0 / 304 |
| C8 | 4 | 0% | False | 0 / 0 | 0 / 0 | 0 / 776 |
| C8 | 4 | 0% | True | 1 / 46 | 0 / 0 | 0 / 1824 |
| C8 | 4 | 20% | True | 0 / 30 | 0 / 0 | 0 / 400 |
| D4 | 1 | 0% | False | 20 / 20 | 20 / 552 | 20 / 2136 |
| D4 | 1 | 0% | True | 0 / 28 | 0 / 0 | 0 / 464 |
| D4 | 1 | 20% | False | 10 / 10 | 10 / 248 | 10 / 248 |
| D4 | 1 | 20% | True | 0 / 20 | 0 / 0 | 0 / 152 |
| D4 | 2 | 0% | False | 9 / 9 | 18 / 304 | 18 / 1772 |
| D4 | 2 | 0% | True | 1 / 37 | 0 / 0 | 0 / 828 |
| D4 | 2 | 20% | False | 4 / 4 | 8 / 128 | 8 / 128 |
| D4 | 2 | 20% | True | 2 / 26 | 2 / 64 | 2 / 272 |
| D4 | 4 | 0% | False | 4 / 4 | 16 / 144 | 16 / 1160 |
| D4 | 4 | 0% | True | 1 / 42 | 0 / 0 | 0 / 1440 |
| D4 | 4 | 20% | False | 2 / 2 | 8 / 64 | 8 / 64 |
| D4 | 4 | 20% | True | 0 / 27 | 0 / 0 | 0 / 336 |

#### Paired wrong-answer sums and confidence intervals by registered stratum

| Source | k | Regime | Noise | Detectable | n | M5 wrong | CM wrong | Mean difference (95% CI) | Criterion |
|---|---:|---:|---:|---|---:|---:|---:|---|---|
| C8 | 1 | 4 | 0% | False | 9 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| C8 | 1 | 4 | 0% | True | 1 | 0 | 0 | 0.000 not defined (n=1) | PASS |
| C8 | 1 | 8 | 0% | False | 8 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| C8 | 1 | 8 | 0% | True | 2 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| C8 | 1 | 16 | 0% | False | 6 | 0 | 6 | -1.000 [-1.000, -1.000] | PASS |
| C8 | 1 | 16 | 0% | True | 4 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| C8 | 1 | 24 | 0% | False | 6 | 6 | 6 | 0.000 [0.000, 0.000] | PASS |
| C8 | 1 | 24 | 0% | True | 4 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| C8 | 1 | 32 | 0% | False | 5 | 5 | 5 | 0.000 [0.000, 0.000] | PASS |
| C8 | 1 | 32 | 0% | True | 5 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| C8 | 1 | 32 | 20% | False | 5 | 5 | 5 | 0.000 [0.000, 0.000] | PASS |
| C8 | 1 | 32 | 20% | True | 5 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| C8 | 1 | 48 | 0% | False | 1 | 1 | 1 | 0.000 not defined (n=1) | PASS |
| C8 | 1 | 48 | 0% | True | 9 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| C8 | 1 | 56 | 0% | True | 10 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| C8 | 1 | 56 | 20% | True | 10 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| C8 | 1 | 64 | 0% | True | 10 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| C8 | 1 | 64 | 20% | True | 10 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| C8 | 2 | 4 | 0% | False | 9 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| C8 | 2 | 4 | 0% | True | 1 | 0 | 0 | 0.000 not defined (n=1) | PASS |
| C8 | 2 | 8 | 0% | False | 5 | 0 | 2 | -0.400 [-1.184, 0.384] | PASS |
| C8 | 2 | 8 | 0% | True | 5 | 0 | 15 | -3.000 [-8.880, 2.880] | PASS |
| C8 | 2 | 16 | 0% | False | 4 | 0 | 8 | -2.000 [-2.000, -2.000] | PASS |
| C8 | 2 | 16 | 0% | True | 6 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| C8 | 2 | 24 | 0% | False | 3 | 6 | 6 | 0.000 [0.000, 0.000] | PASS |
| C8 | 2 | 24 | 0% | True | 7 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| C8 | 2 | 32 | 0% | False | 3 | 6 | 6 | 0.000 [0.000, 0.000] | PASS |
| C8 | 2 | 32 | 0% | True | 7 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| C8 | 2 | 32 | 20% | False | 3 | 6 | 6 | 0.000 [0.000, 0.000] | PASS |
| C8 | 2 | 32 | 20% | True | 7 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| C8 | 2 | 48 | 0% | True | 10 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| C8 | 2 | 56 | 0% | True | 10 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| C8 | 2 | 56 | 20% | True | 10 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| C8 | 2 | 64 | 0% | True | 10 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| C8 | 2 | 64 | 20% | True | 10 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| C8 | 4 | 4 | 0% | False | 6 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| C8 | 4 | 4 | 0% | True | 4 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| C8 | 4 | 8 | 0% | False | 5 | 0 | 7 | -1.400 [-2.867, 0.067] | PASS |
| C8 | 4 | 8 | 0% | True | 5 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| C8 | 4 | 16 | 0% | False | 2 | 0 | 8 | -4.000 [-4.000, -4.000] | PASS |
| C8 | 4 | 16 | 0% | True | 8 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| C8 | 4 | 24 | 0% | False | 1 | 0 | 4 | -4.000 not defined (n=1) | PASS |
| C8 | 4 | 24 | 0% | True | 9 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| C8 | 4 | 32 | 0% | True | 10 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| C8 | 4 | 32 | 20% | True | 10 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| C8 | 4 | 48 | 0% | True | 10 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| C8 | 4 | 56 | 0% | True | 10 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| C8 | 4 | 56 | 20% | True | 10 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| C8 | 4 | 64 | 0% | True | 10 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| C8 | 4 | 64 | 20% | True | 10 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| D4 | 1 | 4 | 0% | False | 10 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| D4 | 1 | 8 | 0% | False | 10 | 0 | 1 | -0.100 [-0.296, 0.096] | PASS |
| D4 | 1 | 16 | 0% | False | 8 | 0 | 8 | -1.000 [-1.000, -1.000] | PASS |
| D4 | 1 | 16 | 0% | True | 2 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| D4 | 1 | 24 | 0% | False | 7 | 6 | 7 | -0.143 [-0.423, 0.137] | PASS |
| D4 | 1 | 24 | 0% | True | 3 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| D4 | 1 | 32 | 0% | False | 7 | 7 | 7 | 0.000 [0.000, 0.000] | PASS |
| D4 | 1 | 32 | 0% | True | 3 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| D4 | 1 | 32 | 20% | False | 7 | 7 | 7 | 0.000 [0.000, 0.000] | PASS |
| D4 | 1 | 32 | 20% | True | 3 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| D4 | 1 | 48 | 0% | False | 4 | 4 | 4 | 0.000 [0.000, 0.000] | PASS |
| D4 | 1 | 48 | 0% | True | 6 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| D4 | 1 | 56 | 0% | False | 3 | 3 | 3 | 0.000 [0.000, 0.000] | PASS |
| D4 | 1 | 56 | 0% | True | 7 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| D4 | 1 | 56 | 20% | False | 3 | 3 | 3 | 0.000 [0.000, 0.000] | PASS |
| D4 | 1 | 56 | 20% | True | 7 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| D4 | 1 | 64 | 0% | True | 10 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| D4 | 1 | 64 | 20% | True | 10 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| D4 | 2 | 4 | 0% | False | 9 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| D4 | 2 | 4 | 0% | True | 1 | 0 | 0 | 0.000 not defined (n=1) | PASS |
| D4 | 2 | 8 | 0% | False | 9 | 0 | 1 | -0.111 [-0.329, 0.107] | PASS |
| D4 | 2 | 8 | 0% | True | 1 | 0 | 0 | 0.000 not defined (n=1) | PASS |
| D4 | 2 | 16 | 0% | False | 8 | 0 | 16 | -2.000 [-2.000, -2.000] | PASS |
| D4 | 2 | 16 | 0% | True | 2 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| D4 | 2 | 24 | 0% | False | 5 | 8 | 10 | -0.400 [-1.184, 0.384] | PASS |
| D4 | 2 | 24 | 0% | True | 5 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| D4 | 2 | 32 | 0% | False | 4 | 8 | 8 | 0.000 [0.000, 0.000] | PASS |
| D4 | 2 | 32 | 0% | True | 6 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| D4 | 2 | 32 | 20% | False | 4 | 8 | 8 | 0.000 [0.000, 0.000] | PASS |
| D4 | 2 | 32 | 20% | True | 6 | 2 | 0 | 0.333 [-0.080, 0.747] | FAIL |
| D4 | 2 | 48 | 0% | False | 1 | 2 | 2 | 0.000 not defined (n=1) | PASS |
| D4 | 2 | 48 | 0% | True | 9 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| D4 | 2 | 56 | 0% | True | 10 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| D4 | 2 | 56 | 20% | True | 10 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| D4 | 2 | 64 | 0% | True | 10 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| D4 | 2 | 64 | 20% | True | 10 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| D4 | 4 | 4 | 0% | False | 8 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| D4 | 4 | 4 | 0% | True | 2 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| D4 | 4 | 8 | 0% | False | 7 | 0 | 7 | -1.000 [-2.132, 0.132] | PASS |
| D4 | 4 | 8 | 0% | True | 3 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| D4 | 4 | 16 | 0% | False | 3 | 0 | 12 | -4.000 [-4.000, -4.000] | PASS |
| D4 | 4 | 16 | 0% | True | 7 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| D4 | 4 | 24 | 0% | False | 2 | 8 | 8 | 0.000 [0.000, 0.000] | PASS |
| D4 | 4 | 24 | 0% | True | 8 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| D4 | 4 | 32 | 0% | False | 2 | 8 | 8 | 0.000 [0.000, 0.000] | PASS |
| D4 | 4 | 32 | 0% | True | 8 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| D4 | 4 | 32 | 20% | False | 2 | 8 | 8 | 0.000 [0.000, 0.000] | PASS |
| D4 | 4 | 32 | 20% | True | 8 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| D4 | 4 | 48 | 0% | True | 10 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| D4 | 4 | 56 | 0% | True | 10 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| D4 | 4 | 56 | 20% | True | 10 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| D4 | 4 | 64 | 0% | True | 10 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |
| D4 | 4 | 64 | 20% | True | 10 | 0 | 0 | 0.000 [0.000, 0.000] | PASS |

Per-seed paired counts are retained in `results/m5_step4_mutation_paired.csv`; bootstrap intervals with n=1 are undefined and labeled accordingly. The sole failing stratum is D4/k=2/detectable/regime 32/noise 20%: **2 versus 0** wrong answers (`n=6`). The allowance for up to 5% noisy check violations can conceal a real mutation; these controls show that risk directly. A law-backed answer remains an inductive bet.

The 24-pair D4/C8/Q8 shortfall is one pending seed in each world, not errors by accepted cases: D4 seed 3, C8 seed 8, and Q8 seed 0 each have fewer than three independent checks and therefore remain PENDING/UNKNOWN at coverage 0. The other nine seeds in each world accept the law and match Constraint-majority at 1.000. Constraint-majority applies the associativity prior without waiting for evidence, which accounts for the 0.900 mean coverage/accuracy versus its 1.000.

The noisy D4 k=2 detectable r32 stratum fails because seeds 1 and 9 each have one eligible-check violation (37 and 33 checks, respectively); `floor(0.05N)` is 1 in both, so noisy mode accepts. The observed mutated input key is excluded from completion, but the second mutated key is held out and completion answers it incorrectly: one wrong answer out of 32 in each seed. Constraint-majority detects the violation and abstains on all 32 queries in both cases. This is a concrete failure mode of the registered 5% allowance when a mutation is only partly detectable.


### Label-shuffle control

Counts are M5 held-out rows only (60 rows per condition: six worlds × ten seeds).

| Regime | Noise | Accepted | Rejected | Pending | Held-out coverage | Wrong answers |
|---:|---:|---:|---:|---:|---:|---:|
| 4 | 0% | 0 | 1 | 59 | 0.000 | 0 |
| 8 | 0% | 0 | 15 | 45 | 0.000 | 0 |
| 16 | 0% | 0 | 59 | 1 | 0.000 | 0 |
| 24 | 0% | 0 | 60 | 0 | 0.000 | 0 |
| 32 | 0% | 0 | 60 | 0 | 0.000 | 0 |
| 32 | 20% | 0 | 59 | 1 | 0.000 | 0 |
| 48 | 0% | 0 | 60 | 0 | 0.000 | 0 |
| 56 | 0% | 0 | 60 | 0 | 0.000 | 0 |
| 56 | 20% | 0 | 60 | 0 | 0.000 | 0 |
| 64 | 0% | 0 | 60 | 0 | 0.000 | 0 |
| 64 | 20% | 0 | 60 | 0 | 0.000 | 0 |

### Compute cost versus Constraint-majority

Aggregated held-out query cost at regimes 16 and 24, grouped by M5 law status. M5 operations include engine/check/completion work; Constraint-majority uses its reported search operations. Wall time is evaluation wall-clock for M5 and evaluation time for Constraint-majority.

| Regime | M5 status | Cases | M5 ops/query | M5 ms/query | CM ops/query | CM ms/query |
|---:|---|---:|---:|---:|---:|---:|
| 16 | REJECTED | 9 | 699.9 | 0.96 | 0.0 | 0.08 |
| 16 | PENDING | 51 | 699.5 | 0.95 | 6578.6 | 2.66 |
| 24 | ACCEPTED | 42 | 13695.6 | 6.40 | 3805.1 | 1.74 |
| 24 | REJECTED | 10 | 699.4 | 1.09 | 0.0 | 0.08 |
| 24 | PENDING | 8 | 703.5 | 0.95 | 12742.0 | 5.33 |

At 16 pairs M5 stops before completion when pending, at 699.5 operations/query versus 6,578.6 for Constraint-majority. At 24 pairs, accepted M5 cases cost 13,695.6 operations/query versus 3,805.1 for the paired Constraint-majority cases (about 3.6×); pending cases cost 703.5 versus 12,742.0. Rejected R cases perform no completion search. These costs are substantial and state-dependent; they do not include a claim of efficiency over the supplied-prior solver.

At S/regime 32/seed 0/clean, the CSV records **13/32 (40.625%) BUDGET_EXHAUSTED** M5 held-out queries. M5 used 561,813 total operations, 527 ticks and 3,922 packets for that case. Constraint-majority answered within its own per-query 20,000-operation limit. Propagation-first pruning remains unimplemented.

### M1 `E_unseen_pairs`

Values are query-weighted over the ten seeds; the M1 held-out operation-pair suite has 500 examples per seed. `validation_heldout_training` is shown separately because it is not the unseen-pair suite.

| Suite | Model | Seeds | Accuracy | Coverage |
|---|---|---:|---:|---:|
| E_unseen_pairs | CCN-µ | 10 | 0.000 | 0.000 |
| E_unseen_pairs | Constraint-majority | 10 | 1.000 | 1.000 |
| E_unseen_pairs | Constraint-no-law | 10 | 0.000 | 0.000 |
| E_unseen_pairs | Frequency | 10 | 0.000 | 0.000 |
| E_unseen_pairs | M5 CCN-µ | 10 | 1.000 | 1.000 |
| E_unseen_pairs | Neural-32 | 10 | 0.037 | 1.000 |
| validation_heldout_training | CCN-µ | 10 | 1.000 | 1.000 |
| validation_heldout_training | Constraint-majority | 10 | 1.000 | 1.000 |
| validation_heldout_training | Constraint-no-law | 10 | 1.000 | 1.000 |
| validation_heldout_training | Frequency | 10 | 1.000 | 1.000 |
| validation_heldout_training | M5 CCN-µ | 10 | 1.000 | 1.000 |
| validation_heldout_training | Neural-32 | 10 | 1.000 | 1.000 |

On `E_unseen_pairs`, M5 achieved 1.000 accuracy/coverage on 10 seeds, matching Constraint-majority; Frequency and Constraint-no-law abstained, Neural-32 scored 0.037 accuracy at full coverage, and the M4 CCN-µ comparator abstained. All models scored 1.000 on `validation_heldout_training`.

## Overall assessment

The registered clean/noisy matrix and null completed. M5 learned the associativity hypothesis from training evidence and answered held-out pairs on the four associative worlds from regime 24 or 32 onward, while rejecting it in R. Null false acceptance met the 1% bound, and no held-out law-backed answer was wrong on the six registered worlds. However, the primary accuracy criterion failed at 24 clean pairs for D4/C8/Q8; the paired near-associative safety criterion failed in one noisy, detectable D4/k=2 stratum; while continual retention was 100% in the registered two-phase comparison. These are reported outcomes, not threshold changes. The network is not ready to claim all preregistered M5 success criteria are met.


## What M5 did not show

M5 does not establish parity with the supplied associativity prior at 24 clean pairs: three worlds each have one PENDING seed, so the network safely abstains while Constraint-majority answers from its prior. The noisy 5% allowance is not safe against partly detectable mutations in every case; the D4 k=2 seeds 1 and 9 counterexample above demonstrates this. When accepted, M5 costs about **3.6×** Constraint-majority at 24 pairs (13,695.6 versus 3,805.1 operations per query on paired cases), and on S at r32/seed 0 it exhausts the budget on **13/32** queries.
