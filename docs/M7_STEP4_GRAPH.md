# M7 Step 4 graph lock

This graph and candidate partition are fixed before Step 4 measurements. They apply to train smokes and the registered 50-run decision-identity subset. No holdout data is opened. The graph uses immutable M7 role specifications on the existing `En`, `Mx`, `In`, `St`, `Ev`, `Gt` and `Rg` primitive interfaces; M3 primitive behavior and `ccn/` remain unchanged. Cell state is engine-owned immutable transient state. Each sample gets a fresh engine.

## Cell inventory (32 total)

| Role | Cell IDs | Count | Responsibility |
|---|---|---:|---|
| `En` | `en0` | 1 | Validate and canonicalize the externally supplied BlockObs tuples; group observations for the same block only; emit one encoded block frame. It never combines different blocks. |
| `Mx` | `mx00`–`mx15` | 16 | Each cell owns one fixed candidate shard, contains the event-to-candidate inverted index for that shard, and computes that shard's informative/violation bitsets from each block frame. |
| `In` | `in0`–`in7` | 8 | Each cell merges two Mx shard streams and maintains exact per-candidate `(n_L,v_L)` counters in transient state. It sends final counters only after the sample-end marker. |
| `Ev` | `ev0`–`ev3` | 4 | Each cell owns one candidate-record shard. It applies the registered fixed-n acceptance rule to the counters from all In cells, verifies completion, and holds final records in transient state. |
| `St` | `st0` | 1 | Bounded one-block staging store between En and Mx. It retains only the current encoded block frame and fans that frame to all Mx shards. It carries no labels or cross-block aggregate. |
| `Gt` | `gt0` | 1 | Relays only the four Ev completion proposals to Rg; the completion barrier prevents a partial record set from being finalized. |
| `Rg` | `rg0` | 1 | Applies the per-tick/sample operation limits and completion barrier. It issues a commit marker only after receiving all four Ev proposals without an incomplete stamp. |

## Fixed partition W

Candidates are generated in the canonical order from `experiments.m7_grammar.generate_candidates()` and assigned zero-based indices `0..2522`.

- `W` is the 16-way Mx partition: candidate index `i` belongs to `mx[i mod 16]`. This is a disjoint, exhaustive partition; shard sizes differ by at most one.
- `in[r]` receives Mx shards `mx[r]` and `mx[r+8]`, for `r=0..7`, and merges their counters by candidate index.
- `ev[e]` owns candidate indices `i` where `i mod 4 = e`, for `e=0..3`. These four disjoint shards cover all 2,523 candidates and differ in size by at most one.
- The event-to-candidate index is derived once from each Mx cell's immutable candidate spec. No harness code chooses candidate recipients or evaluates a candidate.

The network-spec digest is SHA-256 over the canonical graph version, role counts, Mx candidate-index lists, In-to-Mx mapping, Ev candidate-index lists, and typed routes. It is written in every Step 4 result row.

## Typed flow and sample completion

`BlockObs` inputs enter only through `(None, en0, M7_BLOCK_OBS)`. En groups facts by `block_ref`, emits a frame to St, and marks the last sample block in the frame. St fans each frame to all 16 Mx cells. Mx sends packed informative and violation bitsets to its assigned In cell. On sample end, each In sends its exact counters to the owning Ev cells. Ev emits a completion proposal only after all expected In summaries arrive; Gt relays proposals to Rg; Rg commits only after all four Ev proposals arrive without incompleteness; Ev changes proposed states from PENDING to their registered final state only on a valid commit. All emissions use engine-stamped provenance.

A failed or missing stage cannot authorize a candidate: budget exhaustion, operation-budget failure, mailbox overflow, a dropped packet or `MAX_TICKS` prevents the completion barrier from reaching Ev, so records remain PENDING. No harness-side counts, routing, bound evaluation, or final-state patching is allowed. The harness injects BlockObs packets and reads the Ev records after the engine reaches quiescence.

## Runtime limits and evidence

The registered engine configuration is fixed for Step 4: operation budget `2,000,000` per tick, mailbox capacity `4,096` packets per cell, and `max_ticks=10,000` per sample. The network processes up to 64 complete blocks per input batch, while all batches remain inside one sample episode so the In counters are not reset. These limits are part of the network-spec digest. If any limit is hit, the sample fails closed and is reported as incomplete; no accepted records are emitted.
