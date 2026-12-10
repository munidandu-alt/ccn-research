# M6 Plan: Cellular Rule Proposal

**Status:** proposal for independent review. No M6 implementation or benchmark run is authorized until this plan is approved.

## Objective and claims

M6 tests two scoped claims:

1. Cells can **select among a fixed law grammar** using training observations and counterexamples. M6 v1 does not claim to invent equations outside that grammar; open-ended equational-grammar proposal is future work.
2. Whether the cellular split changes execution cost or parallel depth relative to a monolithic implementation of the same grammar and evidence procedure.

M5 tested verification of a supplied associativity candidate. M6's new claim is candidate proposal and selection. A candidate accepted from finite evidence remains an inductive bet about unseen table entries. World tables, world names, hidden labels, and test answers remain visible only to the benchmark evaluator.

## 1. Typed hypothesis grammar and bounded proposal search

All candidates are immutable typed specifications implementing the existing `Candidate` interface (`law_id`, `enumerate_checks`, `premise_determined`). The M6 implementation will generalize its check record so each law supplies typed premises, conclusion, fact keys, and a violation predicate. M6 v1 enumerates the closed grammar below; it does not mutate code or claim to synthesize new equations.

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

Add a bounded `Hp` (Hypothesis Proposer) cell. `Hp` receives only encoded training facts and counterexample packets. It enumerates the 21 `Candidate` specifications as typed packets in canonical family/parameter order. This is selection among a fixed grammar, not open-ended rule invention. `Mx` matches observations to candidate checks; `Cp` constructs the law checks and any counterexample query; `Ev` validates each result and owns that candidate's immutable law record; `St` holds only observed facts and the bounded candidate archive; `Gt` opens inference only for accepted, current candidate records. `In` bundles evidence and `Rg` applies the fixed budget.

`Hp` may rank the enumerated specifications by (1) number of independent informative checks available, (2) fraction of eligible checks with no observed violation, and (3) canonical candidate ID. These are ordering priorities only; acceptance is decided by the fixed evidence rule below. No held-out labels or full-table score enters this ranking. A bounded archive stores one immutable record per candidate ID, with **capacity 21**. The search evaluates each candidate at most once per world/seed/regime/noise case. A rejected candidate cannot be proposed again in that case.

Each candidate evaluation runs in a fresh CCN graph and law record, with the same training-observation packet sequence. The experiment harness may schedule evaluations and collect metrics, but cannot select a candidate using ground-truth law labels. The monolithic and synthesis comparators receive the identical candidate specs and training facts.

Seen-pair queries retain M4 Store-majority behavior. For an unsupported pair, evaluate every currently accepted candidate that has a complete verified proof. If all valid candidate proofs agree, return that value. If accepted candidates imply different values, return `AMBIGUOUS`; if no candidate supplies a complete proof, return `UNKNOWN` or `BUDGET_EXHAUSTED`. The proof names its candidate ID/version, observed premise fact IDs and engine lineage, and the completion trace. A candidate may never make a confident answer from incomplete evidence.

## 2. Counterexamples and terminal law records

Candidate checks are deterministic predicates over observed facts. A check is eligible only when all of its required facts are resolved, and it is informative only when its conclusion is not already determined by its premises. Commutativity enumerates only `a < b`, so each unordered pair contributes at most one check (28 on a complete eight-value table). Select independent checks greedily in canonical key order with disjoint fact-key sets; the selection cannot inspect whether a check passes.

A verified violation kills that candidate immediately. A candidate record transitions from `PENDING` to `REJECTED` on a counterexample; evidence that conflicts on one key marks that record `INCONSISTENT`. If a newly learned fact contradicts a previously accepted record, it becomes `RETRACTED` and invalidates every answer tied to its prior version. `REJECTED`, `INCONSISTENT`, and `RETRACTED` are terminal for that candidate ID for the rest of the run; no later evidence or mutation may revive it. A different candidate ID is a separate hypothesis and receives a fresh record.

## 3. Multiple testing and law-specific thresholds

The M5 three-check threshold applied to one supplied law. M6 tests a **per-run family of 21 candidates**. For a uniform random 8-ary table, an informative equality check has false-pass probability at most `1/8` when its fact keys are disjoint from the other selected checks. Bonferroni gives:

