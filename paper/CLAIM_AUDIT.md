# Claim audit for `paper/main.tex`

Snapshot: repository HEAD `e4a509c4ac529fa77a40bfcba925d3f459e0a56b` on `feat/m7-hdfs-invariants`. The hashes below identify the exact committed source version for each claim. No experiment code was changed, no new experiment was run, and no sealed holdout data were read. Main paper includes only aggregate values already in reports or committed ablation summaries.

## Prompt-number check

The requested headline values agree with the repository: C1 is 998/1,008 = 0.990079 (99.01% rounded to two decimals); secondary EGCRN/Flat-N-par F1 is 0.9467 and precision 0.9898; Step 6b records 229/229 acceptances lost in each of ten 10% dropout draws, with zero new acceptances. The anomaly confusion counts in `docs/M7_REPORT.md` are pooled across five model replicates: their positive total is 7,985 = 5 × 1,597 holdout anomalies, and their negative total is 558,225 = 5 × 111,645 holdout normals. They are replicate-block outcomes, not unique-block counts. The C1 distinct-rule count (203 defined IDs) is directly confirmed by the committed candidate summary; two IDs are false and 201 true.

## Numerical and factual claims

| Paper claim / number | Exact source path | Source commit |
|---|---|---|
| HDFS counts: 575,061 blocks; 558,223 normal; 16,838 anomalous; 29 templates; 60/20/20 split | `results/m7/dataset_lock.json`; `docs/M7_PLAN.md` | `281ddcbc096e98146af60748b961ecd386c986a1`; `f4bd3c5600716982933df4e80dec2799a79fbe0d` |
| Split rule is label-informed block-start order; crossing blocks 72,239 and 67,161 | `results/m7/dataset_lock.json`; `docs/M7_PLAN.md` | `281ddcbc096e98146af60748b961ecd386c986a1`; `f4bd3c5600716982933df4e80dec2799a79fbe0d` |
| Holdout 111,645 normal / 1,597 anomalous; 5 training seeds; sizes 4,000 / 16,000 / 64,000; seed range 30,000,000–30,000,004 | `docs/M7_REPORT.md`; `docs/M7_STEP7_PREREGISTRATION.md` | `e4a509c4ac529fa77a40bfcba925d3f459e0a56b`; `0667beb1a3590b686735cb6754fddcb17753cbb2` |
| Candidate grammar 2,523 with family sizes 406/812/812/406/87; ε=.001, α=.01, Bonferroni denominator 2,523; zero-violation floor 12,433 | `docs/M7_PLAN.md`; `docs/PAPER_DOSSIER.md` | `f4bd3c5600716982933df4e80dec2799a79fbe0d`; `b5af4165d5911da055ef22b782e785d9f6e1b71b` |
| C1 pooled 998/1,008; precision .990079; cluster interval [.990040,.990099]; binomial interval [.981831,.995233] | `docs/M7_REPORT.md`; `docs/PAPER_DOSSIER.md` | `e4a509c4ac529fa77a40bfcba925d3f459e0a56b`; `b5af4165d5911da055ef22b782e785d9f6e1b71b` |
| C1 distinct 203 defined rules (201 true, 2 false), 230 accepted IDs total, 27 undefined; same invalid rules PRE:E3->E22 and PRE:E3->E26; 8 informative blocks each; calibration 4/8 violations each; holdout 3/8 and 4/8 | `docs/M7_REPORT.md`; `docs/M7_GATE_ABLATION_NOTE.md`; `results/m7/step7/holdout_candidate_soundness.csv.gz` | `e4a509c4ac529fa77a40bfcba925d3f459e0a56b`; `6a6fd9f240e7e4e43bca91aeff84b477d479f25f`; `cfbbe409f827257dae7c45102ac07687dc725700` |
| C1 16,000 distinct defined IDs 147; 710/710 true | `results/m7/step7/holdout_candidate_soundness.csv.gz`; `docs/M7_REPORT.md` | `cfbbe409f827257dae7c45102ac07687dc725700`; `e4a509c4ac529fa77a40bfcba925d3f459e0a56b` |
| Table 1 G1: 19,800 cases, 1,267,200 queries, 555 budget exhausted, 0 wrong; same-seed hash | `docs/M7_STEP4_REPORT.md`; `docs/M7_REPORT.md` | `ae47f6b3b494e4b197574c64e6afe65dfc1abe3e`; `e4a509c4ac529fa77a40bfcba925d3f459e0a56b` |
| S0: 5 samples; 21–22 rules in each; exact intervals 0–52.18% and 47.82–100% | `docs/M7_REPORT.md`; `results/m7/step7/training_runs.csv.gz` | `e4a509c4ac529fa77a40bfcba925d3f459e0a56b`; `570a2116a18f3e5c4bbbcddae11cf71509784e85` |
| C2: 34/34; 0 false-accept runs; .149675% upper; 1% criterion | `docs/M7_REPORT.md`; `docs/M7_CALIBRATION.md`; `results/m7/step3b/summary.csv` | `e4a509c4ac529fa77a40bfcba925d3f459e0a56b`; `759a38897a9a7e14029ef23fe358f050d1816273`; `e00bed4208b442e4cea783ab26b1675ad56682e5` |
| ID: 37,845 records/system, 1,800/1,800 subset, 14 instances, 35,322/35,322 Z3 candidate decisions | `docs/M7_REPORT.md`; `docs/M7_STEP4_REPORT.md`; `docs/M7_STEP6_REPORT.md` | `e4a509c4ac529fa77a40bfcba925d3f459e0a56b`; `ae47f6b3b494e4b197574c64e6afe65dfc1abe3e`; `5b10863bd395e996d27b35ead799791173885908` |
| C3 and M7 F not demonstrated; registered comparison is 2× | `docs/M7_STEP7_PREREGISTRATION.md`; `docs/M7_REPORT.md` | `0667beb1a3590b686735cb6754fddcb17753cbb2`; `e4a509c4ac529fa77a40bfcba925d3f459e0a56b` |
| Prior cell-splitting ratio 1.00× | `docs/WRITEUP_M0_M6.md` | `e03915fc9c523d4bd35846e6f06dda289ee1b9fc` |
| 10% dropout, 229 losses, 10/10 draws, 0 unexpected, Wilson intervals 72.2–100% and 0–27.8% | `docs/M7_STEP6B_REPORT.md` | `f238af2846372df7f067e97d9de1b81ec2cd7760` |
| Table 2 confusion counts and metrics: EGCRN / Flat-N-par and Invariant Miner; all reported CIs | `docs/M7_REPORT.md` | `e4a509c4ac529fa77a40bfcba925d3f459e0a56b` |
| Trivial unseen-vector F1 .9759 | `docs/M7_REPORT.md` | `e4a509c4ac529fa77a40bfcba925d3f459e0a56b` |
| Original four-arm gate ablation: rule counts and metrics; the 98% + minimum-n arm is a gate-derived lookup mathematically equivalent to exact-gate acceptance, not an independent floor; original INCONCLUSIVE verdict and paired deltas | `results/m7/gate_ablation/summary.csv`; `results/m7/gate_ablation/replicates.csv`; `docs/M7_GATE_ABLATION_NOTE.md` | `6a6fd9f240e7e4e43bca91aeff84b477d479f25f` |
| Post-hoc fixed-floor diagnostic: 12,433 + 98% support, 291.4 accepted, 0.823845 rule precision, 0.783205 anomaly precision, 1.000 recall, 0.873078 F1, with paired replicate-cluster intervals | `results/m7/gate_ablation/posthoc_fixed_floor/summary.csv`; `results/m7/gate_ablation/posthoc_fixed_floor/paired_differences.csv`; `docs/M7_GATE_ABLATION_NOTE.md` | Runner source commit `36b94b8286f070627e086944e9773c9337fc62cc`; result provenance is recorded in `run_meta.json` |
| M4 seen 660/660; unseen 540; M5 zero wrong; M5 null .025%; M5 noisy mutation 2 vs 0; M6 v1 19/704; v2 704/704; M6 availability | `docs/M4_REPORT.md`; `docs/M5_REPORT.md`; `docs/M6_REPORT.md`; `docs/M6_CALIBRATION_V2.md` | `439101349aef8a132586d66d8737e3cfaa2aba54`; `920ae578caf39f3ba7fc81a45e5998b233c30426`; `9d0be19530bb2bdfa797163d86d0faf7121f2c95`; `15a130c10765a99d9978d6fc10cea8e3336febbb` |
| M6 v1 family-wise failure 19/704; v2 704/704; r56/r64 true-law availability for associativity and commutativity | `docs/M6_REPORT.md`; `docs/M6_CALIBRATION_V2.md`; `results/m6_true_law_availability.csv` | `9d0be19530bb2bdfa797163d86d0faf7121f2c95`; `15a130c10765a99d9978d6fc10cea8e3336febbb`; `89da88b01825c18a4125585e169c81b651f166ab` |
| Invariant Miner settings 0.98, 0.5, scales 1/2/3; 29 count features; SVD and subset search | `experiments/vendor/loglizer/models/InvariantsMiner.py`; `experiments/experiment_011_m7_step7.py` | `64cc36055ff8f3b7fa167b4cc10a8bea833b4537`; `c03863dc1cf0a8bd4ecc8f9a119f3481650d11fa` |
| M7 hashes/anchors, 1,484 tests in 31.53 s; 3,609.477 s train wall / 3,593.109 s CPU; 66.749 s holdout wall / 65.969 s CPU; Flat-N-par 16 workers | `docs/M7_REPORT.md`; `results/m7/step7/TRAINING_ARTIFACT_LOG.md`; `docs/M7_STEP6_REPORT.md` | `e4a509c4ac529fa77a40bfcba925d3f459e0a56b`; `0597f285d4718fccf9ce5f2d58a4abcc9db15a43`; `5b10863bd395e996d27b35ead799791173885908` |
| Step 7 Z3 1,000 ms timeout, 24 CPU-hour cap, zero timeouts, 19.3% upper; 16.426 h wall / 16.314 h CPU; one worker | `docs/M7_STEP6_REPORT.md`; `docs/M7_REPORT.md` | `5b10863bd395e996d27b35ead799791173885908`; `e4a509c4ac529fa77a40bfcba925d3f459e0a56b` |
| Development/preregistration commits and post-hoc status | `docs/M7_STEP7_PREREGISTRATION.md`; `docs/M7_GATE_ABLATION_NOTE.md`; `docs/M6_CALIBRATION_V2.md`; current Git history | `0667beb1a3590b686735cb6754fddcb17753cbb2`; `6a6fd9f240e7e4e43bca91aeff84b477d479f25f`; `15a130c10765a99d9978d6fc10cea8e3336febbb`; `e4a509c4ac529fa77a40bfcba925d3f459e0a56b` |
| External citation year 2010 and title/authors for Lou et al. | `experiments/vendor/loglizer/models/InvariantsMiner.py` (vendor header) | `64cc36055ff8f3b7fa167b4cc10a8bea833b4537`; full record in `paper/references.bib` (USENIX ATC 2010 page URL; no page numbers listed on the USENIX page) |
| Section numbers, table numbers, M0–M7 stage labels | Document structure; `docs/PAPER_DOSSIER.md` | `b5af4165d5911da055ef22b782e785d9f6e1b71b` |

## Items deliberately not asserted

- CPU model, RAM, OS build, and native thread-pool count are not consistently recorded; the paper says these are missing.
- The M7 anomaly table is reported as pooled five-replicate outcomes; it is not a unique-block confusion matrix.
- No original Lou et al. benchmark number is quoted. The vendored defaults and feature path are described, and an apples-to-apples comparison is explicitly disclaimed.
- No claim of universal rule truth, open-ended discovery, or cellular advantage is made.
- The 203-rule distinct view and calibration-vs-holdout invalid-rule overlap are documented as observed aggregates, not independent trials.

## Gate-ablation correction addendum (2026-12-14)

The original snapshot above did not identify that Arm 4's minimum-count lookup called the same binomial gate and was therefore tautological. The original result files remain unchanged, but the paper now describes that arm as gate-derived and reports a separate post-hoc calibration-only comparison using the fixed count 12,433. The threshold itself was selected from the exact gate, so the new result is not an independently preregistered comparison. The diagnostic did not select, score or use holdout blocks; its loader streamed the source CSVs to filter calibration records and verified whole-file hashes. See `docs/M7_GATE_ABLATION_NOTE.md` and `results/m7/gate_ablation/posthoc_fixed_floor/`.
