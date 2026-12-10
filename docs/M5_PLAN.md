# M5 Plan: Associativity Hypothesis Tissue

**Status:** proposal for independent review; no M5 implementation or benchmark run is authorized by this plan.

## Objective and scientific claim

M5 adds a small hypothesis tissue to CCN-µ. It receives only training observations delivered through the existing episode/feedback path, tests a declared candidate law against those observations, and may use the law to answer an unseen operation pair only after the acceptance threshold below is met. It must not read a generated world table, world identity, held-out labels, or an answer-bearing oracle.

The narrow claim under test is: *from observed operation facts, the network can distinguish evidence consistent with associativity from evidence that violates associativity, and can use an accepted associativity constraint to make held-out predictions.* A law-backed answer is an **inductive bet** based on finite evidence, not a proof that the unseen operation is associative. Merely accepting a prior or relaying a composition is not evidence for this claim.

## Pre-registered hypothesis space and decision rule

### Candidate laws

The supplied hypothesis space contains exactly one candidate law:

- **ASSOCIATIVITY:** for all domain values a, b, c: `f(f(a,b),c) = f(a,f(b,c))`.

The other state is **NO_ACCEPTED_LAW**. There are no supplied identity, inverse, cancellation, commutativity, group, cyclicity, or world-specific laws. Associativity is a declared structural prior, analogous to Constraint-majority's prior, and every report must identify it as such. A hypothesis tissue ablation receives no candidate law.

### Evidence unit, statistical threshold, and availability

A candidate check uses an ordered triple `(a,b,c)` and facts `K1=(a,b)`, `K2=(b,c)`, `K3=(f(a,b),c)`, and `K4=(a,f(b,c))`. It is eligible only when all four keys are observed and resolved, `K3 != K4`, and it is not premise-determined: if both `K3` and `K4` are in `{K1,K2}`, their equality is already decided by the two premise facts and supplies no evidence about associativity. For example, when `f(a,b)=f(b,c)=b`, `K3=K2` and `K4=K1`, so the check always agrees from its premises. Exclude these checks from both eligible and independent counts. The selected relaxed rule permits other within-check key overlaps. The three checks for the acceptance threshold must have pairwise-disjoint key sets across checks; select them greedily in lexicographic `(a,b,c)` order without looking at whether the comparison agrees. Also report the strict alternative, which additionally requires all four keys within each check to be distinct; strict counts do not determine acceptance.

For clean evidence, a resolved fact is a fact observed in training. For law evidence under 20% noise, the baseline rule at 16 observations is a unique support-count majority of at least 8 with a margin of at least 3 over the runner-up. M5 noisy mode asserts exactly 16 observations for every observed pair in each evidence-training episode. Across retained episodes, scale both thresholds with the total observations `n` for that key: minimum support `ceil(n/2)` and minimum margin `ceil(3n/16)`. This keeps the same proportions when continual learning adds another 16-observation episode. This resolution rule applies only to law evidence. Seen-pair answers continue to use M4 Store's majority lookup and its existing tie/conflict behavior, so seen-pair accuracy remains directly comparable with M4. Duplicate triples count once.

The idealized `(1/8)^3` calculation is guidance only: if three checks compare fresh independent uniform outputs, their all-agree probability is 0.1953%. In the real protocol, eligibility depends on table values and the sparse pair split, so that calculation is not the preregistered false-acceptance guarantee. For context, a fixed all-equal input triple in a random 8-by-8 table passes with probability `15/64` (not `71/512`).

Before benchmark runs, preregister a Monte Carlo null with **at least 2,000 sampled non-associative random tables per regime**. Sample table entries independently and uniformly from 0–7, rejecting associative tables; for each sampled table apply the exact M1.2 split at that regime using seeds 0–9, the premise-determined exclusion, lexicographic greedy independent selection, and the exact acceptance rule below. Run clean nulls at all eight regimes and noisy nulls at the established M1.2 noise regimes 32, 56, and 64, using the same observation/noise generator. For each regime/noise condition, report per-seed acceptance rates with 95% Wilson intervals across the 2,000 distinct tables. Report the ten-seed mean and a 95% cluster-bootstrap interval, resampling table IDs so each table’s ten split-seed outcomes stay together. The random-table null is empirical; do not infer its rate from `(1/8)^3`. The preregistered criterion is that the upper end of the 95% table-cluster-bootstrap interval is at most 1% in every regime/noise condition; any condition above 1% is a preregistered failure. The implementation is `experiments/experiment_004_m5_null.py` and is not run before Step 3 approval.

