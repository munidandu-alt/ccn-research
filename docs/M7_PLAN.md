# M7 Plan: Calibrated Invariant Mining on Loghub HDFS_v1 (preregistration)

**Status:** proposal for independent review. Docs only. No M7 code, download, data run or branch work beyond this file is authorized until this plan is approved. Once approved, every number, range, threshold and criterion below is frozen; any later change is a labelled, dated amendment appended at the end, and a failure found after a run is reported, not repaired by changing a criterion.

**Naming.** The system is the Evidence-Gated Cellular Rule Network (EGCRN; `ccn` in code), as in `docs/WRITEUP_M0_M6.md`.

## 0. Why M7, and what it is not

M0–M6 tested evidence-gated rule acceptance on 8×8 synthetic tables. The write-up (§8–§11) left three open items: (1) the method has never touched real data; (2) no cell-specific advantage has been shown (candidate splitting tied a flat thread pool at 1.00×); (3) retraction cost and cell-failure robustness have never been measured. M7 tests all three on one public, labelled log dataset, with one fixed grammar.

M7 is **selection among a fixed invariant grammar**, checked against real traces, with a calibrated false-acceptance bound. It is not open-ended discovery, not an anomaly detector benchmark, and not a claim that EGCRN beats SMT solvers or log-analysis tools.

**Out of scope (frozen, excluded from M7 diffs).** Tuning on the 8-symbol table worlds; the r16 group-world exhaustion (239 `BUDGET_EXHAUSTED` queries in groups at r16, part of the 555 recorded in PR 3) as a documented limit; any change to M5/M6 acceptance rules or thresholds. Evidence-checking cost (Ev/In accounting, about 90% of M5 cost) is measured descriptively only and is not the main claim.

## 1. Claims under test

- **C1 — Holdout soundness.** Invariants accepted from normal training traces hold on later, held-out normal traces at the declared tolerance.
- **C2 — Calibrated false acceptance.** Over the whole search (all candidates, all regimes), the family-wise rate of accepting a false invariant is at most 1% (one-sided 95% upper bound), on whole-search nulls and on structured near-invariant decoys built from real traces.
- **C3 — Cell-specific value.** On at least one of three registered metrics (retraction cost, cell-failure robustness, parallel depth), the cellular implementation beats the best matched flat implementation of the identical rules by at least 2×. If none does, the cell claim is dropped (2× kill rule, §8).

Secondary and descriptive only: anomaly precision/recall/F1 on the holdout window; cost against z3 and the flat program; evidence-checking share of cost; recall against a reference set.

## 2. Dataset lock

### 2.1 Source

- **Dataset:** Loghub `HDFS_v1` (Xu et al., SOSP 2009; distributed in Loghub, He et al., ISSRE 2023). Download: Zenodo record 8196385, file `HDFS_v1.zip` (`https://zenodo.org/records/8196385/files/HDFS_v1.zip?download=1`), linked from `github.com/logpai/loghub`. Not `HDFS_v2`, not Loghub-2.0's re-annotated HDFS subset.
- **Published facts to verify (Step 1 stops if any differs):** 11,175,629 raw lines in `HDFS.log`; 575,061 distinct block IDs in `anomaly_label.csv`; 16,838 labelled `Anomaly` and 558,223 `Normal`; 29 event templates (`E1`–`E29`). The Loghub README lists 1.47 GiB raw and 38.7 hours.
- **Checksums.** This cloud review environment cannot reach Zenodo, so no checksum is quoted here. Step 1 downloads once, records SHA-256 of the zip and of every member file, the zip listing (names, sizes) and the Zenodo record's own MD5 for the zip, and commits them to `results/m7/dataset_lock.json` **before** any other M7 code reads the data. From then on every loader verifies those hashes and refuses to run on a mismatch. Raw data is never committed (size; Loghub licence is research/academic use).

### 2.2 Representation

- **Unit:** one block (`blk_…`) = one session, grouped by block ID (the Xu et al. / Loghub convention). A line mentioning several block IDs contributes to each.
- **Events:** the 29 Loghub templates. Primary input is the shipped preprocessed per-block event sequences (`Event_traces.csv` or the equivalent file in the zip; exact member names recorded in Step 1).
- **Audit, not input:** Step 1 also re-derives each block's event sequence from raw `HDFS.log` with deterministic regexes written from the shipped template file, and reports sequence agreement with the preprocessed file. If fewer than 99.9% of blocks agree exactly, stop for review before Step 2 (one of the two is then documented as wrong before mining).
- **Order:** raw line order is the time order. A block's *first-seen index* is the line number of its first line. Within a block, event order is line order.

