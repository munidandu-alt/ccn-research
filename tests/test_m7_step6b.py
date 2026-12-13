from experiments.experiment_010_m7_step6b import fault_units, parallel_depth, wilson_interval


def test_registered_fault_unit_draws_are_deterministic_nested_and_sized():
    seed = 30_200_000
    five = fault_units(seed, 0.05)
    ten = fault_units(seed, 0.10)
    twenty = fault_units(seed, 0.20)
    assert len(five) == 2
    assert len(ten) == 3
    assert len(twenty) == 6
    assert five == fault_units(seed, 0.05)
    assert ten[:2] == five
    assert twenty[:3] == ten


def test_parallel_depth_is_sum_of_each_ticks_maximum_cell_cost():
    assert parallel_depth({1: {"mx00": 8, "in0": 3}, 2: {"ev0": 5}, 3: {}}) == 13


def test_wilson_interval_reports_zero_event_uncertainty():
    low, high = wilson_interval(0, 10)
    assert low == 0
    assert 0.27 < high < 0.29
