# M5 Plan: Associativity Hypothesis Tissue

**Status:** proposal for independent review; no M5 implementation or benchmark run is authorized by this plan.

## Objective and scientific claim

M5 adds a small hypothesis tissue to CCN-µ. It receives only training observations delivered through the existing episode/feedback path, tests a declared candidate law against those observations, and may use the law to answer an unseen operation pair only after the acceptance threshold below is met. It must not read a generated world table, world identity, held-out labels, or an answer-bearing oracle.

The narrow claim under test is: *from observed operation facts, the network can distinguish evidence consistent with associativity from evidence that violates associativity, and can then use an accepted associativity constraint to make a uniquely determined held-out prediction.* Merely accepting a prior or relaying a composition is not evidence for this claim.

## Pre-registered hypothesis space and decision rule

### Candidate laws

The supplied hypothesis space contains exactly one candidate law:

- **ASSOCIATIVITY:** for all domain values a, b, c: `f(f(a,b),c) = f(a,f(b,c))`.

The other state is **NO_ACCEPTED_LAW**. There are no supplied identity, inverse, cancellation, commutativity, group, cyclicity, or world-specific laws. Associativity is a declared structural prior, analogous to Constraint-majority's prior, and every report must identify it as such. A hypothesis tissue ablation receives no candidate law.

### Evidence unit, statistical threshold, and availability

A candidate check uses one distinct ordered triple `(a,b,c)` and the four facts `f(a,b)`, `f(b,c)`, `f(f(a,b),c)`, and `f(a,f(b,c))`. A check is eligible only when all four fact keys are observed and resolved, and the four fact keys are distinct. Clean-run resolution means an observed value. In the 20% noise runs, each key must have a unique support-count majority of at least 8 of 16 observations and a margin of at least 3 over the runner-up. Ties and weaker margins are unresolved. Duplicate triples count once.

For the false-acceptance calculation, a check with four distinct fact keys compares two fresh independent uniform table entries under the null of a uniformly random 8-by-8 operation table. Its probability of agreement is `1/8`. Require **three independent checks**: all twelve fact keys must be pairwise disjoint across the checks, and the greedy selection order is lexicographic by `(a,b,c)` and fixed in advance. Under this random-table null, the three checks all agreeing has probability `(1/8)^3 = 1/512 = 0.1953%`. For a conservative conditioning bound, a fixed distinct-input triple agrees in a uniform random table with probability `39/256` by exact enumeration of the 64 intermediate-value pairs; hence the probability the table is non-associative is at least `217/256`. The conditional pass bound is therefore at most `(1/512)/(217/256) = 1/434 = 0.2305%`, below 1%. This is a declared null-model calculation, not a universal guarantee for every non-associative operation. R is an explicit empirical rejection gate in addition to this calculation.

For **clean data**, accept ASSOCIATIVITY only if at least three independent checks are available and every eligible check has zero violations. A violation rejects the candidate for the current evidence version. For **20% noise**, require at least 20 eligible checks, at least three independent checks, all three with zero violations, and a violation rate no greater than 5% across all eligible checks (at most `floor(0.05 * N)` violations for `N` checks). The per-fact majority rule above is fixed. Under an iid 20% corruption approximation, a resolved pair's majority can be wrong only if at least 9 of its 16 repetitions are corrupted; `P[Binomial(16,0.2) >= 9] = 0.001476`. A union bound across a four-fact check is 0.005904, so the 5% violation allowance is about 8.5 times that per-check bound. The benchmark's fixed-size corruption sampling is not iid; report its actual acceptance and violation counts rather than treating this approximation as measured noise performance. Do not change these thresholds after viewing results.

The table reports the eligible check counts from the actual M1.2 split for every world and seeds 0–9. Each value is mean [minimum, maximum] across those 60 world/seed cases. “Independent” is the count from the fixed lexicographic greedy selection of pairwise-disjoint fact-key quartets; it is a conservative available subset, not a maximum packing. The noise columns use the existing 20% observation generator and majority-resolution rule.

| Observed pairs | Clean eligible checks | Clean independent checks | 20% noise eligible checks | 20% noise independent checks |
| ---: | ---: | ---: | ---: | ---: |
| 4 | 0 [0, 0] | 0 [0, 0] | — | — |
| 8 | 0 [0, 0] | 0 [0, 0] | — | — |
| 16 | 0.83 [0, 4] | 0.63 [0, 2] | — | — |
| 32 | 18.12 [0, 35] | 3.53 [0, 5] | 18.12 [0, 35] | 3.53 [0, 5] |
| 56 | 167.02 [0, 248] | 8.02 [0, 12] | 165.98 [0, 248] | 8.02 [0, 12] |
| 64 | 286.57 [0, 440] | 9.42 [0, 13] | 284.37 [0, 440] | 9.43 [0, 13] |