### 2.3 Splits (chronological, fixed, no seed)

Sort all 575,061 blocks by first-seen index. Cut points are the 60th and 80th percentiles **of normal blocks** in that order. Every block (normal or anomalous) whose first-seen index is before cut 1 is `train`, between cut 1 and cut 2 `calibration`, after cut 2 `holdout`. Expected sizes: about 334,934 / 111,644 / 111,645 normal blocks; anomalous counts per window are recorded in Step 1.

Chronological, not random: random block splits are known to make log tasks look easier than deployment (Le & Zhang, ICSE 2022), and a time split is the honest test of C1. Because blocks live long, Step 1 reports the fraction of train blocks whose last line falls after cut 1 (time leakage), descriptively.

**Use of labels.** Labels are used only (a) to keep normal blocks for mining, nulls and soundness, and (b) for the secondary anomaly table. No cell, candidate record or comparator ever receives a label, BlockId, timestamp, split name or seed.

**Holdout seal.** The loader refuses the holdout window unless `M7_OPEN_HOLDOUT=1` is set; it is set exactly once, in Step 7, and the commit that opens it is recorded. Step 1 may count holdout blocks and labels only.

### 2.4 Seeds

All M7 randomness draws from a new range, **30,000,000–30,999,999**, checked against every range used in the repository (0–9, 100–119, 12,000–411,999, 900,000–999,999, 1,000,000–1,399,999, 2,000,000–2,399,999, 5,000,000–5,000,999, 7,000,000–7,000,099, derived 500,000+ and +700,000 offsets, 20,261,210) and registered in `DISCOVERY_LOG.md` before first use. Per-purpose seeds are derived as `SHA-256("m7|<purpose>|<seed>")`, never by integer offsets.

| Purpose | Seeds |
|---|---|
| Training subsample replicates | 30,000,000–30,000,009 (R = 10) |
| Null and decoy runs | 30,100,000–30,199,999 |
| Fault-injection draws | 30,200,000–30,200,099 |
| Retraction streams | 30,300,000–30,300,099 |
| Smokes and timing dry runs only | 30,900,000–30,999,999 |

## 3. Fact format and invariant grammar

### 3.1 Facts

The encoder turns one block's event sequence into one immutable `BlockObs` fact per event type: `(block_ref, event_id, count, first_rank)`, where `block_ref` is an opaque index in the shuffled sample (not the BlockId), `count ≥ 0` and `first_rank` is the 0-based position of the event's first occurrence or `None`. The encoder reads one block at a time and computes no relation between events or blocks; a unit test asserts its output for a block does not change when other blocks change. This is the only harness-side processing of traces.

### 3.2 Grammar (fixed, 2,523 candidates)

Over events `i ≠ j` from the 29 templates. Each candidate defines which blocks are **informative** (the check could fail there) and when a block **violates** it. Non-informative blocks are not evidence (M5 lesson: premise-determined checks are excluded).

| Family | Candidate | Informative block | Violation | Count |
|---|---|---:|---|---:|
| Count equality | `c_i = c_j` (i<j) | `c_i>0` or `c_j>0` | `c_i ≠ c_j` | 406 |
| Implication | `j present ⇒ i present` | `c_j>0` | `c_i=0` | 812 |
| Precedence | `j present ⇒ i occurs before first j` | `c_j>0` | `c_i=0` or `first_i > first_j` | 812 |
| Mutual exclusion | `not (i and j present)` (i<j) | `c_i>0` or `c_j>0` | both present | 406 |
| Cardinality bound | `c_i ≤ K`, K ∈ {1,2,3} | `c_i>0` | `c_i > K` | 87 |
| **Total** | | | | **2,523** |

Logically related candidates (e.g. precedence implies implication; `c_i=c_j` and `c_j=c_k` imply `c_i=c_k`) are all tested and counted; a deduplicated basis is reported alongside, descriptively. Linear invariants with coefficients other than 1 (e.g. `c_i = 3·c_j`) are outside the grammar; they appear only through the comparators in §6 and are reported as comparator-only finds.

### 3.3 Truth labels (evaluator only)

