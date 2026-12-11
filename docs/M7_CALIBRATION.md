# M7 Step 3b calibration (C2)

## Registered run

This is the registered FastFlat calibration run on source commit `0592b93999778439984b953a8c6cd64f7627de04`. It completed without a harness error. The per-run and summary CSVs are the source of the condition results below; `run_meta.json` records execution metadata.

| Item | Recorded value |
|---|---:|
| Conditions | 36 |
| Runs | 2000 per condition; 72000 total |
| Registered seed range | 30100000–30171999 |
| Workers | 8 |
| Start (UTC) | 2026-12-11T03:51:11Z |
| End (UTC) | 2026-12-11T07:31:10Z |
| Wall time | 13199.001 s (3.666 h) |
| Python process CPU time | 87467.078 s (24.296 h) |
| Condition execution wall / CPU | 11915.434 s / 86655.259 s |
| Fast-vector equivalence preflight | 160 runs; 1271.411 s |

## C2 gate

The preregistered gate passes only when every N1, N2 and D condition has one-sided 95% Clopper–Pearson upper bound at or below 1%.

**Overall C2: PASS** (34/34 gated conditions pass). Maximum upper bound: 0.149674% in `N1_n16000`. The registered limit is 1%.

| Condition | False-accept runs / valid | Rate | 95% CP upper | Gate |
|---|---:|---:|---:|---|
| `N1_n16000` | 0 / 2000 | 0.000000% | 0.149674% | PASS |
| `N1_n64000` | 0 / 2000 | 0.000000% | 0.149674% | PASS |
| `N2_n16000` | 0 / 2000 | 0.000000% | 0.149674% | PASS |
| `N2_n64000` | 0 / 2000 | 0.000000% | 0.149674% | PASS |
| `D_equality_2e_n16000` | 0 / 2000 | 0.000000% | 0.149674% | PASS |
| `D_equality_2e_n64000` | 0 / 2000 | 0.000000% | 0.149674% | PASS |
| `D_equality_5e_n16000` | 0 / 2000 | 0.000000% | 0.149674% | PASS |
| `D_equality_5e_n64000` | 0 / 2000 | 0.000000% | 0.149674% | PASS |
| `D_equality_20e_n16000` | 0 / 2000 | 0.000000% | 0.149674% | PASS |
| `D_equality_20e_n64000` | 0 / 2000 | 0.000000% | 0.149674% | PASS |
| `D_implication_2e_n16000` | 0 / 2000 | 0.000000% | 0.149674% | PASS |
| `D_implication_2e_n64000` | 0 / 2000 | 0.000000% | 0.149674% | PASS |
| `D_implication_5e_n16000` | 0 / 2000 | 0.000000% | 0.149674% | PASS |
| `D_implication_5e_n64000` | 0 / 2000 | 0.000000% | 0.149674% | PASS |
| `D_implication_20e_n16000` | 0 / 2000 | 0.000000% | 0.149674% | PASS |
| `D_implication_20e_n64000` | 0 / 2000 | 0.000000% | 0.149674% | PASS |
| `D_precedence_2e_n16000` | 0 / 2000 | 0.000000% | 0.149674% | PASS |
| `D_precedence_2e_n64000` | 0 / 2000 | 0.000000% | 0.149674% | PASS |
| `D_precedence_5e_n16000` | 0 / 2000 | 0.000000% | 0.149674% | PASS |
| `D_precedence_5e_n64000` | 0 / 2000 | 0.000000% | 0.149674% | PASS |
| `D_precedence_20e_n16000` | 0 / 2000 | 0.000000% | 0.149674% | PASS |
| `D_precedence_20e_n64000` | 0 / 2000 | 0.000000% | 0.149674% | PASS |
| `D_exclusion_2e_n16000` | 0 / 2000 | 0.000000% | 0.149674% | PASS |
| `D_exclusion_2e_n64000` | 0 / 2000 | 0.000000% | 0.149674% | PASS |
| `D_exclusion_5e_n16000` | 0 / 2000 | 0.000000% | 0.149674% | PASS |
| `D_exclusion_5e_n64000` | 0 / 2000 | 0.000000% | 0.149674% | PASS |
| `D_exclusion_20e_n16000` | 0 / 2000 | 0.000000% | 0.149674% | PASS |
| `D_exclusion_20e_n64000` | 0 / 2000 | 0.000000% | 0.149674% | PASS |
| `D_bound_2e_n16000` | 0 / 2000 | 0.000000% | 0.149674% | PASS |
| `D_bound_2e_n64000` | 0 / 2000 | 0.000000% | 0.149674% | PASS |
| `D_bound_5e_n16000` | 0 / 2000 | 0.000000% | 0.149674% | PASS |
| `D_bound_5e_n64000` | 0 / 2000 | 0.000000% | 0.149674% | PASS |
| `D_bound_20e_n16000` | 0 / 2000 | 0.000000% | 0.149674% | PASS |
| `D_bound_20e_n64000` | 0 / 2000 | 0.000000% | 0.149674% | PASS |
| `N3_n16000` | 0 / 2000 | 0.000000% | — | not gated (descriptive) |
| `N3_n64000` | 0 / 2000 | 0.000000% | — | not gated (descriptive) |

