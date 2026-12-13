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
