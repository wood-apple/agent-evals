import asyncio

import pytest

from evals.config import Config, Settings
from evals.harnesses.base import RunEnd
from evals.harnesses.baseline import SYSTEM_PROMPT, BaselineHarness
from evals.model import ModelReply, StopReason, ToolCall
from evals.sandbox import Sandbox
from evals.task import Task


class ScriptedModel:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.seen = []

    async def complete(self, messages, tools=None):
        self.seen.append([dict(message) for message in messages])
        return self.replies.pop(0)


def answer(text, cost=0.0):
    return ModelReply(text=text, input_tokens=10, output_tokens=2, cost=cost)


def tool_call(name, **arguments):
    return ModelReply(
        text=None,
        tool_calls=(ToolCall("call_1", name, arguments),),
        input_tokens=10,
        output_tokens=5,
        cost=0.0,
        stop_reason=StopReason.TOOL_CALLS,
    )


def run(model, *prompts, fixtures=None, **settings):
    harness = BaselineHarness(Config("baseline", "fake-model", Settings(**settings)))
    harness.model = model
    task = Task(id="t", title="t", category="test", sessions=prompts, graders=())
    with Sandbox.create(fixtures or {}) as box:
        return asyncio.run(harness.run(task, box))


def system():
    return {"role": "system", "content": SYSTEM_PROMPT}


def user(text):
    return {"role": "user", "content": text}


def test_plain_answer():
    model = ScriptedModel(answer("4"))

    result = run(model, "2+2?")

    assert (result.end, result.answer) == (RunEnd.ANSWERED, "4")
    assert model.seen[0] == [system(), user("2+2?")]


def test_tool_results_are_fed_back_to_the_model():
    model = ScriptedModel(tool_call("read_file", path="notes.txt"), answer("hello"))

    result = run(
        model,
        "Read notes.txt",
        fixtures={"notes.txt": "hi"},
        tools=("read_file",),
    )

    assert model.seen[1][-1] == {
        "role": "tool",
        "tool_call_id": "call_1",
        "content": "hi",
    }
    assert [event["type"] for event in result.events] == [
        "session",
        "model",
        "tool",
        "model",
    ]


def test_memory_off_starts_each_session_fresh():
    model = ScriptedModel(answer("noted"), answer("no idea"))

    run(model, "Remember 7", "What number?", memory=False)

    assert model.seen[1] == [system(), user("What number?")]


def test_memory_on_keeps_the_conversation():
    model = ScriptedModel(answer("noted"), answer("7"))

    run(model, "Remember 7", "What number?", memory=True)

    assert [message["role"] for message in model.seen[1]] == [
        "system",
        "user",
        "assistant",
        "user",
    ]


def test_stops_at_max_steps():
    model = ScriptedModel(*[tool_call("list_files") for _ in range(3)])

    result = run(model, "Loop", tools=("list_files",), max_steps=2)

    assert (result.end, result.answer) == (RunEnd.MAX_STEPS, None)
    assert len(model.seen) == 2


def test_cut_off_reply_is_truncated():
    model = ScriptedModel(
        ModelReply(text="The answer is", stop_reason=StopReason.LENGTH)
    )

    assert run(model, "Explain").end == RunEnd.TRUNCATED


def test_unfinished_session_stops_the_run():
    model = ScriptedModel(
        ModelReply(text="cut", stop_reason=StopReason.LENGTH), answer("never")
    )

    run(model, "first", "second")

    assert len(model.seen) == 1


def test_usage_adds_up_and_unknown_cost_spreads():
    model = ScriptedModel(tool_call("list_files"), answer("done", cost=None))

    result = run(model, "List", tools=("list_files",))

    assert (result.usage.input_tokens, result.usage.output_tokens) == (20, 7)
    assert result.usage.cost is None


def test_unknown_skill_fails_at_setup():
    with pytest.raises(ValueError, match="no-such-skill"):
        BaselineHarness(Config("baseline", "fake", Settings(skills=("no-such-skill",))))


def test_fresh_workspace_wipes_files_between_sessions():
    model = ScriptedModel(
        tool_call("write_file", path="note.txt", content="7"),
        answer("noted"),
        tool_call("list_files"),
        answer("nothing here"),
    )

    result = run(
        model,
        "Remember 7",
        "What number?",
        tools=("write_file", "list_files"),
        fresh_workspace=True,
    )

    listing = [e for e in result.events if e["type"] == "tool"][-1]["result"]
    assert "note.txt" not in listing
    assert {"type": "workspace_reset", "index": 1} in result.events


def test_workspace_persists_between_sessions_by_default():
    model = ScriptedModel(
        tool_call("write_file", path="note.txt", content="7"),
        answer("noted"),
        tool_call("list_files"),
        answer("7"),
    )

    result = run(
        model, "Remember 7", "What number?", tools=("write_file", "list_files")
    )

    listing = [e for e in result.events if e["type"] == "tool"][-1]["result"]
    assert "note.txt" in listing