Acceptance rule, fixed before execution:

- **Clean:** accept ASSOCIATIVITY only when at least 3 independent eligible checks exist and every eligible check has zero violations.
- **20% noise:** fewer than 20 eligible checks remains PENDING. At 20 or more, violations greater than `floor(0.05 * N)` immediately REJECT the law, even if fewer than 3 independent checks are zero-violation. Otherwise, accept only when at least 3 independent checks have zero violations; if not, remain PENDING.
- In clean mode, any key with multiple observed values makes the evidence `INCONSISTENT`; an eligible associativity violation makes the law `REJECTED` before acceptance or `RETRACTED` after acceptance. Conflicting values are retained in the law record and are never treated as merely unresolved.
- Once a record enters `REJECTED`, `INCONSISTENT`, or `RETRACTED`, it is terminal for that engine run. Neither clean nor noisy evidence can re-accept the law in that run; a fresh run starts a fresh record. Noise mode may retain up to the fixed 5% violation allowance before a terminal decision; its solver input policy is specified below.

The following count table is calculated from the actual M1.2 world generator, pair splits, ten seeds, and the support-resolution rule. Each E/I entry gives eligible-check min/mean/max across seeds, followed by greedy independent-check min/mean/max. The noise columns at every regime are availability calculations; the M1.2 benchmark itself includes 20% noise only at regimes 32, 56, and 64.

