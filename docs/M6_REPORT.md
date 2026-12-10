# M6 closeout: calibrated candidate-law checking

## Scope and data

M6 closed at the evidence-calibration stage. This report uses the archived v1 and v2 calibration CSVs and the true-law availability CSV. It does not report a CCN benchmark or claim that the system discovered a law.

The v2 true-law availability run used worlds D4, C8, Q8, Z2^3 and S; 1,000 seeds per world from **5,000,000 through 5,000,999**; regimes 16, 24, 32, 48, 56 and 64; and 20% noise at 32, 56 and 64. It produced 441 grouped rows representing 126,000 world/seed/regime/noise/true-law cases. Full-table world results were used only to identify which laws were true for scoring. Candidate checks received resolved training facts only. The analysis used the frozen v2 `k_L` table.

## V1 failure and its cause

The [v1 family-wise CSV](../results/m6_calibration/m6_structured_fwer.csv) recorded **19 failures among 704 source/condition rows**. The largest one-sided 95% CP upper bound was **2.150828%**, above the registered 1% limit. The largest failures occurred on structured near-law sources: for example, the near-idempotent `m1` source at r32 had 191 detectable false accepts in 10,000 trials; near-projection sources also produced failing rows.

V1 calibrated individual thresholds on each candidate's own sources, then tested the family across sources and laws. Those per-law bounds did not control cross-law acceptance on other structured sources. The single-law `k_L=4` shortcuts were especially permissive for the one-key laws. The [v1 threshold CSV](../results/m6_calibration/m6_k_l.csv), failure CSV and remaining v1 CSVs remain archived unchanged under `results/m6_calibration/`.

## V2 amendment and calibration

After the v1 failure, the v2 amendment was added and explicitly disclosed as **post-hoc**. It cross-calibrated each of the 21 candidates on every structured source where the candidate law was false, applied the parent-aware per-law detectability rule, selected empirical thresholds under the `0.01/21` one-sided 95% CP bound, and evaluated the family-wise gate on held-out seeds beginning at 2,000,000. V2 does not revise the v1 result; it is a new, amended calibration. The exact frozen values and binding fields are archived in [m6_k_l_v2.csv](../results/m6_calibration_v2/m6_k_l_v2.csv).

| Candidate law | `k_L` | Binding source | Binding condition | Largest failed `k` below `k_L`: hits / denominator; CP upper |
|---|---:|---|---|---|
| Associativity | 15 | near-projection:right:m1 | r48 clean | 14; 7 / 10,000; 0.131441% |
| Commutativity | 24 | near-constant:5:m4 | r56 clean | 23; 2 / 10,000; 0.062944% |
| Identity:0 | 8 | near-projection:left:m4 | r24 clean | 7; 4 / 10,000; 0.091512% |
| Identity:1 | 8 | near-projection:right:m4 | r32 clean | 7; 5 / 10,000; 0.105101% |
| Identity:2 | 8 | near-idempotent:m1 | r32 clean | 7; 4 / 10,000; 0.091512% |
| Identity:3 | 8 | near-projection:left:m4 | r32 clean | 7; 3 / 10,000; 0.077518% |
| Identity:4 | 8 | near-idempotent:m1 | r32 clean | 7; 5 / 10,000; 0.105101% |
| Identity:5 | 9 | near-projection:left:m4 | r32 clean | 8; 2 / 10,000; 0.062944% |
| Identity:6 | 9 | near-projection:right:m1 | r32 clean | 8; 2 / 10,000; 0.062944% |
| Identity:7 | 8 | near-projection:right:m1 | r32 clean | 7; 5 / 10,000; 0.105101% |
| Idempotence | 4 | Floor | — |
| Projection:left | 5 | group-one-entry:D4 | r4 clean | 4; 4 / 10,000; 0.091512% |
| Projection:right | 5 | near-constant:2:m2 | r4 clean | 4; 3 / 10,000; 0.077518% |
| Constant:0 | 5 | abelian-group-one-entry:C8 | r4 clean | 4; 5 / 10,000; 0.105101% |
| Constant:1 | 5 | group-one-entry:D4:identity-2 | r4 clean | 4; 4 / 10,000; 0.091512% |
| Constant:2 | 5 | group-one-entry:C8:identity-7 | r4 clean | 4; 4 / 10,000; 0.091512% |
| Constant:3 | 5 | group-one-entry:C8:identity-6 | r4 clean | 4; 3 / 10,000; 0.077518% |
| Constant:4 | 5 | group-one-entry:Q8:identity-7 | r4 clean | 4; 4 / 10,000; 0.091512% |
| Constant:5 | 5 | nonabelian-relabel:Q8 | r4 clean | 4; 4 / 10,000; 0.091512% |
| Constant:6 | 5 | group-one-entry:C8:identity-0 | r4 clean | 4; 4 / 10,000; 0.091512% |
| Constant:7 | 5 | group-one-entry:C8:identity-1 | r4 clean | 4; 3 / 10,000; 0.077518% |

