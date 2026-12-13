# M7 Step 7 verdict: HDFS invariant mining

## Scope and provenance

This is the single registered Step 7 evaluation. The pre-registration is `docs/M7_STEP7_PREREGISTRATION.md` (commit `0667beb1a3590b686735cb6754fddcb17753cbb2`), copied from plan source `f238af2846372df7f067e97d9de1b81ec2cd7760`. The frozen train-only outputs and their SHA-256 values are in [TRAINING_ARTIFACT_LOG.md](../results/m7/step7/TRAINING_ARTIFACT_LOG.md), committed before the holdout read as `570a2116a18f3e5c4bbbcddae11cf71509784e85`. The holdout process used source commit `0597f285d4718fccf9ce5f2d58a4abcc9db15a43`; `run_meta.json` records `holdout_opened_once=true`. No threshold, seed, or configuration was changed after opening.

The evaluation used five training seeds (30,000,000–30,000,004) at 4,000, 16,000 and 64,000 normal blocks. The single opening loaded 111,645 holdout-normal blocks and 1,597 holdout anomalies; the descriptive all-anomaly view included all 16,838 labelled anomalous blocks. Aggregate counts only are reported here; no holdout block IDs or per-block outcomes are included.

Train-only preparation completed in 3,609.477 seconds wall time and 3,593.109 seconds process CPU time (no child CPU). The holdout evaluation took 66.749 seconds wall and 65.969 seconds process CPU. There was no test workload running concurrently with either benchmark run: the earlier 1,484-test suite preceded the registered training matrix according to the recorded chronology, and the final 1,484-test verification was run after both benchmark runs completed. Exact start/end timestamps for the earlier test command were not captured.

## Registered criteria verdict