| Regime | World | Clean strict E/I | Clean relaxed E/I | 20% noise strict E/I | 20% noise relaxed E/I |
| ---: | --- | --- | --- | --- | --- |
| 4 | D4 | 0/0.0/0; 0/0.0/0 | 0/0.0/0; 0/0.0/0 | 0/0.0/0; 0/0.0/0 | 0/0.0/0; 0/0.0/0 |
| 4 | C8 | 0/0.0/0; 0/0.0/0 | 0/0.0/0; 0/0.0/0 | 0/0.0/0; 0/0.0/0 | 0/0.0/0; 0/0.0/0 |
| 4 | Q8 | 0/0.0/0; 0/0.0/0 | 0/0.0/0; 0/0.0/0 | 0/0.0/0; 0/0.0/0 | 0/0.0/0; 0/0.0/0 |
| 4 | Z2^3 | 0/0.0/0; 0/0.0/0 | 0/0.0/0; 0/0.0/0 | 0/0.0/0; 0/0.0/0 | 0/0.0/0; 0/0.0/0 |
| 4 | S | 0/0.0/0; 0/0.0/0 | 0/0.0/0; 0/0.0/0 | 0/0.0/0; 0/0.0/0 | 0/0.0/0; 0/0.0/0 |
| 4 | R | 0/0.0/0; 0/0.0/0 | 0/0.0/0; 0/0.0/0 | 0/0.0/0; 0/0.0/0 | 0/0.0/0; 0/0.0/0 |
| 8 | D4 | 0/0.0/0; 0/0.0/0 | 0/0.4/2; 0/0.4/2 | 0/0.0/0; 0/0.0/0 | 0/0.4/2; 0/0.4/2 |
| 8 | C8 | 0/0.0/0; 0/0.0/0 | 0/0.2/1; 0/0.2/1 | 0/0.0/0; 0/0.0/0 | 0/0.2/1; 0/0.2/1 |
| 8 | Q8 | 0/0.0/0; 0/0.0/0 | 0/0.3/1; 0/0.3/1 | 0/0.0/0; 0/0.0/0 | 0/0.3/1; 0/0.3/1 |
| 8 | Z2^3 | 0/0.0/0; 0/0.0/0 | 0/0.3/2; 0/0.3/2 | 0/0.0/0; 0/0.0/0 | 0/0.3/2; 0/0.3/2 |
| 8 | S | 0/0.0/0; 0/0.0/0 | 0/0.1/1; 0/0.1/1 | 0/0.0/0; 0/0.0/0 | 0/0.1/1; 0/0.1/1 |
| 8 | R | 0/0.0/0; 0/0.0/0 | 0/0.0/0; 0/0.0/0 | 0/0.0/0; 0/0.0/0 | 0/0.0/0; 0/0.0/0 |
| 16 | D4 | 0/1.0/3; 0/0.9/2 | 0/2.9/6; 0/1.3/2 | 0/1.0/3; 0/0.9/2 | 0/2.9/6; 0/1.3/2 |
| 16 | C8 | 0/1.0/4; 0/0.7/2 | 1/2.5/5; 1/1.5/2 | 0/1.0/4; 0/0.7/2 | 1/2.5/5; 1/1.5/2 |
| 16 | Q8 | 0/1.1/3; 0/0.8/2 | 1/2.7/6; 1/1.7/2 | 0/1.1/3; 0/0.8/2 | 1/2.7/6; 1/1.7/2 |
| 16 | Z2^3 | 0/1.0/2; 0/0.9/1 | 0/2.6/6; 0/1.3/2 | 0/1.0/2; 0/0.9/1 | 0/2.6/6; 0/1.3/2 |
| 16 | S | 0/0.0/0; 0/0.0/0 | 0/1.7/5; 0/1.1/2 | 0/0.0/0; 0/0.0/0 | 0/1.7/5; 0/1.1/2 |
| 16 | R | 0/0.9/3; 0/0.5/1 | 0/2.8/9; 0/1.4/3 | 0/0.9/3; 0/0.5/1 | 0/2.8/9; 0/1.4/3 |
| 24 | D4 | 4/7.4/12; 1/2.4/4 | 7/12.0/17; 2/3.4/4 | 4/7.4/12; 1/2.4/4 | 7/12.0/17; 2/3.4/4 |
| 24 | C8 | 3/6.9/9; 2/2.5/4 | 7/10.8/18; 2/3.3/4 | 3/6.9/9; 2/2.5/4 | 7/10.8/18; 2/3.3/4 |
| 24 | Q8 | 3/7.1/12; 1/2.3/4 | 7/11.2/14; 2/3.6/4 | 3/7.1/12; 1/2.3/4 | 7/11.2/14; 2/3.6/4 |
| 24 | Z2^3 | 4/7.5/10; 1/2.4/4 | 7/12.1/17; 3/3.4/4 | 4/7.5/10; 1/2.4/4 | 7/12.1/17; 3/3.4/4 |
| 24 | S | 0/0.0/0; 0/0.0/0 | 2/5.0/8; 2/2.7/4 | 0/0.0/0; 0/0.0/0 | 2/5.0/8; 2/2.7/4 |
| 24 | R | 1/5.4/11; 1/2.0/3 | 7/10.8/15; 2/3.4/4 | 1/5.4/11; 1/2.0/3 | 7/10.8/15; 2/3.4/4 |
| 32 | D4 | 11/22.5/32; 3/4.4/5 | 24/32.9/43; 5/5.8/7 | 11/22.5/32; 3/4.4/5 | 24/32.9/43; 5/5.8/7 |
| 32 | C8 | 14/22.2/35; 3/4.4/5 | 25/32.6/45; 4/5.6/7 | 14/22.2/35; 3/4.4/5 | 25/32.6/45; 4/5.6/7 |
| 32 | Q8 | 12/22.2/31; 3/4.0/5 | 24/32.5/38; 5/5.7/6 | 12/22.2/31; 3/4.0/5 | 24/32.5/38; 5/5.7/6 |
| 32 | Z2^3 | 12/22.2/31; 3/4.2/5 | 24/32.5/41; 4/5.5/7 | 12/22.2/31; 3/4.2/5 | 24/32.5/41; 4/5.5/7 |
| 32 | S | 0/0.0/0; 0/0.0/0 | 9/13.2/17; 5/5.3/6 | 0/0.0/0; 0/0.0/0 | 9/13.2/17; 5/5.3/6 |
| 32 | R | 12/19.6/32; 3/4.2/5 | 27/34.4/45; 5/6.1/7 | 12/19.6/32; 3/4.2/5 | 27/34.4/45; 5/6.1/7 |
| 48 | D4 | 93/110.4/127; 7/7.9/9 | 142/149.9/161; 8/10.0/11 | 93/109.4/127; 6/7.7/9 | 136/148.0/161; 8/9.9/11 |
| 48 | C8 | 84/109.4/126; 7/7.5/8 | 139/149.7/164; 9/10.0/11 | 84/108.5/125; 7/7.5/8 | 139/147.8/158; 9/10.0/11 |
| 48 | Q8 | 83/108.6/127; 7/7.6/8 | 136/147.6/161; 8/10.3/12 | 83/107.7/126; 7/7.6/8 | 136/145.6/161; 8/10.1/12 |
| 48 | Z2^3 | 92/110.2/129; 6/7.8/9 | 141/149.2/162; 8/9.6/11 | 92/109.2/129; 6/7.6/9 | 139/147.2/162; 8/9.6/11 |
| 48 | S | 0/0.0/0; 0/0.0/0 | 38/44.5/53; 9/9.9/11 | 0/0.0/0; 0/0.0/0 | 38/43.9/53; 9/9.9/11 |
| 48 | R | 90/114.6/131; 8/8.6/10 | 155/163.7/174; 9/10.7/12 | 90/112.9/131; 8/8.6/10 | 145/161.8/174; 9/10.7/12 |
| 56 | D4 | 182/195.9/222; 8/9.2/10 | 259/264.7/275; 11/12.5/14 | 174/195.0/222; 8/9.2/10 | 231/261.7/275; 10/12.4/14 |
| 56 | C8 | 182/196.7/223; 7/9.1/11 | 258/266.2/275; 12/12.8/14 | 173/195.7/223; 7/9.1/11 | 231/263.1/275; 11/12.6/14 |
| 56 | Q8 | 183/197.5/225; 8/9.4/10 | 259/266.5/278; 11/12.1/14 | 173/196.5/225; 8/9.5/10 | 229/263.3/278; 10/11.9/14 |
| 56 | Z2^3 | 181/195.4/221; 8/9.2/11 | 258/264.1/274; 10/11.7/13 | 174/194.7/221; 8/9.2/11 | 229/261.1/274; 10/11.7/13 |
| 56 | S | 0/0.0/0; 0/0.0/0 | 69/75.1/81; 12/12.7/14 | 0/0.0/0; 0/0.0/0 | 69/74.1/81; 11/12.6/14 |
| 56 | R | 186/216.6/248; 10/11.2/12 | 282/299.4/314; 12/12.8/15 | 185/214.0/248; 10/11.1/12 | 256/296.0/314; 12/12.9/15 |
| 64 | D4 | 336/336.0/336; 10/11.1/12 | 441/441.0/441; 13/14.8/16 | 310/333.4/336; 10/11.1/12 | 413/438.2/441; 13/14.8/16 |
| 64 | C8 | 336/336.0/336; 11/11.1/12 | 441/441.0/441; 14/15.3/16 | 310/333.4/336; 11/11.1/12 | 413/438.2/441; 14/15.2/16 |
| 64 | Q8 | 336/336.0/336; 10/11.3/13 | 441/441.0/441; 13/15.2/18 | 310/333.4/336; 10/11.4/13 | 413/438.2/441; 13/15.1/18 |
| 64 | Z2^3 | 336/336.0/336; 9/10.5/12 | 441/441.0/441; 14/14.6/16 | 310/333.4/336; 9/10.6/12 | 413/438.2/441; 14/14.6/16 |
| 64 | S | 0/0.0/0; 0/0.0/0 | 112/112.0/112; 14/14.3/15 | 0/0.0/0; 0/0.0/0 | 106/111.4/112; 14/14.2/15 |
| 64 | R | 314/375.4/440; 12/12.5/13 | 481/496.6/509; 14/15.2/17 | 314/372.6/440; 12/12.4/13 | 465/493.4/509; 14/15.1/16 |

