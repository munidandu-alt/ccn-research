# M4 CCN-µ Benchmark Report

## Scope and interpretation

The M4 pair-query result is **Store majority lookup + verified plumbing**. M4Store reads support counts accumulated from presented observations and selects their unique majority value. Its pair path supplies a compose request that already contains that value; Cp fills the supplied binding, while Mx, Gt, and In relay or validate packets and Ev reports the result. This demonstrates engine integration and uncertainty handling. It does not demonstrate composition or rule discovery.

For that reason, removing Cp, Mx, Gt, or In is expected to have no effect on the single-pair task. `test_m4_single_pair_lookup_is_unchanged_when_cp_mx_gt_or_in_is_ablated` checks that expectation.

The chain fixture is a separate plumbing test in which Cp must do the computation. M4Store retrieves two facts independently: `(a,b) -> middle` and `(middle,c) -> answer`. It sends those facts and a chain request to Cp; it never sends a precomputed composition request or an answer-bearing value. Cp joins the two retrieved premises and is the only primitive allowed to emit the resulting composition. The test verifies both retrieved facts, the Cp origin of the output, and that removing Cp leaves the query unanswered. This chain fixture establishes that the cell path can perform a join; it is not a result from the M1.2 benchmark matrix.

When a Store shard reaches capacity, it emits `STORE_FULL` for each rejected new fact. It does not silently discard overflow.

## Benchmark protocol

The full Step 2 run uses the M1.2 world generator, seeds, train/test splits, regimes, observation repetition and noise settings. It evaluates the same `evaluate` metric function as M1.2. Comparators are Frequency, Neural-32, Constraint-no-law, Constraint-majority, and CCN-µ. Constraint-majority has the associativity prior and is reported separately; CCN-µ has no such prior. Metrics include accuracy, coverage, selective accuracy, abstention/status rates, evaluation time, memory estimate, and available operation counts. CCN-µ also records ticks, packet traffic, drops, training compute and wall-clock timing.

The result CSV and mean/std summary are generated as `results/m4_step2.csv` and `results/m4_step2_summary.csv`.

## Results

The full matrix contains 6 worlds, 10 seeds, 8 training regimes, the M1.2
20% noise variants at regimes 32/56/64, and seen/held-out suites: 6,600 model
rows across the five comparators. The summary CSV reports means and standard
deviations across seeds for each world, model, regime, noise level, and suite.

Macro means below average the per-setting scores with equal weight. Held-out
means include the 540 settings with at least one held-out query; the full-table
regime has no held-out pairs and is omitted from those means.

| Comparator | Seen accuracy | Seen coverage | Held-out accuracy | Held-out coverage | 20% noise seen accuracy |
| --- | ---: | ---: | ---: | ---: | ---: |
| Frequency | 1.0000 | 1.0000 | 0.0000 | 0.0000 | 1.0000 |
| Neural-32 | 0.9711 | 1.0000 | 0.1350 | 1.0000 | 0.9001 |
| Constraint-no-law | 0.9989 | 0.9989 | 0.0000 | 0.0000 | 0.9961 |
| Constraint-majority | 0.9989 | 0.9989 | 0.5801 | 0.5801 | 0.9961 |
| CCN-µ | 1.0000 | 1.0000 | 0.0000 | 0.0000 | 1.0000 |

CCN-µ matched Frequency's accuracy on all **660/660** seen-pair settings,
including noisy settings. On unseen pairs it abstained in all 540 tested
settings, as expected for a system with no rule discovery or associativity
prior. Constraint-majority generalizes to unseen pairs by applying its stated
associativity prior; this is reported separately from the no-law comparators.

CCN-µ's mean observed test cost per benchmark setting was 212 ticks, 38,832
operations, and 472 packets, with zero drops. Its mean evaluation wall time was
16.79 ms versus 0.35 ms for Frequency (about **48.6×**), while the M4Store
logical payload estimate averaged 1,742 bytes versus Frequency's 4,096-byte
logical count estimate. These memory figures use different logical accounting
schemes and should not be interpreted as process-heap measurements. Mean
training time was 23.56 ms for CCN-µ and 3.79 ms for Frequency.

The single-pair benchmark does not measure composition, multi-hop accuracy,
continual-learning retention, or rule discovery. The Cp chain fixture is a
separate unit-level integration check; its small synthetic case demonstrates a
two-fact join and the Cp ablation failure, not broad task performance. Those
results must not be conflated with the M1.2 pair-query comparator table.
