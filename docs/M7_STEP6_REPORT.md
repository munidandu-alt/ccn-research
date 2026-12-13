# M7 Step 6 report: sampled Z3 check

## Scope and seal

This report covers the Amendment A6 14-instance z3-check sample. It uses the registered training/identity frames only; it does not open the HDFS holdout. M7_OPEN_HOLDOUT was unset and metadata records holdout_open=false. Step 7 and the registered holdout run were not started.

The sample contains 12 primary instances (four at each of 4,000, 16,000 and 64,000 blocks) plus one identity-subset instance at 16,000 and one at 64,000. Each instance checked 2,523 candidates, for 35,322 planned candidate decisions.

## Results

All 14 instances completed. There were 35,322/35,322 resolved decisions, 0 timeouts at the 1,000 ms per-candidate timeout, 0 unattempted checks and 0 mismatches against Flat-N-seq. Coverage was 1.000 and conditional agreement was 1.000. All 14 instances were exact matches.

| Frame | Blocks | Instances | Z3 wall (h) | Z3 process CPU (h) | Instance process CPU (h) | Child CPU (h) | Timeouts | Mismatches |

|---|---:|---:|---:|---:|---:|---:|---:|---:|

| identity | 16,000 | 1 | 0.684 | 0.681 | 0.684 | 0.000 | 0 | 0 |
| identity | 64,000 | 1 | 2.204 | 2.196 | 2.204 | 0.000 | 0 | 0 |
| primary | 4,000 | 4 | 0.665 | 0.662 | 0.664 | 0.000 | 0 | 0 |
| primary | 16,000 | 4 | 2.678 | 2.665 | 2.673 | 0.000 | 0 | 0 |
| primary | 64,000 | 4 | 10.195 | 10.109 | 10.140 | 0.000 | 0 | 0 |
| **All 14** | — | **14** | **16.426** | **16.314** | **16.365** | **0.000** | **0** | **0** |

Per-instance timing, CPU accounting and outcome columns are archived in results/m7/step6/z3_sample_instances.csv.gz; per-candidate decisions are in results/m7/step6/z3_sample_candidates.csv.gz. Every row records Z3 wall/process/child CPU, whole-instance wall/process/child CPU, worker count and timeout count. There was one Python worker; child-process CPU was zero. Native thread-pool count was not separately measured.

## Uncertainty and interpretation

The candidate-level Wilson 95% interval for agreement is 0.999891–1.000000; the instance-level Wilson 95% interval for exact-match rate is 0.784689–1.000000 (14/14). The registered whole-instance cluster bootstrap interval is 1.000–1.000 for accuracy and coverage. Identity has one selected instance per size, so identity-stratum uncertainty is not estimable. This is a bounded, fixed sample of solver checks, not an equal head-to-head comparison with EGCRN; agreement is with Flat-N-seq, not ground-truth invariant truth.

## Time, cap and provenance

- Retry start/end: 2026-12-12T12:46:29Z to 2026-12-13T05:15:07Z UTC; measured retry wall time 59318.4 s (16.477 h). Retry process CPU was 58912.9 s (16.365 h); child CPU was 0.0 s.

- The first attempt was manually interrupted after 9/14 instances because a separate-shell process listing failed to show the still-attached run. There was no solver traceback or observed benchmark crash. Its 13874.578 s of Z3 CPU was preserved and passed as --prior-z3-cpu-seconds to the retry.

- Cumulative Z3 CPU, including that first attempt, was 72604.094 s (20.168 h), below the 86,400 s cap by 13795.906 s (3.832 h). The successful retry alone used 58729.516 s Z3 CPU. The first-attempt details are archived in attempt1_interrupted_meta.json and attempt1_interrupted_progress.jsonl.

- Launch-time HEAD was 4b04b1db9c4c. The loaded working-tree script contained the cap-carryover change committed as 4ff3e55e5fcd during the run; the exact relation is recorded in z3_sample_meta.json.

## Step 6 scope note

The separate M7 plan §12 Step 6 cell-metric harness smoke (retraction streams, fault injection and parallel-depth accounting) was not run in this Z3 sample. The current fixed-n tissue does not expose the required streaming/retraction metric path, so no M-R/M-F/M-D result is claimed here. This remains an explicit pre-Step-7 gap; no Step 7 work was started.

## Verification

The full local test suite passed: 1,475 passed in 35.17 s. Pytest emitted two cache-write permission warnings for .pytest_cache; they did not affect test results. Holdout remained sealed.
