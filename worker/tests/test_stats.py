import pytest

from evals.experiment import TrialResult
from evals.stats import bootstrap_ci, mcnemar, mean_diff, paired_outcomes

PATTERN = [(True, True), (False, True), (False, True), (True, False)]


def trial(config_id, task_id, index, passed, status="ok"):
    return TrialResult("exp", task_id, "v1", config_id, index, status, passed)


def repeated(times):
    return {f"t{i}": [PATTERN[i % 4]] for i in range(4 * times)}


def test_pair_line_up_by_task_trial_and_skip_errors():
    trials = [
        trial("B", "roman", 0, False),
        trial("A", "roman", 0, True),
        trial("A", "roman", 1, True),
        trial("B", "roman", 1, True),
        trial("A", "primes", 0, False),
        trial("B", "primes", 0, True),
        trial("A", "primes", 1, None, status="error"),
        trial("B", "primes", 1, True),
    ]
    assert paired_outcomes(trials, "A", "B") == {
        "roman": [(True, False), (True, True)],
        "primes": [(False, True)],
    }


def test_other_configs_are_ignored():
    trials = [
        trial("A", "t", 0, True),
        trial("B", "t", 0, True),
        trial("C", "t", 0, False),
    ]
    assert paired_outcomes(trials, "A", "B") == {"t": [(True, True)]}


def test_mean_diff_is_B_minus_A():
    groups = [[(False, True), (False, True)], [(True, True), (True, False)]]

    assert mean_diff(groups) == 0.25


def test_ci_brackets_the_observed_difference():
    pairs = repeated(5)
    low, high = bootstrap_ci(pairs)

    assert low < mean_diff(pairs.values()) < high


def test_ci_narrows_with_more_tasks():
    small_low, small_high = bootstrap_ci(repeated(1))
    big_low, big_high = bootstrap_ci(repeated(10))

    assert big_high - big_low < small_high - small_low


def test_ci_is_reproducible_with_a_seed():
    assert bootstrap_ci(repeated(5), seed=7) == bootstrap_ci(repeated(5), seed=7)


@pytest.mark.parametrize(
    ("only_a", "only_b", "p"),
    [(3, 15, 0.0075), (8, 10, 0.8145), (0, 5, 0.0625), (9, 9, 1.0), (0, 0, 1.0)],
)
def test_mcnemar_exact_p_values(only_a, only_b, p):
    pairs = {
        "t": [(True, False)] * only_a + [(False, True)] * only_b + [(True, True)] * 4
    }

    assert mcnemar(pairs) == (only_a, only_b, pytest.approx(p, abs=1e-4))
