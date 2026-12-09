# M4 CCN-µ Benchmark Report

## Scope and interpretation

The M4 pair-query result is **Store majority lookup + verified plumbing**. M4Store reads support counts accumulated from presented observations and selects their unique majority value. For pair queries it sends that exact-key FACT directly to Ev, which is explicitly configured to accept stamped direct facts, and also sends a compose request whose binding already contains the retrieved value. The direct Store branch can answer without Cp; the task therefore does not measure composition or rule discovery. It demonstrates Store lookup, packet routing, and uncertainty handling.

For that reason, removing Cp, Mx, Gt, or In is expected to have no effect on the single-pair task. `test_m4_single_pair_lookup_is_unchanged_when_cp_mx_gt_or_in_is_ablated` checks that expectation.

The chain fixture is a separate plumbing test in which Cp must do the computation. M4Store retrieves two facts independently: `(a,b) -> middle` and `(middle,c) -> answer`. It sends those facts and a chain request to Cp; it never sends a precomputed composition request or an answer-bearing value. Cp joins the two retrieved premises and is the only primitive allowed to emit the resulting composition. The test verifies both retrieved facts, the Cp origin of the output, and that removing Cp leaves the query unanswered. This chain fixture establishes that the cell path can perform a join; it is not a result from the M1.2 benchmark matrix.

When a Store shard reaches capacity, it emits `STORE_FULL` for each rejected new fact. It does not silently discard overflow.

## Benchmark protocol

The full Step 2 run uses the M1.2 world generator, seeds, train/test splits, regimes, observation repetition and noise settings. It evaluates the same `evaluate` metric function as M1.2. Comparators are Frequency, Neural-32, Constraint-no-law, Constraint-majority, and CCN-µ. Constraint-majority has the associativity prior and is reported separately; CCN-µ has no such prior. Metrics include accuracy, coverage, selective accuracy, abstention/status rates, evaluation time, memory estimate, and available operation counts. CCN-µ also records ticks, packet traffic, drops, training compute and wall-clock timing.

The result CSV and mean/std summary are generated as `results/m4_step2.csv` and `results/m4_step2_summary.csv`.

For the pair lookup path, Ev uses the explicit `accept_direct_facts=True`
configuration. That generic option names no benchmark module; Ev's default
configuration remains Cp-proof-only. The M1 chain request carries its key
stride in the packet, so Cp has no baked-in alphabet size or key layout. The
benchmark adapter orders relation predicates from the query graph endpoints;
Cp then obtains the needed composition facts from St and computes the chain
answer itself.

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

## M1 relation suites and pre-registered checks

The M1 relation suites use **D4 only**; the six-world coverage belongs to the
separate M1.2 pair-query matrix. The ten-seed run uses M1's 2,000/500/1,000 train, validation, and test split;
1,000 examples per chain length 2–8; 1,000 examples per distractor count
0/4/8/16/32; and training noise 0/5/10/20%. It uses the same seeded dataset
generators and training observations as the M1 baselines. Two-phase retention
uses the M1.2 32/32 split in all six worlds and ten seeds. Raw per-seed rows and
mean/std summaries are in `results/m4_m1_suites.csv`,
`results/m4_m1_suites_summary.csv`, `results/m4_continual.csv`, and
`results/m4_continual_summary.csv`.

### Held-out pair suites

The `validation_heldout_training` and `E_unseen_pairs` suites use the M1
`build_heldout_split` generator with the same seeds and test count. On
held-out-training validation, all five models averaged 1.000 accuracy and
coverage. On the held-out operation pairs:

| Model | Accuracy | Coverage | UNKNOWN |
| --- | ---: | ---: | ---: |
| Frequency | 0.0000 | 0.0000 | 1.0000 |
| Neural-32 | 0.0375 | 1.0000 | 0.0000 |
| Constraint-no-law | 0.0000 | 0.0000 | 1.0000 |
| Constraint-majority | 1.0000 | 1.0000 | 0.0000 |
| CCN-µ | 0.0000 | 0.0000 | 1.0000 |

