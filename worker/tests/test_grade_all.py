import asyncio

import pytest

from evals.graders import can_grade, grade_all
from evals.task import Task


def make_task(*graders):
    return Task(id="t", title="t", category="test", sessions=("q",), graders=graders)


def test_runs_every_grader():
    task = make_task(
        {"type": "exact_match", "expected": "4"}, {"type": "numeric", "expected": 4}
    )

    grades = asyncio.run(grade_all(task, "ANSWER: 4", None))

    assert [(grade.grader, grade.passed) for grade in grades] == [
        ("exact_match", True),
        ("numeric", True),
    ]


def test_can_grade_only_known_graders():
    assert can_grade(make_task({"type": "numeric", "expected": 1}))
    assert not can_grade(make_task({"type": "llm_judge"}))


def test_unknown_grader_fails_loudly():
    with pytest.raises(ValueError, match="llm_judge"):
        asyncio.run(grade_all(make_task({"type": "llm_judge"}), "ANSWER: x", None))