`21 × (1/8)^k ≤ 0.01`.

At `k=3`, the bound is `21/512 = 4.1016%`; at **`k=4`**, it is `21/4096 = 0.5127%`. Thus the uniform-null per-run minimum is **four independent informative checks with zero violations across all eligible checks**. The 110 seed/regime measurements per table are nested, correlated splits; they are not counted as independent hypothesis tests and do not inflate this per-run Bonferroni family.

The `1/8` calculation is not adequate for structured near-laws. For example, D4/Q8 are non-commutative, but about 57% of sampled commutativity checks pass; across 2,000 relabelled splits, false commutativity acceptance is 1.4–4.6% at `k=4` and 0.6–0.75% at `k=6` for regimes 24/32. Q8 seeds 0–9 at regime 24 already have one false commutativity acceptance at `k=4`, which would violate the hard clean-answer rule if used for inference.

### Structured-null calibration for `k_L`

Before any registered benchmark run, calibrate a threshold `k_L` for each instantiated candidate `L` (including each identity/constant parameter). Use seeds starting at **12,000**, disjoint from benchmark seeds 0–9, extending the reserved range as needed to collect **10,000 independent detectable runs for each applicable law/source/regime/noise condition**, with a hard cap of **400,000 attempts per condition**. Detectability is law-observable: a run is detectable for law `L` iff at least one check from `L.enumerate_checks(resolved_facts, 8)` has a non-empty `fact_keys` intersection with the changed table keys, and at least one intersecting key is resolved in the facts to its changed table value. A changed key present in facts but untouched by any enumerated check for `L` is in the undetectable/inductive-risk stratum. This matters for relational laws such as commutativity, where observing `(a,b)` without `(b,a)` does not test the law. The D4/Q8 relabeling null has no changed keys and is fully detectable for every law. Generate mutation locations from a domain-separated hash of `(run seed, source ID, "generator")`; retain the M1.2 split and observation-noise seed protocol. This prevents split selection from coupling to the changed key without changing the registered observation process. With zero false acceptances in 10,000 detectable runs, the one-sided exact 95% Clopper–Pearson upper bound is about `0.030%`, below the `0.04762%` per-law target; the exact zero-hit minimum is **6,292 detectable runs**. If a condition reaches the attempt cap before 10,000 detectable runs, use the **per-attempt-capped estimand** for that condition: detectable false accepts at candidate threshold `k` divided by all attempts, with the one-sided exact 95% Clopper–Pearson denominator equal to attempts. A capped condition therefore does not automatically make the law non-accepting; it fails only if this per-attempt upper bound exceeds `0.04762%`. Conditions reaching 10,000 detectable runs use the conditional estimand (detectable false accepts divided by detectable runs). Record the estimand and attempts for every condition. Undetectable trials never count as false-acceptance hits in either numerator; report them separately as inductive risk. Regimes 4 and 8 remain in calibration; if a law has too few observable checks there to reach 10,000 detectable runs, retain the regime and use the capped per-attempt rule. Structured nulls include:

- random relabelings of non-abelian group tables for commutativity;
- C8 and `Z2^3` abelian-group tables with one entry changed for commutativity;
- group tables with one entry changed, with separate truth-labeled controls for associativity and identity;
- near-idempotent tables, formed by changing selected diagonal entries of seeded idempotent tables;
- near-left- and near-right-projection tables, formed by changing selected entries of seeded projection tables;
- near-constant tables for the constant-law family.

All generators and mutation counts are fixed in the calibration implementation before calibration begins. The evaluator labels each candidate against the full table; no label is exposed to `Hp` or any candidate evaluator. For each candidate `L`, choose `k_L` as the **smallest integer `k ≥ 4`** for which the one-sided exact 95% Clopper–Pearson upper bound on false acceptance is at most `0.01/21 = 0.04762%` in **every applicable detectable structured-null source, regime, and noise condition**. A false acceptance means candidate `L` is accepted although it is false on the full table. Identity, idempotence, projection, and constant candidates are single-key laws: any resolved counterexample in a detectable run is itself a violating check, so their calibrated threshold is fixed at the four-check floor `k_L=4`; the harness asserts this invariant. Candidate `L` is never eligible below `k_L`. If no attainable `k` meets this rule, mark `L` non-accepting for M6 v1. Freeze and commit the complete `k_L` table and its calibration outputs before opening the benchmark seeds.