These are 10-seed means over 1,000 queries per seed. Constraint-majority's
result uses its associativity prior; it is not a no-prior comparison. CCN-µ
abstained because its Store had no fact for the held-out composition pair.

### Saturation and path-finding limits

The chain and distractor suites are saturated: standard training contains
observations for all 64 binary predicate pairs. Every model therefore scores
1.000, and these results measure repeated lookup over observed pairs, not
composition learning or generalization. Although Cp executes the supplied
composition chain, these scores do not establish that the network discovered
the operation structure.

Path-finding in the distractor suite is also performed by harness code. CCN's
`path_predicates` adapter orders or classifies paths from query endpoints;
the baseline `infer()` routine performs its own path search. The distractor
scores are therefore not a property of CCN-µ's cell network. When the query
graph has no path, the CCN adapter reports UNKNOWN; with multiple paths it
reports AMBIGUOUS.

With multiple query paths, CCN-µ returns AMBIGUOUS, while `infer()` answers if
all paths agree; M1 data contains no multi-path queries.

### Relation-chain accuracy

| Chain length | Frequency | Neural-32 | Constraint-no-law | Constraint-majority | CCN-µ |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 2 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| 3 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| 4 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| 5 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| 6 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| 7 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| 8 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |

Each value is the mean over 10 seeds, 1,000 examples per seed/length. CCN-µ
matched Frequency in 70/70 paired seed-length checks. In the distractor suite,
all five models scored 1.000 mean accuracy at every level from 0 through 32.

### Noise and continual learning

| Suite | Frequency | Neural-32 | Constraint-no-law | Constraint-majority | CCN-µ |
| --- | ---: | ---: | ---: | ---: | ---: |
| Noise 0% | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| Noise 5% | 1.000 | 0.986 | 1.000 | 1.000 | 1.000 |
| Noise 10% | 1.000 | 0.987 | 1.000 | 1.000 | 1.000 |
| Noise 20% | 1.000 | 0.980 | 1.000 | 1.000 | 1.000 |

Across the 60 world/seed two-phase checks, CCN-µ retained 100% of old correct
answers and retrieved every promoted old pair exactly. Frequency and both
constraint variants also retained 100%; Neural-32 retained 36.88% mean old
accuracy after phase 2. CCN-µ's new-pair accuracy after phase 2 was 1.000.

### Ablations and pre-registered failure criteria

| Chain-suite ablation | Mean accuracy | Mean coverage | Interpretation |
| --- | ---: | ---: | --- |
| Remove Cp | 0.000 | 0.000 | Expected: no cell computes the composition; all 70 cases abstained. |
| Remove Mx | 1.000 | 1.000 | Expected for this exact-key Store retrieval path. |
| Remove Gt | 1.000 | 1.000 | Expected: direct typed route preserves the Cp result. |
| Remove In | 1.000 | 1.000 | Expected: the configured route forwards the proof to Ev. |

All registered failure criteria **PASS**. CCN-µ was not worse than Frequency
on seen pairs, chains, or matched noise cases; it abstained on every unsupported
held-out pair; old-task retention was 100%; and the primitive source/import
check found no `experiments.*` reference. The exact paired counts and
machine-readable decisions are in `results/m4_failure_criteria.csv`. The
single-pair Cp/Mx/Gt/In no-effect control also passes in the M4 unit tests.

### Compute cost

Across the chain suite, CCN-µ averaged 5.65 ms per query versus 0.057 ms for
Frequency (about **98×**), with 7 ticks, 16,318 operations, and 271 packets per
query on average; it dropped no packets. Mean training time was 133.6 ms for
CCN-µ versus 13.2 ms for Frequency (about **10×**). For the separate M1.2
pair-query matrix, the measured evaluation overhead was about **49×** and
training overhead about **6×**. These results show accurate execution of
observed composition facts at substantial runtime cost; they do not show rule
discovery or generalization to unsupported operation pairs.

Per-suite causal trace digests, seed, operation budget, packet/drop counts,
timing, and data-suite labels are retained in the raw CSVs. Full causal logs
remain enabled in unit tests; the benchmark keeps bounded per-query traces and
chains their digests to avoid unbounded memory growth.