### False acceptances

None. The per-run CSV contains no accepted FALSE candidate in any condition; all 36 summary rows report zero false-accept runs.

## Decoy target acceptance

Every decoy target acceptance rate below is computed from its 2,000 valid runs at each sample size. The complete family-by-rho-by-size results are:

| Family | rho | n=16,000 | n=64,000 |
|---|---:|---:|---:|
| bound | 2e | 0/2000 (0.000000%) | 0/2000 (0.000000%) |
| bound | 5e | 0/2000 (0.000000%) | 0/2000 (0.000000%) |
| bound | 20e | 0/2000 (0.000000%) | 0/2000 (0.000000%) |
| equality | 2e | 0/2000 (0.000000%) | 0/2000 (0.000000%) |
| equality | 5e | 0/2000 (0.000000%) | 0/2000 (0.000000%) |
| equality | 20e | 0/2000 (0.000000%) | 0/2000 (0.000000%) |
| exclusion | 2e | 0/2000 (0.000000%) | 0/2000 (0.000000%) |
| exclusion | 5e | 0/2000 (0.000000%) | 0/2000 (0.000000%) |
| exclusion | 20e | 0/2000 (0.000000%) | 0/2000 (0.000000%) |
| implication | 2e | 0/2000 (0.000000%) | 0/2000 (0.000000%) |
| implication | 5e | 0/2000 (0.000000%) | 0/2000 (0.000000%) |
| implication | 20e | 0/2000 (0.000000%) | 0/2000 (0.000000%) |
| precedence | 2e | 0/2000 (0.000000%) | 0/2000 (0.000000%) |
| precedence | 5e | 0/2000 (0.000000%) | 0/2000 (0.000000%) |
| precedence | 20e | 0/2000 (0.000000%) | 0/2000 (0.000000%) |

The target was not accepted in any of the 30 decoy conditions.

## N3 natural near-invariants (descriptive)

N3 is untransformed calibration data and is descriptive, not part of the C2 gate. Counts below are accepted-candidate decisions accumulated over 2,000 runs; `distinct accepted` counts candidate IDs accepted at least once.

### n = 16,000

Accepted decisions: 336,012 total; 175 distinct candidate IDs accepted at least once.

| Family | Distinct accepted | Accepted decisions | Accepted in all runs |
|---|---:|---:|---:|
| EQ | 1 | 2000 | 1 |
| IMP | 31 | 62000 | 31 |
| PRE | 13 | 26000 | 13 |
| EXCL | 123 | 234636 | 112 |
| BOUND | 7 | 11376 | 5 |

### n = 64,000

Accepted decisions: 350,000 total; 175 distinct candidate IDs accepted at least once.

