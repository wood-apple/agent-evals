from __future__ import annotations

from collections import defaultdict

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
