# Perf sprint discovery log (`perf/ccn-cost-reduction`)

Bounded cost-reduction sprint after the M6 merge. Base commit: `ace824a` (main, M6 merged).
At most 10 cycles. Every cycle is logged below with hypothesis, change, measured delta and
whether it was kept or reverted, including failures.

## 0. Preregistration (written before cycle 1)

Registered 2026-12-10, before any change to `ccn/` or `experiments/m5_network.py`.

### Scope and read-only material

- Existing tests (`tests/`), benchmark harnesses (`experiments/experiment_00*.py`,
  `merge_m5_step4.py`), world generators and all evaluation metrics are read-only.
  New tests may be added for new code; no existing test is edited, skipped or removed.
- No semantic change to primitives: a primitive may compute the same outputs more cheaply,
  but its accepted inputs, emitted kinds, proof format and Ev's verification rules stay as
  they are. Operation charging rules (`charge()` per triple check / search node, engine
  per-tick budget of 20,000) are not changed; ops fall only because less work is done.
- Measured model: M5 CCN-µ, operation budget 20,000, on the full M5 Step 4 M1.2 case grid
  (6 worlds x 8 regimes, noise 0.2 at r32/56/64, label-shuffled control, D4/C8 exact-k
  mutation controls k=1,2,4): 198 cases and 12,672 queries per seed (seen suite then
  held-out suite on the same model instance, as in `experiment_005_m5`).
- Harness: `experiments/perf_sprint.py` (new, additive). It records every query's M5
  prediction, operations, ticks, packets and wall time, the paired Constraint-majority
  (20,000 ops) prediction, and for each M5 `BUDGET_EXHAUSTED` query an exact
  Constraint-majority reference (`cm_exact`, same evidence, 50,000,000-op budget).

### Seeds

- Development seeds (used freely during cycles): **0–9** (the M5 Step 4 seeds, already opened).
- Held-out seeds (never run during cycles; run once for final verification): **100–119**.
  The post-M6 baseline on held-out seeds is computed at final verification from commit
  `ace824a`, which is frozen, so this does not leak anything into the cycles.

### Locked invariant (from Muni, 2026-12-10)

- **I1** Every M5 query that is not `BUDGET_EXHAUSTED` at baseline keeps an identical
  (status, value) prediction. Checked as a SHA-256 over sorted (query id, prediction)
  pairs (`invariant_hash`) and row by row.
- **I2** A baseline `BUDGET_EXHAUSTED` query may only stay `BUDGET_EXHAUSTED` or become
  exactly the Constraint-majority output on the same evidence. Interpretation registered
  here: "Constraint-majority output" is `cm_exact` (Constraint-majority with an
  effectively unbounded budget), because at 20,000 ops Constraint-majority itself is
  `BUDGET_EXHAUSTED` on most of these queries. `AMBIGUOUS` counts as a valid target when
  `cm_exact` is `AMBIGUOUS`.
- **I3** Zero wrong answers: no new `ANSWER` may differ from `cm_exact` or, on
  uncontrolled (`control=none`) cases, from the ground-truth table.

Any I1–I3 violation on dev seeds reverts the cycle. Any violation on held-out seeds is
reported as a failure of the sprint.

### Baseline on development seeds (commit `ace824a`)

| Metric | Value |
| --- | --- |
| Queries | 126,720 (1,980 cases) |
| `invariant_hash` (non-BE rows) | `fbd9696c06815b2eb3ff75f1ff1e7ac13538046acfb0175e9ef0b9678541c53f` |
| M5 `BUDGET_EXHAUSTED` queries | 343 (all world S: r24 143, r32 176, r48 22, r56 2) |
| `cm_exact` on those 343 | 321 `AMBIGUOUS`, 22 `ANSWER` |
| Constraint-majority (20k) on those 343 | 295 `BUDGET_EXHAUSTED`, 43 `AMBIGUOUS`, 5 `ANSWER` |
| S / r32 / seed 0 / clean held-out | 18 ANSWER, 13 BUDGET_EXHAUSTED, 1 AMBIGUOUS (matches M5 report) |
| Mean M5 ops per held-out query, law ACCEPTED (8,672 queries) | 17,366.1 |
| Mean Constraint-majority ops on the same queries | 2,710.8 |
| Total M5 operations, whole grid | 279,798,830 |
| Total M5 query wall time (4 workers, sum of per-query ms) | 294.6 s |

