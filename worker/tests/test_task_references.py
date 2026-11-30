import asyncio
from pathlib import Path

import pytest

from evals.graders import can_grade, grade_all
from evals.sandbox import Sandbox
from evals.task_loader import load_tasks

TASKS = [
    task for task in load_tasks(Path(__file__).parents[2] / "tasks") if can_grade(task)
]


def reference_files(task):
    return {
        path.removeprefix("reference/"): text
        for path, text in task.grading_files.items()
        if path.startswith("reference/") and path != "reference/answer.txt"
    }


@pytest.mark.parametrize("task", TASKS, ids=lambda task: task.id)
def test_reference_solution_passes(task):
    answer = task.grading_files.get("reference/answer.txt")

    with Sandbox.create({**task.fixtures, **reference_files(task)}) as box:
        grades = asyncio.run(grade_all(task, answer, box))

    assert all(grade.passed for grade in grades), grades


@pytest.mark.parametrize("task", TASKS, ids=lambda task: task.id)
def test_doing_nothing_fails(task):
    with Sandbox.create(task.fixtures) as box:
        grades = asyncio.run(grade_all(task, None, box))

    assert not all(grade.passed for grade in grades), grades
