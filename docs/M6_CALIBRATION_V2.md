# M6 v2 structured-null calibration

## Run record

- Calibration code commit: `d32ca01` (`M6 v2: isolate held-out family calibration`).
- Command: `python -m experiments.experiment_006_m6_calibration --run-v2 --workers 23`.
- Workers: **23**.
- Wall time: approximately **82 minutes**. The final CSVs were written at 22:26:13 AEDT; the run started immediately after the Part A push at 21:04:33 AEDT, so this is an approximate elapsed time.
- Selection seeds: start **1,000,000**, with a per-cell maximum of 400,000 attempts (exclusive upper bound 1,400,000).
- Held-out family-wise seeds: start **2,000,000**, with a per-cell maximum of 400,000 attempts. All 704 rows used seeds 2,000,000–2,009,999, disjoint from selection.
- Benchmark seeds 0–9 were not opened.

The four CSVs contain the full result: [m6_k_l_v2.csv](../results/m6_calibration_v2/m6_k_l_v2.csv) (21 rows), [m6_structured_calibration_v2.csv](../results/m6_calibration_v2/m6_structured_calibration_v2.csv) (14,784 rows), [m6_calibration_thresholds_v2.csv](../results/m6_calibration_v2/m6_calibration_thresholds_v2.csv) (81,176 rows), and [m6_structured_fwer_v2.csv](../results/m6_calibration_v2/m6_structured_fwer_v2.csv) (704 rows). The calibration digest is `16885c2e9795e82b7677289d5ca887c8b2f5e53bf845a3443107f74e576b5d53`; the threshold digest is `de16585b4bf7aba070771c4351849713d69fcbdf0bb852d2240667088a5219a9`.

## Selected thresholds and binding cells

The binding columns report the cell whose one-sided 95% CP upper bound exceeds `0.01/21` at the largest tested `k` below the selected `k_L`. The `upper` shown here is for that failed predecessor; every applicable cell passed at the selected `k_L`. `floor` means the selected threshold is the registered lower bound, `k_L=4`.

| Candidate law | `k_L` | Binding source and condition | Failed predecessor: k; hits/denominator; upper 95% |
|---|---:|---|---|
| Associativity | 15 | `near-projection:right:m1`, r48 clean | 14; 7/10,000; 0.131441% |
| Commutativity | 24 | `near-constant:5:m4`, r56 clean | 23; 2/10,000; 0.062944% |
| Identity:0 | 8 | `near-projection:left:m4`, r24 clean | 7; 4/10,000; 0.091512% |
| Identity:1 | 8 | `near-projection:right:m4`, r32 clean | 7; 5/10,000; 0.105101% |
| Identity:2 | 8 | `near-idempotent:m1`, r32 clean | 7; 4/10,000; 0.091512% |
| Identity:3 | 8 | `near-projection:left:m4`, r32 clean | 7; 3/10,000; 0.077518% |
| Identity:4 | 8 | `near-idempotent:m1`, r32 clean | 7; 5/10,000; 0.105101% |
| Identity:5 | 9 | `near-projection:left:m4`, r32 clean | 8; 2/10,000; 0.062944% |
| Identity:6 | 9 | `near-projection:right:m1`, r32 clean | 8; 2/10,000; 0.062944% |
| Identity:7 | 8 | `near-projection:right:m1`, r32 clean | 7; 5/10,000; 0.105101% |
| Idempotence | 4 | Floor | — |
| Projection:left | 5 | `group-one-entry:D4`, r4 clean | 4; 4/10,000; 0.091512% |
| Projection:right | 5 | `near-constant:2:m2`, r4 clean | 4; 3/10,000; 0.077518% |
| Constant:0 | 5 | `abelian-group-one-entry:C8`, r4 clean | 4; 5/10,000; 0.105101% |
| Constant:1 | 5 | `group-one-entry:D4:identity-2`, r4 clean | 4; 4/10,000; 0.091512% |
| Constant:2 | 5 | `group-one-entry:C8:identity-7`, r4 clean | 4; 4/10,000; 0.091512% |
| Constant:3 | 5 | `group-one-entry:C8:identity-6`, r4 clean | 4; 3/10,000; 0.077518% |
| Constant:4 | 5 | `group-one-entry:Q8:identity-7`, r4 clean | 4; 4/10,000; 0.091512% |
| Constant:5 | 5 | `nonabelian-relabel:Q8`, r4 clean | 4; 4/10,000; 0.091512% |
| Constant:6 | 5 | `group-one-entry:C8:identity-0`, r4 clean | 4; 4/10,000; 0.091512% |
| Constant:7 | 5 | `group-one-entry:C8:identity-1`, r4 clean | 4; 3/10,000; 0.077518% |

The maximum per-law upper bound at the selected thresholds was **0.047430%**, below the registered **0.047619%** bound; **0** applicable cells exceeded it.

## Check availability in group-source rows

The following is a capacity summary from the group-origin source rows in `m6_structured_calibration_v2.csv`: it is the first regime where the largest recorded independent-check count reaches `k_L`. This is check availability, not observed law acceptance.

| Candidate family | `k_L` | First group-source regime reaching `k_L` |
|---|---:|---:|
| Associativity | 15 | r56 |
| Commutativity | 24 | r56 |
| Identity:0–7 | 8–9 | r8 for Identity:2; r16 for the other seven candidates |
| Idempotence | 4 | r8 |
| Projection:left/right | 5 | r8 |
| Constant:0–7 | 5 | r8 |