At 16 pairs, no case reaches three independent checks, so M5 cannot accept the law or answer unseen pairs there. At 32 clean pairs, all 10 seeds in each of D4, C8, Q8, Z2^3, and R have at least three independent checks; in the 20% noise setting, only 30 of those 50 cases also reach 20 eligible checks. At 56 and 64 pairs, all 50 cases in those five worlds reach both count thresholds. S has no eligible four-distinct-key checks at any of these regimes under this conservative independence rule; it remains UNKNOWN on unseen pairs unless an independently checkable evidence pattern becomes available. Report these limits rather than relaxing the check definition.

A later eligible check that violates an accepted law retracts it immediately: increment the law-record version, mark the previous version RETRACTED, and block further law-backed inference. Any current or cached answer whose proof cites that version is invalidated and becomes INCONSISTENT if the counterevidence conflicts with its premises, otherwise UNKNOWN; it must never remain a confident ANSWER. Previously emitted answers remain in the audit log with a retraction event. Inferred values are not fed back as observed facts and cannot count as evidence for accepting or re-accepting the law.
### Applying an accepted law

Before acceptance, the tissue may answer observed pairs from Store but must abstain on unsupported pairs. After acceptance, the solver may search finite-domain completions consistent with (a) observed facts and their support status and (b) the accepted associativity constraint. It may return ANSWER for an unseen pair only if every surviving completion gives the same value and the evidence meets the same noise-resolution rule. Multiple values yield AMBIGUOUS; no consistent completion yields INCONSISTENT; budget cutoff yields BUDGET_EXHAUSTED; no accepted law yields UNKNOWN. Report solver work and completion counts. The law acceptance itself does not guarantee a unique answer.

## Benchmark tasks

Use the exact M1.2 data generator, splits, repetition, noise injection, and metric implementation. Run seeds 0–9 over all six worlds: D4, C8, Q8, Z2^3, S, and R. Evaluate all M1.2 regimes: 4, 8, 16, 24, 32, 48, 56, and 64 observed pairs. Run clean settings at every regime and the established 20% noise settings at regimes 32, 56, and 64. Include seen-pair and held-out-pair results, all status/coverage metrics, per-seed records, and timing/cost.

Also rerun M1's `E_unseen_pairs` suite with the exact `build_heldout_split` generator, seeds, query count, and scoring code used by M1/M4. Preserve the distinction between this held-out operation-pair test and the M1.2 partial-table held-out suite.

The training protocol is fixed: observations enter Store only through the M2.1 episode and post-episode feedback path. Test queries and labels never enter Store or the hypothesis evidence. No law inferred from test queries may influence another test query.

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

- On D4, C8, Q8, and Z2^3, held-out accuracy approaches Constraint-majority at regimes where the preregistered evidence threshold is attainable (32+ clean pairs; for 20% noise, only cases with at least 20 eligible checks and three independent checks). At 16 pairs the measured evidence is insufficient, so UNKNOWN is the expected outcome. Report per-world, per-regime gaps and coverage; high accuracy obtained by abstaining does not count as matching.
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
- The system is worse than M4's baseline behavior because it confidently answers unsupported queries incorrectly. Report failures even if aggregate accuracy otherwise improves.

## Controls

1. **Label-shuffled control:** within each training split, shuffle observed result labels with a preregistered seed while preserving pair/query counts. The tissue must not show reliable law acceptance or held-out gains under this control; report its acceptance rate and false-answer rate.
2. **Law-free ablation:** remove the candidate-law tissue and law-conditioned completion path. It should match M4 CCN-µ on the same paired queries.
3. **Noise control:** compare clean and 20% noisy settings. Only the fixed support-count resolution rule and 5% violation allowance above may filter noisy facts. Report unresolved checked triples, acceptance/rejection regime, retractions, held-out coverage and accuracy. Do not lower the threshold or relax support margins after seeing noise results.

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

## Review gate

This document is the complete M5 planning deliverable. Implementation, benchmark execution, threshold changes, or additional candidate laws require review of this plan first.
