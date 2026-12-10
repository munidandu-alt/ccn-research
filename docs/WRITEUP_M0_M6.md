# An Evidence-Gated Cellular Rule Network: Calibrated Rule Checking on Small Finite Algebras (M0–M6)

**Status:** internal research write-up, December 2026. Sections 1–6 and 8–11 take every number from a committed report or CSV on `main` at `ace824a`; the source file is named next to each result. Section 7 (post-M6 cost sprint, added after PR 2 merged) takes its numbers from `DISCOVERY_LOG.md` and `results/perf/`, including one confirmation run on fresh seeds made for this update.

**Naming.** Earlier documents call the system the *Cellular Cognitive Network (CCN)*. That phrase overlaps with established telecom usage (cognitive radio / cognitive cellular networks), so this write-up uses **Evidence-Gated Cellular Rule Network (EGCRN)** for the system as a whole. Code, CSV columns and earlier reports keep the `ccn` / `CCN-µ` identifiers; they refer to the same implementation.

## Abstract

We built a small typed message-passing system of 32 "cells" (eight primitive types) on a deterministic, budgeted, provenance-stamping engine, and tested it on 8-element binary-operation worlds (four groups, a semilattice, and a random non-associative table) from which a learner sees only a subset of the 64 input pairs. Without any law (M4), the network reproduces a frequency lookup table exactly, abstains on all unseen pairs, and costs roughly 50–100× more wall time than that lookup. With a single declared candidate law (associativity) accepted only from training evidence (M5), it produced **0 wrong law-backed answers** across six worlds and ten seeds, never accepted the law on the random world, kept a Monte Carlo random-table false-acceptance upper bound at or below **0.025%**, and matched a solver that is *given* associativity from 32 observed pairs onward. It also failed two preregistered criteria (one pending seed per world at 24 pairs; 2 wrong answers in one noisy, partly detectable mutation stratum) and exhausted its search budget on 13/32 held-out queries in the semilattice. Extending to a 21-law candidate grammar (M6), the preregistered per-law calibration **failed** its family-wise error gate against structured near-law nulls (19/704 conditions, maximum 2.15% vs a 1% limit). A disclosed post-hoc cross-law recalibration passed on held-out seeds, but raised thresholds so far that associativity is accepted in at most 82.5% of complete group tables and commutativity only with all 64 pairs observed. A bounded post-M6 cost sprint made the exact completion search cheaper, cutting budget exhaustion by 89% on 1.27 million queries from untouched seeds with every other prediction unchanged, but total cost fell only about 1.04× because evidence checking dominates, and splitting the search across cells tied a flat thread pool (1.00×). We therefore claim an **evidence-gated verifier with calibrated false acceptance on a declared grammar and declared null families**, and nothing more: no law discovery, no "zero-hallucination" guarantee, and no measured advantage from the cellular decomposition.

## 1. Question and design rules

The original motivation was a cell-based alternative to monolithic neural models: many small typed processors exchanging explicit messages, with abstention as a first-class outcome. The project narrowed this to a falsifiable question:

> Can a network of typed cells decide, from observed examples alone, when a structural law holds, and use it to answer unseen inputs, with a measured and bounded rate of wrong answers?

The project's rules (`docs/RESEARCH_CONSTITUTION.md`) shaped every milestone: identical training data and order for every comparator; strong independent baselines including ones *given* the law; accuracy, coverage, cost, memory and retention reported separately; thresholds and failure criteria written down before runs; failures reported rather than thresholds changed. Each step was independently re-run and reviewed before merge, with particular attention to the harness or a cell silently doing the reasoning, benchmark-specific code in primitives, saturated tests, and provenance forgery.

## 2. Worlds and baselines (M0–M1.2)

**M0/M1 relation world** (`experiments/world.py`, `experiments/experiment_001.py`). A hidden D4 composition over eight relation names, randomly relabelled per seed. Suites cover unseen entities, chains of 2–8 relations, distractor edges, 0–20% label noise, and held-out operation pairs.

