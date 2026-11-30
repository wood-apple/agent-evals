import asyncio
import json

from evals.config import Config
from evals.harnesses.base import HarnessResult, RunEnd, Usage
from evals.model import ProviderUnavailable
from evals.runner import run_trial
from evals.task import Task

CONFIG = Config("baseline", "fake")


def make_task(timeout_s=5):
    return Task(
        id="t",
        title="t",
        category="test",
        sessions=("2+2?",),
        graders=({"type": "exact_match", "expected": "4"},),
        timeout_s=timeout_s,
    )


class FakeHarness:
    def __init__(self, answer="ANSWER: 4", end=RunEnd.ANSWERED, error=None, delay=0):
        self.answer, self.end, self.error, self.delay = answer, end, error, delay

    async def run(self, task, workspace):
        await asyncio.sleep(self.delay)
        if self.error:
            raise self.error
        return HarnessResult(
            answer=self.answer,
            end=self.end,
            usage=Usage(input_tokens=100, output_tokens=20, cost=0.01),
            events=({"type": "model", "text": self.answer},),
        )


def run(harness, task=None):
    return asyncio.run(run_trial("e1", task or make_task(), CONFIG, harness, 0))


def test_passing_trial():
    result, trace = run(FakeHarness())

    assert (result.status, result.passed, result.failure_category) == ("ok", True, None)
    assert (result.input_tokens, result.cost_usd) == (100, 0.01)
    assert trace.grades == [
        {
            "grader": "exact_match",
            "passed": True,
            "required": True,
            "detail": "expected '4', got '4'",
        }
    ]


def test_wrong_answer():
    result, _ = run(FakeHarness(answer="ANSWER: 5"))

    assert (result.status, result.passed, result.failure_category) == (
        "ok",
        False,
        "wrong_answer",
    )


def test_out_of_steps_is_a_failure():
    result, _ = run(FakeHarness(answer=None, end=RunEnd.MAX_STEPS))

    assert (result.status, result.failure_category) == ("ok", "max_steps")


def test_timeout_is_a_failure():
    result, _ = run(FakeHarness(delay=2), task=make_task(timeout_s=1))

    assert (result.status, result.passed, result.failure_category) == (
        "ok",
        False,
        "timeout",
    )


def test_malformed_tool_call_is_a_failure():
    result, _ = run(FakeHarness(error=json.JSONDecodeError("bad", "{", 0)))

    assert (result.status, result.failure_category) == ("ok", "malformed_tool_call")


def test_provider_outage_is_an_error():
    result, _ = run(FakeHarness(error=ProviderUnavailable("groq: 429")))

    assert (result.status, result.passed, result.failure_category) == (
        "error",
        None,
        "provider",
    )


def test_our_bugs_are_errors_not_failures():
    result, _ = run(FakeHarness(error=KeyError("oops")))

    assert (result.status, result.failure_category) == ("error", "crash")
    assert "KeyError" in result.error
