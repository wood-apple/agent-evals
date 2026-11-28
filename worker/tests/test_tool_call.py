import asyncio

import pytest

from evals.model import ToolCall
from evals.sandbox import Sandbox
from evals.tools import call_tool, select_tools

FILE_TOOLS = select_tools(("read_file", "write_file", "list_files"))


def call(box, name, **arguments):
    return asyncio.run(call_tool(FILE_TOOLS, box, ToolCall("call_1", name, arguments)))


def test_runs_the_named_tool():
    with Sandbox.create({"notes.txt": "hello"}) as box:
        assert call(box, "read_file", path="notes.txt") == "hello"


def test_missing_file_is_an_error_message():
    with Sandbox.create({}) as box:
        result = call(box, "read_file", path="nope.txt")

    assert result.startswith("Error:")
    assert "nope.txt" in result


def test_escaping_the_workspace_is_an_error_message():
    with Sandbox.create({}) as box:
        assert "outside the workspace" in call(box, "read_file", path="../secret")


def test_disabled_tools_cannot_be_called():
    with Sandbox.create({}) as box:
        result = call(box, "run_python", code="print(1)")

    assert result.startswith("Error: no tool named 'run_python'")


def test_unknown_tool_in_config_fail_loudly():
    with pytest.raises(ValueError, match="run_pyhton"):
        select_tools(("read_file", "run_pyhton"))


def test_missing_argument_is_an_error_message():
    with Sandbox.create({}) as box:
        assert (
            call(box, "write_file", path="out.txt")
            == "Error: missing argument 'content'"
        )
