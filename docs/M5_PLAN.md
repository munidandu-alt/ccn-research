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

A candidate check uses one distinct ordered triple `(a,b,c)` and the four facts `f(a,b)`, `f(b,c)`, `f(f(a,b),c)`, and `f(a,f(b,c))`. A check is eligible only when all four fact keys are observed and resolved and the two compared result keys differ: `K3=(f(a,b),c) != K4=(a,f(b,c))`. The **selected eligibility rule is relaxed**: the four keys within one check may overlap. The three checks used for the statistical threshold must have pairwise-disjoint key sets from one another. The greedy selection order is lexicographic by `(a,b,c)`, fixed before seeing comparison outcomes. Also calculate and report the strict alternative, which additionally requires all four keys within each check to be distinct; do not use strict counts to decide acceptance.

Clean-run resolution means an observed value. In 20% noise runs, a fact key is resolved only with a unique support-count majority of at least 8 of 16 observations and a margin of at least 3 over the runner-up. Ties or weaker margins are unresolved. Duplicate triples count once.

Under a uniformly random 8-by-8 operation table, conditioning on `K3 != K4`, exact enumeration over fixed input triples and the 64 possible values of `f(a,b), f(b,c)` gives a maximum single-check agreement probability of `5/36` (the common cases attain it; all-equal inputs give `1/8`). When both compared keys are fresh random outputs, this probability is `1/8`; the relaxed rule also permits aliases with the two premise facts, so the exact worst-case probability is `5/36`. The overlaps allowed by the relaxed rule are included in this calculation. For three key-disjoint checks, the random-table pass probability is at most `(5/36)^3 = 0.268%`. A fixed all-equal input triple passes with probability `71/512`, so a random table is non-associative with probability at least `441/512`; conditioning on non-associativity gives the conservative bound `(5/36)^3 / (441/512) = 0.311%`, below 1%. This calculation assumes the key-disjoint selected checks are independent under the random-table null. It is not a guarantee against structured near-associative tables or selection effects from a sparse observed-pair subset; the shuffled-label and near-associative controls below measure those risks directly.

For **clean data**, accept ASSOCIATIVITY only if at least three independent checks are available and every eligible check has zero violations. A violation rejects the candidate for the current evidence version. For **20% noise**, require at least 20 eligible checks, at least three independent checks with zero violations, and a violation rate no greater than 5% across all eligible checks (at most `floor(0.05 * N)` violations among `N` checks). Under an iid 20% corruption approximation, a resolved pair majority can be wrong only if at least 9 of 16 repetitions are corrupted: `P[Binomial(16,0.2) >= 9] = 0.001476`. The union bound across four facts is 0.005904 per check, so the 5% allowance is about 8.5 times this bound. The benchmark uses fixed-size corruption sampling rather than iid noise; report actual results and treat the calculation only as threshold design guidance. Do not adjust thresholds after seeing results.

The following checkability counts are calculated from the actual M1.2 generator and pair splits for seeds 0–9. Each cell gives `eligible min/mean/max; independent min/mean/max` over those ten seeds for that world and regime. “Strict” and “relaxed” use the definitions above. The 20% columns show availability after applying the majority-resolution rule at each regime; the M1.2 performance matrix still runs noisy benchmark cases only at regimes 32, 56, and 64. These are count calculations, not benchmark runs.

