from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from pathlib import Path

from evals.graders import llm_judge
from evals.judge import JudgeError
from evals.model import Model, ProviderUnavailable
from evals.sandbox import Sandbox
from evals.task import Task


@dataclass(frozen=True)
class Label:
    id: str
    task_id: str
    response: str
    expected: bool


@dataclass(frozen=True)
class Verdict:
    label: Label
    passed: bool | None
    detail: str
    cost: float = 0.0


@dataclass(frozen=True)
class Report:
    verdicts: list[Verdict]
    agreement: float
    kappa: float
    too_strict: int
    too_lenient: int
    errors: int
    cost: float


def load_labels(path: Path) -> list[Label]:
    labels = []
    for line in path.read_text().splitlines():
        if line.strip():
            item = json.loads(line)
            labels.append(
                Label(item["id"], item["task_id"], item["response"], item["human_pass"])
            )
    return labels


def judge_spec(task: Task) -> dict:
    specs = [spec for spec in task.graders if spec["type"] == "llm_judge"]
    if len(specs) != 1:
        raise ValueError(f"{task.id}: expected one llm_judge grader, got {len(specs)}")
    return specs[0]


async def judge_label(label: Label, task: Task, judge: Model) -> Verdict:
    spec = judge_spec(task)
    target = spec.get("target", {"kind": "answer"})
    with Sandbox.create(task.fixtures) as box:
        if target["kind"] == "file":
            box.write(target["path"], label.response)
        try:
            grade = await llm_judge(spec, task, label.response, box, judge)
        except (JudgeError, ProviderUnavailable) as error:
            return Verdict(label, None, str(error))
    return Verdict(label, grade.passed, grade.detail, grade.cost)


async def validate(
    labels: list[Label], tasks: dict[str, Task], judge: Model, concurrency: int = 1
) -> list[Verdict]:
    limit = asyncio.Semaphore(concurrency)

    async def one(label: Label) -> Verdict:
        async with limit:
            return await judge_label(label, tasks[label.task_id], judge)

    return await asyncio.gather(*(one(label) for label in labels))


def cohen_kappa(pairs: list[tuple[bool, bool]]) -> float:
    n = len(pairs)
    observed = sum(a == b for a, b in pairs) / n
    a_yes = sum(a for a, _ in pairs) / n
    b_yes = sum(b for _, b in pairs) / n
    expected = a_yes * b_yes + (1 - a_yes) * (1 - b_yes)
    if expected == 1:
        return 1.0
    return (observed - expected) / (1 - expected)


def report(verdicts: list[Verdict]) -> Report:
    scored = [(v.label.expected, v.passed) for v in verdicts if v.passed is not None]
    if not scored:
        raise ValueError("the judge returned no usable verdicts")
    return Report(
        verdicts=verdicts,
        agreement=sum(a == b for a, b in scored) / len(scored),
        kappa=cohen_kappa(scored),
        too_strict=sum(a and not b for a, b in scored),
        too_lenient=sum(b and not a for a, b in scored),
        errors=len(verdicts) - len(scored),
        cost=sum(v.cost for v in verdicts),
    )