After premise-determined checks are excluded, S has 5–6 relaxed independent checks at 32 pairs (strict has none), as expected. Under the relaxed rule, all six worlds have at least three independent clean checks in every seed at 32 pairs. At 16 pairs no group-world or S seed reaches three independent checks; one R seed does (maximum 3). At 24 pairs most, but not all, world/seed cases reach the clean threshold. For 20% noise, the 20-check minimum is unavailable for S at 32 pairs, but is available at 56 and 64; use the per-world ranges above rather than assuming eligibility. A case below any threshold remains UNKNOWN on unseen pairs.

Re-evaluate the fixed acceptance rule whenever law evidence changes. Increment the law-record version only when its content changes; repeated no-op learning calls do not version it. In clean mode, any eligible violation retracts the accepted law immediately, while a conflicting key makes the evidence INCONSISTENT. In noisy mode, retain acceptance only while the cumulative violation count is at most `floor(0.05 * N)` and at least three zero-violation independent checks remain; otherwise retract. `REJECTED`, `INCONSISTENT`, and `RETRACTED` are terminal for the remainder of that engine run, so later evidence that changes which checks are resolvable cannot undo rejection or re-accept the law. Gt may open only for the current accepted version. On any version change, revalidate cached answers; a proof with an excluded key is invalidated, and a proof that no longer verifies becomes INCONSISTENT if counterevidence conflicts with its premises, otherwise UNKNOWN. Record every retraction in the causal log. Incomplete-episode LAW_OBSERVATION feedback is conservatively discarded and counted in the law record; it cannot change support counts or acceptance status. Inferred values never become observed facts or law evidence.

