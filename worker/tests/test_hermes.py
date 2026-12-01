import asyncio
import json
import os
from pathlib import Path

import pytest

from evals.config import Config, Settings
from evals.harnesses.base import RunEnd
from evals.harnesses.hermes import HermesError, HermesHarness
from evals.sandbox import Sandbox
from evals.task import Task

FAKE_HERMES = str(Path(__file__).parent / "data" / "fake_hermes.py")


@pytest.fixture(autouse=True)
def api_key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")


def harness(memory=False, model="anthropic/claude-haiku-5-5", **settings):
    config = Config("hermes", model, Settings(memory=memory, **settings))
    return HermesHarness(config, binary=FAKE_HERMES)


def task(*sessions):
    return Task(id="t", title="t", category="test", sessions=sessions, graders=())


def run(harness, task):
    with Sandbox.create({}) as box:
        result = asyncio.run(harness.run(task, box))
        lines = box.read("calls.jsonl").splitlines()
        lingering = (
            int(box.read("lingering.pid")) if "lingering.pid" in box.files() else None
        )
    return result, [json.loads(line) for line in lines], lingering


def test_memory_off_gives_every_session_a_fresh_home():
    result, calls, _ = run(harness(), task("note A", "what did I say?"))

    assert calls[0]["home"] != calls[1]["home"]
    assert result.answer == "remembered: nothing"


def test_memory_on_shares_one_home_across_sessions():
    result, calls, _ = run(harness(memory=True), task("note A", "what did I say?"))

    assert calls[0]["home"] == calls[1]["home"]
    assert result.answer == "remembered: note A"


def test_memory_on_never_carries_over_between_trials():
    memory = harness(memory=True)
    _, first_calls, _ = run(memory, task("note A"))
    second, second_calls, _ = run(memory, task("what did I say?"))

    assert first_calls[0]["home"] != second_calls[0]["home"]
    assert second.answer == "remembered: nothing"


@pytest.mark.parametrize("memory", [False, True])
def test_homes_are_deleted_after_the_trial(memory):
    _, calls, _ = run(harness(memory), task("one", "two"))

    assert not any(Path(call["home"]).exists() for call in calls)


@pytest.mark.parametrize(
    ("memory", "toolsets", "enabled"),
    [
        (False, "file,terminal", "false"),
        (True, "file,terminal,memory,session_search", "true"),
    ],
)
def test_memory_setting_reaches_hermes(memory, toolsets, enabled):
    _, calls, _ = run(harness(memory), task("hi"))

    args = calls[0]["args"]
    assert args[args.index("-t") + 1] == toolsets
    assert f"memory_enabled: {enabled}" in calls[0]["config"]


def test_processes_left_behind_are_stopped():
    _, _, lingering = run(harness(), task("hi"))

    with pytest.raises(ProcessLookupError):
        os.kill(lingering, 0)


def test_transcript_becomes_model_and_tool_events():
    result, _, _ = run(harness(), task("hi"))

    tool = next(event for event in result.events if event["type"] == "tool")
    assert tool["name"] == "terminal"
    assert tool["arguments"] == {"command": "ls"}
    assert [e["type"] for e in result.events] == [
        "session",
        "model",
        "tool",
        "model",
        "hermes_usage",
    ]


def test_usage_is_priced_from_token_counts():
    result, _, _ = run(harness(), task("one", "two"))

    assert result.usage.input_tokens == 2000
    assert result.usage.cost > 0


def test_incomplete_run_ends_at_max_steps():
    result, _, _ = run(harness(), task("loop forever", "never reached"))

    assert result.end == RunEnd.MAX_STEPS
    assert sum(e["type"] == "session" for e in result.events) == 1


@pytest.mark.parametrize("prompt", ["crash", "fail"])
def test_hermes_failures_raise(prompt):
    with pytest.raises(HermesError):
        run(harness(), task(prompt))


def test_unknown_provider_fails_when_built():
    with pytest.raises(HermesError):
        HermesHarness(Config("hermes", "groq/llama"), binary=FAKE_HERMES)


def test_missing_api_key_raises(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY")

    with pytest.raises(HermesError, match="ANTHROPIC_API_KEY"):
        run(harness(), task("hi"))


@pytest.mark.parametrize(
    ("tools", "expected"),
    [
        ((), "file,terminal"),
        (("read_file", "write_file", "list_files"), "file"),
        (("list_files", "read_file", "run_python", "write_file"), "file,terminal"),
    ],
)
def test_tools_map_to_hermes_toolsets(tools, expected):
    _, calls, _ = run(harness(tools=tools), task("hi"))

    args = calls[0]["args"]
    assert args[args.index("-t") + 1] == expected


def test_only_the_configured_skills_are_installed():
    _, calls, _ = run(harness(skills=("acme-finance",)), task("hi"))

    args = calls[0]["args"]
    assert calls[0]["skills"] == ["acme-finance"]
    assert args[args.index("-t") + 1].endswith(",skills")
    bundled = calls[0]["env"]["HERMES_BUNDLED_SKILLS"]
    assert bundled.startswith(calls[0]["home"])


def test_no_skills_means_an_empty_skills_dir():
    _, calls, _ = run(harness(), task("hi"))

    assert calls[0]["skills"] == []
    assert "skills" not in calls[0]["args"][calls[0]["args"].index("-t") + 1]


@pytest.mark.parametrize(
    "settings", [{"skills": ("no-such-skill",)}, {"tools": ("browse_web",)}]
)
def test_unknown_skills_and_tools_fail_when_built(settings):
    with pytest.raises(HermesError):
        harness(**settings)


def test_ollama_goes_through_the_openai_compatible_provider(monkeypatch):
    monkeypatch.setenv("OLLAMA_API_BASE", "http://ollama:11434/")

    _, calls, _ = run(harness(model="ollama/qwen3:8b"), task("hi"))

    args = calls[0]["args"]
    assert args[args.index("--provider") + 1] == "openai-api"
    assert args[args.index("-m") + 1] == "qwen3:8b"
    assert calls[0]["env"]["OPENAI_BASE_URL"] == "http://ollama:11434/v1"


def test_fresh_workspace_wipes_files_between_sessions():
    seeded = Task(
        id="t",
        title="t",
        category="test",
        sessions=("one", "two"),
        graders=(),
        fixtures={"seed.txt": "x"},
    )
    with Sandbox.create(seeded.fixtures) as box:
        result = asyncio.run(harness(fresh_workspace=True).run(seeded, box))
        calls = box.read("calls.jsonl").splitlines()
        seed = box.read("seed.txt")

    assert len(calls) == 1
    assert seed == "x"
    assert {"type": "workspace_reset", "index": 1} in result.events


def test_workspace_persists_between_sessions_by_default():
    _, calls, _ = run(harness(), task("one", "two"))

    assert len(calls) == 2