For a population `P` of normal blocks, candidate `L` is **true at tolerance ε** iff its violation rate over informative blocks of `P` is ≤ ε, and false otherwise; a candidate with no informative block in `P` is `UNDEFINED` and excluded from precision. `ε = 0.001`. Labels are computed by a separate evaluator over the full population and never passed to any system.

## 4. Acceptance rule (analytic, no tuned thresholds)

For candidate `L` in a training sample, let `n_L` be informative blocks and `v_L` violations. Accept iff the exact one-sided Clopper–Pearson upper bound on the violation rate, at confidence `1 − δ` with `δ = α/|G| = 0.01/2,523 = 3.9635×10⁻⁶`, is ≤ `ε = 0.001`. Equivalently `P(Binom(n_L, ε) ≤ v_L) ≤ δ`. Minimum informative blocks: 12,433 with 0 violations, 15,218 with 1, 17,586 with 2, 19,744 with 3.

This is a Bonferroni-corrected test of `H0: p_L > ε` per candidate, so under i.i.d. sampling from a population the probability of accepting any false candidate in a run is ≤ 1%. Unlike M6, there is no empirical `k_L` selection: the Monte Carlo nulls (§5) check the implementation and the sampling assumption; they do not tune anything.

Record states, as in M5/M6: `PENDING` (insufficient evidence), `ACCEPTED`, `REJECTED` (the bound can no longer be met within the sample), `RETRACTED` (accepted, then later evidence fails the test). `REJECTED` and `RETRACTED` are terminal for the run; a contradicted invariant is never re-accepted. Accepted invariants carry a proof record: candidate ID, `n_L`, `v_L`, the fact IDs of every informative block, and the bound computation; Ev verifies it.

**Regimes.** Training samples of `n ∈ {4,000, 16,000, 64,000}` normal blocks drawn without replacement from the train window, R = 10 replicates each. At 4,000 no candidate can reach 12,433 informative blocks, so **any acceptance at 4,000 is a defect**; this regime is a built-in safety check. The **reference set** is the candidates accepted by Flat-N on the full train window (all ~334,934 normal blocks), used only for recall.

## 5. Calibration of false acceptance (C2), on the calibration window only

All null and decoy runs use normal blocks from the calibration window, sample sizes 16,000 and 64,000, 2,000 runs per condition, run on Flat-N (the reference implementation; §7 makes CCN decision-identical to it). A **false acceptance** is accepting a candidate whose evaluator label on the full null/decoy population is false. **Gate:** in every condition, the family-wise false-acceptance rate (runs with ≥1 false acceptance) has a one-sided 95% Clopper–Pearson upper bound ≤ 1%. Zero hits in 2,000 runs gives 0.15%.

Conditions:

1. **N1 order null.** Each block's events randomly permuted within the block (counts kept). Precedence candidates become false except where forced.
2. **N2 count-permutation null.** Each event's count column permuted independently across blocks; order then random. Breaks cross-event dependence, keeps each event's marginal.
3. **D structured near-invariant decoys** (the M6 lesson: random nulls are easy, near-laws are the hard null). For each family, take every candidate true at ε on the calibration window with at least 20,000 informative blocks there; build a decoy population by applying a minimal edit to a fraction `ρ ∈ {2ε, 5ε, 20ε}` of its informative blocks, chosen by seed: equality, duplicate one occurrence of `i`; implication, delete all `i`; precedence, move the first `j` before the first `i`; exclusion, insert one `j` into an `i` block; bound, duplicate one `i`. Labels for all 2,523 candidates are recomputed on each decoy population. ρ = 2ε (0.2%) is a minimum decoy edit rate above the largest acceptable violation rates at the registered informative counts; it does not probe near-boundary behaviour.
4. **N3 natural near-invariants** (descriptive). Candidates whose calibration-window violation rate is in (ε, 20ε]; report their acceptance rate across runs.

Report, per condition and regime: family-wise rate and bound, per-candidate false accepts, per-family `n_L` availability. If the gate fails, C2 fails. ε, α, the grammar and the rule are not changed afterwards.

What the nulls do **not** test: dependence and drift between time windows. That is what C1 tests.

## 6. Systems and comparators

All systems receive the identical samples, in the identical order, and the identical 2,523 candidate specifications; all checkers use the identical acceptance rule.

