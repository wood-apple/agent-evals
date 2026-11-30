from __future__ import annotations

import math
import random
from collections import defaultdict
from collections.abc import Iterable

from evals.experiment import TrialResult

Pair = tuple[bool, bool]


def paired_outcomes(
    trials: list[TrialResult], a_id: str, b_id: str
) -> dict[str, list[Pair]]:
    passed = {
        (t.config_id, t.task_id, t.trial_index): bool(t.passed)
        for t in trials
        if t.status == "ok"
    }
    pairs: dict[str, list[Pair]] = defaultdict(list)
    for task_id, trial_index in sorted({(t.task_id, t.trial_index) for t in trials}):
        a = passed.get((a_id, task_id, trial_index))
        b = passed.get((b_id, task_id, trial_index))
        if a is not None and b is not None:
            pairs[task_id].append((a, b))
    return dict(pairs)


def mean_diff(groups: Iterable[list[Pair]]) -> float:
    flat = [pair for group in groups for pair in group]
    return sum(b - a for a, b in flat) / len(flat)


def bootstrap_ci(
    pairs: dict[str, list[Pair]],
    n_resamples: int = 10_000,
    confidence: float = 0.95,
    seed: int = 0,
) -> tuple[float, float]:
    rng = random.Random(seed)
    tasks = list(pairs.values())
    diffs = sorted(
        mean_diff(rng.choices(tasks, k=len(tasks))) for _ in range(n_resamples)
    )
    tail = (1 - confidence) / 2
    low = diffs[int(tail * n_resamples)]
    high = diffs[int((1 - tail) * n_resamples) - 1]
    return low, high


def mcnemar(pairs: dict[str, list[Pair]]) -> tuple[int, int, float]:
    flat = [pair for group in pairs.values() for pair in group]
    only_a = sum(a and not b for a, b in flat)
    only_b = sum(b and not a for a, b in flat)
    n = only_a + only_b
    if n == 0:
        return only_a, only_b, 1.0
    k = min(only_a, only_b)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2**n
    return only_a, only_b, min(1.0, 2 * tail)