### Applying an accepted law

Before acceptance, the tissue may answer observed pairs from Store but must abstain on unsupported pairs. Seen-pair queries always use M4 Store’s majority lookup, regardless of hypothesis status. After clean acceptance, completion search uses resolved observed facts and the accepted associativity constraint. After noisy acceptance with up to the fixed 5% violation allowance, it uses only resolved majority facts and excludes every fact key that appears in any violating check. A proof relying on an excluded key is invalid; if a query’s only supporting proof uses one, return UNKNOWN. Among completions supported by the remaining facts, disagreeing values yield AMBIGUOUS, no consistent completion yields INCONSISTENT, and one value yields ANSWER only if every surviving eligible completion agrees. Budget cutoff yields BUDGET_EXHAUSTED. The law acceptance is an inductive bet, not proof of the unseen table’s law. The noise allowance can hide real violations in near-associative controls; report this explicitly.

## Benchmark tasks

Use the exact M1.2 data generator, splits, repetition, noise injection, and metric implementation. Run seeds 0–9 over all six worlds: D4, C8, Q8, Z2^3, S, and R. Evaluate all M1.2 regimes: 4, 8, 16, 24, 32, 48, 56, and 64 observed pairs. Run clean settings at every regime and the established 20% noise settings at regimes 32, 56, and 64. Include seen-pair and held-out-pair results, all status/coverage metrics, per-seed records, and timing/cost.

Also rerun M1's `E_unseen_pairs` suite with the exact `build_heldout_split` generator, seeds, query count, and scoring code used by M1/M4. Preserve the distinction between this held-out operation-pair test and the M1.2 partial-table held-out suite.

The training protocol is fixed: observations enter Store only through the M2.1 episode and post-episode feedback path; Ev receives law evidence only as aggregated `LAW_OBSERVATION` feedback from those same presented training rows. Test queries and labels never enter Store or the hypothesis evidence. No law inferred from test queries may influence another test query. Construct a fresh M5 engine and law record for every world/seed/regime/noise case via `M5CCNMicroBenchmark.new_case`; do not carry Store, Ev, Gt, or cached-answer state across independent cases. In the continual protocol, construct an independent model instance for each comparator/model; only that instance carries its own state from phase one into phase two.

Step 3 exercised real law-backed predictions through the CCN network and verified retraction through a subsequent network query. No harness answer cache is used. Before each held-out completion retrieval, the current Gt law status must be ACCEPTED; PENDING, REJECTED, RETRACTED, INCONSISTENT, or unavailable status returns UNKNOWN without broadcasting FACT_QUERY to the Store shards. In noisy mode, the completion broadcast emits only facts resolved by the law-evidence support rule (support at least `ceil(n/2)` and margin at least `ceil(3n/16)`); unresolved Store-majority facts remain available to ordinary seen-pair lookup but are excluded from Cp completion.

