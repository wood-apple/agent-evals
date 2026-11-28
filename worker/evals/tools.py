from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass

from evals.model import ToolCall
from evals.sandbox import Sandbox, SandboxError

PYTHON_TIMEOUT_S = 30
OUTPUT_LIMIT = 10_000


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict
    run: Callable[[Sandbox, dict], str]

    def schema(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


def read_file(box: Sandbox, args: dict) -> str:
    return box.read(args["path"])


def write_file(box: Sandbox, args: dict) -> str:
    box.write(args["path"], args["content"])
    return f"Wrote {len(args['content'])} characters to {args['path']}"


def list_files(box: Sandbox, args: dict) -> str:
    return "\n".join(box.files()) or "(no files)"


def run_python(box: Sandbox, args: dict) -> str:
    try:
        result = subprocess.run(
            [sys.executable, "-c", args["code"]],
            check=False,
            cwd=box.root,
            env={"PATH": os.environ.get("PATH", ""), "HOME": str(box.root)},
            capture_output=True,
            text=True,
            timeout=PYTHON_TIMEOUT_S,
        )
    except subprocess.TimeoutExpired:
        return f"Timed out after {PYTHON_TIMEOUT_S} s"
    output = f"exit code {result.returncode}\n{result.stdout}{result.stderr}"
    if len(output) > OUTPUT_LIMIT:
        output = output[:OUTPUT_LIMIT] + "\n... (output truncated)"
    return output


def string_params(**descriptions: str) -> dict:
    return {
        "type": "object",
        "properties": {
            name: {"type": "string", "description": text}
            for name, text in descriptions.items()
        },
        "required": list(descriptions),
    }


READ_FILE = Tool(
    name="read_file",
    description="Read a text file from the workspace.",
    parameters=string_params(path="Path relative to the workspace root."),
    run=read_file,
)

WRITE_FILE = Tool(
    name="write_file",
    description="Create or overwrite a text file in the workspace.",
    parameters=string_params(
        path="Path relative to the workspace root.",
        content="The full new contents of the file.",
    ),
    run=write_file,
)

LIST_FILES = Tool(
    name="list_files",
    description="List every file in the workspace.",
    parameters=string_params(),
    run=list_files,
)

RUN_PYTHON = Tool(
    name="run_python",
    description=(
        "Run Python code with the workspace as the current folder. "
        "Returns the exit code, stdout and stderr."
    ),
    parameters=string_params(code="Python source code to run."),
    run=run_python,
)


def select_tools(names: tuple[str, ...]) -> dict[str, Tool]:
    unknown = [name for name in names if name not in TOOLS]
    if unknown:
        raise ValueError(f"unknown tools {unknown}; available: {sorted(TOOLS)}")
    return {name: TOOLS[name] for name in names}


async def call_tool(tools: dict[str, Tool], box: Sandbox, call: ToolCall) -> str:
    tool = tools.get(call.name)
    if tool is None:
        return f"Error: no tool named {call.name!r}. Available: {', '.join(tools)}"
    try:
        return await asyncio.to_thread(tool.run, box, call.arguments)
    except KeyError as error:
        return f"Error: missing argument {error}"
    except (OSError, SandboxError, UnicodeDecodeError) as error:
        return f"Error: {error}"


TOOLS = {tool.name: tool for tool in (READ_FILE, WRITE_FILE, LIST_FILES, RUN_PYTHON)}
