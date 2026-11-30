from __future__ import annotations

from dataclasses import dataclass

from evals.experiment import TrialResult
from evals.stats import bootstrap_ci, mcnemar, mean_diff, paired_outcomes


@dataclass(frozen=True)
class Comparison:
    a_id: str
    b_id: str
    tasks: int
    pairs: int
    pass_rate_a: float
    pass_rate_b: float
    diff: float
    ci_low: float
    ci_high: float
    only_a: int
    only_b: int
    p_value: float

    @property
    def verdict(self) -> str:
        if self.ci_low > 0:
            return "B is better"
        if self.ci_high < 0:
            return "A is better"
        return "no clear difference"


def compare(trials: list[TrialResult], a_id: str, b_id: str) -> Comparison:
    pairs = paired_outcomes(trials, a_id, b_id)
    flat = [pair for group in pairs.values() for pair in group]

    if not flat:
        raise ValueError(f"no paired ok trials for {a_id} vs {b_id}")

    low, high = bootstrap_ci(pairs)
    only_a, only_b, p_value = mcnemar(pairs)
    return Comparison(
        a_id=a_id,
        b_id=b_id,
        tasks=len(pairs),
        pairs=len(flat),
        pass_rate_a=sum(a for a, _ in flat) / len(flat),
        pass_rate_b=sum(b for _, b in flat) / len(flat),
        diff=mean_diff(pairs.values()),
        ci_low=low,
        ci_high=high,
        only_a=only_a,
        only_b=only_b,
        p_value=p_value,
    )
