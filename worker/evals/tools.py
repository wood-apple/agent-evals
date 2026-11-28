from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from evals.sandbox import Sandbox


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