| Regime | World | Clean strict E/I | Clean relaxed E/I | 20% noise strict E/I | 20% noise relaxed E/I |
| ---: | --- | --- | --- | --- | --- |
| 4 | D4 | 0/0.0/0; 0/0.0/0 | 0/0.0/0; 0/0.0/0 | 0/0.0/0; 0/0.0/0 | 0/0.0/0; 0/0.0/0 |
| 4 | C8 | 0/0.0/0; 0/0.0/0 | 0/0.0/0; 0/0.0/0 | 0/0.0/0; 0/0.0/0 | 0/0.0/0; 0/0.0/0 |
| 4 | Q8 | 0/0.0/0; 0/0.0/0 | 0/0.0/0; 0/0.0/0 | 0/0.0/0; 0/0.0/0 | 0/0.0/0; 0/0.0/0 |
| 4 | Z2^3 | 0/0.0/0; 0/0.0/0 | 0/0.0/0; 0/0.0/0 | 0/0.0/0; 0/0.0/0 | 0/0.0/0; 0/0.0/0 |
| 4 | S | 0/0.0/0; 0/0.0/0 | 0/0.8/3; 0/0.6/1 | 0/0.0/0; 0/0.0/0 | 0/0.8/3; 0/0.6/1 |
| 4 | R | 0/0.0/0; 0/0.0/0 | 0/0.0/0; 0/0.0/0 | 0/0.0/0; 0/0.0/0 | 0/0.0/0; 0/0.0/0 |
| 8 | D4 | 0/0.0/0; 0/0.0/0 | 0/0.5/3; 0/0.4/2 | 0/0.0/0; 0/0.0/0 | 0/0.5/3; 0/0.4/2 |
| 8 | C8 | 0/0.0/0; 0/0.0/0 | 0/0.3/2; 0/0.2/1 | 0/0.0/0; 0/0.0/0 | 0/0.3/2; 0/0.2/1 |
| 8 | Q8 | 0/0.0/0; 0/0.0/0 | 0/0.4/2; 0/0.3/1 | 0/0.0/0; 0/0.0/0 | 0/0.4/2; 0/0.3/1 |
| 8 | Z2^3 | 0/0.0/0; 0/0.0/0 | 0/0.4/3; 0/0.3/2 | 0/0.0/0; 0/0.0/0 | 0/0.4/3; 0/0.3/2 |
| 8 | S | 0/0.0/0; 0/0.0/0 | 1/3.4/6; 1/2.0/3 | 0/0.0/0; 0/0.0/0 | 1/3.4/6; 1/2.0/3 |
| 8 | R | 0/0.0/0; 0/0.0/0 | 0/0.0/0; 0/0.0/0 | 0/0.0/0; 0/0.0/0 | 0/0.0/0; 0/0.0/0 |
| 16 | D4 | 0/1.0/3; 0/0.9/2 | 0/3.4/6; 0/1.4/2 | 0/1.0/3; 0/0.9/2 | 0/3.4/6; 0/1.4/2 |
| 16 | C8 | 0/1.0/4; 0/0.7/2 | 1/3.0/5; 1/1.6/3 | 0/1.0/4; 0/0.7/2 | 1/3.0/5; 1/1.6/3 |
| 16 | Q8 | 0/1.1/3; 0/0.8/2 | 1/3.2/6; 1/2.0/3 | 0/1.1/3; 0/0.8/2 | 1/3.2/6; 1/2.0/3 |
| 16 | Z2^3 | 0/1.0/2; 0/0.9/1 | 0/3.1/6; 0/1.4/3 | 0/1.0/2; 0/0.9/1 | 0/3.1/6; 0/1.4/3 |
| 16 | S | 0/0.0/0; 0/0.0/0 | 8/15.2/22; 2/5.1/7 | 0/0.0/0; 0/0.0/0 | 8/15.2/22; 2/5.1/7 |
| 16 | R | 0/0.9/3; 0/0.5/1 | 0/3.1/9; 0/1.5/3 | 0/0.9/3; 0/0.5/1 | 0/3.1/9; 0/1.5/3 |
| 24 | D4 | 4/7.4/12; 1/2.4/4 | 8/13.0/19; 2/3.6/4 | 4/7.4/12; 1/2.4/4 | 8/13.0/19; 2/3.6/4 |
| 24 | C8 | 3/6.9/9; 2/2.5/4 | 8/11.8/20; 2/3.6/5 | 3/6.9/9; 2/2.5/4 | 8/11.8/20; 2/3.6/5 |
| 24 | Q8 | 3/7.1/12; 1/2.3/4 | 8/12.2/16; 3/3.8/4 | 3/7.1/12; 1/2.3/4 | 8/12.2/16; 3/3.8/4 |
| 24 | Z2^3 | 4/7.5/10; 1/2.4/4 | 8/13.1/19; 3/3.6/5 | 4/7.5/10; 1/2.4/4 | 8/13.1/19; 3/3.6/5 |
| 24 | S | 0/0.0/0; 0/0.0/0 | 23/31.4/37; 8/9.5/11 | 0/0.0/0; 0/0.0/0 | 23/31.4/37; 8/9.5/11 |
| 24 | R | 1/5.4/11; 1/2.0/3 | 8/11.4/15; 2/3.6/5 | 1/5.4/11; 1/2.0/3 | 8/11.4/15; 2/3.6/5 |
| 32 | D4 | 11/22.5/32; 3/4.4/5 | 25/34.2/44; 5/6.1/7 | 11/22.5/32; 3/4.4/5 | 25/34.2/44; 5/6.1/7 |
| 32 | C8 | 14/22.2/35; 3/4.4/5 | 26/33.9/47; 4/5.8/7 | 14/22.2/35; 3/4.4/5 | 26/33.9/47; 4/5.8/7 |
| 32 | Q8 | 12/22.2/31; 3/4.0/5 | 25/33.8/39; 5/5.9/7 | 12/22.2/31; 3/4.0/5 | 25/33.8/39; 5/5.9/7 |
| 32 | Z2^3 | 12/22.2/31; 3/4.2/5 | 25/33.8/43; 4/5.8/7 | 12/22.2/31; 3/4.2/5 | 25/33.8/43; 4/5.8/7 |
| 32 | S | 0/0.0/0; 0/0.0/0 | 53/60.0/67; 12/13.5/15 | 0/0.0/0; 0/0.0/0 | 53/60.0/67; 12/13.5/15 |
| 32 | R | 12/19.6/32; 3/4.2/5 | 29/36.3/47; 5/6.0/7 | 12/19.6/32; 3/4.2/5 | 29/36.3/47; 5/6.0/7 |
| 48 | D4 | 93/110.4/127; 7/7.9/9 | 145/153.3/163; 8/10.2/12 | 93/109.4/127; 6/7.7/9 | 139/151.4/163; 8/10.1/12 |
| 48 | C8 | 84/109.4/126; 7/7.5/8 | 142/153.1/167; 9/10.3/11 | 84/108.5/125; 7/7.5/8 | 142/151.2/161; 9/10.3/11 |
| 48 | Q8 | 83/108.6/127; 7/7.6/8 | 141/151.0/163; 8/10.1/12 | 83/107.7/126; 7/7.6/8 | 141/149.0/163; 8/10.0/12 |
| 48 | Z2^3 | 92/110.2/129; 6/7.8/9 | 144/152.6/164; 8/9.8/11 | 92/109.2/129; 6/7.6/9 | 142/150.6/164; 8/9.7/11 |
| 48 | S | 0/0.0/0; 0/0.0/0 | 146/154.8/163; 17/19.8/22 | 0/0.0/0; 0/0.0/0 | 139/153.5/163; 17/19.7/22 |
| 48 | R | 90/114.6/131; 8/8.6/10 | 158/168.0/182; 9/10.8/12 | 90/112.9/131; 8/8.6/10 | 149/166.1/182; 9/10.8/12 |
| 56 | D4 | 182/195.9/222; 8/9.2/10 | 265/270.0/280; 11/12.7/14 | 174/195.0/222; 8/9.2/10 | 235/266.8/280; 10/12.6/14 |
| 56 | C8 | 182/196.7/223; 7/9.1/11 | 264/271.5/280; 12/13.3/15 | 173/195.7/223; 7/9.1/11 | 235/268.2/280; 11/13.1/15 |
| 56 | Q8 | 183/197.5/225; 8/9.4/10 | 265/271.8/283; 11/12.8/15 | 173/196.5/225; 8/9.5/10 | 233/268.4/283; 11/12.6/15 |
| 56 | Z2^3 | 181/195.4/221; 8/9.2/11 | 264/269.4/279; 11/12.3/15 | 174/194.7/221; 8/9.2/11 | 233/266.2/279; 11/12.3/15 |
| 56 | S | 0/0.0/0; 0/0.0/0 | 216/226.2/240; 22/23.0/24 | 0/0.0/0; 0/0.0/0 | 208/223.8/240; 22/22.9/24 |
| 56 | R | 186/216.6/248; 10/11.2/12 | 288/305.3/320; 12/13.0/15 | 185/214.0/248; 10/11.1/12 | 263/301.6/320; 12/13.1/15 |
| 64 | D4 | 336/336.0/336; 10/11.1/12 | 448/448.0/448; 13/15.1/17 | 310/333.4/336; 10/11.1/12 | 420/445.2/448; 13/15.1/17 |
| 64 | C8 | 336/336.0/336; 11/11.1/12 | 448/448.0/448; 14/16.0/17 | 310/333.4/336; 11/11.1/12 | 420/445.2/448; 14/16.0/17 |
| 64 | Q8 | 336/336.0/336; 10/11.3/13 | 448/448.0/448; 14/15.4/18 | 310/333.4/336; 10/11.4/13 | 420/445.2/448; 14/15.5/18 |
| 64 | Z2^3 | 336/336.0/336; 9/10.5/12 | 448/448.0/448; 14/14.9/16 | 310/333.4/336; 9/10.6/12 | 420/445.2/448; 14/15.0/16 |
| 64 | S | 0/0.0/0; 0/0.0/0 | 308/308.0/308; 25/26.1/28 | 0/0.0/0; 0/0.0/0 | 295/306.7/308; 25/26.1/28 |
| 64 | R | 314/375.4/440; 12/12.5/13 | 495/503.2/510; 14/15.7/17 | 314/372.6/440; 12/12.4/13 | 470/500.0/510; 14/15.6/17 |

