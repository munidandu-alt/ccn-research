# M7 gate ablation: preregistration

**Status:** frozen before inspecting validation anomaly counts or running the ablation. No Step 7 holdout data are permitted. The evaluation window is the existing, non-holdout `calibration` window in the M7 dataset lock.

## Question

Does the M7 exact statistical evidence gate improve rule validity and block-level anomaly classification over the same flat candidate search without that gate?

## Data and fixed computation

- Use the M7 dataset-lock-verified HDFS_v1 data only. Train from normal blocks assigned to the existing `train` window. Evaluate on **all blocks** assigned to the existing `calibration` window, using its labels only for evaluation. Do not load or query `holdout`; do not set `M7_OPEN_HOLDOUT`.
- One sample size: 64,000 training-normal blocks. Five paired replicates use the registered Step 7 training seeds 30,000,000–30,000,004 and the registered training-subsample seed derivation. Every arm in a replicate uses identical training blocks, event-count features, candidate order and candidate `n_L`/`v_L` counts.
- Search the same fixed 2,523-candidate M7 grammar. `n_L` and `v_L` are the same informative and violating training-block counts used by Flat-N-par. There is no rule generation or feature change between arms.
- A validation block is flagged anomalous iff at least one rule accepted by that arm is violated on that block. If no rule is accepted, the block is predicted normal.

## Arms

For all arms, a candidate with `n_L=0` is not accepted.

1. **Exact evidence gate:** the existing `acceptance_test(n_L, v_L)` at registered ε and δ.
2. **Ungated exact rules:** accept iff `v_L=0`; no minimum informative count and no binomial test.
3. **98% support:** accept iff empirical support `1 - v_L/n_L >= 0.98`; no minimum count and no binomial test.
4. **98% support + gate minimum count:** accept iff empirical support is at least 0.98 and `n_L >= minimum_n_for_violations(v_L)` under the same registered ε and δ used by the exact gate. Do not apply the binomial-tail decision itself in this arm.

## Outcomes and interval method

Report per arm: number of accepted rules; rule precision; block-level TP, FP, FN and TN; anomaly precision, recall and F1. Rule precision is computed on calibration **normal** blocks only: among accepted candidates with at least one informative normal calibration block, a candidate is valid when its observed violation fraction is at most registered ε; undefined candidates are excluded from the denominator. Block-level confusion metrics use every calibration block and its locked anomaly label.

Report the mean across the five replicates and a paired 95% percentile interval for each scalar column. Construct the interval by enumerating the 5^5 bootstrap resamples of replicate IDs with replacement; keep all arms paired on each resample. The confusion-count columns are replicate means with the same interval. The best non-gate arm is selected by the largest mean F1 among arms 2–4; ties use the arm order listed above. For the gate-versus-best comparison, report paired differences and paired 95% intervals for rule precision, anomaly precision and F1.

## Decision rule

- **Helpful:** gate rule precision is at least 0.05 higher than the best non-gate arm and gate F1 is no more than 0.01 lower.
- **Not helpful:** the upper end of the paired 95% interval for rule-precision difference is below 0.05, and the upper ends of the paired intervals for anomaly-precision and F1 differences are both at most zero.
- **Inconclusive:** all other outcomes.

This ablation is descriptive on the calibration window and does not change, reopen or add any result to the registered Step 7 holdout evaluation.

## Runtime estimate

Planning allowance: 10 CPU minutes. The archived 64,000-block Flat-N-par cost is 1.413 process-plus-child CPU seconds per fit, or about 7 CPU seconds for five fits; validation scoring and I/O are not isolated in the archived timings. The 10-minute allowance is a conservative budget, not a new measurement. Sources: [M7_REPORT.md](M7_REPORT.md), [M7_STEP5_REPORT.md](M7_STEP5_REPORT.md).