The maximum per-law CP upper bound at the selected thresholds was **0.047430%**, below the **0.047619%** limit.

**Held-out family-wise gate: PASS.** All **704/704** source/condition rows passed the registered 1% bound on seeds 2,000,000–2,009,999. The largest upper bound was **0.118389%**. The [family CSV](../results/m6_calibration_v2/m6_structured_fwer_v2.csv) records 61 detectable false accepts among 7,040,000 detectable trials and contains the complete source/condition results.

## True-law availability

Each cell below shows **acceptance fraction / mean independent-check count**. Acceptance requires at least the frozen `k_L` independent checks and zero violations across all enumerated checks. Identity rows aggregate the true identity candidate across the eight permuted labels; each world/condition has 1,000 cases. Dashes mean that law is not true in that world. The [availability CSV](../results/m6_true_law_availability.csv) retains the per-candidate identity rows and counts.

| World | True law | r16 clean | r24 clean | r32 clean | r48 clean | r56 clean | r64 clean | r32 20% noise | r56 20% noise | r64 20% noise |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| D4 | Associativity | 0.0% / 1.3 | 0.0% / 3.4 | 0.0% / 5.6 | 0.0% / 10.2 | 0.3% / 12.5 | 76.3% / 15.0 | 0.0% / 5.6 | 0.3% / 12.5 | 73.9% / 14.9 |
| D4 | Identity | 1.0% / 3.9 | 14.5% / 5.9 | 53.5% / 7.9 | 99.6% / 11.7 | 100.0% / 13.6 | 100.0% / 15.0 | 53.5% / 7.9 | 100.0% / 13.6 | 100.0% / 15.0 |
| C8 | Associativity | 0.0% / 1.4 | 0.0% / 3.4 | 0.0% / 5.7 | 0.0% / 10.4 | 1.0% / 12.8 | 82.5% / 15.2 | 0.0% / 5.7 | 0.9% / 12.8 | 81.5% / 15.1 |
| C8 | Commutativity | 0.0% / 1.6 | 0.0% / 3.8 | 0.0% / 6.8 | 0.0% / 15.6 | 2.4% / 21.3 | 100.0% / 28.0 | 0.0% / 6.8 | 2.3% / 21.3 | 100.0% / 27.9 |
| C8 | Identity | 1.0% / 3.9 | 14.5% / 5.9 | 53.5% / 7.9 | 99.6% / 11.7 | 100.0% / 13.6 | 100.0% / 15.0 | 53.5% / 7.9 | 100.0% / 13.6 | 100.0% / 15.0 |
| Q8 | Associativity | 0.0% / 1.4 | 0.0% / 3.4 | 0.0% / 5.7 | 0.0% / 10.4 | 1.6% / 12.8 | 77.6% / 15.4 | 0.0% / 5.7 | 1.6% / 12.8 | 77.2% / 15.3 |
| Q8 | Identity | 1.0% / 3.9 | 14.5% / 5.9 | 53.5% / 7.9 | 99.6% / 11.7 | 100.0% / 13.6 | 100.0% / 15.0 | 53.5% / 7.9 | 100.0% / 13.6 | 100.0% / 15.0 |
| Z2^3 | Associativity | 0.0% / 1.3 | 0.0% / 3.3 | 0.0% / 5.6 | 0.0% / 10.0 | 0.0% / 12.4 | 69.1% / 14.8 | 0.0% / 5.5 | 0.0% / 12.4 | 68.3% / 14.8 |
| Z2^3 | Commutativity | 0.0% / 1.6 | 0.0% / 3.8 | 0.0% / 6.8 | 0.0% / 15.6 | 2.4% / 21.3 | 100.0% / 28.0 | 0.0% / 6.8 | 2.3% / 21.3 | 100.0% / 27.9 |
| Z2^3 | Identity | 1.0% / 3.9 | 14.5% / 5.9 | 53.5% / 7.9 | 99.6% / 11.7 | 100.0% / 13.6 | 100.0% / 15.0 | 53.5% / 7.9 | 100.0% / 13.6 | 100.0% / 15.0 |
| S | Associativity | 0.0% / 1.1 | 0.0% / 3.0 | 0.0% / 5.3 | 0.0% / 10.2 | 0.5% / 12.7 | 12.0% / 14.1 | 0.0% / 5.2 | 0.5% / 12.7 | 12.3% / 14.1 |
| S | Commutativity | 0.0% / 1.6 | 0.0% / 3.8 | 0.0% / 6.8 | 0.0% / 15.6 | 2.4% / 21.3 | 100.0% / 28.0 | 0.0% / 6.8 | 2.3% / 21.3 | 100.0% / 27.9 |
| S | Identity | 0.4% / 3.6 | 7.7% / 5.4 | 36.5% / 7.1 | 97.8% / 10.7 | 100.0% / 12.4 | 100.0% / 15.0 | 36.3% / 7.1 | 100.0% / 12.4 | 100.0% / 15.0 |
| S | Idempotence | 9.4% / 2.0 | 32.2% / 3.0 | 64.8% / 4.0 | 97.9% / 6.0 | 99.8% / 7.0 | 100.0% / 8.0 | 64.8% / 4.0 | 99.8% / 7.0 | 100.0% / 8.0 |