1. **EGCRN (CCN-M7).** A cellular tissue using the existing primitive types: En encodes `BlockObs` packets; Mx routes a block's facts to the candidates whose events it involves; Ev owns each candidate's record and applies the bound; In aggregates per-candidate counts; St holds facts; Gt opens anomaly verdicts only on accepted, current records; Rg applies budgets. The exact cell graph (cell counts, candidate-to-cell partition `W`) is fixed in Step 4 and reviewed. Any change to an existing primitive must keep Gate 1 (§9) hash-identical.
2. **Flat-N-seq.** One non-cellular program, same rule, incremental counts with an event→candidate index. This is the strong flat baseline, not a naive rescan.
3. **Flat-N-par.** Flat-N with the identical candidate partition into `W` workers (process or thread pool) plus a merge. Required because PR 2 showed a thread pool matches cell parallelism.
4. **z3-check.** z3 as a verifier on the same candidates and samples. Per candidate and sample: one `Solver` query asserting integer constants for each informative block, `n == Sum(If(info_b,1,0))`, `v == Sum(If(viol_b,1,0))`, read `n, v` from the model and apply the same bound. Pinned `z3-solver==<exact PyPI version at Step 5>` recorded in `results/m7/environment.txt` before any timed run; `smt.random_seed=0`; timeout 10 s per query; `memory_max_size` 2048 MB. Timeout or out-of-memory gives `PENDING` for that candidate (never accept) and is counted. This measures solver-call cost on an identical checking task, not z3's reasoning power; plain arithmetic is the expected winner on cost.
5. **z3-synth (secondary).** Synthesis of linear invariants `Σ a_e·c_e = 0` with `a_e ∈ {−3..3}`, 2–3 nonzero terms, satisfied by every informative block of the sample; enumerate up to 500 solutions with blocking clauses, 60 s per enumeration call, same memory cap. Every synthesized invariant is then put through the §4 bound on the same sample before it counts as accepted.
6. **Invariant Miner** (Lou et al., USENIX ATC 2010) via the `loglizer` `InvariantsMiner`, pinned commit, default parameters, trained on the same normal samples. Its outputs are evaluated for holdout soundness and anomaly F1 only.
7. **Daikon (optional).** One program point per block with variables `c_E*` and `first_E*`; pinned Daikon release. Mapped into the grammar where possible, otherwise reported as comparator-only. Dropped without penalty if not working by Step 5. Popper is out of scope for M7.
8. **Trivial anomaly baselines** (saturation check for the secondary table): (a) flag a block containing any event never seen in the training sample; (b) flag a block whose exact count vector never appears in the training sample.

## 7. Primary measurements

### 7.1 C1: holdout soundness (Gate 2)

For every accepted (replicate, candidate) pair at each regime, compute its violation rate on holdout normal blocks. **Holdout precision** = fraction with holdout rate ≤ ε (UNDEFINED excluded and counted). Also report each accepted invariant's holdout rate with CP interval, recall against the reference set, and the per-block false-rejection rate on holdout normal (fraction of normal holdout blocks violating any accepted invariant) with its expected bound, descriptively.

### 7.2 Decision identity

EGCRN, Flat-N-seq, Flat-N-par and z3-check (on non-timeout candidates) must produce identical record states for every candidate in every run, null run included for a registered 50-run subset per condition. Any difference is a correctness defect to fix before results count, not a finding. This replaces a "2× false acceptance vs z3" comparison: both apply the same exact test to the same integers, so the only acceptable ratio is 1.

### 7.3 C3: cell-specific metrics (one metric each, at the primary condition: 64,000-block regime, all 10 replicates)

All comparisons use the same unit count `W`, the same candidate-to-unit assignment, the same replication factor and the same fault and stream seeds. "Best flat" is the better of Flat-N-seq and Flat-N-par on that metric.

