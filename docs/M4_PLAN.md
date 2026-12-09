# M4 plan: CCN-µ on the M1.2 benchmark

## M3 and M1.2 carry-overs

1. The M3 `42` example demonstrates packet plumbing only: its answer is already carried by the request/premises. Keep these plumbing fixtures as unit tests. They are not M4 benchmark results.
2. Generated-message mailbox overflow is resolved by source-cell ID, so lower IDs have priority. This is a known ordering bias; report drops by source and retain the policy for this benchmark.
3. `Ev` returns `INCONSISTENT` when any fact key conflicts, even when the key is unrelated to the query. Preserve and report this strict behavior.
4. `FACT_PROMOTION` is external supervision because it names the exact fact to retain. Only the trusted benchmark harness may issue it, and only for observations actually presented during training. Prediction episodes receive no promotion feedback; hidden answers and held-out facts are never promoted.

## Network: 32 cells

Use the allocation already specified in `ccn-v1.md`: **2 En, 4 Mx, 8 St, 4 In, 6 Cp, 4 Ev, 3 Gt, and 1 Rg**. IDs are `en0..1`, `mx0..3`, `st0..7`, `in0..3`, `cp0..5`, `ev0..3`, `gt0..2`, and `rg0`.

| Lane | En | Mx | St shards | Cp | Gt | In | Ev |
|---|---|---|---|---|---|---|---|
| 0 | en0 | mx0 | st0, st1 | cp0, cp1 | gt0 | in0 | ev0 |
| 1 | en1 | mx1 | st2, st3 | cp2, cp3 | gt1 | in1 | ev1 |
| 2 | — | mx2 | st4, st5 | cp4 | gt2 | in2 | ev2 |
| 3 | — | mx3 | st6, st7 | cp5 | direct | in3 | ev3 |

The harness injects training observations as typed fact packets and query requests through the declared `En`/`Mx` ingress. `St` shards observations by key and emits retrieved facts and conflicts to the lane's `In`. `Mx` matches a query against candidate stored facts; it returns all matches. `Cp` may chain only explicit observed facts under the public query packet's bounded composition request. It has no built-in table, associativity rule, or world knowledge. Composer outputs pass through the assigned `Gt` (or directly to `in3`), then `In` forwards evidence and uncertainty to `Ev`. `Ev` returns `ANSWER`, `UNKNOWN`, `AMBIGUOUS`, `INCONSISTENT`, or `BUDGET_EXHAUSTED`; an incomplete run cannot produce a clean answer. The harness reads outcomes and engine-stamped provenance from the causal log. `Rg` may recommend the next episode's operation budget from measured resource use only.

For each training phase, present only that phase's sampled/noisy observations in a training episode. End the episode, then have the trusted harness send `FACT_PROMOTION` feedback containing only those exact presented observations so `St` can persist them. For each test query, start a fresh prediction episode and provide only the query. Do not inject test labels, hidden table entries, world identity, associativity hints, or fact promotions. This separates training observations from the answer key while exercising the M2.1 feedback/persistence path.

## Task and benchmark protocol

Run the actual M1.2 task: predict the output of the hidden binary operation for query `(x, z)` using evidence from the training observations. Use all six worlds (`D4`, `C8`, `Q8`, `Z2^3`, `S`, `R`), seeds 0–9, nested regimes of 4, 8, 16, 24, 32, 48, 56, and 64 observed pairs, 16 observation repetitions, and the M1.2 20% label-noise condition at 32, 56, and 64 pairs. Use the same generated splits and query rows as `experiment_001_m12.py`, including seen and held-out pairs. Keep the 20,000-operation budget for Constraint baselines; set and report a fixed CCN episode budget before the run.

Include the M1 query suites using their existing generators and settings: standard train/validation/test split (2,000/500/1,000 examples), chain lengths 2–8, distractor counts 0/4/8/16/32, and training-noise rates 0/5/10/20%. Use the same seed-derived examples and held-out-pair split as `experiment_001.py`. These suites test relation-query handling, chain-length behavior, distractor robustness, and noise robustness in addition to the M1.2 pair table. Do not add any rule that lets a path imply an unseen binary-operation entry: without observed support or a discovered law, unseen pairs should remain unanswered.

For continual learning, reproduce the M1.2 two-phase 32/32 split for each world and seed. Train on phase 1 observations, score old and new queries, then train on phase 2 observations and score both sets again. Report old-task retention and exact retrieval of previously promoted observations; the required retention of old correct outcomes is 100%.

Use the same metric definitions and aggregation script as M1.2 for accuracy, coverage, selective accuracy, and outcome/abstention rates. Extend its per-run records with chain-length accuracy, noise robustness, continual-learning retention, ticks, operations, packets, drops, and wall-clock training and evaluation time. Report per-seed values and mean plus standard deviation. Keep `INCONSISTENT`, `AMBIGUOUS`, `UNKNOWN`, `BUDGET_EXHAUSTED`, and `INCOMPLETE` counts distinct; distinguish legitimate abstention from wrong answers.

## Comparators

Run every comparator on the identical generated datasets, splits, seeds, noise, distractor levels, and query rows:

- **Frequency** — seen-pair empirical counts; no structural prior.
- **Neural-32** — the M1 neural baseline with hidden width 32, trained under the same observation stream and phase boundaries.
- **Constraint-no-law** — the constraint baseline with associativity disabled; this is the fair no-prior symbolic comparison.
- **Constraint-majority** — the associativity-prior baseline with majority handling; report it separately and label the prior explicitly.
- **CCN-µ** — the 32-cell graph above, without a world table or associativity prior.

Keep the proposed network ablations: bypass `Gt`, `Mx`, `In`, or `Cp` one at a time while keeping data, engine limits, and scoring fixed. Keep the M3 plumbing fixtures as unit tests only; do not include their scores in benchmark aggregates.

## Expectations and failure criteria, set before running

Expected M4 behavior for a network without law discovery: approximately match Frequency on seen pairs, and return `UNKNOWN` (0% answered accuracy/coverage) on unseen pairs. That is the expected result, not a failure. Constraint-majority has an associativity prior and is a separate reference, not the expected CCN target.

M4 fails if any of these occur:

- CCN-µ performs worse than Frequency on seen pairs or the chain suites.
- CCN-µ emits wrong `ANSWER` results on unseen pairs where evidence does not determine an answer, instead of abstaining.
- CCN-µ handles label noise worse than Frequency on the same rows.
- Continual-learning retention of old correct outcomes or exact retrieval of previously promoted observations is below 100%.
- A cell receives a world table, world identity, hidden answer, associativity prior, or held-out fact, or the harness promotes anything beyond the observations actually seen in training.
- Results cannot be reproduced from the logged seeds, datasets, graph, budgets, packet/drop counts, causal logs, and per-seed wall-clock measurements.

Report compute and wall-clock overhead against Frequency directly, including ticks, operations, packets, drops, training time, and evaluation time. The expected overhead is large and must be reported without obscuring it behind accuracy alone. M4 does not claim structural-law discovery; that remains a later milestone.