The relaxed rule supplies at least three independent checks for S in 32-pair cases (12–15 per seed) and for all six worlds at 32 pairs; strict eligibility supplies none for S. At 16 pairs, some relaxed cases reach three checks, while many do not; at 24 pairs, most do, but not every world/seed. For 20% noise, the additional 20-check minimum is not met in many 24-pair cases, but every world/seed case reaches the check-count thresholds at 32 pairs under the relaxed rule; acceptance still requires the violation-rate rule. Report law acceptance only for cases that satisfy every threshold; otherwise retain UNKNOWN on unseen pairs.

A later eligible check that violates an accepted law retracts it immediately: increment the law-record version, mark the previous version RETRACTED, and block further law-backed inference. Any current or cached answer whose proof cites that version is invalidated and becomes INCONSISTENT if the counterevidence conflicts with its premises, otherwise UNKNOWN; it must never remain a confident ANSWER. Previously emitted answers remain in the audit log with a retraction event. Inferred values are not fed back as observed facts and cannot count as evidence for accepting or re-accepting the law.

### Applying an accepted law

Before acceptance, the tissue may answer observed pairs from Store but must abstain on unsupported pairs. After clean acceptance, completion search uses the resolved observed facts and the accepted associativity constraint. After noisy acceptance with up to 5% violating checks, the completion solver receives only resolved majority facts and excludes every fact key that appears in any violating check; it must not use a fact simply because that fact has a majority value. A proof that would rely on an excluded key is invalid. If a query’s only supporting proof uses an excluded key, return UNKNOWN. Among completions supported by the remaining allowed facts, disagreeing values yield AMBIGUOUS, no consistent completion yields INCONSISTENT, and a unique value yields ANSWER only when the complete proof uses allowed premises and every surviving eligible completion agrees. Budget cutoff yields BUDGET_EXHAUSTED. The law acceptance itself does not guarantee a unique answer. The noisy 5% allowance can hide real violations in near-associative worlds; the mutation controls measure that risk.