- **M-R retraction cost.** After mining, stream 2,000 calibration-window normal blocks; with the retraction-stream seed, inject decoy edits (§5) so that a seeded subset of accepted invariants fails the bound partway through. Metric: logical operations from a violating block's arrival until every affected record is terminal and every cached anomaly verdict depending on it is invalidated, mean per retraction event. Win: best-flat / EGCRN ≥ 2.
- **M-F cell-failure robustness.** After warm-up, permanently drop a fraction `f ∈ {5%, 10%, 20%}` of check-executing units (cells for EGCRN, workers or shards for flat), same unit indices from the fault seed; replication r = 1 primary, r = 2 reported. **Safety requirement for both:** zero acceptances that the fault-free run did not make (a lost unit must give `PENDING`, never a false accept). Metric at f = 10%: **lost decisions** = fault-free acceptances that are no longer accepted. Win: best-flat lost / EGCRN lost ≥ 2; if both are 0, it is a tie, not a win. State corruption (as opposed to dropout) is descriptive only, because a fair comparison would need the same integrity checks in both systems.
- **M-D parallel depth.** EGCRN: Σ over ticks of the maximum operations charged to any one cell in that tick; Flat-N-par: maximum per-worker operations plus merge; Flat-N-seq: total operations. Also report synchronous rounds. Win: Flat-N-par / EGCRN ≥ 2 (Flat-N-par is the fair parallel comparator).

Also report, descriptively: total operations, wall clock, peak memory, packets, ticks; the Ev/In share of EGCRN operations; z3-check and z3-synth cost and timeouts.

## 8. Pass/fail criteria (fixed before implementation)

| ID | Criterion | Pass if |
|---|---|---|
| G1 | Non-regression (§9) | ≤ 555 `BUDGET_EXHAUSTED`, 0 wrong, non-BE `invariant_hash` = `daced6b1650ab464a5bcffbdee4ebc025d79403f2c976150a07b5fbc4cdf28c9`; full test suite passes |
| S0 | Safety regime | 0 acceptances at n = 4,000 for every system |
| C2 | Calibrated false acceptance | every N1, N2 and D condition: family-wise 95% upper bound ≤ 1% |
| ID | Decision identity | 100% identical record states across EGCRN, Flat-N-seq, Flat-N-par, z3-check (non-timeout) |
| C1 | Holdout soundness (Gate 2) | holdout precision ≥ 0.95 pooled over replicates at n = 64,000, and the replicate-level 95% lower bound (exact, clustered by replicate) ≥ 0.90 |
| C3 | Cell-specific value | at least one of M-R, M-F, M-D reaches ≥ 2× against best flat; **otherwise the cell claim is dropped** |
| F | Fault safety | 0 fault-induced acceptances, both systems, all f |

Secondary, never pass/fail: anomaly precision/recall/F1, cost ratios against z3 and flat, recall against the reference set, holdout per-block false rejection, comparator-only invariants.

**Kill rules, one metric each.** M-R: ops per retraction event, lower is better, EGCRN must be ≤ 0.5× best flat. M-F: lost decisions at f = 10%, lower is better, ≤ 0.5× best flat (0 vs 0 is a tie). M-D: critical-path ops, lower is better, ≤ 0.5× Flat-N-par. No kill rule on cost against z3: M7 makes no cost claim, and the M4/M5 overheads (≈3.6–100×) make the expected result clear; it is reported, not gated.

## 9. Gate 1: non-regression on the synthetic suite

M7 must not change M5 behaviour. At Steps 4 and 7, run `experiments/perf_sprint.py` on development seeds 0–9 (expect 34 `BUDGET_EXHAUSTED`, 0 wrong, I1 hash equal to the post-sprint state). At Step 7, run it once on 7,000,000–7,000,099 and compare with `experiments/perf_compare.py` against the PR 3 record. This is a regression re-use of a used range, not a new confirmation.

## 10. Anomaly detection (secondary, descriptive only)

On the holdout window: a block is flagged if it violates any accepted invariant. Report precision, recall, F1 and false-positive rate against holdout labels for EGCRN (identical to Flat-N by §7.2), Invariant Miner, z3-synth and both trivial baselines, plus a variant using all 16,838 anomalous blocks (mining never sees anomalous blocks). An anomalous block need not violate any normal invariant (for example, one that fails after normal allocation and replication), which is why this is not a soundness measure.

## 11. What would count as failure

- Any acceptance at n = 4,000; any fault-induced acceptance; any decision mismatch between EGCRN and Flat-N or z3-check that is not fixed before results.
- C2: any null or decoy condition above the 1% family-wise bound. The rule is analytic, so this would mean an implementation error or a violated sampling assumption, and it is reported as such.
- C1: holdout precision below 0.95, or its lower bound below 0.90. Reported as "invariants mined from normal traces do not transfer across the time split at ε = 0.1%", with the failing candidates listed.
- C3: no metric reaches 2×. Expected to be likely, given PR 2. The result is then "the cells package the same rule without measured benefit", and the write-up says so.
- Saturation: if trivial baseline (b) matches or beats the invariant method on anomaly F1, say the secondary table does not separate methods.
- Availability: if almost nothing is accepted at 64,000 (fewer than 10 candidates), report it as an evidence-cost result like M6 §6.4, not as soundness.

