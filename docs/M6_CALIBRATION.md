# M6 structured-null calibration results

## Run record

- Source commit: `7819fd4` (`M6 calibration: add capped per-attempt estimand`).
- Command: `python -m experiments.experiment_006_m6_calibration --run --workers 23 --output-dir results/m6_calibration` (executed with the repository virtual environment).
- Workers: **23** (24 reported physical cores minus one).
- Successful run wall time: **2,956.482 seconds** (**49m 16.482s**).
- Calibration seeds begin at 12,000; benchmark seeds 0–9 were not opened.
- The first execution completed its computation but failed at final directory creation with `PermissionError`; it wrote no files. The same committed code, command parameters, and seeds were rerun with permission to write the requested results directory. The wall time above is for the successful rerun.

The four CSVs are the complete per-condition record: `m6_k_l.csv` (21 candidates), `m6_structured_calibration.csv` (704 rows), `m6_calibration_thresholds.csv` (2,766 threshold rows), and `m6_structured_fwer.csv` (704 rows). The frozen calibration digest is `fa3a4d13387efb93d2648474dd13a387d12505e5a5334736c0f220c1836aa2b3`; the threshold-table digest is `3fc693813650cd9a10468e5884f2f19a8c0a747c028e2d8e7ab24bed97f289e7` (both from `m6_k_l.csv`).

## Thresholds and check availability

Every candidate received a `k_L`. The maximum selected-threshold per-law upper bound was **0.029953%**, below the registered **0.047619%** limit. Associativity selected `k_L=9`; commutativity selected `k_L=10`; all identity, idempotence, projection, and constant candidates selected the floor `k_L=4`.

The table gives maximum independent-check availability across clean source conditions for each law family. For parameterized families, the entry is the range across candidates. Exact per-law/source/condition minimum, mean, and maximum values, including noisy conditions, are in `m6_structured_calibration.csv`.

| Law family | r4 | r8 | r16 | r24 | r32 | r48 | r56 | r64 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Associativity | 1 | 2 | 4 | 6 | 8 | 13 | 16 | 18 |
| Commutativity | 2 | 3 | 6 | 9 | 13 | 20 | 26 | 28 |
| Identity (8 elements) | 4 | 7–8 | 10–11 | 12 | 14 | 15 | 15 | 15 |
| Idempotence | 4 | 5 | 7 | 8 | 8 | 8 | 8 | 8 |
| Projection (left/right) | 4 | 8 | 16 | 24 | 32 | 48 | 56 | 64 |
| Constant (8 values) | 4 | 8 | 16 | 24 | 32 | 48 | 56 | 64 |

Ten per-law conditions reached the 400,000-attempt cap and used the registered `per-attempt-capped` estimand. Each had zero detectable false accepts and an upper bound of **0.000749%**, so all ten passed the per-law limit:

| Law | Source | Regime | Detectable / attempts | `k_L` |
|---|---|---:|---:|---:|
| Associativity | C8 one-entry | r4 | 253 / 400,000 | 9 |
| Associativity | C8 one-entry | r8 | 3,860 / 400,000 | 9 |
| Associativity | D4 one-entry | r4 | 237 / 400,000 | 9 |
| Associativity | D4 one-entry | r8 | 3,822 / 400,000 | 9 |
| Associativity | Q8 one-entry | r4 | 240 / 400,000 | 9 |
| Associativity | Q8 one-entry | r8 | 3,832 / 400,000 | 9 |
| Commutativity | C8 abelian one-entry | r4 | 1,185 / 400,000 | 10 |
| Commutativity | C8 abelian one-entry | r8 | 5,572 / 400,000 | 10 |
| Commutativity | Z2³ abelian one-entry | r4 | 1,197 / 400,000 | 10 |
| Commutativity | Z2³ abelian one-entry | r8 | 5,539 / 400,000 | 10 |

## Family-wise error results

The direct family-wise criterion **failed**: **19 of 704** condition rows exceeded the registered 1% upper-bound limit. The maximum was **2.150828%**. All 704 rows used the conditional estimand; none needed the capped family-wise fallback.