**M1.2 algebra worlds** (`experiments/worlds_m12.py`, `docs/M12.md`). Six 8×8 tables, each randomly relabelled per seed: D4, C8, Q8, Z2³ (groups), S = `min` (an associative, non-group semilattice) and R (a uniformly random table rejected until non-associative). A learner observes `r` of the 64 pairs (regimes 4, 8, 16, 24, 32, 48, 56, 64), each 16 times, optionally with 20% label noise at r32/56/64, and is queried on the held-out pairs. Ten seeds per condition.

**Baselines.** Frequency (majority lookup), Neural (MLP, hidden size 16/32/64), Constraint-no-law (bounded search with no law), Constraint-majority and Constraint-strict (bounded search that *assumes* associativity), plus EWC-online and replay variants for continual learning.

**What the baselines showed** (`results/m12_summary.csv`, 10 seeds, clean, held-out accuracy at r16):

| World | Frequency | Neural | Constraint-no-law | Constraint-majority (given associativity) |
|---|---:|---:|---:|---:|
| D4 | 0.000 | 0.006 | 0.000 | 1.000 |
| C8 | 0.000 | 0.002 | 0.000 | 1.000 |
| Q8 | 0.000 | 0.004 | 0.000 | 0.967 |
| Z2³ | 0.000 | 0.002 | 0.000 | 0.933 |
| S | 0.000 | 0.487 | 0.000 | 0.035 |
| R | 0.000 | 0.102 | 0.000 | 0.000 |

The neural baseline is at or below the 12.5% chance level on all four groups. A solver that is told the law fills the group tables from a quarter of the entries. That gap defined the target: the interesting step is not *applying* associativity but deciding *from evidence* whether it applies. Constraint-majority is therefore an upper reference that has a prior the cellular system is not given.

## 3. Engine and primitives (M2–M3)

**Engine (M2/M2.1, `ccn/engine.py`, `docs/architecture/ccn-v1.md`).** Synchronous, double-buffered ticks; sparse typed packets on declared routes; a per-tick operation budget; stateless cells whose transient and persistent state is owned by the engine as immutable snapshots. The engine (not the cell) stamps every emitted packet's source, tick, emission index and per-output lineage, keeps a bounded causal log including every dropped packet, and propagates an `episode_incomplete` flag that blocks clean answers after any drop or timeout. Review rounds fixed, among others: a permanent stall after `MAX_TICKS`, mailbox-overflow livelock, within-tick order dependence, and unlogged drops of budget-deferred packets.

**Primitives (M3, `ccn/primitives/`).** Encode, Match, Store, Integrate, Compose, Evaluate, Gate, Regulate (En, Mx, St, In, Cp, Ev, Gt, Rg), allocated 2/4/8/4/6/4/3/1 in the 32-cell CCN-µ. Ev emits `ANSWER` only for a single candidate whose engine-stamped lineage traces to Cp and whose every premise Ev actually received; otherwise `AMBIGUOUS`, `INCONSISTENT`, `UNKNOWN`, or `BUDGET_EXHAUSTED` (`docs/M3_BATCH2.md`). The review of M3 batch 3 found a provenance-laundering hole (a rogue composition relayed by Gt alongside a genuine Cp packet inherited Cp lineage), which was fixed with per-output lineage before merge. Primitive modules may not import benchmark code; a test enforces this.

## 4. M4: the cellular network without a law

Source: `docs/M4_REPORT.md`, `results/m4_step2*.csv`, `results/m4_m1_suites*.csv`, `results/m4_continual*.csv`.

M4 wired the 32 cells into CCN-µ and ran the full M1.2 matrix (6 worlds × 10 seeds × 8 regimes + noise; 6,600 model rows) and the D4 relation suites.

- **Seen pairs:** CCN-µ matched Frequency on 660/660 settings, including 20% noise.
- **Unseen pairs:** CCN-µ abstained in all 540 settings (held-out accuracy and coverage 0.000), as it should with no law.
- **Continual learning:** 100% old-task retention in 60/60 world/seed cases; Neural-32 retained 36.88%.
- **Cost:** about 48.6× Frequency's evaluation wall time on the pair matrix and about 98× on the chain suite (5.65 ms vs 0.057 ms per query).