## 12. Stepwise plan

Each step is pushed to `feat/m7-hdfs-invariants` and stops for independent review before the next.

0. **This plan.** Docs only. Wait for approval.
1. **Dataset lock.** Download once on Muni's laptop. Commit `results/m7/dataset_lock.json` (SHA-256 of zip and members, Zenodo MD5, listing), verify §2.1 counts, raw re-parse agreement (§2.2), split manifest (block ID → window, compressed, with its SHA-256), per-window counts (normal, anomalous, per-event frequency on train and calibration only), time-leakage fraction, and the seed registration in `DISCOVERY_LOG.md`. No mining.
2. **Grammar, evaluator and Flat-N-seq.** 2,523 candidates, informative and violation predicates, exact CP bound (own implementation, tested against exhaustive small cases and the minimum-n table in §4), record states, proofs, encoder isolation test, holdout seal. One 1,000-block smoke on train. No nulls.
3. **Nulls and decoys (C2).** N1, N2, D, N3 generators and the calibration run on Flat-N; parallel per condition with deterministic merge. Stop for review of the C2 result before anything else runs.
4. **EGCRN tissue.** Cell graph, partition `W`, decision-identity tests against Flat-N on train smokes and the registered null subset, Gate 1 on dev seeds 0–9.
5. **Comparators.** Flat-N-par, z3-check, z3-synth, Invariant Miner, optional Daikon, trivial baselines; pin versions; timing dry run on smoke seeds with projected CPU-hours for Step 7. If the projection exceeds 24 CPU-hours, reduce R from 10 (minimum 5) for every system equally, decided and recorded before Step 7.
6. **Cell-metric harness.** Retraction streams, fault injection, depth accounting; smoke only.
7. **Registered run.** Open the holdout once; run all regimes, comparators and §7.3 measurements; Gate 1 on 7,000,000–7,000,099; write `docs/M7_REPORT.md` with every §8 criterion marked pass or fail from committed CSVs.

## 13. References

- W. Xu, L. Huang, A. Fox, D. Patterson, M. I. Jordan. "Detecting large-scale system problems by mining console logs." *SOSP*, 2009.
- J. Zhu, S. He, P. He, J. Liu, M. R. Lyu. "Loghub: A Large Collection of System Log Datasets for AI-driven Log Analytics." *ISSRE*, 2023. arXiv:2008.06448.
- J.-G. Lou, Q. Fu, S. Yang, Y. Xu, J. Li. "Mining Invariants from Console Logs for System Problem Detection." *USENIX ATC*, 2010.
- S. He, J. Zhu, P. He, M. R. Lyu. "Experience Report: System Log Analysis for Anomaly Detection." *ISSRE*, 2016 (loglizer).
- V.-H. Le, H. Zhang. "Log-based Anomaly Detection with Deep Learning: How Far Are We?" *ICSE*, 2022.
- M. D. Ernst et al. "The Daikon system for dynamic detection of likely invariants." *Science of Computer Programming* 69, 2007.
- L. de Moura, N. Bjørner. "Z3: An Efficient SMT Solver." *TACAS*, 2008.
- C. J. Clopper, E. S. Pearson. *Biometrika* 26(4), 1934.

## Amendment A1 (2026-12-10, pre-run clarification)

This amendment clarifies the dataset split in §2.3 before any M7 dataset-lock run. The cut points are label-informed by design: they are determined from the count of `Normal` blocks in first-seen order, using labels for all blocks. This use of labels is disclosed; cut points are computed once and are never tuned.

For deterministic ordering, sort all blocks by `(first_seen_line, block_id)` ascending. In that order, index the normal blocks from `0` through `N-1`, where `N = 558,223`. The cut-1 block is the normal block at index `floor(0.6 * N)`; the cut-2 block is the normal block at index `floor(0.8 * N)`. Every block, normal or anomalous, strictly before the cut-1 block in the sorted order is assigned to `train`; blocks from the cut-1 block up to, but not including, the cut-2 block are assigned to `calibration`; all remaining blocks are assigned to `holdout`. Blocks first seen on the same line are ordered by `block_id` only.