The optional propagation-first candidate pruning was not implemented. The bounded completion search can therefore exhaust its per-query budget: on S, regime 32, seed 0, it returns BUDGET_EXHAUSTED on 13/32 held-out queries, while Constraint-majority answers within its own per-query 20,000-operation budget. This limitation must be reported in Step 4.

### Near-associative controls

Add non-associative controls derived from both D4 and C8. The independent review measured Constraint-majority wrong-answer rates of 5.6% for D4 and 5.7% for C8 pooled at `k=2`; use those as context, not as M5 results. For every source world seed 0–9 and mutation count `k` in {1, 2, 4}, start with the seeded M1.2 table, choose `k` distinct input-pair keys without replacement using a preregistered control RNG, and replace each output with a uniformly selected different domain value. If a mutation draw leaves the table associative, redraw replacements until the control is non-associative while keeping exactly `k` changed entries. The control RNG seed is `500000 + 1000*seed + 100*source_index + k`, with source_index 0 for D4 and 1 for C8. Generate the mutated table before the M1.2 pair split; cells receive only the resulting training observations, never the mutation count, source-world identity, or table.

Run clean controls at all eight regimes and the 20% noise controls at the established M1.2 noise regimes 32, 56, and 64. Use ten seeds and the same query/split/metric path as the six-world matrix. For each source world, mutation count, regime, and noise condition, report false acceptance (accepted law / control runs with enough eligible evidence), wrong law-backed ANSWERs / law-backed ANSWERs, and wrong law-backed ANSWERs / held-out queries. Split every result into undetectable runs (no mutated input key occurs in training) and detectable runs (at least one mutated input key occurs in training). On paired queries, M5’s count of wrong law-backed answers must be no greater than Constraint-majority’s wrong-answer count in each source-world/mutation-count/regime/noise/detectability stratum. Report per-seed counts and confidence intervals. A wrong answer on these controls is an expected risk of finite-evidence induction, not evidence that an observed fact was wrong.


## Comparators

Run all comparators on the same splits, seeds, regimes, noise, and metrics:

- **Frequency:** lookup lower bound on unsupported pairs.
- **Constraint-no-law:** lower bound with no associativity assumption.
- **Constraint-majority:** prior-given upper bound using the associativity prior; report separately as a supplied-prior comparator.
- **M4 CCN-µ without hypothesis tissue:** law-free network ablation; expected to reproduce M4's seen lookup and unseen abstention behavior.
- **M5 CCN-µ with hypothesis tissue:** the system under test.

Keep task and query sets paired across systems. Do not compare M5 on a favorable split to a comparator on a different split.

## Pre-registered success and failure criteria

### Success

- On D4, C8, Q8, and Z2^3, for each world/regime/noise case where the relaxed evidence threshold is reachable, mean held-out accuracy across seeds is within 5 percentage points of Constraint-majority and mean coverage is at least 90% of Constraint-majority coverage. Report per-seed paired results. A case with zero Constraint-majority coverage is reported but is not used to claim this success criterion.
- On R, ASSOCIATIVITY is never accepted. At low regimes where evidence is insufficient, report UNKNOWN; once the rejection rule has evidence, report rejection explicitly.
- Any wrong law-backed ANSWER on held-out queries in the six M1.2 worlds is a failure. Seen-pair answers remain scored against the unchanged M4 Store-majority behavior.
- Seen-pair accuracy and 100% old-task retention remain unchanged from M4 under the same protocol.
- Report the first regime at which the law is accepted for every world, seed, and noise setting. Do not report only a pooled mean.

### Failure

Any of the following is a preregistered failure:

- ASSOCIATIVITY is accepted in R.
- A held-out ANSWER uses the law before the threshold is met, or any ANSWER survives retraction of the law version it depends on.
- Seen-pair accuracy regresses against M4, or old-task retention falls below 100%.
- A world table, world identity, held-out label, answer, or generator-derived signal leaks into any cell or its state.
- Any wrong law-backed ANSWER on a held-out query in the six M1.2 worlds is a failure. For near-associative controls, compare M5 wrong law-backed held-out answers with Constraint-majority on the same paired queries. M5 must have no more wrong law-backed answers than Constraint-majority for each source-world/mutation-count/regime/noise/detectability stratum; report per-seed counts as well.

