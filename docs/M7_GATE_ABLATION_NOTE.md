# M7 gate ablation — post-hoc analysis

Date: 2026-12-13
Scope: calibration window only. The ablation is post-hoc relative to the main Step 7 verdict, though it had its own preregistration; this attribution diagnostic is also post-hoc. Neither changes the main M7 verdict or the ablation preregistered result (**INCONCLUSIVE**).

The ablation preregistration is commit `1afe9661605faa393d26826b23717f90be116a80`; the registered runner and calibration results are from `87d9963bc058289dc4c782a54e405ac7fbe0d865`. The diagnostic used the five frozen 64,000-block training candidate sets and scored them on 4,062 calibration anomalies and 111,645 calibration normals. It did not score holdout blocks. To select calibration rows, the loader traversed the source event-trace CSV and retained only rows assigned to calibration in the frozen manifest; holdout event features were not retained or scored. For the requested comparison only, it read the already-committed `results/m7/step7/holdout_candidate_soundness.csv.gz`; it did not read holdout event or label data.

## 98% support arm rule attribution

`results/m7/gate_ablation/posthoc_calibration_rule_fires.csv.gz` records, for every calibration block and each of the five training replicates, its block ID, label, and the complete sorted list of support-arm rule IDs that fired. `posthoc_support_rule_counts.csv` gives per-rule event IDs, anomaly counts and normal counts by replicate; `posthoc_diagnostic.json` records the aggregate findings.

In every replicate, the union of firing support rules flagged all **4,062/4,062 anomalies** (FN=0). **No individual rule flagged all 4,062 anomalies**: the per-replicate count of such rules is zero. Between 262 and 272 support-selected rules fired on at least one calibration block in a replicate. The observed total was 20.3–22.2 rule firings per anomaly (mean 21.8 across replicates), so FN=0 reflects the union of many rules, not one or a few universal rules.

Top five rules by anomalies flagged (same counts in each replicate):

| Rule ID | Events | Anomalies flagged | Normals flagged |
|---|---|---:|---:|
| `EQ:E5=E9` | E5, E9 | 2,339 | 335 |
| `EQ:E5=E11` | E5, E11 | 2,334 | 335 |
| `EXCL:E11,E20` | E11, E20 | 1,909 | 0 |
| `EXCL:E20,E21` | E20, E21 | 1,909 | 0 |
| `EXCL:E20,E22` | E20, E22 | 1,909 | 0 |

The exclusion rules shown are tied at 1,909; the listed three are the first by canonical candidate ID order. These counts do not show a single rule that every anomaly violates by construction. Instead, the support arm’s zero FN comes from combining hundreds of rules, with each rule covering only part of the anomaly set.

## Exact-gate invalid rules: calibration vs. committed holdout C1

The exact-gate calibration diagnostic found 10 invalid candidate-seed rows: the same two candidate IDs in each of five seeds. Each had 8 informative calibration-normal blocks and 4 violations (50%). The committed Step 7 C1 candidate file also contains 10 false candidate-seed rows, again the same two IDs in each of the five seeds.

| Source | Rule ID | Events | Per-seed evidence |
|---|---|---|---|
| Calibration exact gate | `PRE:E3->E22` | E3, E22 | n=8, v=4 (each of five seeds) |
| Calibration exact gate | `PRE:E3->E26` | E3, E26 | n=8, v=4 (each of five seeds) |
| Step 7 holdout C1, committed file only | `PRE:E3->E22` | E3, E22 | n=8, v=3 (each of five seeds) |
| Step 7 holdout C1, committed file only | `PRE:E3->E26` | E3, E26 | n=8, v=4 (each of five seeds) |

**They are the same two rule IDs** in calibration and holdout. The detailed candidate-seed rows are archived in `posthoc_exact_gate_invalid_calibration.csv` and `posthoc_exact_gate_invalid_holdout_from_committed_file.csv`.

## Artifacts and provenance

- Registered calibration outputs: `replicates.csv`, `summary.csv`, and `run_meta.json` in `results/m7/gate_ablation/`.
- Diagnostic scoring output: `posthoc_calibration_rule_fires.csv.gz`.
- Diagnostic summaries: `posthoc_support_rule_counts.csv`, `posthoc_exact_gate_invalid_calibration.csv`, `posthoc_exact_gate_invalid_holdout_from_committed_file.csv`, and `posthoc_diagnostic.json`.
- Diagnostic implementation: `experiments/diagnose_m7_gate_ablation.py`.
- The support-rule attribution pass used the frozen training candidate counts; it did not refit the candidates or change any decision threshold. The registered ablation verdict remains INCONCLUSIVE.

## Arm 4 correction and fixed-floor diagnostic (pre-run, 2026-12-14)

The original preregistered Arm 4 (`98% support + gate minimum count`) computes `minimum_n_for_violations(v_L)` using the same ε and δ and the same `acceptance_test` as the exact gate. It is therefore a gate-derived lookup, not an independent fixed evidence floor; its matching decisions must not be interpreted as evidence that a separate simple floor reproduces the gate. The original four-arm results and preregistered INCONCLUSIVE verdict remain archived unchanged.

A separate post-hoc diagnostic will add one fixed-floor comparator: accept iff `n_L >= 12,433` and empirical support is at least 98%. The count 12,433 is the exact gate's zero-violation minimum, so this comparator is still a gate-informed reference, not an independently selected threshold. It will use the five frozen 64,000-block training candidate sets (seeds 30,000,000–30,000,004) and calibration window only. Report paired replicate metrics and 95% intervals descriptively; do not change any preregistered criterion or verdict. No holdout data, labels or candidate results will be read.