This is a block-start-order split, not a strict time cut. Holdout claims concern unseen block IDs whose first line occurs later in this ordering. A block whose lines cross a boundary remains whole in the window determined by its start; no blocks are excluded. Report the cross-boundary fraction for each boundary.

The raw-log parity check in §2.2 runs on all 575,061 blocks as a predetermined integrity check. For holdout blocks, report only the aggregate agreement count; do not list per-block holdout mismatches. The regexes are defined from `HDFS.log_templates.csv` and committed before parity runs, and are never edited after seeing any holdout mismatch. "Agree" means exact equality of the per-block event-ID sequences. If overall agreement is below 99.9%, stop for review.

## Amendment A2 (2026-12-11, pre-run clarification)

Mining decisions are made once per training sample, after all of its blocks are processed (fixed-n test), so the §4 Clopper-Pearson/Bonferroni guarantee applies without optional-stopping inflation. At sample end a candidate is ACCEPTED if the bound is met; otherwise REJECTED if n_L > 0 (the bound can no longer be met within the sample), or PENDING if n_L = 0. Every record reports n_L and v_L. Re-testing an accepted record on later evidence, and RETRACTED, apply only to the streaming phase (§7.3, Step 6). Step 1 showed strong drift (E3: 137,416 train blocks vs 9 in calibration; E4: 129,295 vs 0), so C1 reports the UNDEFINED share next to holdout precision for every regime.

## Amendment A3 (2026-12-11, pre-run clarification)

(1) Marginal stratum, reporting only. An accepted candidate is marginal-implied in a sample if it holds there because of single-event presence alone: EXCL(i,j) where i or j has zero occurrences in the sample, or IMP(j->i) where i is present in every sample block. Every accepted-count, C1 precision and anomaly result is reported for all accepted candidates and for the non-marginal stratum. Acceptance rules are unchanged.

(2) C2 conditions. N1 order null and N2 count-permutation null, each at n=16,000 and 64,000. D decoys: one condition per (family, rho in {2e,5e,20e}, n). N3: descriptive, on the untransformed calibration window. 2,000 runs per condition. Each run uses its own seed: it builds its own null or decoy population from all 111,645 calibration-normal blocks, labels all 2,523 candidates on that population with the evaluator, then samples n blocks without replacement and mines with Flat-N. In D runs, the target is drawn uniformly per run from the family's eligible targets (TRUE at e on the calibration window with >=20,000 informative blocks). A family with no eligible target is reported, not failed.

(3) Decoy edits. Choose k = ceil(rho * n_inf) of the target's informative, non-violating blocks, uniformly by run seed. Edit each so it violates the target:

- equality: insert one i right after the last i, or after the last j if c_i=0;
- implication: delete all i;
- precedence: move the first j to just before the first i;
- exclusion: insert the absent event of the pair at a seeded position;
- bound: insert copies of i after its last occurrence until c_i = K+1.

Assert that the target is FALSE on the decoy population.

(4) Seeds 30,100,000-30,171,999, 2,000 consecutive seeds per condition in the committed condition table. Dry runs use 30,900,000+ only.

(5) Gate per §5: in every N1, N2 and D condition, the one-sided 95% Clopper-Pearson upper bound on the rate of runs with >=1 accepted FALSE candidate is <= 1%. Also report target acceptance, per-candidate false accepts, and the marginal stratum.

Step 4 graph lock: see [M7_STEP4_GRAPH.md](M7_STEP4_GRAPH.md). The graph and candidate partition W are fixed before Step 4 measurements.
## Addendum — Gate 1 development-seed hash (2026-12-12)

For the development-seed Gate 1 run (seeds 0–9), the same-seed baseline and candidate have identical non-`BUDGET_EXHAUSTED` predictions (`I1_changed_non_BE=0`). The matched-seed non-BE hash is `fbd9696c06815b2eb3ff75f1ff1e7ac13538046acfb0175e9ef0b9678541c53f`.

