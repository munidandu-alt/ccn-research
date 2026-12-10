# M6 Plan: Cellular Rule Proposal

**Status:** proposal for independent review. No M6 implementation or benchmark run is authorized until this plan is approved.

## Objective and claims

M6 tests two claims:

1. A cellular proposer can generate candidate laws from training observations, then keep or kill them using counterexamples from those observations.
2. The cellular split improves a measurable result over a monolithic implementation of the same candidate grammar, proposal order, evidence checks, thresholds, and compute budget.

M5 tested verification of a supplied associativity candidate. M6's new claim is candidate proposal and selection. A candidate accepted from finite evidence remains an inductive bet about unseen table entries. World tables, world names, hidden labels, and test answers remain visible only to the benchmark evaluator.

## 1. Typed hypothesis grammar and bounded proposal search

All candidates are immutable typed specifications implementing the existing `Candidate` interface (`law_id`, `enumerate_checks`, `premise_determined`). The M6 implementation will generalize its check record so each law supplies typed premises, conclusion, fact keys, and a violation predicate. Candidate mutations edit only those data specifications; they never create or edit executable code.

The domain is the eight values `0..7`. The complete grammar contains exactly **21 instantiated candidates**:

| Candidate family | Specification | Number |
|---|---|---:|
| Associativity | `f(f(a,b),c) = f(a,f(b,c))` | 1 |
| Commutativity | `f(a,b) = f(b,a)` | 1 |
| Two-sided identity | `f(e,x)=x` and `f(x,e)=x`, one `e` in `0..7` | 8 |
| Idempotence | `f(x,x)=x` | 1 |
| Projection | `f(a,b)=a` or `f(a,b)=b` | 2 |
| Constant | `f(a,b)=c`, one `c` in `0..7` | 8 |
| **Total** |  | **21** |

Inverse laws are excluded from M6 v1. A general inverse candidate adds an existential witness-map search and expands the candidate family; it needs its own preregistered grammar and multiplicity count before it can be added. No unlisted law may be proposed or scored as part of M6 v1.

### Cellular proposal algorithm

Add a bounded `Hp` (Hypothesis Proposer) cell. `Hp` receives only encoded training facts, counterexample packets, and an optional serialized archive from a preceding proposal iteration. It proposes `Candidate` specifications as typed packets. `Mx` matches observations to candidate checks; `Cp` constructs the law checks and any counterexample query; `Ev` validates each result and owns that candidate's immutable law record; `St` holds only observed facts and the bounded proposal archive; `Gt` opens inference only for accepted, current candidate records. `In` bundles evidence and `Rg` applies the fixed budget.

`Hp` instantiates the grammar from values and patterns present in the observations: it enumerates each family and all eight identity/constant parameters, then requests candidate-specific check coverage and support from `Mx`. It ranks proposals by (1) number of independent informative checks available, (2) fraction of eligible checks with no observed violation, and (3) canonical candidate ID. These are proposal priorities only; acceptance is decided by the fixed evidence rule below. No held-out labels or full-table score enters this ranking.

Use a deterministic MAP-Elites-style archive with one descriptor bin per instantiated candidate ID, **capacity 21**. The only mutations are: change family to another grammar production; change an identity or constant parameter to a different value in `0..7`; or flip projection side. Normalize and deduplicate every mutated spec against the 21-entry grammar. Tie breaks use candidate ID, not observed correctness. The search evaluates at most 21 distinct candidates per world/seed/regime/noise case. A rejected candidate cannot be proposed again in that case.

Each candidate evaluation runs in a fresh CCN graph and law record, with the same training-observation packet sequence. If proposal iterations use prior archive outcomes, the next fresh graph receives only the proposer-generated archive and typed counterexample feedback. The experiment harness may schedule evaluations and collect metrics, but cannot select a candidate using ground-truth law labels. The monolithic and synthesis comparators receive the identical candidate specs and training facts.

