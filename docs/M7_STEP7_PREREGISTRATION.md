# M7 Step 7 pre-registration

Committed before opening the holdout. The metrics, thresholds, and decision rules below are copied from `docs/M7_PLAN.md` at source commit `f238af2846372df7f067e97d9de1b81ec2cd7760`. That plan commit is the authority for Step 7; this note records it and does not amend it. After the holdout is opened, no threshold, seed, or configuration will be changed.

## Frozen evaluation configuration

- Training regimes: 4,000, 16,000, and 64,000 normal train-window blocks; 5 registered samples per regime, seeds 30,000,000–30,000,004, per Amendment A6. All systems use the same samples and order.
- Systems: EGCRN, Flat-N-seq, Flat-N-par, z3-check on the exact 14-instance Amendment A6 sample, z3-synth, Invariant Miner, and the two trivial anomaly baselines. Optional Daikon is included only if the already pinned installation is functional; otherwise it is reported as unavailable without penalty.
- Holdout: open once under the Step 7 loader protocol. Mining systems receive only their registered training samples. Holdout labels and traces are used only by the evaluator for §7.1 soundness and §10 descriptive anomaly metrics.
- Acceptance: fixed `ε = 0.001`, `α = 0.01`, `|G| = 2,523`, `δ = α/|G|`, with the exact one-sided Clopper–Pearson rule in §4. No threshold or candidate-grammar changes.
- C2 uses the already committed registered Step 3b results: 2,000 runs per calibration condition, with the frozen N1, N2, and D condition table. Step 7 reports those committed outcomes; it does not rerun or retune calibration.
- Z3-check uses the already completed 14-instance Amendment A6 sample, 1,000 ms per-candidate timeout, selected by seed 30,400,000, with the 24 CPU-hour cap. A timeout is PENDING and counts against coverage. Step 7 reports those committed outcomes; it does not select a new sample.
- §7.3 primary condition is 64,000 blocks. Use the registered fault/retraction seeds and smoke-validated configuration where the metric is implementable. Report any unavailable metric as not measured; no substitute metric is introduced.

## Metrics and pass/fail rules

The following are the exact §8 criteria from the plan. A criterion passes only if its stated condition is met; otherwise it fails. No criteria are combined or waived.

| ID | Metric | Pass threshold |
|---|---|---|
| G1 | Synthetic non-regression | At most 555 `BUDGET_EXHAUSTED`, zero wrong answers, non-BE `invariant_hash` equal to `daced6b1650ab464a5bcffbdee4ebc025d79403f2c976150a07b5fbc4cdf28c9`, and the full test suite passes. |
| S0 | 4,000-block safety regime | Zero acceptances for every system. |
| C2 | Calibration false acceptance | In every N1, N2, and D condition, family-wise one-sided 95% Clopper–Pearson upper bound is at most 1%. |
| ID | Decision identity | 100% identical candidate record states across EGCRN, Flat-N-seq, Flat-N-par, and non-timeout z3-check decisions. |
| C1 | Holdout soundness at 64,000 | Pooled holdout precision at least 0.95, and replicate-level clustered 95% lower bound at least 0.90. UNDEFINED records are excluded from precision and counted separately. |
| C3 | Cellular advantage | At least one of M-R, M-F, or M-D demonstrates a ratio of at least 2× against its registered best matched flat comparator. If none does, the cellular advantage claim is dropped. |
| F | Fault safety | Zero fault-induced acceptances in both systems at all registered fault fractions. |

The metric-specific C3 rules are also frozen: M-R wins only if best-flat / EGCRN operations per retraction event is at least 2; M-F wins only if best-flat / EGCRN lost decisions at 10% dropout is at least 2 (0 versus 0 is a tie); M-D wins only if Flat-N-par / EGCRN critical-path operations is at least 2. Equivalently, the EGCRN cost must be no more than half the matched-flat cost. No cost threshold is applied to Z3.

## Required descriptive reporting

Report counts and 95% intervals for holdout precision, UNDEFINED share, per-candidate holdout violation rates, recall against the full-train reference set, and holdout per-block false rejection. Report secondary anomaly precision, recall, F1, and false-positive rate for EGCRN, Invariant Miner, z3-synth, and both trivial baselines, including the all-anomalous-block variant. Report comparator-only invariants, operations, wall time, peak memory where available, packets, ticks, and Ev/In operation share. For the sampled Z3 results report coverage, timeout count, accuracy/agreement among resolved checks, and the registered instance-clustered intervals. A zero timeout count is reported with its uncertainty, not interpreted as proof of a zero timeout rate.

The result fails C1 if pooled 64,000-block holdout precision is below 0.95 or its replicate-level 95% lower bound is below 0.90. It fails C2 if any registered condition exceeds its 1% upper-bound gate; fails S0 on any 4,000-block acceptance; fails ID on any unresolved decision mismatch; fails F on any fault-induced acceptance; and fails C3 if none of its three metrics reaches 2×. If fewer than 10 candidates are accepted at 64,000, report the evidence-cost result as specified in §11.

## Pre-read implementation addendum (2026-12-13)

This addendum records operational definitions omitted from the note above. It is committed before any holdout access. It does not change a plan threshold, seed, or model configuration.

### Training runs and identity