Archived per-query records: `results/perf/dev_baseline_ace824a.jsonl.gz`.

### Metrics

- **P1** mean M5 operations per held-out query with law ACCEPTED (primary cost metric).
- **P2** count of M5 `BUDGET_EXHAUSTED` queries.
- **P3** total M5 operations and total M5 query wall time on the grid.
- For the splitting hypothesis (H-split, below): resolved count, total ops and
  critical-path ops per query.

A cycle is **kept** only if I1–I3 hold on dev seeds, the full test suite passes, and P1 or
P2 improves. Otherwise it is **reverted** and logged.

### Hypotheses

- **H-prune (propagation-first pruning).** Cp's associative completion currently runs a
  full witness search from scratch for each of the 8 candidate values. Propagating the
  observed facts once first, discarding candidates outside the propagated domain, and
  making the propagation incremental should cut Cp search operations substantially and
  resolve S `BUDGET_EXHAUSTED` queries without changing any other prediction.
- **H-split (resource-gated Cp splitting, Muni's hypothesis).** When a Cp search would
  exhaust its budget, splitting the candidate values across child cells with budget
  slices resolves more S `BUDGET_EXHAUSTED` queries and lowers critical-path depth at
  equal total work, compared with a flat thread-pool baseline that uses the identical
  splitting policy and slices.
  - Equal total work: both versions receive the same total operation budget per query
    and the same per-slice budgets.
  - Critical-path ops: for the cell version, the largest single child step plus the
    parent's split/merge steps; for the flat version with one worker per slice, the
    largest slice plus the same split/merge work.
  - **2x kill rule:** the cellular version must beat the flat baseline by at least 2x on
    a cell-specific metric (resolved count, total ops, or critical-path ops) on held-out
    seeds. Otherwise the cellular claim is dropped and reported as not supported.
  - Expectation stated in advance: with identical slices, the two versions do the same
    search, so they are expected to tie on all three metrics; a tie means the claim is
    dropped. Splitting across ticks (each child getting a fresh per-tick budget) is more
    total budget, not equal work, and would be reported separately as such.

## Cycles

(Appended below, one entry per cycle.)

### Cycle 1: propagation-first pruning (full sweeps) — REVERTED

- Hypothesis: propagating the observed facts once before the per-candidate searches,
  and skipping candidates outside the propagated target domain, cuts Cp search work.
- Change: in `_associative_completions`, one `propagate(base)` before the candidate loop;
  pruned candidates recorded as `(candidate, 0, 0)` in the trace.
- Delta (dev seeds 0–9): P2 343 → 337, but **I1 violated on 2 queries**
  (seed 4 S r32 (1,6) and seed 7 S r48 (3,1): `AMBIGUOUS` → `BUDGET_EXHAUSTED`).
  With full-sweep propagation, the up-front pass adds at least one 512-triple sweep and
  each candidate's witness still starts with another full sweep, so some queries that
  previously fit the 20,000-op step now overflow. P1 17,366.1 → 17,354.6 (1.001x).
- Decision: reverted (invariant violation). Lesson: pruning only pays if propagation
  itself is incremental.

### Cycle 2: incremental (worklist) propagation — KEPT

- Hypothesis: most Cp search operations are repeated full 512-triple sweeps inside each
  witness node, although a child node differs from its (already propagated) parent in one
  key. Re-checking only triples that read a changed domain reaches the same fixpoint (the
  narrowing operator is monotone), so completions, the search tree and every prediction
  stay identical while operations fall.
- Change: `propagate(domains, dirty)` keeps a worklist of triples; a changed key
  re-queues the triples that read it (as (a,b), as (b,c), or as the narrowed left/right
  cell). Each examined triple is still charged one operation. Root calls queue all 512
  triples; child witness nodes queue only the branched key's triples. New test
  `tests/test_perf_cp_equivalence.py` checks completions against a verbatim copy of the
  ace824a implementation on 96 world/regime/seed/query instances plus a contradiction case.
- Delta (dev seeds 0–9): **I1/I2/I3 all hold** (non-BE hash identical to baseline,
  0 BE→non-reference, 0 wrong). P2 **343 → 108** (218 became `AMBIGUOUS` = `cm_exact`,
  17 became `ANSWER` = `cm_exact` = truth). P1 17,366.1 → 17,320.2 (1.003x): on accepted
  queries the cost is dominated by Ev/In evidence accounting, not Cp search (see cycle 3).
  P3 ops 279.80M → 279.40M; M5 query wall time 294.6 s → 345.4 s (+17%, Python set
  overhead of the worklist). Tests: 1,326 + 98 new pass.
- Example, S r32 seed 0 query 2: Cp search 13,766 → 3,420 ops.
- Decision: kept (P2 improved, invariant holds).

### Cycle 3: stop the candidate loop at the second supported value — KEPT

- Hypothesis: most remaining S exhaustions are `AMBIGUOUS` queries where Cp keeps
  searching after two values are already supported (e.g. supported values {0,2,3,5,7}
  with ~4,000 ops each). Two supported values already determine `AMBIGUOUS`, and Cp emits
  no proof or trace for an ambiguous result, so stopping there changes no output.
- Change: `_associative_completions` breaks after the second supported candidate; a
  unique answer still searches all 8 candidates and keeps its full trace for Ev. The
  equivalence test now checks `values == reference[:2]` and the full trace when unique.
  (Also adds an optional `candidates` argument, default all values, used by H-split.)
- Delta (dev seeds 0–9): **I1/I2/I3 hold** (hash identical). P2 **108 → 34**
  (cumulative: 292 `AMBIGUOUS` = `cm_exact`, 17 `ANSWER` = `cm_exact` = truth, 34 still
  `BUDGET_EXHAUSTED`). Tests 1,424 pass.
- Cost finding: P1 does not move (17,366.1 → 17,362.2; on queries non-BE in both runs
  18,077.5 → 17,336.4, 1.04x). Cp search is now 14.6M of 279.8M grid operations (5%).
  On an accepted D4 r32 query, Ev (9,638) and In (5,112) are ~90% of the 16,326 ops:
  they charge per byte of evidence records, and Gt relays each of the 32 facts both as
  `FACT` and inside `GATE_OPEN`, so In/Ev account ~65 records. That is the cost of the
  evidence-gated verification path itself; reducing it means changing Gt/In/Ev or the
  trust wiring, which this sprint's rules exclude. Recorded as M7 design input.
- Decision: kept (P2 improved, invariant holds).

CI note: the cycle 3 push (99f7b15) failed CI because the new `candidates` docstring
contained the string "experiments." inside `ccn/primitives`, which
`test_primitives_do_not_reference_or_import_experiments_modules` forbids. The docstring
was reworded in the next commit; the test is unchanged.

### Cycle 4: H-split, cell children versus flat thread pool (dev seeds) — NOT ADOPTED

- Hypothesis (H-split, preregistered): splitting the 8 candidate values across child
  cells with budget slices resolves more exhausted S queries and lowers critical-path
  depth at equal total work, compared with a flat thread pool using the same split.
- Change: new `experiments/perf_split.py` (no change to M5 or to primitives). Cell
  version = parent cell + 8 child cells in the real `Engine`; flat version = the same 8
  slice searches in a `ThreadPoolExecutor`; both merge with the same rule. Reference
  "pooled" = current single Cp search sharing the whole budget. Slices = total // 8.
- Delta (dev seeds; `results/perf/split/`):

| Query set | Total budget | Resolved cell / flat / pooled | Mean total ops cell / flat / pooled | Mean critical-path ops cell / flat / pooled |
| --- | --- | --- | --- | --- |
| 34 still-exhausted after cycle 3 | 20,000 (equal work) | 0 / 0 / 1 | 9,868 / 9,859 / 20,000 | 2,518 / 2,516 / 20,000 |
| 343 baseline-exhausted | 20,000 (equal work) | 36 / 36 / 310 | 9,761 / 9,752 / 9,758 | 2,496 / 2,494 / 9,758 |
| 34 still-exhausted | 160,000 (8x, not equal work) | 28 / 28 / 33 | 37,516 / 37,507 / 42,853 | 17,142 / 17,140 / 42,853 |
| 343 baseline-exhausted | 160,000 (8x, not equal work) | 320 / 320 / 342 | 18,268 / 18,259 / 12,023 | 6,544 / 6,542 / 12,023 |

  0 outcomes differ from `cm_exact` in any version.
- Reading: cell and flat are identical on resolution and within 9 ops (total) and 2 ops
  (critical path), the cell version slightly worse because of packet charges. Equal
  slices resolve far fewer queries than the pooled search (36 vs 310 of 343) because a
  slice cannot use budget an easy candidate left unused. Splitting does cut critical-path
  ops about 3.9x versus pooled, but the flat thread pool gets exactly the same cut, so it
  is a parallelism effect, not a cellular one. Cell/flat ratio is 1.00 on all three
  metrics, far from the 2x kill threshold.
- Decision: splitting not adopted into M5. Held-out confirmation at final verification.

### Cycle 5: one-sided generalized propagation — REVERTED

- Hypothesis: also pruning when only one premise of a triple is fixed (keep values of the
  other premise for which `(a.b).c` and `a.(b.c)` can still agree) is sound, keeps the
  completion set, and shrinks the search tree enough to resolve more S queries.
- Change: extra branch in `propagate`, charging one op per value examined.
- Delta (dev): **I1 violated on 10 queries** (previously answered, now exhausted). Cp
  search ops 14.6M → 29.4M; P2 34 → 179; paired P1 ratio 0.963. The extra checks cost
  more than the pruning saves. One test failed (the cycle-3 docstring CI issue above).
- Decision: reverted.

### Cycle 6: branch on the most constrained key, tie-break by row/column degree — KEPT (with churn)

- Hypothesis: among equally small domains, branching first on the key whose row and
  column hold the most fixed entries propagates further per branch, so witness searches
  (and refutations) finish sooner. Search order only; completions are unchanged.
- Change: `witness` picks `min(len(domain), -degree, key)` instead of `min(len, key)`.
- Delta (dev): **I1/I2/I3 hold** (hash identical). P2 **34 → 27**; Cp search ops 14.63M →
  14.21M; paired P1 1.043x (unchanged). Churn: relative to cycle 3, 23 queries newly
  resolve (all `AMBIGUOUS` = `cm_exact`) and 16 that cycle 3 resolved fall back to
  `BUDGET_EXHAUSTED` (15 `AMBIGUOUS`, 1 `ANSWER`), 7 of the 23 gains on one seed (3).
  Both directions are allowed by I2, but the net gain is small and heuristic-dependent,
  so it may not generalize; held-out verification reports cycle 3 and cycle 6 side by side.
- Decision: kept under the preregistered rule (P2 improved, invariant holds).

### Stopping after cycle 6

Cycles 7–10 were not used. The remaining 27 dev exhaustions are S queries whose
refutation or witness search needs more than ~20,000 checks even with incremental
propagation, and the rest of M5's cost is Ev/In evidence accounting that this sprint may
not change. Further heuristic tuning on dev seeds would mostly be overfitting.

## Final verification on held-out seeds 100–119

Run once after the cycles, 3,960 cases and 253,440 queries per state. Baseline from a
worktree at `ace824a` with the same harness file. Archived:
`results/perf/heldout_*.jsonl.gz`, `heldout_compare_*.json`, `results/perf/split/heldout_*.csv`.

### Invariant: cycle 6 fails it, cycle 3 state passes

| State | I1 changed non-BE | I2 | I3 wrong | BE (baseline 847) | non-BE hash equal |
| --- | --- | --- | --- | --- | --- |
| Cycle 6 (as kept on dev) | **15** | 0 | 0 | 129 (114 old + 15 new) | no |
| Cycle 3 | 0 | 0 | 0 | **87** | **yes** |

The 15 cycle-6 violations are correct `ANSWER`s on S (seed 101 r32: 11, seed 104 r24: 4)
that became `BUDGET_EXHAUSTED`: the degree tie-break makes those witness searches exceed
the Cp step budget. The churn seen on dev in cycle 6 was the warning sign.

**Post-hoc decision, disclosed:** cycle 6 is reverted, so the branch ships the cycle-3
search (incremental propagation + stop at second supported value). The held-out seeds
were used to choose between two states (cycle 3 and cycle 6, both preregistered to be
reported side by side), so the cycle-3 held-out pass below is not a fully untouched
confirmation. It is still the only shipped state that satisfies the locked invariant on
every dev and held-out query.

### Shipped state (cycle 3) on held-out seeds

- I1: non-BE `invariant_hash` identical to baseline
  (`be93cedd10cdeecc46add8bc86493e9155067f8878001b39835dfcc70cd47793`). I2: 0. I3: 0.
- `BUDGET_EXHAUSTED` **847 → 87** (−90%). Of the 760 resolved: 704 `AMBIGUOUS` and 56
  `ANSWER`, each equal to `cm_exact`, and every `ANSWER` equals ground truth. All 847
  are world S (r16 48, r24 344, r32 392, r48 51, r56 12). Constraint-majority at its
  own 20,000-op budget exhausts on 724 of those 847.
- Cost: P1 (accepted held-out queries) 17,177.8 → 17,320.1 ops/query (0.99x; resolved
  queries now count their full cost). On queries non-BE in both runs: 18,086.2 →
  17,324.1 (**1.04x**). Total grid ops +0.4%; M5 query wall time +6% (worklist overhead
  in Python). **M5 is not materially cheaper.** Cp search is ~5.5% of M5 operations;
  ~90% of an accepted query's cost is Ev/In evidence accounting, out of scope here.

### H-split on held-out seeds: claim dropped (2x kill rule)

| Query set | Total budget | Resolved cell / flat / pooled | Mean total ops cell / flat / pooled | Mean critical-path ops cell / flat / pooled |
| --- | --- | --- | --- | --- |
| 847 baseline-exhausted | 20,000 (equal work) | 91 / 91 / 760 | 10,511 / 10,502 / 8,966 | 2,495 / 2,493 / 8,966 |
| 87 still-exhausted (cycle 3) | 20,000 (equal work) | 0 / 0 / 0 | 14,362 / 14,353 / 20,000 | 2,518 / 2,516 / 20,000 |
| 847 baseline-exhausted | 160,000 (8x, not equal) | 770 / 770 / 821 | 21,367 / 21,358 / 16,104 | 6,478 / 6,476 / 16,104 |
| 87 still-exhausted (cycle 3) | 160,000 (8x, not equal) | 66 / 66 / 61 | 67,984 / 67,975 / 89,491 | 19,739 / 19,737 / 89,491 |

0 outcomes differ from `cm_exact`. Cell/flat ratio is 1.00 on resolution, total ops and
critical path in every row (the cell version is 9 ops and 2 critical-path ops worse from
packet charges). The 2x threshold is not met, so **the cellular splitting claim is not
supported**. What splitting does buy, in both versions equally, is a ~3.6x shorter
critical path than the pooled search at equal work, at the price of resolving far fewer
queries (91 vs 760 of 847), because fixed slices cannot reuse budget an easy candidate
left unused. That is ordinary parallelism, not a property of cells.

## Summary and input for M7

1. Exact-search engineering inside Cp (incremental propagation, early ambiguity stop)
   removes 90% of S budget exhaustion with the locked invariant intact on 380,160 queries.
2. It does not make M5 cheap: the verification path (Ev/In charging per evidence byte,
   Gt relaying each fact twice) dominates. If M7 needs lower cost, that path is where to
   look, and changing it is a design decision, not a perf fix.
3. Cellular candidate splitting gives no advantage over a flat thread pool with the same
   policy (1.00x). M7 should not assume cell-level parallelism is a cell-specific win;
   any such claim needs a mechanism a flat program cannot copy.
4. Heuristic search-order tuning (cycle 6) passed on dev and failed on held-out. Search
   heuristics near a hard budget edge need held-out checks before being kept.

## Untouched confirmation on seeds 7,000,000–7,000,099 (registered before running)

Registered 2026-12-10, after PR 2 merged and **before any run on these seeds**. The held-out
seeds 100–119 were used to reject cycle 6, so they are no longer a clean confirmation.
This section adds one run on seeds nobody has used.

- **Seeds: 7,000,000–7,000,099** (100 seeds; 19,800 cases and 1,267,200 queries per state).
  Checked against every range in the repository: benchmark/dev 0–9, perf held-out
  100–119, M6 v1 calibration 12,000–411,999, v2 dry run 900,000–999,999, v2 selection
  1,000,000–1,399,999, v2 held-out family 2,000,000–2,399,999, M6 true-law availability
  5,000,000–5,000,999, M5 null default 20,261,210. Derived seeds in this harness
  (`seed + 700000 + ...` for label shuffling, `500000 + 1000*seed + ...` for mutations)
  also land outside all of those ranges.
- **States, no code changes:** "before" = `ace824a` (main before the sprint) and "after" =
  `b81af86` (main with PR 2 merged; `ccn/` identical to the shipped cycle-3 state). Both
  are run with the unmodified `experiments/perf_sprint.py` from `b81af86` (copied into the
  `ace824a` worktree, as for the 100–119 baseline) and compared with the unmodified
  `experiments/perf_compare.py`.
- **Run exactly once per state.** Whatever comes out is reported. If I1, I2 or I3 breaks,
  it is reported as a failure and nothing is changed or re-run.
- **Reported:** M5 `BUDGET_EXHAUSTED` count before vs after; how many resolved queries
  equal `cm_exact` (I2); number of changed non-BE predictions and whether the non-BE
  `invariant_hash` is equal (I1); wrong answers (I3), plus a full-grid count of M5
  `ANSWER`s on `control=none` cases that differ from ground truth in either state; P1
  (accepted held-out ops/query, overall and paired) and total ops.
- **Environment note:** this run is in a Linux cloud container without PyTorch (the
  package index for it is blocked). The harness only imports `torch` transitively (via
  `experiment_005_m5`, whose `_mutated_table` is pure `random`), so an import-only stub
  that raises on any real use is put on `PYTHONPATH`. Checked before registration: seed
  100 rerun in both states with the stub matches the archived
  `heldout_baseline_ace824a` and `heldout_final_cycle3` records field for field (all
  12,672 rows each, excluding wall-clock `m5_ms`).

### Result (run once per state, 2026-12-10)

Both states ran once each (`ace824a` 14:07–14:26 UTC, `b81af86` 14:26–14:45 UTC, 4 workers,
~19 min each), after the registration commit `73cf696` (pushed 14:07:15 UTC). Archived:
`results/perf/untouched_before_ace824a.jsonl.gz`, `results/perf/untouched_after_b81af86.jsonl.gz`,
`results/perf/untouched_compare.json` (output of `perf_compare`). Nothing was changed or re-run.

| Check | Result |
| --- | --- |
| Queries per state | 1,267,200 (19,800 cases) |
| I1 changed non-BE predictions | **0**; non-BE `invariant_hash` equal (`daced6b1650ab464a5bcffbdee4ebc025d79403f2c976150a07b5fbc4cdf28c9`) |
| I2 BE → anything other than `cm_exact` | **0** |
| I3 wrong answers | **0** |
| M5 `BUDGET_EXHAUSTED` | **5,009 → 555** (−88.9%) |
| Of the 4,454 resolved | 4,023 `AMBIGUOUS` and 431 `ANSWER`, every one equal to `cm_exact` |
| M5 `ANSWER` ≠ ground truth on `control=none`, whole grid | 0 before, 0 after |
| P1 accepted held-out ops/query (89,728 queries) | 16,941.5 → 17,169.0 (0.99x; resolved queries now count full cost) |
| P1 paired, non-BE in both | 17,938.0 → 17,173.5 (**1.045x**) |
| Total M5 ops | 2.811B → 2.831B (+0.7%); Cp search is 6.1% of the after-state total |
| M5 query wall time (sum) | 2,490 s → 2,578 s (+3.5%) |

Breakdown of exhaustion (before → after), by world and regime:

| World | r16 | r24 | r32 | r48 |
| --- | --- | --- | --- | --- |
| S | 240 → 36 | 2,451 → 273 | 1,930 → 140 | 149 → 0 |
| D4 | 120 → 60 | – | – | – |
| C8 | 48 → 27 | – | – | – |
| Z2^3 | 59 → 14 | – | – | – |
| Q8 | 12 → 5 | – | – | – |

Notes, reported as found:

- Unlike seeds 0–9 and 100–119, where every exhaustion was in S, 239 of the 5,009
  baseline exhaustions here are in group worlds at r16 (106 remain). The fix applies to
  them in the same way.
- Of the 431 resolved `ANSWER`s, 411 are on `control=none` cases and all equal ground
  truth; 20 are on D4/C8 mutation controls. One of those (a k=4 mutation case) differs from
  the mutated table but equals `cm_exact`: it is the same inductive error that the
  associativity-given Constraint-majority makes on an undetectable mutation, allowed by
  I2 and outside I3 (which scores ground truth only on `control=none`).
- One baseline exhaustion stays `BUDGET_EXHAUSTED` where `cm_exact` itself also exhausted
  its 50,000,000-op budget.
- Constraint-majority at its own 20,000-op budget exhausts on 4,482 of the 5,009.

**Conclusion.** On 1,267,200 queries from seeds nobody had used, the shipped cycle-3 state
keeps the locked invariant exactly and removes 89% of budget exhaustion. This replaces the
100–119 result as the clean confirmation; that result stays as reported above.

## M7 seed registration (2026-12-11)

Reserved **30,000,000–30,999,999** for M7 before any M7 dataset-lock run. It was checked against the repository ranges listed in `docs/M7_PLAN.md` §2.4: 0–9, 100–119, 12,000–411,999, 500,000+ and +700,000 derived offsets, 900,000–999,999, 1,000,000–1,399,999, 2,000,000–2,399,999, 5,000,000–5,000,999, 7,000,000–7,000,099, and 20,261,210. The M7 range is disjoint from each. Per-purpose allocation follows `docs/M7_PLAN.md` §2.4:

| Purpose | Registered seeds |
| --- | --- |
| Training subsample replicates | 30,000,000–30,000,009 (R = 10) |
| Null and decoy runs | 30,100,000–30,199,999 |
| Fault-injection draws | 30,200,000–30,200,099 |
| Retraction streams | 30,300,000–30,300,099 |
| Smokes and timing dry runs only | 30,900,000–30,999,999 |

## M7 z3-check sampling seed (2026-12-12)

Reserved seed 30,400,000 for the preregistered Step 7 z3-check sample selection purpose z3_step7_sample. This seed is distinct from the training, null/decoy, fault, retraction and smoke/timing allocations above. The sample membership is committed in docs/M7_PLAN.md Amendment A6 before any z3-check sample is run. No Z3 sampling run has occurred.

Per-purpose seeds are derived as `SHA-256("m7|<purpose>|<seed>")`, never by integer offsets. The registered range is reserved; no M7 randomness has been run as of this entry.
