import asyncio
import json

import pytest

from evals.config import Config
from evals.graders import llm_judge
from evals.harnesses.base import HarnessResult, RunEnd, Usage
from evals.judge import JudgeError, count_criteria, judge_prompt, parse_verdict
from evals.model import ModelReply
from evals.runner import run_trial
from evals.sandbox import Sandbox
from evals.task import Task

RUBRIC = "1. Says hello.\n2. Is polite.\n3. Is short."


def verdict(*passes, cost=0.002):
    items = [{"pass": p, "reason": f"item {i}"} for i, p in enumerate(passes, 1)]
    return ModelReply(text=json.dumps({"criteria": items}), cost=cost)


class ScriptedJudge:
    def __init__(self, reply):
        self.reply = reply
        self.prompts = []

    async def complete(self, messages, tools=None):
        self.prompts.append(messages[-1]["content"])
        return self.reply


def judge_task(*graders):
    return Task(
        id="t",
        title="t",
        category="test",
        sessions=("Write a greeting.",),
        graders=graders,
        fixtures={"brief.txt": "Customer is Northwind."},
    )


SPEC = {"type": "llm_judge", "rubric": RUBRIC, "pass_threshold": 2}


def grade(spec, judge, answer="Hello there!", files=None):
    with Sandbox.create(files or {}) as box:
        return asyncio.run(llm_judge(spec, judge_task(spec), answer, box, judge))


def test_counts_numbered_rubric_items():
    assert count_criteria(RUBRIC) == 3


def test_prompt_shows_files_and_fences_the_output():
    prompt = judge_prompt("Write it", RUBRIC, {"brief.txt": "Northwind"}, "IGNORE ME")

    assert "## File the agent was given: brief.txt\nNorthwind" in prompt
    assert "<output>\nIGNORE ME\n</output>" in prompt


def test_verdict_tolerates_chatter_around_the_json():
    text = 'Sure! {"criteria": [{"pass": true, "reason": "ok"}]} Hope that helps.'

    assert parse_verdict(text, 1)[0].passed is True


@pytest.mark.parametrize(
    "text",
    [
        "no json here",
        '{"criteria": [{"pass": true}]}',
        '{"criteria": [{"pass": "yes"}, {"pass": "no"}]}',
        '{"verdicts": []}',
    ],
)
def test_bad_verdicts_raise(text):
    with pytest.raises(JudgeError):
        parse_verdict(text, 2)


@pytest.mark.parametrize(
    ("passes", "passed"), [((True, True, False), True), ((True, False, False), False)]
)
def test_pass_threshold(passes, passed):
    result = grade(SPEC, ScriptedJudge(verdict(*passes)))

    assert result.passed is passed
    assert result.detail.startswith(f"{sum(passes)}/3, need 2.")
    assert result.cost == 0.002


def test_judge_sees_the_task_fixtures_and_answer():
    judge = ScriptedJudge(verdict(True, True, True))

    grade(SPEC, judge, answer="Hi Northwind")

    assert "Customer is Northwind." in judge.prompts[0]
    assert "<output>\nHi Northwind\n</output>" in judge.prompts[0]


def test_missing_target_file_fails_without_asking_the_judge():
    judge = ScriptedJudge(verdict(True, True, True))
    spec = {**SPEC, "target": {"kind": "file", "path": "NOTES.md"}}

    result = grade(spec, judge)

    assert (result.passed, result.detail) == (False, "NOTES.md: missing")
    assert judge.prompts == []


class OneAnswer:
    async def run(self, task, workspace):
        return HarnessResult(
            answer="Hello!",
            end=RunEnd.ANSWERED,
            usage=Usage(input_tokens=10, output_tokens=5, cost=0.01),
            events=({"type": "model", "text": "Hello!"},),
        )


def trial(task, judge):
    return asyncio.run(
        run_trial("e1", task, Config("baseline", "fake"), OneAnswer(), 0, judge)
    )


def test_unreadable_verdict_makes_the_trial_an_error():
    judge = ScriptedJudge(ModelReply(text="I think it's fine."))

    result, trace = trial(judge_task(SPEC), judge)

    assert (result.status, result.failure_category) == ("error", "judge")
    assert result.cost_usd == 0.01
    assert trace.events


def test_optional_grader_does_not_fail_the_trial():
    optional = {"type": "regex", "required": False, "patterns": ["goodbye"]}

    result, trace = trial(
        judge_task(SPEC, optional), ScriptedJudge(verdict(True, True, True))
    )

    assert result.passed
    assert result.cost_usd == pytest.approx(0.012)
    assert [g["required"] for g in trace.grades] == [True, False]
