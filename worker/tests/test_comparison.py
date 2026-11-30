import pytest

from evals.comparison import compare
from evals.experiment import TrialResult

B_WINS = [(f"t{i}", i < 5, True) for i in range(20)]


def trials_for(results):
    return [
        TrialResult("exp", task_id, "v1", config_id, 0, "ok", passed)
        for task_id, a, b in results
        for config_id, passed in (("A", a), ("B", b))
    ]


def test_b_better():
    result = compare(trials_for(B_WINS), "A", "B")

    assert (result.tasks, result.pairs) == (20, 20)
    assert (result.pass_rate_a, result.pass_rate_b) == (0.25, 1.0)
    assert result.diff == 0.75
    assert (result.only_a, result.only_b) == (0, 15)
    assert result.verdict == "B is better"


def test_swapping_configs_flips_the_verdict():
    result = compare(trials_for(B_WINS), "B", "A")

    assert result.diff == -0.75
    assert result.verdict == "A is better"


def test_no_clear_difference_when_ci_crosses_zero():
    mixed = [
        ("t0", True, False),
        ("t1", False, True),
        ("t2", True, True),
        ("t3", False, True),
        ("t4", True, False),
    ]

    assert compare(trials_for(mixed), "A", "B").verdict == "no clear difference"


def test_unknown_config_raises():
    with pytest.raises(ValueError, match="A vs X"):
        compare(trials_for(B_WINS), "A", "X")