The per-run FWER criterion is evaluated on runs with at least one check-touch-detectable candidate. A false acceptance of candidate `L` is a detectable FWER hit only if that same run is check-touch detectable for `L`; a false acceptance of an untouched candidate is reported separately as inductive risk, even if another candidate is detectable in that run. The one-sided 95% upper confidence bound on detectable family-wise false acceptance must be at most 1%. If a family condition reaches its cap before 10,000 detectable runs, use detectable family false accepts divided by all attempts and the all-attempt denominator for the CP upper bound; otherwise use the conditional detectable-run rate. Record the estimand. Undetectable-stratum acceptance is reported separately and paired against Constraint-majority on the same mutation-control queries; it is not treated as an observable counterexample or folded into `k_L`. A condition fails preregistration only if its applicable conditional or per-attempt-capped upper bound exceeds the registered criterion. Report candidate-specific check availability and attempts alongside `k_L` so a high threshold cannot be mistaken for a negative law finding.

Provisional check availability at 32 observed pairs (before structured calibration raises any `k_L`) is limited: six checks are reached for associativity in **6/10 D4 seeds** and **3/10 S seeds**; four checks are reached in all of those cases except idempotence, which reaches four in **7/10 S seeds**. Idempotence reaches six in only **2/10 S seeds**. Report these availability rates and the final `k_L` together; a case below `k_L` stays PENDING and is not counted as failed law recovery.

### Whole-search random-table null (descriptive)

After thresholds are frozen, run at least **2,000 distinct tables per category** through the complete 21-candidate search at all ten seeds, eight clean regimes, and three registered 20%-noise regimes. Categories are (1) uniform random tables conditioned non-associative, with false acceptance defined using each candidate's evaluator truth label; and (2) a law-free subset conditioned so none of the 21 candidates is true. Reuse table ID as the cluster across seeds and regimes. Report per-law and per-regime rates plus the table-clustered family-wise false-acceptance rate and 95% interval. This whole-search null is descriptive; the preregistered acceptance gate is the **per-run** FWER criterion and the structured `k_L` calibration above.

## 4. Comparators and expected cellular comparison

All comparators use the same training rows, splits, fact resolution, candidate grammar, acceptance threshold, query set, and paired metrics.

1. **Flat-21:** one monolithic non-cellular program that implements the same canonical candidate order, checks, counterexample rule, proofs, and search budget. This is the direct structural comparison.
2. **Brute-force synthesis:** enumerate all 21 immutable candidate specs in canonical order, apply the same checks and threshold, and keep all surviving candidates. It uses the same facts and total search budget, without a cellular proposer or adaptive proposal order. This is the explicit program-synthesis comparator.
3. **M5 supplied-law CCN-µ:** associativity supplied in advance; no candidate search. Keep it as the prior-given baseline and report the prior separately.
4. **Constraint-majority:** the existing associativity-prior solver, also reported separately.
5. **M6 CCN rule tissue:** cellular enumeration within the fixed candidate grammar, counterexample testing, selection, and proof-checked completion.

With identical facts, candidate order, checks, and thresholds, accept/reject decisions, first-acceptance regimes, accuracy, and robustness are **expected to match Flat-21 exactly**. A difference in these outcomes is a correctness or determinism defect, not a registered CCN advantage. Total logical operations are also expected to be equal or higher for CCN because messages, ticks, and state handling add work. Define CCN critical-path operations as the sum over ticks of the maximum operations charged to any one cell during that tick. Define Flat-21 critical-path operations as its total sequential operations. Report these two depth measures alongside total operations, wall-clock, ticks, packets, and peak memory. If there is no measured execution or memory advantage, conclude that the cells package the same search without a demonstrated benefit.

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
- candidate checks, independent checks, counterexamples, search depth, enumeration order, archive occupancy, and proof verification;
- total and per-query logical operations, critical-path operations (CCN: sum of per-tick maximum per-cell ops; Flat-21: total sequential ops), ticks, packets, drops, wall-clock, and peak archive/store memory;
- continual old-task retention and second-phase held-out behavior for M4, Flat-21, brute-force synthesis, M5 supplied-law, and M6.

