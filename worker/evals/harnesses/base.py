from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from evals.sandbox import Sandbox
from evals.task import Task


class RunEnd(StrEnum):
    ANSWERED = "answered"
    MAX_STEPS = "max_steps"
    TRUNCATED = "truncated"


@dataclass(frozen=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cost: float | None = 0.0

    def __add__(self, other: Usage) -> Usage:
        if self.cost is None or other.cost is None:
            cost = None
        else:
            cost = self.cost + other.cost
        return Usage(
            input_tokens=self.input_tokens + other.input_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
            cost=cost,
        )


@dataclass(frozen=True)
class HarnessResult:
    answer: str | None
    end: RunEnd
    usage: Usage
    events: tuple[dict, ...]


class Harness(Protocol):
    async def run(self, task: Task, workspace: Sandbox) -> HarnessResult: ...