## Benchmark tasks

Use the exact M1.2 data generator, splits, repetition, noise injection, and metric implementation. Run seeds 0–9 over all six worlds: D4, C8, Q8, Z2^3, S, and R. Evaluate all M1.2 regimes: 4, 8, 16, 24, 32, 48, 56, and 64 observed pairs. Run clean settings at every regime and the established 20% noise settings at regimes 32, 56, and 64. Include seen-pair and held-out-pair results, all status/coverage metrics, per-seed records, and timing/cost.

Also rerun M1's `E_unseen_pairs` suite with the exact `build_heldout_split` generator, seeds, query count, and scoring code used by M1/M4. Preserve the distinction between this held-out operation-pair test and the M1.2 partial-table held-out suite.

The training protocol is fixed: observations enter Store only through the M2.1 episode and post-episode feedback path. Test queries and labels never enter Store or the hypothesis evidence. No law inferred from test queries may influence another test query.

### Near-associative controls

Add non-associative controls derived from both D4 and C8. For every source world seed 0–9 and mutation count `k` in {1, 2, 4}, start with the seeded M1.2 table, choose `k` distinct input-pair keys without replacement using a preregistered control RNG, and replace each output with a uniformly selected different domain value. If a mutation draw leaves the table associative, redraw replacements until the control is non-associative while keeping exactly `k` changed entries. The control RNG seed is `500000 + 1000*seed + 100*source_index + k`, with source_index 0 for D4 and 1 for C8. Generate the mutated table before the M1.2 pair split; cells receive only the resulting training observations, never the mutation count, source-world identity, or table.

Run clean controls at all eight regimes and the 20% noise controls at the established M1.2 noise regimes 32, 56, and 64. Use ten seeds and the same query/split/metric path as the six-world matrix. For each source world, mutation count, regime, and noise condition, report false acceptance (accepted law / control runs with enough eligible evidence), wrong law-backed ANSWERs / law-backed ANSWERs, and wrong law-backed ANSWERs / held-out queries. Report per-seed counts and confidence intervals; false acceptance is descriptive, while wrong-answer rates are compared with the 5% ceiling below. A wrong answer on these controls is an expected risk of finite-evidence induction; it is not presented as proof that an observed fact was wrong.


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
- On R, associativity is rejected and unsupported queries are abstained on.
- There are zero wrong ANSWERs attributed to a law before its clean or noisy evidence threshold is satisfied.
- Seen-pair accuracy and 100% old-task retention remain unchanged from M4 under the same protocol.
- Report the first regime at which the law is accepted for every world, seed, and noise setting. Do not report only a pooled mean.

