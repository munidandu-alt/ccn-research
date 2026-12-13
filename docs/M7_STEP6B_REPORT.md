# M7 Step 6b: cell-metric smoke

## Scope and protocol

This is the registered smoke only; it does not open the holdout or start Step 7. `M7_OPEN_HOLDOUT` was unset throughout. The run used the existing Step 4 primary smoke configuration: 64,000 normal training blocks, sample seed `30,900,002`, 2,523 candidates, source commit `5b10863bd395e996d27b35ead799791173885908`.

The fault-free run was followed by dropout runs at 5%, 10%, and 20% of the 28 check-executing cells (16 Mx, 8 In, 4 Ev). Dropout began after the first 64-block chunk drained. The registered 10% condition used ten fault draws (`30,200,000`–`30,200,009`); 5% and 20% were one-draw smoke checks each. A “lost decision” is a fault-free accepted candidate no longer accepted in the faulted run. An “unexpected acceptance” is an acceptance absent from the fault-free run. All confidence intervals below are 95% Wilson intervals for run-level proportions, except the 10%-dropout means, which use a two-sided Student-t interval across the ten fault draws (df=9). These intervals describe variation over fault draws on this one fixed sample, not population-level uncertainty.

## Results

| Metric / condition | Observed result | 95% interval and interpretation |
|---|---:|---|
| Fault-free accepted records | 229 / 2,523; 0 unexpected; 0 packets dropped | One fixed smoke sample; a population CI is not estimable from this single sample. |
| M-F at 5% (2 cells, 1 draw) | 229 lost; 0 accepted; 0 unexpected | Any-loss event: 1/1 draws, Wilson 20.7%–100%. One draw is only a smoke check. |
| M-F at 10% (3 cells, 10 draws) | Each draw lost all 229 baseline acceptances; 0 accepted and 0 unexpected in every draw | Any-loss event: 10/10, Wilson 72.2%–100%. Unexpected-acceptance event: 0/10, Wilson 0%–27.8%. This does not establish a low population failure rate. |
| M-F at 20% (6 cells, 1 draw) | 229 lost; 0 accepted; 0 unexpected | Any-loss event: 1/1 draws, Wilson 20.7%–100%. One draw is only a smoke check. |
| M-D, fault-free critical-path operations | 83,363,284 operations; 4,004 ticks | Exact for this one run; interval not estimable from one fixed sample. Definition: sum across ticks of the maximum operations charged to one cell per tick. |
| M-D, 10% dropout critical-path operations | Mean 83,358,213; range 83,358,212–83,358,214 across 10 draws | t 95% CI for mean: 83,358,212.1–83,358,213.5. This is conditional on the same fixed sample and the registered fault draws. |
| M-R retraction cost | Not measured | The fixed-n tissue has no streaming retraction/invalidation API, so no retraction event can be injected and timed. It is not zero-cost; it is unavailable in this implementation. |
| Matched flat-system fault/depth comparison | Not measured | This smoke runs the EGCRN tissue only. It does not execute Flat-N-par/Flat-N-seq with matching worker or shard dropouts, so the M-F and M-D comparison ratios and the 2× C3 gate cannot be evaluated here. |
| Replication factor r=2 | Not measured | The current tissue graph has no replicated candidate assignments. |

For context, the fault-free tissue used 187,833,838 total operations, 4,728,106 packets, 0 dropped packets, and 178.0 seconds wall / 176.7 seconds process CPU. Across the ten 10%-dropout draws, total operations averaged 172,054,778 (t 95% CI 167,612,951–176,496,605); wall time averaged 163.9 seconds (159.3–168.5), and process CPU averaged 162.6 seconds (158.0–167.2). Child CPU time was 0. The whole smoke's recorded instrumentation interval was 2,144.9 seconds wall and 2,127.8 seconds process CPU.

## Interpretation and limits

All tested dropouts prevented every one of the 229 fault-free accepted records from being accepted, and none created a new acceptance. The 10-run 95% interval is wide, and the fault-free and faulted rows reuse one training sample. This is a smoke-level safety observation, not evidence that the cellular implementation is more robust than a flat implementation. The large number of lost records also means this dropout setup does not demonstrate graceful degradation.

Parallel depth was measured from per-cell operation charges in the engine. No Flat-N-par parallel-depth value was collected, so no cellular speedup or C3 win is claimed. Retraction remains unmeasurable until the tissue supports a streaming update and invalidation path. The holdout stayed sealed, and Step 7 was not started.