The registered M6 v2 threshold `k_L=15` for associativity accepted at r56 in only 0–1.6% of the group-world cases and at r64 in 69.1–82.5%; for S, the r64 rate was 12.0%. Commutativity (`k_L=24`) accepted in 2.4% of C8/Z2^3/S cases at r56 and 100% at r64. This measured support places reliable association/commutativity acceptance near **56–64 of 64 pairs**, not at low coverage. These are observed rule-check outcomes on known-law worlds, not demonstrations of discovery.

## Untouched acceptance and inductive risk

V2's [per-law CSV](../results/m6_calibration_v2/m6_structured_calibration_v2.csv) records law-backed acceptance when the changed keys were not touched by an eligible check. These are inductive-risk rates, not detectable FWER hits:

| Candidate family | Untouched accepts / undetectable runs | Rate |
|---|---:|---:|
| Associativity | 10,511 / 48,149,174 | 0.0218% |
| Commutativity | 1,984 / 31,868,446 | 0.0062% |
| Identity:0–7 | 362,199 / 7,074,014 | 5.1201% |
| Idempotence | 151,014 / 1,742,716 | 8.6654% |
| Projection:left/right | 665,434 / 1,427,912 | 46.6019% |
| Constant:0–7 | 1,777,886 / 3,815,779 | 46.5930% |
| All per-law rows, weighted | 2,969,028 / 94,078,041 | 3.1559% |

The held-out family-wise CSV also records **1,030,072 / 7,040,000 = 14.6317%** untouched family acceptances per attempt. Those outcomes remain outside the detectable FWER numerator by the registered definition and must be treated as inductive risk.

## What M6 did not establish

M5's r24–r32 associativity acceptance was calibrated against random tables; M6 v1 then failed when its thresholds were applied across structured near-law sources. V2's passing family-wise calibration is specific to the declared 21-law grammar and the structured nulls used here. It is not zero-hallucination and does not establish broad law discovery.

The M6 cellular hypothesis tissue and its benchmark (plan Steps 3–5) were **not built**. The calibration showed that associativity and commutativity often need 56–64 observed pairs under the structured near-law gate, leaving little unseen-pair evidence at this 64-pair scale. No measured result established a benefit for the cellular architecture over a flat equivalent, so M6 stopped at calibration and true-law availability rather than claiming a discovery system.

Benchmark seeds **0–9 remain unopened**. The M6 closeout is a calibration result and analysis, not an M6 benchmark or a claim of law discovery.
