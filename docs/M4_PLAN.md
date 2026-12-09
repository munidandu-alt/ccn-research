# M4 plan: first 32-cell CCN-µ

## Carry-overs from M3 and M1.2

1. The current `42` answer demonstrates packet plumbing only: the answer is carried directly by the supplied request and premise. Every M4 derivation fixture must produce an output tuple absent verbatim from every premise. M4 must not claim unseen-table inference from this plumbing benchmark.
2. Generated-message mailbox overflow is resolved by source-cell ID, so lower IDs have priority. This is a known ordering bias. Keep the policy fixed and report loss rates by source; a seeded order is a later engine change if contention is material.
3. `Ev` returns `INCONSISTENT` when any fact key conflicts, including a key unrelated to the current query. M4 expected outcomes must preserve this deliberately strict rule.
4. `FACT_PROMOTION` is external supervision because it names the exact fact to retain. In M4 prediction runs, disable promotion feedback. If a separate learning run enables it, only the trusted evaluator harness may issue promotions after scoring an episode; cells and task inputs may not emit or forge them.

## Exact 32-cell allocation and wiring

Use the established micro allocation from `ccn-v1.md`: **2 En, 4 Mx, 8 St, 4 In, 6 Cp, 4 Ev, 3 Gt, and 1 Rg**. Cell IDs are `en0..1`, `mx0..3`, `st0..7`, `in0..3`, `cp0..5`, `ev0..3`, `gt0..2`, and `rg0`.

The four evaluation lanes are:

| Lane | Encoder | Matcher | Store shards | Composer(s) | Gate | Integrator | Evaluator |
|---|---|---|---|---|---|---|---|
| 0 | en0 | mx0 | st0, st1 | cp0, cp1 | gt0 | in0 | ev0 |
| 1 | en1 | mx1 | st2, st3 | cp2, cp3 | gt1 | in1 | ev1 |
| 2 | — | mx2 | st4, st5 | cp4 | gt2 | in2 | ev2 |
| 3 | — | mx3 | st6, st7 | cp5 | direct | in3 | ev3 |

Typed edges and ingress are fixed as follows:

- The task harness injects raw operands into `en0`/`en1`; their `SYMBOL`, `ERROR`, and `INCOMPLETE` outputs go to `in0`/`in1` respectively.
- The harness compiles bounded `MATCH_REQUEST` packets from the public candidate set and sends one request to each `mx[i]`. `MATCH`, `ERROR`, and `INCOMPLETE` outputs go to `in[i]`.
- The eight `St` cells shard facts by `key % 8`. `st0..1`, `st2..3`, `st4..5`, and `st6..7` send query results and uncertainty signals to `in0..3` respectively. For a rule-conditioned fixture, the harness also routes the same selected observed fact packets to the lane's composer(s); these are duplicated training observations, not labels or hidden answers.
- `cp0`/`cp1` send their typed results to `gt0`; `cp2`/`cp3` to `gt1`; `cp4` to `gt2`; `cp5` directly to `in3`. Each gate forwards allowed packets unchanged and emits its separate decision signal to its lane's `In`.
- `in[i]` sends evidence and inconsistency outcomes to `ev[i]`. Each `Ev` sends its final outcome to its own result mailbox; the harness reads the engine-stamped causal log.
- `rg0` regulates a bounded global operation-budget recommendation and routes `REGULATED` output back to itself. The harness reads that engine-stamped output and may apply it only when constructing the next episode's engine; budgets do not change mid-tick or mid-episode. Resource feedback is derived from measured operations and drops, never answer correctness.

The harness may create typed ingress packets and route by lane/key, but may not import a world table into any cell, include world identity, or issue a correct-answer packet. Each test records the exact graph, ingress packets, route declarations, budget, and causal log.

## M4 task on M1.2 worlds

M4's first task is **rule-conditioned composition over observations sampled from the six M1.2 worlds** (`D4`, `C8`, `Q8`, `Z2^3`, `S`, `R`). Use seeds 0–9 and the M1.2 regimes of 4, 8, 16, 24, 32, 48, 56, and 64 observed pairs, with 16 observation repetitions and 20% label noise at 32, 56, and 64 pairs. The global operation budget is 20,000 per episode. The harness reveals only sampled facts as `(key=a*8+b, value=f(a,b))`. A fixture selects two observed facts `(k1,c)` and `(k2,e)` and supplies a flat, bounded `COMPOSE_REQUEST` whose bindings are read from those premise packets and whose output template assembles `(k1,c,k2,e)`. The output tuple has four fields while each premise has two, so it is absent verbatim from every premise. `Cp` executes the supplied grammar; `In` and `Ev` carry and validate the proof and its premises; no cell is told the table or world label.

This tests multi-packet rule execution and provenance across the complete network. It does **not** test whether CCN discovers associativity or predicts arbitrary unseen table entries: the grammar is supplied, so those claims remain for M5. Run clean and noisy regimes using the M1.2 splits and ten seeds. For conflicting evidence, require the documented `INCONSISTENT` result. For dropped or timed-out evidence, require `INCOMPLETE` and no clean `ANSWER`.

## Comparators

- **Primary task comparator:** an independent flat-substitution reference interpreter that receives the same premises, grammar, and operation limit. It establishes the correct output and the cost of direct execution.
- **Network ablations:** the same 32-cell graph with one stage bypassed at a time (Gt, Mx, In, or Cp) to measure the effect of routing, matching, evidence integration, and composition.
- **M1.2 contextual baselines:** Frequency, Neural, Constraint-strict, Constraint-majority, and Constraint-no-law on the original unseen-pair task; EWC-online, Replay-16, and Replay-64 on its 32/32 continual-learning split. Report these on their original task, separately from the rule-conditioned composition score; they are not score-equivalent to M4's task.

## Failure criteria

- Any cell receives a world table, world identity, or answer-bearing oracle packet.
- Any noise-free, valid rule-conditioned fixture fails exact tuple equality, or any answer tuple is present verbatim in a premise.
- A false or untrusted proof produces `ANSWER`; conflicting evidence produces a clean answer; or an incomplete episode produces a clean answer.
- The network's operation budget, drop counts, causal lineage, or per-lane outcomes cannot be reproduced from the logged inputs and fixed seed.

Passing this M4 task establishes execution of supplied multi-premise rules through 32 cells only. Unseen-pair accuracy, structural-law discovery, and any superiority claim over M1.2 baselines remain separate M5 goals.