The report is explicit about what this is: *Store majority lookup plus verified plumbing*. Ablating Cp, Mx, Gt or In leaves single-pair accuracy unchanged by design. The chain and distractor suites are saturated (all 64 predicate pairs are in training, every model scores 1.000), and path-finding is done by harness code, so those scores say nothing about the network's reasoning. M4 discovers nothing.

## 5. M5: accepting one declared law from evidence

Sources: `docs/M5_PLAN.md` (preregistration), `docs/M5_REPORT.md`, `results/m5_*.csv`.

### 5.1 Preregistered rule

A check for associativity is a triple `(a,b,c)` whose four facts `(a,b)`, `(b,c)`, `(f(a,b),c)`, `(a,f(b,c))` are all observed and resolved. Checks whose outcome is fixed by the two premise facts are excluded. Independent checks are chosen greedily in lexicographic order with pairwise-disjoint key sets, without looking at whether they pass.

- **Clean:** accept when there are at least 3 independent eligible checks and zero violations among all eligible checks.
- **20% noise:** at least 20 eligible checks, violations at most `floor(0.05·N)`, and at least 3 zero-violation independent checks; facts in violating checks are excluded from completion.
- `REJECTED`, `INCONSISTENT` and `RETRACTED` are terminal for the run: a law that was contradicted can never be re-accepted.
- Before acceptance, unseen pairs get `UNKNOWN`. After acceptance, an answer requires that every surviving completion agrees, with a proof naming premise fact IDs, the law record version and the search trace, verified by Ev.
- **Null gate:** ≥2,000 random non-associative tables per condition; the 95% table-cluster-bootstrap upper bound on false acceptance must be ≤1% in every condition.
- **Controls:** label shuffle; D4/C8 tables with k ∈ {1,2,4} mutated entries, compared paired against Constraint-majority; R must never be accepted.

### 5.2 Results

| Criterion | Outcome |
|---|---|
| Wrong law-backed held-out answers, six worlds, all regimes and noise | **0** |
| Associativity accepted on R | **Never** (rejected by r24 clean, r32 noisy) |
| Random-table null, 95% upper bound | **PASS**, maximum 0.025% (2 / 20,000 at r16 clean) |
| Label-shuffle control | 0 acceptances, 0 held-out answers |
| Accuracy within 5 pp of Constraint-majority | **FAIL** at r24 clean for D4, C8, Q8 (0.900 vs 1.000); pass at r32+ |
| Near-associative mutations: M5 wrong ≤ Constraint-majority wrong per stratum | **FAIL** in 1 of 103 strata (D4, k=2, detectable, r32, 20% noise: 2 vs 0) |
| Continual retention | 100% in 60/60 cases |

The r24 shortfall is one PENDING seed per world (fewer than three independent checks), i.e. safe abstention where the prior-given solver answers. The noisy failure is a real weakness of the 5% allowance: in two seeds one mutated key produced one violation (allowed by `floor(0.05·N)=1`), the second mutated key was unobserved, and completion answered it wrongly. On untouched (undetectable) mutations, M5 makes the same inductive errors as Constraint-majority; acceptance is a bet about unseen entries, not a proof.

**Cost.** On paired accepted cases at r24, M5 used 13,695.6 operations per query versus 3,805.1 for Constraint-majority (about 3.6×), and about 6.4 ms vs 1.7 ms. Pending cases are cheaper than Constraint-majority because they stop before search. On S at r32 (seed 0, clean), 13/32 held-out queries ended `BUDGET_EXHAUSTED`; propagation-first pruning was not implemented at the time (see §7). "Operations" are engine-counted graph operations, not FLOPs.

## 6. M6: a 21-law grammar and calibration against structured near-laws

Sources: `docs/M6_PLAN.md`, `docs/M6_CALIBRATION.md` (v1), `docs/M6_CALIBRATION_V2.md` (v2), `docs/M6_REPORT.md`, `results/m6_calibration*/`, `results/m6_true_law_availability.csv`.