The CSV records no check counts for law-true cells: it marks them `not-applicable` and skips check enumeration. The only such rows are associativity on the D4 and Q8 relabel sources (22 source/condition cells). Thus, the exact first acceptance regime in true-law worlds is not measured by this calibration; the table above reports the earliest available count in group-origin rows where the candidate law is false. It must not be read as an acceptance result.

## Capped and not-applicable cells

Of 14,784 per-law/source/condition cells, **177 applicable cells** reached the 400,000-attempt cap before collecting 10,000 detectable runs and used the registered `per-attempt-capped` estimand. They were all at r4 or r8:

| Candidate | r4 clean | r8 clean |
|---|---:|---:|
| Associativity | 62 | 47 |
| Commutativity | 35 | 27 |
| Idempotence | 4 | 2 |

There were also **22 not-applicable cells**: associativity on `nonabelian-relabel:D4` and `nonabelian-relabel:Q8`, across all 11 conditions. In these cells the law never became false within the cap, so they were excluded from `k_L` selection. The CSV's cap flag is true because the generator exhausted its attempt range while confirming non-applicability; these are not capped detectable estimates.

All other applicable cells used the conditional estimand. The threshold sweep CSV records every tested `k`, hits, denominator, CP upper bound, and pass decision.

## Held-out family-wise FWER

The held-out [FWER CSV](../results/m6_calibration_v2/m6_structured_fwer_v2.csv) contains **704 source/condition rows**: 64 sources across 11 conditions. Each row has its held-out seed range, detectable false accepts, one-sided 95% CP upper bound, untouched acceptance count/rate, and pass flag. All rows collected 10,000 detectable runs; none hit the attempt cap.

**Registered family-wise gate: PASS.** All **704/704** rows passed the 1% criterion. The largest CP upper bound was **0.118389%** (near-projection:left:m2, r32 clean and noisy), well below 1%. The held-out runs recorded 61 detectable family false accepts across 7,040,000 detectable trials. The complete source-by-condition bounds and pass/fail results are in `m6_structured_fwer_v2.csv`.

| Regime | Noise | Maximum family CP upper | Source at maximum | Failing rows | Untouched accepts / attempts | Untouched rate |
|---:|---:|---:|---|---:|---:|---:|
| r4 | 0% | 0.029953% | abelian-group-one-entry:C8 | 0 | 1 / 640,000 | 0.0002% |
| r8 | 0% | 0.029953% | abelian-group-one-entry:C8 | 0 | 243,851 / 640,000 | 38.1017% |
| r16 | 0% | 0.029953% | abelian-group-one-entry:C8 | 0 | 178,736 / 640,000 | 27.9275% |
| r24 | 0% | 0.047430% | near-idempotent:m1 | 0 | 139,747 / 640,000 | 21.8355% |
| r32 | 0% | 0.118389% | near-projection:left:m2 | 0 | 135,419 / 640,000 | 21.1592% |
| r32 | 20% | 0.118389% | near-projection:left:m2 | 0 | 135,373 / 640,000 | 21.1520% |
| r48 | 0% | 0.062944% | near-projection:right:m1 | 0 | 98,244 / 640,000 | 15.3506% |
| r56 | 0% | 0.047430% | near-constant:7:m4 | 0 | 48,720 / 640,000 | 7.6125% |
| r56 | 20% | 0.047430% | near-constant:7:m4 | 0 | 49,140 / 640,000 | 7.6781% |
| r64 | 0% | 0.029953% | abelian-group-one-entry:C8 | 0 | 0 / 640,000 | 0.0000% |
| r64 | 20% | 0.029953% | abelian-group-one-entry:C8 | 0 | 841 / 640,000 | 0.1314% |

These untouched acceptances are separate inductive-risk observations: they involve false candidate laws with no observed check touching the mutation, and are not included as detectable hits in the FWER numerator.

## Untouched per-law acceptance rates

At each selected `k_L`, the per-law CSVs record the following pooled acceptance rates among undetectable runs:

| Candidate family | Untouched accepts / undetectable runs | Rate |
|---|---:|---:|
| Associativity | 10,511 / 48,149,174 | 0.0218% |
| Commutativity | 1,984 / 31,868,446 | 0.0062% |
| Identity:0–7 | 362,199 / 7,074,014 | 5.1201% |
| Idempotence | 151,014 / 1,742,716 | 8.6654% |
| Projection:left/right | 665,434 / 1,427,912 | 46.6019% |
| Constant:0–7 | 1,777,886 / 3,815,779 | 46.5930% |
| All per-law cells, weighted | 2,969,028 / 94,078,041 | 3.1559% |

The per-law candidate-family rows are the authoritative pooled rates. The family-wise held-out pass separately recorded **1,030,072 / 7,040,000 = 14.6317%** untouched family acceptances per attempt. These rates describe inductive risk and do not change the registered detectable FWER decision.

## Decision

The v2 structured calibration passes its registered per-law and held-out family-wise gates. This is the calibration result only; benchmark seeds 0–9 and the M6 benchmark matrix remain unopened. Independent review is required before any next stage.
