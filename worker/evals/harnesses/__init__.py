from __future__ import annotations

from collections.abc import Callable

from evals.config import Config
from evals.harnesses.base import Harness
from evals.harnesses.baseline import BaselineHarness
from evals.harnesses.hermes import HermesHarness

HARNESSES: dict[str, Callable[[Config], Harness]] = {
    "baseline": BaselineHarness,
    "hermes": HermesHarness,
}


def build_harness(config: Config) -> Harness:
    if config.harness not in HARNESSES:
        raise ValueError(
            f"unknown harness {config.harness!r}; available: {sorted(HARNESSES)}"
        )
    return HARNESSES[config.harness](config)