### 6.1 Preregistered plan

M6 framed the task as **selection among a fixed grammar**, not invention: associativity, commutativity, two-sided identity (8 parameters), idempotence, left/right projection and constant (8 parameters), 21 candidates per run. A uniform-null Bonferroni bound (`21·(1/8)^k ≤ 0.01`) gives k = 4, but structured near-laws break that bound (non-abelian D4/Q8 pass about 57% of commutativity checks). The plan therefore required a per-law threshold `k_L` calibrated on structured nulls (near-projections, near-constants, near-idempotents, groups with one changed entry, relabellings) with seeds disjoint from the benchmark: 10,000 detectable runs per law/source/condition (cap 400,000 attempts), per-law one-sided 95% Clopper–Pearson upper bound ≤ 0.01/21 ≈ 0.0476%, and a family-wise gate of ≤ 1% for every source/condition. A run is "detectable" for a law only if one of that law's checks reads a changed key at its changed value; untouched changes are reported separately as inductive risk.

### 6.2 v1: preregistered calibration failed

v1 (49 min on 23 workers, seeds from 12,000) selected `k_L` = 9 for associativity, 10 for commutativity and the floor 4 for all others. Per-law bounds passed (max 0.030%), but the **family-wise gate failed: 19/704 conditions above 1%, maximum 2.15%**. Each law had been calibrated only on its own sources; on other structured sources, near-projections and near-idempotents were accepted as associativity and projections as identity. Benchmark seeds were not opened.

### 6.3 v2: disclosed post-hoc amendment

The v2 amendment was registered after seeing the v1 failure and is labelled post-hoc throughout. It calibrates every candidate on every structured source where that law is false (selection seeds from 1,000,000) and tests the family gate on fresh held-out seeds (2,000,000–2,009,999). It was declared the last amendment: if it failed, M6 failed.

- Frozen thresholds: associativity 15, commutativity 24, identity 8–9, idempotence 4, projection 5, constant 5.
- Per-law maximum upper bound **0.047430%** vs limit 0.047619%.
- **Held-out family gate: 704/704 PASS**, maximum 0.118%; 61 detectable false accepts in 7,040,000 detectable trials.

### 6.4 The cost of calibration: true laws are rarely accepted

On 1,000 fresh seeds per world (5,000,000–5,000,999), with the frozen v2 thresholds:

| True law | r32 | r56 | r64 (complete table) |
|---|---:|---:|---:|
| Associativity, groups | 0.0% | 0.0–1.6% | 69.1–82.5% |
| Associativity, S | 0.0% | 0.5% | 12.0% |
| Commutativity (C8, Z2³, S) | 0.0% | 2.4% | 100% |
| Identity (groups) | 53.5% | 100% | 100% |
| Idempotence (S) | 64.8% | 99.8% | 100% |

Associativity is not reliably accepted at any coverage: a complete 8×8 table yields only 14.1–15.4 greedy independent checks on average, around the calibrated `k_L=15`. Inductive risk remains substantial for the simple laws: untouched mutations led to acceptance in 46.6% of undetectable projection runs and 46.6% of constant runs, and 14.6% of held-out family attempts were untouched acceptances.

### 6.5 What was not done

The M6 cellular tissue and benchmark (plan Steps 3–5) were not built, because the calibrated thresholds leave almost nothing for the network to accept below full coverage. Benchmark seeds 0–9 remain unopened. The planned comparison of the cellular network against a flat (non-cellular) implementation of the same grammar was never run.

## 7. Post-M6 cost sprint

Sources: `DISCOVERY_LOG.md` (preregistration, every cycle, results), `results/perf/`, merged in PR 2.

### 7.1 Rules

A bounded sprint of at most 10 cycles, registered before any code change, with tests, harnesses, worlds and metrics read-only and no change to what any primitive accepts, emits or proves. The measured model is M5 CCN-µ at its 20,000-operation budget on the full M5 Step 4 case grid (198 cases and 12,672 queries per seed). Muni locked the invariant in advance:

- **I1** every query that was not `BUDGET_EXHAUSTED` before keeps an identical prediction (checked as a SHA-256 over all such predictions and row by row);
- **I2** a `BUDGET_EXHAUSTED` query may only stay so or become exactly the output of Constraint-majority run with an effectively unbounded budget (`cm_exact`) on the same evidence;
- **I3** zero wrong answers.

A cellular hypothesis was registered with a **2× kill rule**: splitting the candidate values of an exhausting search across child cells with budget slices must beat a flat thread pool running the identical split by at least 2× on resolved queries, total operations or critical-path operations, otherwise the cellular claim is dropped.

### 7.2 What changed

Six cycles were run on development seeds 0–9 (log in `DISCOVERY_LOG.md`). Two were kept and ship on `main`: Cp's associative completion re-checks only the triples affected by a changed key instead of sweeping all 512 (cycle 2), and stops its candidate loop once a second value is supported, because two supported values already mean `AMBIGUOUS` (cycle 3). Two cycles broke I1 on development seeds and were reverted (one-shot full propagation; one-sided generalized propagation). Cycle 6, a search-order tie-break, passed on development seeds but changed 15 correct answers into `BUDGET_EXHAUSTED` on the held-out seeds 100–119 and was reverted after the fact.

### 7.3 Results

| Seed set | Queries | `BUDGET_EXHAUSTED` before → after | I1 changed | I2 | I3 wrong |
|---|---:|---:|---:|---:|---:|
| Development 0–9 | 126,720 | 343 → 34 | 0 | 0 | 0 |
| Held-out 100–119 (used to reject cycle 6) | 253,440 | 847 → 87 | 0 | 0 | 0 |
| **Untouched 7,000,000–7,000,099** | **1,267,200** | **5,009 → 555** | **0** | **0** | **0** |

**Contamination disclosure.** The held-out seeds 100–119 were used to choose between cycle 3 and cycle 6, so their result is not a clean confirmation. After PR 2 merged, a fresh range, 7,000,000–7,000,099, was checked against every seed range used anywhere in the repository and recorded in `DISCOVERY_LOG.md` (commit `73cf696`) before anything ran on it. Both the pre-sprint state (`ace824a`) and the merged state (`b81af86`) were run once with unchanged code, and the result was accepted as it came out. On that run, the non-exhausted predictions are hash-identical (`daced6b1…`), and all 4,454 resolved queries (4,023 `AMBIGUOUS`, 431 `ANSWER`) equal `cm_exact`. Every resolved answer on an uncontrolled case equals ground truth. One resolved answer on a k=4 mutation control differs from the mutated table but equals `cm_exact`, which is the same inductive error the associativity-given solver makes on an undetectable mutation (§6.4). Unlike the earlier seed sets, 239 of the baseline exhaustions here are in group worlds at r16 (106 remain); the rest are in S. Constraint-majority at its own 20,000-operation budget exhausts on 4,482 of the 5,009 queries. (This run used an import-only PyTorch stub because the container could not install PyTorch; a rerun of seed 100 with the stub matched the archived records field for field. The registration documents the check.)

**Cost did not fall materially.** On accepted held-out queries that are not exhausted in either state, mean operations drop only from 17,938 to 17,174 per query (**1.045×**), and total grid operations rise 0.7% because resolved queries now count their full cost. Cp's search is about 6% of M5's operations. On an accepted query, about 90% of the cost is Ev and In accounting for evidence: they charge per byte of evidence record, and Gt relays each fact twice. That is the cost of the evidence-gated verification path itself, which the sprint's rules did not allow it to change.

**Cell splitting: claim dropped under the 2× rule.** On held-out seeds 100–119, at equal total work, the cell version and the flat thread pool resolved the same 91 of 847 exhausted queries, with total operations within 9 and critical-path operations within 2 of each other (cell/flat ratio 1.00 on all three metrics). Both shorten the critical path about 3.6× against a single pooled search, but they resolve far fewer queries (91 vs 760), because fixed slices cannot reuse budget left over by easy candidates. That is ordinary parallelism, not a property of cells, so the cellular splitting claim is reported as **not supported**.