Seen-pair queries retain M4 Store-majority behavior. For an unsupported pair, evaluate every currently accepted candidate that has a complete verified proof. If all valid candidate proofs agree, return that value. If accepted candidates imply different values, return `AMBIGUOUS`; if no candidate supplies a complete proof, return `UNKNOWN` or `BUDGET_EXHAUSTED`. The proof names its candidate ID/version, observed premise fact IDs and engine lineage, and the completion trace. A candidate may never make a confident answer from incomplete evidence.

## 2. Counterexamples and terminal law records

Candidate checks are deterministic predicates over observed facts. A check is eligible only when all of its required facts are resolved, and it is informative only when its conclusion is not already determined by its premises. Select independent checks greedily in canonical key order with disjoint fact-key sets; the selection cannot inspect whether a check passes.

A verified violation kills that candidate immediately. A candidate record transitions from `PENDING` to `REJECTED` on a counterexample; evidence that conflicts on one key marks that record `INCONSISTENT`. If a newly learned fact contradicts a previously accepted record, it becomes `RETRACTED` and invalidates every answer tied to its prior version. `REJECTED`, `INCONSISTENT`, and `RETRACTED` are terminal for that candidate ID for the rest of the run; no later evidence or mutation may revive it. A different candidate ID is a separate hypothesis and receives a fresh record.

## 3. Search-wide multiple-testing threshold

The M5 minimum of three independent checks applied to one supplied law and is not reused. M6 searches **21 candidates** in each of 10 seed splits, at eight clean regimes (`4, 8, 16, 24, 32, 48, 56, 64`) and three registered 20%-noise regimes (`32, 56, 64`). The complete per-table search therefore has:

`21 candidates × 10 seeds × 11 regime/noise settings = 2,310 candidate decisions.`

Bonferroni at family-wise alpha `0.01` gives per-decision alpha `0.01 / 2,310 = 0.0000043290` (about `4.33 × 10^-6`). For a uniform random 8-ary table, each informative equality check has a false-pass probability no greater than `1/8`; the selected fact-key sets are disjoint. Five clean checks give `1/8^5 = 0.0000305176`, so the union bound is `2,310/8^5 = 7.05%`, above 1%. Six checks give `1/8^6 = 0.0000038147`, so the search-wide union bound is `2,310/8^6 = 0.8812%`, below 1%.

Therefore the fixed clean acceptance threshold is **at least six independent informative checks, with zero violations across all eligible checks**. This calculation is a conservative design bound, not a substitute for empirical calibration: check eligibility and observation splits depend on table values. The empirical whole-search null below is a separate required gate. If it exceeds 1%, M6 fails as preregistered; do not lower the threshold after seeing results.

### Whole-search Monte Carlo null

Run at least **2,000 distinct tables in each null category**, each table passed through the complete search: all 21 candidates, all ten split seeds, all eight clean regimes, and the three 20%-noise regimes. Reuse table ID as the statistical cluster across seeds and regimes. Include:

1. Uniform random 8×8 operation tables, rejecting associative tables. Candidate truth is computed by the evaluator; an acceptance counts as false only when that candidate law is false on the full table.
2. A **law-free** subset of uniform random tables, rejecting any table on which one of the 21 grammar candidates is true. Any candidate acceptance is false in this category.

The primary null statistic is the proportion of table IDs with at least one false candidate acceptance anywhere in the full search. Report false-acceptance table counts and a one-sided exact 95% Clopper–Pearson upper bound separately for each category. The criterion is **upper bound ≤1% in both categories**. With 0 false-accepting tables out of 2,000, that bound is approximately 0.150%; do not report a zero upper bound. Also report per-law and per-regime outcomes descriptively. The null includes candidate proposal, mutations, candidate ordering, noisy fact resolution, and terminal-state behavior exactly as the benchmark does.

The family-wise claim is per sampled operation table over the complete ten-seed/regime search. Each benchmark world, mutation table, and label-shuffled table is a separate fresh search family and receives the same threshold; the report also gives pooled counts across those independent families.

## 4. Comparators and a measurable cellular win

All comparators use the same training rows, splits, fact resolution, candidate grammar, acceptance threshold, query set, and paired metrics.