## Controls

1. **Label-shuffled control:** within each training split, shuffle observed result labels with a preregistered seed while preserving pair/query counts. The tissue must not show reliable law acceptance or held-out gains under this control; report its acceptance rate and false-answer rate.
2. **Law-free ablation:** remove the candidate-law tissue and law-conditioned completion path. It should match M4 CCN-µ on the same paired queries.
3. **Noise control:** compare clean and 20% noisy settings. Apply only the fixed support-count resolution rule and 5% violation allowance above. Report unresolved checks, excluded fact keys, acceptance/rejection regime, retractions, held-out coverage and accuracy. Because the allowance may hide real violations in near-associative controls, report their false-acceptance and wrong-answer rates separately from the six M1.2 worlds.

## Engine fit, provenance, and costs

Use the existing typed-packet, double-buffered M2.1 engine and M3 primitives. Keep each cell's instance immutable; all episode state belongs in engine-managed transient state, and learned support/law records enter persistent state only through feedback.

- **En** canonicalizes input facts and preserves engine-stamped provenance.
- **St** stores only received observations, support counts, conflicts and capacity outcomes. It does not generate facts or infer the law.
- **Ev** owns the single declared candidate and its immutable persistent law record. It receives typed `LAW_OBSERVATION` feedback `(left, right, value, support_count)` after an episode, applies the evidence checker and fixed threshold, and records accept/reject/retract transitions, conflicting keys, incomplete-feedback drops, and content versions.
- **Cp** receives explicit composition/constraint work items and computes the two sides of each check or finite-domain completion. It contains no built-in law, world table, or answer.
- **In** bundles evidence and check results while preserving per-output lineage.
- **Gt** allows law-backed query work only when the referenced law record is accepted and current; it blocks/revokes work for a retracted version.
- **Mx** performs candidate completion matching under the operation budget. It may return a value only when all surviving completions agree.
- **Rg** applies the fixed operation-cost policy and feedback limits; it does not change the evidence threshold.

A law record must include candidate ID, state, monotonically increasing content version, fixed threshold, checked-triple IDs, each side's observed fact IDs and support counts, conflicting keys, count of incomplete-feedback observations dropped, violation count, and engine-stamped provenance. A law-backed answer proof must carry (1) the exact observed premise fact IDs and their source/tick lineage, (2) the accepted law-record ID and version, and (3) the completion/search trace sufficient to reproduce why all surviving completions agree. Ev verifies that every premise was actually received, that the law version was accepted at the time of inference and has not been retracted, and that the answer's lineage derives from those inputs. Cell-supplied provenance is never trusted.

Charge and report operations for each retrieved fact, each checked triple (including unresolved or violating checks), each composition application, each candidate-value/completion branch, and each provenance/verification step. Report per-tick operations, ticks, packets, drops, peak transient/persistent logical records, wall-clock, and budget exhaustion. Use the M4 per-tick budget of 20,000 operations unless a change is preregistered and justified before execution; do not omit failed or pruned work from cost totals.

For cost expectations, M1.2 Constraint-majority's held-out mean at regime 16 is 268,407 search operations and 83.9 ms across the six worlds; at regime 24 it is 174,500 search operations and 61.8 ms. At 16 pairs, expect M5 to be cheaper than Constraint-majority on cases where the evidence threshold is not reached, because it should stop after evidence checks and perform no completion search; cases that do accept the law are expected to cost more than Constraint-majority due to hypothesis checks, provenance verification and the completion search. At 24 pairs, more cases can reach the threshold, so expect mixed aggregate cost and greater cost than Constraint-majority conditional on law acceptance. Report total and per-query cost at both regimes, split by accepted/rejected/insufficient evidence, against these measured baselines. These are preregistered cost expectations, not measured M5 results.

## Review gate

This document is the complete M5 planning deliverable. Implementation, benchmark execution, threshold changes, or additional candidate laws require review of this plan first.