### 7.4 Lessons

Exact-search engineering inside one primitive removed most budget exhaustion without touching any other prediction. Search heuristics near a hard budget edge can pass on development seeds and fail on held-out seeds (cycle 6). Any cost reduction that matters has to come from the verification path, which is a design decision with its own preregistration.

## 8. What these results support

1. **An evidence-gated verifier with calibrated false acceptance.** For one declared law against random tables (M5), and for a 21-law grammar against the declared structured null families (M6 v2, post-hoc), false acceptance on *detectable* cases is bounded by preregistered or disclosed Monte Carlo procedures, with engine-verified proofs and terminal retraction.
2. **Abstention is cheap to get and expensive to remove.** Every reliability gain came from refusing to answer; the price is coverage (M6) or compute (M4/M5).
3. **Structured near-laws, not random tables, are the hard null.** The M5 three-check rule passed a random-table null with a ~40× margin, yet M6 v1 showed that per-law thresholds do not control cross-law acceptance on structured sources.

## 9. What these results do not support

- **Not discovery.** Candidate laws are supplied; M5 verifies one, M6 calibrates checks for 21. Nothing outside the grammar can be proposed.
- **Not zero-hallucination.** Undetectable mutations are accepted at the rates in §6.4, and the noisy 5% allowance produced wrong answers in M5. A calibrated bound covers detectable cases under declared nulls only.
- **No cellular advantage.** The same evidence rule could run as a single function. The one direct comparison with a flat equivalent, splitting an exhausting search across child cells versus a thread pool with the same split (§7.3), tied at 1.00× and was dropped under the preregistered 2× rule. The other measured costs are overheads (≈50–100× Frequency in M4, ≈3.6× Constraint-majority in M5, essentially unchanged after the cost sprint).
- **Untested hypotheses.** Robustness to individual cell failure and cheaper retraction when evidence changes are plausible properties of a cellular decomposition. Neither has been measured. Lower parallel depth was measured only for candidate splitting, where a flat thread pool matched it exactly.
- **Small, synthetic scope.** 8-element tables, one operation, 10 benchmark seeds per condition.

## 10. Related work and positioning

**Cellular automata and neural cellular automata.** Von Neumann's self-reproducing automata [1] and later neural CA that learn local update rules for growth and regeneration [2] use homogeneous cells on a grid with a shared rule. EGCRN cells are heterogeneous, typed, wired on a declared graph, and do not learn their update rule; the resemblance is only "many local processors".

**Graph neural networks and message passing.** Message-passing neural networks [3] and the graph-network framework [4] exchange learned vector messages over a graph and are trained end-to-end. EGCRN messages are discrete typed packets with engine-stamped provenance, a fixed operation budget, and explicit abstention states; there is no gradient training. It is closer to a dataflow program than to a GNN.

**Logic programming, SMT and inductive logic programming.** Datalog-style deductive databases [5] and SMT solvers such as Z3 [6] are the natural tools for checking a law against facts and completing a table under it; M1.2's Constraint baselines play this role, and the M5/M6 checking could be expressed directly in either. Finite model builders such as Mace4 [7] search for tables satisfying equational axioms. Inductive logic programming learns rules from examples; Popper [8] learns from failures by turning counterexamples into constraints on the hypothesis space, which is close in spirit to EGCRN's terminal rejection on a counterexample. Dynamic invariant detectors such as Daikon [9] propose likely invariants from execution traces with a fixed grammar and a statistical confidence test, which is the closest analogue to M6's grammar-plus-threshold design. EGCRN adds nothing to these methods' expressive power; its contribution, if any, is the explicit multiple-testing calibration against structured near-miss nulls and the separation of detectable error from inductive risk.

**Evolutionary and LLM-guided program search.** Genetic programming [10], quality-diversity search such as MAP-Elites [11], and LLM-guided evolutionary search such as FunSearch [12] and AlphaEvolve [13] propose candidate programs and keep those an automatic evaluator scores well. They can produce genuinely new candidates; EGCRN cannot. Their evaluators are task scores rather than calibrated acceptance tests, so a calibrated verifier of the kind tested here is one possible component for such a loop, not a competitor. Large collaborative efforts such as the Equational Theories Project [14] map implications between magma laws with ATPs and finite counterexamples, a much broader setting than the 21 laws here.