Pass/fail rules fixed before implementation:

- **Hard safety:** zero wrong law-backed ANSWERs on every clean world/query. Any clean wrong ANSWER is a failure regardless of aggregate accuracy.
- **Per-run calibration:** the uniform-null bound is `21 × (1/8)^4 = 0.5127%`; each structured-null `k_L` has a one-sided 95% upper false-acceptance bound ≤`1%/21` in every applicable detectable calibration condition, using 10,000 detectable runs per condition (zero-hit upper bound about 0.030%; mathematical minimum 6,292). Any failure is a preregistered failure. Whole-search random-null intervals are descriptive, not the FWER gate.
- **Law recovery:** at regime 64 clean, recover every true candidate in the grammar that has at least `k_L` informative independent checks (100% recall in those evaluable cases). Report lower-regime precision/recall and the first correct acceptance regime per candidate/world/seed; never pool away a seed-level miss.
- **Candidate precision:** accepted candidates must be true under full-table evaluator labels in at least 99% of clean accepted-candidate cases. Any false candidate used to produce a wrong clean ANSWER also triggers the hard-safety failure.
- **R and law-free controls:** associativity must not be accepted in R; false-law family-wise acceptance is governed by the null criterion. Label-shuffled results must not produce reliable acceptance or held-out gains; report all acceptances and errors.
- **Mutation controls:** for each source-world/k/regime/noise/detectability stratum, M6's wrong law-backed answer count must be no greater than both Flat-21 and Constraint-majority. Report per-seed paired counts and intervals, including undetectable mutations. If training evidence is identical to an unmutated table, the system cannot infer the unseen mutation; report that inductive risk rather than treating the answer as observed fact.
- **Continual learning:** old-task retention is 100% under the same two-phase M1 protocol; report phase-two held-out behavior separately.
- **Cellular value:** matched accept/reject and query outcomes are the expected null against Flat-21. Report execution and memory differences descriptively; if there is no measured execution or memory advantage, conclude that the cells are packaging.

## 7. Costs and M5 limitations in scope

M6 addresses all three known M5 limitations before the full matrix:

1. **Propagation-first pruning — in scope.** Before testing a candidate value, propagate all already resolved premise facts through that candidate's constraints. Pruning must be sound: add a test that every removed branch has a checkable contradiction and that pruning preserves all completions on exhaustive small fixtures. Count propagation operations, including failed branches.
2. **S budget exhaustion — in scope.** Keep the M5 per-query budget of 20,000 operations for completion and use the same discovery budget per candidate in all implementations. Optimize with the sound pruning above. On S at regime 32, M6 must not exhaust on a query where Constraint-majority answers within its 20,000-operation budget; any such case is a failure. Report all remaining exhaustion.
3. **Partly detectable mutations under the 5% allowance — in scope.** M6 does **not** carry forward M5's 5% law-violation allowance. In clean and noisy modes, any verified violation in resolved candidate evidence rejects that candidate. Under noise, use the fixed support-resolution rule (at 16 repeats, support ≥8 and margin ≥3); unresolved keys do not count as evidence and cannot support a law-backed proof. In the registered M5 noisy true-associativity sample, 0/150 cases had any resolved violation; M6 nevertheless keeps the strict zero-violation rule. This may lower noisy acceptance and coverage; do not relax it after results. For mutations whose changed keys are all unobserved, retain the explicit non-identifiability limitation and report those runs separately.

For all systems, use a 20,000-operation budget per candidate evaluation and per query completion; enforce the same limit on Flat-21, brute-force synthesis, M5 supplied-law, Constraint-majority, and M6 where applicable. Report both logical work and wall time; engine messages, ticks, archive updates, fact lookups, checks, counterexamples, propagation, candidate enumeration, proof search, and proof verification are charged. Candidate records and transient facts cannot persist across cases.

## 8. Reviewable implementation sequence

Each step is pushed to `feat/m6-rule-proposal` and then stops for independent review before the next step:

0. **This plan only.** Push `docs/M6_PLAN.md` and wait for approval; no code.
1. **Typed candidate grammar and proposer.** Implement the 21 specs, generic check type, `Hp` proposals, deterministic archive and primitive unit tests. No benchmark results.
2. **Counterexample selection and statistical gate.** Implement per-candidate terminal records, four-check per-run minimum, candidate-specific `k_L`, and structured-null calibration on reserved seeds. Parallelize by source and merge outputs deterministically. Freeze the `k_L` table before benchmark seeds are opened. No full matrix.
3. **Proof-checked inference and pruning.** Wire accepted candidates through `Gt`/`Cp`/`Ev`; add exhaustive small-domain pruning tests, provenance tests, noisy evidence tests, and S budget tests. Run only one-seed plumbing smokes after review.
4. **Comparator harness.** Add Flat-21, brute-force, M5 supplied-law and Constraint-majority adapters; add merge/report generation. Push the harness before null or full runs and stop for review.
5. **Registered null and benchmark.** Run the two 2,000-table random null categories for descriptive table-clustered intervals and controls. Stop for review of calibration and frozen `k_L`. Run the full matrix only after that review; then publish CSVs and a report with every registered criterion marked pass/fail.

No implementation, benchmark run, grammar expansion, or threshold adjustment is included in this planning step.

## M6 v2 calibration amendment (post-hoc, after v1 failure)

This amendment follows the recorded M6 v1 failure of its family-wise 1% criterion and has been approved for implementation. It preserves the v1 report and CSVs as an immutable failed result. It does not change v1 `k_L` values or authorize opening benchmark seeds 0–9. The registered v2 run is complete; its CSV-derived result is documented in `docs/M6_CALIBRATION_V2.md`.

1. **Cross-law calibration family.** For every law `L`, evaluate every one of the 64 structured-null source instances under every registered regime/noise condition. A source table is a calibration null for `L` whenever `L` is false on that generated table, regardless of which target law caused the source to be generated. Detectability for `L` is source-aware: if `L` holds on the source's unmutated parent table, use check-touch detectability on the changed keys as defined above; if `L` is already false on the parent table, count every run as detectable for `L`.
2. **Threshold and estimands.** Keep the existing conditional estimand and the per-attempt-capped estimand when a condition reaches 400,000 attempts before 10,000 detectable runs. Keep the one-sided 95% per-law Clopper–Pearson bound at `0.01/21`. Select `k_L` as the smallest `k ≥ 4` that passes this bound for every source/condition where `L` is false. Remove the fixed `k_L=4` shortcut for identity, idempotence, projection, and constant candidates; select these thresholds empirically under the cross-law family as well.
3. **Family-wise gate.** The family-wise pass uses the same per-law detectability rule. Its one-sided 95% Clopper–Pearson upper bound must be at most 1%. Failure means M6 fails; this v2 amendment permits no further amendments to thresholds, sources, estimands, or criteria after calibration begins.
   **Pre-run clarification:** family-wise FWER is evaluated on held-out seeds disjoint from the `k_L` selection seeds.
4. **Fresh calibration seeds.** Start v2 calibration seeds at **1,000,000**. The v1 calibration used seeds through **411,999**; v1 files remain archived and untouched.
5. **Expected evidence cost (v2 preregistration).** Before the v2 run, simulation with seeds ≥1,000,000 over all 64 sources at clean r16–r64 predicts `k_L=4` for constant, projection, and idempotence candidates; about 6–8 for identity; about 15–16 for associativity; and about 23 for commutativity. Associativity and commutativity are therefore expected to become eligible only around r56–r64. Near-constant m1/m2 tables have at most 8 independent checks and 5–11% zero-violation runs at r48–r56; near-projection/near-idempotent m1 tables still pass at 12–14 checks at r48. Group sources offer at most 13 associativity checks at r48 and 16 at r56. For commutativity, near-constant m4 can mutate both orientations to the same value; at r56, 5/2,000 simulations had zero violations at 20–22 checks. These are expected costs, not reasons to alter the source set, acceptance rules, or thresholds after the run starts. Report them alongside observed capped conditions; unavailable evidence is not a rejected law.