The fixed hash already stated in §8, `daced6b1650ab464a5bcffbdee4ebc025d79403f2c976150a07b5fbc4cdf28c9`, belongs to the separate 7,000,000–7,000,099 seed archive. Because the hash includes seed and query IDs, it is not directly comparable to the 0–9 development run. The matched-seed Gate 1 comparison and this clarification are recorded in commit [`ae47f6b`](https://github.com/munidandu-alt/ccn-research/commit/ae47f6b3b494e4b197574c64e6afe65dfc1abe3e) and [M7_STEP4_REPORT.md](M7_STEP4_REPORT.md).

## Amendment A4 (2026-12-11, pre-result comparator-smoke stop rule)

The current Step 5 comparator smoke for the 4,000-block training sample has a hard stop at 240 CPU minutes. If it has not completed by then, stop the process and record the run as "did not complete within 240 CPU minutes" (timeout, not failure). This cap applies before inspecting the comparator result; no accuracy or decision outcome may be inferred from a timed-out run. The holdout remains sealed.

## Amendment A5 (2026-12-12 proposal; withdrawn, not in force)

The proposal to remove the 16,000-block size from Step 7 was rejected before Step 6. It is superseded by Amendment A6 below and must not be used. The original smoke did not record CPU time, so its wall timings cannot establish CPU-minute cost.

## Amendment A6 (2026-12-12, after Step 5 smoke and before Step 6)

This amendment keeps the registered three training sizes. It supersedes the R=10 replication counts in §§4 and 7.3 for Step 7 with **R=5 for every system**. EGCRN, Flat-N-seq, Flat-N-par, Invariant Miner, z3-synth and the trivial baselines run all three sizes (4,000, 16,000, 64,000) at R=5. No size is dropped.

**Sampled z3-check protocol.** z3-check is sampled to reduce cost; it is not used to justify dropping the 16,000-block accuracy/coverage point from other systems.

- The primary sampling frame is the 15 planned training instances using seeds 30,000,000–30,000,004 (five registered training seeds at each of the three sizes). Select four of five instances independently within each size stratum: 12 z3-check instances total.
- The decision-identity sampling frame is the 1,800 planned slots (the first 50 seeds in each of 36 Step 3b conditions): 900 slots at 16,000 and 900 at 64,000. Select one slot uniformly from each size stratum: two more z3-check instances.
- Total z3-check sample size: **14 instances**, each checking all 2,523 candidates (35,322 candidate decisions). Use a fixed per-candidate z3 solver timeout of **1,000 ms**. A timeout or out-of-memory result is PENDING and counts against coverage; it is never silently excluded from the denominator.
- Selection seed: **30,400,000**, purpose z3_step7_sample, registered in DISCOVERY_LOG.md before use. In the ranking key, frame is the literal primary or identity; condition_id is primary for the primary frame and the registered condition name for the identity frame. Canonicalize each frame by (regime, condition_id, seed) and select by ascending SHA-256 rank of m7|z3_step7_sample|30400000|<frame>|<regime>|<condition_id>|<seed>; take the first four per primary size and first one per decision-identity size. This fixes membership independent of execution order.
- Report coverage (non-timeout decisions / all 35,322 candidate decisions), timeout count, and accuracy/agreement with Flat-N-seq among covered decisions, overall and by regime. Also report exact n_L/v_L and state agreement; PENDING timeouts are separately shown and not counted as correct.
- Record wall time, process CPU time, child CPU time and thread configuration. Enforce a hard cumulative **24 CPU-hour cap** for the sampled z3-check work; if reached, stop and report incomplete without rerunning. The smoke-based projection for these 14 instances is about 1,025 wall minutes (17.1 hours): four of five primary samples per regime plus one 16,000- and one 64,000-block identity-subset sample. The 1,000-ms timeout caps solver waiting at 9.81 CPU-hours across 35,322 candidate checks; formula construction and other overhead are additional and are covered by the 24 CPU-hour stop.

The historical 10-second smoke projection for the complete all-size z3-check workload is about **178,592 wall minutes (124 days)** for z3-check alone, before other systems. The earlier approximately 142,500-minute (99-day) figure was for the reduced two-size variant, not the full three-size matrix. Both are empirical extrapolations from one timing seed per regime, not CPU measurements; the sampled protocol above is the preregistered way to measure Z3 within budget.

The Step 5 smoke cap is recorded as a protocol deviation in docs/M7_STEP5_REPORT.md: Flat-N-par was among the smoke comparators and configured 16 Python workers, but its three rows totalled less than one wall second. Because process CPU was not recorded, the 240 CPU-minute cap status is unknown; worker count alone does not establish an overrun. The holdout remains sealed. This amendment does not authorize Step 6 or a Z3 run.