| Family | Distinct accepted | Accepted decisions | Accepted in all runs |
|---|---:|---:|---:|
| EQ | 1 | 2000 | 1 |
| IMP | 31 | 62000 | 31 |
| PRE | 13 | 26000 | 13 |
| EXCL | 123 | 246000 | 123 |
| BOUND | 7 | 14000 | 7 |

These are observed candidate acceptances on this calibration population; they are not evidence of rule discovery or of transfer to holdout.

## Marginal and non-marginal accepted decisions (A3)

Counts are decision totals over each condition’s 2,000 runs, split by A3’s reporting-only definition. Acceptance rules were unchanged.

| Condition | Marginal accepted decisions | Non-marginal accepted decisions |
|---|---:|---:|
| `N1_n16000` | 288,123 | 21,898 |
| `N1_n64000` | 284,007 | 39,993 |
| `N2_n16000` | 287,913 | 17,292 |
| `N2_n64000` | 284,007 | 29,993 |
| `D_equality_2e_n16000` | 288,074 | 43,800 |
| `D_equality_2e_n64000` | 284,000 | 62,000 |
| `D_equality_5e_n16000` | 288,095 | 44,234 |
| `D_equality_5e_n64000` | 284,035 | 61,965 |
| `D_equality_20e_n16000` | 288,053 | 43,751 |
| `D_equality_20e_n64000` | 284,028 | 61,973 |
| `D_implication_2e_n16000` | 276,399 | 42,091 |
| `D_implication_2e_n64000` | 272,343 | 60,123 |
| `D_implication_5e_n16000` | 276,399 | 41,844 |
| `D_implication_5e_n64000` | 272,433 | 60,130 |
| `D_implication_20e_n16000` | 276,380 | 42,071 |
| `D_implication_20e_n64000` | 272,408 | 60,112 |
| `D_precedence_2e_n16000` | 288,151 | 42,514 |
| `D_precedence_2e_n64000` | 284,014 | 61,343 |
| `D_precedence_5e_n16000` | 288,284 | 41,943 |
| `D_precedence_5e_n64000` | 284,021 | 61,077 |
| `D_precedence_20e_n16000` | 288,193 | 42,123 |
| `D_precedence_20e_n64000` | 284,007 | 60,810 |
| `D_exclusion_2e_n16000` | 275,131 | 47,807 |
| `D_exclusion_2e_n64000` | 271,232 | 65,170 |
| `D_exclusion_5e_n16000` | 275,271 | 47,720 |
| `D_exclusion_5e_n64000` | 271,288 | 65,066 |
| `D_exclusion_20e_n16000` | 275,047 | 47,685 |
| `D_exclusion_20e_n64000` | 271,309 | 65,117 |
| `D_bound_2e_n16000` | 288,109 | 44,814 |
| `D_bound_2e_n64000` | 284,014 | 62,613 |
| `D_bound_5e_n16000` | 287,997 | 44,871 |
| `D_bound_5e_n64000` | 284,049 | 62,502 |
| `D_bound_20e_n16000` | 288,151 | 45,045 |
| `D_bound_20e_n64000` | 284,028 | 62,527 |
| `N3_n16000` | 288,109 | 47,903 |
| `N3_n64000` | 284,000 | 66,000 |

## Interpretation and scope

The null and decoy conditions did not produce a false acceptance under this registered run, and all gated C2 conditions pass the registered bound. With `delta = 0.01/2,523`, the largest acceptable violation rates are 0.015% at 20,000 informative blocks, 0.048% at 64,000 and 0.058% at 100,000. The registered decoys add violations at `rho >= 2 epsilon = 0.2%`, about four times the boundary at 64,000 informative blocks (and farther above it at smaller sample sizes). C2 therefore confirms the implementation and analytic bound, not behaviour near the boundary.

Across the archived conditions, approximately 85% of accepted-candidate decisions are marginal-implied under A3.

These nulls do not test temporal drift; that is the separate C1 holdout-transfer test. No holdout was opened and no Step 4 tissue, comparator or benchmark run was started by this calibration step.