| Regime | Noise | Rows | Maximum family-wise CP upper | Failing rows |
|---:|---:|---:|---:|---:|
| r4 | 0% | 64 | 0.337359% | 0 |
| r8 | 0% | 64 | 0.463777% | 0 |
| r16 | 0% | 64 | 1.330610% | 4 |
| r24 | 0% | 64 | 1.060608% | 1 |
| r32 | 0% | 64 | 2.150828% | 7 |
| r32 | 20% | 64 | 2.066180% | 7 |
| r48 | 0% | 64 | 0.372151% | 0 |
| r56 | 0% | 64 | 0.337359% | 0 |
| r56 | 20% | 64 | 0.325698% | 0 |
| r64 | 0% | 64 | 0.029953% | 0 |
| r64 | 20% | 64 | 0.091512% | 0 |

The failures group as follows; the exact target-law/source/regime/noise CP bounds are in `m6_structured_fwer.csv`.

| Target law | Regime | Noise | Failing source rows | Maximum CP upper |
|---|---:|---:|---:|---:|
| Idempotence | r32 | 0% | 2 | 2.150828% |
| Idempotence | r32 | 20% | 2 | 2.066180% |
| Projection left | r16 | 0% | 2 | 1.147291% |
| Projection left | r32 | 0% | 2 | 1.555717% |
| Projection left | r32 | 20% | 2 | 1.566405% |
| Projection right | r16 | 0% | 2 | 1.330610% |
| Projection right | r24 | 0% | 1 | 1.060608% |
| Projection right | r32 | 0% | 3 | 1.981423% |
| Projection right | r32 | 20% | 3 | 1.939002% |

## Untouched acceptance rates

These are observed acceptance counts divided by undetectable runs at each selected `k_L`, pooled over source/regime/noise rows in the CSV. They quantify inductive risk when changed facts are not touched by a law check.

| Law family | Untouched accepts / runs | Rate |
|---|---:|---:|
| Associativity | 18,546 / 2,786,941 | 0.6655% |
| Commutativity | 31,797 / 2,174,508 | 1.4623% |
| Identities (8 elements) | 1,451,788 / 7,027,258 | 20.6594% |
| Idempotence | 27,198 / 480,580 | 5.6594% |
| Projections (left/right) | 958,263 / 958,263 | 100.0000% |
| Constants (8 values) | 3,806,622 / 3,806,622 | 100.0000% |
| All per-law rows, weighted | 6,294,214 / 17,234,172 | 36.5217% |

In the family-wise CSV, untouched false acceptance was recorded in 6,961,800 of 20,775,596 total attempts (**33.5095%**). These descriptive inductive-risk rates are separate from the detectable FWER bound.

**Decision:** the per-law thresholds, including all capped per-attempt conditions, met their registered bounds. The direct family-wise 1% criterion did not. This is a calibration failure to report for review; no thresholds were altered after the run, and no benchmark seed 0–9 was run.

## Post-hoc explanation of the v1 failure

The per-law `k_L` values were calibrated only against each law's own structured-null sources. The family-wise pass then applied every law to every source, so those source-specific per-law bounds did not cover the cross-law/source family and the union-bound argument did not apply.

The reproduced false acceptances have concrete structural causes:

- **Associativity (`k_L=9`)** was falsely accepted on near-projection and near-idempotent tables. Projections are associative, and changing only one to four entries can leave the touched associativity checks satisfied. The CSV records, for example, near-idempotent `m1` at r32 with **191/191** detectable family hits, and near-right-projection `m1` at r32 with **154/175**.
- **Identity (`k_L=4`)** was falsely accepted on near-projection tables at r16–r32. A right projection satisfies `f(e,x)=x` for every `e`, so about four row-`e` facts can pass while the corresponding column facts remain unobserved. Mutations may also write values that satisfy the identity check; for example, at seed 12063, `f(2,4)=2`, matching identity element 4.

Thus, the single-key argument that a touched changed value is necessarily a violation holds only when the candidate is the target law that the mutation falsifies. It does not guarantee rejection of a different law. These findings explain the already-recorded v1 failure; they do not alter its thresholds, CSVs, or decision.