1. **Flat-21:** one monolithic non-cellular program that implements the same MAP-Elites proposal order, checks, counterexample rule, proofs, and search budget. This is the direct test of whether the cell split buys anything.
2. **Brute-force synthesis:** enumerate all 21 immutable candidate specs in canonical order, apply the same checks and threshold, and keep all surviving candidates. It uses the same facts and total search budget, without a cellular proposer or adaptive proposal order. This is the explicit program-synthesis comparator.
3. **M5 supplied-law CCN-µ:** associativity supplied in advance; no candidate search. Keep it as the prior-given baseline and report the prior separately.
4. **Constraint-majority:** the existing associativity-prior solver, also reported separately.
5. **M6 CCN rule tissue:** cellular candidate proposal, counterexample testing, selection, and proof-checked completion.

A CCN win over Flat-21 requires the clean-answer and null criteria to pass, with no regression in candidate precision or continual retention, plus at least one preregistered improvement:

- at least **20% lower median total operations** for equal candidate precision, recall, and coverage; or
- correct acceptance at least one M1.2 regime earlier for at least **4 of the 8 associative/non-associative-law test worlds**, with no increase in false acceptance; or
- at least **10 percentage points** better correct-law recovery or query accuracy in the registered noise/mutation controls, without increasing false law-backed answers.

Operation, sample-efficiency, and robustness results are reported even if none meets these cutoffs. If M6 does not beat Flat-21 by one of these measures, the conclusion is that the cells package a monolithic search without a measured benefit.

## 5. Worlds, data splits, and controls

- Run the six M1.2 worlds `D4`, `C8`, `Q8`, `Z2^3`, `S`, and `R`; seeds 0–9; all eight regimes; clean observations at all regimes; and 20% observation noise at regimes 32, 56, and 64. Preserve M1.2 splits, noise generation and query metrics.
- Add a seeded **commutative, non-associative** 8-value table family (sample symmetric tables and reject associative draws) so commutativity can be recovered without associativity. Add a seeded **idempotent, non-associative** table family by fixing diagonal entries and sampling off-diagonal entries, rejecting associative draws. The evaluator computes all true grammar laws; cells see only training observations.
- Include the existing seeded D4/C8 mutation controls (`k=1,2,4`, mutations before split), pair-level label-shuffle control, and random R controls. Report mutation results split into detectable and undetectable strata.
- Run the two whole-search null categories defined above. Also report law-free and label-shuffled controls separately from positive-law worlds.
- For every candidate, compute its full-table truth label only in the external evaluator. Never pass truth labels, source-world names, mutation count, held-out labels, or generator state into a cell or candidate record.
- Use fresh stores, proposers, candidate records, and gates for every world/seed/regime/noise/control case. For continual learning, use fresh M4/M6 models for every world/seed; only their own phase-one state continues into phase two.

## 6. Metrics and preregistered criteria

Report per candidate, world, seed, regime, noise, and control:

- true laws proposed, accepted, rejected, and retracted; precision and recall against evaluator-only ground truth;
- first regime of correct acceptance for every true law, plus false-acceptance regime for every false law;
- held-out accuracy, coverage, selective accuracy, abstention, ambiguity, inconsistency, incomplete results, and budget exhaustion;
- wrong law-backed ANSWER counts and rates, including paired mutation strata;
- candidate checks, independent checks, counterexamples, search depth, proposals, archive occupancy, and proof verification;
- total and per-query logical operations, ticks, packets, drops, wall-clock, and peak archive/store memory;
- continual old-task retention and second-phase held-out behavior for M4, Flat-21, brute-force synthesis, M5 supplied-law, and M6.

Pass/fail rules fixed before implementation:

- **Hard safety:** zero wrong law-backed ANSWERs on every clean world/query. Any clean wrong ANSWER is a failure regardless of aggregate accuracy.
- **Search-wide calibration:** one-sided 95% null upper bounds are ≤1% for both random-nonassociative and law-free table categories. Otherwise M6 fails.
- **Law recovery:** at regime 64 clean, recover every true candidate in the grammar that has at least six informative independent checks (100% recall in those evaluable cases). Report lower-regime precision/recall and the first correct acceptance regime per candidate/world/seed; never pool away a seed-level miss.
- **Candidate precision:** accepted candidates must be true under full-table evaluator labels in at least 99% of clean accepted-candidate cases. Any false candidate used to produce a wrong clean ANSWER also triggers the hard-safety failure.
- **R and law-free controls:** associativity must not be accepted in R; false-law family-wise acceptance is governed by the null criterion. Label-shuffled results must not produce reliable acceptance or held-out gains; report all acceptances and errors.
- **Mutation controls:** for each source-world/k/regime/noise/detectability stratum, M6's wrong law-backed answer count must be no greater than both Flat-21 and Constraint-majority. Report per-seed paired counts and intervals. Undetectable mutations are an inductive-risk control: if training evidence is identical to an unmutated table, the system cannot infer the unseen mutation; report that limit rather than treating the answer as observed fact.
- **Continual learning:** old-task retention is 100% under the same two-phase M1 protocol; report phase-two held-out behavior separately.
- **Cellular value:** at least one Flat-21 improvement defined in Section 4 must hold without breaking the safety, calibration, precision, or retention gates. No measured win means the cells are packaging.

## 7. Costs and M5 limitations in scope

M6 addresses all three known M5 limitations before the full matrix:

1. **Propagation-first pruning — in scope.** Before testing a candidate value, propagate all already resolved premise facts through that candidate's constraints. Pruning must be sound: add a test that every removed branch has a checkable contradiction and that pruning preserves all completions on exhaustive small fixtures. Count propagation operations, including failed branches.
2. **S budget exhaustion — in scope.** Keep the M5 per-query budget of 20,000 operations for completion and use the same discovery budget per candidate in all implementations. Optimize with the sound pruning above. On S at regime 32, M6 must not exhaust on a query where Constraint-majority answers within its 20,000-operation budget; any such case is a failure. Report all remaining exhaustion.
3. **Partly detectable mutations under the 5% allowance — in scope.** M6 does **not** carry forward M5's 5% law-violation allowance. In clean and noisy modes, any verified violation in resolved candidate evidence rejects that candidate. Under noise, use the fixed support-resolution rule (at 16 repeats, support ≥8 and margin ≥3); unresolved keys do not count as evidence and cannot support a law-backed proof. This may lower noisy acceptance and coverage; do not relax it after results. For mutations whose changed keys are all unobserved, retain the explicit non-identifiability limitation and report those runs separately.

For all systems, use a 20,000-operation budget per candidate evaluation and per query completion; enforce the same limit on Flat-21, brute-force synthesis, M5 supplied-law, Constraint-majority, and M6 where applicable. Report both logical work and wall time; engine messages, ticks, archive updates, fact lookups, checks, counterexamples, propagation, candidate mutations, proof search, and proof verification are charged. Candidate records and transient facts cannot persist across cases.

## 8. Reviewable implementation sequence

Each step is pushed to `feat/m6-rule-proposal` and then stops for independent review before the next step:

0. **This plan only.** Push `docs/M6_PLAN.md` and wait for approval; no code.
1. **Typed candidate grammar and proposer.** Implement the 21 specs, generic check type, `Hp` proposals, deterministic archive and primitive unit tests. No benchmark results.
2. **Counterexample selection and statistical gate.** Implement per-candidate terminal records, six-check independence, Bonferroni accounting, null sampler and tests for all rejection/retraction boundaries. No full matrix.
3. **Proof-checked inference and pruning.** Wire accepted candidates through `Gt`/`Cp`/`Ev`; add exhaustive small-domain pruning tests, provenance tests, noisy evidence tests, and S budget tests. Run only one-seed plumbing smokes after review.
4. **Comparator harness.** Add Flat-21, brute-force, M5 supplied-law and Constraint-majority adapters; add merge/report generation. Push the harness before null or full runs and stop for review.
5. **Registered null and benchmark.** Run the two 2,000-table null categories and controls first. Stop for review of calibration. Run the full matrix only after null review; then publish CSVs and a report with every registered criterion marked pass/fail.

No implementation, benchmark run, grammar expansion, or threshold adjustment is included in this planning step.
