import asyncio

import pytest

from evals.config import Config, Settings
from evals.harnesses.baseline import BaselineHarness
from evals.model import ModelReply, StopReason, ToolCall
from evals.sandbox import Sandbox
from evals.skills import load_skills, parse_skill
from evals.task import Task

SHIPPING = """---
name: shipping
description: Rate card. Use for: any shipping quote.
---
# Rates

Zone A costs 4.10.

---

Round up.
"""


@pytest.fixture
def skills_dir(tmp_path):
    (tmp_path / "shipping").mkdir()
    (tmp_path / "shipping" / "SKILL.md").write_text(SHIPPING)
    return tmp_path


class ScriptedModel:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.seen = []

    async def complete(self, messages, tools=None):
        self.seen.append([dict(message) for message in messages])
        return self.replies.pop(0)


def harness(skills_dir, skills=("shipping",)):
    config = Config("baseline", "fake", Settings(tools=("read_file",), skills=skills))
    return BaselineHarness(config, skills_dir)


def tool_names(harness):
    return [schema["function"]["name"] for schema in harness.tool_schemas]


def test_parse_keeps_colons_in_description_and_rules_in_body():
    skill = parse_skill(SHIPPING)

    assert skill.name == "shipping"
    assert skill.description == "Rate card. Use for: any shipping quote."
    assert skill.body.startswith("# Rates")
    assert skill.body.endswith("Round up.")


def test_unknown_skill_is_named(skills_dir):
    with pytest.raises(ValueError, match="unknown skills: nope"):
        load_skills(skills_dir, ("shipping", "nope"))


def test_skills_add_load_skill_and_catalog(skills_dir):
    with_skills = harness(skills_dir)

    assert tool_names(with_skills) == ["read_file", "load_skill"]
    assert "- shipping: Rate card." in with_skills.system_prompt


def test_no_skills_means_no_load_skill(skills_dir):
    without = harness(skills_dir, skills=())

    assert tool_names(without) == ["read_file"]
    assert "load_skill" not in without.system_prompt


def test_agent_reads_a_skill_and_answers(skills_dir):
    model = ScriptedModel(
        ModelReply(
            text=None,
            tool_calls=(ToolCall("c1", "load_skill", {"name": "shipping"}),),
            stop_reason=StopReason.TOOL_CALLS,
        ),
        ModelReply(text="ANSWER: 4.10"),
    )
    agent = harness(skills_dir)
    agent.model = model
    task = Task(
        id="t", title="t", category="test", sessions=("Quote zone A",), graders=()
    )

    with Sandbox.create({}) as box:
        result = asyncio.run(agent.run(task, box))

    assert result.answer == "ANSWER: 4.10"
    assert "Zone A costs 4.10." in model.seen[1][-1]["content"]