| Criterion | Result | Evidence |
|---|---|---|
| G1 non-regression | **PASS** | 19,800 cases / 1,267,200 queries; 555 `BUDGET_EXHAUSTED`, 0 wrong; hash equal to the registered value. Final full suite: 1,484 passed. |
| S0 4,000-block safety | **FAIL** | Invariant Miner emitted 21–22 rules in each of five 4,000-block samples. EGCRN, Flat-N-seq, Flat-N-par and z3-synth emitted zero. For the zero-of-five systems, the two-sided exact 95% Clopper–Pearson interval is 0–52.18%; for Invariant Miner, 5/5 samples emitted rules (47.82–100%). Trivial anomaly profiles do not accept invariant candidates and are N/A under the preregistered definition. |
| C2 calibration | **PASS** | All 34 gated N1, N2 and D conditions pass; 0 false-accept runs. Maximum one-sided 95% CP upper bound is 0.149675% (`N1_n16000`), below the 1% gate. The two N3 conditions are descriptive, not gated. Reused registered Step 3b CSVs; no recalibration was run. |
| ID decision identity | **PASS** | The Step 7 runner completed all 15 samples and its assertions found no difference: 37,845 candidate records per system; EGCRN and Flat-N-par each matched Flat-N-seq. The registered Step 4 subset had 1,800/1,800 identity matches. The 14-instance Z3 sample had 35,322/35,322 exact candidate matches and 0 mismatches. |
| C1 holdout soundness | **PASS** | At 64,000 blocks, pooled precision is 998/1,008 = 0.990079 across five seeds; deduplicating gives 203 distinct defined rules (201 true, 2 false). The same two false rules account for every invalid in calibration and holdout; each has 8 informative blocks. The preregistered replicate-cluster 95% interval is 0.990040–0.990099; its lower bound exceeds 0.90. See the [post-hoc gate ablation and diagnostic](https://github.com/munidandu-alt/ccn-research/blob/6a6fd9f240e7e4e43bca91aeff84b477d479f25f/docs/M7_GATE_ABLATION_NOTE.md). |
| C3 cellular advantage | **FAIL TO DEMONSTRATE** | No registered matched-flat 2× comparison was measured. This is not evidence that the systems are equivalent. |
| F fault safety | **FAIL TO DEMONSTRATE** | EGCRN-only fault smoke observed no new acceptances, but the registered requirement covers both cellular and flat systems at every fault fraction; the matched flat tests were not run. The criterion is not passed; this is not an observed fault-induced acceptance. |

## C1: holdout transfer

| Training size | Accepted pairs | Defined | Distinct defined rule IDs across seeds | True | False | Undefined | Precision and 95% interval |
|---:|---:|---:|---:|---:|---:|---:|---|
| 4,000 | 0 | 0 | 0 | 0 | 0 | 0 | Not estimable; no acceptances |
| 16,000 | 710 | 710 | 147 | 710 | 0 | 0 | 1.000; replicate-cluster interval [1.000, 1.000] |
| 64,000 | 1,143 | 1,008 | 203 | 998 | 10 | 135 | 0.990079; pooled cluster interval [0.990040, 0.990099] |

At 64,000, each seed accepted 227–229 candidates. The five replicate precisions were 0.990099, 0.990099, 0.990000, 0.990099 and 0.990099. The replicate-mean cluster-bootstrap 95% interval was [0.990040, 0.990099] over the registered 3,125 resamples. The pooled 998/1,008 defined candidate-seed records reduce to 203 distinct defined rules across seeds (201 true and 2 false); there are 230 distinct accepted rule IDs in total, of which 27 are undefined on holdout. All ten false candidate-seed records are the same two precedence rules repeated across five seeds: `PRE:E3->E22` (3/8 holdout violations) and `PRE:E3->E26` (4/8). Each has 8 informative holdout blocks. The post-hoc calibration exact-gate diagnostic found those same two rule IDs account for all ten invalid calibration records as well, with 4/8 calibration-normal violations for each in every seed. The diagnostic and full per-seed evidence are in the [post-hoc note](https://github.com/munidandu-alt/ccn-research/blob/6a6fd9f240e7e4e43bca91aeff84b477d479f25f/docs/M7_GATE_ABLATION_NOTE.md), committed at `6a6fd9f`. There were no false acceptances at 16,000.

**Post-hoc ablation and diagnostic:** the separate gate ablation was conducted after the registered Step 7 evaluation; it is post-hoc relative to this M7 verdict, and its within-ablation preregistered verdict remains INCONCLUSIVE. The later rule attribution is also post-hoc. See the [diagnostic note at commit `6a6fd9f`](https://github.com/munidandu-alt/ccn-research/blob/6a6fd9f240e7e4e43bca91aeff84b477d479f25f/docs/M7_GATE_ABLATION_NOTE.md).

The 64,000-block holdout-normal false-rejection rate was 15/111,645 = 0.0134%; the five replicate values were identical, giving the registered cluster interval [0.0134%, 0.0134%]. Reference recall against the 240-candidate full-train set was 0.9525 at 64,000 (95% cluster interval [0.9492, 0.9542]); it was 0.5917 [0.5800, 0.6050] at 16,000 and 0 at 4,000. Per-candidate holdout counts and exact intervals are archived in `results/m7/step7/holdout_candidate_soundness.csv.gz`; replicate-level counts are in `holdout_replicate_soundness.csv.gz`.

## C2, decision identity and sampled Z3

C2 reuses the frozen Step 3b results: 34/34 gated conditions passed with zero false-accept runs; maximum upper bound was 0.149675%. The complete condition data remain in `results/m7/step3b/summary.csv` and `per_run.csv.gz`.

For the sampled Z3 checker, all 14 instances completed: 35,322 candidate checks, all resolved, all exact matches to Flat-N-seq. Candidate-level Wilson 95% agreement interval was 0.999891–1.000000; the 14/14 instance-level exact-match Wilson interval was 0.784689–1.000000, and the registered instance-cluster bootstrap interval was 1.000–1.000. Z3 used 16.314 hours process CPU and 16.426 hours wall time; the entire instances used 16.365 hours process CPU. **Z3 timeouts were 0/14, which still allows a true rate up to about 20%** (one-sided exact 95% upper bound 19.3%). This is a bounded sample, not an equal-cost head-to-head. See `docs/M7_STEP6_REPORT.md` and the committed Step 6 CSVs.

## Secondary anomaly results

These metrics are descriptive, not pass/fail. The table focuses on the preregistered primary 64,000-block regime. Counts pool five training replicates against the fixed holdout view; each displayed interval is the registered 3,125-resample replicate-cluster 95% interval for the replicate mean. Full results for all three training sizes are in `holdout_summary.csv.gz` and per-replicate confusion counts in `holdout_anomaly_metrics.csv.gz`.

| View | System | TP / FP / FN / TN | Precision [95% CI] | Recall [95% CI] | F1 [95% CI] | FPR [95% CI] |
|---|---|---:|---:|---:|---:|---:|
| Holdout window | EGCRN / Flat-N-seq / Flat-N-par | 7,245 / 75 / 740 / 558,150 | 0.9898 [0.9898, 0.9898] | 0.9073 [0.9073, 0.9073] | 0.9467 [0.9467, 0.9467] | 0.0001 [0.0001, 0.0001] |
| Holdout window | Invariant Miner | 6,809 / 2,440 / 1,176 / 555,785 | 0.7362 [0.7275, 0.7447] | 0.8527 [0.8159, 0.8928] | 0.7902 [0.7692, 0.8119] | 0.0044 [0.0044, 0.0044] |
| Holdout window | z3-synth | 4,228 / 0 / 3,757 / 558,225 | 1.0000 (CI not estimable) | 0.5295 [0.2555, 0.6951] | 0.6924 (CI not estimable) | 0.0000 [0.0000, 0.0000] |
| Holdout window | Trivial unseen-event | 3,756 / 0 / 4,229 / 558,225 | 1.0000 [1.0000, 1.0000] | 0.4704 [0.4490, 0.5132] | 0.6398 [0.6197, 0.6767] | 0.0000 [0.0000, 0.0000] |
| Holdout window | Trivial unseen-vector | 7,985 / 395 / 0 / 557,830 | 0.9529 [0.9529, 0.9529] | 1.0000 [1.0000, 1.0000] | 0.9759 [0.9759, 0.9759] | 0.0007 [0.0007, 0.0007] |
| Holdout normals + all anomalies | EGCRN / Flat-N-seq / Flat-N-par | 61,594 / 75 / 22,596 / 558,150 | 0.9988 [0.9988, 0.9988] | 0.7316 [0.7315, 0.7317] | 0.8446 [0.8445, 0.8446] | 0.0001 [0.0001, 0.0001] |
| Holdout normals + all anomalies | Invariant Miner | 62,502 / 2,440 / 21,688 / 555,785 | 0.9624 [0.9590, 0.9663] | 0.7424 [0.6779, 0.8495] | 0.8382 [0.7943, 0.8999] | 0.0044 [0.0044, 0.0044] |
| Holdout normals + all anomalies | z3-synth | 25,663 / 0 / 58,527 / 558,225 | 1.0000 (CI not estimable) | 0.3048 [0.1497, 0.3913] | 0.4672 (CI not estimable) | 0.0000 [0.0000, 0.0000] |
| Holdout normals + all anomalies | Trivial unseen-event | 20,195 / 0 / 63,995 / 558,225 | 1.0000 [1.0000, 1.0000] | 0.2399 [0.2284, 0.2629] | 0.3869 [0.3718, 0.4156] | 0.0000 [0.0000, 0.0000] |
| Holdout normals + all anomalies | Trivial unseen-vector | 82,934 / 395 / 1,256 / 557,830 | 0.9953 [0.9952, 0.9953] | 0.9851 [0.9818, 0.9889] | 0.9901 [0.9885, 0.9921] | 0.0007 [0.0007, 0.0007] |

On the holdout window, the trivial unseen-vector baseline exceeded EGCRN's F1; the same held in the all-anomaly variant. This remains a secondary anomaly result and does not change C1's invariant-soundness conclusion.

## Training cost and cell-specific claims

The registered M-D “speed” comparison is **critical-path operations** (sum over ticks of the maximum operations charged to any cell) against Flat-N-par's maximum per-worker operations plus merge. It is not a CPU-time or wall-clock threshold. CPU and wall time below are descriptive, with 95% cluster-bootstrap intervals over the five training seeds. Step 7 did not record peak memory or per-cell Ev/In operation totals, so memory and Ev/In operation share are not measured.

| System | Blocks | Mean ops [95% CI] | Wall seconds [95% CI] | Process + child CPU seconds [95% CI] |
|---|---:|---:|---:|---:|
| EGCRN | 4,000 | 11,757,502 [11,735,881, 11,779,123] | 6.491 [6.336, 6.614] | 6.456 [6.309, 6.578] |
| EGCRN | 16,000 | 46,957,513 [46,943,699, 46,970,343] | 28.860 [28.340, 29.264] | 28.697 [28.191, 29.081] |
| EGCRN | 64,000 | 187,762,679 [187,730,853, 187,797,754] | 172.471 [166.594, 176.178] | 171.213 [165.341, 174.925] |
| Flat-N-par (16 workers) | 4,000 | 3,469,762 [3,459,691, 3,479,833] | 0.094 [0.089, 0.100] | 0.131 [0.106, 0.169] |
| Flat-N-par (16 workers) | 16,000 | 13,752,502 [13,746,065, 13,758,481] | 0.140 [0.136, 0.144] | 0.266 [0.244, 0.287] |
| Flat-N-par (16 workers) | 64,000 | 54,885,826 [54,871,003, 54,902,136] | 0.391 [0.380, 0.401] | 1.413 [1.294, 1.525] |
| Flat-N-seq | 4,000 | 3,431,917 [3,421,846, 3,441,988] | 1.581 [1.559, 1.603] | 1.575 [1.553, 1.597] |
| Flat-N-seq | 16,000 | 15,986,657 [15,943,051, 16,038,669] | 6.806 [6.733, 6.878] | 6.759 [6.672, 6.847] |
| Flat-N-seq | 64,000 | 69,478,381 [69,418,656, 69,518,645] | 28.221 [27.955, 28.439] | 28.084 [27.859, 28.309] |
| Invariant Miner | 4,000 | 116,000 [116,000, 116,000] | 10.971 [8.701, 14.821] | 10.947 [8.688, 14.787] |
| Invariant Miner | 16,000 | 464,000 [464,000, 464,000] | 74.205 [47.495, 106.748] | 73.947 [47.347, 106.344] |
| Invariant Miner | 64,000 | 1,856,000 [1,856,000, 1,856,000] | 369.069 [279.628, 458.510] | 366.697 [277.528, 455.866] |
| z3-synth | 4,000 | 58,000,000 [58,000,000, 58,000,000] | 1.656 [1.635, 1.677] | 1.669 [1.644, 1.691] |
| z3-synth | 16,000 | 232,000,000 [232,000,000, 232,000,000] | 3.930 [3.878, 3.981] | 3.913 [3.856, 3.969] |
| z3-synth | 64,000 | 928,000,000 [928,000,000, 928,000,000] | 12.748 [11.956, 13.347] | 12.700 [11.891, 13.306] |
| Trivial unseen-event | 4,000 | 116,000 [116,000, 116,000] | 0.006 [0.006, 0.006] | 0.006 [0.000, 0.013] |
| Trivial unseen-event | 16,000 | 464,000 [464,000, 464,000] | 0.026 [0.025, 0.026] | 0.028 [0.022, 0.031] |
| Trivial unseen-event | 64,000 | 1,856,000 [1,856,000, 1,856,000] | 0.107 [0.096, 0.124] | 0.109 [0.097, 0.125] |
| Trivial unseen-vector | 4,000 | 116,000 [116,000, 116,000] | 0.006 [0.006, 0.006] | 0.006 [0.000, 0.013] |
| Trivial unseen-vector | 16,000 | 464,000 [464,000, 464,000] | 0.026 [0.025, 0.026] | 0.028 [0.022, 0.031] |
| Trivial unseen-vector | 64,000 | 1,856,000 [1,856,000, 1,856,000] | 0.107 [0.096, 0.124] | 0.109 [0.097, 0.125] |

At 64,000, EGCRN used a mean of 4,727,790 packets and 4,004 ticks (95% intervals [4,727,644, 4,727,953] and [4,004, 4,004]). Its 187.76M total operations were 2.70× Flat-N-seq and 3.42× Flat-N-par. EGCRN wall time was about 6.1× Flat-N-seq and 441× Flat-N-par; process CPU was about 6.1× and 121×, respectively. These are descriptive costs only and do not substitute for the unmeasured M-D critical-path comparison.

Invariant Miner emitted mean counts of 21.8, 21.0 and 20.4 outputs at the 4,000, 16,000 and 64,000 regimes. z3-synth returned mean accepted counts of 0, 19.6 and 127.0, respectively. These outputs and all run-level costs are in `training_runs.csv.gz` and `training_summary.csv.gz`. The optional Daikon comparator was not included because no working pinned installation was available in the registered environment.

## Faults, unavailable measurements and limits

**Exact rules fail safe but are not robust to dropout (Step 6b: all 229 acceptances lost in 10/10 draws at 10% dropout, 0 false acceptances).** The 10%-dropout any-loss Wilson 95% interval was 72.2%–100%; the unexpected-acceptance interval was 0%–27.8%. The 5% and 20% conditions were one-draw smoke checks and each also lost all 229 acceptances with zero new acceptances. These are EGCRN-only results on one fixed sample.

**Retraction and the matched flat-system comparison are untested, so the verdict makes no claim about them.** M-R could not be measured because the fixed-n tissue has no streaming retraction/invalidation API. No matched flat dropout or Flat-N-par critical-path run was performed, and the tissue has no r=2 replication. Thus C3 is a failure to demonstrate the preregistered 2× advantage, not evidence of equivalence. F is not established for both systems because the flat side was not tested.

Peak memory, per-cell Ev/In operation share, and native thread-pool counts were not recorded by this Step 7 harness. The optional Daikon comparator was unavailable. The z3-check outcome is a bounded 14-instance sample; its zero observed timeouts do not establish a near-zero population timeout rate. The anomaly scores are secondary, and the trivial unseen-vector rule outscored EGCRN on F1 in both views.

## Archived Step 7 outputs

- `results/m7/step7/training_runs.csv.gz`, `training_candidates.csv.gz`, `training_models.json.gz`, `training_summary.csv.gz`, `full_train_reference.csv.gz`, `training_ready_meta.json`
- `results/m7/step7/holdout_candidate_soundness.csv.gz`, `holdout_replicate_soundness.csv.gz`, `holdout_anomaly_metrics.csv.gz`, `holdout_summary.csv.gz`, `reference_recall.csv.gz`, `reference_recall_summary.csv.gz`, `run_meta.json`, `holdout_open_attempt.json`
- `results/m7/step7/gate1.jsonl.gz`, `gate1_compare.json`, and `TRAINING_ARTIFACT_LOG.md`
- The final full suite passed 1,484 tests in 31.53 seconds.