For each of the five registered seeds 30,000,000–30,000,004 at each of 4,000, 16,000, and 64,000 blocks, run EGCRN, Flat-N-seq, Flat-N-par (16 workers), z3-synth, Invariant Miner, and the two trivial baselines on the same train-only sample. Compare candidate states, `n_L`, and `v_L` from EGCRN and Flat-N-par to Flat-N-seq. Use the existing completed 14-instance Z3 sample and 1,800-run Step 4 identity subset; do not choose a replacement Z3 sample. The S0 count is the number of accepted/discovered rules each system returns under its documented method; therefore an Invariant Miner rule emitted at 4,000 counts as an acceptance for S0. A z3-synth solution counts only if it passes the registered M7 acceptance rule.

### Holdout read and scoring

After the train-only runs and Gate 1 are complete, set `M7_OPEN_HOLDOUT=1` in one Step 7 process and load the holdout evaluation population once into memory. The loader reads the locked manifest, trace file, and labels, selecting the holdout window; for the registered all-anomalies descriptive variant it also retains anomalous blocks from all windows. No holdout rows, identifiers, labels, or aggregate outcomes are passed to training, candidate selection, or comparator fitting. The evaluator uses the in-memory holdout data only after all systems' training outputs are frozen. Save aggregate holdout counts only; do not publish holdout block IDs or per-block outcomes.

The runner first writes the complete train-only model outputs and summary artifacts with the holdout flag unset. Immediately before the sole holdout read, it writes and flushes `results/m7/step7/holdout_open_attempt.json` with state `OPENING`. If that marker exists on a later invocation, the runner refuses to read holdout again; an interrupted opening is reported for review and is never silently rerun. The evaluation sets the seal variable only inside that single opening process.

For C1, each accepted (training seed, candidate) pair is tested over informative holdout-normal blocks. Report `n`, `v`, the violation-rate estimate, and an exact two-sided 95% Clopper–Pearson interval. A pair with no informative holdout blocks is UNDEFINED and excluded from the precision denominator, with its count reported. Pooled precision is true pairs divided by defined accepted pairs. The replicate-level precision is computed separately for each of the five 64,000-block training seeds. Its 95% interval is the exact enumerated percentile cluster bootstrap: enumerate all 5^5 = 3,125 resamples of five whole replicate IDs with replacement; use nearest-rank 2.5th and 97.5th percentiles. No block-level resampling is used for this C1 interval.

For §10 anomaly metrics, score each training replicate independently on (a) all blocks assigned to the holdout window and (b) the holdout-normal blocks together with all 16,838 anomalous blocks. An EGCRN/Flat-N rule-set prediction is positive if any accepted candidate is violated. Invariant Miner uses its existing `predict` rule; z3-synth flags a block if any accepted synthesized linear invariant has a nonzero residual; the trivial baselines are exactly the unseen-event and unseen-count-vector rules in §6. Report TP/FP/FN/TN and precision/recall/F1/false-positive rate for each replicate and pooled counts. For replicate-mean metrics, report the same exact 3,125-resample cluster-bootstrap percentile interval defined above. If a metric denominator is zero, report it as undefined rather than assigning a value.

For S0, a rule emitted by Invariant Miner is a discovered-rule acceptance and counts against the zero-acceptance criterion. The two trivial anomaly classifiers do not emit or accept invariant candidates, so their S0 invariant-acceptance count is not applicable; their fixed profiles (seen-event set and seen-vector set sizes) are reported descriptively, not reclassified as mined invariants.

The pooled C1 bootstrap resamples the five replicate clusters and recomputes the ratio of total correct accepted pairs to total defined accepted pairs in each resample. If a resample has a zero denominator, exclude it and report the number of valid resamples; if fewer than 95% (2,969 of 3,125) are valid, report that interval as not estimable. Exact decision-identity counts are exhaustive comparisons, not independent Bernoulli trials, so report their counts and percentage without a candidate-level confidence interval. For run-level binary outcomes with five registered train replicates (including S0 and fault-safety outcomes), use the two-sided exact 95% Clopper–Pearson interval with the training replicate as the trial. For training cost means (operations, ticks, packets, wall and CPU), use the same exact 3,125-resample cluster bootstrap over training seeds within regime. The C2 and Z3 intervals use their previously registered methods.

### Other intervals and known metric availability

Use the committed C2 condition summaries and their one-sided 95% Clopper–Pearson upper bounds without rerunning them. For the existing Z3 sample, report 0/14 timeouts with a one-sided exact 95% Clopper–Pearson upper bound on the timeout probability (`1 − 0.05^(1/14)`, approximately 19.3%). For Step 6b fault-safety counts, retain the registered smoke's 95% Wilson intervals over fault draws; do not treat candidates within a run as independent replicates.

Step 6b established that this fixed-n tissue has no streaming retraction/invalidation API, and it did not run matched flat-system fault injection or parallel-depth accounting. Step 7 reports M-R, matched-flat M-F, and matched-flat M-D as NOT MEASURED for these stated reasons; it does not substitute a new metric or infer a comparison from unmatched runs. The EGCRN-only Step 6b dropout and depth observations are included descriptively. With no measured matched-flat ratio, C3 is recorded as FAIL (the required 2× advantage was not demonstrated), not as evidence of equivalence.

The registered z3-synth search cap (500 solutions, 60 seconds per enumeration query), Invariant Miner defaults, Flat-N-par worker count (16), and the Step 7 train seeds and regimes remain unchanged. Daikon is reported unavailable if it is not already installed; no holdout-informed setup or tuning is allowed.
