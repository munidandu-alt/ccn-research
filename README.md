# Cellular Cognitive Network (CCN)

Private research into heterogeneous, typed, locally adaptive cognitive architectures. M0/M1 establishes independent CPU baselines before implementing any CCN cells. Status: implementation committed; verification pending.

## Layout

```
ccn/          # types and future local plasticity
experiments/  # hidden D4 world, datasets, Experiment 001
baselines/    # frequency, neural, bounded graph inference
tests/        # M0/M1 regression tests
docs/         # constitution and provisional architecture
.github/workflows/tests.yml
requirements.txt
pytest.ini
```

## Windows PowerShell (Python 3.11)

```powershell
git clone https://github.com/munidandu-alt/ccn-research.git
cd ccn-research
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install torch==2.7.1 --index-url https://download.pytorch.org/whl/cpu
python -m pip install pytest==8.3.5
python -m pip check
python -m pytest -v
python -m experiments.experiment_001 --seeds 1 --test-count 100 --output results/smoke.csv
python -m experiments.experiment_001 --seeds 10 --test-count 1000 --output results/experiment_001.csv
python -m pip freeze > results/environment.txt
```

If activation is blocked, use Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass.

## Experiment 001

Shuffled D4 labels per seed; 2,000 training and 500 validation examples. All models receive the same ordered examples. Entity pools: train 0–99, validation 100–199, test 200–299; distractors 10000+. Compare frequency and neural hidden sizes 16/32/64. Suites A–E cover unseen entities, 2–8 edges, paired dead-end distractors, label noise, and held-out pairs. Raw and aggregate CSV files are produced.

## Freeze checklist

- [ ] All mathematical, isolation, inference and plasticity tests pass.
- [ ] CPU CI passes.
- [ ] One-seed smoke benchmark completes.
- [ ] Ten-seed benchmark completes and environment is recorded.
- [ ] Frequency baseline achieves 100% on clean A/B/C and UNKNOWN on held-out pairs.
- [ ] Review neural results, limitations and seed variability.
- [ ] Tag verified v0.1.0 before M2.

## Limitations

Restricted binary composition grammar; shared graph inference and explicit entity-independent pair extraction; not general intelligence or novel architecture evidence. Graph operations are not FLOPs. Tensor memory excludes Python overhead and peak RAM. Validation is reported, not used for tuning. Ambiguity is tested with controlled cases; no full ambiguity benchmark. Depth is capped at eight edges. No CCN cells or continual learning implemented. Do not claim measured performance before execution.

## M1.1

Install NumPy 2.2.6 in the CPU environment. Run `python -m pytest -v`, then `python -m experiments.experiment_001_m11 --seeds 1 --test-count 100 --output results/m11_smoke.csv` and `python -m experiments.experiment_001_m11 --seeds 10 --test-count 1000 --output results/m11.csv`. Symbolic propagation is sound but incomplete, assumes clean associative observations, and does not certify all possible completions. Neural threshold is selected on seen-pair validation only and frozen during phase two. Forgetting is old accuracy before minus after, in the accuracy column of forgetting rows. No phase-one replay. Depth truncation conservatively returns BUDGET_EXHAUSTED.