**Statistics and selective prediction.** The thresholds use exact one-sided Clopper–Pearson bounds [15] with a Bonferroni-style family split. Answering only above a confidence threshold is the classical reject option [16]; EGCRN applies it at the level of law acceptance rather than individual predictions. The continual-learning comparison uses EWC [17] as a baseline.

## 11. Next steps

1. **Evidence-checking cost** (M7 candidate): about 90% of an accepted query's operations are Ev/In evidence accounting (§7.3). Measure that path against direct checkers, including a Z3 baseline, before changing it, with a preregistered invariant like the one in §7.1.
2. **Test the remaining cellular hypotheses directly** against a flat baseline with the same evidence rule: cost of retraction and robustness to cell failure, with a preregistered 2× kill criterion. Candidate splitting already tied (§7.3); a new claim needs a mechanism a flat program cannot copy.
3. **A real-data check**, e.g. invariant mining on a public log dataset against Daikon/Popper-style comparators, reusing the calibration method rather than the algebra worlds.

## References

1. J. von Neumann. *Theory of Self-Reproducing Automata*. A. W. Burks (ed.), University of Illinois Press, 1966.
2. A. Mordvintsev, E. Randazzo, E. Niklasson, M. Levin. "Growing Neural Cellular Automata." *Distill*, 2020. https://distill.pub/2020/growing-ca
3. J. Gilmer, S. S. Schoenholz, P. F. Riley, O. Vinyals, G. E. Dahl. "Neural Message Passing for Quantum Chemistry." *ICML*, 2017. arXiv:1704.01212.
4. P. W. Battaglia et al. "Relational inductive biases, deep learning, and graph networks." arXiv:1806.01261, 2018.
5. S. Abiteboul, R. Hull, V. Vianu. *Foundations of Databases*. Addison-Wesley, 1995.
6. L. de Moura, N. Bjørner. "Z3: An Efficient SMT Solver." *TACAS*, LNCS 4963, 2008.
7. W. McCune. "Mace4 Reference Manual and Guide." Argonne National Laboratory, ANL/MCS-TM-264, 2003. arXiv:cs/0310055.
8. A. Cropper, R. Morel. "Learning programs by learning from failures." *Machine Learning* 110, 2021. doi:10.1007/s10994-020-05934-z. arXiv:2005.02259.
9. M. D. Ernst, J. H. Perkins, P. J. Guo, S. McCamant, C. Pacheco, M. S. Tschantz, C. Xiao. "The Daikon system for dynamic detection of likely invariants." *Science of Computer Programming* 69(1–3), 2007.
10. J. R. Koza. *Genetic Programming: On the Programming of Computers by Means of Natural Selection*. MIT Press, 1992.
11. J.-B. Mouret, J. Clune. "Illuminating search spaces by mapping elites." arXiv:1504.04909, 2015.
12. B. Romera-Paredes et al. "Mathematical discoveries from program search with large language models." *Nature* 625, 468–475, 2024. doi:10.1038/s41586-023-06924-6.
13. A. Novikov et al. "AlphaEvolve: A coding agent for scientific and algorithmic discovery." arXiv:2506.13131, 2025.
14. Equational Theories Project contributors. "The Equational Theories Project: Advancing Collaborative Mathematical Research at Scale." arXiv:2512.07087, 2025.
15. C. J. Clopper, E. S. Pearson. "The use of confidence or fiducial limits illustrated in the case of the binomial." *Biometrika* 26(4), 404–413, 1934.
16. C. K. Chow. "On optimum recognition error and reject tradeoff." *IEEE Transactions on Information Theory* 16(1), 41–46, 1970.
17. J. Kirkpatrick et al. "Overcoming catastrophic forgetting in neural networks." *PNAS* 114(13), 3521–3526, 2017.
