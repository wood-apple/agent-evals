import asyncio
import json

import pytest

from evals.judge_validation import (
    Label,
    Verdict,
    cohen_kappa,
    judge_label,
    load_labels,
    report,
)
from evals.model import ModelReply, ProviderUnavailable
from evals.task import Task

RUBRIC = "1. Says hello.\n2. Is short."


class ScriptedJudge:
    def __init__(self, *passes, error=None):
        self.passes = passes
        self.error = error
        self.prompts = []

    async def complete(self, messages, tools=None):
        self.prompts.append(messages[-1]["content"])
        if self.error:
            raise self.error
        items = [{"pass": p, "reason": "r"} for p in self.passes]
        return ModelReply(text=json.dumps({"criteria": items}), cost=0.01)


def task(target=None):
    spec = {"type": "llm_judge", "rubric": RUBRIC, "pass_threshold": 2}
    if target:
        spec["target"] = target
    return Task(
        id="t",
        title="t",
        category="test",
        sessions=("Write a greeting.",),
        graders=(spec,),
        fixtures={"brief.txt": "Northwind"},
    )


def label(expected=True, response="Hello!"):
    return Label("t-01", "t", response, expected)


def verdict(expected, passed, cost=0.0):
    return Verdict(label(expected), passed, "", cost)


def test_loads_labels_and_skips_blank_lines(tmp_path):
    path = tmp_path / "labels.jsonl"
    item = {"id": "a", "task_id": "t", "response": "Hi", "human_pass": False}
    path.write_text(json.dumps(item) + "\n\n")

    assert load_labels(path) == [Label("a", "t", "Hi", False)]


def test_kappa_is_one_for_perfect_agreement():
    assert cohen_kappa([(True, True), (False, False)]) == 1.0


def test_kappa_is_zero_for_a_judge_that_always_passes():
    pairs = [(True, True), (False, True), (False, True), (True, True)]

    assert cohen_kappa(pairs) == 0.0


def test_kappa_when_both_raters_always_agree_on_one_class():
    assert cohen_kappa([(True, True), (True, True)]) == 1.0


def test_kappa_matches_a_worked_example():
    pairs = (
        [(True, True)] * 20
        + [(True, False)] * 5
        + [(False, True)] * 10
        + [(False, False)] * 15
    )

    assert cohen_kappa(pairs) == pytest.approx(0.4)


def test_report_splits_misses_and_leaves_out_errors():
    result = report(
        [
            verdict(True, True, cost=0.01),
            verdict(True, False, cost=0.01),
            verdict(False, True),
            verdict(False, False),
            verdict(False, None),
        ]
    )

    assert result.agreement == 0.5
    assert (result.too_strict, result.too_lenient, result.errors) == (1, 1, 1)
    assert result.cost == pytest.approx(0.02)


def test_report_needs_at_least_one_usable_verdict():
    with pytest.raises(ValueError):
        report([verdict(True, None)])


def test_judges_an_answer_label():
    judge = ScriptedJudge(True, True)

    result = asyncio.run(judge_label(label(), task(), judge))

    assert result.passed is True
    assert "<output>\nHello!\n</output>" in judge.prompts[0]


def test_writes_the_response_to_the_target_file():
    judge = ScriptedJudge(True, False)
    target = {"kind": "file", "path": "NOTES.md"}

    result = asyncio.run(judge_label(label(response="# Notes"), task(target), judge))

    assert result.passed is False
    assert "<output>\n# Notes\n</output>" in judge.prompts[0]


@pytest.mark.parametrize(
    "judge",
    [ScriptedJudge(True), ScriptedJudge(error=ProviderUnavailable("down"))],
)
def test_judge_failures_become_errors_not_fails(judge):
    result = asyncio.run(judge_label(label(), task(), judge))

    assert result.passed is None
    assert result.detail
