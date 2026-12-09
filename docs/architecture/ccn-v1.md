# Provisional CCN architecture

Eight primitives: Encode, Match, Store, Integrate, Compose, Evaluate, Gate, Regulate. Micro allocation: 2,4,8,4,6,4,3,1 (32 total). Future 560-cell allocation: 32,96,160,48,96,48,64,16.

Sparse directed typed packets, synchronous double-buffered ticks, bounded operations and explicit provenance. No same-tick consumption or unrestricted semantic blackboard. Preserve discrete candidates; distinguish UNKNOWN, AMBIGUOUS and resource exhaustion. Local plasticity uses eligibility and reward; causal delayed credit assignment remains unresolved.

Rule acquisition initially uses supplied binary composition grammar, not arbitrary program induction. Compose requires bounded variable binding and substitution. Orthogonality and novelty remain unproven.

## M2.1 runtime hardening

Cells are stateless processors and keep no mutable runtime data on their instances. The engine owns immutable transient and persistent snapshots. `step(packets, transient_state, persistent_state, operation_budget)` reads both snapshots and updates only transient state; `learn(feedback, persistent_state, operation_budget)` updates only persistent state. The engine stamps `episode_incomplete` on delivered packets and attaches the target cell’s immutable eligibility snapshot to feedback packets. The engine also exposes incompleteness in run results. It becomes true after any dropped packet or tick timeout and remains true through feedback; Evaluate cells must not emit a clean `ANSWER` while it is true. The flag resets when the next episode begins. An activity tick timeout discards and counts remaining activity packets so post-episode feedback can still be delivered. A feedback tick timeout also discards and counts its remaining queue and terminates cleanly. Mailbox overflow rejects external submissions; for generated or budget-deferred traffic the engine deterministically drops newest packets, records the drops, and continues. Each tick gives every cell the same tick-start incomplete flag. After all handlers finish, deferred packets take priority and new packets are arbitrated by source ID then engine-stamped emission index, independent of handler order. This overflow policy favors lower cell IDs, a known bias; a seeded per-tick ordering can replace it if contention matters in M3/M4. Every dropped packet, including timeout discards, is retained in the bounded causal log. The engine stamps emitted packet source, source tick, emission index, and lineage from received packets.

## M5 rule discovery

M3 primitives apply and evaluate supplied rules; they do not discover mathematical laws. Rule discovery belongs to an M5 hypothesis tissue built from Compose (Cp), Evaluate (Ev), and Store (St): it will propose bounded structural hypotheses such as associativity, test them against evidence, reject contradicted hypotheses, and retain accepted ones through post-episode feedback. Hypothesis generation and law selection are out of scope until M5.