### Failure

Any of the following is a preregistered failure:

- ASSOCIATIVITY is accepted in R.
- A held-out ANSWER uses the law before the threshold is met, or any ANSWER survives retraction of the law version it depends on.
- Seen-pair accuracy regresses against M4, or old-task retention falls below 100%.
- A world table, world identity, held-out label, answer, or generator-derived signal leaks into any cell or its state.
- Any wrong ANSWER on the six M1.2 worlds is a failure. For near-associative controls, report wrong-answer rates against a preregistered ceiling of 5% among law-backed held-out ANSWERs, pooled separately for each source world and mutation count; a ceiling exceedance is recorded as a control-goal miss, with all per-seed rates shown.

## Controls

1. **Label-shuffled control:** within each training split, shuffle observed result labels with a preregistered seed while preserving pair/query counts. The tissue must not show reliable law acceptance or held-out gains under this control; report its acceptance rate and false-answer rate.
2. **Law-free ablation:** remove the candidate-law tissue and law-conditioned completion path. It should match M4 CCN-µ on the same paired queries.
3. **Noise control:** compare clean and 20% noisy settings. Apply only the fixed support-count resolution rule and 5% violation allowance above. Report unresolved checks, excluded fact keys, acceptance/rejection regime, retractions, held-out coverage and accuracy. Because the allowance may hide real violations in near-associative controls, report their false-acceptance and wrong-answer rates separately from the six M1.2 worlds.

## Engine fit, provenance, and costs

Use the existing typed-packet, double-buffered M2.1 engine and M3 primitives. Keep each cell's instance immutable; all episode state belongs in engine-managed transient state, and learned support/law records enter persistent state only through feedback.

- **En** canonicalizes input facts and preserves engine-stamped provenance.
- **St** stores only received observations, support counts, conflicts and capacity outcomes. It does not generate facts or infer the law.
- **Ev** owns the single declared candidate, tracks its evidence status, evaluates the fixed threshold, and records accept/reject/retract transitions.
- **Cp** receives explicit composition/constraint work items and computes the two sides of each check or finite-domain completion. It contains no built-in law, world table, or answer.
- **In** bundles evidence and check results while preserving per-output lineage.
- **Gt** allows law-backed query work only when the referenced law record is accepted and current; it blocks/revokes work for a retracted version.
- **Mx** performs candidate completion matching under the operation budget. It may return a value only when all surviving completions agree.
- **Rg** applies the fixed operation-cost policy and feedback limits; it does not change the evidence threshold.

A law record must include candidate ID, state, monotonically increasing version, fixed threshold, checked-triple IDs, each side's observed fact IDs and support counts, violation count, and engine-stamped provenance. A law-backed answer proof must carry (1) the exact observed premise fact IDs and their source/tick lineage, (2) the accepted law-record ID and version, and (3) the completion/search trace sufficient to reproduce why all surviving completions agree. Ev verifies that every premise was actually received, that the law version was accepted at the time of inference and has not been retracted, and that the answer's lineage derives from those inputs. Cell-supplied provenance is never trusted.

Charge and report operations for each retrieved fact, each checked triple (including unresolved or violating checks), each composition application, each candidate-value/completion branch, and each provenance/verification step. Report per-tick operations, ticks, packets, drops, peak transient/persistent logical records, wall-clock, and budget exhaustion. Use the M4 per-tick budget of 20,000 operations unless a change is preregistered and justified before execution; do not omit failed or pruned work from cost totals.

For cost expectations, M1.2 Constraint-majority's held-out mean at regime 16 is 268,407 search operations and 83.9 ms across the six worlds; at regime 24 it is 174,500 search operations and 61.8 ms. At 16 pairs, expect M5 to be cheaper than Constraint-majority on cases where the evidence threshold is not reached, because it should stop after evidence checks and perform no completion search; cases that do accept the law are expected to cost more than Constraint-majority due to hypothesis checks, provenance verification and the completion search. At 24 pairs, more cases can reach the threshold, so expect mixed aggregate cost and greater cost than Constraint-majority conditional on law acceptance. Report total and per-query cost at both regimes, split by accepted/rejected/insufficient evidence, against these measured baselines. These are preregistered cost expectations, not measured M5 results.

## Review gate

This document is the complete M5 planning deliverable. Implementation, benchmark execution, threshold changes, or additional candidate laws require review of this plan first.
